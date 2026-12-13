import os
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from airflow.sdk import dag, task
from airflow.timetables.interval import CronDataIntervalTimetable


def la_day(data_interval_end, dag_run) -> date:
    end = data_interval_end or dag_run.run_after
    return end.astimezone(ZoneInfo("America/Los_Angeles")).date() - timedelta(days=1)


def reference_sql_dir() -> Path:
    return Path(os.environ["SEMANTIC_DIR"]) / "golden" / "reference"


@dag(
    schedule=CronDataIntervalTimetable("0 9 * * *", timezone="UTC"),
    start_date=datetime(2026, 12, 12, tzinfo=UTC),
    catchup=False,
    dagrun_timeout=timedelta(hours=7),
    params={"skip_ontology": False},
    default_args={"retries": 1, "retry_delay": timedelta(minutes=10), "execution_timeout": timedelta(minutes=30)},
)
def semantic_nightly():
    @task
    def verify_certified():
        import psycopg

        from semlayer.catalog import load_catalog
        from semlayer.ontology.verify import verify_certified as verify

        catalog = load_catalog(Path(os.environ["SEMANTIC_DIR"]))
        with psycopg.connect(os.environ["WH_LOADER_DSN"]) as conn:
            report = verify(conn, catalog, reference_sql_dir())
        rejected = [v.name for v in report.verdicts if v.verdict == "rejected"]
        if rejected:
            raise RuntimeError(f"certified objects rejected: {rejected}")

    @task
    def golden_drift(data_interval_end=None, dag_run=None):
        import psycopg

        from semlayer.catalog import load_catalog
        from semlayer.drift import golden_drift as drift

        catalog = load_catalog(Path(os.environ["SEMANTIC_DIR"]))
        with psycopg.connect(os.environ["WH_LOADER_DSN"]) as conn:
            rows = drift(conn, catalog, reference_sql_dir(), la_day(data_interval_end, dag_run))
        drifted = [r.metric for r in rows if r.delta != 0]
        if drifted:
            raise RuntimeError(f"golden drift on {drifted}")

    @task
    def refresh_value_index():
        import psycopg

        from semlayer.catalog import load_catalog
        from semlayer.selector.values import refresh_value_index as refresh

        catalog = load_catalog(Path(os.environ["SEMANTIC_DIR"]))
        with psycopg.connect(os.environ["WH_LOADER_DSN"]) as conn:
            return refresh(conn, catalog)

    @task(execution_timeout=timedelta(minutes=45))
    def ontology_refresh(data_interval_end=None, dag_run=None, params=None):
        import psycopg
        from airflow.sdk.exceptions import AirflowSkipException

        from semlayer.ontology.client import AOClient, refresh

        if params["skip_ontology"]:
            raise AirflowSkipException("skip_ontology")
        token = Path(os.environ["AO_TOKEN_FILE"]).read_text().strip()
        client = AOClient(os.environ["AO_API_URL"], token)
        with psycopg.connect(os.environ["WH_LOADER_DSN"]) as conn:
            drafts = Path(os.environ["SEMANTIC_DRAFTS_DIR"])
            refresh(client, conn, drafts, la_day(data_interval_end, dag_run), reference_sql_dir())

    verify_certified() >> golden_drift() >> refresh_value_index() >> ontology_refresh()


semantic_nightly()
