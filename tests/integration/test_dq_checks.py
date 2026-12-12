from datetime import UTC, datetime
from pathlib import Path

import psycopg
import pytest

from dqkit import run

CHECKS = Path(__file__).resolve().parents[2] / "dq" / "checks"
START = datetime(2026, 12, 12, 18, tzinfo=UTC)
END = datetime(2026, 12, 12, 19, tzinfo=UTC)
O1 = "00000000-0000-0000-0000-0000000000a1"
O2 = "00000000-0000-0000-0000-0000000000a2"
MISSING = "00000000-0000-0000-0000-0000000000ff"
R1 = "00000000-0000-0000-0000-0000000000e1"
HOUR = "2026-12-12T18:00:00Z"
PIPELINES = ("orders_hourly", "weather_hourly", "reference_daily")

CLEAN = (Path(__file__).parent / "dq_clean.sql").read_text()

DROP_PK = {
    "orders": "alter table core.fct_orders drop constraint fct_orders_pkey cascade;",
    "items": "alter table core.fct_order_items drop constraint fct_order_items_pkey;",
    "refunds": "alter table core.fct_refunds drop constraint fct_refunds_pkey;",
}
MONEY_COLUMNS = (
    "subtotal_cents",
    "delivery_fee_cents",
    "service_fee_cents",
    "small_order_fee_cents",
    "discount_cents",
    "tip_cents",
    "total_cents",
)


def log(rows_in):
    return f"update ops.batch_log set rows_in = '{rows_in}' where interval_start = '2026-12-12 18:00+00'"


def order(sql_set, order_id=O1):
    return f"update core.fct_orders set {sql_set} where order_id = '{order_id}'"


BROKEN = [
    (
        "grain_unique",
        DROP_PK["orders"] + f"insert into core.fct_orders select * from core.fct_orders where order_id = '{O1}'",
        {("grain_orders", O1)},
    ),
    (
        "grain_unique",
        DROP_PK["items"]
        + f"insert into core.fct_order_items select * from core.fct_order_items where order_id = '{O1}'",
        {("grain_items", f"{O1}/1")},
    ),
    (
        "grain_unique",
        DROP_PK["refunds"] + f"insert into core.fct_refunds select * from core.fct_refunds where refund_id = '{R1}'",
        {("grain_refunds", R1)},
    ),
    (
        "item_refund_orphans",
        f"update core.fct_order_items set order_id = '{MISSING}' where order_id = '{O1}'",
        {("item_orphan", f"{MISSING}/1")},
    ),
    ("item_refund_orphans", f"update core.fct_refunds set order_id = '{MISSING}'", {("refund_orphan", R1)}),
    ("order_dim_orphans", order("customer_id = '00000000-0000-0000-0000-0000000000cc'"), {("orphan_customer", O1)}),
    ("order_dim_orphans", order("restaurant_id = 99"), {("orphan_restaurant", O1)}),
    ("order_dim_orphans", order("courier_id = '00000000-0000-0000-0000-0000000000bb'"), {("orphan_courier", O1)}),
    ("order_dim_orphans", order("delivery_zone_id = 99"), {("orphan_zone", O1)}),
    (
        "order_dim_orphans",
        "update core.fct_order_items set menu_item_id = '00000000-0000-0000-0000-0000000000dd'",
        {("orphan_menu_item", f"{O1}/1")},
    ),
    ("money_identity", order("total_cents = 2351"), {("money_identity", O1)}),
    *[("money_identity", order(f"{column} = null"), {("money_identity", O1)}) for column in MONEY_COLUMNS],
    ("delivered_after_placed", order("delivered_at = '2026-12-12 18:05+00'"), {("delivered_after_placed", O1)}),
    ("delivered_after_placed", order("delivered_at = placed_at"), {("delivered_after_placed", O1)}),
    ("status_timestamps", order("delivered_at = null"), {("status_timestamps", O1)}),
    ("status_timestamps", order("cancelled_at = null", O2), {("status_timestamps", O2)}),
    ("status_timestamps", order("status = 'placed'"), {("status_timestamps", O1)}),
    ("status_timestamps", order("cancelled_at = '2026-12-12 18:30+00'"), {("status_timestamps", O1)}),
    (
        "null_placed_at_stale",
        order("placed_at = null, last_arrival_hour = '2026-12-12 16:00+00'", O2),
        {("null_placed_at_stale", O2)},
    ),
    (
        "batch_log_gaps",
        "delete from ops.batch_log where interval_start = '2026-12-12 16:00+00'",
        {("batch_log_gap", "2026-12-12T16:00:00Z")},
    ),
    ("empty_interval", log('{"landed_lines": 10, "parsed": 0, "parse_failed": 10}'), {("empty_interval", HOUR)}),
    (
        "empty_interval",
        "delete from batch_order_ids",
        {("empty_interval", HOUR)},
    ),
    (
        "empty_interval",
        "delete from ops.batch_log where interval_start = '2026-12-12 18:00+00'",
        {("no_manifest", HOUR)},
    ),
    ("fold_counts", log('{"landed_lines": 11, "parsed": 10, "parse_failed": 0}'), {("landed_unreconciled", HOUR)}),
    ("fold_counts", log('{"landed_lines": 10, "parsed": 9, "parse_failed": 1}'), {("parse_failures", HOUR)}),
    (
        "fold_counts",
        log('{"landed_lines": 10, "parsed": 10, "parse_failed": 0, "payload_conflicts": 1}'),
        {("payload_conflicts", HOUR)},
    ),
    (
        "fold_counts",
        log('{"landed_lines": 10, "parsed": 10, "parse_failed": 0, "seq_conflicts": 2}'),
        {("seq_conflicts", HOUR)},
    ),
    ("rls_on_all_facts", "alter table core.fct_orders disable row level security", {("rls_missing", "fct_orders")}),
    (
        "rls_on_all_facts",
        "drop policy all_rows on core.fct_refunds; drop policy own_region on core.fct_refunds",
        {("rls_missing", "fct_refunds")},
    ),
    ("rls_on_all_facts", "create table core.fct_new (id int, region text)", {("rls_missing", "fct_new")}),
    ("rls_on_all_facts", "create table core.dim_new (id int, region text)", {("rls_missing", "dim_new")}),
    (
        "weather_hour_gaps",
        "delete from core.fct_weather_hourly where hour_utc = '2026-12-11 10:00+00'",
        {("weather_hour_gap", "2026-12-11T10:00:00Z")},
    ),
    ("dim_refs", "update core.dim_restaurant set zone_id = 99", {("orphan_restaurant_zone", "10")}),
    (
        "dim_refs",
        "update core.dim_menu_item set restaurant_id = 99",
        {("orphan_menu_item_restaurant", "00000000-0000-0000-0000-0000000000d1")},
    ),
    (
        "dim_refs",
        "update core.dim_customer set home_zone_id = 99",
        {("orphan_customer_zone", "00000000-0000-0000-0000-0000000000c1")},
    ),
    (
        "dim_refs",
        "update core.dim_courier set home_zone_id = 99",
        {("orphan_courier_zone", "00000000-0000-0000-0000-0000000000b1")},
    ),
]

STAYS_CLEAN = [
    ("money_identity", order("placed_at = null, subtotal_cents = null, total_cents = null", O2)),
    ("delivered_after_placed", order("delivered_at = null")),
    ("delivered_after_placed", order("placed_at = null")),
    ("null_placed_at_stale", order("placed_at = null", O2)),
    (
        "empty_interval",
        log('{"landed_lines": 0, "parsed": 0, "parse_failed": 0}') + ";delete from batch_order_ids",
    ),
    ("fold_counts", "delete from ops.batch_log where interval_start = '2026-12-12 18:00+00'"),
    ("empty_interval", "update core.fct_orders set last_arrival_hour = '2026-12-12 19:00+00'"),
    ("status_timestamps", order("status = 'refunded'")),
    (
        "status_timestamps",
        order("status = 'accepted', placed_at = null, cancelled_at = null, accepted_at = '2026-12-12 18:11+00'", O2),
    ),
    (
        "item_refund_orphans",
        "insert into core.fct_refunds select '00000000-0000-0000-0000-0000000000e2', order_id, region,"
        " delivery_zone_id,"
        " menu_item_id, reason, amount_cents, '2026-12-18 09:00+00', '2026-12-18 01:00', '2026-12-18',"
        " order_placed_at_local, order_placed_date_local from core.fct_refunds",
    ),
    (
        "grain_unique",
        "insert into core.fct_refunds select '00000000-0000-0000-0000-0000000000e2', order_id, region,"
        " delivery_zone_id,"
        " menu_item_id, reason, amount_cents, '2026-12-18 09:00+00', '2026-12-18 01:00', '2026-12-18',"
        " order_placed_at_local, order_placed_date_local from core.fct_refunds",
    ),
    ("rls_on_all_facts", "alter table core.dim_zone enable row level security"),
]


@pytest.fixture
def conn(warehouse):
    with psycopg.connect(warehouse["super"]) as connection:
        connection.execute(CLEAN)
        yield connection
        connection.rollback()


def violations(conn, name):
    for pipeline in PIPELINES:
        report = run(pipeline, conn, START, END, checks_dir=CHECKS)
        for outcome in report.outcomes:
            if outcome.name == name:
                return outcome
    raise AssertionError(name)


def test_clean_fixture_returns_zero_rows_for_every_check(conn):
    counts = {}
    for pipeline in PIPELINES:
        report = run(pipeline, conn, START, END, checks_dir=CHECKS)
        assert [(o.name, o.violations, o.sample) for o in report.outcomes if o.violations] == []
        counts[pipeline] = len(report.outcomes)
    print("checks by pipeline", counts)
    assert counts == {"orders_hourly": 11, "weather_hourly": 1, "reference_daily": 1}


@pytest.mark.parametrize(
    ("name", "mutation", "expected"), BROKEN, ids=[f"{n}-{i}" for i, (n, _, _) in enumerate(BROKEN)]
)
def test_one_bad_row_returns_exactly_its_key(conn, name, mutation, expected):
    conn.execute(mutation)
    outcome = violations(conn, name)
    assert {(row["rule_id"], row["key"]) for row in outcome.sample} == expected
    assert outcome.violations == len(expected)


@pytest.mark.parametrize(("name", "mutation"), STAYS_CLEAN, ids=[f"{n}-{i}" for i, (n, _) in enumerate(STAYS_CLEAN)])
def test_null_and_not_applicable_rows_are_not_violations(conn, name, mutation):
    conn.execute(mutation)
    assert violations(conn, name).violations == 0


def test_results_are_upserted_once_per_check_and_interval(warehouse):
    dsn = warehouse["super"]
    with psycopg.connect(dsn) as connection:
        connection.execute(CLEAN)
        connection.execute(order("total_cents = 2351"))
        for _ in range(2):
            run("orders_hourly", connection, START, END, checks_dir=CHECKS, results_dsn=dsn)
        connection.rollback()
    with psycopg.connect(dsn) as check:
        rows = dict(
            check.execute(
                "select check_name, status from ops.dq_result where pipeline = 'orders_hourly' and interval_start = %s",
                (START,),
            ).fetchall()
        )
        check.execute("delete from ops.dq_result")
        check.commit()
    assert len(rows) == 11
    assert rows["money_identity"] == "fail"
    assert rows["grain_unique"] == "ok"
