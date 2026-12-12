from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from foodflow.events import parse, to_json
from foodflow.simulator.model import World, demand, price, simulate_day, travel_minutes
from foodflow.world import Courier, Customer, MenuItem, Restaurant, WeatherRow, Zone

LA = ZoneInfo("America/Los_Angeles")
MONDAY = date(2026, 12, 7)
ALLOWED_PATHS = {
    ("order_placed", "order_rejected"),
    ("order_placed", "order_cancelled"),
    ("order_placed", "order_accepted", "order_cancelled"),
    ("order_placed", "order_accepted", "courier_assigned", "order_cancelled"),
    ("order_placed", "order_accepted", "courier_assigned", "order_picked_up", "order_delivered"),
    ("order_placed", "order_accepted", "courier_assigned", "order_picked_up", "order_delivered", "order_refunded"),
}


def uid(prefix: str, i: int) -> str:
    return f"{prefix}{i:06d}-0000-5000-8000-000000000000"


def tiny_world() -> World:
    zones = tuple(Zone(z, f"zone {z}", "northeast", 37.79 - 0.01 * z, -122.41, 1.5, ()) for z in (1, 2, 3))
    cuisines = ("Italian", "Thai", "Mexican", "Indian")
    restaurants = tuple(
        Restaurant(100 + i, f"r{i}", cuisines[i % 4], 1 + i % 3, 37.79 - 0.004 * i, -122.41 + 0.003 * i, 1 + i % 3)
        for i in range(8)
    )
    categories = ("Dessert", "Pasta", "Chicken", "Side", "Seafood")
    menu = tuple(
        MenuItem(uid("aa", r.restaurant_id * 10 + k), r.restaurant_id, 5000 + k, f"m{k}", categories[k % 5], "x",
                 650 + 175 * k + 40 * (r.restaurant_id % 3))
        for r in restaurants for k in range(5)
    )
    segments = ("new", "regular", "regular", "power")
    customers = tuple(Customer(uid("cc", i), 1 + i % 3, segments[i % 4], date(2025, 1, 1)) for i in range(60))
    couriers = tuple(Courier(uid("dd", i), ("bike", "scooter", "car")[i % 3], 1 + i % 3, date(2025, 1, 1))
                     for i in range(20))
    return World(zones, restaurants, menu, customers, couriers)


@pytest.fixture(scope="module")
def monday():
    day = simulate_day(7, MONDAY, tiny_world(), {}, 1300)
    assert len(day) > 3000
    return day


def by_order(scheduled):
    orders = defaultdict(list)
    for s in scheduled:
        orders[s.event.order_id].append(s.event)
    return {k: sorted(v, key=lambda e: e.seq) for k, v in orders.items()}


def test_demand_ratios_from_design_table():
    mon_noon = demand(datetime(2026, 12, 7, 12, tzinfo=LA), None, 1300)
    fri_dinner = demand(datetime(2026, 12, 11, 18, tzinfo=LA), None, 1300)
    sat_four = demand(datetime(2026, 12, 12, 4, tzinfo=LA), None, 1300)
    assert fri_dinner / mon_noon == pytest.approx((2.2 * 1.25) / (1.6 * 0.85))
    assert sat_four / fri_dinner == pytest.approx((0.1 * 1.3) / (2.2 * 1.25))


def test_week_of_demand_sums_to_seven_days_of_orders():
    start = datetime(2026, 12, 7, tzinfo=LA)
    hours = [start + timedelta(hours=h) for h in range(7 * 24)]
    assert sum(demand(h, None, 1300) for h in hours) == pytest.approx(7 * 1300)


def weather(precip: str, temp: str) -> WeatherRow:
    hour = datetime(2026, 12, 7, 20, tzinfo=UTC)
    return WeatherRow(hour, Decimal(temp), Decimal(precip), 61, "archive", hour)


def test_weather_multipliers():
    hour = datetime(2026, 12, 7, 12, tzinfo=LA)
    dry = demand(hour, None, 1300)
    assert demand(hour, weather("0.6", "12.0"), 1300) == pytest.approx(dry * 1.2)
    assert demand(hour, weather("0.5", "12.0"), 1300) == pytest.approx(dry)
    assert demand(hour, weather("0.0", "7.9"), 1300) == pytest.approx(dry * 1.05)
    assert demand(hour, weather("3.0", "6.0"), 1300) == pytest.approx(dry * 1.26)


@pytest.mark.parametrize("subtotal,distance,promo,tip,expected", [
    (850, 3500, None, 0, (274, 199, 299, 0, 0, 1622, None)),
    (4000, 1200, "SAVE20", 15, (199, 400, 0, 800, 600, 4399, "SAVE20")),
    (7000, 6000, "SAVE20", 20, (399, 599, 0, 1000, 1400, 8398, "SAVE20")),
    (2400, 2000, "FIVEOFF", 10, (199, 240, 0, 0, 240, 3079, None)),
    (3000, 2000, "FIVEOFF", 0, (199, 300, 0, 500, 0, 2999, "FIVEOFF")),
    (1234, 2730, None, 10, (236, 199, 0, 0, 123, 1792, None)),
])
def test_price_hand_worked(subtotal, distance, promo, tip, expected):
    p = price(subtotal, distance, promo, tip)
    got = (p["delivery_fee_cents"], p["service_fee_cents"], p["small_order_fee_cents"], p["discount_cents"],
           p["tip_cents"], p["total_cents"], p["promo_code"])
    assert got == expected
    assert p["subtotal_cents"] == subtotal


def test_travel_minutes_by_vehicle_and_rain():
    assert travel_minutes(5000, "bike", False) == pytest.approx(32.5)
    assert travel_minutes(5000, "bike", True) == pytest.approx(37.375)
    assert travel_minutes(5000, "car", False) == pytest.approx(15.6)


def test_every_order_follows_the_state_machine(monday):
    for events in by_order(monday).values():
        assert tuple(e.event_type for e in events) in ALLOWED_PATHS
        assert [e.seq for e in events] == list(range(1, len(events) + 1))
        times = [e.event_time for e in events]
        assert times == sorted(times)
        assert len({e.zone_id for e in events}) == 1


def test_event_ids_unique_and_contract_valid(monday):
    assert len({s.event.event_id for s in monday}) == len(monday)
    assert [s.emit_time for s in monday] == sorted(s.emit_time for s in monday)
    for s in monday:
        assert parse(to_json(s.event)) == s.event
        assert s.emit_time == s.event.event_time


def test_placed_money_identity_and_lines(monday):
    for events in by_order(monday).values():
        p = events[0].payload
        assert p["subtotal_cents"] == sum(i["quantity"] * i["unit_price_cents"] for i in p["items"])
        assert p["total_cents"] == (p["subtotal_cents"] + p["delivery_fee_cents"] + p["service_fee_cents"]
                                    + p["small_order_fee_cents"] - p["discount_cents"] + p["tip_cents"])
        assert 1 <= len(p["items"]) <= 4


def test_refunds_late_and_priced_by_reason(monday):
    refunds = 0
    for events in by_order(monday).values():
        if events[-1].event_type != "order_refunded":
            continue
        refunds += 1
        r, placed, delivered = events[-1].payload, events[0], events[-2]
        assert r["order_placed_at"] == to_json(placed).split(b'"event_time":"')[1][:24].decode()
        assert timedelta(0) <= events[-1].event_time - delivered.event_time <= timedelta(days=7)
        lines = {i["menu_item_id"]: i["unit_price_cents"] for i in placed.payload["items"]}
        expected = {
            "missing_item": lines.get(r["menu_item_id"]),
            "late_delivery": placed.payload["delivery_fee_cents"],
            "quality": (placed.payload["subtotal_cents"] + 1) // 2,
        }[r["reason"]]
        assert r["amount_cents"] == expected
    assert refunds > 0


def test_rates_near_design(monday):
    orders = by_order(monday)
    expected = 1300 * 0.85 * 7 / 7.4
    assert abs(len(orders) - expected) < 0.15 * expected
    last = [events[-1].event_type for events in orders.values()]
    delivered = sum(t in ("order_delivered", "order_refunded") for t in last)
    assert 0.02 < last.count("order_cancelled") / len(orders) < 0.06
    assert 0.002 < last.count("order_rejected") / len(orders) < 0.025
    assert 0.015 < last.count("order_refunded") / delivered < 0.05


def test_rain_raises_orders():
    hours = [datetime.combine(MONDAY, datetime.min.time(), LA).astimezone(UTC) + timedelta(hours=h)
             for h in range(24)]
    wet = {h: WeatherRow(h, Decimal("12.0"), Decimal("2.0"), 63, "archive", h) for h in hours}
    dry_orders = len(by_order(simulate_day(7, MONDAY, tiny_world(), {}, 1300)))
    wet_orders = len(by_order(simulate_day(7, MONDAY, tiny_world(), wet, 1300)))
    assert wet_orders > 1.1 * dry_orders


def test_deterministic_per_seed(monday):
    assert simulate_day(7, MONDAY, tiny_world(), {}, 1300) == monday
    assert simulate_day(8, MONDAY, tiny_world(), {}, 1300) != monday
