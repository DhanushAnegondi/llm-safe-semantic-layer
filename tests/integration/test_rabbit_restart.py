import subprocess
import time
from datetime import UTC, datetime, timedelta

import pika
from test_rabbit_publish import DAY, URL, accepted, broker, depth

from foodflow.events import QUEUE
from foodflow.reconcile import reconcile
from foodflow.simulator.publisher import Publisher
from foodflow.simulator.schedule import ensure_schedule

__all__ = ["broker"]
CONTAINER = "m14-rmq"


def wait_for_broker(timeout: float = 90) -> None:
    deadline = time.monotonic() + timeout
    while True:
        try:
            pika.BlockingConnection(pika.URLParameters(URL)).close()
            return
        except pika.exceptions.AMQPConnectionError:
            if time.monotonic() > deadline:
                raise
            time.sleep(1)


def test_restart_keeps_confirmed_and_unacked_then_publisher_resumes(broker, tmp_path):
    now = datetime.now(UTC)
    ensure_schedule(tmp_path, DAY, lambda: accepted(30, now - timedelta(hours=2)) + accepted(
        10, now + timedelta(minutes=5), first=30))
    assert Publisher(broker, tmp_path).publish_due(now) == 30
    held = pika.BlockingConnection(pika.URLParameters(URL))
    channel = held.channel()
    unacked = [channel.basic_get(QUEUE, auto_ack=False)[0] for _ in range(5)]
    assert all(m is not None for m in unacked)

    subprocess.run(["docker", "restart", CONTAINER], check=True, capture_output=True)
    wait_for_broker()

    assert depth(QUEUE) == 30
    assert Publisher(broker, tmp_path).publish_due(now + timedelta(minutes=10)) == 10
    assert depth(QUEUE) == 40
    assert reconcile(tmp_path, tmp_path / "landing").published == 40
