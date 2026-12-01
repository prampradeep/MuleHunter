"""CDE Spark job: Iceberg Write-Audit-Publish for an external intelligence feed.

Scenario: I4C shares a batch of mule-account identifiers (Suspect Registry feed) with member banks.
The batch is WRITTEN as a staged (unpublished) Iceberg snapshot of mule_labels, AUDITED (referential
integrity, duplicates, label domain), and only PUBLISHED (cherry-picked into main) if it passes.
Readers - Trino queries, training jobs, the app - never see a bad batch.

    --bad-batch   inject unknown accounts + duplicates to show the audit blocking the publish
    --share       share of not-yet-confirmed ring accounts included in the feed (demo uses ground truth)
"""
import argparse
import uuid

from pyspark.sql import SparkSession
from pyspark.sql import functions as F


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--database", default="mulehunter")
    ap.add_argument("--share", type=float, default=0.3)
    ap.add_argument("--bad-batch", action="store_true")
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()

    spark = (SparkSession.builder.appName("mulehunter-02-wap-suspect-registry")
             .config("spark.sql.session.timeZone", "Asia/Kolkata").getOrCreate())
    db = a.database
    labels_t = f"{db}.mule_labels"
    spark.sql(f"ALTER TABLE {labels_t} SET TBLPROPERTIES ('write.wap.enabled'='true')")

    # ---- build the feed: ring accounts not yet confirmed by the bank
    confirmed = spark.table(labels_t).select("account_id").distinct()
    feed = (spark.table(f"{db}.gt_mule_accounts").select("account_id")
            .join(confirmed, "account_id", "left_anti")
            .sample(fraction=a.share, seed=a.seed))
    if a.bad_batch:
        junk = spark.createDataFrame([("99999999999999",), ("00000000000000",)], ["account_id"])
        feed = feed.unionByName(junk).unionByName(feed.limit(3))
    batch = (feed.withColumn("label", F.lit(1))
             .withColumn("label_ts", F.current_timestamp())
             .withColumn("label_source", F.lit("I4C_SUSPECT_REGISTRY"))
             .withColumn("confirmed_by", F.lit("I4C_FEED"))
             .withColumn("label_date", F.current_date()))

    # ---- WRITE: staged snapshot, invisible to readers
    wap_id = f"i4c-{uuid.uuid4().hex[:8]}"
    spark.conf.set("spark.wap.id", wap_id)
    batch.select(*spark.table(labels_t).columns).writeTo(labels_t).append()
    spark.conf.unset("spark.wap.id")
    staged = spark.sql(f"SELECT snapshot_id FROM {labels_t}.snapshots WHERE summary['wap.id'] = '{wap_id}'").collect()
    sid = staged[0].snapshot_id
    print(f"WRITE  staged snapshot {sid} (wap.id={wap_id}) - main is unchanged")

    # ---- AUDIT: read the staged snapshot only
    staged_df = spark.read.option("snapshot-id", sid).table(labels_t)
    new_rows = staged_df.join(spark.table(labels_t), list(staged_df.columns), "left_anti")
    n = new_rows.count()
    dupes = n - new_rows.select("account_id").distinct().count()
    unknown = new_rows.join(spark.table(f"{db}.accounts").select("account_id"), "account_id", "left_anti").count()
    bad_label = new_rows.filter(~F.col("label").isin(0, 1)).count()
    print(f"AUDIT  rows={n} duplicates={dupes} unknown_accounts={unknown} bad_labels={bad_label}")

    # ---- PUBLISH or quarantine
    if n > 0 and dupes == 0 and unknown == 0 and bad_label == 0:
        spark.sql(f"CALL spark_catalog.system.cherrypick_snapshot('{labels_t}', {sid})")
        print(f"PUBLISH cherry-picked snapshot {sid} into main: {n} new I4C-confirmed mule labels")
    else:
        print(f"BLOCKED snapshot {sid} stays staged and unreachable from main; expire_snapshots will clean it up")
    spark.stop()


if __name__ == "__main__":
    main()
