"""Cloudera AI Job: champion / challenger retraining.

Builds a fresh point-in-time training set (new labels from investigators and the I4C feed are picked up
automatically), trains a challenger, and promotes it (registry + model/artifacts) only if it beats the
current champion's cross-validated PR-AUC.  Redeploy the model endpoint afterwards (notebook 07).
"""
import argparse
import json
import os
import sys

try:
    _ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
except NameError:                                   # Cloudera AI may exec the file without __file__
    _ROOT = os.environ.get("MH_HOME", "/home/cdsw")
sys.path.insert(0, os.path.join(_ROOT, "src"))

from mulehunter import modeling, training  # noqa: E402
from mulehunter.config import load_config, project_path  # noqa: E402
from mulehunter.feature_store import IcebergFeatureStore  # noqa: E402
from mulehunter.trino_client import TrinoClient  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true", help="promote even if not better")
    a = ap.parse_args()
    cfg = load_config()
    tc = TrinoClient()
    fs = IcebergFeatureStore(tc)
    labels = tc.query_df(f"SELECT * FROM {tc.fq('mule_labels')}")
    accounts = tc.query_df(f"SELECT account_id, open_date FROM {tc.fq('accounts')}")
    dates = fs.materialized_dates("txn_behaviour")
    entities = modeling.build_entities(labels, accounts, dates[:-1] if len(dates) > 1 else dates)
    train_df, manifest = fs.get_training_set(entities)
    print(f"training set {manifest['training_set_id']}: {len(train_df)} rows, {manifest['positives']} mules")

    meta_path = project_path(cfg["model"]["artifact_dir"], "model_meta.json")
    current = json.loads(meta_path.read_text())["metrics"]["cv_pr_auc"] if meta_path.exists() else None
    # evaluate challenger without registering first
    res, _ = training.run_campaign(train_df, manifest, fs, feature_sets={"full_with_graph": list(fs.groups)},
                                   algos=("xgboost",))
    challenger = float(res.cv_pr_auc.iloc[0])
    print(f"champion cv_pr_auc={current}  challenger cv_pr_auc={challenger:.4f}")
    if a.force or current is None or challenger > current:
        training.train_champion(train_df, manifest, fs, tc)
        print("challenger promoted -> redeploy the model endpoint to serve it")
    else:
        print("champion retained")


if __name__ == "__main__":
    main()
