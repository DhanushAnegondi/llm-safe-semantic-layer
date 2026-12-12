import json
from datetime import date
from pathlib import Path

import httpx

from foodflow.sources import land, reference_path, request

URL = "https://maps.mail.ru/osm/tools/overpass/api/interpreter"
BBOX = "(37.7,-122.52,37.83,-122.35)"
QUERY = f'[out:json][timeout:90];node["amenity"~"^(restaurant|fast_food|cafe)$"]["cuisine"]{BBOX};out;'


def fetch(landing_dir: Path, fetch_date: date, client: httpx.Client) -> Path:
    path = reference_path(landing_dir, "osm", fetch_date)
    if path.exists():
        return path
    return land(path, request(client, "POST", URL, "elements", data={"data": QUERY}))


def cuisine_of(raw: str) -> str:
    return raw.split(";")[0].strip().lower()


def parse(path: Path) -> list[dict]:
    return [
        {
            "osm_id": e["id"],
            "name": e["tags"]["name"],
            "cuisine": e["tags"]["cuisine"],
            "lat": e["lat"],
            "lon": e["lon"],
            "tags": e["tags"],
        }
        for e in json.loads(path.read_bytes())["elements"]
        if e["type"] == "node" and "name" in e["tags"] and "cuisine" in e["tags"]
    ]
