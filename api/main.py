"""MuleHunter API (FastAPI) - serves the React Command Center.

    uvicorn api.main:app --reload --port 8000        # dev (web/ runs on Vite and proxies /api)
    python app/launch_web.py                         # one port: API + built web/dist (Cloudera AI Application)

Local demo mode (default without TRINO_HOST) reads data/local/mulehunter.duckdb, built on first start.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import time
import uuid
from pathlib import Path

import numpy as np
import pandas as pd
import yaml
from fastapi import FastAPI, HTTPException
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import assist
from .db import ROOT, get_backend
from .trail import network as expand_network
from .trail import trace

from mulehunter import llm  # noqa: E402  (path set up by .db)
from mulehunter.config import load_config  # noqa: E402

CFG = load_config()
REGISTRY = yaml.safe_load((ROOT / CFG["feature_store"]["registry_file"]).read_text())
TYPOLOGIES: dict = REGISTRY["typologies"]
TYPOLOGY_BY_LABEL = {v: k for k, v in TYPOLOGIES.items()}
FEATURE_META = {f["name"]: dict(f, group=g) for g, s in REGISTRY["groups"].items() for f in s["features"]}

app = FastAPI(title="MuleHunter API", version="2.0")
app.add_middleware(GZipMiddleware, minimum_size=2000)


# ------------------------------------------------------------------ helpers
def db():
    return get_backend()


def rows(df: pd.DataFrame) -> list[dict]:
    return json.loads(df.to_json(orient="records", date_format="iso", date_unit="s"))


def clean(obj):
    """JSON-safe: numpy scalars, NaN and timestamps."""
    return json.loads(json.dumps(obj, default=_default))


def _default(o):
    if isinstance(o, (pd.Timestamp, dt.datetime, dt.date)):
        return None if pd.isna(o) else o.isoformat()
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, np.floating):
        return None if np.isnan(o) else float(o)
    if isinstance(o, np.bool_):
        return bool(o)
    return str(o)


def parse(s, default=None):
    try:
        return json.loads(s) if isinstance(s, str) else (s if s is not None else default)
    except ValueError:
        return default


def safe_id(x: str) -> str:
    return "".join(ch for ch in str(x) if ch.isalnum() or ch in "-_@:.")


_cache: dict = {}


def cached(key: str, fn, ttl: int = 120):
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    val = fn()
    _cache[key] = (time.time(), val)
    return val


def invalidate():
    _cache.clear()


def latest_score_date():
    def f():
        d = db().q(f"SELECT max(score_date) AS d FROM {db().fq('mule_scores')}")
        return None if d.empty or pd.isna(d.d.iloc[0]) else pd.Timestamp(d.d.iloc[0]).date()
    return cached("sd", f)


def ground_truth() -> pd.DataFrame:
    """Simulation answer key (demo only). Empty when the table is absent or denied by Ranger."""
    def f():
        try:
            return db().q(f"SELECT account_id, ring_id, layer, primary_typology AS gt_typology, fraud_category "
                          f"FROM {db().fq('gt_mule_accounts')}")
        except Exception:  # noqa: BLE001
            return pd.DataFrame(columns=["account_id", "ring_id", "layer", "gt_typology", "fraud_category"])
    return cached("gt", f, ttl=3600)


def bank_names() -> dict:
    return cached("banks", lambda: dict(db().q(
        f"SELECT bank_code, bank_name FROM {db().fq('bank_master')}").values.tolist()), ttl=3600)


# ------------------------------------------------------------------ meta
@app.get("/api/meta")
def meta():
    b = db()
    return clean(dict(
        mode=b.mode, source=b.label, score_date=latest_score_date(), llm=llm.is_configured(),
        endpoint=bool(CFG["model_endpoint"].get("url")), analyst=os.environ.get("HADOOP_USER_NAME", "fru.analyst"),
        typologies=TYPOLOGIES, banks=bank_names(), risk_bands=CFG["model"]["risk_bands"],
        alert_capacity=CFG["model"]["alert_capacity_per_day"]))


@app.get("/api/health")
def health():
    """Deployment check: backend reachable and the scored tables exist."""
    try:
        sd = latest_score_date()
        return dict(ok=True, mode=db().mode, score_date=str(sd) if sd else None)
    except Exception as e:  # noqa: BLE001
        return dict(ok=False, mode=getattr(_backend_or_none(), "mode", None), error=str(e)[:500])


def _backend_or_none():
    try:
        return db()
    except Exception:  # noqa: BLE001
        return None


@app.get("/api/search")
def search(q: str):
    s = safe_id(q)
    if len(s) < 3:
        return []
    b = db()
    return rows(b.q(f"""SELECT a.account_id, a.bank_code, c.full_name, s.risk_band
                         FROM {b.fq('accounts')} a JOIN {b.fq('customers')} c ON c.customer_id = a.customer_id
                         LEFT JOIN {b.fq('mule_scores')} s ON s.account_id = a.account_id
                              AND s.score_date = (SELECT max(score_date) FROM {b.fq('mule_scores')})
                         WHERE a.account_id LIKE '%{s}%' OR lower(c.full_name) LIKE '%{s.lower()}%'
                         ORDER BY s.mule_probability DESC NULLS LAST LIMIT 8"""))


# ------------------------------------------------------------------ overview
@app.get("/api/overview")
def overview(reveal: bool = False):
    b, sd = db(), latest_score_date()

    def kpis():
        return b.q(f"""
            SELECT (SELECT count(*) FROM {b.fq('accounts')}) AS accounts,
                   (SELECT count(*) FROM {b.fq('transactions')}) AS transactions,
                   (SELECT count(*) FROM {b.fq('ncrp_complaints')}) AS complaints,
                   (SELECT sum(CAST(amount_lost AS double)) FROM {b.fq('ncrp_complaints')}) AS reported_loss,
                   (SELECT count(DISTINCT account_id) FROM {b.fq('mule_labels')} WHERE label = 1) AS confirmed,
                   (SELECT count(*) FROM {b.fq('alerts')} WHERE status IN ('OPEN', 'IN_REVIEW')) AS open_alerts,
                   (SELECT count(*) FROM {b.fq('alerts')} WHERE status = 'CLOSED_MULE') AS closed_mule,
                   (SELECT count(*) FROM {b.fq('alerts')} WHERE status = 'CLOSED_FALSE_POSITIVE') AS closed_fp
        """).iloc[0].to_dict()

    k = cached("kpi", kpis, ttl=30)
    out = dict(kpis=k, score_date=sd)
    if sd is None:
        return clean(out)
    scores = cached("scores", lambda: b.q(
        f"SELECT account_id, bank_code, mule_probability, risk_band, primary_typology, typology_mix, is_known_mule "
        f"FROM {b.fq('mule_scores')} WHERE score_date = DATE '{sd}'"))
    bn = bank_names()
    bands = scores.groupby(["bank_code", "risk_band"]).size().unstack(fill_value=0)
    out["bands_by_bank"] = [dict(bank_code=bc, bank_name=bn.get(bc, bc),
                                 **{band: int(bands.loc[bc].get(band, 0)) for band in ["CRITICAL", "HIGH", "MEDIUM", "LOW"]})
                            for bc in bands.index]
    hr = scores[scores.risk_band.isin(["CRITICAL", "HIGH"])]
    mix: dict[str, float] = {}
    for m in hr.typology_mix:
        for t, v in (parse(m, {}) or {}).items():
            mix[t] = mix.get(t, 0.0) + v
    tot = sum(mix.values()) or 1
    out["pattern_mix"] = sorted([dict(code=t, label=TYPOLOGIES.get(t, t), share=round(v / tot, 4))
                                 for t, v in mix.items()], key=lambda r: -r["share"])
    new = hr[~hr.is_known_mule.astype(bool)]
    disc = dict(high_risk=int(len(hr)), not_yet_confirmed=int(len(new)),
                already_confirmed=int(hr.is_known_mule.astype(bool).sum()), scored=int(len(scores)))
    if reveal:
        gt = ground_truth()
        hidden = scores[~scores.is_known_mule.astype(bool) & scores.account_id.isin(gt.account_id)]
        disc.update(true_mules_in_new=int(new.account_id.isin(gt.account_id).sum()),
                    hidden_total=int(len(hidden)))
    out["discovery"] = disc
    out["complaints_daily"] = rows(cached("cmp_daily", lambda: b.q(f"""
        SELECT {b.day('reported_ts')} AS day, fraud_category, count(*) AS complaints,
               sum(CAST(amount_lost AS double)) AS lost
        FROM {b.fq('ncrp_complaints')} GROUP BY 1, 2 ORDER BY 1""")))
    out["cash_out_cities"] = rows(cached("atm", lambda: b.q(f"""
        SELECT t.location_city AS city, count(*) AS withdrawals, sum(CAST(t.amount AS double)) AS cash
        FROM {b.fq('transactions')} t JOIN {b.fq('mule_scores')} s
          ON s.account_id = t.account_id AND s.score_date = DATE '{sd}' AND s.risk_band IN ('CRITICAL', 'HIGH')
        WHERE t.channel = 'ATM' GROUP BY 1 ORDER BY cash DESC LIMIT 10""")))
    out["top_alerts"] = rows(b.q(f"""
        SELECT a.alert_id, a.account_id, a.bank_code, a.mule_probability, a.risk_band, a.primary_typology
        FROM {b.fq('alerts')} a WHERE a.status IN ('OPEN', 'IN_REVIEW')
        ORDER BY a.mule_probability DESC LIMIT 5"""))
    return clean(out)


# ------------------------------------------------------------------ alerts
@app.get("/api/alerts")
def alerts(reveal: bool = False):
    b = db()
    df = b.q(f"""SELECT a.alert_id, a.account_id, a.bank_code, a.created_ts, a.mule_probability, a.risk_band,
                        a.primary_typology, a.top_reasons, a.status, a.assigned_to, a.model_version,
                        c.full_name, c.occupation, c.kyc_type, acc.account_status, acc.open_date
                 FROM {b.fq('alerts')} a
                 JOIN {b.fq('accounts')} acc ON acc.account_id = a.account_id
                 JOIN {b.fq('customers')} c ON c.customer_id = acc.customer_id
                 ORDER BY a.mule_probability DESC""")
    df["reasons"] = df.top_reasons.map(lambda s: [r["reason"] for r in (parse(s, []) or [])[:3]])
    df = df.drop(columns=["top_reasons"])
    df["bank_name"] = df.bank_code.map(bank_names())
    if reveal:
        gt = ground_truth()
        df["ground_truth"] = df.account_id.map(dict(zip(gt.account_id, gt.gt_typology))).fillna("Genuine customer")
    return rows(df)


# ------------------------------------------------------------------ account 360
@app.get("/api/accounts/{account_id}")
def account(account_id: str, reveal: bool = False):
    b, acc, sd = db(), safe_id(account_id), latest_score_date()
    prof = b.q(f"""SELECT a.*, c.full_name, c.gender, c.age, c.occupation, c.persona, c.annual_income, c.kyc_type,
                          c.kyc_risk_category, c.onboarding_channel, c.city, c.state, c.pan_number, c.mobile_number,
                          bm.bank_name
                   FROM {b.fq('accounts')} a JOIN {b.fq('customers')} c ON c.customer_id = a.customer_id
                   JOIN {b.fq('bank_master')} bm ON bm.bank_code = a.bank_code
                   WHERE a.account_id = '{acc}'""")
    if prof.empty:
        raise HTTPException(404, "Account not found")
    p = rows(prof)[0]
    for k in ("pan_number", "mobile_number"):
        if p.get(k):
            p[k] = "•" * (len(str(p[k])) - 4) + str(p[k])[-4:]
    score = b.q(f"SELECT * FROM {b.fq('mule_scores')} WHERE account_id = '{acc}' AND score_date = DATE '{sd}'") \
        if sd else pd.DataFrame()
    s = None
    if len(score):
        r = score.iloc[0]
        s = dict(mule_probability=float(r.mule_probability), risk_band=r.risk_band, rank=int(r.score_rank),
                 primary_typology=r.primary_typology, model_version=r.model_version, features_as_of=r.features_as_of,
                 is_known_mule=bool(r.is_known_mule), scored_at=r.scored_at,
                 reasons=[dict(x, group=FEATURE_META.get(x["feature"], {}).get("group"),
                               typology_label=TYPOLOGIES.get(x.get("typology"), x.get("typology")),
                               description=FEATURE_META.get(x["feature"], {}).get("description"))
                          for x in parse(r.top_reasons, [])],
                 typology_mix=[dict(code=k, label=TYPOLOGIES.get(k, k), share=v)
                               for k, v in (parse(r.typology_mix, {}) or {}).items()])
    alert = b.q(f"""SELECT alert_id, status, assigned_to, created_ts FROM {b.fq('alerts')}
                    WHERE account_id = '{acc}' ORDER BY created_ts DESC LIMIT 1""")
    out = dict(profile=p, score=s, alert=rows(alert)[0] if len(alert) else None,
               total_scored=int(cached("n_scored", lambda: len(b.q(
                   f"SELECT account_id FROM {b.fq('mule_scores')} WHERE score_date = DATE '{sd}'"))) if sd else 0))
    if reveal:
        gt = ground_truth()
        g = gt[gt.account_id == acc]
        out["ground_truth"] = rows(g)[0] if len(g) else None
        out["ground_truth_checked"] = True
    return clean(out)


@app.get("/api/accounts/{account_id}/transactions")
def account_txns(account_id: str, days: int = 30):
    b, acc = db(), safe_id(account_id)
    hi = b.q(f"SELECT max(txn_date) AS d FROM {b.fq('transactions')} WHERE account_id = '{acc}'").d.iloc[0]
    if hi is None or pd.isna(hi):
        return dict(daily=[], recent=[], totals={})
    lo = pd.Timestamp(hi).date() - dt.timedelta(days=days)
    t = b.q(f"""SELECT txn_ts, txn_date, direction, CAST(amount AS double) AS amount, channel, txn_type,
                       counterparty_account_id, counterparty_bank_code, location_city,
                       CAST(balance_after AS double) AS balance_after, status
                FROM {b.fq('transactions')} WHERE account_id = '{acc}' AND txn_date >= DATE '{lo}'
                ORDER BY txn_ts DESC""")
    ok = t[t.status == "SUCCESS"]
    daily = (ok.assign(day=pd.to_datetime(ok.txn_date), cr=np.where(ok.direction == "CR", ok.amount, 0),
                       dr=np.where(ok.direction == "DR", ok.amount, 0))
             .groupby("day", as_index=False)[["cr", "dr"]].sum())
    daily["balance"] = ok.groupby(pd.to_datetime(ok.txn_date)).balance_after.last().reindex(daily.day).values
    totals = dict(credits=int((ok.direction == "CR").sum()), debits=int((ok.direction == "DR").sum()),
                  credit_amount=float(ok[ok.direction == "CR"].amount.sum()),
                  debit_amount=float(ok[ok.direction == "DR"].amount.sum()),
                  atm_amount=float(ok[ok.channel == "ATM"].amount.sum()),
                  distinct_senders=int(ok[ok.direction == "CR"].counterparty_account_id.nunique()),
                  failed=int((t.status != "SUCCESS").sum()))
    return clean(dict(daily=rows(daily), recent=rows(t.head(150)), totals=totals))


@app.get("/api/accounts/{account_id}/history")
def account_history(account_id: str):
    """How the account's risk signals evolved across weekly feature snapshots (feature-store time travel)."""
    b, acc = db(), safe_id(account_id)
    frames = []
    for g in REGISTRY["groups"]:
        try:
            frames.append(b.q(f"SELECT * FROM {b.fq('fs_fg_' + g)} WHERE account_id = '{acc}'")
                          .set_index("as_of_date").drop(columns=["account_id"], errors="ignore"))
        except Exception:  # noqa: BLE001 - group not materialised in this environment
            continue
    if not frames:
        return dict(dates=[], features=[])
    h = pd.concat(frames, axis=1).sort_index()
    h = h.loc[:, ~h.columns.duplicated()]
    feats = []
    for f in h.columns:
        if f not in FEATURE_META:
            continue
        vals = pd.to_numeric(h[f], errors="coerce")
        feats.append(dict(feature=f, description=FEATURE_META[f].get("description"),
                          typology=TYPOLOGIES.get(FEATURE_META[f]["typology"]), group=FEATURE_META[f]["group"],
                          values=[None if pd.isna(v) else round(float(v), 4) for v in vals]))
    return clean(dict(dates=[str(pd.Timestamp(d).date()) for d in h.index], features=feats))


@app.get("/api/accounts/{account_id}/devices")
def account_devices(account_id: str):
    b, acc = db(), safe_id(account_id)
    dev = b.q(f"""
        WITH mine AS (SELECT device_id, count(*) AS sessions, min(event_ts) AS first_seen, max(event_ts) AS last_seen,
                             count(DISTINCT ip_address) AS ips,
                             count_if(ip_type IN ('VPN', 'HOSTING')) AS vpn_sessions
                      FROM {b.fq('device_sessions')} WHERE account_id = '{acc}' GROUP BY device_id),
             shared AS (SELECT s.device_id, count(DISTINCT s.account_id) - 1 AS other_accounts,
                               count(DISTINCT a.bank_code) AS banks
                        FROM {b.fq('device_sessions')} s JOIN {b.fq('accounts')} a ON a.account_id = s.account_id
                        WHERE s.device_id IN (SELECT device_id FROM mine) GROUP BY s.device_id)
        SELECT m.*, sh.other_accounts, sh.banks, d.device_model, d.os, d.is_rooted, d.is_emulator, d.app_tamper_flag
        FROM mine m JOIN shared sh ON sh.device_id = m.device_id
        LEFT JOIN {b.fq('devices')} d ON d.device_id = m.device_id ORDER BY sh.other_accounts DESC, m.sessions DESC""")
    events = b.q(f"""SELECT event_type, count(*) AS n FROM {b.fq('device_sessions')}
                     WHERE account_id = '{acc}' GROUP BY 1 ORDER BY 2 DESC""")
    ips = b.q(f"""SELECT ip_type, count(*) AS n FROM {b.fq('device_sessions')}
                  WHERE account_id = '{acc}' GROUP BY 1 ORDER BY 2 DESC""")
    return clean(dict(devices=rows(dev), events=rows(events), ip_types=rows(ips)))


@app.get("/api/accounts/{account_id}/actions")
def account_actions(account_id: str):
    b, acc = db(), safe_id(account_id)
    return rows(b.q(f"""SELECT action_id, action_ts, action_type, action_by, notes,
                               CASE WHEN str_narrative IS NULL THEN false ELSE true END AS has_str
                        FROM {b.fq('case_actions')} WHERE account_id = '{acc}' ORDER BY action_ts DESC"""))


class Action(BaseModel):
    action: str
    notes: str = ""
    alert_id: str | None = None
    analyst: str = "fru.analyst"
    str_narrative: str | None = None


ACTIONS = {"CONFIRM_MULE", "FALSE_POSITIVE", "LIEN_MARKED", "DEBIT_FREEZE", "STR_FILED", "NOTE", "START_REVIEW"}


def record_action(account_id: str, a: Action):
    if a.action not in ACTIONS:
        raise HTTPException(400, f"unknown action {a.action}")
    b, acc = db(), safe_id(account_id)
    now = pd.Timestamp.now(tz="Asia/Kolkata")
    b.insert_df("case_actions", pd.DataFrame([dict(
        action_id=f"ACT-{uuid.uuid4().hex[:10].upper()}", alert_id=a.alert_id, account_id=acc, action_type=a.action,
        action_by=a.analyst, action_ts=now, notes=a.notes, str_narrative=a.str_narrative)]))
    if a.action in ("CONFIRM_MULE", "FALSE_POSITIVE"):
        b.insert_df("mule_labels", pd.DataFrame([dict(
            account_id=acc, label=1 if a.action == "CONFIRM_MULE" else 0, label_ts=now,
            label_source="INVESTIGATOR_FEEDBACK", confirmed_by=a.analyst, label_date=now.date())]))
        status = "CLOSED_MULE" if a.action == "CONFIRM_MULE" else "CLOSED_FALSE_POSITIVE"
        b.execute(f"UPDATE {b.fq('alerts')} SET status = '{status}', updated_ts = {b.now()} "
                  f"WHERE account_id = '{acc}' AND status IN ('OPEN', 'IN_REVIEW')")
    elif a.action == "START_REVIEW":
        b.execute(f"UPDATE {b.fq('alerts')} SET status = 'IN_REVIEW', assigned_to = '{safe_id(a.analyst)}', "
                  f"updated_ts = {b.now()} WHERE account_id = '{acc}' AND status = 'OPEN'")
    elif a.action in ("LIEN_MARKED", "DEBIT_FREEZE"):
        b.execute(f"UPDATE {b.fq('accounts')} SET account_status = "
                  f"'{'LIEN_MARKED' if a.action == 'LIEN_MARKED' else 'FROZEN'}' WHERE account_id = '{acc}'")


@app.post("/api/accounts/{account_id}/actions")
def post_action(account_id: str, a: Action):
    record_action(account_id, a)
    invalidate()
    return dict(ok=True)


_scorer = None


@app.post("/api/accounts/{account_id}/rescore")
def rescore(account_id: str):
    """Real-time score: Cloudera AI model endpoint if configured, else the same scorer code in-process."""
    global _scorer
    acc = safe_id(account_id)
    t0 = time.time()
    ep = CFG["model_endpoint"]
    if ep.get("url") and ep.get("access_key"):
        import requests
        headers = {"Authorization": f"Bearer {ep['api_key']}"} if ep.get("api_key") else {}
        r = requests.post(ep["url"], json={"accessKey": ep["access_key"], "request": {"account_id": acc}},
                          headers=headers, timeout=30, verify=CFG["trino"].get("verify", True))
        r.raise_for_status()
        out = r.json().get("response", r.json())
        out["served_by"] = "Cloudera AI model endpoint"
    else:
        from mulehunter.scoring import MuleScorer
        b = db()
        if b.mode == "local":
            from .local_build import MODEL_DIR
            _scorer = _scorer or MuleScorer(MODEL_DIR)
            sd = latest_score_date()
            X = None
            for g in REGISTRY["groups"]:
                part = b.q(f"SELECT * FROM fs_fg_{g} WHERE account_id = '{acc}' AND as_of_date = DATE '{sd}'")
                X = part if X is None else X.merge(part, on=["account_id", "as_of_date"])
        else:
            _scorer = _scorer or MuleScorer()
            X = b.q(f"SELECT * FROM {b.fq('fs_online_account_features')} WHERE account_id = '{acc}'")
        if X is None or X.empty:
            raise HTTPException(404, "No features for account")
        r = _scorer.score(X).iloc[0]
        out = dict(mule_probability=float(r.mule_probability), risk_band=r.risk_band,
                   primary_typology=r.primary_typology, served_by="In-process scorer (same code as the endpoint)")
    out["latency_ms"] = round((time.time() - t0) * 1000)
    return clean(out)


class NarrativeReq(BaseModel):
    kind: str = "summary"


@app.post("/api/accounts/{account_id}/narrative")
def make_narrative(account_id: str, req: NarrativeReq):
    acc = safe_id(account_id)
    a = account(acc)
    tx = account_txns(acc)
    dv = account_devices(acc)
    p = a["profile"]
    ev = dict(account=dict(account_id=acc, **{k: p.get(k) for k in (
                  "bank_name", "account_type", "open_date", "occupation", "age", "kyc_type", "onboarding_channel",
                  "annual_income", "branch_city")}),
              score=None if not a["score"] else {k: a["score"][k] for k in
                                                ("mule_probability", "risk_band", "primary_typology")},
              reasons=(a["score"] or {}).get("reasons", []), transactions=tx["totals"],
              shared_devices=int(max((d.get("other_accounts") or 0 for d in dv["devices"]), default=0)))
    try:
        return assist.narrative(req.kind, ev)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"LLM call failed: {e}") from e


# ------------------------------------------------------------------ network
@app.get("/api/network")
def network(seed: str, hops: int = 2, max_nodes: int = 120, days: int = 30, reveal: bool = False):
    b, sd = db(), latest_score_date()
    seeds = [safe_id(s) for s in seed.split(",") if safe_id(s)]
    hi = pd.Timestamp(b.q(f"SELECT max(txn_date) AS d FROM {b.fq('transactions')}").d.iloc[0]).date()
    lo = hi - dt.timedelta(days=days)
    net = expand_network(b, seeds, hops=min(hops, 3), start=lo, end=hi + dt.timedelta(days=1),
                         max_nodes=min(max_nodes, 300))
    ids = net["accounts"]
    id_list = ", ".join(f"'{a}'" for a in ids)
    info = b.q(f"""SELECT a.account_id, a.bank_code, a.account_status, c.full_name, c.occupation,
                          s.mule_probability, s.risk_band, s.primary_typology,
                          EXISTS (SELECT 1 FROM {b.fq('mule_labels')} l
                                  WHERE l.account_id = a.account_id AND l.label = 1) AS known_mule
                   FROM {b.fq('accounts')} a JOIN {b.fq('customers')} c ON c.customer_id = a.customer_id
                   LEFT JOIN {b.fq('mule_scores')} s ON s.account_id = a.account_id AND s.score_date = DATE '{sd}'
                   WHERE a.account_id IN ({id_list})""")
    info["bank_name"] = info.bank_code.map(bank_names())
    info["seed"] = info.account_id.isin(seeds)
    if reveal:
        gt = ground_truth()
        info["ground_truth"] = info.account_id.map(dict(zip(gt.account_id, gt.ring_id)))
    # communities on the visible subgraph for "colour by ring"
    import networkx as nx
    G = nx.Graph()
    G.add_nodes_from(ids)
    me = net["money_edges"]
    for r in me.itertuples() if len(me) else []:
        G.add_edge(r.src, r.dst, weight=float(r.amount))
    dl = net["device_links"]
    if len(dl):
        for _, grp in dl.groupby("device_id"):
            accs = list(grp.account_id)
            for i in range(1, len(accs)):
                G.add_edge(accs[0], accs[i], weight=1.0)
    comm = {}
    if G.number_of_edges():
        for cid, members in enumerate(sorted(nx.community.louvain_communities(G, seed=7), key=len, reverse=True)):
            for m in members:
                comm[m] = cid
    info["community"] = info.account_id.map(comm).fillna(-1).astype(int)
    device_edges = []
    if len(dl):
        for dev_id, grp in dl.groupby("device_id"):
            accs = sorted(grp.account_id)
            for i in range(1, len(accs)):
                device_edges.append(dict(src=accs[0], dst=accs[i], device_id=dev_id))
    return clean(dict(nodes=rows(info), money_edges=rows(me) if len(me) else [], device_edges=device_edges,
                      window=dict(start=lo, end=hi)))


# ------------------------------------------------------------------ money trail
@app.get("/api/complaints")
def complaints():
    b = db()
    df = cached("complaints", lambda: b.q(f"""
        SELECT complaint_id, fraud_category, CAST(amount_lost AS double) AS amount_lost, reported_ts, victim_state,
               reporting_channel, complaint_status, txn_count
        FROM {b.fq('ncrp_complaints')} ORDER BY amount_lost DESC LIMIT 300"""))
    return rows(df)


@app.get("/api/trail/{complaint_id}")
def trail(complaint_id: str, max_hops: int = 5, window_hours: int = 48):
    try:
        return clean(trace(db(), safe_id(complaint_id), max_hops=max_hops, hop_window_hours=window_hours))
    except KeyError as e:
        raise HTTPException(404, "Complaint not found") from e


class LienReq(BaseModel):
    accounts: list[str]
    complaint_id: str
    analyst: str = "fru.analyst"


@app.post("/api/trail/lien")
def lien(req: LienReq):
    for a in req.accounts:
        record_action(a, Action(action="LIEN_MARKED", analyst=req.analyst,
                                notes=f"Lien from money trail of NCRP complaint {safe_id(req.complaint_id)}"))
    invalidate()
    return dict(ok=True, count=len(req.accounts))


# ------------------------------------------------------------------ feature store & model trust
@app.get("/api/trust/registry")
def registry():
    b = db()
    reg = b.q(f"SELECT * FROM {b.fq('fs_feature_registry')} ORDER BY feature_group, feature_name")
    reg["typology_label"] = reg.typology.map(TYPOLOGIES)
    groups = {g: s.get("description", "") for g, s in REGISTRY["groups"].items()}
    return clean(dict(features=rows(reg), groups=groups))


@app.get("/api/trust/lineage")
def lineage():
    b = db()
    return rows(b.q(f"""SELECT feature_group, as_of_date, snapshot_id, row_count, dq_status, definition_hash,
                               duration_sec, materialized_at, materialized_by
                        FROM {b.fq('fs_materialization_log')} ORDER BY as_of_date, feature_group"""))


@app.get("/api/trust/drift")
def drift(group: str = "txn_behaviour", a: str | None = None, b_: str | None = None):
    from mulehunter.feature_store import psi

    b = db()
    g = safe_id(group)
    dates = sorted({pd.Timestamp(d).date() for d in b.q(
        f"SELECT DISTINCT as_of_date FROM {b.fq('fs_fg_' + g)}").as_of_date})
    if len(dates) < 2:
        return dict(dates=[str(d) for d in dates], rows=[])
    da_, db_ = (a or str(dates[0])), (b_ or str(dates[-1]))
    A = b.q(f"SELECT * FROM {b.fq('fs_fg_' + g)} WHERE as_of_date = DATE '{safe_id(da_)}'")
    B = b.q(f"SELECT * FROM {b.fq('fs_fg_' + g)} WHERE as_of_date = DATE '{safe_id(db_)}'")
    dq = CFG["feature_store"]["dq"]
    out = []
    for f in [c for c in A.columns if c in FEATURE_META]:
        v = psi(A[f].astype(float).values, B[f].astype(float).values)
        out.append(dict(feature=f, description=FEATURE_META[f].get("description"),
                        psi=round(float(v), 4), mean_a=float(A[f].astype(float).mean()),
                        mean_b=float(B[f].astype(float).mean()),
                        status="ALERT" if v >= float(dq["psi_alert"]) else "WARN" if v >= float(dq["psi_warn"]) else "OK"))
    return clean(dict(dates=[str(d) for d in dates], a=da_, b=db_, rows=sorted(out, key=lambda r: -r["psi"]),
                      thresholds=dict(warn=dq["psi_warn"], alert=dq["psi_alert"])))


@app.get("/api/trust/audit")
def audit():
    b = db()
    df = b.q(f"SELECT * FROM {b.fq('model_audit')} ORDER BY registered_at DESC")
    recs = rows(df)
    for r in recs:
        for k in ("metrics", "feature_snapshots", "feature_list"):
            r[k] = parse(r.get(k), r.get(k))
    return recs


# ------------------------------------------------------------------ ask the data
@app.get("/api/ask/catalog")
def ask_catalog():
    return dict(llm=llm.is_configured(), questions=[{k: v for k, v in c.items() if k != "sql"} for c in assist.CATALOG])


class AskReq(BaseModel):
    question: str | None = None
    catalog_id: str | None = None


@app.post("/api/ask")
def ask(req: AskReq):
    b = db()
    item = next((c for c in assist.CATALOG if c["id"] == req.catalog_id), None)
    source = "curated"
    if item is None and req.question:
        if llm.is_configured():
            try:
                sql = assist.nl_to_sql(b, req.question)
            except Exception as e:  # noqa: BLE001
                raise HTTPException(502, f"LLM call failed: {e}") from e
            source = "llm"
        else:
            item = assist.match_catalog(req.question)
            if item is None:
                return dict(ok=False, message="Free-form questions need an LLM connection (set LLM_BASE_URL and "
                                              "LLM_MODEL). Pick one of the prepared business questions instead.")
    if item is not None:
        sql = assist.render_catalog_sql(b, item)
    sql = "\n".join(line.rstrip() for line in sql.strip().splitlines())
    if not llm.is_safe_select(sql):
        return dict(ok=False, sql=sql, blocked=True,
                    message="Blocked: only a single read-only SELECT query is allowed.")
    try:
        df = b.q(sql)
    except Exception as e:  # noqa: BLE001
        return dict(ok=False, sql=sql, message=f"Query failed: {e}")
    return clean(dict(ok=True, sql=sql, source=source, question=item["question"] if item else req.question,
                      why=item.get("why") if item else None, columns=list(df.columns), rows=rows(df.head(500)),
                      total=len(df)))


# ------------------------------------------------------------------ static web build (single-port mode)
DIST = ROOT / "web" / "dist"
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        f = DIST / path
        return FileResponse(f if path and f.is_file() else DIST / "index.html")
