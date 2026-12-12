import json
import os
import signal
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta

import pika
import pytest
from test_rabbit_publish import DAY, URL, accepted, broker, depth

from foodflow.collector.landing import HourWriter, recover
from foodflow.events import DLQ, EXCHANGE, QUEUE
from foodflow.reconcile import reconcile
from foodflow.simulator.publisher import Publisher
from foodflow.simulator.schedule import ensure_schedule

__all__ = ["broker"]


def wait_for(check, timeout: float = 60):
    deadline = time.monotonic() + timeout
    while not (result := check()):
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.2)
    return result


def landed_lines(landing) -> int:
    return reconcile(landing.parent / "sim", landing).landed_lines


@pytest.fixture
def world(broker, tmp_path):
    sim, landing = tmp_path / "sim", tmp_path / "landing"
    started = []

    def publish(n: int) -> int:
        now = datetime.now(UTC)
        ensure_schedule(sim, DAY, lambda: accepted(n, now - timedelta(seconds=n + 1)))
        return Publisher(broker, sim).publish_due(now)

    def collector() -> subprocess.Popen:
        env = {**os.environ, "RABBITMQ_URL": broker, "LANDING_DIR": str(landing)}
        proc = subprocess.Popen([sys.executable, "-m", "foodflow.collector", "run"], env=env,
                                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        started.append(proc)
        return proc

    yield sim, landing, publish, collector
    for proc in started:
        if proc.poll() is None:
            proc.kill()
            proc.wait()


def test_collector_lands_every_published_event_and_closes_the_hour(world):
    sim, landing, publish, collector = world
    assert publish(3000) == 3000
    collector()
    report = wait_for(lambda: (r := reconcile(sim, landing)).missing == 0 and r)
    assert (report.published, report.landed_distinct, report.extra) == (3000, 3000, 0)
    assert depth(DLQ) == 0
    wait_for(lambda: depth(QUEUE) == 0)
    recover(landing, "c1", datetime.now(UTC) + timedelta(hours=1))
    closed = [json.loads(p.read_text()) for p in (landing / "events").glob("*/*/_CLOSED")]
    assert sum(f["lines"] for c in closed for f in c["files"]) == report.landed_lines


def test_kill_mid_stream_loses_nothing(world):
    sim, landing, publish, collector = world
    assert publish(6000) == 6000
    first = collector()
    wait_for(lambda: landed_lines(landing) >= 600)
    first.send_signal(signal.SIGKILL)
    first.wait()
    collector()
    report = wait_for(lambda: (r := reconcile(sim, landing)).missing == 0 and r)
    assert (report.published, report.landed_distinct) == (6000, 6000)
    print("kill_mid_stream duplicates_landed", report.duplicates_landed)


def test_written_but_unacked_batch_is_redelivered_and_dedupable(world):
    sim, landing, publish, collector = world
    assert publish(500) == 500
    crashed = pika.BlockingConnection(pika.URLParameters(URL))
    channel = crashed.channel()
    bodies = [channel.basic_get(QUEUE, auto_ack=False)[2] for _ in range(200)]
    HourWriter(landing, "c1").write_batch(bodies, datetime.now(UTC))
    crashed.close()
    collector()
    report = wait_for(lambda: (r := reconcile(sim, landing)).missing == 0 and r)
    assert (report.landed_distinct, report.duplicates_landed) == (500, 200)


def test_poison_goes_to_dlq_and_replays(world):
    sim, landing, publish, collector = world
    with pika.BlockingConnection(pika.URLParameters(URL)) as conn:
        conn.channel().basic_publish(EXCHANGE, "order.order_placed", b"not json")
    assert publish(20) == 20
    proc = collector()
    wait_for(lambda: reconcile(sim, landing).missing == 0)
    wait_for(lambda: depth(DLQ) == 1)
    proc.kill()
    proc.wait()
    env = {**os.environ, "RABBITMQ_URL": URL}
    out = subprocess.run([sys.executable, "-m", "foodflow.collector", "dlq-replay", "--limit", "5"], env=env,
                         capture_output=True, check=True, text=True)
    assert out.stdout.strip() == "1"
    assert (depth(DLQ), depth(QUEUE)) == (0, 1)


def test_breaker_stops_collector_on_a_dead_letter_burst(world):
    _, _, _, collector = world
    with pika.BlockingConnection(pika.URLParameters(URL)) as conn:
        channel = conn.channel()
        for i in range(11):
            channel.basic_publish(EXCHANGE, "order.order_placed", b'{"schema_version": 9, "n": %d}' % i)
    proc = collector()
    assert proc.wait(timeout=60) == 65
    assert b"breaker" in proc.stderr.read()
    assert depth(DLQ) == 11
    _, landing, publish, _ = world
    assert (landing / "BREAKER_TRIPPED").exists()
    assert publish(5) == 5
    again = collector()
    assert again.wait(timeout=30) == 65
    assert b"BREAKER_TRIPPED" in again.stderr.read()
    assert (depth(QUEUE), depth(DLQ)) == (5, 11)


def test_crash_returns_never_dead_letter_a_valid_message(world):
    _, _, publish, _ = world
    assert publish(1) == 1
    for _ in range(8):
        with pika.BlockingConnection(pika.URLParameters(URL)) as conn:
            method, _props, _body = conn.channel().basic_get(QUEUE, auto_ack=False)
            assert method is not None
    assert (depth(QUEUE), depth(DLQ)) == (1, 0)
