"""Thin Trino (CDW Virtual Warehouse) client used by notebooks, jobs, the model endpoint and the app.

SQL files in this repo are written against `iceberg.mulehunter.<table>` so they can be pasted
straight into Hue / the Trino UI; `render()` rewrites that prefix to the configured catalog.schema.
"""
from __future__ import annotations

import datetime as dt
import decimal
import math
import re
import time
from pathlib import Path

import numpy as np
import pandas as pd

from .config import load_config, project_path, read_jwt

DEFAULT_PREFIX = "iceberg.mulehunter"


class TrinoClient:
    def __init__(self, cfg: dict | None = None):
        self.cfg = (cfg or load_config())["trino"]
        self.catalog = self.cfg["catalog"]
        self.schema = self.cfg["schema"]
        self._conn = None

    # ------------------------------------------------------------ connection
    def connect(self):
        if self._conn is None:
            import requests
            import trino
            from trino.auth import BasicAuthentication, JWTAuthentication

            c = self.cfg
            if not c.get("host"):
                raise RuntimeError("TRINO_HOST is not set (CDW Trino Virtual Warehouse host, no https://)")
            auth = None
            if c["auth"] == "ldap":
                auth = BasicAuthentication(c["user"], c["password"])
            elif c["auth"] == "jwt":
                # read on every (re)connect so a refreshed /tmp/jwt is picked up
                token = c.get("jwt_token") or read_jwt(
                    c.get("jwt_path") or "/tmp/jwt", "Trino (set TRINO_JWT, or TRINO_AUTH=ldap)")
                auth = JWTAuthentication(token)
            verify = c.get("verify", True)
            if isinstance(verify, str) and verify.lower() in ("true", "false"):
                verify = verify.lower() == "true"
            session = requests.Session()
            session.verify = verify
            # requests lets REQUESTS_CA_BUNDLE / CURL_CA_BUNDLE override session.verify; honour TRINO_VERIFY instead
            session.trust_env = verify is True
            self._conn = trino.dbapi.connect(
                host=c["host"], port=int(c["port"]), user=c["user"] or None, auth=auth,
                http_scheme=c["http_scheme"], catalog=self.catalog, schema=self.schema,
                verify=verify, http_session=session)
        return self._conn

    def close(self):
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    # ------------------------------------------------------------ naming
    def fq(self, table: str) -> str:
        return f"{self.catalog}.{self.schema}.{table}"

    def meta(self, table: str, kind: str) -> str:
        """Iceberg metadata table, e.g. meta('transactions', 'snapshots') -> cat.sch."transactions$snapshots"."""
        return f'{self.catalog}.{self.schema}."{table}${kind}"'

    def render(self, sql: str) -> str:
        return sql.replace(DEFAULT_PREFIX + ".", f"{self.catalog}.{self.schema}.").replace(
            f"SCHEMA IF NOT EXISTS {DEFAULT_PREFIX}", f"SCHEMA IF NOT EXISTS {self.catalog}.{self.schema}")

    # ------------------------------------------------------------ execution
    def _run(self, sql: str):
        """Executes rendered SQL; on a 401 (expired JWT) reconnects once with a freshly read token."""
        from trino.exceptions import HttpError

        try:
            cur = self.connect().cursor()
            cur.execute(sql)
        except HttpError as e:
            if not str(e).startswith("error 401"):
                raise
            self.close()
            cur = self.connect().cursor()
            cur.execute(sql)
        return cur

    def execute(self, sql: str, verbose: bool = False):
        sql = self.render(sql)
        if verbose:
            print(sql[:500] + ("..." if len(sql) > 500 else ""))
        return self._run(sql).fetchall()

    def query_df(self, sql: str) -> pd.DataFrame:
        cur = self._run(self.render(sql))
        rows = cur.fetchall()
        df = pd.DataFrame(rows, columns=[d[0] for d in cur.description])
        for col in df.columns:
            if df[col].dtype == object:
                sample = df[col].dropna()
                if len(sample) and isinstance(sample.iloc[0], decimal.Decimal):
                    df[col] = df[col].astype(float)
        return df

    def scalar(self, sql: str):
        rows = self.execute(sql)
        return rows[0][0] if rows else None

    def run_sql_file(self, path: str | Path, verbose: bool = True):
        """Executes every statement of a .sql file (statements separated by ';' at end of line)."""
        text = Path(path).read_text() if Path(path).is_absolute() else project_path(path).read_text()
        for stmt in split_sql(text):
            t0 = time.time()
            self.execute(stmt)
            if verbose:
                first = next(line for line in stmt.splitlines() if line.strip())
                print(f"  ok ({time.time() - t0:4.1f}s)  {first[:110]}")

    # ------------------------------------------------------------ Iceberg helpers
    def table_exists(self, table: str) -> bool:
        return bool(self.execute(
            f"SELECT count(*) FROM {self.catalog}.information_schema.tables "
            f"WHERE table_schema = '{self.schema}' AND table_name = '{table}'")[0][0])

    def column_types(self, table: str) -> dict[str, str]:
        rows = self.execute(f"DESCRIBE {self.fq(table)}")
        return {r[0]: r[1] for r in rows}

    def latest_snapshot_id(self, table: str) -> int | None:
        return self.scalar(f"SELECT snapshot_id FROM {self.meta(table, 'snapshots')} "
                           f"ORDER BY committed_at DESC LIMIT 1")

    def snapshots(self, table: str) -> pd.DataFrame:
        return self.query_df(
            f"SELECT committed_at, snapshot_id, parent_id, operation, "
            f"element_at(summary, 'added-records') AS added_records, element_at(summary, 'total-records') AS total_records "
            f"FROM {self.meta(table, 'snapshots')} ORDER BY committed_at")

    # ------------------------------------------------------------ writes
    def insert_df(self, table: str, df: pd.DataFrame, max_chars: int = 400_000, verbose: bool = False) -> int:
        """INSERT a DataFrame via batched VALUES, casting each column to the target column type.

        Fine for thousands-to-low-millions of rows (features, scores, alerts). Bulk raw data goes
        through the CDE Spark job instead.
        """
        if df.empty:
            return 0
        types = self.column_types(table)
        cols = [c for c in df.columns if c in types]
        missing = set(df.columns) - set(cols)
        if missing:
            raise ValueError(f"columns not in {table}: {sorted(missing)}")
        select = ", ".join(f"CAST(c{i} AS {types[c]}) AS {c}" for i, c in enumerate(cols))
        aliases = ", ".join(f"c{i}" for i in range(len(cols)))
        head = f"INSERT INTO {self.fq(table)} ({', '.join(cols)}) SELECT {select} FROM (VALUES "
        tail = f") AS v({aliases})"
        is_dec = [types[c].startswith("decimal") for c in cols]
        rows, size, total = [], 0, 0
        for rec in df[cols].itertuples(index=False, name=None):
            lit = "(" + ", ".join(_literal(v, d) for v, d in zip(rec, is_dec)) + ")"
            rows.append(lit)
            size += len(lit) + 2
            if size >= max_chars:
                self.execute(head + ", ".join(rows) + tail)
                total += len(rows)
                rows, size = [], 0
                if verbose:
                    print(f"  inserted {total:,} rows into {table}")
        if rows:
            self.execute(head + ", ".join(rows) + tail)
            total += len(rows)
        return total


def _literal(v, decimal_col: bool = False) -> str:
    """Every value is sent as a varchar literal (or NULL) and CAST to the column type server-side."""
    if v is None or (isinstance(v, float) and math.isnan(v)) or v is pd.NaT:
        return "NULL"
    if isinstance(v, (np.floating,)):
        v = float(v)
        if math.isnan(v):
            return "NULL"
    if isinstance(v, (bool, np.bool_)):
        return "'true'" if v else "'false'"
    if isinstance(v, (int, np.integer)):
        return f"'{int(v)}'"
    if isinstance(v, float):
        return f"'{v:.6f}'" if decimal_col else f"'{v!r}'"
    if isinstance(v, pd.Timestamp) or isinstance(v, dt.datetime):
        ts = pd.Timestamp(v)
        if ts.tzinfo is None:
            return f"'{ts.strftime('%Y-%m-%d %H:%M:%S.%f')} Asia/Kolkata'"
        return f"'{ts.tz_convert('UTC').strftime('%Y-%m-%d %H:%M:%S.%f')} UTC'"
    if isinstance(v, dt.date):
        return f"'{v.isoformat()}'"
    if isinstance(v, (dict, list)):
        import json
        v = json.dumps(v, default=str)
    return "'" + str(v).replace("'", "''") + "'"


def split_sql(text: str) -> list[str]:
    """Splits a SQL script on ';' at end of line; drops comment-only chunks."""
    out = []
    for chunk in re.split(r";\s*(?:\n|$)", text):
        body = "\n".join(line for line in chunk.splitlines() if not line.strip().startswith("--")).strip()
        if body:
            out.append(chunk.strip())
    return out


_client: TrinoClient | None = None


def get_client() -> TrinoClient:
    global _client
    if _client is None:
        _client = TrinoClient()
    return _client
