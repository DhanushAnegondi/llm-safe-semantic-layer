import importlib.util
import os
import secrets
from pathlib import Path

import psycopg
import pytest
from psycopg.conninfo import make_conninfo

ROOT = Path(__file__).resolve().parents[1]
PASSWORD_SETTINGS = ("wh.loader_pw", "wh.runner_pw", "wh.ontology_pw", "wh.sim_pw")


@pytest.fixture(scope="session")
def pg_test_dsn():
    base_dsn = os.environ.get("PG_TEST_DSN")
    if not base_dsn:
        pytest.fail("PG_TEST_DSN is not set; point it at a throwaway postgres:17 superuser DSN")
    with psycopg.connect(base_dsn, autocommit=True) as admin:
        stack = admin.execute("select 1 from pg_database where datname = 'warehouse'").fetchone()
    if stack:
        pytest.fail(
            "PG_TEST_DSN points at a cluster with a 'warehouse' database (the compose stack): roles are cluster-wide "
            "and migrate.apply would reset their passwords; use a throwaway postgres:17"
        )
    return base_dsn


@pytest.fixture(scope="module")
def frozen(pg_test_dsn):
    base_dsn = pg_test_dsn
    dbname = "m21_" + secrets.token_hex(4)
    spec = importlib.util.spec_from_file_location("wh_migrate", ROOT / "sql" / "migrate.py")
    migrate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migrate)
    with psycopg.connect(base_dsn, autocommit=True) as admin:
        admin.execute(f'create database "{dbname}"')
    dsn = make_conninfo(base_dsn, dbname=dbname)
    try:
        migrate.apply(dsn, {setting: secrets.token_hex(8) for setting in PASSWORD_SETTINGS})
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute((ROOT / "tests" / "fixtures" / "warehouse.sql").read_text())
        yield dsn
    finally:
        with psycopg.connect(base_dsn, autocommit=True) as admin:
            admin.execute(f'drop database if exists "{dbname}" with (force)')
