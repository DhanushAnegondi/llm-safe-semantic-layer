from dataclasses import dataclass
from datetime import date, datetime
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
