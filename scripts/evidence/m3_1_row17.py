import hashlib
import json
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

from airflow.dag_processing.dagbag import DagBag

DAGS = Path("/opt/airflow/dags")
HOUR = datetime(2030, 1, 1, 0, tzinfo=UTC)


def inject_unparseable_hour(landing: Path) -> Path:
    folder = landing / "events" / "arrival_date=2030-01-01" / "arrival_hour=00"
    folder.mkdir(parents=True, exist_ok=True)
    body = b'{"not": "an event"}\n' * 3
    (folder / "part-m31-0-00000.jsonl").write_bytes(body)
    manifest = {
        "arrival_hour": "2030-01-01T00:00:00Z",
        "collector_id": "m31",
        "files": [
            {
                "name": "part-m31-0-00000.jsonl",
                "lines": 3,
                "bytes": len(body),
                "sha256": hashlib.sha256(body).hexdigest(),
            }
        ],
    }
    (folder / "_CLOSED").write_text(json.dumps(manifest))
    return folder


def attempt(task, start, end) -> None:
    try:
        print("returned", task.python_callable(data_interval_start=start, data_interval_end=end))
    except Exception as exc:
        print("raised", type(exc).__name__, str(exc)[:300])


task = DagBag(dag_folder=str(DAGS / "orders_hourly.py"), bundle_path=DAGS, bundle_name="dags").dags[
    "orders_hourly"
].get_task("fold_and_merge")
if sys.argv[1] == "wrong-interval":
    start = datetime(2026, 12, 13, 0, 30, tzinfo=UTC)
    attempt(task, start, start + timedelta(hours=1))
else:
    print("injected", inject_unparseable_hour(Path(os.environ["LANDING_DIR"])))
    attempt(task, HOUR, HOUR + timedelta(hours=1))
