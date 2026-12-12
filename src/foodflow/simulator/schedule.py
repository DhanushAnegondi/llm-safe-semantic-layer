import json
import os
from collections.abc import Callable, Iterator, Mapping
from datetime import date, datetime
from pathlib import Path

from foodflow.events import Event, iso_ms, parse, to_dict
from foodflow.simulator.model import ScheduledEvent


def schedule_path(sim_dir: Path, sim_date: date) -> Path:
    return sim_dir / "schedule" / f"sim_date={sim_date.isoformat()}.jsonl"


def write_atomic(path: Path, data: bytes) -> None:
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(path)


def ensure_schedule(sim_dir: Path, sim_date: date, make: Callable[[], list[ScheduledEvent]]) -> Path:
    path = schedule_path(sim_dir, sim_date)
    if path.exists():
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = (json.dumps({**to_dict(s.event), "emit_time": iso_ms(s.emit_time)}, sort_keys=True,
                        separators=(",", ":")) + "\n" for s in make())
    write_atomic(path, "".join(lines).encode())
    return path


def due_events(sim_dir: Path, cursor: Mapping[str, int], now: datetime) -> Iterator[tuple[str, int, Event]]:
    for path in sorted((sim_dir / "schedule").glob("sim_date=*.jsonl")):
        done = cursor.get(path.name, 0)
        with path.open("rb") as f:
            for n, line in enumerate(f, 1):
                if n <= done:
                    continue
                raw = json.loads(line)
                if datetime.fromisoformat(raw.pop("emit_time")) > now:
                    break
                yield path.name, n, parse(json.dumps(raw).encode())
