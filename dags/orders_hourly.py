import os
from datetime import datetime, timedelta
from pathlib import Path

from airflow.sdk import dag, task
from airflow.timetables.interval import CronDataIntervalTimetable


def arrival_hour(start, end):
    if start.minute or start.second or start.microsecond or end - start != timedelta(hours=1):
        raise ValueError(f"not one arrival hour: [{start}, {end})")
    return start


@dag(
    schedule=CronDataIntervalTimetable("0 * * * *", timezone="UTC"),
    start_date=datetime.fromisoformat(os.environ["ORDERS_START_DATE"]),
    catchup=True,
    max_active_runs=1,
    dagrun_timeout=timedelta(hours=5),
    default_args={"retries": 3, "retry_delay": timedelta(minutes=2)},
)
def orders_hourly():
    @task.sensor(poke_interval=60, timeout=7200, mode="reschedule", retries=0)
    def wait_closed(data_interval_start=None, data_interval_end=None):
        from foodflow.spark.fold import closed_files

        hour = arrival_hour(data_interval_start, data_interval_end)
        return closed_files(Path(os.environ["LANDING_DIR"]), hour) is not None

    @task(execution_timeout=timedelta(minutes=20))
    def fold_and_merge(data_interval_start=None, data_interval_end=None):
        import psycopg
        from pyspark.sql import SparkSession

        import dqkit
        from foodflow.load.merge import merge_hour
        from foodflow.spark.fold import closed_files, fold_hour

        hour = arrival_hour(data_interval_start, data_interval_end)
        files = closed_files(Path(os.environ["LANDING_DIR"]), hour)
        if files is None:
            raise RuntimeError(f"no _CLOSED for {hour}")
        out_dir = Path(os.environ["STAGING_DIR"]) / "fold" / f"arrival_hour={hour:%Y-%m-%dT%H}"
        spark = SparkSession.builder.remote(os.environ["SPARK_REMOTE"]).getOrCreate()
        stats = fold_hour(spark, files, out_dir)

        def gate(conn):
            dqkit.gate(
                dqkit.run("orders_hourly", conn, hour, data_interval_end, results_dsn=os.environ["WH_LOADER_DSN"])
            )

        with psycopg.connect(os.environ["WH_LOADER_DSN"]) as conn:
            changed = merge_hour(conn, hour, data_interval_end, out_dir, stats, gate)
        fold = {"lines": stats.lines, "parsed": stats.parsed, "parse_failed": stats.parse_failed}
        return {"fold": fold, "changed": changed}

    @task(execution_timeout=timedelta(minutes=5))
    def obskit(data_interval_start=None, data_interval_end=None):
        import psycopg

        from obskit import emit, freshness, queue_depth, volume

        with psycopg.connect(os.environ["WH_LOADER_DSN"]) as conn:
            results = [
                freshness(conn, "core.fct_orders", "last_arrival_hour", timedelta(hours=2), data_interval_end),
                volume(conn, "core.fct_orders", "last_arrival_hour", data_interval_start, data_interval_end, 1),
                queue_depth(os.environ["RABBITMQ_URL"], "orders.events.q", 10_000),
                queue_depth(os.environ["RABBITMQ_URL"], "orders.events.dlq", 0),
            ]
            emit(
                results,
                source="orders_hourly",
                interval_start=data_interval_start,
                dsn=os.environ["WH_LOADER_DSN"],
                webhook_url=os.environ.get("OBSKIT_WEBHOOK_URL") or None,
            )

    wait_closed() >> fold_and_merge() >> obskit()


orders_hourly()
