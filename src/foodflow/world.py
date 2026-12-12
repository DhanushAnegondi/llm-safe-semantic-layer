import random
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal


@dataclass(frozen=True)
class Zone:
    zone_id: int
    neighborhood: str
    region: str
    centroid_lat: float
    centroid_lon: float
    area_km2: float
    polygons: tuple[tuple[tuple[float, float], ...], ...]


@dataclass(frozen=True)
class Restaurant:
    restaurant_id: int
    name: str
    cuisine: str
    zone_id: int
    lat: float
    lon: float
    price_tier: int


@dataclass(frozen=True)
class MenuItem:
    menu_item_id: str
    restaurant_id: int
    meal_id: int
    name: str
    category: str
    area: str
    price_cents: int


@dataclass(frozen=True)
class Customer:
    customer_id: str
    home_zone_id: int
    segment: str
    signup_date: date


@dataclass(frozen=True)
class Courier:
    courier_id: str
    vehicle: str
    home_zone_id: int
    onboard_date: date


@dataclass(frozen=True)
class WeatherRow:
    hour_utc: datetime
    temperature_c: Decimal | None
    precipitation_mm: Decimal | None
    weather_code: int | None
    source: str
    as_of_hour: datetime



CUSTOMERS = 1500
COURIERS = 150
SEGMENTS = (("new", 3), ("regular", 5), ("power", 2))
VEHICLES = (("bike", 4), ("scooter", 3), ("car", 3))


def population(seed: int, zones: Sequence[Zone]) -> tuple[tuple[Customer, ...], tuple[Courier, ...]]:
    rng = random.Random(seed)
    homes = [z for z in zones if z.zone_id != 0]
    weights = [z.area_km2 for z in homes]

    def uid(kind: str, i: int) -> str:
        return str(uuid.uuid5(uuid.NAMESPACE_OID, f"{kind}:{seed}:{i}"))

    customers = tuple(
        Customer(
            uid("customer", i),
            rng.choices(homes, weights)[0].zone_id,
            rng.choices([s for s, _ in SEGMENTS], [w for _, w in SEGMENTS])[0],
            date(2026, 1, 1) + timedelta(days=rng.randrange(345)),
        )
        for i in range(CUSTOMERS)
    )
    couriers = tuple(
        Courier(
            uid("courier", i),
            rng.choices([v for v, _ in VEHICLES], [w for _, w in VEHICLES])[0],
            rng.choices(homes, weights)[0].zone_id,
            date(2025, 6, 1) + timedelta(days=rng.randrange(500)),
        )
        for i in range(COURIERS)
    )
    return customers, couriers
