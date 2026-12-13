import itertools
import os
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import psycopg
import pytest
from psycopg import sql
from pyspark.sql import SparkSession

from foodflow.load.merge import merge_hour
from foodflow.spark.fold import closed_files, fold_hour

LANDING = Path(__file__).resolve().parents[1] / "fixtures" / "landing"
HOURS = [datetime(2026, 12, 12, 17, tzinfo=UTC), datetime(2026, 12, 12, 18, tzinfo=UTC),
         datetime(2026, 12, 12, 19, tzinfo=UTC), datetime(2026, 12, 18, 9, tzinfo=UTC)]


def require_env(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        pytest.fail(f"{name} is not set; start a throwaway apache/spark:4.3.0 connect server (see M1.5 handoff)")
    return value


@pytest.fixture(scope="module")
def folds():
    spark = SparkSession.builder.remote(require_env("SPARK_REMOTE")).getOrCreate()
    base = Path(require_env("M15_STAGING")) / f"order-{uuid.uuid4().hex[:8]}"
    try:
        yield {h: (base / h.isoformat(), fold_hour(spark, closed_files(LANDING, h), base / h.isoformat()))
               for h in HOURS}
    finally:
        spark.stop()


@pytest.fixture(scope="module")
def conn(frozen):
    with psycopg.connect(frozen, autocommit=True) as c:
        for table in ("fct_refunds", "fct_order_items", "fct_orders"):
            c.execute(sql.SQL("delete from core.{}").format(sql.Identifier(table)))
        for table in ("dim_menu_item", "dim_customer", "dim_restaurant", "dim_zone"):
            c.execute(sql.SQL("delete from core.{}").format(sql.Identifier(table)))
        c.execute((LANDING / "seed_dims.sql").read_text())
        yield c


def merge_in_order(conn, folds, order) -> str:
    conn.execute("truncate core.fct_orders, core.fct_order_items, core.fct_refunds, ops.batch_log")
    for hour in order:
        out, stats = folds[hour]
        merge_hour(conn, hour, hour + timedelta(hours=1), out, stats, lambda c: None)
    return conn.execute(
        "select md5(concat_ws('|',"
        " (select string_agg(o::text, ';' order by o.order_id) from core.fct_orders o),"
        " (select string_agg(i::text, ';' order by i.order_id, i.line_no) from core.fct_order_items i),"
        " (select string_agg(r::text, ';' order by r.refund_id) from core.fct_refunds r)))").fetchone()[0]


def test_every_merge_order_of_the_fixture_hours_gives_identical_tables(conn, folds):
    chronological = merge_in_order(conn, folds, HOURS)
    assert conn.execute("select count(*), sum(total_cents) from core.fct_orders").fetchone() == (4, 7150)

    orders = list(itertools.permutations(HOURS))
    fingerprints = {order: merge_in_order(conn, folds, order) for order in orders}

    assert len(orders) == 24
    assert set(fingerprints.values()) == {chronological}
