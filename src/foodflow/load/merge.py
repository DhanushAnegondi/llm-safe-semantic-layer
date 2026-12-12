from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb
from pyspark.sql import SparkSession

from foodflow.spark.fold import FoldStats, closed_files, fold_hour

SQL_DIR = Path(__file__).parent / "sql"
FACTS = ("fct_orders", "fct_order_items", "fct_refunds")
COPY_COLUMNS = {
    "in_orders": ("orders", "order_id, customer_id, restaurant_id, courier_id, delivery_zone_id, status, placed_at,"
                  " accepted_at, courier_assigned_at, picked_up_at, delivered_at, cancelled_at, rejected_at,"
                  " cancel_reason, distance_m, subtotal_cents, delivery_fee_cents, service_fee_cents,"
                  " small_order_fee_cents, discount_cents, tip_cents, total_cents, promo_code, item_count,"
                  " last_seq, last_arrival_hour"),
    "in_items": ("items", "order_id, line_no, menu_item_id, restaurant_id, delivery_zone_id, quantity,"
                 " unit_price_cents, placed_at"),
    "in_refunds": ("refunds", "refund_id, order_id, delivery_zone_id, menu_item_id, reason, amount_cents,"
                   " refunded_at, order_placed_at"),
}

def read_sql(name: str) -> str:
    return (SQL_DIR / f"{name}.sql").read_text()


class DQBlock(Exception):
    pass


class HourNotClosed(LookupError):
    pass


def block_reason(stats: FoldStats) -> str | None:
    if stats.parse_failed:
        return f"{stats.parse_failed} lines failed to parse"
    if stats.payload_conflicts or stats.seq_conflicts:
        return f"conflicts: {stats.payload_conflicts} payload, {stats.seq_conflicts} seq"
    if stats.lines != stats.parsed + stats.parse_failed:
        return "landed lines != parsed + failed"
    if stats.lines and not stats.orders:
        return "empty_interval: lines landed but no order rows"
    return None


def copy_csv(conn: psycopg.Connection, table: str, columns: str, files: list[Path]) -> None:
    statement = f"copy {table} ({columns}) from stdin (format csv, header true)"
    for path in files:
        with conn.cursor() as cur, cur.copy(statement) as copy, path.open("rb") as f:
            while chunk := f.read(1 << 16):
                copy.write(chunk)


def merge_hour(
    conn: psycopg.Connection,
    interval_start: datetime,
    interval_end: datetime,
    fold_dir: Path,
    stats: FoldStats,
    gate: Callable[[psycopg.Connection], None],
    schema: str = "core",
) -> dict[str, int]:
    if not schema.isidentifier():
        raise ValueError(f"bad schema {schema!r}")
    if reason := block_reason(stats):
        raise DQBlock(reason)
    if conn.info.transaction_status != psycopg.pq.TransactionStatus.IDLE:
        raise ValueError("merge_hour needs a connection with no open transaction")
    pipeline = "orders_hourly" if schema == "core" else "orders_hourly_rebuild"
    params = {"pipeline": pipeline, "start": interval_start, "end": interval_end}
    rows_in = {"landed_lines": stats.lines, "parsed": stats.parsed, "parse_failed": stats.parse_failed,
               "payload_conflicts": stats.payload_conflicts, "seq_conflicts": stats.seq_conflicts}
    with conn.transaction():
        conn.execute("select set_config('search_path', %s, true)", (f"{schema}, core",))
        conn.execute(read_sql("merge_stage"))
        for table, (folder, columns) in COPY_COLUMNS.items():
            copy_csv(conn, table, columns, sorted((fold_dir / folder).glob("part-*.csv")))
        orphans = conn.execute(read_sql("merge_zone_orphans")).fetchone()
        for fact, missing in zip(("orders", "items", "refunds"), orphans, strict=True):
            if missing:
                raise DQBlock(f"{fact}: {missing} staged rows have no dim_zone row, merge would drop them")
        conn.execute(read_sql("batch_order_ids"))
        conn.execute(read_sql("batch_log_running"), {**params, "rows_in": Jsonb(rows_in), "now": datetime.now(UTC)})
        changed = {}
        for key, fact in zip(("orders", "items", "refunds"), FACTS, strict=True):
            changed[key] = conn.execute(read_sql(f"merge_{fact}")).rowcount
        gate(conn)
        conn.execute(read_sql("batch_log_finish"), {**params, "changed": Jsonb(changed), "now": datetime.now(UTC)})
    return changed


def run_hour(
    conn: psycopg.Connection,
    spark: SparkSession,
    landing_dir: Path,
    staging_dir: Path,
    hour: datetime,
    gate: Callable[[psycopg.Connection], None],
    schema: str = "core",
) -> dict[str, int]:
    files = closed_files(landing_dir, hour)
    if files is None:
        raise HourNotClosed(f"no _CLOSED for {hour:%Y-%m-%dT%H}")
    root = "fold" if schema == "core" else f"rebuild_{schema}"
    out_dir = staging_dir / root / f"arrival_hour={hour:%Y-%m-%dT%H}"
    stats = fold_hour(spark, files, out_dir)
    return merge_hour(conn, hour, hour + timedelta(hours=1), out_dir, stats, gate, schema)


def rebuild(
    conn: psycopg.Connection, spark: SparkSession, landing_dir: Path, staging_dir: Path, schema: str = "core_rebuild"
) -> dict[str, int]:
    if not schema.isidentifier() or schema == "core":
        raise ValueError(f"bad rebuild schema {schema!r}")
    target = sql.Identifier(schema)
    conn.execute(sql.SQL("drop schema if exists {} cascade").format(target))
    conn.execute(sql.SQL("create schema {}").format(target))
    for fact in FACTS:
        conn.execute(sql.SQL("create table {}.{} (like core.{} including all)").format(
            target, sql.Identifier(fact), sql.Identifier(fact)))
    totals = {"orders": 0, "items": 0, "refunds": 0}
    for marker in sorted((landing_dir / "events").glob("arrival_date=*/arrival_hour=*/_CLOSED")):
        hour = datetime.strptime(
            f"{marker.parent.parent.name.split('=')[1]}T{marker.parent.name.split('=')[1]}", "%Y-%m-%dT%H"
        ).replace(tzinfo=UTC)
        for key, rows in run_hour(conn, spark, landing_dir, staging_dir, hour, lambda c: None, schema).items():
            totals[key] += rows
    return totals
