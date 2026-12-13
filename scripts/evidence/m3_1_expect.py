import json
import sys
from pathlib import Path

sim = Path(sys.argv[1])
cursor = json.loads((sim / "cursor.json").read_text())
orders, items, refunds, total_cents, refund_cents = set(), 0, set(), 0, 0
for name, confirmed in cursor.items():
    with (sim / "schedule" / name).open() as lines:
        for _, line in zip(range(confirmed), lines):
            event = json.loads(line)
            payload = event["payload"]
            orders.add(event["order_id"])
            if event["event_type"] == "order_placed":
                items += len(payload["items"])
                total_cents += payload["total_cents"]
            elif event["event_type"] == "order_refunded":
                refunds.add(payload["refund_id"])
                refund_cents += payload["amount_cents"]
print(
    json.dumps(
        {
            "orders": len(orders),
            "items": items,
            "refunds": len(refunds),
            "total_cents": total_cents,
            "refund_cents": refund_cents,
        }
    )
)
