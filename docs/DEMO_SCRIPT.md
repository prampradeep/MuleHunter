# MuleHunter — 20-minute demo script

**Audience:** bank CRO / CISO / fraud-analytics heads, regulators, data & AI platform owners.
**Prep (before the meeting):** run notebooks 00-08 once, deploy the endpoint, open the **MuleHunter Command Center**
(`app/launch_web.py`), pick 1 alert account and the largest NCRP complaint, keep Hue (Trino) and MLflow Experiments open
in tabs. In the app's **Demo** menu, keep the answer key **off**. For an app-only video see
[APP_DEMO_VIDEO_SCRIPT.md](APP_DEMO_VIDEO_SCRIPT.md).

| Min | Act | Show | Say (key line) |
|---|---|---|---|
| 0-2 | **The problem** | README diagram | "Money leaves the victim's bank and crosses 4-5 banks in under 2 hours. No single bank sees the chain - the consortium does." |
| 2-4 | **One governed lakehouse** | Hue: `sql/02` Q1, Q6 (shared devices across banks) | "Five banks' data on Iceberg, queried with Trino. Ranger masks PAN/mobile and filters rows per bank - same tables." (switch user to show masking) |
| 4-7 | **Iceberg Feature Store** ★ | Notebook 03: registry, WAP run, **DQ gate blocking a bad batch**, snapshots, time travel | "No extra feature-store product. Every feature publish is an Iceberg snapshot; bad features never reach the model." |
| 7-9 | **Graphs** | Notebook 04 neighbourhood plot; app *Mule network* (colour by Ring, then Bank) | "Mules come in rings: shared handler phones, VPNs, layering chains. Graph features are where rules stop and ML starts." |
| 9-12 | **MLflow** | Experiments UI: campaign runs; PR-AUC bar chart in notebook 05 | "Each data domain adds lift - graph features the most. Every run records the exact Iceberg snapshots it trained on." |
| 12-13 | **Reproducibility** ★ | Notebook 05 last cells; `sql/03` §3-5 | "Restated features → new snapshot. The pinned training set is still identical. Your model-risk team can rebuild v1's data in five years - and the tag guarantees it survives cleanup." |
| 13-16 | **Investigator app** | *Alerts to review* → *Investigate account*: evidence, pattern donut, **Re-score now**, *Risk over time* | "Not a black box: 'device shared with 9 accounts', '94% moved out within an hour' - text straight from the governed registry." |
| 16-18 | **Golden hour** ★ | *Follow the money*: the story, "where the money is now" bar, **Play** the journey, **Mark lien** on what's left | "From one 1930 complaint we trace 13 accounts in 5 banks and act on all of them in one click - while money is still there." |
| 18-19 | **Hidden mules** ★ | **Demo → answer key on**: *Overview* early-detection banner + *Alerts* answer-key column | "Most of the alerts were accounts nobody had reported yet - the model found them." |
| 19-20 | **GenAI + loop** | *Investigate account → Case file → STR draft*; *Ask the data*; mention I4C WAP feed + weekly DAG | "The copilot drafts the FIU-IND STR from evidence, and queries run as the analyst, so governance holds. Decisions flow back as labels for the next retrain." |

★ = strongest moments.

### Likely questions
* **Real-time?** Notebook 07 measures p50/p95 latency including the Trino online-store lookup (expect roughly sub-second on a warm VW); for UPI-speed decisions mirror the online table into
  Cloudera Operational Database or pass features in the request - Iceberg stays the system of record.
* **Privacy across banks?** Pseudonymous tokens (PAN/mobile/Aadhaar hashes) join entities without exposing PII; Ranger row
  filters keep each bank's raw data scoped; the consortium role sees features, not necessarily raw PII.
* **Why not a commercial feature store?** Point-in-time, versioning, lineage, governance and time travel are Iceberg-native;
  one copy of data, one security model, any engine (Trino, Spark, Python).
* **Model risk / explainability?** Exact TreeSHAP reason codes, typology attribution, `model_audit` + tags, champion/challenger,
  PSI drift - all queryable in SQL.
* **Scale?** Same code with the `medium`/`large` profiles on CDE; feature SQL scales with the Trino VW; graph features move to
  CDE GraphFrames without changing the feature-store contract.
