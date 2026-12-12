import json

from foodflow.reconcile import ReconcileReport, reconcile


def ev(i: int) -> str:
    return f"0000000{i}-0000-5000-8000-000000000000"


def test_reconcile_counts_missing_extra_and_duplicates(tmp_path):
    sim, landing = tmp_path / "sim", tmp_path / "landing"
    (sim / "schedule").mkdir(parents=True)
    (sim / "schedule" / "sim_date=2026-12-07.jsonl").write_text(
        "".join(json.dumps({"event_id": ev(i), "emit_time": "x"}) + "\n" for i in (1, 2, 3)))
    (sim / "cursor.json").write_text(json.dumps({"sim_date=2026-12-07.jsonl": 2}))
    hour = landing / "events" / "arrival_date=2026-12-12" / "arrival_hour=10"
    hour.mkdir(parents=True)
    (hour / "part-c1-1-00000.jsonl").write_text(f'{{"event_id":"{ev(1)}"}}\n{{"event_id":"{ev(1)}"}}\n')
    (hour / "part-c1-2-00001.jsonl.open").write_text(f'{{"event_id":"{ev(3)}"}}\n{{"event_id":')
    assert reconcile(sim, landing) == ReconcileReport(
        published=2, landed_lines=3, landed_distinct=2, missing=1, extra=1, duplicates_landed=1)
