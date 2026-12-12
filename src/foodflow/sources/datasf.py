import json
from datetime import date
from pathlib import Path

import httpx

from foodflow.reference.geo import polygons_of, region_of, ring_area_centroid
from foodflow.sources import land, reference_path, request

URL = "https://data.sf.gov/resource/j2bu-swwd.geojson"


def fetch(landing_dir: Path, fetch_date: date, client: httpx.Client) -> Path:
    path = reference_path(landing_dir, "datasf", fetch_date)
    if path.exists():
        return path
    return land(path, request(client, "GET", URL, "features", params={"$limit": "100"}))


def parse(path: Path) -> list[dict]:
    features = sorted(
        (f for f in json.loads(path.read_bytes())["features"] if f["geometry"]),
        key=lambda f: f["properties"]["nhood"],
    )
    rows = []
    for zone_id, f in enumerate(features, start=1):
        measured = [ring_area_centroid(r) for r in polygons_of(f["geometry"])]
        area = sum(a for a, _, _ in measured)
        lat = sum(a * la for a, la, _ in measured) / area
        lon = sum(a * lo for a, _, lo in measured) / area
        rows.append(
            {
                "zone_id": zone_id,
                "neighborhood": f["properties"]["nhood"],
                "region": region_of(lat, lon),
                "centroid_lat": round(lat, 6),
                "centroid_lon": round(lon, 6),
                "area_km2": round(area, 3),
                "geojson": f["geometry"],
            }
        )
    return rows
