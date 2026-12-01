-- =====================================================================================
-- MuleHunter | 03 - Apache Iceberg capabilities on Cloudera (Trino), framed for a regulated bank
-- Replace <snapshot_id> placeholders with values returned by the metadata queries.
-- =====================================================================================

-- 1. Every write is a snapshot: the feature store's audit trail comes for free
SELECT committed_at, snapshot_id, parent_id, operation,
       element_at(summary, 'added-records') AS added, element_at(summary, 'total-records') AS total
FROM iceberg.mulehunter."fs_fg_txn_behaviour$snapshots"
ORDER BY committed_at;

SELECT * FROM iceberg.mulehunter."fs_fg_txn_behaviour$history" ORDER BY made_current_at;
SELECT * FROM iceberg.mulehunter."fs_fg_txn_behaviour$partitions";
SELECT file_path, record_count, file_size_in_bytes FROM iceberg.mulehunter."transactions$files" LIMIT 20;
SELECT * FROM iceberg.mulehunter."fs_fg_txn_behaviour$refs";        -- branches & tags (after CDE job 03)

-- 2. Feature-store lineage: which snapshot did each materialisation publish, and did it pass DQ?
SELECT l.feature_group, l.as_of_date, l.snapshot_id, l.row_count, l.dq_status, l.definition_hash, s.committed_at
FROM iceberg.mulehunter.fs_materialization_log l
LEFT JOIN iceberg.mulehunter."fs_fg_txn_behaviour$snapshots" s ON s.snapshot_id = l.snapshot_id
ORDER BY l.materialized_at DESC;

-- 3. Model lineage: the exact data behind model version 1 (regulator / model-risk question)
SELECT model_name, model_version, mlflow_run_id, training_set_id, feature_snapshots, iceberg_tag, metrics
FROM iceberg.mulehunter.model_audit ORDER BY registered_at DESC;

-- 4. Time travel: features as the model saw them vs. as they are now
SELECT account_id, as_of_date, pass_through_ratio_30d, quick_out_ratio_30d
FROM iceberg.mulehunter.fs_fg_txn_behaviour FOR VERSION AS OF <snapshot_id>
WHERE account_id = '<account_id>';

SELECT count(*) FROM iceberg.mulehunter.alerts FOR TIMESTAMP AS OF TIMESTAMP '2026-10-27 09:00:00 Asia/Kolkata';

-- 5. Tags created by CDE job 03 survive snapshot expiry; read them by name
SELECT count(*) FROM iceberg.mulehunter.fs_fg_txn_behaviour FOR VERSION AS OF 'mulehunter_mule_classifier_v1';

-- 6. Row-level operations (Iceberg v2): investigator actions are ACID updates on the lakehouse
UPDATE iceberg.mulehunter.accounts SET account_status = 'LIEN_MARKED' WHERE account_id = '<account_id>';

MERGE INTO iceberg.mulehunter.alerts a
USING (SELECT '<alert_id>' AS alert_id, 'IN_REVIEW' AS status) s
ON a.alert_id = s.alert_id
WHEN MATCHED THEN UPDATE SET status = s.status, updated_ts = current_timestamp;

-- 7. Schema evolution - no rewrite, old snapshots stay readable
ALTER TABLE iceberg.mulehunter.alerts ADD COLUMN IF NOT EXISTS sla_due_ts timestamp(6) with time zone;

-- 8. Partition evolution - new layout for new data only, queries unchanged (medium/large scale)
ALTER TABLE iceberg.mulehunter.transactions SET PROPERTIES partitioning = ARRAY['txn_date', 'bucket(account_id, 16)'];

-- 9. Undo a bad write instantly (e.g. a faulty batch of alerts)
-- Trino >= 4xx:      ALTER TABLE iceberg.mulehunter.alerts EXECUTE rollback_to_snapshot(<snapshot_id>);
-- older Trino:       CALL iceberg.system.rollback_to_snapshot('mulehunter', 'alerts', <snapshot_id>);

-- 10. Table maintenance (schedule weekly). Tagged training snapshots are retained.
ALTER TABLE iceberg.mulehunter.transactions EXECUTE optimize(file_size_threshold => '128MB');
ALTER TABLE iceberg.mulehunter.fs_fg_txn_behaviour EXECUTE expire_snapshots(retention_threshold => '7d');
ALTER TABLE iceberg.mulehunter.fs_fg_txn_behaviour EXECUTE remove_orphan_files(retention_threshold => '7d');
