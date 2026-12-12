import csv
import os
import shutil
import uuid
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pyspark.sql import SparkSession

from foodflow.spark.fold import FoldStats, closed_files, fold_hour

LANDING = Path(__file__).resolve().parents[1] / "fixtures" / "landing"
H17 = datetime(2026, 12, 12, 17, tzinfo=UTC)
H18 = datetime(2026, 12, 12, 18, tzinfo=UTC)
H19 = datetime(2026, 12, 12, 19, tzinfo=UTC)
REFUND_HOUR = datetime(2026, 12, 18, 9, tzinfo=UTC)
CONFLICT_HOUR = datetime(2026, 12, 19, 0, tzinfo=UTC)
ORDER_A = "aaaaaaaa-aaaa-5aaa-8aaa-aaaaaaaaaaaa"
ORDER_B = "bbbbbbbb-bbbb-5bbb-8bbb-bbbbbbbbbbbb"
ORDER_C = "cccccccc-cccc-5ccc-8ccc-cccccccccccc"


def require_env(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        pytest.fail(f"{name} is not set; see the M1.5 handoff for the throwaway containers")
    return value


@pytest.fixture(scope="module")
def spark():
    session = SparkSession.builder.remote(require_env("SPARK_REMOTE")).getOrCreate()
    yield session
    session.stop()


@pytest.fixture
def out_dir():
    return Path(require_env("M15_STAGING")) / f"fold-{uuid.uuid4().hex[:8]}"


def fold(spark, out_dir, hour, root=LANDING):
    files = closed_files(root, hour)
    return fold_hour(spark, files, out_dir)


def read(out_dir, name):
    rows = []
    for part in sorted((out_dir / name).glob("part-*.csv")):
        with part.open(newline="") as f:
            rows.extend(csv.DictReader(f))
    return rows


def raw(out_dir, name):
    return "".join(p.read_text() for p in sorted((out_dir / name).glob("part-*.csv")))


def test_closed_files_lists_the_manifest_and_none_when_open():
    base = LANDING / "events" / "arrival_date=2026-12-12" / "arrival_hour=17"
    assert closed_files(LANDING, H17) == [
        base / "part-c1-1765558800-00000.jsonl", base / "part-c1-1765558800-00001.jsonl"]
    assert closed_files(LANDING, datetime(2026, 12, 12, 20, tzinfo=UTC)) is None


def test_closed_files_rejects_a_changed_file(tmp_path):
    shutil.copytree(LANDING / "events", tmp_path / "events")
    part = tmp_path / "events" / "arrival_date=2026-12-12" / "arrival_hour=19" / "part-c1-1765566000-00000.jsonl"
    part.write_text(part.read_text() + "\n")
    with pytest.raises(ValueError, match="sha256"):
        closed_files(tmp_path, H19)


def test_first_slice_placed_delivered_and_a_duplicate_delivered_fold_to_one_order(spark, out_dir):
    stats = fold(spark, out_dir, H17)

    assert stats == FoldStats(lines=3, parsed=3, parse_failed=0, duplicates=1, payload_conflicts=0,
                              seq_conflicts=0, orders=1, items=2, refunds=0)
    [order] = read(out_dir, "orders")
    assert order["order_id"] == ORDER_A
    assert order["status"] == "delivered"
    assert order["last_seq"] == "2"
    assert order["total_cents"] == "3200"
    assert order["item_count"] == "2"
    assert order["placed_at"] == "2026-12-12T17:03:11.482Z"
    assert order["delivered_at"] == "2026-12-12T17:41:00.000Z"
    assert order["accepted_at"] == ""
    assert order["delivery_zone_id"] == "17"
    assert order["last_arrival_hour"] == "2026-12-12T17:00:00Z"
    items = sorted(read(out_dir, "items"), key=lambda r: int(r["line_no"]))
    lines = [(r["line_no"], r["quantity"], r["unit_price_cents"]) for r in items]
    assert lines == [("1", "2", "1000"), ("2", "1", "550")]
    assert {r["placed_at"] for r in items} == {"2026-12-12T17:03:11.482Z"}


def test_delivered_without_its_placed_event_still_makes_an_order_row(spark, out_dir):
    stats = fold(spark, out_dir, H18)

    assert (stats.lines, stats.orders, stats.items, stats.refunds) == (3, 2, 1, 0)
    by_id = {r["order_id"]: r for r in read(out_dir, "orders")}
    assert by_id[ORDER_B]["status"] == "delivered"
    assert by_id[ORDER_B]["placed_at"] == ""
    assert by_id[ORDER_B]["total_cents"] == ""
    assert by_id[ORDER_B]["delivered_at"] == "2026-12-12T18:58:00.000Z"
    assert by_id[ORDER_C]["total_cents"] == "1400"


def test_late_refund_folds_to_a_refund_row_and_an_order_row_at_the_refund_seq(spark, out_dir):
    stats = fold(spark, out_dir, REFUND_HOUR)

    assert (stats.orders, stats.items, stats.refunds) == (1, 0, 1)
    [order] = read(out_dir, "orders")
    assert (order["order_id"], order["status"], order["last_seq"]) == (ORDER_C, "refunded", "3")
    [refund] = read(out_dir, "refunds")
    assert refund["amount_cents"] == "700"
    assert refund["refunded_at"] == "2026-12-18T08:50:00.000Z"
    assert refund["order_placed_at"] == "2026-12-12T18:20:00.000Z"
    assert refund["reason"] == "missing_item"


def test_csv_round_trip_keeps_quotes_commas_empty_string_and_null_apart(spark, out_dir):
    fold(spark, out_dir, H19)
    text = raw(out_dir, "orders")
    rows = {r["order_id"]: r for r in read(out_dir, "orders")}
    assert rows[ORDER_B]["promo_code"] == 'SAVE "5",x'
    assert '"SAVE ""5"",x"' in text
    [d_line] = [ln for ln in text.splitlines() if ln.startswith("dddddddd")]
    assert ',"",' in d_line

    other = out_dir.with_name(out_dir.name + "-c")
    fold(spark, other, H18)
    [c_line] = [ln for ln in raw(other, "orders").splitlines() if ln.startswith("cccccccc")]
    assert '""' not in c_line


def test_two_payloads_for_one_event_id_and_a_bad_line_are_counted_not_dropped(spark, out_dir):
    stats = fold(spark, out_dir, CONFLICT_HOUR, LANDING / "conflict")

    assert (stats.lines, stats.parsed, stats.parse_failed) == (3, 2, 1)
    assert (stats.duplicates, stats.payload_conflicts, stats.seq_conflicts) == (1, 1, 0)


def test_rerun_overwrites_the_staging_output(spark, out_dir):
    first = fold(spark, out_dir, H17)
    second = fold(spark, out_dir, H17)

    assert first == second
    assert len(read(out_dir, "orders")) == 1


def test_one_refund_id_on_two_events_keeps_the_lowest_event_id_and_counts_a_conflict(spark, out_dir):
    stats = fold(spark, out_dir, datetime(2026, 12, 19, 1, tzinfo=UTC), LANDING / "conflict")

    assert (stats.lines, stats.parsed, stats.duplicates, stats.payload_conflicts, stats.refunds) == (2, 2, 0, 1, 1)
    [refund] = read(out_dir, "refunds")
    assert refund["amount_cents"] == "700"
