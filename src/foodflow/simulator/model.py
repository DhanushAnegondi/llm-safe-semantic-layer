import math
import random
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from foodflow.events import BUSINESS_TZ, Event, iso_ms
from foodflow.world import Courier, Customer, MenuItem, Restaurant, WeatherRow, Zone

NS = uuid.UUID("5d8f1c2e-7a3b-5e4f-9c6d-0b1a2f3e4d5c")
PRODUCER = "simulator/1"
HOUR_CURVE = (0.3, 0.2, 0.15, 0.1, 0.1, 0.1, 0.1, 0.3, 0.5, 0.6, 0.8, 1.3,
              1.6, 1.3, 0.8, 0.7, 0.9, 1.6, 2.2, 2.2, 1.6, 1.1, 0.7, 0.4)
WEEKDAY = (0.85, 0.95, 0.95, 0.95, 1.25, 1.3, 1.15)
SPEED_KMH = {"bike": 12, "scooter": 20, "car": 25}
SEGMENT_WEIGHT = {"new": 1, "regular": 3, "power": 9}
QUICK_CATEGORIES = frozenset({"Dessert", "Side", "Starter", "Breakfast"})
LINE_COUNTS = (1, 1, 2, 2, 2, 3, 3, 4)


@dataclass(frozen=True)
class World:
    zones: tuple[Zone, ...]
    restaurants: tuple[Restaurant, ...]
    menu: tuple[MenuItem, ...]
    customers: tuple[Customer, ...]
    couriers: tuple[Courier, ...]


@dataclass(frozen=True)
class ScheduledEvent:
    emit_time: datetime
    event: Event


def rainy(weather: WeatherRow | None) -> bool:
    return weather is not None and weather.precipitation_mm is not None and weather.precipitation_mm > Decimal("0.5")


def demand(local_hour: datetime, weather: WeatherRow | None, orders_per_day: int) -> float:
    cold = weather is not None and weather.temperature_c is not None and weather.temperature_c < 8
    base = orders_per_day * 7 / (sum(HOUR_CURVE) * sum(WEEKDAY))
    return (base * HOUR_CURVE[local_hour.hour] * WEEKDAY[local_hour.weekday()]
            * (1.2 if rainy(weather) else 1.0) * (1.05 if cold else 1.0))


def price(subtotal: int, distance_m: int, promo: str | None, tip_pct: int) -> dict[str, Any]:
    delivery = 199 + (50 * max(0, distance_m - 2000) + 500) // 1000
    service = min(max((subtotal + 5) // 10, 199), 599)
    small = 299 if subtotal < 1000 else 0
    discount = {"SAVE20": min((subtotal * 20 + 50) // 100, 1000), "FIVEOFF": 500 if subtotal > 2500 else 0}.get(
        promo or "", 0)
    tip = (subtotal * tip_pct + 50) // 100
    return {
        "subtotal_cents": subtotal, "delivery_fee_cents": delivery, "service_fee_cents": service,
        "small_order_fee_cents": small, "discount_cents": discount, "tip_cents": tip,
        "total_cents": subtotal + delivery + service + small - discount + tip,
        "promo_code": promo if discount else None,
    }


def travel_minutes(distance_m: int, vehicle: str, rain: bool) -> float:
    return distance_m / 1000 * 1.3 / SPEED_KMH[vehicle] * 60 * (1.15 if rain else 1.0)


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2 * 6_371_000 * math.asin(math.sqrt(a))


def ms(t: datetime) -> datetime:
    return t.replace(microsecond=t.microsecond // 1000 * 1000)


def minutes(m: float) -> timedelta:
    return timedelta(minutes=m)


class _Day:
    def __init__(self, seed: int, sim_date: date, world: World) -> None:
        self.seed, self.sim_date, self.world = seed, sim_date, world
        self.rng = random.Random(f"{seed}:{sim_date.isoformat()}")
        fixed = random.Random(f"{seed}:world")
        menus: dict[int, list[MenuItem]] = {}
        for m in world.menu:
            menus.setdefault(m.restaurant_id, []).append(m)
        self.menus = menus
        self.restaurants = [r for r in world.restaurants if r.restaurant_id in menus]
        self.popularity = {r.restaurant_id: fixed.paretovariate(1.5) for r in self.restaurants}
        cuisines = sorted({r.cuisine for r in self.restaurants})
        self.taste = {c.customer_id: fixed.choice(cuisines) for c in world.customers}
        self.zones = {z.zone_id: z for z in world.zones}
        self.customer_weights = [SEGMENT_WEIGHT[c.segment] for c in world.customers]
        self.couriers_by_zone: dict[int, list[Courier]] = {}
        for c in world.couriers:
            self.couriers_by_zone.setdefault(c.home_zone_id, []).append(c)

    def order(self, n: int, placed_at: datetime, weather: WeatherRow | None) -> list[ScheduledEvent]:
        rng, world = self.rng, self.world
        order_id = str(uuid.uuid5(NS, f"{self.seed}:{self.sim_date.isoformat()}:{n}"))
        customer = rng.choices(world.customers, self.customer_weights)[0]
        zone = self.zones[customer.home_zone_id]
        radius_km = math.sqrt(zone.area_km2 / math.pi) * math.sqrt(rng.random())
        angle = rng.uniform(0, 2 * math.pi)
        lat = zone.centroid_lat + radius_km / 111.32 * math.cos(angle)
        lon = zone.centroid_lon + radius_km / (111.32 * math.cos(math.radians(lat))) * math.sin(angle)

        def away(r: Restaurant) -> float:
            return haversine_m(zone.centroid_lat, zone.centroid_lon, r.lat, r.lon)

        nearby = [r for r in self.restaurants if away(r) <= 5000] or [min(self.restaurants, key=away)]
        weights = [self.popularity[r.restaurant_id] * (3 if r.cuisine == self.taste[customer.customer_id] else 1)
                   for r in nearby]
        restaurant = rng.choices(nearby, weights)[0]
        distance_m = round(haversine_m(lat, lon, restaurant.lat, restaurant.lon))
        menu = self.menus[restaurant.restaurant_id]
        picks = rng.sample(menu, min(rng.choice(LINE_COUNTS), len(menu)))
        lines = [{"line_no": i, "menu_item_id": m.menu_item_id, "quantity": 1 if rng.random() < 0.8 else 2,
                  "unit_price_cents": m.price_cents} for i, m in enumerate(picks, 1)]
        subtotal = sum(line["quantity"] * line["unit_price_cents"] for line in lines)
        promo = rng.choice(("SAVE20", "FIVEOFF")) if rng.random() < 0.08 else None
        tip_pct = rng.choice((10, 15, 20)) if rng.random() < 0.7 else 0
        money = price(subtotal, distance_m, promo, tip_pct)
        steps: list[tuple[str, datetime, dict[str, Any]]] = [("order_placed", placed_at, {
            "customer_id": customer.customer_id, "restaurant_id": restaurant.restaurant_id,
            "distance_m": distance_m, "items": lines, **money})]

        accept_at = placed_at + minutes(rng.uniform(1, 5))
        outcome = rng.random()
        if outcome < 0.01:
            steps.append(("order_rejected", accept_at,
                          {"reason": rng.choice(("closed", "too_busy", "item_unavailable"))}))
        else:
            prep = max(rng.uniform(8, 15) if m.category in QUICK_CATEGORIES else rng.uniform(12, 25) for m in picks)
            assigned_at = accept_at + minutes(rng.uniform(0, 6))
            courier = rng.choice(self.couriers_by_zone.get(restaurant.zone_id) or world.couriers)
            picked_at = max(accept_at + minutes(prep), assigned_at + minutes(rng.uniform(2, 8)))
            travel = travel_minutes(distance_m, courier.vehicle, rainy(weather))
            delivered_at = picked_at + minutes(travel)
            path = [("order_accepted", accept_at, {}),
                    ("courier_assigned", assigned_at, {"courier_id": courier.courier_id}),
                    ("order_picked_up", picked_at, {}), ("order_delivered", delivered_at, {})]
            if outcome < 0.05:
                cancel_at = placed_at + (picked_at - placed_at) * rng.random()
                steps += [s for s in path[:2] if s[1] < cancel_at]
                steps.append(("order_cancelled", cancel_at, {
                    "by": "customer", "reason": rng.choice(("changed_mind", "too_slow", "other"))}))
            else:
                steps += path
                if rng.random() < 0.03:
                    steps.append(self.refund(order_id, placed_at, delivered_at, travel, money, lines))

        events = []
        for seq, (event_type, at, payload) in enumerate(steps, 1):
            at = ms(at)
            event = Event(1, str(uuid.uuid5(NS, f"{order_id}:{seq}")), event_type, order_id, seq, at,
                          zone.zone_id, PRODUCER, payload)
            events.append(ScheduledEvent(at, event))
        return events

    def refund(self, order_id: str, placed_at: datetime, delivered_at: datetime, travel: float,
               money: dict[str, Any], lines: list[dict[str, Any]]) -> tuple[str, datetime, dict[str, Any]]:
        rng = self.rng
        refund_at = delivered_at + timedelta(days=rng.uniform(0, 7))
        item = None
        if travel > 45:
            reason, amount = "late_delivery", money["delivery_fee_cents"]
        else:
            reason = rng.choice(("missing_item", "quality"))
            line = rng.choice(lines)
            if reason == "missing_item":
                amount, item = line["unit_price_cents"], line["menu_item_id"]
            else:
                amount = (money["subtotal_cents"] + 1) // 2
        return ("order_refunded", refund_at, {
            "refund_id": str(uuid.uuid5(NS, f"{order_id}:refund")), "amount_cents": amount, "reason": reason,
            "menu_item_id": item, "order_placed_at": iso_ms(ms(placed_at))})


def day_hours(sim_date: date) -> list[datetime]:
    tz = ZoneInfo(BUSINESS_TZ)
    start = datetime.combine(sim_date, time(), tz).astimezone(UTC)
    end = datetime.combine(sim_date + timedelta(days=1), time(), tz).astimezone(UTC)
    return [start + timedelta(hours=h) for h in range(int((end - start) / timedelta(hours=1)))]


def simulate_day(seed: int, sim_date: date, world: World, weather: Mapping[datetime, WeatherRow],
                 orders_per_day: int) -> list[ScheduledEvent]:
    day = _Day(seed, sim_date, world)
    tz = ZoneInfo(BUSINESS_TZ)
    scheduled: list[ScheduledEvent] = []
    n = 0
    for hour in day_hours(sim_date):
        w = weather.get(hour)
        lam = demand(hour.astimezone(tz), w, orders_per_day)
        offset = day.rng.expovariate(lam)
        while offset < 1:
            n += 1
            scheduled += day.order(n, hour + timedelta(hours=offset), w)
            offset += day.rng.expovariate(lam)
    return sorted(scheduled, key=lambda s: (s.emit_time, s.event.event_id))
