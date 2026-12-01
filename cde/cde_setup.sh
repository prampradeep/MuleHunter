#!/usr/bin/env bash
# Creates the CDE resources and Spark jobs for MuleHunter.
# Prereqs: CDE CLI configured for your Virtual Cluster (~/.cde/config.yaml: vcluster-endpoint, user) and
#          the Iceberg tables created in Trino (sql/01_create_schema_tables.sql / notebook 00).
# Usage:   bash cde/cde_setup.sh            # create everything
#          bash cde/cde_setup.sh run small  # also run data generation at the given scale
set -euo pipefail
cd "$(dirname "$0")/.."

CODE_RES=${CODE_RES:-mulehunter-code}
PYENV_RES=${PYENV_RES:-mulehunter-pyenv}
DB=${MH_SCHEMA:-mulehunter}

# Iceberg on the shared SDX Hive Metastore -> the same tables Trino sees
ICEBERG_CONF=(
  --conf spark.sql.extensions=org.apache.iceberg.spark.extensions.IcebergSparkSessionExtensions
  --conf spark.sql.catalog.spark_catalog=org.apache.iceberg.spark.SparkSessionCatalog
  --conf spark.sql.catalog.spark_catalog.type=hive
  --conf spark.sql.session.timeZone=Asia/Kolkata
)

echo "==> packaging src/mulehunter"
mkdir -p build
rm -f build/mulehunter_src.zip
(cd src && zip -qr ../build/mulehunter_src.zip mulehunter -x '*__pycache__*')

echo "==> python env resource ($PYENV_RES)"
cde resource describe --name "$PYENV_RES" >/dev/null 2>&1 || \
  cde resource create --name "$PYENV_RES" --type python-env --python-version python3
cde resource upload --name "$PYENV_RES" --local-path cde/requirements.txt

echo "==> code resource ($CODE_RES)"
cde resource describe --name "$CODE_RES" >/dev/null 2>&1 || cde resource create --name "$CODE_RES" --type files
cde resource upload --name "$CODE_RES" \
  --local-path build/mulehunter_src.zip \
  --local-path cde/jobs/01_generate_data.py \
  --local-path cde/jobs/02_iceberg_wap_suspect_registry.py \
  --local-path cde/jobs/03_iceberg_tag_model_snapshots.py

create_job () {   # name app_file driver_mem executor_mem executors
  cde job delete --name "$1" >/dev/null 2>&1 || true
  cde job create --name "$1" --type spark \
    --mount-1-resource "$CODE_RES" --python-env-resource-name "$PYENV_RES" \
    --application-file "$2" --py-file mulehunter_src.zip \
    --driver-memory "$3" --executor-memory "$4" --num-executors "$5" \
    "${ICEBERG_CONF[@]}" --arg --database --arg "$DB"
  echo "  created job $1"
}

echo "==> jobs"
create_job mh-01-generate      01_generate_data.py                 8g 4g 2
create_job mh-02-wap-i4c-feed  02_iceberg_wap_suspect_registry.py  2g 2g 1
create_job mh-03-tag-model     03_iceberg_tag_model_snapshots.py   2g 2g 1

if [[ "${1:-}" == "run" ]]; then
  SCALE=${2:-small}
  echo "==> running mh-01-generate (scale=$SCALE)"
  cde job run --name mh-01-generate --arg --scale --arg "$SCALE" --wait
fi

cat <<EOF

Done. Next:
  cde job run --name mh-01-generate --arg --scale --arg small          # load data
  cde job run --name mh-02-wap-i4c-feed --arg --bad-batch              # WAP blocks a bad feed
  cde job run --name mh-02-wap-i4c-feed                                # WAP publishes a clean feed
  cde job run --name mh-03-tag-model --arg --model-version --arg 1     # after notebook 05 registers v1
Airflow (optional): cde resource upload --name $CODE_RES --local-path cde/airflow/mulehunter_weekly_dag.py
                    cde job create --name mh-weekly-pipeline --type airflow --mount-1-resource $CODE_RES \\
                                   --dag-file mulehunter_weekly_dag.py
EOF
