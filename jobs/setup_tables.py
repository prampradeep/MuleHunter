"""Cloudera AI Job: create the Iceberg schema, raw/ops tables and feature-store tables (idempotent)."""
import os
import sys

try:
    _ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
except NameError:                                   # Cloudera AI may exec the file without __file__
    _ROOT = os.environ.get("MH_HOME", "/home/cdsw")
sys.path.insert(0, os.path.join(_ROOT, "src"))

from mulehunter.feature_store import IcebergFeatureStore  # noqa: E402
from mulehunter.trino_client import TrinoClient  # noqa: E402

tc = TrinoClient()
tc.run_sql_file("sql/01_create_schema_tables.sql")
fs = IcebergFeatureStore(tc)
fs.create_tables()
print("feature registry rows:", fs.sync_registry())
