from datetime import UTC, datetime
from pathlib import Path

import pytest

from dqkit import CheckOutcome, DQFailed, Report, gate, run

START = datetime(2026, 12, 12, 18, tzinfo=UTC)
END = datetime(2026, 12, 12, 19, tzinfo=UTC)
REPO_CHECKS = Path(__file__).resolve().parents[2] / "dq" / "checks"


class FakeCursor:
    def __init__(self, rows_by_sql, seen):
        self.rows_by_sql, self.seen, self.sql = rows_by_sql, seen, None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params):
        self.sql = sql
        self.seen.append((sql, params))

    def fetchall(self):
        return self.rows_by_sql.get(self.sql, [])


class FakeConn:
    def __init__(self, rows_by_sql=None):
        self.rows_by_sql, self.seen = rows_by_sql or {}, []

    def cursor(self, row_factory=None):
        return FakeCursor(self.rows_by_sql, self.seen)


def write_checks(root, pipeline, registry, files):
    folder = root / pipeline
    folder.mkdir(parents=True)
    (folder / "checks.yaml").write_text(registry)
    for name, text in files.items():
        (folder / name).write_text(text)


def test_discovery_via_env_runs_sql_and_python_checks(tmp_path, monkeypatch):
    sql = "select 'a' as rule_id, '1' as key"
    write_checks(
        tmp_path,
        "p",
        "- {name: one, file: one.sql, severity: block, max_rows: 0}\n"
        "- {name: two, file: two.py, severity: warn, max_rows: 5}\n",
        {"one.sql": sql, "two.py": "def check(conn, interval_start, interval_end):\n    return [{'k': 1}, {'k': 2}]\n"},
    )
    monkeypatch.setenv("DQ_CHECKS_DIR", str(tmp_path))
    conn = FakeConn({sql: [{"rule_id": "a", "key": "1"}]})
    report = run("p", conn, START, END)
    assert [(o.name, o.severity, o.violations) for o in report.outcomes] == [("one", "block", 1), ("two", "warn", 2)]
    assert report.interval_start == START
    assert conn.seen == [(sql, {"interval_start": START, "interval_end": END})]


def test_unknown_pipeline_is_an_error(tmp_path):
    with pytest.raises(FileNotFoundError):
        run("missing", FakeConn(), START, END, checks_dir=tmp_path)


@pytest.mark.parametrize("registry", ["[]\n", ""])
def test_empty_registry_fails_closed(tmp_path, registry):
    write_checks(tmp_path, "p", registry, {})
    with pytest.raises(ValueError):
        run("p", FakeConn(), START, END, checks_dir=tmp_path)


def test_bad_severity_is_rejected(tmp_path):
    write_checks(tmp_path, "p", "- {name: one, file: one.sql, severity: fatal, max_rows: 0}\n", {"one.sql": "select 1"})
    with pytest.raises(ValueError):
        run("p", FakeConn(), START, END, checks_dir=tmp_path)


def outcome(severity, violations, max_rows=0):
    return CheckOutcome("c", severity, violations, [], max_rows)


@pytest.mark.parametrize(
    ("severity", "violations", "max_rows", "raises"),
    [
        ("block", 1, 0, True),
        ("block", 0, 0, False),
        ("block", 3, 3, False),
        ("block", 4, 3, True),
        ("warn", 9, 0, False),
    ],
)
def test_gate_blocks_only_block_checks_over_max_rows(severity, violations, max_rows, raises):
    report = Report("p", START, (outcome(severity, violations, max_rows),))
    if raises:
        with pytest.raises(DQFailed):
            gate(report)
    else:
        gate(report)


def test_empty_interval_is_a_registered_block_check_and_gates():
    sql = (REPO_CHECKS / "orders_hourly" / "empty_interval.sql").read_text()
    conn = FakeConn({sql: [{"rule_id": "empty_interval", "key": "2026-12-12T18:00:00Z"}]})
    report = run("orders_hourly", conn, START, END, checks_dir=REPO_CHECKS)
    empty = next(o for o in report.outcomes if o.name == "empty_interval")
    assert (empty.severity, empty.violations) == ("block", 1)
    with pytest.raises(DQFailed):
        gate(report)
