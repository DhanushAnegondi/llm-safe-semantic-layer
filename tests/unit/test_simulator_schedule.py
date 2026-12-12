from datetime import UTC, date, datetime, timedelta

from foodflow.events import Event
from foodflow.simulator.model import ScheduledEvent
from foodflow.simulator.schedule import due_events, ensure_schedule

T0 = datetime(2026, 12, 7, 20, tzinfo=UTC)


def scheduled(n: int) -> list[ScheduledEvent]:
    return [
        ScheduledEvent(T0 + timedelta(minutes=i), Event(
            1, f"0000000{i}-0000-5000-8000-000000000000", "order_accepted",
            "10000000-0000-5000-8000-000000000000", i + 2, T0 + timedelta(minutes=i), 3, "simulator/1", {}))
        for i in range(n)
    ]


def test_schedule_created_once_and_byte_identical(tmp_path):
    calls = []
    first = ensure_schedule(tmp_path / "a", date(2026, 12, 7), lambda: calls.append(1) or scheduled(3))
    again = ensure_schedule(tmp_path / "a", date(2026, 12, 7), lambda: calls.append(1) or scheduled(1))
    other = ensure_schedule(tmp_path / "b", date(2026, 12, 7), lambda: scheduled(3))
    assert calls == [1]
    assert first == again and first.name == "sim_date=2026-12-07.jsonl"
    assert first.read_bytes() == other.read_bytes()
    assert first.read_bytes().count(b"\n") == 3
    assert list(first.parent.iterdir()) == [first]


def test_due_events_respect_cursor_and_clock(tmp_path):
    ensure_schedule(tmp_path, date(2026, 12, 7), lambda: scheduled(5))
    due = list(due_events(tmp_path, {"sim_date=2026-12-07.jsonl": 1}, T0 + timedelta(minutes=3)))
    assert [(name, n) for name, n, _ in due] == [("sim_date=2026-12-07.jsonl", 2), ("sim_date=2026-12-07.jsonl", 3),
                                                 ("sim_date=2026-12-07.jsonl", 4)]
    assert [e.seq for _, _, e in due] == [3, 4, 5]
