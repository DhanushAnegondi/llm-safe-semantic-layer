import argparse
import logging
import os
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import psycopg

from foodflow.events import BUSINESS_TZ
from foodflow.simulator.model import World, day_hours, simulate_day
from foodflow.simulator.publisher import Publisher
from foodflow.simulator.schedule import ensure_schedule
from foodflow.world import Courier, Customer, MenuItem, Restaurant, WeatherRow, Zone

log = logging.getLogger("foodflow.simulator")


def load_world(conn: psycopg.Connection) -> World:
    zones = tuple(Zone(zone_id, neighborhood, region, float(lat), float(lon), float(area), ()) for
                  zone_id, neighborhood, region, lat, lon, area in conn.execute(
        "select zone_id, neighborhood, region, centroid_lat, centroid_lon, area_km2 from core.dim_zone "
        "where centroid_lat is not null and area_km2 is not null order by zone_id"))
    restaurants = tuple(Restaurant(rid, name, cuisine, zone_id, float(lat), float(lon), tier) for
                        rid, name, cuisine, zone_id, lat, lon, tier in conn.execute(
        "select restaurant_id, name, cuisine, zone_id, lat, lon, price_tier from core.dim_restaurant "
        "where is_active order by restaurant_id"))
    menu = tuple(MenuItem(str(mid), rid, meal_id, name, category, area, cents) for
                 mid, rid, meal_id, name, category, area, cents in conn.execute(
        "select menu_item_id, restaurant_id, meal_id, name, category, area, price_cents from core.dim_menu_item "
        "where is_active order by restaurant_id, meal_id"))
    customers = tuple(Customer(str(cid), zone_id, segment, signup) for cid, zone_id, segment, signup in conn.execute(
        "select customer_id, home_zone_id, segment, signup_date from core.dim_customer order by customer_id"))
    couriers = tuple(Courier(str(cid), vehicle, zone_id, onboard) for cid, vehicle, zone_id, onboard in conn.execute(
        "select courier_id, vehicle, home_zone_id, onboard_date from core.dim_courier order by courier_id"))
    return World(zones, restaurants, menu, customers, couriers)


def load_weather(conn: psycopg.Connection, sim_date: date) -> dict[datetime, WeatherRow]:
    hours = day_hours(sim_date)
    rows = conn.execute(
        "select hour_utc, temperature_c, precipitation_mm, weather_code, source, as_of_hour "
        "from core.fct_weather_hourly where hour_utc >= %s and hour_utc <= %s", (hours[0], hours[-1]))
    return {row[0].astimezone(UTC): WeatherRow(*row) for row in rows}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m foodflow.simulator")
    sub = parser.add_subparsers(dest="command", required=True)
    history = sub.add_parser("history")
    history.add_argument("--days", type=int, default=int(os.environ.get("SIM_HISTORY_DAYS", "30")))
    sub.add_parser("live")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    seed, per_day = int(os.environ["SIM_SEED"]), int(os.environ["SIM_ORDERS_PER_DAY"])
    sim_dir = Path(os.environ["SIM_DIR"])
    tz = ZoneInfo(BUSINESS_TZ)
    with psycopg.connect(os.environ["WH_SIM_DSN"], autocommit=True) as conn:
        world = load_world(conn)

        def ensure(d: date) -> None:
            ensure_schedule(sim_dir, d, lambda: simulate_day(seed, d, world, load_weather(conn, d), per_day))

        publisher = Publisher(os.environ["RABBITMQ_URL"], sim_dir)
        today = datetime.now(tz).date()
        if args.command == "history":
            for back in range(args.days, 0, -1):
                ensure(today - timedelta(days=back))
            log.info("history published %d events", publisher.publish_due(datetime.now(UTC)))
            return 0
        while True:
            ensure(datetime.now(tz).date())
            sent = publisher.publish_due(datetime.now(UTC))
            if sent:
                log.info("published %d events", sent)
            publisher.connection.sleep(1)


if __name__ == "__main__":
    sys.exit(main())
