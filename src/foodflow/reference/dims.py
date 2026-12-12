import csv
import uuid
from collections.abc import Iterable, Sequence
from pathlib import Path

import psycopg
from psycopg import sql
from psycopg.types.json import Json

from foodflow.reference import menu
from foodflow.reference.geo import polygons_of, zone_of
from foodflow.sources import datasf, mealdb, osm
from foodflow.world import Restaurant, Zone, population

ZONE_COLUMNS = ("zone_id", "neighborhood", "region", "centroid_lat", "centroid_lon", "area_km2", "geojson")
UNKNOWN_ZONE = (0, "Unknown", "unknown", None, None, None, None)


def upsert(cur: psycopg.Cursor, table: str, key: str, columns: Sequence[str], rows: Iterable[tuple]) -> None:
    names = sql.SQL(", ").join(map(sql.Identifier, columns))
    marks = sql.SQL(", ").join(sql.Placeholder() * len(columns))
    sets = sql.SQL(", ").join(sql.SQL("{0} = excluded.{0}").format(sql.Identifier(c)) for c in columns if c != key)
    query = sql.SQL("insert into core.{} ({}) values ({}) on conflict ({}) do update set {}")
    cur.executemany(query.format(sql.Identifier(table), names, marks, sql.Identifier(key), sets), list(rows))


def load_staging(conn: psycopg.Connection, paths: dict[str, Path]) -> dict[str, int]:
    with paths["ids"].open() as f:
        wanted = {int(row["osm_id"]) for row in csv.DictReader(f)}
    restaurants = [
        (r["osm_id"], r["name"], r["cuisine"], r["lat"], r["lon"], Json(r["tags"]))
        for r in osm.parse(paths["osm"])
        if r["osm_id"] in wanted
    ]
    zones = [
        tuple(Json(z[c]) if c == "geojson" else z[c] for c in ZONE_COLUMNS)
        for z in datasf.parse(paths["datasf"], datasf.read_zone_ids(paths["zone_ids"]))
    ]
    meals = [(m["meal_id"], m["name"], m["category"], m["area"]) for m in mealdb.parse(paths["mealdb"])]
    with conn.transaction(), conn.cursor() as cur:
        cur.execute("truncate staging.osm_restaurant, staging.datasf_zone, staging.mealdb_meal")
        cur.executemany(
            "insert into staging.osm_restaurant (osm_id, name, cuisine, lat, lon, tags)"
            " values (%s, %s, %s, %s, %s, %s)",
            restaurants,
        )
        cur.executemany(
            "insert into staging.datasf_zone"
            " (zone_id, neighborhood, region, centroid_lat, centroid_lon, area_km2, geojson)"
            " values (%s, %s, %s, %s, %s, %s, %s)",
            zones,
        )
        cur.executemany(
            "insert into staging.mealdb_meal (meal_id, name, category, area) values (%s, %s, %s, %s)", meals
        )
    return {"osm_restaurant": len(restaurants), "datasf_zone": len(zones), "mealdb_meal": len(meals)}


def build_dims(conn: psycopg.Connection, seed: int) -> dict[str, int]:
    with conn.transaction(), conn.cursor() as cur:
        zone_rows = cur.execute(
            "select zone_id, neighborhood, region, centroid_lat, centroid_lon, area_km2, geojson"
            " from staging.datasf_zone order by zone_id"
        ).fetchall()
        zones = [Zone(z, n, r, float(la), float(lo), float(a), polygons_of(g)) for z, n, r, la, lo, a, g in zone_rows]
        upsert(cur, "dim_zone", "zone_id", ZONE_COLUMNS, [UNKNOWN_ZONE, *[(*z[:6], Json(z[6])) for z in zone_rows]])

        staged = cur.execute(
            "select osm_id, name, cuisine, lat, lon, tags from staging.osm_restaurant order by osm_id"
        ).fetchall()
        restaurants = [
            Restaurant(
                i,
                n,
                osm.cuisine_of(c),
                zone_of(float(la), float(lo), zones),
                float(la),
                float(lo),
                menu.price_tier(i, t["amenity"]),
            )
            for i, n, c, la, lo, t in staged
        ]
        cur.execute("update core.dim_restaurant set is_active = false")
        upsert(
            cur,
            "dim_restaurant",
            "restaurant_id",
            ("restaurant_id", "name", "cuisine", "zone_id", "lat", "lon", "price_tier", "is_active"),
            [(r.restaurant_id, r.name, r.cuisine, r.zone_id, r.lat, r.lon, r.price_tier, True) for r in restaurants],
        )

        meals = [
            {"meal_id": i, "name": n, "category": c, "area": a}
            for i, n, c, a in cur.execute("select meal_id, name, category, area from staging.mealdb_meal").fetchall()
        ]
        items = [m for r in restaurants for m in menu.menu_for(r, meals)]
        cur.execute("update core.dim_menu_item set is_active = false")
        upsert(
            cur,
            "dim_menu_item",
            "menu_item_id",
            ("menu_item_id", "restaurant_id", "meal_id", "name", "category", "area", "price_cents", "is_active"),
            [
                (uuid.UUID(m.menu_item_id), m.restaurant_id, m.meal_id, m.name, m.category, m.area, m.price_cents, True)
                for m in items
            ],
        )

        customers, couriers = population(seed, zones)
        upsert(
            cur,
            "dim_customer",
            "customer_id",
            ("customer_id", "home_zone_id", "segment", "signup_date"),
            [(uuid.UUID(c.customer_id), c.home_zone_id, c.segment, c.signup_date) for c in customers],
        )
        upsert(
            cur,
            "dim_courier",
            "courier_id",
            ("courier_id", "vehicle", "home_zone_id", "onboard_date"),
            [(uuid.UUID(c.courier_id), c.vehicle, c.home_zone_id, c.onboard_date) for c in couriers],
        )
    return {
        "dim_zone": len(zones) + 1,
        "dim_restaurant": len(restaurants),
        "dim_menu_item": len(items),
        "dim_customer": len(customers),
        "dim_courier": len(couriers),
    }
