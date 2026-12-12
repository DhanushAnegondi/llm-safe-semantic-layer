import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F
from pyspark.sql import types as T

PLACED_FIELDS = [
    "customer_id", "restaurant_id", "distance_m", "subtotal_cents", "delivery_fee_cents", "service_fee_cents",
    "small_order_fee_cents", "discount_cents", "tip_cents", "total_cents", "promo_code",
]
ZERO_IF_PLACED = {"delivery_fee_cents", "service_fee_cents", "small_order_fee_cents", "discount_cents", "tip_cents"}
TIMESTAMPS = {
    "placed_at": "order_placed", "accepted_at": "order_accepted", "courier_assigned_at": "courier_assigned",
    "picked_up_at": "order_picked_up", "delivered_at": "order_delivered", "cancelled_at": "order_cancelled",
    "rejected_at": "order_rejected",
}
ORDER_COLUMNS = [
    "order_id", "customer_id", "restaurant_id", "courier_id", "delivery_zone_id", "status", *TIMESTAMPS,
    "cancel_reason", "distance_m", "subtotal_cents", "delivery_fee_cents", "service_fee_cents",
    "small_order_fee_cents", "discount_cents", "tip_cents", "total_cents", "promo_code", "item_count", "last_seq",
    "last_arrival_hour",
]
ITEM_COLUMNS = ["order_id", "line_no", "menu_item_id", "restaurant_id", "delivery_zone_id", "quantity",
                "unit_price_cents", "placed_at"]
REFUND_COLUMNS = ["refund_id", "order_id", "delivery_zone_id", "menu_item_id", "reason", "amount_cents",
                  "refunded_at", "order_placed_at"]

S, INT, L = T.StringType(), T.IntegerType(), T.LongType()
PAYLOAD = T.StructType([
    T.StructField("customer_id", S), T.StructField("restaurant_id", L), T.StructField("distance_m", INT),
    T.StructField("items", T.ArrayType(T.StructType([
        T.StructField("line_no", INT), T.StructField("menu_item_id", S), T.StructField("quantity", INT),
        T.StructField("unit_price_cents", INT)]))),
    *[T.StructField(f, INT) for f in PLACED_FIELDS if f.endswith("_cents")],
    T.StructField("promo_code", S), T.StructField("reason", S), T.StructField("by", S),
    T.StructField("courier_id", S), T.StructField("refund_id", S), T.StructField("amount_cents", INT),
    T.StructField("menu_item_id", S), T.StructField("order_placed_at", S),
])
ENVELOPE = T.StructType([
    T.StructField("schema_version", INT), T.StructField("event_id", S), T.StructField("event_type", S),
    T.StructField("order_id", S), T.StructField("seq", INT), T.StructField("event_time", S),
    T.StructField("zone_id", INT), T.StructField("producer", S), T.StructField("payload", PAYLOAD),
])


@dataclass(frozen=True)
class FoldStats:
    lines: int
    parsed: int
    parse_failed: int
    duplicates: int
    payload_conflicts: int
    seq_conflicts: int
    orders: int
    items: int
    refunds: int


def closed_files(landing_dir: Path, arrival_hour: datetime) -> list[Path] | None:
    hour_dir = landing_dir / "events" / f"arrival_date={arrival_hour:%Y-%m-%d}" / f"arrival_hour={arrival_hour:%H}"
    marker = hour_dir / "_CLOSED"
    if not marker.exists():
        return None
    files = []
    for entry in json.loads(marker.read_text())["files"]:
        path = hour_dir / entry["name"]
        body = path.read_bytes()
        if len(body) != entry["bytes"] or hashlib.sha256(body).hexdigest() != entry["sha256"]:
            raise ValueError(f"{path} does not match its _CLOSED sha256 and size")
        files.append(path)
    return files


def first_of(event_type: str, value) -> F.Column:
    return F.min(F.when(F.col("event_type") == event_type, value))


def arrival_hour_of(files: list[Path]) -> datetime:
    if not files:
        return datetime(1970, 1, 1)
    date_dir, hour_dir = files[0].parent.parent.name, files[0].parent.name
    return datetime.strptime(f"{date_dir.split('=')[1]}T{hour_dir.split('=')[1]}", "%Y-%m-%dT%H")


def fold_orders(events: DataFrame, arrival_hour: datetime) -> DataFrame:
    has_placed = F.max(F.col("event_type") == "order_placed")
    placed = {
        f: (F.when(has_placed, F.coalesce(first_of("order_placed", F.col(f"payload.{f}")), F.lit(0)))
            if f in ZERO_IF_PLACED else first_of("order_placed", F.col(f"payload.{f}"))).alias(f)
        for f in PLACED_FIELDS
    }
    stamps = {c: first_of(t, F.col("event_time")).alias(c) for c, t in TIMESTAMPS.items()}
    return events.groupBy("order_id").agg(
        F.min("zone_id").alias("delivery_zone_id"),
        F.max_by(F.regexp_replace("event_type", "^order_", ""), "seq").alias("status"),
        F.max("seq").alias("last_seq"),
        first_of("courier_assigned", F.col("payload.courier_id")).alias("courier_id"),
        F.coalesce(first_of("order_cancelled", F.col("payload.reason")),
                   first_of("order_rejected", F.col("payload.reason"))).alias("cancel_reason"),
        first_of("order_placed", F.size("payload.items")).alias("item_count"),
        *placed.values(), *stamps.values(),
    ).withColumn("last_arrival_hour", F.lit(f"{arrival_hour:%Y-%m-%dT%H}:00:00Z")).select(*ORDER_COLUMNS)


def fold_items(events: DataFrame) -> DataFrame:
    return (
        events.filter(F.col("event_type") == "order_placed")
        .select("order_id", F.col("zone_id").alias("delivery_zone_id"), F.col("event_time").alias("placed_at"),
                F.col("payload.restaurant_id").alias("restaurant_id"), F.explode("payload.items").alias("item"))
        .select("order_id", "item.line_no", "item.menu_item_id", "restaurant_id", "delivery_zone_id",
                "item.quantity", "item.unit_price_cents", "placed_at")
    )


def refund_events(events: DataFrame) -> DataFrame:
    return events.filter(F.col("event_type") == "order_refunded").select(
        F.col("payload.refund_id").alias("refund_id"), "order_id", F.col("zone_id").alias("delivery_zone_id"),
        F.col("payload.menu_item_id").alias("menu_item_id"), F.col("payload.reason").alias("reason"),
        F.col("payload.amount_cents").alias("amount_cents"), F.col("event_time").alias("refunded_at"),
        F.col("payload.order_placed_at").alias("order_placed_at"), "event_id",
    )


def fold_refunds(refund_rows: DataFrame) -> DataFrame:
    return (
        refund_rows.groupBy("refund_id")
        .agg(F.min_by(F.struct(*REFUND_COLUMNS[1:]), "event_id").alias("r"))
        .select("refund_id", "r.*")
    )


def write_csv(df: DataFrame, path: Path) -> None:
    df.coalesce(1).write.mode("overwrite").option("header", True).option("escape", '"').csv(str(path))


def fold_hour(spark: SparkSession, files: list[Path], out_dir: Path) -> FoldStats:
    if files:
        lines = spark.read.text([str(p) for p in files])
    else:
        lines = spark.createDataFrame([], T.StructType([T.StructField("value", S)]))
    parsed = lines.select(F.from_json("value", ENVELOPE).alias("e")).select("e.*")
    good = parsed.filter(
        F.col("event_id").isNotNull() & F.col("order_id").isNotNull() & F.col("seq").isNotNull()
        & F.col("event_type").isNotNull() & F.col("event_time").isNotNull()
    ).withColumn("payload_json", F.to_json("payload"))
    grouped = good.groupBy("event_id").agg(
        F.min_by(F.struct(*good.columns), "payload_json").alias("r"),
        F.count("*").alias("n"), F.countDistinct("payload_json").alias("payloads"),
    )
    events = grouped.select("r.*").drop("payload_json")
    counts = lines.agg(F.count("*").alias("lines")).join(
        grouped.agg(
            F.coalesce(F.sum("n"), F.lit(0)).alias("parsed"),
            F.coalesce(F.sum(F.col("n") - 1), F.lit(0)).alias("duplicates"),
            F.count(F.when(F.col("payloads") > 1, 1)).alias("payload_conflicts"),
        )
    ).first()
    seq_conflicts = (
        events.groupBy("order_id", "seq").agg(F.count("*").alias("n")).filter("n > 1").count()
    )
    refund_rows = refund_events(events)
    refund_conflicts = refund_rows.groupBy("refund_id").agg(F.count("*").alias("n")).filter("n > 1").count()
    orders = fold_orders(events, arrival_hour_of(files))
    items, refunds = fold_items(events), fold_refunds(refund_rows)
    stats = FoldStats(
        lines=counts["lines"], parsed=counts["parsed"], parse_failed=counts["lines"] - counts["parsed"],
        duplicates=counts["duplicates"], payload_conflicts=counts["payload_conflicts"] + refund_conflicts,
        seq_conflicts=seq_conflicts,
        orders=orders.count(), items=items.count(), refunds=refunds.count(),
    )
    for name, df in (("orders", orders), ("items", items), ("refunds", refunds)):
        write_csv(df, out_dir / name)
    return stats
