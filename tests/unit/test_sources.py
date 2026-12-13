import json
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from urllib.parse import parse_qs

import httpx
import pytest

from foodflow.reference import cli
from foodflow.sources import SourceDown, datasf, latest_landed, mealdb, osm, weather

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "sources"
AS_OF = datetime(2026, 12, 12, 18, tzinfo=UTC)


@pytest.fixture(autouse=True)
def no_retry_wait(monkeypatch):
    monkeypatch.setattr("foodflow.sources.RETRY_WAIT", 0)


def client(handler):
    calls = []

    def wrapped(request):
        calls.append(request)
        return handler(request)

    return httpx.Client(transport=httpx.MockTransport(wrapped)), calls


def body_of(name):
    return (FIX / name).read_bytes()


def test_fetch_lands_raw_body_once(tmp_path):
    http, calls = client(lambda r: httpx.Response(200, content=body_of("osm.json")))
    path = osm.fetch(tmp_path, date(2026, 12, 12), http)
    again = osm.fetch(tmp_path, date(2026, 12, 12), http)
    assert path == again == tmp_path / "reference" / "osm" / "fetch_date=2026-12-12" / "response.json"
    assert path.read_bytes() == body_of("osm.json")
    assert len(calls) == 1
    assert "foodflow" in calls[0].headers["user-agent"]


def test_overpass_query_is_a_box_because_the_area_name_san_francisco_also_names_places_in_latin_america(tmp_path):
    http, calls = client(lambda r: httpx.Response(200, content=body_of("osm.json")))
    osm.fetch(tmp_path, date(2026, 12, 12), http)
    query = parse_qs(calls[0].content.decode())["data"][0]
    assert "(37.7,-122.52,37.83,-122.35)" in query and "area" not in query


def test_fetch_retries_once_then_lands(tmp_path):
    answers = iter([httpx.Response(503), httpx.Response(200, content=body_of("datasf.json"))])
    http, calls = client(lambda r: next(answers))
    path = datasf.fetch(tmp_path, date(2026, 12, 12), http)
    assert path.read_bytes() == body_of("datasf.json")
    assert len(calls) == 2


def test_fetch_gives_up_after_one_retry_and_lands_nothing(tmp_path):
    http, calls = client(lambda r: httpx.Response(500))
    with pytest.raises(SourceDown):
        datasf.fetch(tmp_path, date(2026, 12, 12), http)
    assert len(calls) == 2
    assert not list(tmp_path.rglob("response.json"))


def test_overpass_error_text_with_status_200_is_source_down(tmp_path):
    http, _ = client(lambda r: httpx.Response(200, text="Error: runtime error: open64: 2 No such file"))
    with pytest.raises(SourceDown):
        osm.fetch(tmp_path, date(2026, 12, 12), http)
    assert not list(tmp_path.rglob("response.json"))


def test_osm_parse_keeps_raw_cuisine_and_tags():
    rows = {r["osm_id"]: r for r in osm.parse(FIX / "osm.json")}
    assert len(rows) == 15
    r = rows[317081652]
    assert (r["name"], r["cuisine"], r["lat"], r["lon"]) == (
        "John's Grill Live Jazz",
        "steak;seafood",
        37.7854639,
        -122.4071525,
    )
    assert r["tags"]["amenity"] == "restaurant"


@pytest.mark.parametrize(
    ("raw", "want"),
    [("steak;seafood", "steak"), (" Italian;pizza", "italian"), ("coffee_shop", "coffee_shop")],
)
def test_cuisine_of_takes_first_value_lowercased(raw, want):
    assert osm.cuisine_of(raw) == want


def test_datasf_parse_takes_ids_from_the_seed_not_from_position_and_regions_from_the_centroid():
    rows = datasf.parse(FIX / "datasf.json", datasf.read_zone_ids(FIX / "zone_ids.csv"))
    assert [(r["zone_id"], r["neighborhood"]) for r in rows] == [
        (4, "Chinatown"),
        (13, "Japantown"),
        (36, "Tenderloin"),
    ]
    assert [r["region"] for r in rows] == ["northeast", "northwest", "northeast"]
    japantown = rows[1]
    assert 37.78 < japantown["centroid_lat"] < 37.79 and -122.44 < japantown["centroid_lon"] < -122.42
    assert 0.05 < japantown["area_km2"] < 1.0
    assert japantown["geojson"]["type"] == "MultiPolygon"


def test_committed_zone_seed_keeps_the_ids_of_the_first_capture():
    ids = datasf.read_zone_ids(Path(__file__).resolve().parents[2] / "seed" / "zone_ids.csv")
    assert len(ids) == 41 and sorted(ids.values()) == list(range(1, 42))
    assert (ids["Bayview Hunters Point"], ids["Chinatown"], ids["Japantown"], ids["Tenderloin"]) == (1, 4, 13, 36)
    assert ids["Western Addition"] == 41


@pytest.mark.parametrize(
    "seed",
    [
        {"Chinatown": 4, "Japantown": 13},
        {"Chinatown": 4, "Japantown": 13, "Tenderloin": 36, "Nowhere": 5},
        {"Chinatown": 4, "Japan Town": 13, "Tenderloin": 36},
    ],
    ids=["new neighborhood", "stale seed entry", "renamed neighborhood"],
)
def test_datasf_parse_raises_when_names_and_seed_differ(seed):
    with pytest.raises(ValueError, match="zone_ids"):
        datasf.parse(FIX / "datasf.json", seed)


def test_datasf_fetch_refuses_a_page_that_hit_the_limit(tmp_path):
    full = json.dumps({"features": [{"geometry": None, "properties": {"nhood": str(i)}} for i in range(100)]})
    http, _ = client(lambda r: httpx.Response(200, content=full))
    with pytest.raises(SourceDown):
        datasf.fetch(tmp_path, date(2026, 12, 12), http)
    assert not list(tmp_path.rglob("response.json"))


def test_precipitation_null_is_not_rainy_false():
    assert weather.is_rainy(None) is None
    assert weather.is_rainy(Decimal("0.0")) is False
    assert weather.is_rainy(Decimal("0.1")) is True


def test_weather_load_picks_the_snapshot_for_the_day_like_the_reference_sources(tmp_path):
    for label in ("fetch_hour=2026-12-10T05", "fetch_hour=2026-12-11T05", "fetch_hour=2026-12-13T05"):
        (tmp_path / "weather" / "forecast" / label).mkdir(parents=True)
        (tmp_path / "weather" / "forecast" / label / "response.json").write_text("{}")
    got = cli.latest_weather(tmp_path, "forecast", date(2026, 12, 12))
    assert got.parent.name == "fetch_hour=2026-12-11T05"
    with pytest.raises(SourceDown):
        cli.latest_weather(tmp_path, "forecast", date(2026, 12, 9))
    with pytest.raises(SourceDown):
        cli.latest_weather(tmp_path, "archive", date(2026, 12, 12))


def test_mealdb_parse_joins_category_and_area_by_meal_id():
    meals = {m["meal_id"]: m for m in mealdb.parse(FIX / "mealdb.json")}
    assert len(meals) == 8
    assert meals[52961] == {"meal_id": 52961, "name": "Budino Di Ricotta", "category": "Dessert", "area": "Italian"}
    assert meals[52796]["category"] is None and meals[52796]["area"] == "Italian"
    assert meals[53120]["category"] == "Dessert" and meals[53120]["area"] == "Norway"


def test_mealdb_fetch_lands_every_category_and_mapped_area(tmp_path):
    def handler(request):
        q = dict(request.url.params)
        if request.url.path.endswith("list.php"):
            return httpx.Response(200, json={"meals": [{"strCategory": "Dessert"}]})
        if q.get("c") == "Dessert":
            return httpx.Response(200, content=json.dumps(json.loads(body_of("mealdb.json"))["category"]["Dessert"]))
        if q.get("a") == "Italian":
            return httpx.Response(200, content=json.dumps(json.loads(body_of("mealdb.json"))["area"]["Italian"]))
        return httpx.Response(200, json={"meals": None})

    http, _ = client(handler)
    path = mealdb.fetch(tmp_path, date(2026, 12, 12), http)
    assert path == tmp_path / "reference" / "mealdb" / "fetch_date=2026-12-12" / "response.json"
    assert len(mealdb.parse(path)) == 8


def test_weather_rows_are_utc_decimal_and_keep_nulls(tmp_path):
    rows = weather.weather_rows(FIX / "forecast.json", "forecast", AS_OF)
    assert len(rows) == 6
    first, last = rows[0], rows[-1]
    assert first.hour_utc == datetime(2026, 12, 10, 0, tzinfo=UTC)
    assert (first.temperature_c, first.precipitation_mm, first.weather_code) == (Decimal("12.4"), Decimal("0.0"), 0)
    assert (last.hour_utc, last.temperature_c) == (datetime(2026, 12, 10, 5, tzinfo=UTC), Decimal("8.4"))
    assert first.source == "forecast" and first.as_of_hour == AS_OF

    p = tmp_path / "w.json"
    p.write_text(
        '{"hourly":{"time":["2026-12-10T00:00","2026-12-10T01:00"],'
        '"temperature_2m":[null,12.34567890123456789],"precipitation":[null,0.5],"weather_code":[null,61]}}'
    )
    gap, wet = weather.weather_rows(p, "archive", AS_OF)
    assert (gap.temperature_c, gap.precipitation_mm, gap.weather_code) == (None, None, None)
    assert wet.temperature_c == Decimal("12.34567890123456789")


def test_fetch_forecast_asks_for_two_past_days_in_gmt(tmp_path):
    http, calls = client(lambda r: httpx.Response(200, content=body_of("forecast.json")))
    path = weather.fetch_forecast(tmp_path, datetime(2026, 12, 12, 18, 40, tzinfo=UTC), http)
    assert path == tmp_path / "weather" / "forecast" / "fetch_hour=2026-12-12T18" / "response.json"
    q = dict(calls[0].url.params)
    assert (q["past_days"], q["forecast_days"], q["timezone"]) == ("2", "1", "GMT")


def test_fetch_archive_lands_once_per_window(tmp_path):
    http, calls = client(lambda r: httpx.Response(200, content=body_of("archive.json")))
    a = weather.fetch_archive(tmp_path, date(2026, 11, 10), date(2026, 11, 11), http)
    b = weather.fetch_archive(tmp_path, date(2026, 11, 10), date(2026, 11, 11), http)
    assert a == b and len(calls) == 1
    q = dict(calls[0].url.params)
    assert (q["start_date"], q["end_date"], q["timezone"]) == ("2026-11-10", "2026-11-11", "GMT")


def test_archive_rows_cover_the_days_before_today_as_archive_as_of_today(tmp_path):
    http, calls = client(lambda r: httpx.Response(200, content=body_of("archive.json")))
    rows = weather.archive_rows(tmp_path, date(2026, 11, 12), 2, http)
    q = dict(calls[0].url.params)
    assert (q["start_date"], q["end_date"]) == ("2026-11-10", "2026-11-11")
    assert len(rows) == 6
    assert {(r.source, r.as_of_hour) for r in rows} == {("archive", datetime(2026, 11, 12, tzinfo=UTC))}
    assert rows[0].hour_utc == datetime(2026, 11, 10, 0, tzinfo=UTC)


def test_weather_cli_rejects_commands_other_than_archive():
    with pytest.raises(SystemExit):
        weather.main(["forecast"])


def test_latest_landed_picks_newest_snapshot_not_after_the_day(tmp_path):
    for day in ("2026-12-10", "2026-12-11", "2026-12-13"):
        d = tmp_path / "reference" / "osm" / f"fetch_date={day}"
        d.mkdir(parents=True)
        (d / "response.json").write_text("{}")
    got = latest_landed(tmp_path, "osm", date(2026, 12, 12))
    assert got.parent.name == "fetch_date=2026-12-11"
    with pytest.raises(SourceDown):
        latest_landed(tmp_path, "osm", date(2026, 12, 9))
    with pytest.raises(SourceDown):
        latest_landed(tmp_path, "datasf", date(2026, 12, 12))
