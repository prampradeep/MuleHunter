-- Feature group: device_digital   entity: account_id   window: [${WIN_START}, ${AS_OF})
WITH s AS (
    SELECT * FROM iceberg.mulehunter.device_sessions
    WHERE event_ts >= ${WIN_START_TS} AND event_ts < ${AS_OF_TS}
),
dev_share AS (
    SELECT device_id, count(DISTINCT account_id) AS n_acc FROM s GROUP BY device_id
),
ip_share AS (
    SELECT ip_address, count(DISTINCT account_id) AS n_acc FROM s GROUP BY ip_address
),
acc AS (
    SELECT s.account_id,
        count(DISTINCT s.device_id)                                                    AS distinct_devices_30d,
        count(DISTINCT s.ip_address)                                                   AS distinct_ips_30d,
        count(DISTINCT s.ip_city)                                                      AS distinct_ip_cities_30d,
        CAST(count_if(s.ip_type IN ('VPN', 'HOSTING')) AS double) / count(*)           AS vpn_hosting_login_ratio_30d,
        count_if(s.event_type IN ('DEVICE_BIND', 'SIM_CHANGE', 'MPIN_RESET'))           AS credential_change_events_30d,
        max(d.n_acc)                                                                   AS max_accounts_per_device_30d,
        max(i.n_acc)                                                                   AS max_accounts_per_ip_30d,
        max(CASE WHEN dv.is_rooted OR dv.is_emulator OR dv.app_tamper_flag THEN 1 ELSE 0 END) AS risky_device_flag,
        CAST(count_if(hour(at_timezone(s.event_ts, 'Asia/Kolkata')) < 5) AS double) / count(*) AS night_login_ratio_30d
    FROM s
    JOIN dev_share d ON d.device_id = s.device_id
    JOIN ip_share i  ON i.ip_address = s.ip_address
    LEFT JOIN iceberg.mulehunter.devices dv ON dv.device_id = s.device_id
    GROUP BY s.account_id
),
bene AS (
    SELECT b.account_id, b.beneficiary_account_id, b.added_ts, min(t.txn_ts) AS first_txn_ts
    FROM iceberg.mulehunter.beneficiaries b
    LEFT JOIN iceberg.mulehunter.transactions t
           ON t.account_id = b.account_id
          AND t.counterparty_account_id = b.beneficiary_account_id
          AND t.direction = 'DR'
          AND t.txn_ts >= b.added_ts
          AND t.txn_date >= DATE '${WIN_START}' AND t.txn_date < DATE '${AS_OF}'
    WHERE b.added_ts >= ${WIN_START_TS} AND b.added_ts < ${AS_OF_TS}
    GROUP BY b.account_id, b.beneficiary_account_id, b.added_ts
),
bagg AS (
    SELECT account_id,
        count(*)                                                                       AS new_beneficiaries_30d,
        count_if(date_diff('minute', added_ts, first_txn_ts) <= 15)                    AS quick_beneficiary_txn_cnt_30d,
        min(date_diff('minute', added_ts, first_txn_ts))                               AS min_bene_minutes
    FROM bene
    GROUP BY account_id
)
SELECT
    a.account_id,
    coalesce(x.distinct_devices_30d, 0)                         AS distinct_devices_30d,
    coalesce(x.distinct_ips_30d, 0)                             AS distinct_ips_30d,
    coalesce(x.distinct_ip_cities_30d, 0)                       AS distinct_ip_cities_30d,
    coalesce(x.vpn_hosting_login_ratio_30d, 0)                  AS vpn_hosting_login_ratio_30d,
    coalesce(x.credential_change_events_30d, 0)                 AS credential_change_events_30d,
    coalesce(x.max_accounts_per_device_30d, 0)                  AS max_accounts_per_device_30d,
    coalesce(x.max_accounts_per_ip_30d, 0)                      AS max_accounts_per_ip_30d,
    CAST(coalesce(x.risky_device_flag, 0) AS bigint)            AS risky_device_flag,
    coalesce(x.night_login_ratio_30d, 0)                        AS night_login_ratio_30d,
    coalesce(b.new_beneficiaries_30d, 0)                        AS new_beneficiaries_30d,
    coalesce(b.quick_beneficiary_txn_cnt_30d, 0)                AS quick_beneficiary_txn_cnt_30d,
    coalesce(CAST(b.min_bene_minutes AS double), 43200)         AS min_bene_to_txn_minutes_30d
FROM iceberg.mulehunter.accounts a
LEFT JOIN acc x  ON x.account_id = a.account_id
LEFT JOIN bagg b ON b.account_id = a.account_id
WHERE a.open_date < DATE '${AS_OF}'
