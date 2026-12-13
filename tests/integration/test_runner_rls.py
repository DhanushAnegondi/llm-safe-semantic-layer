import hashlib
from datetime import UTC, datetime
from pathlib import Path

import psycopg
import pytest

from semlayer import runner
from semlayer.catalog import load_catalog
from semlayer.model import Catalog, Compiled, Spec
from semlayer.selector.select import Selection

OIDS = [f"00000000-0000-0000-0000-00000000010{i}" for i in range(1, 6)]
REGION_SQL = "select region, count(*)::int as orders from core.fct_orders group by region order by region"
SPEC = Spec(("orders",), ("region",), (), (), None, (), 1000)
CATALOG = Catalog(models={}, metrics={}, definitions_version="sha256:test")


def compiled(sql: str) -> Compiled:
    return Compiled(sql, hashlib.sha256(sql.encode()).hexdigest(), {"orders": 1}, "sha256:test")


@pytest.fixture(scope="module")
def db(warehouse):
    with psycopg.connect(warehouse["super"], autocommit=True) as conn:
        conn.execute("insert into core.dim_zone (zone_id, neighborhood, region) values "
                     "(1, 'Marina', 'northwest'), (2, 'Mission', 'northeast')")
        for oid, region, zone in zip(OIDS, ["northeast"] * 3 + ["northwest"] * 2, [2, 2, 2, 1, 1]):
            conn.execute("insert into core.fct_orders (order_id, delivery_zone_id, region, status, last_seq, "
                         "last_arrival_hour) values (%s, %s, %s, 'delivered', 1, timestamptz '2026-12-01 00:00+00')",
                         (oid, zone, region))
        for pipeline, end, status in [("orders_hourly", "01:00", "success"), ("orders_hourly", "02:00", "success"),
                                      ("orders_hourly", "03:00", "failed"), ("weather_hourly", "05:00", "success")]:
            conn.execute("insert into ops.batch_log (pipeline, interval_start, interval_end, attempt, status, "
                         "rows_in, rows_changed, started_at) values (%(p)s, %(end)s::timestamptz - interval '1 hour', "
                         "%(end)s::timestamptz, 1, %(s)s, '{}', '{}', now())",
                         {"p": pipeline, "end": f"2026-12-01 {end}+00", "s": status})
    return {"runner": warehouse["as"]("semlayer_runner"), "super": warehouse["super"]}


@pytest.fixture
def compile_sql(monkeypatch):
    def use(sql: str) -> None:
        monkeypatch.setattr(runner, "compile", lambda spec, catalog: compiled(sql))
    use(REGION_SQL)
    return use


def audits(db, after: int = 0) -> list[tuple]:
    with psycopg.connect(db["super"]) as conn:
        return conn.execute("select audit_id, session_user_name, caller_role, status, row_count, sql_sha256, "
                            "data_as_of, question, error from ops.query_audit where audit_id > %s order by audit_id",
                            (after,)).fetchall()


def last_id(db) -> int:
    rows = audits(db)
    return rows[-1][0] if rows else 0


def test_analyst_sees_only_own_region_admin_sees_all(db, compile_sql):
    before = last_id(db)
    analyst = runner.run_spec(SPEC, "analyst_northeast", CATALOG, db["runner"])
    admin = runner.run_spec(SPEC, "admin", CATALOG, db["runner"])
    assert analyst.columns == ["region", "orders"]
    assert analyst.rows == [("northeast", 3)]
    assert admin.rows == [("northeast", 3), ("northwest", 2)]
    log = audits(db, before)
    assert [(r[1], r[2], r[3], r[4]) for r in log] == [("semlayer_runner", "analyst_northeast", "ok", 1),
                                                       ("semlayer_runner", "admin", "ok", 2)]


def test_answer_is_stamped(db, compile_sql):
    before = last_id(db)
    answer = runner.run_spec(SPEC, "analyst_northwest", CATALOG, db["runner"], question="orders by region")
    as_of = datetime(2026, 12, 1, 2, 0, tzinfo=UTC)  # last ok orders_hourly hour; failed and other pipelines ignored
    assert answer.metric_versions == {"orders": 1}
    assert answer.definitions_version == "sha256:test"
    assert answer.sql_sha256 == hashlib.sha256(REGION_SQL.encode()).hexdigest()
    assert answer.caller_role == "analyst_northwest"
    assert answer.data_as_of == as_of
    (row,) = audits(db, before)
    assert row[5] == answer.sql_sha256 and row[6] == as_of and row[7] == "orders by region"


@pytest.mark.parametrize("role", ["analyst_mars", "loader", "semlayer_runner", 'admin"; reset role; --'])
def test_unknown_caller_role_is_refused_before_sql_runs(db, monkeypatch, role):
    def no_compile(spec, catalog):
        raise AssertionError("compile ran for an unknown role")
    monkeypatch.setattr(runner, "compile", no_compile)
    before = last_id(db)
    with pytest.raises(PermissionError):
        runner.run_spec(SPEC, role, CATALOG, db["runner"])
    (row,) = audits(db, before)
    assert row[2] == role and row[3] == "rejected" and row[4] is None


def test_statement_timeout_fires(db, compile_sql):
    compile_sql("select pg_sleep(5) as slept")
    before = last_id(db)
    with pytest.raises(psycopg.errors.QueryCanceled):
        runner.run_spec(SPEC, "admin", CATALOG, db["runner"], timeout_ms=200)
    (row,) = audits(db, before)
    assert row[3] == "timeout"


def test_query_runs_read_only(db, compile_sql):
    compile_sql("insert into core.dim_zone (zone_id, neighborhood, region) values (9, 'x', 'unknown') returning 1")
    before = last_id(db)
    with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
        runner.run_spec(SPEC, "admin", CATALOG, db["runner"])
    (row,) = audits(db, before)
    assert row[3] == "error"


def test_audit_failure_returns_no_answer(db, compile_sql):
    with psycopg.connect(db["super"], autocommit=True) as conn:
        conn.execute("revoke insert on ops.query_audit from semlayer_runner")
        try:
            with pytest.raises(runner.AuditFailed):
                runner.run_spec(SPEC, "admin", CATALOG, db["runner"])
        finally:
            conn.execute("grant insert on ops.query_audit to semlayer_runner")


def test_ask_audits_an_ask_back_and_runs_a_query(db, compile_sql, monkeypatch):
    replies = [Selection("ask_back", None, "Which region path?", 1, {}), Selection("query", SPEC, None, 1, {})]
    monkeypatch.setattr(runner, "build_graph", lambda catalog: None)
    monkeypatch.setattr(runner, "select", lambda *args, **kwargs: replies.pop(0))
    before = last_id(db)
    first = runner.ask("orders by region", "analyst_northeast", CATALOG, None, "claude-haiku-5-5", db["runner"])
    second = runner.ask("orders by region", "analyst_northeast", CATALOG, None, "claude-haiku-5-5", db["runner"])
    assert first.action == "ask_back" and second.rows == [("northeast", 3)]
    assert [(r[3], r[7], r[8]) for r in audits(db, before)] == [
        ("ask_back", "orders by region", "Which region path?"), ("ok", "orders by region", None)]


def test_ask_audits_an_llm_failure(db, monkeypatch):
    def broken_select(*args, **kwargs):
        raise RuntimeError("llm down")
    monkeypatch.setattr(runner, "build_graph", lambda catalog: None)
    monkeypatch.setattr(runner, "select", broken_select)
    before = last_id(db)
    with pytest.raises(RuntimeError):
        runner.ask("gmv", "admin", CATALOG, None, "claude-haiku-5-5", db["runner"])
    (row,) = audits(db, before)
    assert row[3] == "error" and "llm down" in row[8]


def test_real_compiler_sql_cannot_bypass_region_policy(db):
    catalog = load_catalog(Path(__file__).parents[1] / "unit" / "fixtures" / "semantic")
    spec = Spec(("orders",), ("delivery_zone__region",), (), (), None, (), 1000)
    analyst = runner.run_spec(spec, "analyst_northeast", catalog, db["runner"])
    admin = runner.run_spec(spec, "admin", catalog, db["runner"])
    assert analyst.sql_sha256 == admin.sql_sha256
    assert sorted((r[0], int(r[1])) for r in analyst.rows) == [("northeast", 3)]
    assert sorted((r[0], int(r[1])) for r in admin.rows) == [("northeast", 3), ("northwest", 2)]


def test_value_index_refresh_as_loader_and_load_as_runner(db, warehouse):
    from semlayer.selector.values import load_value_index, refresh_value_index

    catalog = load_catalog(Path(__file__).parents[1] / "unit" / "fixtures" / "semantic")
    with psycopg.connect(warehouse["as"]("loader")) as conn:
        # seeded: 2 zones (2 regions, 2 neighborhoods) and orders all 'delivered'; other dims have no rows
        assert refresh_value_index(conn, catalog) == 5
        assert refresh_value_index(conn, catalog) == 5  # rerun replaces, never duplicates
    with psycopg.connect(db["runner"]) as conn:
        index = load_value_index(conn)
    assert index.canonical("zones.region", "NorthEast") == "northeast"
    assert index.canonical("orders.status", "DELIVERED") == "delivered"
    assert index.nearest("zones.neighborhood", "Misson", 1) == ["Mission"]


def test_execution_refuses_stacked_statements(db, compile_sql):
    compile_sql("select 1 as a; select 2 as b")
    before = last_id(db)
    with pytest.raises(psycopg.errors.SyntaxError):
        runner.run_spec(SPEC, "admin", CATALOG, db["runner"])
    (row,) = audits(db, before)
    assert row[3] == "error"


def test_ask_refuses_an_unknown_role_before_any_llm_call(db, monkeypatch):
    def no_llm(*args, **kwargs):
        raise AssertionError("the LLM was called for an unknown role")
    monkeypatch.setattr(runner, "select", no_llm)
    before = last_id(db)
    with pytest.raises(PermissionError):
        runner.ask("gmv", "analyst_mars", CATALOG, None, "claude-haiku-5-5", db["runner"])
    (row,) = audits(db, before)
    assert row[2] == "analyst_mars" and row[3] == "rejected"
