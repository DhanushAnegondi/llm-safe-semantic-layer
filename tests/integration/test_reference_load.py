import hashlib
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import psycopg
import pytest

from foodflow.reference import dims
from foodflow.sources import weather

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "sources"
IDS = [286132370, 366699257, 371011277, 380314308, 383509298, 2501316103]
TABLES = ["dim_zone", "dim_restaurant", "dim_menu_item", "dim_customer", "dim_courier", "fct_weather_hourly"]
SEED = 20261212


@pytest.fixture
def conn(warehouse):
    with psycopg.connect(warehouse["as"]("loader"), autocommit=True) as c:
        for t in TABLES:
            c.execute(f"truncate core.{t} cascade")
        yield c
        for t in TABLES:
            c.execute(f"truncate core.{t} cascade")


def paths(tmp_path, ids):
    ids_file = tmp_path / "restaurant_ids.csv"
    ids_file.write_text("osm_id,cuisine\n" + "".join(f"{i},x\n" for i in ids))
    return {
        "osm": FIX / "osm.json",
        "datasf": FIX / "datasf.json",
        "zone_ids": FIX / "zone_ids.csv",
        "mealdb": FIX / "mealdb.json",
        "ids": ids_file,
    }


def snapshot(conn):
    out = {}
    for t in TABLES:
        rows = conn.execute(f"select t::text from core.{t} t order by 1").fetchall()
        out[t] = (len(rows), hashlib.sha256(repr(rows).encode()).hexdigest())
    return out


def load(conn, tmp_path, ids=IDS):
    staged = dims.load_staging(conn, paths(tmp_path, ids))
    built = dims.build_dims(conn, SEED)
    rows = weather.weather_rows(FIX / "forecast.json", "forecast", datetime(2026, 12, 12, 18, tzinfo=UTC))
    weather.upsert_weather(conn, rows)
    return staged, built


def test_load_counts_and_reload_is_identical(conn, tmp_path):
    staged, built = load(conn, tmp_path)
    assert staged == {"osm_restaurant": 6, "datasf_zone": 3, "mealdb_meal": 8}
    assert built["dim_zone"] == 4 and built["dim_restaurant"] == 6
    first = snapshot(conn)
    assert first["dim_zone"][0] == 4 and first["dim_restaurant"][0] == 6
    assert first["dim_menu_item"][0] == 6 * 8 and first["fct_weather_hourly"][0] == 6
    assert (first["dim_customer"][0], first["dim_courier"][0]) == (1500, 150)
    load(conn, tmp_path)
    assert snapshot(conn) == first


def test_zones_regions_and_restaurant_zone_assignment(conn, tmp_path):
    load(conn, tmp_path)
    zones = dict(conn.execute("select neighborhood, zone_id from core.dim_zone").fetchall())
    assert zones == {"Unknown": 0, "Chinatown": 4, "Japantown": 13, "Tenderloin": 36}
    placed = dict(conn.execute("select restaurant_id, zone_id from core.dim_restaurant").fetchall())
    assert placed[371011277] == 4 and placed[2501316103] == 13 and placed[380314308] == 36
    assert placed[286132370] == 0
    assert conn.execute("select region from core.dim_zone where zone_id = 0").fetchone() == ("unknown",)


def test_dropped_restaurant_is_soft_deleted_with_its_menu_and_returns_on_reload(conn, tmp_path):
    load(conn, tmp_path)
    load(conn, tmp_path, IDS[:-1])
    assert conn.execute("select count(*) from core.dim_restaurant").fetchone() == (6,)
    assert conn.execute("select is_active from core.dim_restaurant where restaurant_id = 2501316103").fetchone() == (
        False,
    )
    assert conn.execute(
        "select count(*) from core.dim_menu_item where restaurant_id = 2501316103 and is_active"
    ).fetchone() == (0,)
    assert conn.execute("select count(*) from core.dim_menu_item where is_active").fetchone() == (40,)
    load(conn, tmp_path)
    assert conn.execute("select count(*) from core.dim_restaurant where is_active").fetchone() == (6,)


def test_menu_prices_are_positive_cents_ending_49_or_99(conn, tmp_path):
    load(conn, tmp_path)
    assert conn.execute("select count(*) from core.dim_menu_item").fetchone() == (48,)
    assert conn.execute("select count(*) from core.dim_menu_item where price_cents % 50 <> 49").fetchone() == (0,)


def test_weather_archive_beats_forecast_and_older_forecast_never_overwrites(conn, tmp_path):
    load(conn, tmp_path)
    noon = datetime(2026, 12, 12, 12, tzinfo=UTC)
    older = weather.weather_rows(FIX / "forecast.json", "forecast", datetime(2026, 12, 12, 17, tzinfo=UTC))
    assert weather.upsert_weather(conn, older) == 0
    archive = weather.weather_rows(FIX / "archive.json", "archive", noon)
    rows = [replace(r, hour_utc=r.hour_utc.replace(year=2026, month=12, day=10)) for r in archive]
    assert weather.upsert_weather(conn, rows) == 6
    assert conn.execute("select distinct source, source_rank from core.fct_weather_hourly").fetchall() == [
        ("archive", 2)
    ]
    newer_forecast = weather.weather_rows(FIX / "forecast.json", "forecast", datetime(2026, 12, 12, 23, tzinfo=UTC))
    assert weather.upsert_weather(conn, newer_forecast) == 0
    assert conn.execute(
        "select hour_local, is_rainy from core.fct_weather_hourly where hour_utc = %s", (rows[0].hour_utc,)
    ).fetchone() == (
        datetime(2026, 12, 9, 16),
        False,
    )
