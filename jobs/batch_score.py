"""Cloudera AI Job: score every account from the online feature store and raise capacity-based alerts."""
import argparse
import datetime as dt
import os
import sys

try:
    _ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
except NameError:                                   # Cloudera AI may exec the file without __file__
    _ROOT = os.environ.get("MH_HOME", "/home/cdsw")
sys.path.insert(0, os.path.join(_ROOT, "src"))

from mulehunter.config import load_config  # noqa: E402
from mulehunter.scoring import MuleScorer, batch_score, create_alerts  # noqa: E402
from mulehunter.trino_client import TrinoClient  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--score-date", help="YYYY-MM-DD (default: features_as_of of the online store)")
    a = ap.parse_args()
    cfg = load_config()
    tc = TrinoClient()
    score_date = (dt.date.fromisoformat(a.score_date) if a.score_date else
                  tc.scalar(f"SELECT max(features_as_of) FROM {tc.fq('fs_online_account_features')}"))
    scores = batch_score(tc, MuleScorer(), score_date)
    create_alerts(tc, scores, int(cfg["model"]["alert_capacity_per_day"]))


if __name__ == "__main__":
    main()
