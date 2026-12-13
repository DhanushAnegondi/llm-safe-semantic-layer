import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

from airflow.sdk import dag, task
from airflow.timetables.interval import CronDataIntervalTimetable


@dag(
    schedule=CronDataIntervalTimetable("0 * * * *", timezone="UTC"),
    start_date=datetime(2026, 12, 12, tzinfo=UTC),
    catchup=False,
    dagrun_timeout=timedelta(hours=4),
    default_args={"retries": 3, "retry_delay": timedelta(minutes=2), "execution_timeout": timedelta(minutes=5)},
)
def weather_hourly():
    @task
    def land_forecast(data_interval_end=None):
        import httpx

        from foodflow.sources.weather import fetch_forecast

        with httpx.Client(timeout=30) as client:
            return str(fetch_forecast(Path(os.environ["LANDING_DIR"]), data_interval_end, client))

    @task
    def upsert_weather(path, data_interval_end=None):
        import psycopg

        from foodflow.sources.weather import upsert_weather as upsert
        from foodflow.sources.weather import weather_rows

        rows = weather_rows(Path(path), "forecast", data_interval_end)
        with psycopg.connect(os.environ["WH_LOADER_DSN"]) as conn:
            return {"read": len(rows), "written": upsert(conn, rows)}

    @task
    def dq_gate(data_interval_start=None, data_interval_end=None):
        import psycopg

        import dqkit

        with psycopg.connect(os.environ["WH_LOADER_DSN"]) as conn:
            dqkit.gate(
                dqkit.run(
                    "weather_hourly",
                    conn,
                    data_interval_start,
                    data_interval_end,
                    results_dsn=os.environ["WH_LOADER_DSN"],
                )
            )

    @task
    def obskit(data_interval_start=None, data_interval_end=None):
        import psycopg

        from obskit import emit, freshness, volume

        with psycopg.connect(os.environ["WH_LOADER_DSN"]) as conn:
            results = [
                freshness(conn, "core.fct_weather_hourly", "as_of_hour", timedelta(hours=2), data_interval_end),
                volume(
                    conn,
                    "core.fct_weather_hourly",
                    "hour_utc",
                    data_interval_end - timedelta(hours=48),
                    data_interval_end,
                    1,
                ),
            ]
            emit(
                results,
                source="weather_hourly",
                interval_start=data_interval_start,
                dsn=os.environ["WH_LOADER_DSN"],
                webhook_url=os.environ.get("OBSKIT_WEBHOOK_URL") or None,
            )

    upsert_weather(land_forecast()) >> dq_gate() >> obskit()


weather_hourly()
