#!/usr/bin/env bash
# MuleHunter Command Center (React) - run locally with no Cloudera connection.
#
#   bash scripts/run_local.sh            # API on :8000 + web on http://localhost:5173 (hot reload)
#   bash scripts/run_local.sh --reset    # rebuild the local demo lakehouse first (undo demo actions)
#   bash scripts/run_local.sh --prod     # build the web app once and serve everything on http://localhost:8000
#
# Needs Python 3.10-3.12, Node 20+, and on macOS the OpenMP runtime for XGBoost (brew install libomp).
set -euo pipefail
cd "$(dirname "$0")/.."

PY=${PYTHON:-$(command -v python3.12 || command -v python3.11 || command -v python3.10 || command -v python3)}
if [ ! -x .venv/bin/python ]; then
  echo "› creating .venv with $PY"
  "$PY" -m venv .venv
  .venv/bin/pip install -q --upgrade pip
fi
.venv/bin/pip install -q -r api/requirements.txt

if [ "${1:-}" = "--reset" ] || [ ! -f data/local/mulehunter.duckdb ]; then
  echo "› building local demo lakehouse (≈10 s)"
  .venv/bin/python -m api.local_build
fi

if [ ! -d web/node_modules ]; then
  echo "› installing web dependencies"
  (cd web && npm install --silent)
fi

unset TRINO_HOST
export MH_MODE=local

if [ "${1:-}" = "--prod" ]; then
  (cd web && npm run build --silent)
  echo "› MuleHunter on http://localhost:8000"
  exec .venv/bin/uvicorn api.main:app --host 127.0.0.1 --port 8000
fi

.venv/bin/uvicorn api.main:app --host 127.0.0.1 --port 8000 &
API_PID=$!
trap 'kill $API_PID 2>/dev/null' EXIT
echo "› API on http://localhost:8000/docs · web on http://localhost:5173"
cd web && npx vite --port 5173 --open
