import csv
import json
from datetime import date
from pathlib import Path

import httpx

from foodflow.reference.geo import polygons_of, region_of, ring_area_centroid
from foodflow.sources import SourceDown, land, reference_path, request

URL = "https://data.sf.gov/resource/j2bu-swwd.geojson"
LIMIT = 100


def fetch(landing_dir: Path, fetch_date: date, client: httpx.Client) -> Path:
    path = reference_path(landing_dir, "datasf", fetch_date)
    if path.exists():
        return path
    body = request(client, "GET", URL, "features", params={"$limit": str(LIMIT)})
    if len(json.loads(body)["features"]) >= LIMIT:
        raise SourceDown(f"{URL}: {LIMIT} features, the page limit, so the list may be cut")
    return land(path, body)


def read_zone_ids(path: Path) -> dict[str, int]:
    with path.open() as f:
        return {row["neighborhood"]: int(row["zone_id"]) for row in csv.DictReader(f)}


def parse(path: Path, zone_ids: dict[str, int]) -> list[dict]:
    features = sorted(
        (f for f in json.loads(path.read_bytes())["features"] if f["geometry"]),
        key=lambda f: f["properties"]["nhood"],
    )
    names = {f["properties"]["nhood"] for f in features}
    if names != zone_ids.keys():
        new, stale = sorted(names - zone_ids.keys()), sorted(zone_ids.keys() - names)
        raise ValueError(f"zone_ids differ from the snapshot: new {new}, stale {stale}")
    rows = []
    for f in features:
        measured = [ring_area_centroid(r) for r in polygons_of(f["geometry"])]
        area = sum(a for a, _, _ in measured)
        lat = sum(a * la for a, la, _ in measured) / area
        lon = sum(a * lo for a, _, lo in measured) / area
        rows.append(
            {
                "zone_id": zone_ids[f["properties"]["nhood"]],
                "neighborhood": f["properties"]["nhood"],
                "region": region_of(lat, lon),
                "centroid_lat": round(lat, 6),
                "centroid_lon": round(lon, 6),
                "area_km2": round(area, 3),
                "geojson": f["geometry"],
            }
        )
    return rows
