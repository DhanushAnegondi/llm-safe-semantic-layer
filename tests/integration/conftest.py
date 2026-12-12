import importlib.util
import os
import secrets
from pathlib import Path

import psycopg
import pytest
from psycopg.conninfo import make_conninfo

ROOT = Path(__file__).resolve().parents[2]
LOGIN_ROLES = {
    "loader": "wh.loader_pw",
    "semlayer_runner": "wh.runner_pw",
    "ontology_reader": "wh.ontology_pw",
    "sim_reader": "wh.sim_pw",
}


def load_migrate():
    spec = importlib.util.spec_from_file_location("wh_migrate", ROOT / "sql" / "migrate.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="session")
def warehouse():
    base_dsn = os.environ.get("PG_TEST_DSN")
    if not base_dsn:
        pytest.fail("PG_TEST_DSN is not set; point it at a throwaway postgres:17 superuser DSN")
    dbname = "m12_" + secrets.token_hex(4)
    passwords = {setting: secrets.token_hex(8) for setting in LOGIN_ROLES.values()}
    with psycopg.connect(base_dsn, autocommit=True) as admin:
        admin.execute(f'create database "{dbname}"')
    dsn = make_conninfo(base_dsn, dbname=dbname)
    try:
        load_migrate().apply(dsn, passwords)
        yield {
            "super": dsn,
            "as": lambda role: make_conninfo(
                dsn, user=role, password=passwords[LOGIN_ROLES[role]]
            ),
        }
    finally:
        with psycopg.connect(base_dsn, autocommit=True) as admin:
            admin.execute(f'drop database if exists "{dbname}" with (force)')
