"""Cloudera AI Model endpoint: real-time mule scoring with reason codes.

Deploy (notebook 07 or UI): File = model/predict.py, Function = predict.
Request examples:
    {"account_id": "11013000049441"}                  -> features fetched from the Iceberg online store via Trino
    {"features": {"pass_through_ratio_30d": 0.98, ...}} -> score a supplied vector (missing features = 0)
    optional: "top_k": 5
Response: mule_probability, risk_band, primary_typology, typology_mix, reasons[], model_version, latency_ms
"""
import os
import sys
import time

try:
    ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
except NameError:                                   # Cloudera AI may exec the file without __file__
    ROOT = os.environ.get("MH_HOME", "/home/cdsw")
sys.path.insert(0, os.path.join(ROOT, "src"))

import pandas as pd  # noqa: E402

from mulehunter.scoring import MuleScorer  # noqa: E402

SCORER = MuleScorer()                               # reads model.artifact_dir from config/config.yaml
_TC = None


def _trino():
    global _TC
    if _TC is None:
        from mulehunter.trino_client import TrinoClient
        _TC = TrinoClient()
    return _TC


def predict(args):
    t0 = time.time()
    top_k = int(args.get("top_k", 5))
    features_as_of, account_id = None, args.get("account_id")
    if "features" in args:
        X = pd.DataFrame([{f: float(args["features"].get(f, 0.0) or 0.0) for f in SCORER.features}])
        source = "request"
    elif account_id:
        acc = str(account_id).replace("'", "")
        tc = _trino()
        X = tc.query_df(f"SELECT * FROM {tc.fq('fs_online_account_features')} WHERE account_id = '{acc}'")
        if X.empty:
            return {"error": f"account {acc} not found in online feature store"}
        features_as_of = str(X.features_as_of.iloc[0])
        source = "iceberg_online_store"
    else:
        return {"error": "pass either 'account_id' or 'features'"}
    r = SCORER.score(X, top_k=top_k).iloc[0]
    return {
        "account_id": account_id,
        "mule_probability": round(float(r.mule_probability), 6),
        "risk_band": r.risk_band,
        "primary_typology": r.primary_typology,
        "typology_mix": r.typology_mix,
        "reasons": r.top_reasons,
        "features_as_of": features_as_of,
        "feature_source": source,
        "model_name": SCORER.meta["model_name"],
        "model_version": str(SCORER.meta["model_version"]),
        "latency_ms": round((time.time() - t0) * 1000, 1),
    }
