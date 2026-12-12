import logging
import time
from collections import deque
from datetime import UTC, datetime
from pathlib import Path

import pika

from foodflow.collector.landing import HourWriter, floor_hour, recover
from foodflow.events import DLQ, EXCHANGE, QUEUE, InvalidEvent, declare, parse
from foodflow.simulator.schedule import write_atomic

log = logging.getLogger(__name__)
BREAKER_EXIT = 65
BREAKER_FILE = "BREAKER_TRIPPED"
CLOSE_EVERY_S = 5.0


def connect(url: str) -> tuple[pika.BlockingConnection, pika.adapters.blocking_connection.BlockingChannel]:
    connection = pika.BlockingConnection(pika.URLParameters(url))
    channel = connection.channel()
    declare(channel)
    return connection, channel


def run(url: str, landing_dir: Path, collector_id: str = "c1", batch_size: int = 200,
        batch_seconds: float = 1.0, dlq_cap: tuple[int, int] = (10, 1000)) -> None:
    tripped = landing_dir / BREAKER_FILE
    if tripped.exists():
        log.error("breaker tripped earlier (%s): fix the producer, run `python -m foodflow.collector dlq-replay "
                  "--limit N` or inspect %s, then delete %s to start", tripped.read_text().strip(), DLQ, tripped)
        raise SystemExit(BREAKER_EXIT)
    recover(landing_dir, collector_id, datetime.now(UTC))
    writer = HourWriter(landing_dir, collector_id)
    _, channel = connect(url)
    channel.basic_qos(prefetch_count=500)
    dead: deque[bool] = deque(maxlen=dlq_cap[1])
    bodies: list[bytes] = []
    last_tag, first_at, next_close = 0, 0.0, 0.0

    def flush() -> None:
        nonlocal bodies
        writer.write_batch(bodies, datetime.now(UTC))
        channel.basic_ack(last_tag, multiple=True)
        bodies = []

    for method, _props, body in channel.consume(QUEUE, inactivity_timeout=0.2):
        if method is not None:
            try:
                parse(body)
            except InvalidEvent as e:
                channel.basic_nack(method.delivery_tag, requeue=False)
                dead.append(True)
                log.warning("dead-lettered delivery %s: %s", method.delivery_tag, e)
            else:
                if not bodies:
                    first_at = time.monotonic()
                bodies.append(body)
                last_tag = method.delivery_tag
                dead.append(False)
        if bodies and (len(bodies) >= batch_size or time.monotonic() - first_at >= batch_seconds):
            flush()
        if sum(dead) > dlq_cap[0]:
            if bodies:
                flush()
            reason = f"{sum(dead)} dead letters in the last {len(dead)} messages at {datetime.now(UTC).isoformat()}"
            write_atomic(tripped, reason.encode())
            log.error("breaker: %s; wrote %s", reason, tripped)
            raise SystemExit(BREAKER_EXIT)
        if time.monotonic() >= next_close:
            writer.close_hours_before(floor_hour(datetime.now(UTC)))
            next_close = time.monotonic() + CLOSE_EVERY_S


def dlq_replay(url: str, limit: int) -> int:
    connection, channel = connect(url)
    channel.confirm_delivery()
    replayed = 0
    while replayed < limit:
        method, props, body = channel.basic_get(DLQ, auto_ack=False)
        if method is None:
            break
        channel.basic_publish(EXCHANGE, method.routing_key, body, props, mandatory=True)
        channel.basic_ack(method.delivery_tag)
        replayed += 1
    connection.close()
    return replayed
