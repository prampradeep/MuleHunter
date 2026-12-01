"""Query backends for the API: DuckDB (local demo mode) or Trino on Iceberg (Cloudera).

Both expose the same small surface (q, execute, insert_df, fq, ts) so the API's SQL is written once.
Timestamps are returned as naive IST in both modes.
"""
from __future__ import annotations

import os
import sys
import threading
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from mulehunter.config import load_config  # noqa: E402

TZ = "Asia/Kolkata"


def _to_ist(df: pd.DataFrame) -> pd.DataFrame:
    """Normalise driver types: tz-aware timestamps -> naive IST, Decimal -> float, date objects -> datetime64."""
    import datetime as dt
    from decimal import Decimal

    for c in df.columns:
        if isinstance(df[c].dtype, pd.DatetimeTZDtype):
            df[c] = df[c].dt.tz_convert(TZ).dt.tz_localize(None)
        elif df[c].dtype == object:
            v = df[c].dropna()
            if v.empty:
                continue
            first = v.iloc[0]
            if isinstance(first, Decimal):
                df[c] = df[c].astype(float)
            elif isinstance(first, dt.datetime):
                s = pd.to_datetime(df[c], utc=True)
                df[c] = s.dt.tz_convert(TZ).dt.tz_localize(None)
            elif isinstance(first, dt.date):
                df[c] = pd.to_datetime(df[c])
    return df


class DuckBackend:
    mode = "local"

    def __init__(self, path: Path):
        import duckdb

        self.path = path
        self.con = duckdb.connect(str(path))
        self.lock = threading.Lock()
        self.label = f"DuckDB · {path.name}"

    def fq(self, table: str) -> str:
        return table

    @staticmethod
    def ts(t) -> str:
        t = pd.Timestamp(t)
        if t.tzinfo is not None:
            t = t.tz_convert(TZ).tz_localize(None)
        return f"TIMESTAMP '{t:%Y-%m-%d %H:%M:%S}'"

    def q(self, sql: str) -> pd.DataFrame:
        with self.lock:
            return _to_ist(self.con.execute(sql).df())

    def execute(self, sql: str):
        with self.lock:
            self.con.execute(sql)

    def insert_df(self, table: str, df: pd.DataFrame):
        df = df.copy()
        for c in df.columns:
            if isinstance(df[c].dtype, pd.DatetimeTZDtype):
                df[c] = df[c].dt.tz_convert(TZ).dt.tz_localize(None)
        with self.lock:
            self.con.register("_ins", df)
            cols = ", ".join(df.columns)
            self.con.execute(f"INSERT INTO {table} ({cols}) SELECT {cols} FROM _ins")
            self.con.unregister("_ins")

    def now(self) -> str:
        return "current_localtimestamp()"

    @staticmethod
    def day(col: str) -> str:
        return f"CAST({col} AS date)"


class TrinoBackend:
    mode = "trino"

    def __init__(self):
        self._local = threading.local()
        self.catalog, self.schema = self.tc.catalog, self.tc.schema
        self.label = f"Trino · {self.catalog}.{self.schema}"

    @property
    def tc(self):
        """One TrinoClient per API worker thread: a shared connection is not thread-safe, and a JWT refresh
        (reconnect on 401) in one request must not close the connection another request is using."""
        c = getattr(self._local, "client", None)
        if c is None:
            from mulehunter.trino_client import TrinoClient

            c = self._local.client = TrinoClient()
        return c

    def fq(self, table: str) -> str:
        return self.tc.fq(table)

    @staticmethod
    def ts(t) -> str:
        t = pd.Timestamp(t)
        t = t.tz_localize(TZ) if t.tzinfo is None else t
        return f"TIMESTAMP '{t.tz_convert('UTC'):%Y-%m-%d %H:%M:%S} UTC'"

    def q(self, sql: str) -> pd.DataFrame:
        return _to_ist(self.tc.query_df(sql))

    def execute(self, sql: str):
        self.tc.execute(sql)

    def insert_df(self, table: str, df: pd.DataFrame):
        self.tc.insert_df(table, df)

    def now(self) -> str:
        return "current_timestamp"

    @staticmethod
    def day(col: str) -> str:
        return f"CAST(at_timezone({col}, '{TZ}') AS date)"


_backend = None
_backend_lock = threading.Lock()


def get_backend():
    """TRINO_HOST set (and MH_MODE != local) -> Trino; otherwise the local DuckDB demo lakehouse."""
    global _backend
    if _backend is None:
        with _backend_lock:                 # the first page load fires several requests at once
            if _backend is None:
                mode = os.environ.get("MH_MODE") or ("trino" if load_config()["trino"].get("host") else "local")
                if mode == "trino":
                    _backend = TrinoBackend()
                else:
                    from .local_build import DB_PATH, build

                    if not DB_PATH.exists():
                        build()
                    _backend = DuckBackend(DB_PATH)
    return _backend
