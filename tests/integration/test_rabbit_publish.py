import json
import os
from datetime import UTC, date, datetime, timedelta

import pika
import pytest

from foodflow.events import DLQ, QUEUE, Event, declare
from foodflow.simulator.model import ScheduledEvent
from foodflow.simulator.publisher import Publisher
from foodflow.simulator.schedule import ensure_schedule

URL = os.environ.get("RABBIT_TEST_URL", "amqp://guest:guest@127.0.0.1:55611/%2F")
DAY = date(2026, 12, 7)


def accepted(n: int, start: datetime, first: int = 0) -> list[ScheduledEvent]:
    return [
        ScheduledEvent(start + timedelta(seconds=i), Event(
            1, f"{first + i:08x}-0000-5000-8000-000000000000", "order_accepted",
            f"{first + i:08x}-0000-5000-8000-0000000000ff", 2, start + timedelta(seconds=i), 3, "simulator/1", {}))
        for i in range(n)
    ]


def depth(queue: str) -> int:
    with pika.BlockingConnection(pika.URLParameters(URL)) as conn:
        return conn.channel().queue_declare(queue, passive=True).method.message_count


@pytest.fixture
def broker():
    with pika.BlockingConnection(pika.URLParameters(URL)) as conn:
        channel = conn.channel()
        declare(channel)
        channel.queue_purge(QUEUE)
        channel.queue_purge(DLQ)
    yield URL


def test_publisher_confirms_due_events_and_advances_cursor(broker, tmp_path):
    now = datetime.now(UTC)
    ensure_schedule(tmp_path, DAY, lambda: accepted(50, now - timedelta(hours=1)) + accepted(10, now + timedelta(
        days=1), first=50))
    publisher = Publisher(broker, tmp_path)
    assert publisher.publish_due(now) == 50
    assert json.loads((tmp_path / "cursor.json").read_text()) == {"sim_date=2026-12-07.jsonl": 50}
    assert publisher.publish_due(now) == 0
    assert depth(QUEUE) == 50
    with pika.BlockingConnection(pika.URLParameters(URL)) as conn:
        method, props, body = conn.channel().basic_get(QUEUE, auto_ack=False)
        assert props.delivery_mode == 2 and props.message_id == json.loads(body)["event_id"]
        assert method.routing_key == "order.order_accepted"
