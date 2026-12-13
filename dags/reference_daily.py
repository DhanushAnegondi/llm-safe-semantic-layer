import os
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from airflow.sdk import dag, task
from airflow.timetables.interval import CronDataIntervalTimetable

SOURCES = ("osm", "datasf", "mealdb")


def interval(start, end, dag_run):
    if end is None:
        return dag_run.run_after - timedelta(days=1), dag_run.run_after
    return start, end


@dag(
    schedule=CronDataIntervalTimetable("30 8 * * *", timezone="UTC"),
    start_date=datetime(2026, 12, 12, tzinfo=UTC),
    catchup=False,
    dagrun_timeout=timedelta(hours=6),
    default_args={"retries": 2, "retry_delay": timedelta(minutes=5), "execution_timeout": timedelta(minutes=10)},
)
def reference_daily():
    def land(source):
        @task(task_id=f"land_{source}")
        def land_source(data_interval_end=None, dag_run=None):
            import httpx

            from foodflow.sources import datasf, mealdb, osm

            fetch = {"osm": osm, "datasf": datasf, "mealdb": mealdb}[source].fetch
            with httpx.Client(timeout=60) as client:
                day = interval(None, data_interval_end, dag_run)[1].date()
                return str(fetch(Path(os.environ["LANDING_DIR"]), day, client))

        return land_source()

    @task
    def all_landed():
        pass

    @task(trigger_rule="all_done")
    def load_staging(data_interval_end=None, dag_run=None):
        import psycopg

        from foodflow.reference.dims import load_staging as load
        from foodflow.sources import latest_landed

        landing = Path(os.environ["LANDING_DIR"])
        seed = Path(os.environ["SEED_DIR"])
        day = interval(None, data_interval_end, dag_run)[1].date()
        paths = {s: latest_landed(landing, s, day) for s in SOURCES}
        paths |= {"ids": seed / "restaurant_ids.csv", "zone_ids": seed / "zone_ids.csv"}
        with psycopg.connect(os.environ["WH_LOADER_DSN"]) as conn:
            return load(conn, paths)

    @task
    def build_dims():
        import psycopg

        from foodflow.reference.dims import build_dims as build

        with psycopg.connect(os.environ["WH_LOADER_DSN"]) as conn:
            return build(conn, int(os.environ["SIM_SEED"]))

    @task
    def dq_gate(data_interval_start=None, data_interval_end=None, dag_run=None):
        import psycopg

        import dqkit

        start, end = interval(data_interval_start, data_interval_end, dag_run)
        with psycopg.connect(os.environ["WH_LOADER_DSN"]) as conn:
            dqkit.gate(
                dqkit.run(
                    "reference_daily",
                    conn,
                    start,
                    end,
                    results_dsn=os.environ["WH_LOADER_DSN"],
                )
            )

    @task
    def obskit(data_interval_start=None, data_interval_end=None, dag_run=None):
        import psycopg

        from foodflow.sources import latest_landed
        from obskit import emit, missing, snapshot_freshness

        start, end = interval(data_interval_start, data_interval_end, dag_run)
        landing = Path(os.environ["LANDING_DIR"])
        fetched = {
            s: date.fromisoformat(latest_landed(landing, s, end.date()).parent.name.removeprefix("fetch_date="))
            for s in SOURCES
        }
        with psycopg.connect(os.environ["WH_LOADER_DSN"]) as conn:
            results = [
                missing(conn, "core.dim_restaurant", ["cuisine", "zone_id"], 0.0),
                snapshot_freshness(fetched, timedelta(hours=24), end),
            ]
            emit(
                results,
                source="reference_daily",
                interval_start=start,
                dsn=os.environ["WH_LOADER_DSN"],
                webhook_url=os.environ.get("OBSKIT_WEBHOOK_URL") or None,
            )

    lands = [land(s) for s in SOURCES]
    lands >> load_staging() >> build_dims() >> dq_gate() >> obskit()
    lands >> all_landed()


reference_daily()
