"""CDE Spark job: pin the exact feature snapshots a model was trained on with Iceberg TAGS.

Reads model_audit (written when the model is registered in notebook 05) and creates, on every feature
table the model used, a tag  <model>_v<version>  pointing at the training snapshot with long retention.
Snapshot expiry (table maintenance) can then run freely - the tagged training data survives for audit
(RBI model-risk / MRM reviews), and Trino can read it with  FOR VERSION AS OF '<tag>'.

    cde job run --name mh-03-tag --arg --model-version --arg 1
"""
import argparse
import json

from pyspark.sql import SparkSession


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--database", default="mulehunter")
    ap.add_argument("--model-name", default="mulehunter_mule_classifier")
    ap.add_argument("--model-version", required=True)
    ap.add_argument("--retain-days", type=int, default=3650)
    a = ap.parse_args()

    spark = SparkSession.builder.appName("mulehunter-03-tag-model-snapshots").getOrCreate()
    db = a.database
    row = (spark.table(f"{db}.model_audit")
           .where(f"model_name = '{a.model_name}' AND model_version = '{a.model_version}'")
           .orderBy("registered_at", ascending=False).first())
    if row is None:
        raise SystemExit(f"no model_audit row for {a.model_name} v{a.model_version}")
    tag = f"{a.model_name}_v{a.model_version}".replace("-", "_")
    pins = json.loads(row.feature_snapshots)
    for table, sid in pins.items():
        if not sid:
            continue
        spark.sql(f"ALTER TABLE {db}.{table} CREATE TAG IF NOT EXISTS `{tag}` "
                  f"AS OF VERSION {int(sid)} RETAIN {a.retain_days} DAYS")
        print(f"  tagged {db}.{table} snapshot {sid} as '{tag}'")
    spark.sql(f"UPDATE {db}.model_audit SET iceberg_tag = '{tag}' "
              f"WHERE model_name = '{a.model_name}' AND model_version = '{a.model_version}'")
    print(f"done - read it back in Trino:  SELECT * FROM <table> FOR VERSION AS OF '{tag}'")
    spark.stop()


if __name__ == "__main__":
    main()
