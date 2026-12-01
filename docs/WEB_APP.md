# MuleHunter Command Center: React web app

An enterprise web front end for MuleHunter (React + TypeScript + Tailwind CSS, Cloudera-branded, responsive),
backed by a small FastAPI service. It replaces the Streamlit pages for demos and business users; the Streamlit app
(`app/`) still works and is unchanged.

## Run it on your laptop (no Cloudera needed)

```bash
bash scripts/run_local.sh            # opens http://localhost:5173
bash scripts/run_local.sh --reset    # rebuild demo data first (undoes liens/decisions made while demoing)
bash scripts/run_local.sh --prod     # single port, like Cloudera: http://localhost:8000
```

Requirements: Python 3.10–3.12, Node 20+, and on macOS `brew install libomp` (XGBoost needs OpenMP).

**Local demo mode** builds `data/local/mulehunter.duckdb` in about 10 seconds. It uses the same synthetic
five-bank generator, feature registry, graph features, reason coder and XGBoost champion as the Cloudera
pipeline, only the engine is DuckDB instead of Trino/Iceberg. The trained model goes to `data/local/model/`.

## Deploy on Cloudera AI

```bash
bash scripts/package_cloudera.sh      # -> build/MuleHunter-cloudera-<date>.zip (web app pre-built)
```

1. **Cloudera AI → New Project → Local Files**: upload the zip (or push the same tree to Git, with `web/dist`
   committed). With AMPs enabled, `.project-metadata.yaml` runs jobs MH 1-5 and starts the app for you.
2. Project env vars: `TRINO_HOST` (+ `TRINO_*`, `MH_SCHEMA`), optional `MODEL_ENDPOINT_URL`/`MODEL_ACCESS_KEY`,
   `LLM_BASE_URL`/`LLM_MODEL`.
3. Session: `pip install -r requirements.txt -c constraints-cloudera.txt`.
4. **Applications → New Application** → script `app/launch_web.py`, 2 vCPU / 4 GiB.
5. Check `https://<app-url>/api/health` → `{"ok": true, "mode": "trino", ...}`.

Full steps and troubleshooting: [SETUP_CLOUDERA.md §7](SETUP_CLOUDERA.md#7-application-mulehunter-command-center).

**Modes.** With `TRINO_HOST` set, the API reads and writes the Iceberg tables through Trino (alerts, case actions,
liens and labels are ACID updates). With `MH_MODE=local`, it builds its own DuckDB demo data on first start, which
is handy for a Cloudera AI demo without CDW. Local mode allows **one API process per data file**; set
`MH_LOCAL_DIR` to run a second copy.

**Lean bundle contents:** pipeline code, API, launchers, config, docs, notebooks, AMP spec and `web/dist`. Not
included: web sources, `node_modules`, virtualenvs, local demo data, trained artifacts. The source of truth stays in
the repo; rebuild the bundle after UI changes.

## Layout

```
api/
  main.py          REST endpoints (/api/..., /api/health) + serves web/dist when present
  db.py            DuckDB (local) / Trino (Cloudera) backends behind one interface
  local_build.py   builds the local demo lakehouse + model
  trail.py         follow-the-money trace (amount-conserving) and network expansion
  assist.py        case summary / STR drafting and "ask the data" (LLM or template / curated fallback)
web/
  src/index.css    design tokens: Cloudera orange + navy, semantic light/dark surfaces, risk colours
  src/components/  app shell (sidebar, search, demo menu, theme) and shared UI
  src/pages/       Overview, Alerts, Account, Network, MoneyTrail, Trust, Ask
```

## Pages

| Page | Business question it answers |
|---|---|
| Overview | Where does the consortium stand today? Complaints, suspects, early detections, cash-out cities |
| Alerts to review | Which accounts need a decision today, and why was each one raised? |
| Investigate account | Why flagged (plain-language evidence), money in/out, risk over time, devices, case file and actions |
| Mule network | Who else is connected by money or a shared phone? Is it an organised ring across banks? |
| Follow the money | Where did a victim's money go, how fast, and how much can still be frozen? One-click liens |
| Data & model trust | Which signals the model uses, data-quality checks, drift, and the auditable model record |
| Ask the data | Prepared business questions (no LLM needed) or free-form text-to-SQL with an LLM |

Every page has a **How to read this page** guide under its title. The **Demo** menu in the top bar has the
answer-key toggle (synthetic ground truth) and the investigator name used in case actions.

## Brand colours

Tokens live at the top of `web/src/index.css`: `--color-brand-*` (Cloudera orange `#F96702`) and `--color-navy-*`.
Values follow Cloudera's public orange/navy look; swap them for the official brand-guide values if you have them.
Risk colours are deliberately not orange, so "risk" never reads as "brand".
