import hashlib
import json
import random
from datetime import date

import pytest

from foodflow.reference import geo, menu, sample
from foodflow.world import Restaurant, Zone, population

SQUARE_A = ((37.0, -122.0), (37.0, -121.0), (38.0, -121.0), (38.0, -122.0))
SQUARE_B = ((40.0, -120.0), (40.0, -119.0), (41.0, -119.0), (41.0, -120.0))
ZONES = [
    Zone(1, "A and B", "northeast", 37.5, -121.5, 1.0, (SQUARE_A, SQUARE_B)),
    Zone(2, "C", "southwest", 10.5, 10.5, 1.0, (((10.0, 10.0), (10.0, 11.0), (11.0, 11.0), (11.0, 10.0)),)),
]


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def test_zone_of_ray_casting_inside_either_polygon_and_zero_outside():
    assert geo.zone_of(37.5, -121.5, ZONES) == 1
    assert geo.zone_of(40.5, -119.5, ZONES) == 1
    assert geo.zone_of(10.5, 10.5, ZONES) == 2
    assert geo.zone_of(39.0, -121.5, ZONES) == 0
    assert geo.zone_of(37.5, -123.0, ZONES) == 0
    assert geo.zone_of(0.0, 0.0, []) == 0


@pytest.mark.parametrize(
    ("lat", "lon", "want"),
    [
        (37.80, -122.40, "northeast"),
        (37.80, -122.45, "northwest"),
        (37.74, -122.40, "southeast"),
        (37.74, -122.45, "southwest"),
    ],
)
def test_region_is_the_quadrant_around_market_and_van_ness(lat, lon, want):
    assert geo.region_of(lat, lon) == want


def test_polygons_of_swaps_geojson_lon_lat_and_keeps_outer_rings_only():
    geometry = {
        "type": "MultiPolygon",
        "coordinates": [
            [
                [[-122.0, 37.0], [-121.0, 37.0], [-121.0, 38.0], [-122.0, 37.0]],
                [[-121.8, 37.1], [-121.7, 37.1], [-121.7, 37.2]],
            ],
            [[[-120.0, 40.0], [-119.0, 40.0], [-119.0, 41.0], [-120.0, 40.0]]],
        ],
    }
    rings = geo.polygons_of(geometry)
    assert len(rings) == 2
    assert rings[0] == ((37.0, -122.0), (37.0, -121.0), (38.0, -121.0), (37.0, -122.0))


def test_ring_area_and_centroid_of_a_hundredth_degree_square():
    ring = ((37.77, -122.42), (37.77, -122.41), (37.78, -122.41), (37.78, -122.42))
    area, lat, lon = geo.ring_area_centroid(ring)
    assert area == pytest.approx(0.9764, rel=0.02)
    assert (lat, lon) == (pytest.approx(37.775, abs=1e-6), pytest.approx(-122.415, abs=1e-6))


def test_quotas_are_proportional_capped_and_drop_rare_cuisines():
    assert sample.quotas({"a": 60, "b": 30, "c": 10}, 10) == {"a": 6, "b": 3, "c": 1}
    assert sample.quotas({"a": 970, "b": 30}, 10)["b"] == 1
    assert sample.quotas({"a": 5, "b": 5}, 100) == {"a": 5, "b": 5}
    assert "b" not in sample.quotas({"a": 50, "b": 4}, 10)


def write_osm(path, nodes):
    elements = [
        {
            "type": "node",
            "id": i,
            "lat": 37.7,
            "lon": -122.4,
            "tags": {"name": f"n{i}", "amenity": "restaurant", "cuisine": c},
        }
        for i, c in nodes
    ]
    path.write_text(json.dumps({"elements": elements}))


def test_sample_picks_lowest_sha256_ids_per_cuisine_in_any_input_order(tmp_path):
    nodes = [(i, "italian") for i in range(1, 7)] + [(i, "thai") for i in range(11, 15)]
    a, b = tmp_path / "a.json", tmp_path / "b.json"
    write_osm(a, nodes)
    random.Random(1).shuffle(nodes)
    write_osm(b, nodes)
    want = sorted(range(1, 7), key=lambda i: sha(str(i)))[:2] + sorted(range(11, 15), key=lambda i: sha(str(i)))[:1]
    assert sorted(sample.sample_restaurants(a, {"italian": 2, "thai": 1})) == sorted(want)
    assert sample.sample_restaurants(a, {"italian": 2, "thai": 1}) == sample.sample_restaurants(
        b, {"italian": 2, "thai": 1}
    )


def test_sample_skips_unlisted_cuisines(tmp_path):
    write_osm(tmp_path / "a.json", [(1, "italian"), (2, "thai")])
    assert sample.sample_restaurants(tmp_path / "a.json", {"thai": 5}) == [2]


def test_price_tier_follows_amenity_and_restaurants_split_between_2_and_3():
    assert {menu.price_tier(i, "fast_food") for i in range(50)} == {1}
    assert {menu.price_tier(i, "cafe") for i in range(50)} == {1}
    assert {menu.price_tier(i, "restaurant") for i in range(200)} == {2, 3}


def test_prices_end_in_49_or_99_stay_in_band_and_rise_with_tier():
    for category, (lo, hi) in menu.BANDS.items():
        for meal_id in range(100):
            p1, p2, p3 = (menu.price_cents(category, t, 7, meal_id) for t in (1, 2, 3))
            assert p1 <= p2 <= p3
            assert all(p % 50 == 49 for p in (p1, p2, p3))
            assert lo * 0.85 - 26 <= p1 and p3 <= hi * 1.2 + 25
    assert menu.price_cents("Dessert", 2, 7, 3) == menu.price_cents("Dessert", 2, 7, 3)
    assert menu.price_cents(None, 2, 7, 3) == menu.price_cents("Miscellaneous", 2, 7, 3)


def meals(n, area, category, start=0):
    return [{"meal_id": start + i, "name": f"m{start + i}", "category": category, "area": area} for i in range(n)]


def restaurant(cuisine, rid=42):
    return Restaurant(rid, "r", cuisine, 1, 37.7, -122.4, 2)


def test_menu_takes_eight_area_matches_with_lowest_hash_and_stable_ids():
    pool = meals(10, "Italian", "Pasta") + meals(20, "Thai", "Chicken", start=100)
    items = menu.menu_for(restaurant("italian"), pool)
    want = sorted(range(10), key=lambda i: sha(f"42:{i}"))[:8]
    assert sorted(i.meal_id for i in items) == sorted(want)
    assert all(i.area == "Italian" and i.restaurant_id == 42 for i in items)
    assert items == menu.menu_for(restaurant("italian"), list(reversed(pool)))
    assert len({i.menu_item_id for i in items}) == 8
    assert menu.menu_for(restaurant("italian", 43), pool)[0].menu_item_id != items[0].menu_item_id


def test_menu_falls_back_to_category_then_anything_and_never_repeats_a_meal():
    pool = meals(5, "Norway", "Seafood") + meals(10, "Thai", "Chicken", start=100)
    items = menu.menu_for(restaurant("seafood"), pool)
    assert len(items) == 8 and len({i.meal_id for i in items}) == 8
    assert {i.meal_id for i in items} >= set(range(5))
    assert len(menu.menu_for(restaurant("seafood"), meals(3, "Thai", "Chicken"))) == 3


def test_population_is_deterministic_closed_and_keyed_by_seed():
    a = population(20261212, ZONES)
    assert a == population(20261212, ZONES)
    assert a != population(20261213, ZONES)
    customers, couriers = a
    assert len(customers) > 100 and len(couriers) > 10
    assert len({c.customer_id for c in customers}) == len(customers)
    assert len({c.courier_id for c in couriers}) == len(couriers)
    assert {c.home_zone_id for c in customers + couriers} <= {1, 2}
    assert {c.segment for c in customers} == {"new", "regular", "power"}
    assert {c.vehicle for c in couriers} == {"bike", "scooter", "car"}
    assert all(date(2026, 1, 1) <= c.signup_date < date(2026, 12, 12) for c in customers)
