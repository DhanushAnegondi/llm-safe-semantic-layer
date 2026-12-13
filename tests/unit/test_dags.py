import os
import sys
import types
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

pytest.importorskip("airflow")

from airflow.dag_processing.dagbag import DagBag  # noqa: E402
from airflow.timetables.base import TimeRestriction  # noqa: E402
from airflow.timetables.interval import CronDataIntervalTimetable  # noqa: E402

DAGS = Path(__file__).resolve().parents[2] / "dags"
os.environ.setdefault("ORDERS_START_DATE", "2026-12-13T00:00Z")
HOUR = datetime(2026, 12, 12, 18, tzinfo=UTC)

SHAPE = {
    "reference_daily": ("30 8 * * *", False, 16, 2, timedelta(minutes=5)),
    "weather_hourly": ("0 * * * *", False, 16, 3, timedelta(minutes=2)),
    "orders_hourly": ("0 * * * *", True, 1, 3, timedelta(minutes=2)),
    "semantic_nightly": ("0 9 * * *", False, 16, 1, timedelta(minutes=10)),
}

ORDER = {
    "reference_daily": {
        "land_osm": {"load_staging", "all_landed"},
        "land_datasf": {"load_staging", "all_landed"},
        "land_mealdb": {"load_staging", "all_landed"},
        "all_landed": set(),
        "load_staging": {"build_dims"},
        "build_dims": {"dq_gate"},
        "dq_gate": {"obskit"},
        "obskit": set(),
    },
    "weather_hourly": {
        "land_forecast": {"upsert_weather"},
        "upsert_weather": {"dq_gate"},
        "dq_gate": {"obskit"},
        "obskit": set(),
    },
    "orders_hourly": {"wait_closed": {"fold_and_merge"}, "fold_and_merge": {"obskit"}, "obskit": set()},
    "semantic_nightly": {
        "verify_certified": {"golden_drift"},
        "golden_drift": {"refresh_value_index"},
        "refresh_value_index": {"ontology_refresh"},
        "ontology_refresh": set(),
    },
}


@pytest.fixture(scope="module")
def bag():
    return DagBag(dag_folder=str(DAGS), bundle_path=DAGS, bundle_name="dags")


def fake(monkeypatch, name, **attrs):
    parts = name.split(".")
    for i in range(1, len(parts) + 1):
        monkeypatch.setitem(sys.modules, ".".join(parts[:i]), types.ModuleType(".".join(parts[:i])))
    for key, value in attrs.items():
        setattr(sys.modules[name], key, value)


def test_dagbag_parses_the_four_dags_without_errors(bag):
    assert bag.import_errors == {}
    assert sorted(bag.dags) == sorted(SHAPE)


@pytest.mark.parametrize("dag_id", SHAPE)
def test_dag_schedule_catchup_concurrency_retries(bag, dag_id):
    cron, catchup, active_runs, retries, delay = SHAPE[dag_id]
    dag = bag.dags[dag_id]
    assert isinstance(dag.timetable, CronDataIntervalTimetable)
    assert dag.timetable.summary == cron
    assert dag.catchup is catchup
    assert dag.max_active_runs == active_runs
    assert dag.default_args["retries"] == retries
    assert dag.default_args["retry_delay"] == delay
    assert dag.dagrun_timeout is not None


@pytest.mark.parametrize("dag_id", SHAPE)
def test_task_order(bag, dag_id):
    dag = bag.dags[dag_id]
    assert {t.task_id: set(t.downstream_task_ids) for t in dag.tasks} == ORDER[dag_id]


def test_orders_hourly_sensor_reschedules_for_at_most_two_hours(bag):
    sensor = bag.dags["orders_hourly"].get_task("wait_closed")
    assert (sensor.mode, sensor.poke_interval, sensor.timeout) == ("reschedule", 60, 7200)


def test_orders_hourly_timetable_yields_hour_intervals(bag):
    timetable = bag.dags["orders_hourly"].timetable
    restriction = TimeRestriction(earliest=HOUR, latest=None, catchup=True)
    first = timetable.next_dagrun_info(last_automated_data_interval=None, restriction=restriction)
    second = timetable.next_dagrun_info(last_automated_data_interval=first.data_interval, restriction=restriction)
    one = timedelta(hours=1)
    assert (first.data_interval.start, first.data_interval.end) == (HOUR, HOUR + one)
    assert (second.data_interval.start, second.data_interval.end) == (HOUR + one, HOUR + 2 * one)


def test_semantic_nightly_runs_at_09_utc_over_the_previous_day(bag):
    timetable = bag.dags["semantic_nightly"].timetable
    info = timetable.next_dagrun_info(
        last_automated_data_interval=None,
        restriction=TimeRestriction(earliest=datetime(2026, 12, 11, 9, tzinfo=UTC), latest=None, catchup=True),
    )
    assert info.data_interval.end - info.data_interval.start == timedelta(days=1)
    assert info.data_interval.end == datetime(2026, 12, 12, 9, tzinfo=UTC)


def orders_modules(monkeypatch, stats):
    fold_hour = MagicMock(return_value=stats)
    closed_files = MagicMock(return_value=[Path("a.jsonl")])
    merge_hour = MagicMock(return_value={"fct_orders": 3})
    dq = MagicMock()
    fake(monkeypatch, "foodflow.spark.fold", closed_files=closed_files, fold_hour=fold_hour)
    fake(monkeypatch, "foodflow.load.merge", merge_hour=merge_hour)
    fake(monkeypatch, "dqkit", run=dq.run, gate=dq.gate)
    fake(monkeypatch, "psycopg", connect=MagicMock())
    fake(monkeypatch, "pyspark.sql", SparkSession=MagicMock())
    monkeypatch.setenv("LANDING_DIR", "/data/landing")
    monkeypatch.setenv("STAGING_DIR", "/data/staging")
    monkeypatch.setenv("WH_LOADER_DSN", "postgresql://x")
    monkeypatch.setenv("SPARK_REMOTE", "sc://x")
    return closed_files, merge_hour, dq


def stats(**over):
    base = {"lines": 10, "parsed": 9, "parse_failed": 1}
    return types.SimpleNamespace(**{**base, **over})


def test_orders_hourly_interval_is_arrival_hour(bag, monkeypatch):
    closed_files, merge_hour, dq = orders_modules(monkeypatch, stats())
    task = bag.dags["orders_hourly"].get_task("fold_and_merge")
    task.python_callable(data_interval_start=HOUR, data_interval_end=HOUR + timedelta(hours=1))
    assert closed_files.call_args.args[1] == HOUR
    args = merge_hour.call_args.args
    assert (args[1], args[2]) == (HOUR, HOUR + timedelta(hours=1))
    args[5](args[0])
    assert dq.run.call_args.args[0] == "orders_hourly"
    assert dq.run.call_args.args[2:] == (HOUR, HOUR + timedelta(hours=1))
    dq.gate.assert_called_once()


@pytest.mark.parametrize(
    "start,end",
    [(HOUR + timedelta(minutes=30), HOUR + timedelta(minutes=90)), (HOUR, HOUR + timedelta(hours=2)), (HOUR, HOUR)],
)
def test_orders_hourly_rejects_an_interval_that_is_not_one_arrival_hour(bag, monkeypatch, start, end):
    _, merge_hour, _ = orders_modules(monkeypatch, stats())
    task = bag.dags["orders_hourly"].get_task("fold_and_merge")
    with pytest.raises(ValueError):
        task.python_callable(data_interval_start=start, data_interval_end=end)
    merge_hour.assert_not_called()


def test_reference_daily_run_goes_red_when_a_land_task_fails(bag):
    dag = bag.dags["reference_daily"]
    leaf = dag.get_task("all_landed")
    assert leaf.upstream_task_ids == {"land_osm", "land_datasf", "land_mealdb"}
    assert leaf.trigger_rule == "all_success"
    assert dag.get_task("load_staging").trigger_rule == "all_done"


def test_reference_daily_load_staging_passes_the_committed_seeds(bag, monkeypatch):
    load = MagicMock(return_value={})
    fake(monkeypatch, "foodflow.reference.dims", load_staging=load)
    fake(monkeypatch, "foodflow.sources", latest_landed=lambda landing, source, day: landing / source)
    fake(monkeypatch, "psycopg", connect=MagicMock())
    monkeypatch.setenv("LANDING_DIR", "/data/landing")
    monkeypatch.setenv("SEED_DIR", "/opt/airflow/seed")
    monkeypatch.setenv("WH_LOADER_DSN", "postgresql://x")
    end = datetime(2026, 12, 12, 8, tzinfo=UTC)
    bag.dags["reference_daily"].get_task("load_staging").python_callable(data_interval_end=end)
    paths = load.call_args.args[1]
    assert paths["ids"] == Path("/opt/airflow/seed/restaurant_ids.csv")
    assert paths["zone_ids"] == Path("/opt/airflow/seed/zone_ids.csv")


def test_weather_hourly_as_of_hour_is_interval_end(bag, monkeypatch):
    rows = MagicMock()
    fake(monkeypatch, "foodflow.sources.weather", weather_rows=rows, upsert_weather=MagicMock())
    fake(monkeypatch, "psycopg", connect=MagicMock())
    monkeypatch.setenv("LANDING_DIR", "/data/landing")
    monkeypatch.setenv("WH_LOADER_DSN", "postgresql://x")
    end = HOUR + timedelta(hours=1)
    bag.dags["weather_hourly"].get_task("upsert_weather").python_callable("/x/response.json", data_interval_end=end)
    assert rows.call_args.args[2] == end


def test_semantic_nightly_day_is_the_previous_los_angeles_day(bag, monkeypatch):
    drift = MagicMock(return_value=[])
    fake(monkeypatch, "semlayer.drift", golden_drift=drift)
    fake(monkeypatch, "semlayer.catalog", load_catalog=MagicMock())
    fake(monkeypatch, "psycopg", connect=MagicMock())
    monkeypatch.setenv("SEMANTIC_DIR", "/s")
    monkeypatch.setenv("WH_LOADER_DSN", "postgresql://x")
    end = datetime(2026, 12, 12, 9, tzinfo=UTC)
    bag.dags["semantic_nightly"].get_task("golden_drift").python_callable(data_interval_end=end)
    assert drift.call_args.args[3] == date(2026, 12, 11)


def test_semantic_nightly_reads_reference_sql_where_the_catalog_keeps_it(bag, monkeypatch):
    drift = MagicMock(return_value=[])
    fake(monkeypatch, "semlayer.drift", golden_drift=drift)
    fake(monkeypatch, "semlayer.catalog", load_catalog=MagicMock())
    fake(monkeypatch, "psycopg", connect=MagicMock())
    monkeypatch.setenv("SEMANTIC_DIR", str(DAGS.parent / "semantic"))
    monkeypatch.setenv("WH_LOADER_DSN", "postgresql://x")
    bag.dags["semantic_nightly"].get_task("golden_drift").python_callable(data_interval_end=HOUR)
    assert (drift.call_args.args[2] / "gmv.sql").is_file()


def attempt_cost(task):
    if hasattr(task, "poke_interval"):
        return task.timeout
    backoff = 2 * task.retry_delay.total_seconds() * (2**task.retries - 1)
    return (task.retries + 1) * task.execution_timeout.total_seconds() + backoff


def critical_path(task):
    return attempt_cost(task) + max((critical_path(t) for t in task.downstream_list), default=0)


@pytest.mark.parametrize("dag_id", SHAPE)
def test_worst_case_run_fits_dagrun_timeout(bag, dag_id):
    dag = bag.dags[dag_id]
    roots = [t for t in dag.tasks if not t.upstream_task_ids]
    assert max(critical_path(t) for t in roots) <= dag.dagrun_timeout.total_seconds()


def test_semantic_nightly_fails_on_nonzero_drift(bag, monkeypatch):
    row = types.SimpleNamespace(metric="gmv", delta=1)
    fake(monkeypatch, "semlayer.drift", golden_drift=MagicMock(return_value=[row]))
    fake(monkeypatch, "semlayer.catalog", load_catalog=MagicMock())
    fake(monkeypatch, "psycopg", connect=MagicMock())
    monkeypatch.setenv("SEMANTIC_DIR", "/s")
    monkeypatch.setenv("WH_LOADER_DSN", "postgresql://x")
    with pytest.raises(RuntimeError, match="gmv"):
        bag.dags["semantic_nightly"].get_task("golden_drift").python_callable(data_interval_end=HOUR)


def test_semantic_nightly_skip_ontology_param_skips_the_refresh(bag, monkeypatch):
    from airflow.sdk.exceptions import AirflowSkipException

    client = MagicMock()
    fake(monkeypatch, "semlayer.ontology.client", AOClient=client, refresh=MagicMock())
    fake(monkeypatch, "psycopg", connect=MagicMock())
    with pytest.raises(AirflowSkipException):
        bag.dags["semantic_nightly"].get_task("ontology_refresh").python_callable(
            data_interval_end=HOUR, params={"skip_ontology": True}
        )
    client.assert_not_called()


def test_orders_hourly_starts_at_orders_start_date_so_catchup_never_waits_on_hours_before_landing(monkeypatch):
    monkeypatch.setenv("ORDERS_START_DATE", "2026-12-13T05:00Z")
    one = DagBag(dag_folder=str(DAGS / "orders_hourly.py"), bundle_path=DAGS, bundle_name="dags")
    assert one.dags["orders_hourly"].start_date == datetime(2026, 12, 13, 5, tzinfo=UTC)


RUN_AFTER = datetime(2026, 12, 13, 0, 25, tzinfo=UTC)
MANUAL = {"data_interval_start": None, "data_interval_end": None, "dag_run": SimpleNamespace(run_after=RUN_AFTER)}


def test_reference_daily_manual_run_without_interval_lands_and_loads_the_run_after_day(bag, monkeypatch):
    fetch, days = MagicMock(return_value=Path("/x")), []
    source = SimpleNamespace(fetch=fetch)
    fake(monkeypatch, "httpx", Client=MagicMock())
    fake(
        monkeypatch,
        "foodflow.sources",
        osm=source,
        datasf=source,
        mealdb=source,
        latest_landed=lambda landing, name, day: days.append(day) or landing / name,
    )
    fake(monkeypatch, "foodflow.reference.dims", load_staging=MagicMock(return_value={}))
    fake(monkeypatch, "psycopg", connect=MagicMock())
    for name, value in (("LANDING_DIR", "/l"), ("SEED_DIR", "/s"), ("WH_LOADER_DSN", "postgresql://x")):
        monkeypatch.setenv(name, value)
    dag = bag.dags["reference_daily"]
    dag.get_task("land_osm").python_callable(data_interval_end=None, dag_run=MANUAL["dag_run"])
    dag.get_task("load_staging").python_callable(data_interval_end=None, dag_run=MANUAL["dag_run"])
    assert fetch.call_args.args[1] == date(2026, 12, 13)
    assert set(days) == {date(2026, 12, 13)}


def test_reference_daily_manual_run_gates_and_alerts_on_the_day_ending_at_run_after(bag, monkeypatch):
    dq, emit = MagicMock(), MagicMock()
    fake(monkeypatch, "dqkit", run=dq.run, gate=dq.gate)
    fake(monkeypatch, "obskit", emit=emit, missing=MagicMock(), snapshot_freshness=MagicMock())
    fake(monkeypatch, "foodflow.sources", latest_landed=lambda landing, _, day: landing / "fetch_date=2026-12-13" / "x")
    fake(monkeypatch, "psycopg", connect=MagicMock())
    monkeypatch.setenv("WH_LOADER_DSN", "postgresql://x")
    monkeypatch.setenv("LANDING_DIR", "/l")
    dag = bag.dags["reference_daily"]
    dag.get_task("dq_gate").python_callable(**MANUAL)
    dag.get_task("obskit").python_callable(data_interval_start=None, dag_run=MANUAL["dag_run"])
    assert dq.run.call_args.args[2:4] == (RUN_AFTER - timedelta(days=1), RUN_AFTER)
    assert emit.call_args.kwargs["interval_start"] == RUN_AFTER - timedelta(days=1)


def test_reference_daily_obskit_checks_the_age_of_the_snapshots_load_staging_read(bag, monkeypatch):
    landed = {"osm": date(2026, 12, 13), "datasf": date(2026, 12, 12), "mealdb": date(2026, 12, 13)}
    days = []

    def latest(landing, source, day):
        days.append(day)
        return landing / "reference" / source / f"fetch_date={landed[source].isoformat()}" / "response.json"

    snapshot, emit = MagicMock(return_value="SNAP"), MagicMock()
    fake(monkeypatch, "obskit", emit=emit, missing=MagicMock(return_value="MISSING"), snapshot_freshness=snapshot)
    fake(monkeypatch, "foodflow.sources", latest_landed=latest)
    fake(monkeypatch, "psycopg", connect=MagicMock())
    monkeypatch.setenv("WH_LOADER_DSN", "postgresql://x")
    monkeypatch.setenv("LANDING_DIR", "/l")
    bag.dags["reference_daily"].get_task("obskit").python_callable(
        data_interval_start=None, data_interval_end=None, dag_run=MANUAL["dag_run"]
    )
    assert snapshot.call_args.args == (landed, timedelta(hours=24), RUN_AFTER)
    assert set(days) == {date(2026, 12, 13)}
    assert emit.call_args.args[0] == ["MISSING", "SNAP"]


def test_orders_hourly_volume_counts_arrival_hour_so_a_past_hour_loaded_now_is_not_empty(bag, monkeypatch):
    volume = MagicMock()
    fake(monkeypatch, "obskit", emit=MagicMock(), freshness=MagicMock(), volume=volume, queue_depth=MagicMock())
    fake(monkeypatch, "psycopg", connect=MagicMock())
    monkeypatch.setenv("WH_LOADER_DSN", "postgresql://x")
    monkeypatch.setenv("RABBITMQ_URL", "amqp://x")
    bag.dags["orders_hourly"].get_task("obskit").python_callable(
        data_interval_start=HOUR, data_interval_end=HOUR + timedelta(hours=1)
    )
    assert volume.call_args.args[1:3] == ("core.fct_orders", "last_arrival_hour")


def test_semantic_nightly_manual_run_without_interval_uses_the_la_day_before_run_after(bag, monkeypatch):
    drift, refresh = MagicMock(return_value=[]), MagicMock()
    fake(monkeypatch, "semlayer.drift", golden_drift=drift)
    fake(monkeypatch, "semlayer.catalog", load_catalog=MagicMock())
    fake(monkeypatch, "semlayer.ontology.client", AOClient=MagicMock(), refresh=refresh)
    fake(monkeypatch, "psycopg", connect=MagicMock())
    monkeypatch.setattr(Path, "read_text", lambda self: "token")
    for name in ("SEMANTIC_DIR", "WH_LOADER_DSN", "AO_TOKEN_FILE", "AO_API_URL", "SEMANTIC_DRAFTS_DIR"):
        monkeypatch.setenv(name, "/x")
    dag = bag.dags["semantic_nightly"]
    dag.get_task("golden_drift").python_callable(data_interval_end=None, dag_run=MANUAL["dag_run"])
    dag.get_task("ontology_refresh").python_callable(
        data_interval_end=None, dag_run=MANUAL["dag_run"], params={"skip_ontology": False}
    )
    assert drift.call_args.args[3] == date(2026, 12, 11)
    assert refresh.call_args.args[3] == date(2026, 12, 11)
