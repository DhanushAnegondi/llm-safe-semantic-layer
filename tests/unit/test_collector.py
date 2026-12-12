import hashlib
import json
from datetime import UTC, datetime

import pytest

from foodflow.collector.consumer import run
from foodflow.collector.landing import HourWriter, recover

H10 = datetime(2026, 12, 12, 10, tzinfo=UTC)


def at(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, 12, hour, minute, tzinfo=UTC)


def hour_dir(landing, hour: int):
    return landing / "events" / "arrival_date=2026-12-12" / f"arrival_hour={hour:02d}"


def closed(landing, hour: int) -> dict:
    return json.loads((hour_dir(landing, hour) / "_CLOSED").read_text())


def test_batch_lands_as_body_lines_in_open_segment(tmp_path):
    writer = HourWriter(tmp_path, "c1")
    writer.write_batch([b'{"a":1}', b'{"b":2}'], at(10, 5))
    writer.write_batch([b'{"c":3}'], at(10, 6))
    [segment] = hour_dir(tmp_path, 10).iterdir()
    assert segment.name.startswith("part-c1-") and segment.name.endswith(".jsonl.open")
    assert segment.read_bytes() == b'{"a":1}\n{"b":2}\n{"c":3}\n'


def test_rotation_closes_previous_hours_including_empty_ones(tmp_path):
    writer = HourWriter(tmp_path, "c1")
    writer.write_batch([b'{"a":1}', b'{"b":2}'], at(10, 59))
    writer.write_batch([b'{"c":3}'], at(13, 1))
    data = b'{"a":1}\n{"b":2}\n'
    ten = closed(tmp_path, 10)
    assert ten["arrival_hour"] == "2026-12-12T10:00:00Z" and ten["collector_id"] == "c1"
    [entry] = ten["files"]
    assert entry["name"].endswith(".jsonl") and (hour_dir(tmp_path, 10) / entry["name"]).read_bytes() == data
    assert (entry["lines"], entry["bytes"], entry["sha256"]) == (2, 16, hashlib.sha256(data).hexdigest())
    assert closed(tmp_path, 11)["files"] == [] and closed(tmp_path, 12)["files"] == []
    assert not (hour_dir(tmp_path, 13) / "_CLOSED").exists()


def test_close_hours_before_with_no_traffic(tmp_path):
    writer = HourWriter(tmp_path, "c1")
    writer.write_batch([b'{"a":1}'], at(10, 30))
    assert writer.close_hours_before(at(12)) == [at(10), at(11)]
    assert closed(tmp_path, 11)["files"] == []
    assert writer.close_hours_before(at(12)) == []


def test_recover_truncates_torn_line_and_closes_past_hours(tmp_path):
    writer = HourWriter(tmp_path, "c1")
    writer.write_batch([b'{"a":1}', b'{"b":2}'], at(10, 30))
    [segment] = hour_dir(tmp_path, 10).iterdir()
    with segment.open("ab") as f:
        f.write(b'{"c":')
    assert recover(tmp_path, "c1", at(12, 15)) == [at(10), at(11)]
    [sealed] = [p for p in hour_dir(tmp_path, 10).iterdir() if p.name != "_CLOSED"]
    assert sealed.name == segment.name.removesuffix(".open")
    assert sealed.read_bytes() == b'{"a":1}\n{"b":2}\n'
    assert closed(tmp_path, 10)["files"][0]["lines"] == 2
    assert hour_dir(tmp_path, 12).is_dir() and not (hour_dir(tmp_path, 12) / "_CLOSED").exists()
    assert recover(tmp_path, "c1", at(12, 20)) == []


def test_first_start_marks_its_hour_so_an_idle_hour_still_closes(tmp_path):
    assert recover(tmp_path, "c1", at(10, 30)) == []
    assert HourWriter(tmp_path, "c1").close_hours_before(at(11)) == [at(10)]
    assert closed(tmp_path, 10)["files"] == []


def test_restart_in_same_second_never_overwrites_a_segment(tmp_path):
    HourWriter(tmp_path, "c1").write_batch([b'{"a":1}'], at(10, 30))
    recover(tmp_path, "c1", at(10, 30))
    HourWriter(tmp_path, "c1").write_batch([b'{"b":2}'], at(10, 30))
    recover(tmp_path, "c1", at(11, 0))
    assert sorted(f["lines"] for f in closed(tmp_path, 10)["files"]) == [1, 1]


def test_tripped_breaker_refuses_to_start_before_touching_landing_or_broker(tmp_path, caplog):
    (tmp_path / "BREAKER_TRIPPED").write_text("tripped")
    with pytest.raises(SystemExit) as stop:
        run("amqp://guest:guest@127.0.0.1:1/%2F", tmp_path)
    assert stop.value.code == 65
    assert not (tmp_path / "events").exists()
    assert "BREAKER_TRIPPED" in caplog.text and "dlq-replay" in caplog.text
