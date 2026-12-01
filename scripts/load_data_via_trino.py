"""Fallback loader (no CDE needed): generate data in the Cloudera AI session and INSERT it through Trino.

Good for the 'small' profile (~300k rows, a few minutes). For medium/large use the CDE job
(cde/jobs/01_generate_data.py), which writes Iceberg files in parallel with Spark.

    python scripts/load_data_via_trino.py --scale small
    python scripts/load_data_via_trino.py --from-parquet data/parquet   # load files made by the generator CLI
"""
import argparse
import os
import sys
import time
from pathlib import Path

try:
    _ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
except NameError:                                   # Cloudera AI may exec the file without __file__
    _ROOT = os.environ.get("MH_HOME", "/home/cdsw")
sys.path.insert(0, os.path.join(_ROOT, "src"))

import pandas as pd  # noqa: E402

from mulehunter.config import load_config  # noqa: E402
from mulehunter.datagen.generator import MuleDataGenerator, summarize  # noqa: E402
from mulehunter.trino_client import TrinoClient  # noqa: E402


def main():
    cfg = load_config()
    ap = argparse.ArgumentParser()
    ap.add_argument("--scale", default=cfg["data"]["scale"])
    ap.add_argument("--from-parquet")
    a = ap.parse_args()
    if a.from_parquet:
        tables = {p.stem: pd.read_parquet(p) for p in sorted(Path(a.from_parquet).glob("*.parquet"))}
    else:
        tables = MuleDataGenerator(a.scale, cfg["data"]["end_date"], int(cfg["data"]["seed"])).generate()
    print(summarize(tables))
    tc = TrinoClient()
    for name, df in tables.items():
        t0 = time.time()
        tc.execute(f"DELETE FROM {tc.fq(name)}")
        n = tc.insert_df(name, df)
        print(f"  {name:<22}{n:>10,} rows  {time.time() - t0:6.1f}s")


if __name__ == "__main__":
    main()
