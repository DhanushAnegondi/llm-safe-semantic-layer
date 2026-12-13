import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

from airflow.dag_processing.dagbag import DagBag

DAGS = Path("/opt/airflow/dags")
dag_id, start = sys.argv[1], datetime.fromisoformat(sys.argv[2]).astimezone(UTC)
dag = DagBag(dag_folder=str(DAGS / f"{dag_id}.py"), bundle_path=DAGS, bundle_name="dags").dags[dag_id]
span = timedelta(hours=1) if dag_id == "orders_hourly" else timedelta(days=1)
extra = {"dag_run": None} if dag_id == "reference_daily" else {}
dag.get_task("obskit").python_callable(data_interval_start=start, data_interval_end=start + span, **extra)
print("obskit task done", dag_id, start.isoformat())
