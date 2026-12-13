import json
import os
import signal
import subprocess
import sys
from collections import defaultdict
from datetime import UTC, datetime

import pika
from test_collector_live import landed_lines, wait_for, world
from test_rabbit_publish import URL, broker, depth

from foodflow.collector.landing import HourWriter
from foodflow.events import DLQ, EXCHANGE, QUEUE
from foodflow.reconcile import reconcile

__all__ = ["broker", "world"]

KILL_AT_FIRST_ACK = (
    "import os, signal, sys\n"
    "from pika.adapters.blocking_connection import BlockingChannel\n"
    "BlockingChannel.basic_ack = lambda self, *a, **k: os.kill(os.getpid(), signal.SIGKILL)\n"
    "from foodflow.collector.__main__ import main\n"
    "sys.exit(main(['run']))\n"
)


def landed(landing) -> list[bytes]:
    lines = []
    for path in (landing / "events").glob("arrival_date=*/arrival_hour=*/part-*.jsonl*"):
        lines.extend(path.read_bytes().splitlines(keepends=True))
    return lines


def test_kill_after_fsync_before_ack_lands_duplicates_and_identical_facts(world):
    sim, landing, publish, collector = world
    assert publish(500) == 500
    env = {**os.environ, "RABBITMQ_URL": URL, "LANDING_DIR": str(landing)}
    doomed = subprocess.Popen([sys.executable, "-c", KILL_AT_FIRST_ACK], env=env, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL)
    try:
        assert doomed.wait(timeout=60) == -signal.SIGKILL
    finally:
        if doomed.poll() is None:
            doomed.kill()
    first_batch = landed_lines(landing)
    assert first_batch > 0

    collector()
    wait_for(lambda: landed_lines(landing) >= 500 + first_batch)

    report = reconcile(sim, landing)
    assert (report.published, report.landed_distinct, report.missing, report.extra) == (500, 500, 0, 0)
    assert report.duplicates_landed == first_batch
    by_event = defaultdict(set)
    for line in landed(landing):
        by_event[json.loads(line)["event_id"]].add(line)
    assert all(len(variants) == 1 for variants in by_event.values())


def test_torn_line_is_truncated_on_restart_and_reconcile_exits_zero(world):
    sim, landing, publish, collector = world
    assert publish(300) == 300
    crashed = pika.BlockingConnection(pika.URLParameters(URL))
    channel = crashed.channel()
    bodies = [channel.basic_get(QUEUE, auto_ack=False)[2] for _ in range(200)]
    writer = HourWriter(landing, "c1")
    writer.write_batch(bodies, datetime.now(UTC))
    whole = writer.path.stat().st_size
    writer.file.write(b'{"event_id": "TORN-HALF-LINE')
    writer.file.flush()
    torn_path = writer.path
    writer.file.close()
    crashed.close()

    collector()
    wait_for(lambda: landed_lines(landing) >= 300 + 200)

    sealed = torn_path.with_suffix("")
    assert not torn_path.exists()
    assert sealed.stat().st_size == whole
    for line in landed(landing):
        assert line.endswith(b"\n") and b"TORN" not in line
        json.loads(line)
    env = {**os.environ, "SIM_DIR": str(sim), "LANDING_DIR": str(landing)}
    done = subprocess.run([sys.executable, "-m", "foodflow.reconcile"], env=env, capture_output=True, text=True)
    assert done.returncode == 0
    assert json.loads(done.stdout)["missing"] == 0


def test_poison_goes_to_dlq_and_every_other_message_lands(world):
    sim, landing, publish, collector = world
    with pika.BlockingConnection(pika.URLParameters(URL)) as conn:
        conn.channel().basic_publish(EXCHANGE, "order.order_placed", b"not json at all")
    assert publish(20) == 20
    collector()
    report = wait_for(lambda: (r := reconcile(sim, landing)).missing == 0 and r)
    wait_for(lambda: depth(DLQ) == 1)

    assert (report.published, report.landed_distinct, report.extra) == (20, 20, 0)
    assert all(b"not json" not in line for line in landed(landing))
    with pika.BlockingConnection(pika.URLParameters(URL)) as conn:
        assert conn.channel().basic_get(DLQ, auto_ack=True)[2] == b"not json at all"
    assert depth(QUEUE) == 0
