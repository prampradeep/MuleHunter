-- =====================================================================================
-- MuleHunter on Cloudera  |  01 - Iceberg schema (run in CDW Trino: Hue, DBeaver or notebook 00)
-- Every table is Iceberg v2 (row-level DELETE/UPDATE/MERGE), Parquet, governed by SDX/Ranger.
-- Feature-store tables (fs_*) are generated from feature_store/feature_groups.yaml by notebook 03.
-- =====================================================================================

CREATE SCHEMA IF NOT EXISTS iceberg.mulehunter;

-- ---------------------------------------------------------------- BRONZE: consortium master data
CREATE TABLE IF NOT EXISTS iceberg.mulehunter.bank_master (
    bank_code               varchar,
    bank_name               varchar,
    bank_type               varchar,          -- PUBLIC_SECTOR | PRIVATE | REGIONAL_RURAL | SMALL_FINANCE
    ifsc_prefix             varchar,
    upi_handle              varchar,
    hq_state                varchar,
    consortium_member       boolean,
    joined_consortium_date  date
) WITH (format = 'PARQUET', format_version = 2);

CREATE TABLE IF NOT EXISTS iceberg.mulehunter.branches (
    ifsc         varchar,
    bank_code    varchar,
    branch_name  varchar,
    city         varchar,
    state        varchar,
    pincode      varchar,
    latitude     double,
    longitude    double
) WITH (format = 'PARQUET', format_version = 2);

-- PII lives here: pan_number / mobile_number / full_name are masked by Ranger for analysts.
-- *_token columns are consortium-wide pseudonymous join keys (same person across banks).
CREATE TABLE IF NOT EXISTS iceberg.mulehunter.customers (
    customer_id          varchar,
    bank_code            varchar,
    full_name            varchar,
    gender               varchar,
    date_of_birth        date,
    age                  integer,
    occupation           varchar,
    persona              varchar,
    annual_income        double,
    income_band          varchar,
    pan_number           varchar,
    pan_token            varchar,
    aadhaar_masked       varchar,
    aadhaar_token        varchar,
    mobile_number        varchar,
    mobile_token         varchar,
    email_domain         varchar,
    city                 varchar,
    state                varchar,
    pincode              varchar,
    kyc_type             varchar,          -- FULL_KYC | VCIP | EKYC_OTP | MIN_KYC
    kyc_risk_category    varchar,          -- LOW | MEDIUM | HIGH  (RBI KYC Master Direction risk categorisation)
    onboarding_channel   varchar,          -- BRANCH | DIGITAL | BC_AGENT
    customer_since       date,
    pep_flag             boolean
) WITH (format = 'PARQUET', format_version = 2, partitioning = ARRAY['bank_code']);

CREATE TABLE IF NOT EXISTS iceberg.mulehunter.accounts (
    account_id                  varchar,
    customer_id                 varchar,
    bank_code                   varchar,
    ifsc                        varchar,
    branch_city                 varchar,
    account_type                varchar,   -- SAVINGS | SALARY | CURRENT | BSBDA (basic / Jan Dhan type)
    open_date                   date,
    account_status              varchar,   -- ACTIVE | FROZEN | LIEN_MARKED | CLOSED
    vpa                         varchar,
    declared_monthly_turnover   double,
    last_activity_before_data   date,
    opening_balance             decimal(18, 2),
    nominee_registered          boolean
) WITH (format = 'PARQUET', format_version = 2, partitioning = ARRAY['bank_code']);

CREATE TABLE IF NOT EXISTS iceberg.mulehunter.devices (
    device_id           varchar,
    device_fingerprint  varchar,
    os                  varchar,
    os_version          varchar,
    device_model        varchar,
    is_rooted           boolean,
    is_emulator         boolean,
    app_tamper_flag     boolean,
    first_seen_ts       timestamp(6) with time zone
) WITH (format = 'PARQUET', format_version = 2);

-- ---------------------------------------------------------------- BRONZE: events
CREATE TABLE IF NOT EXISTS iceberg.mulehunter.device_sessions (
    session_id    varchar,
    account_id    varchar,
    device_id     varchar,
    ip_address    varchar,
    ip_type       varchar,     -- MOBILE | BROADBAND | HOSTING | VPN
    ip_city       varchar,
    event_type    varchar,     -- LOGIN | DEVICE_BIND | SIM_CHANGE | MPIN_RESET
    event_ts      timestamp(6) with time zone,
    auth_method   varchar
) WITH (format = 'PARQUET', format_version = 2, partitioning = ARRAY['month(event_ts)']);

CREATE TABLE IF NOT EXISTS iceberg.mulehunter.beneficiaries (
    beneficiary_id          varchar,
    account_id              varchar,
    beneficiary_account_id  varchar,
    beneficiary_bank_code   varchar,
    added_ts                timestamp(6) with time zone,
    added_channel           varchar
) WITH (format = 'PARQUET', format_version = 2);

-- One row per ledger leg: an internal transfer A->B appears as DR on A and CR on B (same transfer_ref / RRN).
CREATE TABLE IF NOT EXISTS iceberg.mulehunter.transactions (
    txn_id                    varchar,
    transfer_ref              varchar,     -- UPI RRN / IMPS UTR shared by both legs
    txn_ts                    timestamp(6) with time zone,
    txn_date                  date,
    bank_code                 varchar,
    account_id                varchar,
    direction                 varchar,     -- DR | CR
    amount                    decimal(18, 2),
    channel                   varchar,     -- UPI | IMPS | NEFT | RTGS | ATM | BRANCH_CASH
    txn_type                  varchar,
    counterparty_account_id   varchar,     -- consortium account id, or EXT:/ATM:/CASH: reference
    counterparty_bank_code    varchar,     -- consortium bank code | EXTERNAL | ATM | CASH
    device_id                 varchar,
    ip_address                varchar,
    location_city             varchar,
    balance_after             decimal(18, 2),
    status                    varchar      -- SUCCESS | FAILED
) WITH (format = 'PARQUET', format_version = 2, partitioning = ARRAY['txn_date']);

-- ---------------------------------------------------------------- BRONZE: external intelligence
-- Simulated NCRP / 1930 complaints shared by I4C (via CFCFRMS) with banks.
CREATE TABLE IF NOT EXISTS iceberg.mulehunter.ncrp_complaints (
    complaint_id             varchar,
    reported_ts              timestamp(6) with time zone,
    reporting_channel        varchar,
    fraud_category           varchar,
    victim_account_id        varchar,
    victim_bank_code         varchar,
    victim_state             varchar,
    amount_lost              decimal(18, 2),
    txn_count                integer,
    first_layer_account_id   varchar,
    complaint_status         varchar
) WITH (format = 'PARQUET', format_version = 2);

CREATE TABLE IF NOT EXISTS iceberg.mulehunter.ncrp_complaint_txns (
    complaint_id             varchar,
    transfer_ref             varchar,
    txn_ts                   timestamp(6) with time zone,
    amount                   decimal(18, 2),
    beneficiary_account_id   varchar,
    beneficiary_bank_code    varchar
) WITH (format = 'PARQUET', format_version = 2);

-- Confirmed mule labels (from complaints, trail investigations, LEA requests, investigator feedback).
CREATE TABLE IF NOT EXISTS iceberg.mulehunter.mule_labels (
    account_id     varchar,
    label          integer,     -- 1 = confirmed mule, 0 = cleared (false positive)
    label_ts       timestamp(6) with time zone,
    label_source   varchar,     -- NCRP_COMPLAINT | TRAIL_INVESTIGATION | LEA_REQUEST | INVESTIGATOR_FEEDBACK
    confirmed_by   varchar,
    label_date     date
) WITH (format = 'PARQUET', format_version = 2);

-- Ground truth of the simulation (DEMO ONLY - restrict with Ranger; never used for training).
CREATE TABLE IF NOT EXISTS iceberg.mulehunter.gt_mule_accounts (
    account_id         varchar,
    ring_id            varchar,
    layer              integer,
    primary_typology   varchar,
    typology_flags     varchar,
    fraud_category     varchar,
    activation_ts      timestamp(6) with time zone,
    hotspot_city       varchar
) WITH (format = 'PARQUET', format_version = 2);

CREATE TABLE IF NOT EXISTS iceberg.mulehunter.gt_fraud_flows (
    flow_id        bigint,
    hop            bigint,
    transfer_ref   varchar
) WITH (format = 'PARQUET', format_version = 2);

-- ---------------------------------------------------------------- GOLD: model outputs & operations
CREATE TABLE IF NOT EXISTS iceberg.mulehunter.mule_scores (
    account_id          varchar,
    bank_code           varchar,
    score_date          date,
    features_as_of      date,
    model_name          varchar,
    model_version       varchar,
    mule_probability    double,
    risk_band           varchar,
    score_rank          bigint,
    primary_typology    varchar,
    top_reasons         varchar,     -- JSON array of {feature, value, shap, reason}
    typology_mix        varchar,     -- JSON {typology: share}
    is_known_mule       boolean,
    scored_at           timestamp(6) with time zone
) WITH (format = 'PARQUET', format_version = 2, partitioning = ARRAY['score_date']);

CREATE TABLE IF NOT EXISTS iceberg.mulehunter.alerts (
    alert_id           varchar,
    account_id         varchar,
    bank_code          varchar,
    created_ts         timestamp(6) with time zone,
    score_date         date,
    mule_probability   double,
    risk_band          varchar,
    primary_typology   varchar,
    top_reasons        varchar,
    model_version      varchar,
    status             varchar,      -- OPEN | IN_REVIEW | CLOSED_MULE | CLOSED_FALSE_POSITIVE
    assigned_to        varchar,
    updated_ts         timestamp(6) with time zone
) WITH (format = 'PARQUET', format_version = 2);

CREATE TABLE IF NOT EXISTS iceberg.mulehunter.case_actions (
    action_id      varchar,
    alert_id       varchar,
    account_id     varchar,
    action_type    varchar,          -- CONFIRM_MULE | FALSE_POSITIVE | LIEN_MARKED | DEBIT_FREEZE | STR_FILED | NOTE
    action_by      varchar,
    action_ts      timestamp(6) with time zone,
    notes          varchar,
    str_narrative  varchar
) WITH (format = 'PARQUET', format_version = 2);

-- Regulator-grade model lineage: model version <-> exact Iceberg snapshots it was trained on.
CREATE TABLE IF NOT EXISTS iceberg.mulehunter.model_audit (
    model_name          varchar,
    model_version       varchar,
    mlflow_run_id       varchar,
    training_set_id     varchar,
    feature_snapshots   varchar,     -- JSON {table: snapshot_id}
    iceberg_tag         varchar,
    metrics             varchar,     -- JSON
    feature_list        varchar,     -- JSON
    registered_at       timestamp(6) with time zone,
    registered_by       varchar
) WITH (format = 'PARQUET', format_version = 2);
