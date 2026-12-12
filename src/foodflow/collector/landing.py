import hashlib
import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import BinaryIO

HOUR = timedelta(hours=1)


def floor_hour(t: datetime) -> datetime:
    return t.astimezone(UTC).replace(minute=0, second=0, microsecond=0)


def hour_dir(events: Path, hour: datetime) -> Path:
    return events / f"arrival_date={hour:%Y-%m-%d}" / f"arrival_hour={hour:%H}"


def fsync_dir(d: Path) -> None:
    fd = os.open(d, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def seal(path: Path) -> None:
    path.replace(path.with_suffix(""))
    fsync_dir(path.parent)


def file_entry(path: Path) -> dict[str, object]:
    digest, lines, size = hashlib.sha256(), 0, 0
    with path.open("rb") as f:
        while chunk := f.read(1 << 20):
            digest.update(chunk)
            lines += chunk.count(b"\n")
            size += len(chunk)
    return {"name": path.name, "lines": lines, "bytes": size, "sha256": digest.hexdigest()}


def write_closed(d: Path, hour: datetime, collector_id: str) -> None:
    doc = {"arrival_hour": f"{hour:%Y-%m-%dT%H:00:00Z}", "collector_id": collector_id,
           "files": [file_entry(p) for p in sorted(d.glob("*.jsonl"))]}
    tmp = d / "_CLOSED.tmp"
    with tmp.open("w") as f:
        json.dump(doc, f)
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(d / "_CLOSED")
    fsync_dir(d)


def close_elapsed(events: Path, collector_id: str, before: datetime) -> list[datetime]:
    dirs = sorted(events.glob("arrival_date=*/arrival_hour=*"))
    if not dirs:
        return []
    first = dirs[0]
    hour = datetime.fromisoformat(f"{first.parent.name.removeprefix('arrival_date=')}T{first.name[-2:]}:00+00:00")
    closed = []
    while hour < before:
        d = hour_dir(events, hour)
        if not (d / "_CLOSED").exists():
            d.mkdir(parents=True, exist_ok=True)
            write_closed(d, hour, collector_id)
            closed.append(hour)
        hour += HOUR
    return closed


def last_newline_end(f: BinaryIO) -> int:
    pos = f.seek(0, os.SEEK_END)
    while pos > 0:
        step = min(1 << 16, pos)
        f.seek(pos - step)
        i = f.read(step).rfind(b"\n")
        if i >= 0:
            return pos - step + i + 1
        pos -= step
    return 0


class HourWriter:
    def __init__(self, landing_dir: Path, collector_id: str) -> None:
        self.events = landing_dir / "events"
        self.collector_id = collector_id
        self.hour: datetime | None = None
        self.path: Path | None = None
        self.file: BinaryIO | None = None

    def write_batch(self, bodies: list[bytes], arrival: datetime) -> None:
        hour = floor_hour(arrival)
        if self.hour is not None and hour > self.hour:
            self.close_hours_before(hour)
        if self.file is None:
            d = hour_dir(self.events, hour)
            d.mkdir(parents=True, exist_ok=True)
            seg = len(list(d.glob(f"part-{self.collector_id}-*")))
            self.path = d / f"part-{self.collector_id}-{int(arrival.timestamp())}-{seg:05d}.jsonl.open"
            self.file = self.path.open("ab")
            fsync_dir(d)
            self.hour = hour
        self.file.write(b"".join(body + b"\n" for body in bodies))
        self.file.flush()
        os.fsync(self.file.fileno())

    def close_hours_before(self, hour: datetime) -> list[datetime]:
        if self.file is not None and self.path is not None and self.hour is not None and self.hour < hour:
            self.file.close()
            seal(self.path)
            self.file = self.path = self.hour = None
        return close_elapsed(self.events, self.collector_id, hour)


def recover(landing_dir: Path, collector_id: str, now: datetime) -> list[datetime]:
    events = landing_dir / "events"
    for path in sorted(events.glob(f"arrival_date=*/arrival_hour=*/part-{collector_id}-*.jsonl.open")):
        with path.open("r+b") as f:
            f.truncate(last_newline_end(f))
            os.fsync(f.fileno())
        seal(path)
    hour = floor_hour(now)
    hour_dir(events, hour).mkdir(parents=True, exist_ok=True)
    return close_elapsed(events, collector_id, hour)
