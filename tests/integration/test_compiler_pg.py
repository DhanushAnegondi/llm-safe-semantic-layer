from decimal import Decimal
from pathlib import Path

import psycopg
import pytest

from semlayer.catalog import load_catalog
from semlayer.compiler import compile
from semlayer.graph import build_graph
from semlayer.spec import from_json
from semlayer.validate import validate

FIXTURE = Path(__file__).parents[1] / "unit" / "fixtures" / "semantic"
CATALOG = load_catalog(FIXTURE)
GRAPH = build_graph(CATALOG)

C1, C2 = "00000000-0000-0000-0000-0000000000c1", "00000000-0000-0000-0000-0000000000c2"
M1, M2 = "00000000-0000-0000-0000-0000000000a1", "00000000-0000-0000-0000-0000000000a2"
O1, O2, O3, O4, O5 = (f"00000000-0000-0000-0000-00000000000{i}" for i in range(1, 6))
ROWS = [
    "insert into core.dim_zone (zone_id, neighborhood, region) values (1, 'Mission', 'northeast'), "
    "(2, 'Sunset', 'southwest')",
    "insert into core.dim_restaurant (restaurant_id, name, cuisine, zone_id, lat, lon, price_tier, is_active) values "
    "(10, 'Taqueria', 'mexican', 1, 37.7, -122.4, 1, true), (20, 'Pho Place', 'vietnamese', 2, 37.7, -122.5, 2, true)",
    f"insert into core.dim_customer (customer_id, home_zone_id, segment, signup_date) values "
    f"('{C1}', 2, 'new', '2026-01-01'), ('{C2}', 1, 'power', '2026-01-01')",
    f"insert into core.dim_menu_item (menu_item_id, restaurant_id, meal_id, name, category, area, price_cents, "
    f"is_active) values ('{M1}', 10, 1, 'Burrito', 'tacos', 'Mexican', 200, true), "
    f"('{M2}', 20, 2, 'Pho', 'soup', 'Vietnamese', 500, true)",
    "insert into core.fct_orders (order_id, customer_id, restaurant_id, delivery_zone_id, region, status, "
    "placed_at_local, subtotal_cents, delivery_fee_cents, distance_m, last_seq, last_arrival_hour) values "
    f"('{O1}', '{C1}', 10, 1, 'northeast', 'delivered', '2026-12-01 12:00', 1000, 200, 900, 1, now()), "
    f"('{O2}', '{C2}', 10, 2, 'southwest', 'refunded', '2026-12-01 18:00', 2000, 300, 1500, 1, now()), "
    f"('{O3}', '{C1}', 20, 1, 'northeast', 'cancelled', '2026-12-02 12:00', 500, 100, 700, 1, now()), "
    f"('{O4}', '{C2}', 20, 1, 'northeast', 'delivered', '2026-12-02 13:00', 1500, 250, 2500, 1, now()), "
    f"('{O5}', '{C1}', null, 2, 'southwest', 'delivered', '2026-12-03 10:00', 800, 150, 400, 1, now())",
    "insert into core.fct_order_items (order_id, line_no, menu_item_id, restaurant_id, region, quantity, "
    "unit_price_cents, line_total_cents, placed_at_local, placed_date_local) values "
    f"('{O1}', 1, '{M1}', 10, 'northeast', 2, 300, 600, '2026-12-01 12:00', '2026-12-01'), "
    f"('{O1}', 2, '{M1}', 10, 'northeast', 1, 400, 400, '2026-12-01 12:00', '2026-12-01'), "
    f"('{O2}', 1, '{M1}', 10, 'southwest', 4, 500, 2000, '2026-12-01 18:00', '2026-12-01'), "
    f"('{O3}', 1, '{M2}', 20, 'northeast', 1, 500, 500, '2026-12-02 12:00', '2026-12-02'), "
    f"('{O4}', 1, '{M2}', 20, 'northeast', 3, 500, 1500, '2026-12-02 13:00', '2026-12-02'), "
    f"('{O5}', 1, '{M2}', 20, 'southwest', 2, 400, 800, '2026-12-03 10:00', '2026-12-03')",
    "insert into core.fct_refunds (refund_id, order_id, region, delivery_zone_id, reason, amount_cents, refunded_at, "
    "refunded_at_local, refunded_date_local, order_placed_at_local, order_placed_date_local) values "
    f"('00000000-0000-0000-0000-0000000000f1', '{O2}', 'southwest', 2, 'late', 700, '2026-12-03 17:00+00', "
    "'2026-12-03 09:00', '2026-12-03', '2026-12-01 18:00', '2026-12-01'), "
    f"('00000000-0000-0000-0000-0000000000f2', '{O5}', 'southwest', 2, 'missing_item', 300, '2026-12-04 18:00+00', "
    "'2026-12-04 10:00', '2026-12-04', '2026-12-03 10:00', '2026-12-03')",
]
GMV, REFUNDS, ITEM_VALUE = 1000 + 2000 + 1500 + 800, 700 + 300, 600 + 400 + 2000 + 500 + 1500 + 800


@pytest.fixture(scope="module")
def run(warehouse):
    with psycopg.connect(warehouse["super"], autocommit=True) as conn:
        for statement in ROWS:
            conn.execute(statement)

    def execute(obj: dict) -> list[tuple]:
        sql = compile(validate(from_json(obj), CATALOG, GRAPH, None), CATALOG).sql
        with psycopg.connect(warehouse["super"]) as conn:
            return conn.execute(sql).fetchall()

    return execute


def test_chasm_three_models_null_keys_one_row_per_key(run):
    rows = run({"metrics": ["gmv", "ordered_item_value", "refund_amount"], "group_by": ["restaurant__name"]})
    assert rows == [("Pho Place", 1500, 2000, None), ("Taqueria", 3000, 3000, 700), (None, 800, 800, 300)]
    assert [sum(r[i] or 0 for r in rows) for i in (1, 2, 3)] == [GMV, ITEM_VALUE, REFUNDS]
    assert run({"metrics": ["gmv", "ordered_item_value", "refund_amount"]}) == [(GMV, ITEM_VALUE, REFUNDS)]


def test_each_metric_equals_the_metric_asked_alone(run):
    together = run({"metrics": ["gmv", "ordered_item_value", "refund_amount"], "group_by": ["restaurant__name"]})
    for column, metric in enumerate(["gmv", "ordered_item_value", "refund_amount"], start=1):
        alone = dict(run({"metrics": [metric], "group_by": ["restaurant__name"]}))
        assert {r[0]: r[column] for r in together if r[column] is not None} == alone


def test_order_fee_stays_at_order_grain(run):
    assert run({"metrics": ["delivery_fees"]}) == [(200 + 300 + 250 + 150,)]
    assert run({"metrics": ["delivery_fees", "items_ordered"], "group_by": ["restaurant__name"]}) == [
        ("Pho Place", 250, 1 + 3), ("Taqueria", 500, 2 + 1 + 4), (None, 150, 2)
    ]


def test_ratio_recomputed_at_target_grain(run):
    assert run({"metrics": ["average_order_value"], "group_by": ["delivery_zone__region"]}) == [
        ("northeast", Decimal(2500) / 2), ("southwest", Decimal(2800) / 2)
    ]


def test_filters_before_and_after_aggregation(run):
    delivered_only = {"dimension": "status", "op": "eq", "values": ["delivered"]}
    assert run({"metrics": ["orders"], "group_by": ["restaurant__name"], "filters": [delivered_only]}) == [
        ("Pho Place", 1), ("Taqueria", 1), (None, 1)
    ]
    big = {"metric": "gmv", "op": "gt", "value": 1000}
    assert run({"metrics": ["gmv"], "group_by": ["restaurant__name"], "metric_filters": [big]}) == [
        ("Pho Place", 1500), ("Taqueria", 3000)
    ]


def test_metric_time_uses_each_measures_agg_time(run):
    rows = run({"metrics": ["gmv", "refund_amount"], "group_by": ["metric_time__day"]})
    assert [(r[0].day, r[1], r[2]) for r in rows] == [(1, 3000, None), (2, 1500, None), (3, 800, 700), (4, None, 300)]


def test_derived_and_cumulative(run):
    assert run({"metrics": ["net_sales"], "group_by": ["restaurant__name"]}) == [
        ("Pho Place", 1500), ("Taqueria", 2300), (None, 500)
    ]
    rows = run({"metrics": ["gmv_rolling_2d"], "group_by": ["metric_time__day"],
                "time_range": {"start": "2026-12-02", "end": "2026-12-04"}})
    assert [(r[0].day, r[1]) for r in rows] == [(2, 3000 + 1500), (3, 1500 + 800)]


def test_hostile_value_is_one_literal(run):
    hostile = {"dimension": "status", "op": "eq", "values": ["it's\\; drop table core.fct_orders; --"]}
    assert run({"metrics": ["orders"], "filters": [hostile]}) == [(0,)]
    assert run({"metrics": ["orders"]}) == [(5,)]


def test_cumulative_has_a_row_for_every_day_in_range(run):
    window = {"start": "2026-12-02", "end": "2026-12-05"}
    alone = run({"metrics": ["gmv_rolling_2d"], "group_by": ["metric_time__day"], "time_range": window})
    assert [(r[0].day, r[1]) for r in alone] == [(2, 3000 + 1500), (3, 1500 + 800), (4, 800)]
    together = run({"metrics": ["gmv_rolling_2d", "refund_amount"], "group_by": ["metric_time__day"],
                    "time_range": window})
    assert [(r[0].day, r[1]) for r in together] == [(r[0].day, r[1]) for r in alone]


def test_derived_division_by_restaurant(run):
    assert run({"metrics": ["order_share"], "group_by": ["restaurant__name"]}) == [
        ("Pho Place", Decimal(1) / 2), ("Taqueria", 1), (None, 1)
    ]


def test_ne_and_not_in_keep_the_null_restaurant(run):
    for op in ("ne", "not_in"):
        spec = {"metrics": ["orders"], "filters": [{"dimension": "restaurant__name", "op": op, "values": ["Taqueria"]}]}
        assert run(spec) == [(2 + 1,)]


def test_time_filter_is_a_business_date(run):
    spec = {"metrics": ["orders"], "filters": [{"dimension": "placed_at", "op": "gte", "values": ["2026-12-02"]}]}
    assert run(spec) == [(3,)]
