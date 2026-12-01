-- =====================================================================================
-- MuleHunter | 02 - Investigative SQL on Trino (how a bank FRM / RBI-style analyst explores the data)
-- Paste into Hue (Trino) or run cell-by-cell in notebook 02.
-- =====================================================================================

-- Q1. Consortium footprint: accounts, ledger legs and value per member bank
SELECT b.bank_name, b.bank_type,
       count(DISTINCT a.account_id)                         AS accounts,
       count(t.txn_id)                                      AS ledger_legs,
       round(sum(CAST(t.amount AS double)) / 1e7, 2)        AS value_cr_inr
FROM iceberg.mulehunter.bank_master b
JOIN iceberg.mulehunter.accounts a ON a.bank_code = b.bank_code
LEFT JOIN iceberg.mulehunter.transactions t ON t.account_id = a.account_id AND t.status = 'SUCCESS'
GROUP BY b.bank_name, b.bank_type
ORDER BY accounts DESC;

-- Q2. Channel mix per day (UPI dominates retail digital payments in India)
SELECT txn_date, channel, count(*) AS txns, round(sum(CAST(amount AS double)) / 1e5, 1) AS value_lakh
FROM iceberg.mulehunter.transactions
WHERE status = 'SUCCESS' AND direction = 'DR'
GROUP BY txn_date, channel
ORDER BY txn_date, txns DESC;

-- Q3. NCRP / 1930 complaints by fraud category
SELECT fraud_category, count(*) AS complaints, round(sum(CAST(amount_lost AS double)) / 1e5, 1) AS lost_lakh,
       round(avg(CAST(amount_lost AS double))) AS avg_loss, approx_percentile(txn_count, 0.5) AS median_payments
FROM iceberg.mulehunter.ncrp_complaints
GROUP BY fraud_category
ORDER BY lost_lakh DESC;

-- Q4. First-layer accounts named in the most complaints (victim fan-in)
SELECT c.first_layer_account_id, a.bank_code, a.open_date, cu.occupation, cu.kyc_type,
       count(*) AS complaints, round(sum(CAST(c.amount_lost AS double))) AS reported_inr
FROM iceberg.mulehunter.ncrp_complaints c
JOIN iceberg.mulehunter.accounts a ON a.account_id = c.first_layer_account_id
JOIN iceberg.mulehunter.customers cu ON cu.customer_id = a.customer_id
GROUP BY 1, 2, 3, 4, 5
ORDER BY complaints DESC
LIMIT 20;

-- Q5. RULE: rapid pass-through - credits >= Rs 50k in 7 days and >= 90% moved out within 60 minutes
WITH legs AS (
    SELECT account_id, direction, CAST(amount AS double) AS amount, txn_ts,
           max(CASE WHEN direction = 'CR' THEN txn_ts END) OVER (
               PARTITION BY account_id ORDER BY txn_ts ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS last_cr_ts
    FROM iceberg.mulehunter.transactions
    WHERE status = 'SUCCESS' AND txn_date >= DATE '2026-10-18'
)
SELECT account_id,
       sum(CASE WHEN direction = 'CR' THEN amount ELSE 0 END)                                         AS credits,
       sum(CASE WHEN direction = 'DR' AND date_diff('minute', last_cr_ts, txn_ts) <= 60 THEN amount ELSE 0 END) AS fast_out,
       round(sum(CASE WHEN direction = 'DR' AND date_diff('minute', last_cr_ts, txn_ts) <= 60 THEN amount ELSE 0 END)
             / nullif(sum(CASE WHEN direction = 'CR' THEN amount ELSE 0 END), 0), 3)                  AS fast_out_ratio
FROM legs
GROUP BY account_id
HAVING sum(CASE WHEN direction = 'CR' THEN amount ELSE 0 END) >= 50000
   AND sum(CASE WHEN direction = 'DR' AND date_diff('minute', last_cr_ts, txn_ts) <= 60 THEN amount ELSE 0 END)
       >= 0.9 * sum(CASE WHEN direction = 'CR' THEN amount ELSE 0 END)
ORDER BY credits DESC;

-- Q6. Shared devices across banks (handler phones) - only visible in a consortium lakehouse
SELECT s.device_id, d.device_model, d.is_rooted, d.is_emulator,
       count(DISTINCT s.account_id) AS accounts, count(DISTINCT a.bank_code) AS banks,
       array_agg(DISTINCT a.bank_code) AS bank_codes
FROM iceberg.mulehunter.device_sessions s
JOIN iceberg.mulehunter.accounts a ON a.account_id = s.account_id
LEFT JOIN iceberg.mulehunter.devices d ON d.device_id = s.device_id
GROUP BY s.device_id, d.device_model, d.is_rooted, d.is_emulator
HAVING count(DISTINCT s.account_id) >= 3
ORDER BY banks DESC, accounts DESC;
-- note: devices with many FARMER/PENSIONER accounts in one city are Business-Correspondent (AePS) agents - a classic false positive

-- Q7. Same PAN, accounts at multiple banks, opened recently
SELECT c.pan_token, count(DISTINCT a.account_id) AS accounts, count(DISTINCT a.bank_code) AS banks,
       min(a.open_date) AS first_open, max(a.open_date) AS last_open
FROM iceberg.mulehunter.customers c
JOIN iceberg.mulehunter.accounts a ON a.customer_id = c.customer_id
GROUP BY c.pan_token
HAVING count(DISTINCT a.bank_code) > 1
ORDER BY last_open DESC
LIMIT 25;

-- Q8. Dormant-account reactivation (>180 days silent, then high credits)
WITH first_in_window AS (
    SELECT account_id, min(txn_date) AS first_txn, sum(CASE WHEN direction = 'CR' THEN CAST(amount AS double) END) AS credits
    FROM iceberg.mulehunter.transactions WHERE status = 'SUCCESS' GROUP BY account_id
)
SELECT a.account_id, a.bank_code, a.last_activity_before_data, f.first_txn,
       date_diff('day', a.last_activity_before_data, f.first_txn) AS silent_days, round(f.credits) AS credits
FROM iceberg.mulehunter.accounts a JOIN first_in_window f ON f.account_id = a.account_id
WHERE date_diff('day', a.last_activity_before_data, f.first_txn) > 180
ORDER BY credits DESC;

-- Q9. ATM cash-out in known hotspot districts shortly after large credits
SELECT t.location_city, count(*) AS withdrawals, count(DISTINCT t.account_id) AS accounts,
       round(sum(CAST(t.amount AS double))) AS cash_inr
FROM iceberg.mulehunter.transactions t
WHERE t.channel = 'ATM' AND t.status = 'SUCCESS'
GROUP BY t.location_city
ORDER BY cash_inr / count(DISTINCT t.account_id) DESC
LIMIT 15;

-- Q10. Structuring just under Rs 50,000
SELECT account_id, count(*) AS near_threshold_txns, round(sum(CAST(amount AS double))) AS total
FROM iceberg.mulehunter.transactions
WHERE status = 'SUCCESS' AND amount >= 45000 AND amount < 50000
GROUP BY account_id
HAVING count(*) >= 3
ORDER BY near_threshold_txns DESC;

-- Q11. Beneficiary added and paid within 15 minutes (cooling-period bypass)
SELECT b.account_id, b.beneficiary_account_id, b.beneficiary_bank_code, b.added_ts,
       min(t.txn_ts) AS first_payment, date_diff('minute', b.added_ts, min(t.txn_ts)) AS minutes_after_add,
       round(sum(CAST(t.amount AS double))) AS paid
FROM iceberg.mulehunter.beneficiaries b
JOIN iceberg.mulehunter.transactions t
  ON t.account_id = b.account_id AND t.counterparty_account_id = b.beneficiary_account_id
 AND t.direction = 'DR' AND t.txn_ts >= b.added_ts
GROUP BY b.account_id, b.beneficiary_account_id, b.beneficiary_bank_code, b.added_ts
HAVING date_diff('minute', b.added_ts, min(t.txn_ts)) <= 15
ORDER BY paid DESC
LIMIT 25;

-- Q12. Follow the money 2 hops from the largest complaint (time-respecting joins)
WITH c AS (
    SELECT ct.* FROM iceberg.mulehunter.ncrp_complaint_txns ct
    WHERE ct.complaint_id = (SELECT complaint_id FROM iceberg.mulehunter.ncrp_complaints ORDER BY amount_lost DESC LIMIT 1)
),
hop1 AS (
    SELECT c.complaint_id, t.account_id AS l1, t.counterparty_account_id AS l2, t.amount, t.txn_ts, t.channel
    FROM c JOIN iceberg.mulehunter.transactions t
      ON t.account_id = c.beneficiary_account_id AND t.direction = 'DR'
     AND t.txn_ts BETWEEN c.txn_ts AND c.txn_ts + INTERVAL '6' HOUR
),
hop2 AS (
    SELECT h.l1, h.l2, t.counterparty_account_id AS l3, t.amount, t.txn_ts, t.channel, t.location_city
    FROM hop1 h JOIN iceberg.mulehunter.transactions t
      ON t.account_id = h.l2 AND t.direction = 'DR'
     AND t.txn_ts BETWEEN h.txn_ts AND h.txn_ts + INTERVAL '6' HOUR
)
SELECT * FROM hop2 ORDER BY txn_ts;

-- Q13. Model output: risk distribution per bank (after notebook 08)
SELECT bank_code, risk_band, count(*) AS accounts, round(avg(mule_probability), 3) AS avg_p
FROM iceberg.mulehunter.mule_scores
WHERE score_date = (SELECT max(score_date) FROM iceberg.mulehunter.mule_scores)
GROUP BY bank_code, risk_band
ORDER BY bank_code, avg_p DESC;

-- Q14. Rules vs ML: how many model-flagged accounts would the pass-through rule (Q5) have missed?
SELECT s.primary_typology, count(*) AS high_risk_accounts
FROM iceberg.mulehunter.mule_scores s
JOIN iceberg.mulehunter.fs_online_account_features f ON f.account_id = s.account_id
WHERE s.score_date = (SELECT max(score_date) FROM iceberg.mulehunter.mule_scores)
  AND s.risk_band IN ('CRITICAL', 'HIGH') AND f.quick_out_ratio_30d < 0.5
GROUP BY s.primary_typology
ORDER BY high_risk_accounts DESC;
