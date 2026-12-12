import os
import uuid
from datetime import UTC, datetime, timedelta

import pika
import psycopg
import pytest
from psycopg import sql

from obskit import emit, freshness, missing, queue_depth, volume

T0 = datetime(2026, 7, 1, 0, 0, tzinfo=UTC)
AMQP_URL = os.environ.get("AMQP_TEST_URL", "amqp://guest:guest@127.0.0.1:55613/%2F")


@pytest.fixture
def conn(warehouse):
    with psycopg.connect(warehouse["super"], autocommit=True) as c:
        c.execute("create table ops.obs_probe (placed_at timestamptz, zone text, price int)")
        yield c
        c.execute("drop table ops.obs_probe")


def fill(conn, rows):
    for placed_at, zone, price in rows:
        conn.execute("insert into ops.obs_probe (placed_at, zone, price) values (%s, %s, %s)", (placed_at, zone, price))


def test_checks_against_real_rows_and_alerts_land_once_as_loader(conn, warehouse):
    fill(
        conn,
        [
            (T0, "a", 1),
            (T0 + timedelta(minutes=10), None, 2),
            (T0 + timedelta(minutes=20), "b", None),
            (T0 + timedelta(hours=1, minutes=5), None, 4),
            (T0 + timedelta(hours=3), "c", 5),
        ],
    )
    as_of = T0 + timedelta(hours=6)
    results = [
        freshness(conn, "ops.obs_probe", "placed_at", timedelta(hours=2), as_of),
        volume(conn, "ops.obs_probe", "placed_at", T0, T0 + timedelta(hours=4), 2),
        missing(conn, "ops.obs_probe", ["zone", "price"], 0.3),
    ]
    assert [r.status for r in results] == ["fail", "fail", "fail"]
    assert results[0].observed == 3.0
    assert results[1].details["empty_hours"] == [(T0 + timedelta(hours=2)).isoformat()]
    low = [(T0 + timedelta(hours=h)).isoformat() for h in (1, 3)]
    assert results[1].details["low_hours"] == low
    assert results[2].observed == 0.4
    assert results[2].details["shares"] == {"zone": 0.4, "price": 0.2}

    first = emit(results, source="probe", interval_start=T0, dsn=warehouse["as"]("loader"))
    again = emit(results, source="probe", interval_start=T0, dsn=warehouse["as"]("loader"))
    stored = conn.execute(
        "select check_name, severity, source from ops.alert where source = %s order by check_name", ("probe",)
    ).fetchall()
    assert (first, again) == (3, 0)
    assert stored == [("freshness", "fail", "probe"), ("missing", "fail", "probe"), ("volume", "fail", "probe")]


def test_missing_with_where_restricts_the_rows(conn):
    fill(conn, [(T0, None, 1), (T0 + timedelta(hours=1), "a", 2)])
    since = sql.SQL("placed_at >= {t}").format(t=sql.Literal(T0 + timedelta(hours=1)))
    result = missing(conn, "ops.obs_probe", ["zone"], 0.0, where=since)
    assert (result.status, result.observed) == ("ok", 0.0)


def test_queue_depth_counts_ready_messages():
    name = f"obs.{uuid.uuid4().hex}"
    with pika.BlockingConnection(pika.URLParameters(AMQP_URL)) as broker:
        channel = broker.channel()
        channel.confirm_delivery()
        channel.queue_declare(name, durable=True, arguments={"x-queue-type": "quorum"})
        try:
            for i in range(3):
                channel.basic_publish("", name, f"m{i}".encode())
            ok = queue_depth(AMQP_URL, name, max_ready=3)
            over = queue_depth(AMQP_URL, name, max_ready=2)
        finally:
            channel.queue_delete(name)
    assert (ok.status, ok.observed, ok.details["consumers"]) == ("ok", 3, 0)
    assert (over.status, over.observed) == ("fail", 3)
