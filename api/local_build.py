"""Builds a laptop-sized MuleHunter lakehouse in DuckDB (local demo mode, no Cloudera needed).

Same table names and columns the app reads on Iceberg/Trino, produced by the same generator, feature
registry, graph features, reason coder and XGBoost champion - only the engine differs:

    synthetic consortium -> weekly feature snapshots (fs_fg_*) -> PIT training set -> XGBoost
    -> mule_scores -> capacity-based alerts

    python -m api.local_build            # writes data/local/mulehunter.duckdb + data/local/model/
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import sys
import time
import uuid
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from mulehunter.config import load_config  # noqa: E402
from mulehunter.datagen.generator import MuleDataGenerator  # noqa: E402
from mulehunter.explain import ReasonCoder, tree_shap  # noqa: E402
from mulehunter.feature_store import psi  # noqa: E402
from mulehunter.graph_features import compute_graph_features  # noqa: E402
from mulehunter.modeling import build_entities, evaluate  # noqa: E402
from mulehunter.scoring import risk_band  # noqa: E402

LOCAL_DIR = Path(os.environ.get("MH_LOCAL_DIR") or ROOT / "data" / "local")   # one API process per DB file
DB_PATH = LOCAL_DIR / "mulehunter.duckdb"
MODEL_DIR = LOCAL_DIR / "model"
KYC_STRENGTH = {"FULL_KYC": 3, "VCIP": 2, "EKYC_OTP": 1, "MIN_KYC": 0}

# subset of the governed registry computed locally in pandas (graph_network comes from graph_features.py)
LOCAL_FEATURES = {
    "txn_behaviour": ["txn_cnt_30d", "cr_amt_30d", "dr_amt_30d", "pass_through_ratio_30d", "quick_out_ratio_30d",
                      "median_dwell_minutes_30d", "uniq_cr_counterparties_30d", "uniq_dr_counterparties_30d",
                      "fan_in_ratio_30d", "credit_to_declared_turnover_30d", "recent_7d_credit_share",
                      "night_txn_ratio_30d", "round_amount_ratio_30d", "atm_wdl_to_credit_ratio_30d",
                      "distinct_atm_cities_30d", "vda_wallet_dr_amt_30d", "cross_bank_ratio_30d", "active_days_30d",
                      "avg_balance_30d"],
    "profile_kyc": ["customer_age", "account_age_days", "kyc_strength", "is_digital_onboarding", "is_student",
                    "declared_annual_income", "pan_linked_accounts", "mobile_linked_customers"],
    "device_digital": ["distinct_devices_30d", "distinct_ips_30d", "vpn_hosting_login_ratio_30d",
                       "credential_change_events_30d", "max_accounts_per_device_30d", "risky_device_flag",
                       "new_beneficiaries_30d"],
    "graph_network": ["money_in_degree", "money_out_degree", "pagerank_score", "known_mule_neighbors_1hop",
                      "known_mule_neighbors_2hop", "identity_cluster_size", "identity_cluster_known_mules",
                      "community_size", "community_known_mule_ratio", "clustering_coeff"],
}


def _log(msg: str):
    print(f"[local-build {time.strftime('%H:%M:%S')}] {msg}", flush=True)


# ------------------------------------------------------------------ features (pandas, point-in-time)
def txn_features(T: pd.DataFrame, accounts: pd.DataFrame, banks: set, as_of: dt.date, win: int) -> pd.DataFrame:
    end, start = pd.Timestamp(as_of), pd.Timestamp(as_of) - pd.Timedelta(days=win)
    w = T[(T.txn_ts >= start) & (T.txn_ts < end) & (T.status == "SUCCESS")].sort_values(["account_id", "txn_ts"])
    cr, dr = w.direction == "CR", w.direction == "DR"
    w = w.assign(cr_amt=np.where(cr, w.amount, 0.0), dr_amt=np.where(dr, w.amount, 0.0),
                 last_cr=w.txn_ts.where(cr).groupby(w.account_id).ffill())
    dwell = (w.txn_ts - w.last_cr).dt.total_seconds() / 60
    w = w.assign(dwell=np.where(dr, dwell, np.nan),
                 quick=(dr & (dwell <= 60)).astype(int),
                 night=(w.txn_ts.dt.hour < 5).astype(int),
                 round_=((w.amount >= 1000) & (w.amount % 1000 == 0)).astype(int),
                 atm=np.where(w.channel == "ATM", w.amount, 0.0),
                 vda=np.where(dr & w.txn_type.isin(["VDA_PURCHASE", "WALLET_LOAD"]), w.amount, 0.0),
                 cp=(~w.counterparty_bank_code.isin(["ATM", "CASH"])).astype(int),
                 xbank=(w.counterparty_bank_code.isin(banks) & (w.counterparty_bank_code != w.bank_code)).astype(int),
                 cr7=np.where(cr & (w.txn_ts >= end - pd.Timedelta(days=7)), w.amount, 0.0),
                 cr_cp=w.counterparty_account_id.where(cr),
                 dr_cp=w.counterparty_account_id.where(dr & ~w.counterparty_bank_code.isin(["ATM", "CASH"])),
                 atm_city=w.location_city.where(w.channel == "ATM"),
                 day=w.txn_ts.dt.date)
    g = w.groupby("account_id")
    f = pd.DataFrame(dict(
        txn_cnt_30d=g.size(), cr_amt_30d=g.cr_amt.sum(), dr_amt_30d=g.dr_amt.sum(),
        quick=g.quick.sum(), dr_cnt=g.dr_amt.apply(lambda s: (s > 0).sum()),
        median_dwell_minutes_30d=g.dwell.median(), uniq_cr_counterparties_30d=g.cr_cp.nunique(),
        uniq_dr_counterparties_30d=g.dr_cp.nunique(), night=g.night.sum(), round_=g.round_.sum(),
        atm=g.atm.sum(), distinct_atm_cities_30d=g.atm_city.nunique(), vda_wallet_dr_amt_30d=g.vda.sum(),
        cp=g.cp.sum(), xbank=g.xbank.sum(), active_days_30d=g.day.nunique(), cr7=g.cr7.sum(),
        avg_balance_30d=g.balance_after.mean()))
    f["pass_through_ratio_30d"] = np.minimum(f.dr_amt_30d / f.cr_amt_30d.replace(0, np.nan), 5).fillna(0)
    f["quick_out_ratio_30d"] = (f.quick / f.dr_cnt.replace(0, np.nan)).fillna(0)
    f["fan_in_ratio_30d"] = f.uniq_cr_counterparties_30d / (f.uniq_dr_counterparties_30d + 1)
    f["recent_7d_credit_share"] = (f.cr7 / f.cr_amt_30d.replace(0, np.nan)).fillna(0)
    f["night_txn_ratio_30d"] = f.night / f.txn_cnt_30d
    f["round_amount_ratio_30d"] = f.round_ / f.txn_cnt_30d
    f["atm_wdl_to_credit_ratio_30d"] = (f.atm / f.cr_amt_30d.replace(0, np.nan)).fillna(0)
    f["cross_bank_ratio_30d"] = (f.xbank / f.cp.replace(0, np.nan)).fillna(0)
    turnover = accounts.set_index("account_id").declared_monthly_turnover.reindex(f.index)
    f["credit_to_declared_turnover_30d"] = (f.cr_amt_30d / turnover.replace(0, np.nan)).fillna(0)
    f["median_dwell_minutes_30d"] = f.median_dwell_minutes_30d.fillna(43200)
    return f[LOCAL_FEATURES["txn_behaviour"]]


def profile_features(acc: pd.DataFrame, as_of: dt.date) -> pd.DataFrame:
    a = acc[pd.to_datetime(acc.open_date) < pd.Timestamp(as_of)]
    pan = a.groupby("pan_token").account_id.transform("count")
    mob = a.groupby("mobile_token").customer_id.transform("nunique")
    return pd.DataFrame(dict(
        customer_age=a.age.values,
        account_age_days=(pd.Timestamp(as_of) - pd.to_datetime(a.open_date)).dt.days.values,
        kyc_strength=a.kyc_type.map(KYC_STRENGTH).fillna(0).values,
        is_digital_onboarding=(a.onboarding_channel == "DIGITAL").astype(int).values,
        is_student=(a.occupation == "Student").astype(int).values,
        declared_annual_income=a.annual_income.values, pan_linked_accounts=pan.values,
        mobile_linked_customers=mob.values), index=a.account_id.values)


def device_features(S: pd.DataFrame, devices: pd.DataFrame, bene: pd.DataFrame, as_of: dt.date,
                    win: int) -> pd.DataFrame:
    end, start = pd.Timestamp(as_of), pd.Timestamp(as_of) - pd.Timedelta(days=win)
    s = S[(S.event_ts >= start) & (S.event_ts < end)]
    dev_n = s.groupby("device_id").account_id.nunique()
    risky = devices.set_index("device_id")
    risky = (risky.is_rooted | risky.is_emulator | risky.app_tamper_flag).astype(int)
    s = s.assign(dev_n=s.device_id.map(dev_n), risky=s.device_id.map(risky).fillna(0),
                 vpn=s.ip_type.isin(["VPN", "HOSTING"]).astype(int),
                 cred=s.event_type.isin(["DEVICE_BIND", "SIM_CHANGE", "MPIN_RESET"]).astype(int))
    g = s.groupby("account_id")
    f = pd.DataFrame(dict(distinct_devices_30d=g.device_id.nunique(), distinct_ips_30d=g.ip_address.nunique(),
                          vpn_hosting_login_ratio_30d=g.vpn.mean(), credential_change_events_30d=g.cred.sum(),
                          max_accounts_per_device_30d=g.dev_n.max(), risky_device_flag=g.risky.max()))
    b = bene[(bene.added_ts >= start) & (bene.added_ts < end)].groupby("account_id").size()
    f["new_beneficiaries_30d"] = b.reindex(f.index).fillna(0)
    return f


def graph_inputs(T, S, acc, labels, banks, as_of, win) -> dict:
    end, start = pd.Timestamp(as_of), pd.Timestamp(as_of) - pd.Timedelta(days=win)
    t = T[(T.txn_ts >= start) & (T.txn_ts < end) & (T.direction == "DR") & (T.status == "SUCCESS")
          & T.counterparty_bank_code.isin(banks)]
    edges = t.groupby(["account_id", "counterparty_account_id"]).agg(n=("amount", "size"), amount=("amount", "sum"))
    edges = edges.reset_index().rename(columns={"account_id": "src", "counterparty_account_id": "dst"})
    s = S[(S.event_ts >= start) & (S.event_ts < end)]
    a = acc[pd.to_datetime(acc.open_date) < end]
    links = pd.concat([
        s[["account_id"]].assign(link_key="DEV:" + s.device_id),
        s[s.ip_type.isin(["VPN", "HOSTING"])][["account_id"]].assign(
            link_key="IP:" + s[s.ip_type.isin(["VPN", "HOSTING"])].ip_address),
        a[["account_id"]].assign(link_key="MOB:" + a.mobile_token),
        a[["account_id"]].assign(link_key="PAN:" + a.pan_token)]).drop_duplicates()
    lab = labels.sort_values("label_ts").groupby("account_id").agg(label=("label", "last"),
                                                                   first=("label_date", "min"))
    known = lab[(lab.label == 1) & (pd.to_datetime(lab["first"]) < end)].reset_index()[["account_id"]]
    return dict(accounts=a[["account_id"]], edges=edges, links=links, known=known)


# ------------------------------------------------------------------ build
def build(scale: str | None = None, seed: int | None = None) -> Path:
    import duckdb
    import xgboost as xgb

    cfg = load_config()
    scale = scale or cfg["data"]["scale"]
    seed = int(seed if seed is not None else cfg["data"]["seed"])
    win = int(cfg["feature_store"]["window_days"])
    registry = yaml.safe_load((ROOT / cfg["feature_store"]["registry_file"]).read_text())
    t0 = time.time()

    _log(f"generating synthetic 5-bank consortium (scale={scale}, seed={seed})")
    tables = MuleDataGenerator(scale, end_date=cfg["data"]["end_date"], seed=seed).generate()
    T, S = tables["transactions"], tables["device_sessions"]
    acc = tables["accounts"].merge(tables["customers"].drop(columns=["bank_code"]), on="customer_id")
    labels = tables["mule_labels"]
    banks = set(tables["bank_master"].bank_code)

    start = T.txn_ts.min().normalize()
    end = pd.Timestamp(cfg["data"]["end_date"])
    as_of_dates, d = [], start + pd.Timedelta(days=int(cfg["feature_store"]["first_snapshot_offset_days"]))
    while d <= end:
        as_of_dates.append(d.date())
        d += pd.Timedelta(days=int(cfg["feature_store"]["snapshot_every_days"]))
    if as_of_dates[-1] != end.date():
        as_of_dates.append(end.date())

    _log(f"materialising {len(as_of_dates)} weekly feature snapshots x 4 feature groups")
    fg = {g: [] for g in LOCAL_FEATURES}
    mat_log = []
    for i, as_of in enumerate(as_of_dates):
        ids = acc[pd.to_datetime(acc.open_date) < pd.Timestamp(as_of)].account_id
        parts = dict(
            txn_behaviour=txn_features(T, acc, banks, as_of, win),
            profile_kyc=profile_features(acc, as_of),
            device_digital=device_features(S, tables["devices"], tables["beneficiaries"], as_of, win),
            graph_network=compute_graph_features(graph_inputs(T, S, acc, labels, banks, as_of, win)).set_index(
                "account_id"))
        for g, df in parts.items():
            t1 = time.time()
            df = df.reindex(ids).fillna(0).reset_index(names="account_id")
            df.insert(1, "as_of_date", as_of)
            fg[g].append(df)
            h = hashlib.sha1(json.dumps(LOCAL_FEATURES[g]).encode()).hexdigest()[:12]
            mat_log.append(dict(feature_group=g, as_of_date=as_of, snapshot_id=int(1e6 * (i + 1) + len(mat_log)),
                                row_count=len(df), dq_status="PASSED", definition_hash=h,
                                duration_sec=round(time.time() - t1, 2),
                                materialized_at=pd.Timestamp.now().floor("s"), materialized_by="local-build"))
    fg = {g: pd.concat(v, ignore_index=True) for g, v in fg.items()}
    feat_cols = [f for g in LOCAL_FEATURES for f in LOCAL_FEATURES[g]]

    def features_at(rows: pd.DataFrame) -> pd.DataFrame:
        out = rows
        for g in LOCAL_FEATURES:
            out = out.merge(fg[g], on=["account_id", "as_of_date"], how="left")
        return out

    _log("building point-in-time training set and training XGBoost champion")
    ent = build_entities(labels.assign(label_date=pd.to_datetime(labels.label_date).dt.date),
                         acc[["account_id", "open_date"]], as_of_dates, seed=seed)
    snaps = np.array(sorted(as_of_dates))
    ent["as_of_date"] = [snaps[snaps <= e][-1] if (snaps <= e).any() else None for e in ent.event_date]
    ent = ent.dropna(subset=["as_of_date"])
    train = features_at(ent[["account_id", "as_of_date", "label"]]).fillna(0)
    X, y = train[feat_cols].astype(float), train.label.values
    pos_w = float((y == 0).sum() / max((y == 1).sum(), 1))
    params = dict(n_estimators=300, max_depth=4, learning_rate=0.05, subsample=0.9, colsample_bytree=0.8,
                  min_child_weight=2, reg_lambda=1.0, eval_metric="aucpr", random_state=seed)
    from sklearn.model_selection import StratifiedKFold
    oof = np.zeros(len(y))
    for tr, te in StratifiedKFold(5, shuffle=True, random_state=seed).split(X, y):
        m = xgb.XGBClassifier(scale_pos_weight=pos_w, **params).fit(X.iloc[tr], y[tr])
        oof[te] = m.predict_proba(X.iloc[te])[:, 1]
    metrics = evaluate(y, oof, k=int(cfg["model"]["alert_capacity_per_day"]))
    model = xgb.XGBClassifier(scale_pos_weight=pos_w, **params).fit(X, y)

    feature_meta = {f["name"]: dict(f, group=g) for g, spec in registry["groups"].items() for f in spec["features"]}
    feature_meta = {k: v for k, v in feature_meta.items() if k in feat_cols}
    version = "local-1"
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    model.save_model(str(MODEL_DIR / "model.json"))
    meta = dict(model_name=cfg["model"]["registered_model_name"], model_version=version, features=feat_cols,
                feature_meta=feature_meta, typologies=registry["typologies"], risk_bands=cfg["model"]["risk_bands"],
                metrics=metrics, trained_on=str(as_of_dates[-1]))
    (MODEL_DIR / "model_meta.json").write_text(json.dumps(meta, indent=1, default=str))

    _log("scoring every account on the latest snapshot and raising capacity-based alerts")
    latest = as_of_dates[-1]
    online = features_at(fg["txn_behaviour"][fg["txn_behaviour"].as_of_date == latest][["account_id", "as_of_date"]])
    online = online.fillna(0).merge(acc[["account_id", "bank_code"]], on="account_id")
    Xo = online[feat_cols].astype(float)
    p = model.predict_proba(Xo)[:, 1]
    shap, _ = tree_shap(model.get_booster(), Xo)
    coder = ReasonCoder(feature_meta, registry["typologies"])
    known = set(labels[labels.label == 1].account_id)
    bands = cfg["model"]["risk_bands"]
    recs = []
    for i in range(len(Xo)):
        mix = coder.typology_mix(shap[i], Xo.columns)
        recs.append(dict(top_reasons=json.dumps(coder.explain_row(shap[i], Xo.iloc[i], 5)),
                         typology_mix=json.dumps(mix), primary_typology=coder.primary_typology(mix)))
    rec = pd.DataFrame(recs)
    scored_at = pd.Timestamp(latest) + pd.Timedelta(hours=6)          # nightly batch on the score date
    scores = pd.DataFrame(dict(
        account_id=online.account_id, bank_code=online.bank_code, score_date=latest, features_as_of=latest,
        model_name=meta["model_name"], model_version=version, mule_probability=np.round(p, 6),
        risk_band=[risk_band(float(x), bands) for x in p], primary_typology=rec.primary_typology,
        top_reasons=rec.top_reasons, typology_mix=rec.typology_mix, is_known_mule=online.account_id.isin(known)))
    scores["score_rank"] = scores.mule_probability.rank(ascending=False, method="first").astype("int64")
    scores["scored_at"] = scored_at

    cap = int(cfg["model"]["alert_capacity_per_day"])
    cand = scores[~scores.is_known_mule & (scores.mule_probability >= bands["MEDIUM"])]
    cand = cand.sort_values("mule_probability", ascending=False).head(cap)
    rng = np.random.default_rng(seed)
    analysts = ["fru.analyst", "a.sharma", "r.iyer", None, None]
    alerts = pd.DataFrame(dict(
        alert_id=[f"ALT-{latest:%Y%m%d}-{uuid.UUID(int=int(rng.integers(1 << 62))).hex[-6:].upper()}"
                  for _ in range(len(cand))],
        account_id=cand.account_id.values, bank_code=cand.bank_code.values,
        created_ts=[scored_at - pd.Timedelta(minutes=int(m)) for m in rng.integers(5, 600, len(cand))],
        score_date=latest, mule_probability=cand.mule_probability.values, risk_band=cand.risk_band.values,
        primary_typology=cand.primary_typology.values, top_reasons=cand.top_reasons.values,
        model_version=version, status=rng.choice(["OPEN", "IN_REVIEW"], len(cand), p=[0.75, 0.25]),
        assigned_to=[analysts[i] for i in rng.integers(0, len(analysts), len(cand))], updated_ts=scored_at))
    alerts.loc[alerts.status == "OPEN", "assigned_to"] = None

    registry_rows = [dict(feature_group=g, feature_name=f["name"], dtype=f["dtype"], typology=f["typology"],
                          description=f.get("description", ""), reason_template=f.get("reason", ""),
                          definition_hash=hashlib.sha1(json.dumps(f, sort_keys=True).encode()).hexdigest()[:12],
                          computed_locally=f["name"] in feat_cols)
                     for g, spec in registry["groups"].items() for f in spec["features"]]
    audit = pd.DataFrame([dict(
        model_name=meta["model_name"], model_version=version, mlflow_run_id="local-run",
        training_set_id=f"ts-local-{latest:%Y%m%d}",
        feature_snapshots=json.dumps({f"fs_fg_{r['feature_group']}": r["snapshot_id"] for r in mat_log
                                      if r["as_of_date"] == latest}),
        iceberg_tag=f"model-{version}", metrics=json.dumps(metrics), feature_list=json.dumps(feat_cols),
        registered_at=scored_at, registered_by="local-build")])

    _log(f"writing DuckDB lakehouse -> {DB_PATH}")
    LOCAL_DIR.mkdir(parents=True, exist_ok=True)
    tmp = DB_PATH.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    con = duckdb.connect(str(tmp))
    out = dict(tables)
    out.update({f"fs_fg_{g}": df for g, df in fg.items()})
    out.update(mule_scores=scores, alerts=alerts, model_audit=audit,
               fs_feature_registry=pd.DataFrame(registry_rows), fs_materialization_log=pd.DataFrame(mat_log))
    con.execute("""CREATE TABLE case_actions (action_id VARCHAR, alert_id VARCHAR, account_id VARCHAR,
                   action_type VARCHAR, action_by VARCHAR, action_ts TIMESTAMP, notes VARCHAR, str_narrative VARCHAR)""")
    for name, df in out.items():
        df = df.copy()
        for c in df.columns:
            if isinstance(df[c].dtype, pd.StringDtype):
                df[c] = df[c].astype(object)
        con.register("_df", df)
        con.execute(f"CREATE TABLE {name} AS SELECT * FROM _df")
        con.unregister("_df")
        for c in df.columns[df.isna().all()]:        # all-null columns get a usable type for later writes
            con.execute(f'ALTER TABLE {name} ALTER "{c}" TYPE VARCHAR')
    con.close()
    Path(f"{DB_PATH}.wal").unlink(missing_ok=True)       # a stale WAL from a running API would not match
    tmp.replace(DB_PATH)
    _log(f"done in {time.time() - t0:.0f}s - PR-AUC {metrics['pr_auc']:.3f}, {len(alerts)} alerts, "
         f"{int((scores.risk_band.isin(['CRITICAL', 'HIGH'])).sum())} high-risk accounts")
    return DB_PATH


def drift(con_q, group: str, a: dt.date, b: dt.date, features: list[str], psi_warn: float, psi_alert: float):
    da = con_q(f"SELECT * FROM fs_fg_{group} WHERE as_of_date = DATE '{a}'")
    db = con_q(f"SELECT * FROM fs_fg_{group} WHERE as_of_date = DATE '{b}'")
    rows = []
    for f in features:
        if f not in da or f not in db:
            continue
        v = psi(da[f].astype(float).values, db[f].astype(float).values)
        rows.append(dict(feature=f, psi=round(v, 4), mean_a=float(da[f].astype(float).mean()),
                         mean_b=float(db[f].astype(float).mean()),
                         status="ALERT" if v >= psi_alert else "WARN" if v >= psi_warn else "OK"))
    return sorted(rows, key=lambda r: -r["psi"])


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--scale", default=None)
    ap.add_argument("--seed", type=int, default=None)
    a = ap.parse_args()
    build(a.scale, a.seed)
