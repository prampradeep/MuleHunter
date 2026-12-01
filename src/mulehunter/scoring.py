"""Batch scoring of the online feature store -> mule_scores (Iceberg) -> capacity-based alerts."""
from __future__ import annotations

import datetime as dt
import json
import uuid
from pathlib import Path

import numpy as np
import pandas as pd

from .config import load_config, project_path
from .explain import ReasonCoder, tree_shap
from .trino_client import TrinoClient


def risk_band(p: float, bands: dict) -> str:
    for name, thr in sorted(bands.items(), key=lambda kv: -kv[1]):
        if p >= thr:
            return name
    return "LOW"


class MuleScorer:
    """Loads the exported champion (model/artifacts) - same code path as the Cloudera AI model endpoint."""

    def __init__(self, artifact_dir: str | Path | None = None):
        import xgboost as xgb

        cfg = load_config()
        d = Path(artifact_dir or project_path(cfg["model"]["artifact_dir"]))
        meta = json.loads((d / "model_meta.json").read_text())
        self.meta = meta
        self.features = meta["features"]
        self.model = xgb.XGBClassifier()
        self.model.load_model(str(d / "model.json"))
        self.booster = self.model.get_booster()
        self.bands = meta.get("risk_bands") or cfg["model"]["risk_bands"]
        self.coder = ReasonCoder(meta["feature_meta"], meta["typologies"])

    def score(self, X: pd.DataFrame, top_k: int = 5) -> pd.DataFrame:
        X = X[self.features].astype(float)
        p = self.model.predict_proba(X)[:, 1]
        shap, _ = tree_shap(self.booster, X)
        recs = []
        for i in range(len(X)):
            mix = self.coder.typology_mix(shap[i], X.columns)
            recs.append(dict(mule_probability=float(p[i]), risk_band=risk_band(float(p[i]), self.bands),
                             top_reasons=self.coder.explain_row(shap[i], X.iloc[i], top_k),
                             typology_mix=mix, primary_typology=self.coder.primary_typology(mix)))
        return pd.DataFrame(recs, index=X.index)


def batch_score(tc: TrinoClient, scorer: MuleScorer, score_date: dt.date | None = None,
                verbose: bool = True) -> pd.DataFrame:
    online = tc.query_df(f"""
        SELECT o.*, a.bank_code FROM {tc.fq('fs_online_account_features')} o
        JOIN {tc.fq('accounts')} a ON a.account_id = o.account_id""")
    known = set(tc.query_df(f"""SELECT account_id FROM {tc.fq('mule_labels')} GROUP BY account_id
                                HAVING max_by(label, label_ts) = 1""").account_id)
    res = scorer.score(online)
    score_date = score_date or dt.date.today()
    out = pd.DataFrame(dict(
        account_id=online.account_id, bank_code=online.bank_code, score_date=score_date,
        features_as_of=pd.to_datetime(online.features_as_of).dt.date,
        model_name=scorer.meta["model_name"], model_version=str(scorer.meta["model_version"]),
        mule_probability=res.mule_probability.round(6), risk_band=res.risk_band,
        primary_typology=res.primary_typology,
        top_reasons=[json.dumps(r) for r in res.top_reasons],
        typology_mix=[json.dumps(m) for m in res.typology_mix],
        is_known_mule=online.account_id.isin(known)))
    out["score_rank"] = out.mule_probability.rank(ascending=False, method="first").astype("int64")
    out["scored_at"] = pd.Timestamp.now(tz="Asia/Kolkata")
    tc.execute(f"DELETE FROM {tc.fq('mule_scores')} WHERE score_date = DATE '{score_date}'")
    tc.insert_df("mule_scores", out)
    if verbose:
        print(f"  scored {len(out):,} accounts -> mule_scores (score_date={score_date}); "
              f"bands: {out.risk_band.value_counts().to_dict()}")
    return out


def create_alerts(tc: TrinoClient, scores: pd.DataFrame, capacity: int, min_probability: float = 0.35,
                  verbose: bool = True) -> pd.DataFrame:
    """Top-N new suspects by score (capacity-based), skipping known mules and accounts with an open alert."""
    open_alerts = set(tc.query_df(f"""SELECT account_id FROM {tc.fq('alerts')}
                                      WHERE status IN ('OPEN', 'IN_REVIEW')""").account_id)
    cand = scores[~scores.is_known_mule & ~scores.account_id.isin(open_alerts)
                  & (scores.mule_probability >= min_probability)]
    cand = cand.sort_values("mule_probability", ascending=False).head(capacity)
    now = pd.Timestamp.now(tz="Asia/Kolkata")
    alerts = pd.DataFrame(dict(
        alert_id=[f"ALT-{now:%Y%m%d}-{uuid.uuid4().hex[:6].upper()}" for _ in range(len(cand))],
        account_id=cand.account_id.values, bank_code=cand.bank_code.values, created_ts=now,
        score_date=cand.score_date.values, mule_probability=cand.mule_probability.values,
        risk_band=cand.risk_band.values, primary_typology=cand.primary_typology.values,
        top_reasons=cand.top_reasons.values, model_version=cand.model_version.values,
        status="OPEN", assigned_to=None, updated_ts=now))
    tc.insert_df("alerts", alerts)
    if verbose:
        print(f"  created {len(alerts)} alerts (capacity {capacity}, min p={min_probability})")
    return alerts
