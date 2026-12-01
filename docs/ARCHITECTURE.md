# MuleHunter on Cloudera — architecture & design

## 1. The real-world process this demo mirrors

| Step | What happens in India today | Where it lives in the demo |
|---|---|---|
| Fraud | Victim of a digital-arrest / investment / task-based job scam pays a "beneficiary" via UPI/IMPS/NEFT | `transactions` (victim leg → L1 collector) |
| Layering | Money hops through L2/L3 mule accounts across banks within minutes, then exits via ATMs (often in known hotspot districts), crypto (VDA) exchanges, wallets, gold | `transactions`, `gt_fraud_flows` (ground truth) |
| Reporting | Victim calls **1930** or files on **NCRP**; **I4C** (MHA) routes it to banks through **CFCFRMS** so banks can put a lien on the funds still there | `ncrp_complaints`, `ncrp_complaint_txns`, Money Trail page |
| Detection | Banks are expected to detect mules proactively; RBIH's **MuleHunter.AI** is an ML model trained on mule behaviour patterns across banks; RBI has proposed a **Digital Payments Intelligence Platform** for network-level intelligence | feature store + graph + model, consortium-wide features |
| Action | Lien / debit freeze, customer due diligence, **STR to FIU-IND**, reporting under the **RBI Master Directions on Fraud Risk Management (2024)**; I4C maintains a **Suspect Registry** of mule identifiers shared with banks | `alerts`, `case_actions`, `accounts.account_status`, CDE WAP job for the I4C feed |
| Learning | Confirmed cases become labels; models are retrained and monitored (model-risk governance) | `mule_labels`, retrain job, drift notebook, `model_audit`, Iceberg tags |

The demo shows that **one governed lakehouse across banks** is what makes the network visible: shared handler devices,
the same PAN at several banks and cross-bank layering chains cannot be seen by any single bank.

## 2. Data model (schema `mulehunter`, all Iceberg v2 / Parquet)

**Bronze (consortium data)**
| Table | Grain | Key columns |
|---|---|---|
| `bank_master` | bank | bank_code, bank_type (PUBLIC_SECTOR / PRIVATE / REGIONAL_RURAL / SMALL_FINANCE), ifsc_prefix |
| `branches` | branch (IFSC) | ifsc, city, state, lat/lon |
| `customers` | customer (per bank) | PII (full_name, pan_number, mobile_number - Ranger-masked), **pan_token / mobile_token / aadhaar_token** (pseudonymous cross-bank keys), persona, occupation, income, KYC type & risk, onboarding channel |
| `accounts` | account | account_type (SAVINGS/SALARY/CURRENT/BSBDA), open_date, account_status, vpa, declared turnover, last activity before data |
| `devices` | device | fingerprint, OS, model, rooted / emulator / tampered flags |
| `device_sessions` | login / security event | account, device, IP, ip_type (MOBILE/BROADBAND/HOSTING/VPN), ip_city, event_type (LOGIN/DEVICE_BIND/SIM_CHANGE/MPIN_RESET) |
| `beneficiaries` | beneficiary registration | added_ts (cooling-period bypass signal) |
| `transactions` | **ledger leg** (DR and CR legs share `transfer_ref`) | txn_ts, txn_date (partition), amount, channel, txn_type, counterparty, device, IP, ATM city, balance_after, status |
| `ncrp_complaints`, `ncrp_complaint_txns` | complaint / complaint txn | fraud_category, amount_lost, first-layer beneficiary, transfer_ref |
| `mule_labels` | label event | label 1/0, label_source (NCRP_COMPLAINT, TRAIL_INVESTIGATION, LEA_REQUEST, INVESTIGATOR_FEEDBACK, I4C_SUSPECT_REGISTRY), label_ts |
| `gt_mule_accounts`, `gt_fraud_flows` | ground truth | **demo only** - ring, layer, typology; never used for training |

**Feature store** - see §4. **Gold / operations**: `mule_scores` (partition score_date), `alerts`, `case_actions`, `model_audit`.

## 3. Synthetic data design

Personas (salaried, student, merchant, pensioner, homemaker, gig worker, farmer, self-employed) generate monthly behaviour from
`datagen/reference.py: EVENT_SPECS`. Every internal transfer becomes a DR + CR leg; balances are reconstructed per account.

**Mule rings** (default 24 at small scale, 4-10 accounts each) have L1 collectors, L2 layering and L3 cash-out accounts, a fraud
category with realistic victim-payment amounts, a handler device / VPN pool, a hotspot cash-out district and an activation date.
Victims pay L1; the cascade forwards money within minutes (or hours for **stealth** rings), splitting, structuring under ₹50k,
keeping a 1-12% commission, and exits through ATMs, VDA exchanges, wallets or gold dealers.
Only some victims report, reports arrive late, and confirmation takes days → **~60% of mules are never labelled**.

| Typology (flag in `gt_mule_accounts`) | Main signals (features) |
|---|---|
| FAN_IN_COLLECTOR | uniq_cr_counterparties, fan_in_ratio, money_in_degree, max_single_credit |
| RAPID_PASS_THROUGH | pass_through_ratio, quick_out_ratio, median_dwell_minutes, quick_beneficiary_txn_cnt |
| CASH_OUT | atm_wdl_to_credit_ratio, distinct_atm_cities, vda_wallet_dr_amt, geo_risk_branch |
| DORMANT_REACTIVATED | reactivation_gap_days, credential_change_events |
| NEW_ACCOUNT_JOB_SCAM | account_age_days, kyc_strength, is_digital_onboarding, credit_to_declared_turnover |
| SHARED_DEVICE_RING | max_accounts_per_device, vpn_hosting_login_ratio, identity_cluster_size, mobile_linked_customers |
| STRUCTURING | near_threshold_txn_cnt, round_amount_ratio |
| network membership | known_mule_neighbors_1hop/2hop, community_known_mule_ratio, identity_cluster_known_mules, pagerank |

**Hard negatives** make it honest: merchants (massive UPI fan-in), students funded by parents, payday EMI auto-debits (fast
outflow after salary), migrant workers forwarding wages home, chit-fund collectors (fan-in then lump payout), BC/CSP agents
operating many rural accounts from one device, legitimately reactivated accounts, shared family phones, carrier-grade-NAT IPs.

## 4. Iceberg Feature Store

| Concern | Implementation |
|---|---|
| Definitions / registry | `feature_groups.yaml` → `fs_feature_registry` (dtype, typology, reason template, `definition_hash`) |
| Offline store | `fs_fg_<group>` partitioned by `as_of_date`; weekly calendar; one Iceberg snapshot per publish |
| Computation | Trino SQL with point-in-time windows `[as_of - 30d, as_of)` (graph group in Python) |
| Write-Audit-Publish | `fs_stg_<group>_<date>` → DQ gates (rows, uniqueness, null ratio, row-count drift vs previous) → `DELETE+INSERT` publish; failures keep staging and are logged |
| Lineage | `fs_materialization_log`: group, as_of, snapshot_id, DQ report, definition hash, duration, user |
| Training sets | `fs_training_entities` + PIT join: latest `as_of_date <= event_date`, every table pinned `FOR VERSION AS OF` → manifest (MLflow artifact + `model_audit`) |
| Reproducibility | `reproduce_training_set(manifest)`; CDE job 03 tags the snapshots per model version (`RETAIN 3650 DAYS`) so `expire_snapshots` never removes them |
| Online store | `fs_online_account_features` (bucketed by account) refreshed with `MERGE INTO`; served to the endpoint via Trino |
| Monitoring | PSI per feature between as_of partitions (`drift_report`) |
| Governance | features are tables → Ranger, masking, audit and lineage apply unchanged |

## 5. Model, explainability, decisions
* Entities: confirmed mules at label date; all other accounts at a random snapshot date (unlabelled = presumed genuine, i.e. PU
  learning; hidden mules in the negative class cap measured precision - and become the "discoveries").
* Campaign: {txn} → {+profile/KYC} → {+device} → {+graph} × {logistic regression, random forest, XGBoost}; 5-fold CV + 30% hold-out.
* Metrics: PR-AUC, recall at 1%/5% FPR, precision@k / recall@k with k = 2% of population, investigator capacity curve.
* Champion: XGBoost (exact TreeSHAP via `pred_contribs`, no SHAP dependency at serving). Reason text and typology come from the
  registry → `typology_mix` and `primary_typology` per account.
* Decisions: alerts = top-N by score per day (`alert_capacity_per_day`), skipping confirmed mules and open alerts. Risk bands are
  display tiers (probabilities are not calibrated; ranking is what matters at fixed capacity).

## 6. MuleHunter Command Center (application)
```
browser ── React SPA (web/dist: React 19, TypeScript, Tailwind 4, Recharts, d3-force)
   │  /api/*  JSON
   ▼
FastAPI (api/main.py) ── backend switch (api/db.py)
   ├─ trino  → TrinoClient → Iceberg tables in CDW (JWT / LDAP; Ranger policies apply to the application's identity)
   └─ local  → DuckDB file built by api/local_build.py (same generator, registry, graph features, XGBoost)
   ├─ follow-the-money: api/trail.py (time-respecting, amount-conserving trace; network expansion)
   ├─ re-score: Cloudera AI model endpoint, or the same MuleScorer in-process
   └─ case summary / STR / ask-the-data: OpenAI-compatible LLM, or templates + reviewed queries
```
Writes from the app (alert status, `case_actions`, `mule_labels`, `accounts.account_status`) are ACID Iceberg
updates, so investigator decisions become labels for the next retrain. One process serves the API and the static
web app on the Cloudera AI application port (`app/launch_web.py`).

## 7. Security & governance (Ranger on SDX)
* **Column masking** on `customers.pan_number`, `mobile_number`, `full_name` (show last 4 / hash) for analyst roles.
* **Row filters** by `bank_code` so each member bank's analysts see only their customers, while the consortium
  (regulator / fusion-centre) role sees all - the same tables serve both.
* `gt_*` tables denied to everyone except the demo admin.
* The GenAI copilot executes generated SQL **as the end user** through Trino, read-only (guard in `llm.is_safe_select`), so all
  policies still apply.
