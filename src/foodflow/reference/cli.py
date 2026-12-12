import argparse
import os
import sys
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx
import psycopg

from foodflow.reference import dims, sample
from foodflow.sources import SourceDown, datasf, latest_landed, mealdb, osm, weather

SAMPLE_SIZE = 300
ARCHIVE_DAYS = 30


def fetch(landing: Path, now: datetime) -> dict[str, Path]:
    today = now.date()
    landed = {}
    with httpx.Client() as client:
        for name, source in (("osm", osm), ("datasf", datasf), ("mealdb", mealdb)):
            try:
                landed[name] = source.fetch(landing, today, client)
            except SourceDown as exc:
                print(f"ALERT {name} down, using last landed snapshot: {exc}", file=sys.stderr)
                landed[name] = latest_landed(landing, name, today)
        landed["forecast"] = weather.fetch_forecast(landing, now, client)
        landed["archive"] = weather.fetch_archive(
            landing, today - timedelta(days=ARCHIVE_DAYS), today - timedelta(days=1), client
        )
    return landed


def seed_dir() -> Path:
    return Path(os.environ.get("SEED_DIR", "seed"))


def write_sample(osm_response: Path, seed_file: Path) -> int:
    rows = osm.parse(osm_response)
    counts = Counter(osm.cuisine_of(r["cuisine"]) for r in rows)
    ids = set(sample.sample_restaurants(osm_response, sample.quotas(counts, SAMPLE_SIZE)))
    cuisine = {r["osm_id"]: osm.cuisine_of(r["cuisine"]) for r in rows}
    seed_file.parent.mkdir(parents=True, exist_ok=True)
    seed_file.write_text("osm_id,cuisine\n" + "".join(f"{i},{cuisine[i]}\n" for i in sorted(ids)))
    return len(ids)


def as_of(response: Path) -> datetime:
    label = response.parent.name
    if label.startswith("fetch_hour="):
        return datetime.fromisoformat(label.removeprefix("fetch_hour=") + ":00").replace(tzinfo=UTC)
    return datetime.fromisoformat(label.rsplit("_", 1)[1]).replace(tzinfo=UTC)


def latest_weather(landing: Path, kind: str, today: date) -> Path:
    found = sorted(p for p in (landing / "weather" / kind).glob("*/response.json") if as_of(p).date() <= today)
    if not found:
        raise SourceDown(f"no landed {kind} weather on or before {today}")
    return found[-1]


def load(dsn: str, landing: Path, today: date, seed: int) -> dict[str, int]:
    paths = {name: latest_landed(landing, name, today) for name in ("osm", "datasf", "mealdb")} | {
        "ids": seed_dir() / "restaurant_ids.csv",
        "zone_ids": seed_dir() / "zone_ids.csv",
    }
    with psycopg.connect(dsn, autocommit=True) as conn:
        counts = dims.load_staging(conn, paths) | dims.build_dims(conn, seed)
        for kind in ("archive", "forecast"):
            latest = latest_weather(landing, kind, today)
            counts[f"weather_{kind}"] = weather.upsert_weather(conn, weather.weather_rows(latest, kind, as_of(latest)))
    return counts


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="foodflow.reference")
    parser.add_argument("command", choices=("fetch", "sample", "load"))
    command = parser.parse_args(argv).command
    landing, now = Path(os.environ["LANDING_DIR"]), datetime.now(UTC)
    if command == "fetch":
        print(fetch(landing, now))
    elif command == "sample":
        print(write_sample(latest_landed(landing, "osm", now.date()), seed_dir() / "restaurant_ids.csv"))
    else:
        print(load(os.environ["WH_LOADER_DSN"], landing, now.date(), int(os.environ["SIM_SEED"])))
