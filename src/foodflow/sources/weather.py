import argparse
import json
import os
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path

import httpx
import psycopg

from foodflow.sources import land, request
from foodflow.world import WeatherRow

SF = {
    "latitude": "37.7749",
    "longitude": "-122.4194",
    "hourly": "temperature_2m,precipitation,weather_code",
    "timezone": "GMT",
}
SOURCE_RANK = {"forecast": 1, "archive": 2}
RAIN_MM = Decimal("0.1")
LABELS = {
    0: "clear",
    1: "mainly clear",
    2: "partly cloudy",
    3: "overcast",
    45: "fog",
    48: "rime fog",
    51: "light drizzle",
    53: "drizzle",
    55: "dense drizzle",
    56: "freezing drizzle",
    57: "dense freezing drizzle",
    61: "light rain",
    63: "rain",
    65: "heavy rain",
    66: "freezing rain",
    67: "heavy freezing rain",
    71: "light snow",
    73: "snow",
    75: "heavy snow",
    77: "snow grains",
    80: "light showers",
    81: "showers",
    82: "violent showers",
    85: "snow showers",
    86: "heavy snow showers",
    95: "thunderstorm",
    96: "thunderstorm with hail",
    99: "heavy thunderstorm with hail",
}


def is_rainy(precipitation_mm: Decimal | None) -> bool | None:
    return None if precipitation_mm is None else precipitation_mm >= RAIN_MM


def fetch_forecast(landing_dir: Path, fetch_hour: datetime, client: httpx.Client) -> Path:
    path = landing_dir / "weather" / "forecast" / f"fetch_hour={fetch_hour:%Y-%m-%dT%H}" / "response.json"
    if path.exists():
        return path
    params = SF | {"past_days": "2", "forecast_days": "1"}
    return land(path, request(client, "GET", "https://api.open-meteo.com/v1/forecast", "hourly", params=params))


def fetch_archive(landing_dir: Path, start: date, end: date, client: httpx.Client) -> Path:
    path = landing_dir / "weather" / "archive" / f"window={start.isoformat()}_{end.isoformat()}" / "response.json"
    if path.exists():
        return path
    params = SF | {"start_date": start.isoformat(), "end_date": end.isoformat()}
    return land(path, request(client, "GET", "https://archive-api.open-meteo.com/v1/archive", "hourly", params=params))


def archive_rows(landing_dir: Path, today: date, days: int, client: httpx.Client) -> list[WeatherRow]:
    path = fetch_archive(landing_dir, today - timedelta(days=days), today - timedelta(days=1), client)
    return weather_rows(path, "archive", datetime.combine(today, time(), UTC))


def weather_rows(response_path: Path, source: str, as_of_hour: datetime) -> list[WeatherRow]:
    hourly = json.loads(response_path.read_bytes(), parse_float=Decimal)["hourly"]
    return [
        WeatherRow(datetime.fromisoformat(t).replace(tzinfo=UTC), temp, rain, code, source, as_of_hour)
        for t, temp, rain, code in zip(
            hourly["time"], hourly["temperature_2m"], hourly["precipitation"], hourly["weather_code"], strict=True
        )
    ]


def upsert_weather(conn: psycopg.Connection, rows: list[WeatherRow]) -> int:
    params = [
        (
            r.hour_utc,
            r.hour_utc,
            r.temperature_c,
            r.precipitation_mm,
            r.weather_code,
            LABELS.get(r.weather_code),
            is_rainy(r.precipitation_mm),
            r.source,
            SOURCE_RANK[r.source],
            r.as_of_hour,
        )
        for r in rows
    ]
    with conn.cursor() as cur:
        cur.executemany(
            "insert into core.fct_weather_hourly as t"
            " (hour_utc, hour_local, temperature_c, precipitation_mm, weather_code, weather_label,"
            " is_rainy, source, source_rank, as_of_hour)"
            " values (%s, (%s at time zone 'America/Los_Angeles'), %s, %s, %s, %s, %s, %s, %s, %s)"
            " on conflict (hour_utc) do update set"
            " temperature_c = excluded.temperature_c, precipitation_mm = excluded.precipitation_mm,"
            " weather_code = excluded.weather_code, weather_label = excluded.weather_label,"
            " is_rainy = excluded.is_rainy, source = excluded.source,"
            " source_rank = excluded.source_rank, as_of_hour = excluded.as_of_hour"
            " where (excluded.source_rank, excluded.as_of_hour) > (t.source_rank, t.as_of_hour)",
            params,
        )
        return cur.rowcount


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="foodflow.sources.weather")
    parser.add_argument("command", choices=("archive",))
    parser.add_argument("--days", type=int, default=30)
    days = parser.parse_args(argv).days
    with httpx.Client() as client:
        rows = archive_rows(Path(os.environ["LANDING_DIR"]), datetime.now(UTC).date(), days, client)
    with psycopg.connect(os.environ["WH_LOADER_DSN"]) as conn:
        print({"read": len(rows), "written": upsert_weather(conn, rows)})


if __name__ == "__main__":
    main()
