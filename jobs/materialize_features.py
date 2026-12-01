"""Cloudera AI Job: incrementally materialise every feature group (WAP) and refresh the online store.

    python jobs/materialize_features.py              # only as_of dates not yet materialised
    python jobs/materialize_features.py --rebuild    # recompute the whole calendar (new Iceberg snapshots)
"""
import argparse
import os
import sys

try:
    _ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
except NameError:                                   # Cloudera AI may exec the file without __file__
    _ROOT = os.environ.get("MH_HOME", "/home/cdsw")
sys.path.insert(0, os.path.join(_ROOT, "src"))

from mulehunter.feature_store import IcebergFeatureStore  # noqa: E402
from mulehunter.graph_features import compute_graph_features, load_graph_inputs  # noqa: E402
from mulehunter.trino_client import TrinoClient  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rebuild", action="store_true")
    a = ap.parse_args()
    tc = TrinoClient()
    fs = IcebergFeatureStore(tc)
    fs.create_tables(verbose=False)
    fs.sync_registry()
    calendar = fs.snapshot_calendar()
    for group in fs.groups:
        done = set() if a.rebuild else set(fs.materialized_dates(group))
        todo = [d for d in calendar if d not in done]
        print(f"{group}: {len(todo)} as_of dates to materialise")
        for d in todo:
            if fs.groups[group]["source"] == "sql":
                fs.materialize(group, d)
            else:
                fs.materialize(group, d, df=compute_graph_features(load_graph_inputs(tc, d, fs.window_days)))
    fs.refresh_online()


if __name__ == "__main__":
    main()
