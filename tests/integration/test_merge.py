import csv
import importlib.util
import itertools
import secrets
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import psycopg
import pytest

from foodflow.load.merge import DQBlock, merge_hour
from foodflow.spark.fold import FoldStats

ROOT = Path(__file__).resolve().parents[2]
ORDER = "aaaaaaaa-aaaa-5aaa-8aaa-aaaaaaaaaaaa"
CUSTOMER = "11111111-1111-5111-8111-111111111111"
MENU_ITEM = "22222222-2222-5222-8222-222222222221"
ORDER_COLS = [
    "order_id",
    "customer_id",
    "restaurant_id",
    "courier_id",
    "delivery_zone_id",
    "status",
    "placed_at",
    "accepted_at",
    "courier_assigned_at",
    "picked_up_at",
    "delivered_at",
    "cancelled_at",
    "rejected_at",
    "cancel_reason",
    "distance_m",
    "subtotal_cents",
    "delivery_fee_cents",
    "service_fee_cents",
    "small_order_fee_cents",
    "discount_cents",
    "tip_cents",
    "total_cents",
    "promo_code",
    "item_count",
    "last_seq",
    "last_arrival_hour",
]
ITEM_COLS = [
    "order_id",
    "line_no",
    "menu_item_id",
    "restaurant_id",
    "delivery_zone_id",
    "quantity",
    "unit_price_cents",
    "placed_at",
]
REFUND_COLS = [
    "refund_id",
    "order_id",
    "delivery_zone_id",
    "menu_item_id",
    "reason",
    "amount_cents",
    "refunded_at",
    "order_placed_at",
]
ONE_ORDER = FoldStats(
    lines=1, parsed=1, parse_failed=0, duplicates=0, payload_conflicts=0, seq_conflicts=0, orders=1, items=0, refunds=0
)
PLACED = {
    "customer_id": CUSTOMER,
    "restaurant_id": "1001",
    "distance_m": "2400",
    "subtotal_cents": "1000",
    "delivery_fee_cents": "0",
    "service_fee_cents": "0",
    "small_order_fee_cents": "0",
    "discount_cents": "0",
    "tip_cents": "0",
    "total_cents": "1000",
    "item_count": "1",
    "placed_at": "2026-12-12T18:00:00.000Z",
}
HOURS = {
    "delivered": ({"status": "delivered", "last_seq": "3", "delivered_at": "2026-12-12T18:30:00.000Z"}, 19),
    "accepted": ({"status": "accepted", "last_seq": "2", "accepted_at": "2026-12-12T18:02:00.000Z"}, 20),
    "placed": ({"status": "placed", "last_seq": "1", **PLACED}, 21),
}


def write_fold(directory, orders=(), items=(), refunds=()):
    for name, cols, rows in (
        ("orders", ORDER_COLS, orders),
        ("items", ITEM_COLS, items),
        ("refunds", REFUND_COLS, refunds),
    ):
        (directory / name).mkdir(parents=True)
        with (directory / name / "part-00000.csv").open("w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(cols)
            for row in rows:
                writer.writerow([row.get(c, "") for c in cols])


def order_row(arrival_hour, **cols):
    return {
        "order_id": ORDER,
        "delivery_zone_id": "17",
        "last_arrival_hour": f"2026-12-12T{arrival_hour}:00:00Z",
        **cols,
    }


def hour_dir(tmp_path, name):
    cols, arrival = HOURS[name]
    directory = tmp_path / name
    items = (
        [
            {
                "order_id": ORDER,
                "line_no": "1",
                "menu_item_id": MENU_ITEM,
                "restaurant_id": "1001",
                "delivery_zone_id": "17",
                "quantity": "1",
                "unit_price_cents": "1000",
                "placed_at": "2026-12-12T18:00:00.000Z",
            }
        ]
        if name == "placed"
        else []
    )
    write_fold(directory, orders=[order_row(arrival, **cols)], items=items)
    return directory, datetime(2026, 12, 12, arrival, tzinfo=UTC)


def noop_gate(conn):
    return None


@pytest.fixture(scope="module")
def dsn(pg_test_dsn):
    base = pg_test_dsn
    spec = importlib.util.spec_from_file_location("wh_migrate", ROOT / "sql" / "migrate.py")
    migrate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migrate)
    name = "m15u_" + secrets.token_hex(4)
    with psycopg.connect(base, autocommit=True) as admin:
        admin.execute(f'create database "{name}"')
    target = psycopg.conninfo.make_conninfo(base, dbname=name)
    migrate.apply(
        target, {s: secrets.token_hex(8) for s in ("wh.loader_pw", "wh.runner_pw", "wh.ontology_pw", "wh.sim_pw")}
    )
    with psycopg.connect(target, autocommit=True) as conn:
        conn.execute((ROOT / "tests" / "fixtures" / "landing" / "seed_dims.sql").read_text())
    yield target
    with psycopg.connect(base, autocommit=True) as admin:
        admin.execute(f'drop database if exists "{name}" with (force)')


@pytest.fixture
def conn(dsn):
    with psycopg.connect(dsn, autocommit=True) as c:
        c.execute("truncate core.fct_orders, core.fct_order_items, core.fct_refunds, ops.batch_log")
        yield c


def merge(conn, directory, hour, stats=ONE_ORDER, gate=noop_gate):
    return merge_hour(conn, hour, hour + timedelta(hours=1), directory, stats, gate)


def final_row(conn):
    return conn.execute(
        "select status, last_seq, total_cents, delivery_minutes, placed_date_local, region, last_arrival_hour,"
        " placed_at_local, placed_hour_utc, accepted_at, delivered_at from core.fct_orders"
    ).fetchall()


@pytest.mark.parametrize("sequence", list(itertools.permutations(["delivered", "accepted", "placed"])))
def test_any_arrival_order_of_three_hours_gives_the_hand_derived_row(conn, tmp_path, sequence):
    for name in sequence:
        merge(conn, *hour_dir(tmp_path, name))

    assert final_row(conn) == [
        (
            "delivered",
            3,
            1000,
            Decimal("30.00"),
            date(2026, 12, 12),
            "northeast",
            datetime(2026, 12, 12, 21, tzinfo=UTC),
            datetime(2026, 12, 12, 10, 0),
            datetime(2026, 12, 12, 18, tzinfo=UTC),
            datetime(2026, 12, 12, 18, 2, tzinfo=UTC),
            datetime(2026, 12, 12, 18, 30, tzinfo=UTC),
        )
    ]
    assert conn.execute("select count(*), sum(line_total_cents) from core.fct_order_items").fetchone() == (1, 1000)


def test_a_failing_gate_rolls_back_the_orders_and_the_batch_log(conn, tmp_path):
    class GateFailed(Exception):
        pass

    def gate(c):
        raise GateFailed

    with pytest.raises(GateFailed):
        merge(conn, *hour_dir(tmp_path, "placed"), gate=gate)

    assert conn.execute("select count(*) from core.fct_orders").fetchone() == (0,)
    assert conn.execute("select count(*) from ops.batch_log").fetchone() == (0,)


@pytest.mark.parametrize(
    "bad",
    [
        {"parse_failed": 1, "lines": 2},
        {"payload_conflicts": 1},
        {"seq_conflicts": 1},
        {"orders": 0},
        {"lines": 5},
    ],
)
def test_dq_blocks_stop_the_merge_before_any_write(conn, tmp_path, bad):
    directory, hour = hour_dir(tmp_path, "placed")
    stats = FoldStats(**{**ONE_ORDER.__dict__, **bad})

    with pytest.raises(DQBlock):
        merge(conn, directory, hour, stats)

    assert conn.execute("select count(*) from core.fct_orders").fetchone() == (0,)


def test_an_empty_closed_hour_merges_to_nothing_and_is_logged(conn, tmp_path):
    write_fold(tmp_path)
    empty = FoldStats(0, 0, 0, 0, 0, 0, 0, 0, 0)

    changed = merge(conn, tmp_path, datetime(2026, 12, 12, 22, tzinfo=UTC), empty)

    assert changed == {"orders": 0, "items": 0, "refunds": 0}
    assert conn.execute("select attempt, status from ops.batch_log").fetchall() == [(1, "success")]


def test_the_gate_sees_a_running_batch_log_row_with_the_fold_counts(conn, tmp_path):
    seen = []

    def gate(c):
        seen.append(c.execute("select status, rows_in from ops.batch_log").fetchall())

    stats = FoldStats(
        lines=1,
        parsed=1,
        parse_failed=0,
        duplicates=0,
        payload_conflicts=0,
        seq_conflicts=0,
        orders=1,
        items=1,
        refunds=0,
    )
    merge(conn, *hour_dir(tmp_path, "placed"), stats=stats, gate=gate)

    assert seen == [
        [("running", {"landed_lines": 1, "parsed": 1, "parse_failed": 0, "payload_conflicts": 0, "seq_conflicts": 0})]
    ]
    assert conn.execute("select status, attempt from ops.batch_log").fetchall() == [("success", 1)]


@pytest.mark.parametrize("fact, zone", [("orders", "999"), ("orders", ""), ("items", "999"), ("refunds", "999")])
def test_a_staged_row_without_a_dim_zone_blocks_and_commits_nothing(conn, tmp_path, fact, zone):
    refund = {
        "refund_id": "ffffffff-ffff-5fff-8fff-ffffffffffff",
        "order_id": ORDER,
        "delivery_zone_id": "17",
        "reason": "quality",
        "amount_cents": "5",
        "refunded_at": "2026-12-12T19:00:00.000Z",
        "order_placed_at": "2026-12-12T18:00:00.000Z",
    }
    item = {
        "order_id": ORDER,
        "line_no": "1",
        "menu_item_id": MENU_ITEM,
        "restaurant_id": "1001",
        "delivery_zone_id": "17",
        "quantity": "1",
        "unit_price_cents": "1000",
        "placed_at": "2026-12-12T18:00:00.000Z",
    }
    order = order_row(21, **HOURS["placed"][0])
    {"orders": order, "items": item, "refunds": refund}[fact]["delivery_zone_id"] = zone
    write_fold(tmp_path, orders=[order], items=[item], refunds=[refund])

    with pytest.raises(DQBlock, match=f"{fact}: 1"):
        merge(conn, tmp_path, datetime(2026, 12, 12, 21, tzinfo=UTC), FoldStats(1, 1, 0, 0, 0, 0, 1, 1, 1))

    assert conn.execute("select count(*) from core.fct_orders").fetchone() == (0,)
    assert conn.execute("select count(*) from ops.batch_log").fetchone() == (0,)
