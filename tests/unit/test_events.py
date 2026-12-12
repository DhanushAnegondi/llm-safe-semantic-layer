import json
from datetime import UTC, datetime
from importlib.resources import files

import pytest

from foodflow.events import Event, InvalidEvent, parse, to_json

ORDER = "4b8f6a7e-0d4c-5d1a-8f53-2a9c7c1e9b10"


def event(event_type="order_accepted", payload=None, **over):
    fields = dict(
        schema_version=1, event_id="8a0e2c1e-3b0f-5c39-9d0e-6f1e0b6a4f21", event_type=event_type, order_id=ORDER,
        seq=2, event_time=datetime(2026, 11, 20, 2, 3, 11, 482000, tzinfo=UTC), zone_id=17,
        producer="simulator/1", payload={} if payload is None else payload,
    )
    return Event(**{**fields, **over})


def body(**over):
    raw = json.loads(to_json(event()))
    raw.update(over)
    return json.dumps(raw).encode()


def test_to_json_is_compact_sorted_with_ms_utc():
    assert to_json(event()) == (
        b'{"event_id":"8a0e2c1e-3b0f-5c39-9d0e-6f1e0b6a4f21","event_time":"2026-11-20T02:03:11.482Z",'
        b'"event_type":"order_accepted","order_id":"4b8f6a7e-0d4c-5d1a-8f53-2a9c7c1e9b10",'
        b'"payload":{},"producer":"simulator/1","schema_version":1,"seq":2,"zone_id":17}'
    )


def test_round_trip_placed_and_refund():
    placed = event("order_placed", {
        "customer_id": "0b8f6a7e-0d4c-5d1a-8f53-2a9c7c1e9b10", "restaurant_id": 4567890123, "distance_m": 3500,
        "items": [{"line_no": 1, "menu_item_id": "1b8f6a7e-0d4c-5d1a-8f53-2a9c7c1e9b10", "quantity": 2,
                   "unit_price_cents": 425}],
        "subtotal_cents": 850, "delivery_fee_cents": 274, "service_fee_cents": 199, "small_order_fee_cents": 299,
        "discount_cents": 0, "tip_cents": 0, "total_cents": 1622, "promo_code": None,
    }, seq=1)
    refund = event("order_refunded", {
        "refund_id": "2b8f6a7e-0d4c-5d1a-8f53-2a9c7c1e9b10", "amount_cents": 425, "reason": "missing_item",
        "menu_item_id": "1b8f6a7e-0d4c-5d1a-8f53-2a9c7c1e9b10", "order_placed_at": "2026-11-20T01:40:00.000Z",
    }, seq=6)
    assert parse(to_json(placed)) == placed
    assert parse(to_json(refund)) == refund


@pytest.mark.parametrize("bad", [
    b"not json",
    b"\xff\xfe",
    body(schema_version=2),
    body(event_type="order_teleported"),
    body(seq=0),
    body(event_time="2026-11-20T02:03:11"),
    body(event_id="42"),
    body(extra="x"),
    body(payload={"reason": "closed"}),
    body(event_time="2026-02-30T00:00:00.000Z"),
    body(event_time="2026-12-12T25:61:00.000Z"),
    json.dumps({k: v for k, v in json.loads(body()).items() if k != "event_id"}).encode(),
], ids=["not-json", "not-utf8", "version", "type", "seq0", "naive-time", "id", "extra", "accepted-payload",
        "feb-30", "hour-25", "no-event-id"])
def test_parse_rejects_deterministic_failures(bad):
    with pytest.raises(InvalidEvent):
        parse(bad)


def test_money_float_and_missing_cohort_time_rejected():
    refund = json.loads(to_json(event("order_refunded", {
        "refund_id": "2b8f6a7e-0d4c-5d1a-8f53-2a9c7c1e9b10", "amount_cents": 425, "reason": "quality",
        "menu_item_id": None, "order_placed_at": "2026-11-20T01:40:00.000Z"})))
    refund["payload"]["amount_cents"] = 425.5
    with pytest.raises(InvalidEvent):
        parse(json.dumps(refund).encode())
    del refund["payload"]["order_placed_at"]
    refund["payload"]["amount_cents"] = 425
    with pytest.raises(InvalidEvent):
        parse(json.dumps(refund).encode())


def test_invalid_event_message_does_not_echo_payload():
    with pytest.raises(InvalidEvent) as err:
        parse(body(payload={"reason": "secret-customer@example.com"}))
    assert "secret-customer" not in str(err.value)


def test_contract_ships_inside_the_package():
    contract = files("foodflow") / "contracts" / "order_event.v1.json"
    assert json.loads(contract.read_text())["title"] == "Order event v1"
