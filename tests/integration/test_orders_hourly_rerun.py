import itertools
import os
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import psycopg
import pytest
from psycopg import sql
from pyspark.sql import SparkSession

from foodflow.load.merge import merge_hour, rebuild
from foodflow.spark.fold import closed_files, fold_hour

ROOT = Path(__file__).resolve().parents[2]
CHECKS = ROOT / "dq" / "checks"
LANDING = ROOT / "tests" / "fixtures" / "landing"
HOURS = [datetime(2026, 12, 12, 17, tzinfo=UTC), datetime(2026, 12, 12, 18, tzinfo=UTC),
         datetime(2026, 12, 12, 19, tzinfo=UTC), datetime(2026, 12, 18, 9, tzinfo=UTC)]
ORDER_C = "cccccccc-cccc-5ccc-8ccc-cccccccccccc"


def require_env(name):
    value = os.environ.get(name)
    if not value:
        pytest.fail(f"{name} is not set; see the M1.5 handoff for the throwaway containers")
    return value


@pytest.fixture(scope="module")
def spark():
    session = SparkSession.builder.remote(require_env("SPARK_REMOTE")).getOrCreate()
    yield session
    session.stop()


@pytest.fixture(scope="module")
def staging():
    return Path(require_env("M15_STAGING"))


@pytest.fixture(scope="module")
def folds(spark, staging):
    base = staging / f"folds-{uuid.uuid4().hex[:8]}"
    return {h: (base / h.isoformat(), fold_hour(spark, closed_files(LANDING, h), base / h.isoformat())) for h in HOURS}


@pytest.fixture
def conn(warehouse):
    with psycopg.connect(warehouse["super"], autocommit=True) as c:
        c.execute("truncate core.fct_orders, core.fct_order_items, core.fct_refunds, ops.batch_log")
        c.execute("drop schema if exists core_rebuild cascade")
        c.execute("delete from core.dim_date")
        c.execute("delete from core.dim_menu_item")
        c.execute("delete from core.dim_customer")
        c.execute("delete from core.dim_restaurant")
        c.execute("delete from core.dim_zone")
        c.execute((LANDING / "seed_dims.sql").read_text())
        yield c


def merge(conn, folds, hour):
    out, stats = folds[hour]
    return merge_hour(conn, hour, hour + timedelta(hours=1), out, stats, lambda c: None)


def fingerprint(conn, schema="core"):
    query = sql.SQL(
        "select md5(concat_ws('|',"
        " (select string_agg(o::text, ';' order by o.order_id) from {s}.fct_orders o),"
        " (select string_agg(i::text, ';' order by i.order_id, i.line_no) from {s}.fct_order_items i),"
        " (select string_agg(r::text, ';' order by r.refund_id) from {s}.fct_refunds r)))"
    ).format(s=sql.Identifier(schema))
    return conn.execute(query).fetchone()[0]


def test_first_slice_one_order_placed_delivered_duplicate_delivered(conn, folds):
    changed = merge(conn, folds, HOURS[0])

    assert changed == {"orders": 1, "items": 2, "refunds": 0}
    assert conn.execute("select count(*), sum(total_cents) from core.fct_orders").fetchone() == (1, 3200)
    row = conn.execute(
        "select status, last_seq, delivery_minutes, item_count, promo_code, region, placed_date_local"
        " from core.fct_orders"
    ).fetchone()
    assert row == ("delivered", 2, Decimal("37.81"), 2, "SAVE2", "northeast", date(2026, 12, 12))
    assert conn.execute("select line_no, line_total_cents from core.fct_order_items order by line_no").fetchall() == [
        (1, 2000), (2, 550)]


def test_rerun_of_every_hour_changes_nothing(conn, folds):
    for h in HOURS:
        merge(conn, folds, h)
    before = fingerprint(conn)

    changed = [merge(conn, folds, h) for h in HOURS]

    assert all(c == {"orders": 0, "items": 0, "refunds": 0} for c in changed)
    assert fingerprint(conn) == before
    assert conn.execute("select count(*), min(attempt) from ops.batch_log").fetchone() == (4, 2)


def test_all_hours_hand_totals_and_csv_round_trip(conn, folds):
    for h in HOURS:
        merge(conn, folds, h)

    assert conn.execute("select count(*), sum(total_cents) from core.fct_orders").fetchone() == (4, 7150)
    assert conn.execute("select count(*) from core.fct_order_items").fetchone() == (5,)
    assert conn.execute("select count(*), sum(amount_cents) from core.fct_refunds").fetchone() == (1, 700)
    promos = dict(conn.execute("select left(order_id::text, 1), promo_code from core.fct_orders").fetchall())
    assert promos == {"a": "SAVE2", "b": 'SAVE "5",x', "c": None, "d": ""}
    assert conn.execute(
        "select status, last_seq, placed_date_local, delivery_minutes from core.fct_orders where order_id = %s",
        (ORDER_C,)).fetchone() == ("refunded", 3, date(2026, 12, 12), Decimal("30.00"))
    refund = conn.execute(
        "select refunded_date_local, order_placed_date_local, region from core.fct_refunds").fetchone()
    assert refund == (date(2026, 12, 18), date(2026, 12, 12), "northeast")
    assert conn.execute(
        "select status, delivery_minutes, total_cents, region from core.fct_orders where left(order_id::text, 1) = 'b'"
    ).fetchone() == ("delivered", Decimal("28.00"), 1550, "northeast")


def test_every_order_of_the_four_hours_gives_identical_rows(conn, folds):
    for h in HOURS:
        merge(conn, folds, h)
    expected = fingerprint(conn)

    for order in itertools.permutations(HOURS):
        conn.execute("truncate core.fct_orders, core.fct_order_items, core.fct_refunds")
        for h in order:
            merge(conn, folds, h)
        assert fingerprint(conn) == expected, order


def test_rebuild_equals_incremental_merge(conn, folds, spark, staging):
    for h in HOURS:
        merge(conn, folds, h)

    rebuild(conn, spark, LANDING, staging)

    assert fingerprint(conn, "core_rebuild") == fingerprint(conn)
    assert conn.execute("select count(*) from core_rebuild.fct_orders").fetchone() == (4,)


def test_dq_gate_passes_on_first_merge_and_on_rerun_after_a_later_hour_touched_the_order(conn, folds):
    from dqkit import gate, run

    def gated(hour):
        out, stats = folds[hour]
        end = hour + timedelta(hours=1)
        return merge_hour(conn, hour, end, out, stats, lambda c: gate(run("orders_hourly", c, hour, end, CHECKS)))

    for h in HOURS:
        gated(h)
    moved = conn.execute("select count(*) from core.fct_orders where last_arrival_hour > placed_hour_utc").fetchone()
    assert moved[0] >= 1
    for h in HOURS:
        assert gated(h) == {"orders": 0, "items": 0, "refunds": 0}
