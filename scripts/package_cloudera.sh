#!/usr/bin/env bash
# Build the lean deployment bundle for Cloudera AI: everything the project needs, nothing it does not.
#
#   bash scripts/package_cloudera.sh        # -> build/MuleHunter-cloudera-<date>.zip
#
# Included: pipeline code (src, sql, feature_store, jobs, cde, model, notebooks, scripts), the API, the
# Streamlit and web launchers, config, docs, AMP spec and the PRE-BUILT web app (web/dist), so Cloudera AI needs
# no Node.js. Excluded: web sources and node_modules, virtualenvs, local demo data, trained artifacts, caches.
set -euo pipefail
cd "$(dirname "$0")/.."

if command -v npm >/dev/null; then
  echo "› building web app"
  (cd web && { [ -d node_modules ] || npm install --silent; } && npm run build --silent)
elif [ ! -f web/dist/index.html ]; then
  echo "web/dist is missing and npm is not installed - build the web app on a machine with Node 20+" >&2
  exit 1
fi

OUT=build/MuleHunter-cloudera-$(date +%Y%m%d).zip
mkdir -p build
rm -f "$OUT"
zip -rq "$OUT" \
  .project-metadata.yaml README.md requirements.txt constraints-cloudera.txt cdsw-build.sh .gitignore \
  .streamlit api app cde config docs feature_store jobs model notebooks scripts sql src web/dist \
  -x '*.DS_Store' '*__pycache__*' '*.pyc' '*.ipynb_checkpoints*' 'model/artifacts/*'
echo "› $(du -h "$OUT" | cut -f1)  $OUT"
echo "  Cloudera AI: New Project → Local Files → upload this zip (or push the same tree to Git)"
