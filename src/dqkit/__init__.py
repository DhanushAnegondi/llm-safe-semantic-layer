import importlib.util
import json
import os
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

import psycopg
import yaml
from psycopg.rows import dict_row

SAMPLE_ROWS = 5
SEVERITIES = ("block", "warn")
UPSERT_RESULT = (
    "insert into ops.dq_result "
    "(pipeline, check_name, interval_start, severity, violations, sample, status, checked_at) "
    "values (%s, %s, %s, %s, %s, %s::jsonb, %s, %s) "
    "on conflict (pipeline, check_name, interval_start) do update "
    "set severity = excluded.severity, violations = excluded.violations, sample = excluded.sample, "
    "    status = excluded.status, checked_at = excluded.checked_at"
)


@dataclass(frozen=True)
class CheckOutcome:
    name: str
    severity: Literal["block", "warn"]
    violations: int
    sample: list[dict]
    max_rows: int = 0

    @property
    def status(self) -> str:
        if self.violations <= self.max_rows:
            return "ok"
        return "fail" if self.severity == "block" else "warn"


@dataclass(frozen=True)
class Report:
    pipeline: str
    interval_start: datetime
    outcomes: tuple[CheckOutcome, ...]


class DQFailed(RuntimeError):
    def __init__(self, report: Report):
        failed = [o.name for o in report.outcomes if o.status == "fail"]
        super().__init__(f"{report.pipeline} {report.interval_start.isoformat()}: block checks failed: {failed}")
        self.report = report


def run(
    pipeline: str, conn, start: datetime, end: datetime, checks_dir: Path | None = None, results_dsn: str | None = None
) -> Report:
    folder = (checks_dir or Path(os.environ.get("DQ_CHECKS_DIR", "dq/checks"))) / pipeline
    registry = yaml.safe_load((folder / "checks.yaml").read_text())
    if not registry:
        raise ValueError(f"{pipeline}: checks.yaml lists no checks")
    outcomes = tuple(run_one(entry, folder, conn, start, end) for entry in registry)
    report = Report(pipeline, start, outcomes)
    if results_dsn:
        record(report, results_dsn)
    return report


def run_one(entry: dict, folder: Path, conn, start: datetime, end: datetime) -> CheckOutcome:
    severity = entry["severity"]
    if severity not in SEVERITIES:
        raise ValueError(f"check {entry['name']}: severity must be block or warn, got {severity!r}")
    path = folder / entry["file"]
    if path.suffix == ".py":
        rows = load_python_check(path)(conn, start, end)
    else:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(path.read_text(), {"interval_start": start, "interval_end": end})
            rows = cur.fetchall()
    return CheckOutcome(entry["name"], severity, len(rows), rows[:SAMPLE_ROWS], entry.get("max_rows", 0))


def load_python_check(path: Path):
    spec = importlib.util.spec_from_file_location(f"dq_check_{path.stem}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.check


def record(report: Report, dsn: str) -> None:
    now = datetime.now(UTC)
    with psycopg.connect(dsn, autocommit=True) as results:
        for o in report.outcomes:
            results.execute(
                UPSERT_RESULT,
                (
                    report.pipeline,
                    o.name,
                    report.interval_start,
                    o.severity,
                    o.violations,
                    json.dumps(o.sample, default=str),
                    o.status,
                    now,
                ),
            )


def gate(report: Report) -> None:
    if any(o.status == "fail" for o in report.outcomes):
        raise DQFailed(report)
