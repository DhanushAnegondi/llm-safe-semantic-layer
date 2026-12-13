import hashlib
import json
import shutil
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path

import psycopg
import pytest

from semlayer.catalog import load_catalog
from semlayer.drift import golden_drift
from semlayer.model import Catalog, Compiled, FilterDef, MeasureDef
from semlayer.ontology.client import refresh
from semlayer.ontology.convert import ossie_to_drafts
from semlayer.ontology.verify import verify, verify_certified

OSSIE = (Path(__file__).parents[1] / "fixtures" / "ossie" / "foodflow.ossie.yaml").read_text()

SEED = """
insert into core.dim_zone (zone_id, neighborhood, region) values
  (1, 'Mission', 'southeast'), (2, 'SoMa', 'southeast'), (3, 'Marina', 'northwest'),
  (4, 'Sunset', 'southwest'), (5, 'Nob Hill', 'northeast');
insert into core.dim_restaurant (restaurant_id, name, cuisine, zone_id, lat, lon, price_tier, is_active) values
  (101, 'Taqueria', 'mexican', 1, 37.76, -122.42, 1, true), (102, 'Noodle Bar', 'thai', 2, 37.78, -122.41, 2, true);
insert into core.dim_menu_item (menu_item_id, restaurant_id, meal_id, name, category, area, price_cents, is_active)
values ('00000000-0000-0000-0000-0000000000e1', 101, 1, 'Burrito', 'Beef', 'Mexican', 1000, true),
       ('00000000-0000-0000-0000-0000000000e2', 101, 2, 'Taco', 'Beef', 'Mexican', 500, true),
       ('00000000-0000-0000-0000-0000000000e3', 102, 3, 'Pad Thai', 'Noodles', 'Thai', 2000, true);
insert into core.dim_customer (customer_id, home_zone_id, segment, signup_date) values
  ('00000000-0000-0000-0000-0000000000c1', 1, 'new', '2026-11-01'),
  ('00000000-0000-0000-0000-0000000000c2', 2, 'regular', '2026-10-01');
insert into core.dim_courier (courier_id, vehicle, home_zone_id, onboard_date) values
  ('00000000-0000-0000-0000-0000000000d1', 'bike', 1, '2026-09-01'),
  ('00000000-0000-0000-0000-0000000000d2', 'car', 2, '2026-09-01');
insert into core.dim_date (date_key, day_of_week, day_name, is_weekend, week_start, month_start, year) values
  ('2026-12-10', 4, 'Thursday', false, '2026-12-07', '2026-12-01', 2026)
on conflict (date_key) do nothing;
insert into core.fct_weather_hourly (hour_utc, hour_local, is_rainy, source, source_rank, as_of_hour) values
  ('2026-12-10 18:00+00', '2026-12-10 10:00', false, 'archive', 1, '2026-12-11 00:00+00'),
  ('2026-12-10 19:00+00', '2026-12-10 11:00', true, 'archive', 1, '2026-12-11 00:00+00'),
  ('2026-12-10 20:00+00', '2026-12-10 12:00', false, 'archive', 1, '2026-12-11 00:00+00');
insert into core.fct_orders (order_id, customer_id, restaurant_id, courier_id, delivery_zone_id, region, status,
                             placed_date_local, subtotal_cents, total_cents, last_seq, last_arrival_hour) values
  ('00000000-0000-0000-0000-0000000000a1', '00000000-0000-0000-0000-0000000000c1', 101,
   '00000000-0000-0000-0000-0000000000d1', 1, 'southeast', 'delivered', '2026-12-10', 1000, 1200, 5, now()),
  ('00000000-0000-0000-0000-0000000000a2', '00000000-0000-0000-0000-0000000000c2', 102,
   '00000000-0000-0000-0000-0000000000d2', 2, 'southeast', 'delivered', '2026-12-10', 2000, 2300, 5, now()),
  ('00000000-0000-0000-0000-0000000000a3', '00000000-0000-0000-0000-0000000000c1', 101,
   null, 3, 'northwest', 'cancelled', '2026-12-10', 500, 600, 3, now());
insert into core.fct_order_items (order_id, line_no, menu_item_id, restaurant_id, region, quantity, unit_price_cents,
                                  line_total_cents, placed_at_local, placed_date_local) values
  ('00000000-0000-0000-0000-0000000000a1', 1, '00000000-0000-0000-0000-0000000000e1', 101, 'southeast', 1, 1000, 1000,
   '2026-12-10 10:00', '2026-12-10'),
  ('00000000-0000-0000-0000-0000000000a1', 2, '00000000-0000-0000-0000-0000000000e2', 101, 'southeast', 2, 500, 1000,
   '2026-12-10 10:00', '2026-12-10'),
  ('00000000-0000-0000-0000-0000000000a2', 1, '00000000-0000-0000-0000-0000000000e3', 102, 'southeast', 3, 2000, 6000,
   '2026-12-10 11:00', '2026-12-10'),
  ('00000000-0000-0000-0000-0000000000a3', 1, '00000000-0000-0000-0000-0000000000e1', 101, 'northwest', 1, 1000, 1000,
   '2026-12-10 12:00', '2026-12-10');
insert into core.fct_refunds (refund_id, order_id, region, delivery_zone_id, reason, amount_cents, refunded_at,
                              refunded_at_local, refunded_date_local, order_placed_at_local, order_placed_date_local)
values ('00000000-0000-0000-0000-0000000000f1', '00000000-0000-0000-0000-0000000000a1', 'southeast', 1, 'late', 300,
        '2026-12-10 20:00+00', '2026-12-10 12:00', '2026-12-10', '2026-12-10 10:00', '2026-12-10'),
       ('00000000-0000-0000-0000-0000000000f2', '00000000-0000-0000-0000-0000000000a2', 'southeast', 2, 'missing_item',
        200, '2026-12-10 21:00+00', '2026-12-10 13:00', '2026-12-10', '2026-12-10 11:00', '2026-12-10');
"""
GMV_REF = ("select coalesce(sum(subtotal_cents), 0) from core.fct_orders where status = 'delivered' "
           "and placed_date_local >= %(start)s and placed_date_local < %(end)s")
REFUND_REF = ("select sum(amount_cents) from core.fct_refunds where reason = 'late' "
              "and refunded_date_local >= %(start)s and refunded_date_local < %(end)s")


@pytest.fixture
def conn(warehouse):
    with psycopg.connect(warehouse["super"]) as c:
        c.execute(SEED)
        yield c
        c.rollback()


@pytest.fixture
def reference(tmp_path):
    ref = tmp_path / "reference"
    ref.mkdir()
    (ref / "gmv.sql").write_text(GMV_REF)
    (ref / "refund_amount.sql").write_text(REFUND_REF)
    return ref


def table(report):
    return {(v.object_kind, v.name): (v.verdict, v.reason) for v in report.verdicts}


def test_ai_drafts_are_verified_against_constraints_and_data(conn, reference):
    models, metrics, _ = ossie_to_drafts(OSSIE)
    report = verify(models, metrics, conn, None, reference)

    assert table(report) == {
        ("key", "orders"): ("accepted", None),
        ("key", "order_items"): ("accepted", None),
        ("key", "customers"): ("accepted", None),
        ("key", "couriers"): ("accepted", None),
        ("key", "zones"): ("accepted", None),
        ("key", "refunds"): ("accepted", None),
        ("key", "weather_hourly"): ("rejected", "no_constraint"),
        ("key", "menu_items"): ("rejected", "no_constraint"),
        ("relationship", "orders.orders_to_customers"): ("accepted", None),
        ("relationship", "orders.orders_to_couriers"): ("rejected", "orphans"),
        ("relationship", "orders.orders_to_order_items"): ("rejected", "cardinality_mismatch"),
        ("relationship", "order_items.order_items_to_zones"): ("proposed", None),
        ("relationship", "order_items.order_items_to_menu_items"): ("rejected", "many_to_many"),
        ("relationship", "refunds.refunds_to_orders"): ("rejected", "cardinality_mismatch"),
        ("metric", "gmv"): ("accepted", None),
        ("metric", "revenue"): ("rejected", "no_reference"),
        ("metric", "refund_amount"): ("rejected", "value_mismatch"),
    }
    assert report.summary == {"accepted": 8, "proposed": 1, "rejected": 8, "agrees": 0, "human_added": 0}

    ev = {(v.object_kind, v.name): v.evidence for v in report.verdicts}
    assert ev["key", "orders"].items() >= {
        "constraint": "fct_orders_pkey", "rows": 3, "distinct": 3, "nulls": 0}.items()
    assert ev["key", "weather_hourly"]["distinct"] == 3
    assert ev["relationship", "orders.orders_to_customers"].items() >= {
        "fk": "fct_orders_customer_id_fkey", "orphans": 0, "cardinality": "many_to_one"}.items()
    assert ev["relationship", "orders.orders_to_couriers"]["orphans"] == 3
    assert ev["relationship", "orders.orders_to_order_items"]["reversed_fk"] == "fct_order_items_order_id_fkey"
    assert ev["relationship", "order_items.order_items_to_zones"]["orphans"] == 0
    assert ev["relationship", "order_items.order_items_to_menu_items"]["target_duplicates"] == 1
    assert ev["metric", "refund_amount"].items() >= {
        "draft": Decimal(500), "reference": Decimal(300), "delta": Decimal(200)}.items()
    assert ev["metric", "gmv"].items() >= {
        "draft": Decimal(3000), "reference": Decimal(3000), "measure": "orders.gmv"}.items()


def test_one_to_one_only_from_a_unique_constraint(conn, reference):
    models, _, _ = ossie_to_drafts(OSSIE)
    conn.execute("set constraints all immediate")
    conn.execute("alter table core.fct_refunds add constraint fct_refunds_order_id_key unique (order_id)")
    report = verify(models, [], conn, None, reference)
    rel = {v.name: v for v in report.verdicts}["refunds.refunds_to_orders"]
    assert (rel.verdict, rel.evidence["cardinality"]) == ("accepted", "one_to_one")


def test_draft_against_certified_agrees_or_reports_changed_definition(conn, reference):
    models, metrics, _ = ossie_to_drafts(OSSIE)
    drafts = {m.name: m for m in models}
    gmv = {m.name: m for m in metrics}["gmv"]
    certified_orders = replace(drafts["orders"], status="certified", version=1, measures=(
        MeasureDef("delivered_subtotal", "sum", "subtotal_cents", "placed_at",
                   (FilterDef("status", "in", ("delivered", "refunded")),)),))
    catalog = Catalog(
        models={"orders": certified_orders, "dates": replace(drafts["zones"], name="dates", origin="human")},
        metrics={"gmv": replace(gmv, measure="orders.delivered_subtotal", status="certified", version=1)},
        definitions_version="v1",
    )
    report = verify([drafts["orders"]], [gmv], conn, catalog, reference)
    got = {(v.object_kind, v.name): v for v in report.verdicts}
    assert got["key", "orders"].verdict == "agrees"
    changed = got["metric", "gmv"]
    assert (changed.verdict, changed.reason) == ("rejected", "definition_changed")
    assert changed.evidence["certified"]["filter"] != changed.evidence["draft"]["filter"]
    assert report.summary["agrees"] == 4 and report.summary["human_added"] == 1


def test_golden_drift_reports_a_changed_compiled_definition_and_upserts(conn, reference):
    models, metrics, _ = ossie_to_drafts(OSSIE)
    catalog = Catalog({m.name: m for m in models}, {m.name: m for m in metrics if m.name != "refund_amount"}, "v7")

    def compile_without_status_filter(spec, cat):
        assert spec.metrics in {("gmv",), ("revenue",)} and spec.time_range.start == date(2026, 12, 10)
        sql = "select sum(subtotal_cents) from core.fct_orders where placed_date_local = '2026-12-10'"
        return Compiled(sql, "x", {}, cat.definitions_version)

    for _ in range(2):
        rows = golden_drift(conn, catalog, reference, date(2026, 12, 10), compile_fn=compile_without_status_filter)
    by_metric = {r.metric: r for r in rows}
    assert (by_metric["gmv"].compiled_value, by_metric["gmv"].reference_value, by_metric["gmv"].delta) == (
        Decimal(3500), Decimal(3000), Decimal(500))
    assert (by_metric["revenue"].reference_value, by_metric["revenue"].delta) == (None, None)
    stored = conn.execute("select metric, delta, definitions_version from ops.metric_drift order by metric").fetchall()
    assert stored == [("gmv", Decimal(500), "v7"), ("revenue", None, "v7")]


class FakeAO:
    def __init__(self):
        self.calls = []

    def enable_compilation(self):
        self.calls.append("enable")

    def wait_ready(self, deadline_s=1800, every_s=15):
        self.calls.append("ready")
        return {}

    def database_id(self, name):
        self.calls.append(name)
        return "d1"

    def export_ossie(self, ids):
        self.calls.append(ids)
        return OSSIE


def test_refresh_compiles_exports_converts_verifies_and_writes_drafts(conn, reference, tmp_path):
    ao = FakeAO()
    report = refresh(ao, conn, tmp_path / "drafts", date(2026, 12, 12), reference)
    assert ao.calls == ["enable", "ready", "warehouse", ["d1"]]
    assert report.summary == {"accepted": 8, "proposed": 1, "rejected": 11, "agrees": 0, "human_added": 0}
    day = tmp_path / "drafts" / "2026-12-12"
    assert json.loads((day / "verify_report.json").read_text())["summary"] == report.summary
    assert (day / "export.ossie.yaml").read_text() == OSSIE
    assert {p.name for p in day.glob("*.yaml")} >= {"orders.yaml", "metrics.yaml", "weather_hourly.yaml"}
    assert report.drafts_sha256["orders.yaml"] == hashlib.sha256((day / "orders.yaml").read_bytes()).hexdigest()


def test_certified_key_on_a_missing_table_is_rejected_not_agrees(conn, reference):
    models, _, _ = ossie_to_drafts(OSSIE)
    orders = {m.name: m for m in models}["orders"]
    catalog = Catalog({"orders": replace(orders, status="certified", origin="human")}, {}, "v1")
    report = verify([replace(orders, table="core.no_such_table", relationships=())], [], conn, catalog, reference)
    (key,) = report.verdicts
    assert (key.verdict, key.reason) == ("rejected", "no_constraint")


def test_draft_without_primary_key_is_rejected_and_the_run_continues(conn, reference):
    models = {m.name: m for m in ossie_to_drafts(OSSIE)[0]}
    report = verify([replace(models["zones"], primary_key=()), models["customers"]], [], conn, None, reference)
    assert table(report) == {("key", "zones"): ("rejected", "no_constraint"), ("key", "customers"): ("accepted", None)}


def test_empty_measure_is_no_evidence_never_null_equals_null(conn, reference):
    models, metrics, _ = ossie_to_drafts(OSSIE)
    conn.execute("delete from core.fct_refunds")
    report = verify(models, [m for m in metrics if m.name == "refund_amount"], conn, None, reference)
    assert table(report)["metric", "refund_amount"] == ("rejected", "no_evidence")


def test_fk_matching_survives_search_path(conn, reference):
    models, _, _ = ossie_to_drafts(OSSIE)
    conn.execute("set search_path = core, public")
    got = table(verify(models, [], conn, None, reference))
    assert got["relationship", "orders.orders_to_customers"] == ("accepted", None)
    assert got["relationship", "refunds.refunds_to_orders"] == ("rejected", "cardinality_mismatch")
    assert got["relationship", "orders.orders_to_order_items"] == ("rejected", "cardinality_mismatch")


def test_drift_with_both_values_null_is_an_empty_day_not_drift(conn, reference):
    models, metrics, _ = ossie_to_drafts(OSSIE)
    catalog = Catalog({m.name: m for m in models}, {m.name: m for m in metrics if m.name == "refund_amount"}, "v1")

    def empty(spec, cat):
        return Compiled("select sum(amount_cents) from core.fct_refunds where false", "x", {}, "v1")

    (row,) = golden_drift(conn, catalog, reference, date(2026, 12, 11), compile_fn=empty)
    assert (row.compiled_value, row.reference_value, row.delta) == (None, None, Decimal(0))


def test_golden_drift_compiles_a_cumulative_metric_by_day(conn, reference):
    fixture = load_catalog(Path(__file__).parents[1] / "unit" / "fixtures" / "semantic")
    catalog = replace(fixture, metrics={"gmv_rolling_2d": fixture.metrics["gmv_rolling_2d"]})
    conn.execute("update core.fct_orders set placed_at_local = placed_date_local + time '10:00'")
    shutil.copy(Path(__file__).parents[2] / "semantic" / "golden" / "reference" / "gmv_rolling_2d.sql", reference)
    (row,) = golden_drift(conn, catalog, reference, date(2026, 12, 10))
    assert (row.compiled_value, row.reference_value, row.delta) == (Decimal(3000), Decimal(3000), Decimal(0))


def test_key_on_a_column_the_table_lacks_is_rejected_not_a_crash(conn, reference):
    # Live AO export 2026-12-13 proposed order_item keyed (order_id, line_number); the column is line_no.
    models, metrics, _ = ossie_to_drafts(OSSIE)
    items = next(m for m in models if m.table == "core.fct_order_items")
    hallucinated = replace(items, primary_key=("order_id", "line_number"), relationships=())

    v = verify([hallucinated], [], conn, None, reference).verdicts[0]

    assert (v.object_kind, v.verdict, v.reason) == ("key", "rejected", "no_constraint")
    assert v.evidence["declared"] == [["fct_order_items_pkey", ["order_id", "line_no"]]]


def test_verify_certified_counts_the_human_objects_of_the_catalog(conn, reference):
    models, _, _ = ossie_to_drafts(OSSIE)
    zones = {m.name: m for m in models}["zones"]
    catalog = Catalog({"zones": replace(zones, origin="human")}, {}, "v1")
    assert verify_certified(conn, catalog, reference).summary["human_added"] == 1
