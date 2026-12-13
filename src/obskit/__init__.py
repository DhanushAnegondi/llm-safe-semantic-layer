import json
import logging
import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Literal

import httpx
import pika
import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb

log = logging.getLogger("obskit")

WEBHOOK_TIMEOUT_SECONDS = 5
BROKER_TIMEOUT_SECONDS = 5
HOUR = timedelta(hours=1)


@dataclass(frozen=True)
class CheckResult:
    name: str
    status: Literal["ok", "warn", "fail"]
    observed: float | None
    threshold: float | None
    details: dict


def _table(name: str) -> sql.Identifier:
    return sql.Identifier(*name.split("."))


def freshness(conn, table: str, column: str, max_age: timedelta, as_of: datetime) -> CheckResult:
    query = sql.SQL("select max({col}) from {tbl}").format(col=sql.Identifier(column), tbl=_table(table))
    latest = conn.execute(query).fetchone()[0]
    limit = max_age.total_seconds() / 3600
    details = {"table": table, "column": column, "latest": latest.isoformat() if latest else None}
    if latest is None:
        return CheckResult("freshness", "fail", None, limit, details)
    lag = (as_of - latest).total_seconds() / 3600
    return CheckResult("freshness", "ok" if lag <= limit else "fail", lag, limit, details)


def snapshot_freshness(fetched: Mapping[str, date], max_age: timedelta, as_of: datetime) -> CheckResult:
    ages = {name: (as_of - datetime(day.year, day.month, day.day, tzinfo=UTC)).total_seconds() / 3600
            for name, day in fetched.items()}
    limit = max_age.total_seconds() / 3600
    stale = [name for name, age in ages.items() if age > limit]
    details = {"fetched": {name: day.isoformat() for name, day in fetched.items()}, "stale": stale}
    return CheckResult("freshness", "fail" if stale else "ok", max(ages.values()), limit, details)


def _hour_floor(moment: datetime) -> datetime:
    return moment.replace(minute=0, second=0, microsecond=0)


def volume(
    conn, table: str, time_column: str, start: datetime, end: datetime, min_rows_per_hour: int
) -> CheckResult:
    if end <= start or start != _hour_floor(start) or end != _hour_floor(end):
        raise ValueError(f"volume window must be hour-aligned with end after start, got {start} to {end}")
    col = sql.Identifier(time_column)
    query = sql.SQL(
        "select date_trunc('hour', {col}, 'UTC') as hour, count(*) as n from {tbl} "
        "where {col} >= %s and {col} < %s group by 1"
    ).format(col=col, tbl=_table(table))
    counts = dict(conn.execute(query, (start, end)).fetchall())
    hours = [start + i * HOUR for i in range(int((end - start).total_seconds() // HOUR.total_seconds()))]
    per_hour = [counts.get(h, 0) for h in hours]
    empty = [h.isoformat() for h, n in zip(hours, per_hour) if n == 0]
    low = [h.isoformat() for h, n in zip(hours, per_hour) if 0 < n < min_rows_per_hour]
    details = {"table": table, "empty_hours": empty, "low_hours": low}
    observed = min(per_hour, default=0)
    status = "ok" if observed >= min_rows_per_hour else "fail"
    return CheckResult("volume", status, observed, min_rows_per_hour, details)


def missing(
    conn, table: str, columns: Sequence[str], max_null_share: float, where: sql.Composable | None = None
) -> CheckResult:
    counts = sql.SQL(", ").join(
        sql.SQL("count(*) filter (where {c} is null)").format(c=sql.Identifier(c)) for c in columns
    )
    query = sql.SQL("select count(*), {counts} from {tbl}").format(counts=counts, tbl=_table(table))
    if where is not None:
        query = sql.SQL("{q} where {w}").format(q=query, w=where)
    total, *nulls = conn.execute(query).fetchone()
    shares = {c: n / total if total else 0.0 for c, n in zip(columns, nulls)}
    worst = max(shares.values(), default=0.0)
    status = "ok" if worst <= max_null_share else "fail"
    return CheckResult("missing", status, worst, max_null_share, {"table": table, "shares": shares})


def queue_depth(url: str, queue: str, max_ready: int) -> CheckResult:
    params = pika.URLParameters(url)
    params.socket_timeout = BROKER_TIMEOUT_SECONDS
    params.blocked_connection_timeout = BROKER_TIMEOUT_SECONDS
    params.connection_attempts = 1
    connection = pika.BlockingConnection(params)
    try:
        declared = connection.channel().queue_declare(queue=queue, passive=True).method
    finally:
        connection.close()
    status = "ok" if declared.message_count <= max_ready else "fail"
    return CheckResult("queue_depth", status, declared.message_count, max_ready,
                       {"queue": queue, "consumers": declared.consumer_count})


def emit(
    results: Sequence[CheckResult],
    *,
    source: str,
    interval_start: datetime,
    dsn: str | None = None,
    webhook_url: str | None = None,
    raised_at: datetime | None = None,
) -> int:
    raised_at = raised_at or datetime.now(UTC)
    webhook_url = webhook_url or os.environ.get("OBSKIT_WEBHOOK_URL")
    sent = 0
    for result in results:
        if result.status == "ok":
            continue
        dedup_key = f"{source}:{result.name}:{result.status}:{interval_start.isoformat()}"
        if dsn is not None and not _insert_alert(dsn, dedup_key, raised_at, source, result):
            continue
        payload = {
            "source": source,
            "check": result.name,
            "status": result.status,
            "observed": result.observed,
            "threshold": result.threshold,
            "details": result.details,
            "interval_start": interval_start.isoformat(),
        }
        log.log(logging.ERROR if result.status == "fail" else logging.WARNING, json.dumps(payload))
        if webhook_url:
            _post_webhook(webhook_url, payload)
        sent += 1
    return sent


def _insert_alert(dsn: str, dedup_key: str, raised_at: datetime, source: str, result: CheckResult) -> bool:
    message = f"{result.name} {result.status}: observed {result.observed}, threshold {result.threshold}"
    try:
        with psycopg.connect(dsn, autocommit=True) as conn:
            cur = conn.execute(
                "insert into ops.alert (dedup_key, raised_at, source, check_name, severity, message, details) "
                "values (%s, %s, %s, %s, %s, %s, %s) on conflict (dedup_key) do nothing",
                (dedup_key, raised_at, source, result.name, result.status, message, Jsonb(result.details)),
            )
            return cur.rowcount == 1
    except psycopg.Error as exc:
        log.error("obskit ops.alert write failed: %s", type(exc).__name__)
        return True


def _post_webhook(url: str, payload: dict) -> None:
    try:
        httpx.post(url, json=payload, timeout=WEBHOOK_TIMEOUT_SECONDS).raise_for_status()
    except httpx.HTTPError as exc:
        log.error("obskit webhook failed: %s", type(exc).__name__)
