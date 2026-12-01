-- Feature group: txn_behaviour   entity: account_id   window: [${WIN_START}, ${AS_OF})
-- Rendered by mulehunter.feature_store (tokens ${...}); runs entirely inside Trino (no data movement).
WITH w AS (
    SELECT t.account_id, t.bank_code, t.direction, CAST(t.amount AS double) AS amount, t.channel, t.txn_type,
           t.counterparty_account_id, t.counterparty_bank_code, t.txn_ts, t.txn_date, t.status,
           t.location_city, CAST(t.balance_after AS double) AS balance_after
    FROM iceberg.mulehunter.transactions t
    WHERE t.txn_date >= DATE '${WIN_START}' AND t.txn_date < DATE '${AS_OF}'
),
ok AS (
    SELECT w.*,
           max(CASE WHEN direction = 'CR' THEN txn_ts END) OVER (
               PARTITION BY account_id ORDER BY txn_ts ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS last_cr_ts
    FROM w
    WHERE status = 'SUCCESS'
),
daily AS (
    SELECT account_id, txn_date, count(*) AS n FROM ok GROUP BY account_id, txn_date
),
daily_max AS (
    SELECT account_id, max(n) AS max_daily_txn_cnt_30d FROM daily GROUP BY account_id
),
agg AS (
    SELECT account_id,
        count(*)                                                        AS txn_cnt_30d,
        count_if(direction = 'CR')                                      AS cr_cnt_30d,
        count_if(direction = 'DR')                                      AS dr_cnt_30d,
        coalesce(sum(CASE WHEN direction = 'CR' THEN amount END), 0)    AS cr_amt_30d,
        coalesce(sum(CASE WHEN direction = 'DR' THEN amount END), 0)    AS dr_amt_30d,
        count_if(direction = 'DR' AND last_cr_ts IS NOT NULL
                 AND date_diff('minute', last_cr_ts, txn_ts) <= 60)     AS quick_out_cnt,
        approx_percentile(CASE WHEN direction = 'DR' AND last_cr_ts IS NOT NULL
                               THEN CAST(date_diff('minute', last_cr_ts, txn_ts) AS double) END, 0.5)
                                                                        AS median_dwell,
        count(DISTINCT CASE WHEN direction = 'CR' THEN counterparty_account_id END) AS uniq_cr,
        count(DISTINCT CASE WHEN direction = 'DR' AND counterparty_bank_code NOT IN ('ATM', 'CASH')
                            THEN counterparty_account_id END)          AS uniq_dr,
        coalesce(max(CASE WHEN direction = 'CR' THEN amount END), 0)    AS max_single_credit_30d,
        coalesce(sum(CASE WHEN direction = 'CR' AND txn_date >= DATE '${WIN7_START}' THEN amount END), 0) AS cr_amt_7d,
        count_if(hour(at_timezone(txn_ts, 'Asia/Kolkata')) < 5)         AS night_cnt,
        count_if(amount >= 1000 AND amount % 1000 = 0)                  AS round_cnt,
        count_if(amount >= 45000 AND amount < 50000)                    AS near_threshold_txn_cnt_30d,
        coalesce(sum(CASE WHEN channel = 'ATM' THEN amount END), 0)     AS atm_amt,
        count(DISTINCT CASE WHEN channel = 'ATM' THEN location_city END) AS distinct_atm_cities_30d,
        count_if(counterparty_bank_code NOT IN ('EXTERNAL', 'ATM', 'CASH')
                 AND counterparty_bank_code <> bank_code)               AS cross_bank_cnt,
        count_if(counterparty_bank_code NOT IN ('ATM', 'CASH'))         AS cp_cnt,
        count(DISTINCT txn_date)                                        AS active_days_30d,
        count_if(direction = 'CR' AND amount <= 10)                     AS tiny_credit_cnt_30d,
        coalesce(sum(CASE WHEN direction = 'DR' AND txn_type IN ('VDA_PURCHASE', 'WALLET_LOAD')
                          THEN amount END), 0)                          AS vda_wallet_dr_amt_30d,
        avg(balance_after)                                              AS avg_balance_30d,
        min(txn_date)                                                   AS first_txn_date
    FROM ok
    GROUP BY account_id
),
failed AS (
    SELECT account_id, count(*) AS failed_txn_cnt_30d FROM w WHERE status = 'FAILED' GROUP BY account_id
),
prev AS (
    SELECT account_id, max(txn_date) AS prev_txn_date
    FROM iceberg.mulehunter.transactions
    WHERE txn_date < DATE '${WIN_START}' AND status = 'SUCCESS'
    GROUP BY account_id
)
SELECT
    a.account_id,
    coalesce(g.txn_cnt_30d, 0)                                                    AS txn_cnt_30d,
    coalesce(g.cr_cnt_30d, 0)                                                     AS cr_cnt_30d,
    coalesce(g.dr_cnt_30d, 0)                                                     AS dr_cnt_30d,
    coalesce(g.cr_amt_30d, 0)                                                     AS cr_amt_30d,
    coalesce(g.dr_amt_30d, 0)                                                     AS dr_amt_30d,
    CASE WHEN g.cr_amt_30d > 0 THEN least(g.dr_amt_30d / g.cr_amt_30d, 5.0) ELSE 0 END AS pass_through_ratio_30d,
    CASE WHEN g.dr_cnt_30d > 0 THEN CAST(g.quick_out_cnt AS double) / g.dr_cnt_30d ELSE 0 END AS quick_out_ratio_30d,
    coalesce(g.median_dwell, 43200)                                               AS median_dwell_minutes_30d,
    coalesce(g.uniq_cr, 0)                                                        AS uniq_cr_counterparties_30d,
    coalesce(g.uniq_dr, 0)                                                        AS uniq_dr_counterparties_30d,
    CAST(coalesce(g.uniq_cr, 0) AS double) / (coalesce(g.uniq_dr, 0) + 1)         AS fan_in_ratio_30d,
    coalesce(g.max_single_credit_30d, 0)                                          AS max_single_credit_30d,
    CASE WHEN a.declared_monthly_turnover > 0
         THEN coalesce(g.cr_amt_30d, 0) / a.declared_monthly_turnover ELSE 0 END AS credit_to_declared_turnover_30d,
    CASE WHEN g.cr_amt_30d > 0 THEN g.cr_amt_7d / g.cr_amt_30d ELSE 0 END         AS recent_7d_credit_share,
    CASE WHEN g.txn_cnt_30d > 0 THEN CAST(g.night_cnt AS double) / g.txn_cnt_30d ELSE 0 END AS night_txn_ratio_30d,
    CASE WHEN g.txn_cnt_30d > 0 THEN CAST(g.round_cnt AS double) / g.txn_cnt_30d ELSE 0 END AS round_amount_ratio_30d,
    coalesce(g.near_threshold_txn_cnt_30d, 0)                                     AS near_threshold_txn_cnt_30d,
    CASE WHEN g.cr_amt_30d > 0 THEN least(g.atm_amt / g.cr_amt_30d, 5.0) ELSE 0 END AS atm_wdl_to_credit_ratio_30d,
    coalesce(g.distinct_atm_cities_30d, 0)                                        AS distinct_atm_cities_30d,
    coalesce(g.vda_wallet_dr_amt_30d, 0)                                          AS vda_wallet_dr_amt_30d,
    CASE WHEN g.cp_cnt > 0 THEN CAST(g.cross_bank_cnt AS double) / g.cp_cnt ELSE 0 END AS cross_bank_ratio_30d,
    coalesce(g.active_days_30d, 0)                                                AS active_days_30d,
    coalesce(m.max_daily_txn_cnt_30d, 0)                                          AS max_daily_txn_cnt_30d,
    coalesce(g.tiny_credit_cnt_30d, 0)                                            AS tiny_credit_cnt_30d,
    coalesce(g.avg_balance_30d, CAST(a.opening_balance AS double))                AS avg_balance_30d,
    coalesce(f.failed_txn_cnt_30d, 0)                                             AS failed_txn_cnt_30d,
    CASE WHEN g.first_txn_date IS NULL THEN 0
         ELSE greatest(date_diff('day',
                  coalesce(p.prev_txn_date, greatest(a.last_activity_before_data, a.open_date)),
                  g.first_txn_date), 0) END                                       AS reactivation_gap_days
FROM iceberg.mulehunter.accounts a
LEFT JOIN agg g        ON g.account_id = a.account_id
LEFT JOIN daily_max m  ON m.account_id = a.account_id
LEFT JOIN failed f     ON f.account_id = a.account_id
LEFT JOIN prev p       ON p.account_id = a.account_id
WHERE a.open_date < DATE '${AS_OF}'
