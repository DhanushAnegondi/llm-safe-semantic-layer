import json
import os
import sys
from collections import Counter
from dataclasses import asdict, dataclass
from itertools import islice
from pathlib import Path


@dataclass(frozen=True)
class ReconcileReport:
    published: int
    landed_lines: int
    landed_distinct: int
    missing: int
    extra: int
    duplicates_landed: int


def reconcile(sim_dir: Path, landing_dir: Path) -> ReconcileReport:
    cursor_path = sim_dir / "cursor.json"
    cursor: dict[str, int] = json.loads(cursor_path.read_text()) if cursor_path.exists() else {}
    published = set()
    for name, confirmed in cursor.items():
        with (sim_dir / "schedule" / name).open("rb") as f:
            published.update(json.loads(line)["event_id"] for line in islice(f, confirmed))
    landed: Counter[str] = Counter()
    for path in (landing_dir / "events").glob("arrival_date=*/arrival_hour=*/part-*.jsonl*"):
        with path.open("rb") as f:
            landed.update(json.loads(line)["event_id"] for line in f if line.endswith(b"\n"))
    return ReconcileReport(
        published=len(published), landed_lines=landed.total(), landed_distinct=len(landed),
        missing=len(published - landed.keys()), extra=len(landed.keys() - published),
        duplicates_landed=landed.total() - len(landed))


def main() -> int:
    report = reconcile(Path(os.environ.get("SIM_DIR", "data/sim")), Path(os.environ.get("LANDING_DIR", "data/landing")))
    print(json.dumps(asdict(report)))
    return 1 if report.missing else 0


if __name__ == "__main__":
    sys.exit(main())
