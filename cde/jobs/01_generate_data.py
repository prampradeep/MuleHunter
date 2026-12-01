"""CDE Spark job: generate the synthetic consortium data and write it into the Iceberg tables.

Tables must already exist (sql/01_create_schema_tables.sql in Trino) - Trino DDL is the single source of
truth; this job casts every column to the target Iceberg schema and overwrites the table contents.

    cde job run --name mh-01-generate --arg --scale --arg small
"""
import argparse
import sys
import time

from pyspark.sql import SparkSession
from pyspark.sql import functions as F

from mulehunter.datagen.generator import MuleDataGenerator, summarize


def to_spark(spark, pdf, target_schema):
    import pandas as pd

    pdf = pdf.copy()
    for c in pdf.columns:
        s = pdf[c]
        if pd.api.types.is_datetime64_any_dtype(s):
            pdf[c] = s.astype("datetime64[us]")
        elif s.dtype == object or str(s.dtype) in ("string", "str"):
            first = s.dropna().iloc[0] if s.notna().any() else None
            if first is not None and hasattr(first, "isoformat") and not isinstance(first, str):
                pdf[c] = pd.to_datetime(s)               # python date -> timestamp, cast to date below
            else:
                pdf[c] = s.astype(object).where(s.notna(), None)
    sdf = spark.createDataFrame(pdf)
    cols = []
    for field in target_schema.fields:
        if field.name in sdf.columns:
            cols.append(F.col(field.name).cast(field.dataType).alias(field.name))
        else:
            cols.append(F.lit(None).cast(field.dataType).alias(field.name))
    return sdf.select(cols)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--database", default="mulehunter")
    ap.add_argument("--scale", default="small")
    ap.add_argument("--end-date", default="2026-10-25")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--n-customers", type=int)
    ap.add_argument("--n-rings", type=int)
    ap.add_argument("--data-days", type=int)
    a = ap.parse_args()

    spark = (SparkSession.builder.appName("mulehunter-01-generate")
             .config("spark.sql.session.timeZone", "Asia/Kolkata")
             .config("spark.sql.execution.arrow.pyspark.enabled", "true")
             .getOrCreate())
    t0 = time.time()
    tables = MuleDataGenerator(a.scale, a.end_date, a.seed, n_customers=a.n_customers, n_rings=a.n_rings,
                               data_days=a.data_days).generate()
    print(summarize(tables))
    print(f"generated in {time.time() - t0:.0f}s")

    for name, pdf in tables.items():
        target = f"{a.database}.{name}"
        if not spark.catalog.tableExists(target):
            sys.exit(f"{target} does not exist - run sql/01_create_schema_tables.sql in Trino first")
        sdf = to_spark(spark, pdf, spark.table(target).schema)
        sdf.writeTo(target).overwrite(F.lit(True))
        print(f"  wrote {len(pdf):>10,} rows -> {target}")
    spark.stop()


if __name__ == "__main__":
    main()
