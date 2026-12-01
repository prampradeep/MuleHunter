-- Feature group: profile_kyc   entity: account_id   as of ${AS_OF}
-- Consortium-wide identity features (same PAN / mobile across banks) are only possible because
-- all member banks land data in one governed lakehouse - the core MuleHunter / DPIP idea.
WITH acc AS (
    SELECT a.*, c.date_of_birth, c.occupation, c.kyc_type, c.onboarding_channel, c.annual_income,
           c.pan_token, c.mobile_token
    FROM iceberg.mulehunter.accounts a
    JOIN iceberg.mulehunter.customers c ON c.customer_id = a.customer_id
    WHERE a.open_date < DATE '${AS_OF}'
),
pan AS (
    SELECT pan_token, count(DISTINCT account_id) AS n FROM acc GROUP BY pan_token
),
mob AS (
    SELECT mobile_token, count(DISTINCT customer_id) AS n FROM acc GROUP BY mobile_token
)
SELECT
    acc.account_id,
    CAST(date_diff('year', acc.date_of_birth, DATE '${AS_OF}') AS bigint)          AS customer_age,
    CAST(date_diff('day', acc.open_date, DATE '${AS_OF}') AS bigint)               AS account_age_days,
    CAST(CASE acc.kyc_type WHEN 'FULL_KYC' THEN 3 WHEN 'VCIP' THEN 2 WHEN 'EKYC_OTP' THEN 1 ELSE 0 END AS bigint)
                                                                                  AS kyc_strength,
    CAST(CASE WHEN acc.onboarding_channel = 'DIGITAL' THEN 1 ELSE 0 END AS bigint) AS is_digital_onboarding,
    CAST(CASE WHEN acc.onboarding_channel = 'BC_AGENT' THEN 1 ELSE 0 END AS bigint) AS is_bc_agent_onboarding,
    CAST(CASE WHEN acc.occupation = 'Student' THEN 1 ELSE 0 END AS bigint)        AS is_student,
    CAST(CASE WHEN acc.account_type = 'BSBDA' THEN 1 ELSE 0 END AS bigint)        AS is_basic_account,
    acc.annual_income                                                             AS declared_annual_income,
    acc.declared_monthly_turnover                                                 AS declared_monthly_turnover,
    coalesce(pan.n, 1)                                                            AS pan_linked_accounts,
    coalesce(mob.n, 1)                                                            AS mobile_linked_customers,
    CAST(CASE WHEN acc.branch_city IN ('Jamtara', 'Deoghar', 'Nuh', 'Bharatpur', 'Mathura') THEN 1 ELSE 0 END AS bigint)
                                                                                  AS geo_risk_branch
FROM acc
LEFT JOIN pan ON pan.pan_token = acc.pan_token
LEFT JOIN mob ON mob.mobile_token = acc.mobile_token
