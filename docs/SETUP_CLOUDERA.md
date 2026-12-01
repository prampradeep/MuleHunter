# Setting up MuleHunter on Cloudera Data Services (Private Cloud on Kubernetes)

Time: ~45 minutes the first time. You need an environment with a data lake, and access to CDW, CDE and Cloudera AI.

## 1. CDW - Trino Virtual Warehouse
1. *Data Warehouse → Virtual Warehouses → New* → type **Trino**, on the environment's Database Catalog, size *xsmall/small*.
2. Note the host from *Copy JDBC URL* (e.g. `trino-mulehunter.dw-<env>.apps.<domain>`; port 443, HTTPS).
3. Open Hue (Trino) and check the Iceberg catalog name:
   ```sql
   SHOW CATALOGS;   -- typically 'iceberg' (Iceberg on the shared Hive Metastore); set TRINO_CATALOG if different
   ```
4. Optionally run `sql/01_create_schema_tables.sql` here (notebook 00 does the same).

## 2. Ranger policies (recommended - part of the story)
In Ranger (*Hadoop SQL* / Trino service, depending on your version):
| Policy | Resource | Users / roles | Setting |
|---|---|---|---|
| Mask PAN & mobile | `mulehunter.customers` columns `pan_number`, `mobile_number` | `analysts` | *Partial mask: show last 4* |
| Mask name | `mulehunter.customers.full_name` | `analysts` | *Hash* |
| Bank row filter | `mulehunter.accounts`, `customers`, `transactions` | `bsb_analysts` | `bank_code = 'BSB'` |
| Hide ground truth | `mulehunter.gt_*` | everyone except demo admin | deny |
Demo tip: run the same query as two users (consortium analyst vs `bsb_analysts`) in Hue.

## 3. Cloudera AI project
1. *Cloudera AI → Workbench → New Project* → Git URL of this repo (or upload the folder as a zip).
   *Alternative:* if AMPs from Git are allowed, the AMP spec (`.project-metadata.yaml`) prompts for the variables below and runs
   jobs MH 1-5 + starts the Command Center automatically (small scale, Trino loader).
2. Runtime: **JupyterLab, Python 3.10 or 3.11, Standard**.
3. *Project Settings → Advanced → Environment Variables*:
   | Variable | Value |
   |---|---|
   | `TRINO_HOST` | host from step 1.2 |
   | `TRINO_AUTH` | `jwt` (default) - authenticate with a JWT through the CDW Knox gateway; `ldap` for workload user/password |
   | `TRINO_JWT` | JWT for Trino; leave empty to use the session's `/tmp/jwt` (CDP token, refreshed by Cloudera AI) |
   | `TRINO_USER` / `TRINO_PASSWORD` | workload user / password; the password is only used with `TRINO_AUTH=ldap` (defaults: `HADOOP_USER_NAME` / `WORKLOAD_PASSWORD`) |
   | `TRINO_CATALOG` | `iceberg` (or what `SHOW CATALOGS` returned) |
   | `TRINO_VERIFY` | `true`, or the path of your cluster CA bundle (e.g. `/etc/ssl/certs/ca-certificates.crt`) for self-signed TLS, or `false` for a quick test |
   | `MH_SCHEMA` | `mulehunter` |
   | `MH_SCALE` | `small` (default) / `medium` / `large` |
   | `LLM_BASE_URL` | OpenAI-compatible base URL ending in `/v1` (e.g. a Cloudera AI Inference endpoint) |
   | `LLM_MODEL` | model id served by that endpoint |
   | `LLM_API_KEY` | JWT for the endpoint; leave empty to use the session's `/tmp/jwt` (CDP token) |
4. Start a JupyterLab session (2 vCPU / 8 GiB) → terminal → `pip install -r requirements.txt -c constraints-cloudera.txt`
   (the constraints file keeps the runtime's pre-installed protobuf / numpy / typing-extensions / requests versions so
   MLflow logging to Experiments keeps working).
5. Run `notebooks/00_setup_and_connectivity.ipynb`.

## 4. CDE - data generation and Iceberg jobs
1. *Data Engineering → Virtual Cluster* (Spark 3, same environment) → *Cluster details* → copy the **Jobs API URL**.
2. In the Cloudera AI terminal (or your laptop), install and configure the CDE CLI:
   ```bash
   mkdir -p ~/.cde && cat > ~/.cde/config.yaml <<EOF
   user: <workload-user>
   vcluster-endpoint: <jobs-api-url>
   tls-insecure: true          # only if your cluster uses a self-signed cert and you have no CA bundle
   EOF
   ```
3. Create resources and jobs, then load data:
   ```bash
   bash cde/cde_setup.sh run small        # packages src/, creates python-env + files resources, 3 Spark jobs, runs generation
   ```
   The jobs use Iceberg on the shared metastore (`spark_catalog` = `SparkSessionCatalog`, type `hive`), so Trino sees the
   same tables immediately.
4. Alternatively skip CDE for the small scale: notebook 01 with `LOAD_VIA_TRINO = True` (or `python scripts/load_data_via_trino.py`).

## 5. Run the notebooks
`03` → `04` (features) → `05` (MLflow; check *Experiments* → `mulehunter-mule-detection`) → `06` → `07` (endpoint) → `08`.
After `05`: `cde job run --name mh-03-tag-model --arg --model-version --arg <version>` to tag the training snapshots.

## 6. Model endpoint
Notebook 07 deploys `model/predict.py` with `cmlapi`; the build runs `cdsw-build.sh`, which installs
`model/requirements.txt` into the model image (or use *Models → New Model*: file `model/predict.py`, function
`predict`, example `{"account_id": "<id>"}`, 1 vCPU / 2 GiB, and add the `TRINO_*` variables to the model's environment; if the model container has no `/tmp/jwt`, set `TRINO_JWT`
or use `TRINO_AUTH=ldap` with `TRINO_PASSWORD` so the endpoint does not depend on a token that expires).
Then set project env vars `MODEL_ENDPOINT_URL` (`https://modelservice.<domain>/model`) and `MODEL_ACCESS_KEY` so the
application calls the endpoint (otherwise it scores locally with the same code).

## 7. Application: MuleHunter Command Center
The web app (React) is served by a small FastAPI process. It ships **pre-built** in `web/dist`, so Cloudera AI needs
no Node.js.

1. Get the code into the project in one of two ways: push the repo with `web/dist` committed, or build the lean zip
   on your laptop (`bash scripts/package_cloudera.sh` → `build/MuleHunter-cloudera-<date>.zip`) and upload it
   (*New Project → Local Files*).
2. Install dependencies (the AMP does this): `pip install -r requirements.txt -c constraints-cloudera.txt`.
   This adds `fastapi`, `uvicorn` and `duckdb` to the analytics stack.
3. *Applications → New Application*: name *MuleHunter Command Center*, subdomain `mulehunter`, script
   **`app/launch_web.py`**, same runtime, 2 vCPU / 4 GiB. Restart the application after changing env vars.
4. Check it: open the app URL; the sidebar card shows **Cloudera lakehouse · Trino · iceberg.mulehunter** and the
   model run date. `https://<app-url>/api/health` returns `{"ok": true, "mode": "trino", "score_date": ...}`.

| Variable (project) | Effect on the app |
|---|---|
| `TRINO_*`, `MH_SCHEMA` | where the app reads and writes (alerts, case actions, liens go to Iceberg) |
| `MH_MODE` | `trino` (default when `TRINO_HOST` is set) or `local`: self-contained DuckDB demo data built on first start, no CDW needed |
| `MODEL_ENDPOINT_URL`, `MODEL_ACCESS_KEY` | **Re-score now** calls the Cloudera AI model endpoint (otherwise the same scorer runs in-process from `model/artifacts`) |
| `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY` | free-form *Ask the data* and LLM-written case summaries / STR drafts (otherwise prepared questions and templates) |

The classic Streamlit app is unchanged: script `app/launch_app.py`.

## 8. Cloudera AI jobs and the weekly loop (optional)
Create jobs from `jobs/setup_tables.py`, `jobs/materialize_features.py`, `jobs/retrain_model.py`, `jobs/batch_score.py`
(the AMP creates them as MH 1-5). To orchestrate across services, upload `cde/airflow/mulehunter_weekly_dag.py` as a CDE
Airflow job and set the Airflow Variables listed in its docstring (Cloudera AI host, API v2 key, project id, job ids).

## Troubleshooting
| Symptom | Fix |
|---|---|
| `Invalid URL 'https://:443/v1/statement'` / `TRINO_HOST is not set` | set `TRINO_HOST` (host only - no `https://`, port or path) |
| `SSLError` / certificate verify failed | set `TRINO_VERIFY` to the CA bundle path (or `false` for a test); the client ignores `REQUESTS_CA_BUNDLE` when `TRINO_VERIFY` is not `true` |
| `HttpError: error 401` from `/gateway/knox-jwtauth/...` | the JWT is missing/expired (refresh `TRINO_JWT`, or restart the session to refresh `/tmp/jwt`); with `TRINO_AUTH=ldap`, check the workload password |
| Env var changed in a notebook but nothing changes | the config is cached per kernel - restart the kernel, or `load_config.cache_clear()` and create a new `TrinoClient()` |
| `Catalog 'iceberg' does not exist` | set `TRINO_CATALOG` to the catalog shown by `SHOW CATALOGS` |
| `Access Denied` on CREATE SCHEMA | Ranger: grant your user *create* on database `mulehunter` (or pre-create it in Hue) |
| CDE job cannot find table | create tables first (notebook 00) - the Spark job writes into existing Trino-defined tables |
| `rollback_to_snapshot` syntax error | older Trino uses `CALL iceberg.system.rollback_to_snapshot(...)` - both forms are in `sql/03` |
| `FOR VERSION AS OF '<tag>'` not supported | older Trino reads tags only by snapshot id - query `"<table>$refs"` for the id |
| `cherrypick_snapshot` / `CREATE TAG` errors in CDE | needs Iceberg ≥ 1.2 with SQL extensions enabled (the `--conf` flags in `cde_setup.sh`) |
| `register_model` fails | the model registry is not enabled in this workspace; the champion still runs from `model/artifacts` |
| Command Center shows "Something went wrong" / `/api/health` has `ok: false` | the error text names the cause: usually `TRINO_*` env vars, an expired JWT, or tables not created/scored yet (run jobs MH 1-5) |
| App log: `web/dist is missing` | the zip/repo was created without the build: run `bash scripts/package_cloudera.sh` (or `cd web && npm run build`) and upload again |
| Re-score now fails with `model_meta.json` not found | run job MH 4 (retrain) to export `model/artifacts`, or set `MODEL_ENDPOINT_URL` / `MODEL_ACCESS_KEY` |
| Answer-key toggle shows nothing | expected when Ranger denies `gt_*` tables; the app hides the answer key instead of failing |
| Streamlit widgets fail behind the proxy | `.streamlit/config.toml` disables CORS/XSRF for the Cloudera AI proxy; restart the app |
| LLM 401 | the JWT expired - refresh `LLM_API_KEY` or restart the session to refresh `/tmp/jwt` |
