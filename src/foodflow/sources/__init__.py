import json
import os
import time
from datetime import date
from pathlib import Path

import httpx

HEADERS = {"User-Agent": "foodflow-ai02/0.1 (reference data demo)"}
TIMEOUT = 90.0
RETRY_WAIT = 2.0


class SourceDown(RuntimeError): ...


def request(client: httpx.Client, method: str, url: str, key: str, **kwargs) -> bytes:
    last: Exception | None = None
    for attempt in range(2):
        if attempt:
            time.sleep(RETRY_WAIT)
        try:
            response = client.request(method, url, headers=HEADERS, timeout=TIMEOUT, **kwargs)
            response.raise_for_status()
            json.loads(response.content)[key]
            return response.content
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            last = exc
    raise SourceDown(f"{url}: {type(last).__name__}") from last


def land(path: Path, body: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{os.getpid()}.tmp")
    tmp.write_bytes(body)
    tmp.replace(path)
    return path


def reference_path(landing_dir: Path, source: str, fetch_date: date) -> Path:
    return landing_dir / "reference" / source / f"fetch_date={fetch_date.isoformat()}" / "response.json"


def latest_landed(landing_dir: Path, source: str, on_or_before: date) -> Path:
    found = sorted(
        p
        for p in (landing_dir / "reference" / source).glob("fetch_date=*/response.json")
        if date.fromisoformat(p.parent.name.removeprefix("fetch_date=")) <= on_or_before
    )
    if not found:
        raise SourceDown(f"no landed {source} snapshot on or before {on_or_before}")
    return found[-1]
