"""Iceberg Feature Store - a feature store built only from Iceberg tables + Trino.

    Offline store   fs_fg_<group>               one Iceberg table per feature group, partitioned by
                                                as_of_date; every materialisation = one Iceberg snapshot
    Online store    fs_online_account_features  latest vector per account, maintained with MERGE INTO
    Registry        fs_feature_registry         feature metadata, typology, reason-code templates, definition hash
    Lineage         fs_materialization_log      group x as_of_date -> snapshot_id, row counts, DQ report
    Entities        fs_training_entities        the exact (account, event_date, label) rows of each training set

Key ideas:
  * Write-Audit-Publish: features land in a staging table, DQ gates run in Trino, only then are they
    published to the offline table (the CDE job additionally shows native Iceberg branch WAP).
  * Point-in-time correctness: training rows join the latest as_of_date <= event_date (no leakage).
  * Reproducibility: training sets pin every table with FOR VERSION AS OF <snapshot_id>; the manifest is
    logged to MLflow and model_audit, and CDE tags those snapshots so expire_snapshots never removes them.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import time
import uuid
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from .config import load_config, project_path
from .trino_client import TrinoClient

ENTITY = "account_id"
ONLINE_TABLE = "fs_online_account_features"
REGISTRY_TABLE = "fs_feature_registry"
LOG_TABLE = "fs_materialization_log"
ENTITY_TABLE = "fs_training_entities"


class FeatureQualityError(RuntimeError):
    pass


def render_sql(text: str, as_of: dt.date, window_days: int, tz: str = "Asia/Kolkata") -> str:
    win_start = as_of - dt.timedelta(days=window_days)
    win7 = as_of - dt.timedelta(days=7)
    tokens = {
        "AS_OF": as_of.isoformat(),
        "WIN_START": win_start.isoformat(),
        "WIN7_START": win7.isoformat(),
        "AS_OF_TS": f"TIMESTAMP '{as_of.isoformat()} 00:00:00 {tz}'",
        "WIN_START_TS": f"TIMESTAMP '{win_start.isoformat()} 00:00:00 {tz}'",
    }
    for k, v in tokens.items():
        text = text.replace("${" + k + "}", v)
    return text


def psi(expected: np.ndarray, actual: np.ndarray, bins: int = 10) -> float:
    """Population Stability Index with quantile bins of the expected distribution."""
    expected = np.asarray(expected, float)
    actual = np.asarray(actual, float)
    expected, actual = expected[~np.isnan(expected)], actual[~np.isnan(actual)]
    if len(expected) == 0 or len(actual) == 0:
        return float("nan")
    edges = np.unique(np.quantile(expected, np.linspace(0, 1, bins + 1)))
    if len(edges) < 2:
        return 0.0
    edges[0], edges[-1] = -np.inf, np.inf
    e = np.histogram(expected, edges)[0] / len(expected)
    a = np.histogram(actual, edges)[0] / len(actual)
    e, a = np.clip(e, 1e-6, None), np.clip(a, 1e-6, None)
    return float(np.sum((a - e) * np.log(a / e)))


class IcebergFeatureStore:
    def __init__(self, client: TrinoClient | None = None, cfg: dict | None = None):
        self.cfg = cfg or load_config()
        self.tc = client or TrinoClient(self.cfg)
        fs_cfg = self.cfg["feature_store"]
        self.window_days = int(fs_cfg["window_days"])
        self.dq_cfg = fs_cfg["dq"]
        with open(project_path(fs_cfg["registry_file"])) as f:
            self.registry = yaml.safe_load(f)
        self.groups: dict = self.registry["groups"]
        self.typologies: dict = self.registry["typologies"]

    # ------------------------------------------------------------------ registry helpers
    @staticmethod
    def table_of(group: str) -> str:
        return f"fs_fg_{group}"

    def features(self, group: str) -> list[dict]:
        return self.groups[group]["features"]

    def feature_names(self, groups: list[str] | None = None) -> list[str]:
        return [f["name"] for g in (groups or list(self.groups)) for f in self.features(g)]

    def feature_meta(self) -> dict[str, dict]:
        return {f["name"]: dict(f, group=g) for g in self.groups for f in self.features(g)}

    def definition_hash(self, group: str) -> str:
        spec = self.groups[group]
        payload = json.dumps(spec["features"], sort_keys=True)
        if spec.get("source") == "sql":
            payload += project_path(spec["sql_file"]).read_text()
        return hashlib.sha1(payload.encode()).hexdigest()[:12]

    # ------------------------------------------------------------------ DDL
    def create_tables(self, verbose: bool = True):
        tc = self.tc
        props = "WITH (format = 'PARQUET', format_version = 2"
        for g in self.groups:
            cols = ",\n".join(f"    {f['name']} {f['dtype']}" for f in self.features(g))
            tc.execute(f"""CREATE TABLE IF NOT EXISTS {tc.fq(self.table_of(g))} (
    account_id varchar,
    as_of_date date,
{cols},
    computed_at timestamp(6) with time zone,
    feature_set_version varchar
) {props}, partitioning = ARRAY['as_of_date'])""")
            if verbose:
                print(f"  ok  {self.table_of(g)}  ({len(self.features(g))} features)")
        all_cols = ",\n".join(f"    {f['name']} {f['dtype']}" for g in self.groups for f in self.features(g))
        tc.execute(f"""CREATE TABLE IF NOT EXISTS {tc.fq(ONLINE_TABLE)} (
    account_id varchar,
    features_as_of date,
{all_cols},
    updated_at timestamp(6) with time zone
) {props}, partitioning = ARRAY['bucket(account_id, 8)'])""")
        tc.execute(f"""CREATE TABLE IF NOT EXISTS {tc.fq(REGISTRY_TABLE)} (
    feature_name varchar, feature_group varchar, entity varchar, dtype varchar, typology varchar,
    description varchar, reason_template varchar, source varchar, definition_hash varchar,
    owner varchar, registered_at timestamp(6) with time zone) {props})""")
        tc.execute(f"""CREATE TABLE IF NOT EXISTS {tc.fq(LOG_TABLE)} (
    run_id varchar, feature_group varchar, as_of_date date, table_name varchar, snapshot_id bigint,
    row_count bigint, dq_status varchar, dq_report varchar, definition_hash varchar, duration_sec double,
    materialized_at timestamp(6) with time zone, materialized_by varchar) {props})""")
        tc.execute(f"""CREATE TABLE IF NOT EXISTS {tc.fq(ENTITY_TABLE)} (
    training_set_id varchar, account_id varchar, event_date date, label integer,
    created_at timestamp(6) with time zone) {props}, partitioning = ARRAY['training_set_id'])""")
        if verbose:
            print(f"  ok  {ONLINE_TABLE}, {REGISTRY_TABLE}, {LOG_TABLE}, {ENTITY_TABLE}")

    def sync_registry(self) -> int:
        """Publishes feature_groups.yaml into the fs_feature_registry Iceberg table (Trino-discoverable)."""
        rows = []
        now = pd.Timestamp.now(tz="Asia/Kolkata")
        for g, spec in self.groups.items():
            h = self.definition_hash(g)
            for f in spec["features"]:
                rows.append(dict(feature_name=f["name"], feature_group=g, entity=ENTITY, dtype=f["dtype"],
                                 typology=f["typology"], description=f.get("description", ""),
                                 reason_template=f.get("reason", ""), source=spec.get("source"),
                                 definition_hash=h, owner=self.registry.get("owner"), registered_at=now))
        self.tc.execute(f"DELETE FROM {self.tc.fq(REGISTRY_TABLE)}")
        return self.tc.insert_df(REGISTRY_TABLE, pd.DataFrame(rows))

    # ------------------------------------------------------------------ snapshot calendar
    def data_range(self) -> tuple[dt.date, dt.date]:
        lo, hi = self.tc.execute(
            f"SELECT min(txn_date), max(txn_date) FROM {self.tc.fq('transactions')}")[0]
        return pd.Timestamp(lo).date(), pd.Timestamp(hi).date()

    def snapshot_calendar(self) -> list[dt.date]:
        """Weekly as_of dates from data start + offset up to the day after the last data day."""
        fs_cfg = self.cfg["feature_store"]
        lo, hi = self.data_range()
        end = hi + dt.timedelta(days=1)
        d = lo + dt.timedelta(days=int(fs_cfg["first_snapshot_offset_days"]))
        dates = []
        while d < end:
            dates.append(d)
            d += dt.timedelta(days=int(fs_cfg["snapshot_every_days"]))
        dates.append(end)
        return dates

    def materialized_dates(self, group: str) -> list[dt.date]:
        df = self.tc.query_df(f"SELECT DISTINCT as_of_date FROM {self.tc.fq(self.table_of(group))} ORDER BY 1")
        return [pd.Timestamp(x).date() for x in df.as_of_date]

    # ------------------------------------------------------------------ materialisation (WAP)
    def materialize(self, group: str, as_of: dt.date, df: pd.DataFrame | None = None,
                    verbose: bool = True) -> dict:
        tc, spec = self.tc, self.groups[group]
        t0 = time.time()
        table = self.table_of(group)
        stg = f"fs_stg_{group}_{as_of:%Y%m%d}"
        feats = self.features(group)
        names = [f["name"] for f in feats]
        tc.execute(f"DROP TABLE IF EXISTS {tc.fq(stg)}")
        # WRITE -> staging
        if spec.get("source") == "sql":
            sql = render_sql(project_path(spec["sql_file"]).read_text(), as_of, self.window_days)
            tc.execute(f"CREATE TABLE {tc.fq(stg)} AS {sql}")
        else:
            if df is None:
                raise ValueError(f"group {group} is python-computed: pass df=")
            cols = ", ".join(f"{f['name']} {f['dtype']}" for f in feats)
            tc.execute(f"CREATE TABLE {tc.fq(stg)} (account_id varchar, {cols})")
            tc.insert_df(stg, df[[ENTITY] + names])
        # AUDIT -> data-quality gates
        report = self._dq(group, stg, as_of)
        status = "PASSED" if report["passed"] else "FAILED"
        run_id = uuid.uuid4().hex[:12]
        snapshot_id = None
        if report["passed"]:
            # PUBLISH -> offline table (idempotent per as_of_date: one Iceberg snapshot per publish)
            casts = ", ".join(f"CAST({f['name']} AS {f['dtype']})" for f in feats)
            tc.execute(f"DELETE FROM {tc.fq(table)} WHERE as_of_date = DATE '{as_of}'")
            tc.execute(f"INSERT INTO {tc.fq(table)} (account_id, as_of_date, {', '.join(names)}, computed_at, "
                       f"feature_set_version) SELECT account_id, DATE '{as_of}', {casts}, current_timestamp, "
                       f"'{self.definition_hash(group)}' FROM {tc.fq(stg)}")
            snapshot_id = tc.latest_snapshot_id(table)
            tc.execute(f"DROP TABLE IF EXISTS {tc.fq(stg)}")
        log = dict(run_id=run_id, feature_group=group, as_of_date=as_of, table_name=table,
                   snapshot_id=snapshot_id, row_count=report["rows"], dq_status=status,
                   dq_report=json.dumps(report, default=str), definition_hash=self.definition_hash(group),
                   duration_sec=round(time.time() - t0, 2), materialized_at=pd.Timestamp.now(tz="Asia/Kolkata"),
                   materialized_by=tc.cfg.get("user") or "unknown")
        tc.insert_df(LOG_TABLE, pd.DataFrame([log]))
        if verbose:
            print(f"  {status:<6} {group:<15} as_of={as_of}  rows={report['rows']:>7,}  "
                  f"snapshot={snapshot_id}  {log['duration_sec']:.1f}s")
        if not report["passed"]:
            raise FeatureQualityError(f"{group}@{as_of} failed DQ (staging kept as {stg}): {report['failures']}")
        return log

    def _dq(self, group: str, stg: str, as_of: dt.date) -> dict:
        tc = self.tc
        names = [f["name"] for f in self.features(group)]
        null_exprs = ", ".join(f"count_if({n} IS NULL) AS {n}" for n in names)
        row = tc.query_df(f"SELECT count(*) AS n_rows, count(DISTINCT account_id) AS n_ids, {null_exprs} "
                          f"FROM {tc.fq(stg)}").iloc[0]
        n = int(row["n_rows"])
        failures, warnings = [], []
        if n == 0:
            failures.append("no rows")
        if int(row["n_ids"]) != n:
            failures.append(f"duplicate entities ({n - int(row['n_ids'])})")
        null_ratio = {k: float(row[k]) / max(n, 1) for k in names}
        bad = {k: round(v, 4) for k, v in null_ratio.items() if v > float(self.dq_cfg["max_null_ratio"])}
        if bad:
            failures.append(f"null ratio above threshold: {bad}")
        prev = tc.query_df(f"SELECT as_of_date, count(*) AS n FROM {tc.fq(self.table_of(group))} "
                           f"WHERE as_of_date < DATE '{as_of}' GROUP BY as_of_date ORDER BY as_of_date DESC LIMIT 1")
        if len(prev):
            ratio = n / max(int(prev.n.iloc[0]), 1)
            if ratio < float(self.dq_cfg["min_row_ratio_vs_previous"]):
                failures.append(f"row count dropped to {ratio:.0%} of previous snapshot")
        expected = int(tc.scalar(f"SELECT count(*) FROM {tc.fq('accounts')} WHERE open_date < DATE '{as_of}'"))
        if self.groups[group].get("source") == "sql" and n != expected:
            warnings.append(f"coverage {n}/{expected} accounts")
        return dict(passed=not failures, rows=n, failures=failures, warnings=warnings,
                    null_ratio_max=max(null_ratio.values()) if null_ratio else 0.0)

    def materialize_all(self, as_of_dates: list[dt.date] | None = None, groups: list[str] | None = None):
        dates = as_of_dates or self.snapshot_calendar()
        groups = groups or [g for g, s in self.groups.items() if s.get("source") == "sql"]
        for d in dates:
            for g in groups:
                self.materialize(g, d)

    # ------------------------------------------------------------------ lineage / time travel
    def latest_snapshots(self, groups: list[str] | None = None) -> dict[str, int]:
        return {self.table_of(g): self.tc.latest_snapshot_id(self.table_of(g)) for g in (groups or self.groups)}

    def materialization_log(self) -> pd.DataFrame:
        return self.tc.query_df(f"SELECT * FROM {self.tc.fq(LOG_TABLE)} ORDER BY materialized_at DESC")

    def feature_history(self, account_id: str, group: str) -> pd.DataFrame:
        return self.tc.query_df(f"SELECT * FROM {self.tc.fq(self.table_of(group))} "
                                f"WHERE account_id = '{account_id}' ORDER BY as_of_date")

    def read_at_snapshot(self, group: str, snapshot_id: int, where: str = "1=1") -> pd.DataFrame:
        return self.tc.query_df(f"SELECT * FROM {self.tc.fq(self.table_of(group))} "
                                f"FOR VERSION AS OF {int(snapshot_id)} WHERE {where}")

    # ------------------------------------------------------------------ training sets (point-in-time)
    def get_training_set(self, entity_df: pd.DataFrame, groups: list[str] | None = None,
                         snapshot_ids: dict[str, int] | None = None,
                         training_set_id: str | None = None) -> tuple[pd.DataFrame, dict]:
        """entity_df: account_id, event_date, label  ->  (features DataFrame, manifest).

        Each feature group contributes the latest as_of_date <= event_date (point-in-time join),
        read from a pinned Iceberg snapshot so the exact same rows can be rebuilt later.
        """
        tc = self.tc
        groups = groups or list(self.groups)
        tsid = training_set_id or f"ts_{dt.datetime.now():%Y%m%d_%H%M%S}_{uuid.uuid4().hex[:4]}"
        ent = entity_df[[ENTITY, "event_date", "label"]].copy()
        ent.insert(0, "training_set_id", tsid)
        ent["created_at"] = pd.Timestamp.now(tz="Asia/Kolkata")
        tc.insert_df(ENTITY_TABLE, ent)
        pins = dict(snapshot_ids or self.latest_snapshots(groups))
        pins[ENTITY_TABLE] = tc.latest_snapshot_id(ENTITY_TABLE)
        sql = self._pit_sql(tsid, groups, pins)
        df = tc.query_df(sql)
        manifest = dict(training_set_id=tsid, created_at=dt.datetime.now().isoformat(),
                        catalog=tc.catalog, schema=tc.schema, groups=groups, snapshot_ids=pins,
                        definition_hashes={g: self.definition_hash(g) for g in groups},
                        rows=len(df), positives=int(df.label.sum()), sql=sql)
        return df, manifest

    def _pit_sql(self, tsid: str, groups: list[str], pins: dict[str, int]) -> str:
        tc = self.tc

        def ref(table):
            sid = pins.get(table)
            return f"{tc.fq(table)} FOR VERSION AS OF {int(sid)}" if sid else tc.fq(table)

        ctes = [f"e AS (SELECT account_id, event_date, label FROM {ref(ENTITY_TABLE)} "
                f"WHERE training_set_id = '{tsid}')"]
        selects = ["e.account_id", "e.event_date", "e.label"]
        joins = []
        for i, g in enumerate(groups):
            t = self.table_of(g)
            ctes.append(f"p{i} AS (SELECT e.account_id, e.event_date, max(f.as_of_date) AS as_of_date "
                        f"FROM e JOIN {ref(t)} f ON f.account_id = e.account_id AND f.as_of_date <= e.event_date "
                        f"GROUP BY e.account_id, e.event_date)")
            selects.append(f"p{i}.as_of_date AS {g}__as_of")
            selects += [f"g{i}.{f['name']}" for f in self.features(g)]
            joins.append(f"LEFT JOIN p{i} ON p{i}.account_id = e.account_id AND p{i}.event_date = e.event_date")
            joins.append(f"LEFT JOIN {ref(t)} g{i} ON g{i}.account_id = p{i}.account_id "
                         f"AND g{i}.as_of_date = p{i}.as_of_date")
        return ("WITH " + ",\n".join(ctes) + "\nSELECT " + ",\n       ".join(selects) + "\nFROM e\n"
                + "\n".join(joins) + "\nORDER BY e.account_id")

    def reproduce_training_set(self, manifest: dict) -> pd.DataFrame:
        """Re-runs the pinned SQL of a manifest: identical rows even after features were recomputed."""
        return self.tc.query_df(manifest["sql"])

    # ------------------------------------------------------------------ online store
    def refresh_online(self, as_of: dt.date | None = None, verbose: bool = True) -> dt.date:
        tc = self.tc
        groups = list(self.groups)
        if as_of is None:
            latest = [max(self.materialized_dates(g)) for g in groups]
            as_of = min(latest)
        base = "profile_kyc" if "profile_kyc" in groups else groups[0]
        names = self.feature_names(groups)
        sel = [f"b.account_id", f"DATE '{as_of}' AS features_as_of"]
        joins = []
        for i, g in enumerate(groups):
            alias = "b" if g == base else f"g{i}"
            sel += [f"{alias}.{f['name']}" for f in self.features(g)]
            if g != base:
                joins.append(f"LEFT JOIN {tc.fq(self.table_of(g))} {alias} ON {alias}.account_id = b.account_id "
                             f"AND {alias}.as_of_date = DATE '{as_of}'")
        src = (f"SELECT {', '.join(sel)} FROM {tc.fq(self.table_of(base))} b {' '.join(joins)} "
               f"WHERE b.as_of_date = DATE '{as_of}'")
        upd = ", ".join(f"{n} = s.{n}" for n in ["features_as_of"] + names)
        ins_cols = ", ".join([ENTITY, "features_as_of"] + names + ["updated_at"])
        ins_vals = ", ".join([f"s.{c}" for c in [ENTITY, "features_as_of"] + names] + ["current_timestamp"])
        tc.execute(f"MERGE INTO {tc.fq(ONLINE_TABLE)} o USING ({src}) s ON o.account_id = s.account_id "
                   f"WHEN MATCHED THEN UPDATE SET {upd}, updated_at = current_timestamp "
                   f"WHEN NOT MATCHED THEN INSERT ({ins_cols}) VALUES ({ins_vals})")
        if verbose:
            n = tc.scalar(f"SELECT count(*) FROM {tc.fq(ONLINE_TABLE)}")
            print(f"  online store refreshed: {n:,} accounts @ features_as_of={as_of}, "
                  f"snapshot={tc.latest_snapshot_id(ONLINE_TABLE)}")
        return as_of

    def get_online_features(self, account_ids: list[str]) -> pd.DataFrame:
        ids = ", ".join("'" + a.replace("'", "") + "'" for a in account_ids)
        return self.tc.query_df(f"SELECT * FROM {self.tc.fq(ONLINE_TABLE)} WHERE account_id IN ({ids})")

    # ------------------------------------------------------------------ drift
    def drift_report(self, group: str, as_of_a: dt.date, as_of_b: dt.date) -> pd.DataFrame:
        tc = self.tc
        t = tc.fq(self.table_of(group))
        a = tc.query_df(f"SELECT * FROM {t} WHERE as_of_date = DATE '{as_of_a}'")
        b = tc.query_df(f"SELECT * FROM {t} WHERE as_of_date = DATE '{as_of_b}'")
        rows = []
        for f in self.features(group):
            n = f["name"]
            p = psi(a[n].astype(float).values, b[n].astype(float).values)
            status = ("ALERT" if p >= float(self.dq_cfg["psi_alert"]) else
                      "WARN" if p >= float(self.dq_cfg["psi_warn"]) else "OK")
            rows.append(dict(feature=n, typology=f["typology"], psi=round(p, 4), status=status,
                             mean_a=a[n].astype(float).mean(), mean_b=b[n].astype(float).mean()))
        return pd.DataFrame(rows).sort_values("psi", ascending=False)
