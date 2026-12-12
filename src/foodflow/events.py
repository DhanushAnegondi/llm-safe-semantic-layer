import json
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from decimal import Decimal
from functools import cache
from importlib.resources import files
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import best_match

BUSINESS_TZ = "America/Los_Angeles"
EVENT_TYPES: tuple[str, ...] = (
    "order_placed", "order_accepted", "order_rejected", "order_cancelled",
    "courier_assigned", "order_picked_up", "order_delivered", "order_refunded",
)
EXCHANGE = "orders.events"
QUEUE = "orders.events.q"
DLX = "orders.dlx"
DLQ = "orders.events.dlq"


class InvalidEvent(ValueError):
    pass


@dataclass(frozen=True)
class Event:
    schema_version: int
    event_id: str
    event_type: str
    order_id: str
    seq: int
    event_time: datetime
    zone_id: int
    producer: str
    payload: dict[str, Any]


def iso_ms(t: datetime) -> str:
    return t.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def to_dict(e: Event) -> dict[str, Any]:
    return {**asdict(e), "event_time": iso_ms(e.event_time)}


def to_json(e: Event) -> bytes:
    return json.dumps(to_dict(e), sort_keys=True, separators=(",", ":")).encode()


@cache
def _validator() -> Draft202012Validator:
    return Draft202012Validator(json.loads((files("foodflow") / "contracts" / "order_event.v1.json").read_text()))


def parse(body: bytes) -> Event:
    try:
        raw = json.loads(body, parse_float=Decimal)
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise InvalidEvent(f"not json: {type(e).__name__}") from None
    error = best_match(_validator().iter_errors(raw))
    if error is not None:
        raise InvalidEvent(f"{error.json_path} fails {error.validator}")
    try:
        return Event(**{**raw, "event_time": datetime.fromisoformat(raw["event_time"])})
    except (ValueError, TypeError) as e:
        raise InvalidEvent(f"$ fails {type(e).__name__}") from None


def declare(channel: Any) -> None:
    channel.exchange_declare(EXCHANGE, "topic", durable=True)
    channel.exchange_declare(DLX, "fanout", durable=True)
    channel.queue_declare(DLQ, durable=True, arguments={"x-queue-type": "quorum"})
    channel.queue_bind(DLQ, DLX)
    channel.queue_declare(QUEUE, durable=True, arguments={
        "x-queue-type": "quorum", "x-delivery-limit": -1, "x-dead-letter-exchange": DLX,
        "x-dead-letter-strategy": "at-least-once", "x-overflow": "reject-publish"})
    channel.queue_bind(QUEUE, EXCHANGE, routing_key="order.#")
