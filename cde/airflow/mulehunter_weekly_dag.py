"""CDE Airflow DAG - weekly MuleHunter loop across CDE and Cloudera AI.

  I4C feed (CDE Spark, Iceberg WAP) -> materialise features (Cloudera AI job, Trino)
  -> retrain + register (Cloudera AI job, MLflow) -> batch score + alerts (Cloudera AI job)

Airflow Variables required:
  mh_cai_host        https://<cloudera-ai-workbench-domain>
  mh_cai_api_key     Cloudera AI API key (User Settings > API Keys, API v2)
  mh_cai_project_id  project id (visible in the project URL / via the API)
  mh_cai_job_ids     JSON {"features": "<id>", "retrain": "<id>", "score": "<id>"}
"""
import json
import time
from datetime import datetime, timedelta

import requests
from airflow import DAG
from airflow.models import Variable
from airflow.operators.python import PythonOperator
from cloudera.cdp.airflow.operators.cde_operator import CDEJobRunOperator


def run_cai_job(job_key: str, timeout_min: int = 60, **_):
    host = Variable.get("mh_cai_host").rstrip("/")
    headers = {"Authorization": f"Bearer {Variable.get('mh_cai_api_key')}"}
    project = Variable.get("mh_cai_project_id")
    job_id = json.loads(Variable.get("mh_cai_job_ids"))[job_key]
    base = f"{host}/api/v2/projects/{project}/jobs/{job_id}/runs"
    run = requests.post(base, headers=headers, json={}, timeout=60)
    run.raise_for_status()
    run_id = run.json()["id"]
    deadline = time.time() + timeout_min * 60
    while time.time() < deadline:
        status = requests.get(f"{base}/{run_id}", headers=headers, timeout=60).json().get("status")
        if status == "ENGINE_SUCCEEDED":
            return run_id
        if status in ("ENGINE_FAILED", "ENGINE_STOPPED", "ENGINE_TIMEDOUT"):
            raise RuntimeError(f"Cloudera AI job {job_key} finished with {status}")
        time.sleep(20)
    raise TimeoutError(f"Cloudera AI job {job_key} did not finish in {timeout_min} min")


with DAG(
    dag_id="mulehunter_weekly",
    start_date=datetime(2026, 10, 1),
    schedule_interval="0 2 * * 1",          # Mondays 02:00
    catchup=False,
    default_args={"retries": 1, "retry_delay": timedelta(minutes=5)},
    tags=["mulehunter", "fraud"],
) as dag:
    i4c_feed = CDEJobRunOperator(task_id="i4c_feed_wap", job_name="mh-02-wap-i4c-feed")
    features = PythonOperator(task_id="materialize_features", python_callable=run_cai_job,
                              op_kwargs={"job_key": "features"})
    retrain = PythonOperator(task_id="retrain_register", python_callable=run_cai_job,
                             op_kwargs={"job_key": "retrain", "timeout_min": 90})
    score = PythonOperator(task_id="batch_score_alerts", python_callable=run_cai_job,
                           op_kwargs={"job_key": "score"})
    i4c_feed >> features >> retrain >> score
