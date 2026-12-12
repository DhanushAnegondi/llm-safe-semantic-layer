"""M1.11 live evidence: at most 2 Claude calls on SELECTOR_MODEL with the fixture catalog, real graph and validator.
Run: uv run --env-file .env python scripts/evidence/m1_11_selector_smoke.py .
Writes only what the script measured; no key, no headers."""
import json
import os
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import anthropic

from semlayer.catalog import load_catalog
from semlayer.graph import build_graph
from semlayer.selector.schema import output_schema
from semlayer.selector.select import select
from semlayer.selector.values import DbValueIndex

root = Path(sys.argv[1])
catalog = load_catalog(root / "tests/unit/fixtures/semantic")
graph = build_graph(catalog)
schema = output_schema(catalog, graph)
model = os.environ["SELECTOR_MODEL"]
values = DbValueIndex({"zones.region": ["northeast", "northwest", "southeast", "southwest"],
                       "orders.status": ["placed", "delivered", "cancelled", "rejected", "refunded"]})
client = anthropic.Anthropic(timeout=30, max_retries=0)
calls = []
raw_create = client.messages.with_raw_response.create  # bound before create is replaced below


def measured_create(**kwargs):
    if len(calls) >= 2:
        raise RuntimeError("evidence cap of 2 calls reached")
    started = time.monotonic()
    raw = raw_create(**kwargs)
    message = raw.parse()
    u = message.usage
    calls.append({"http_status": raw.status_code, "request_id": message._request_id, "model": message.model,
                  "stop_reason": message.stop_reason, "latency_ms": round((time.monotonic() - started) * 1000),
                  "input_tokens": u.input_tokens, "output_tokens": u.output_tokens,
                  "cache_creation_input_tokens": u.cache_creation_input_tokens,
                  "cache_read_input_tokens": u.cache_read_input_tokens})
    return message


client.messages.create = measured_create
selections = []
for question in ["gmv by week for november 2026", "delivered orders in Northeast by delivery zone region"]:
    if len(calls) >= 2:
        break
    sel = select(question, catalog, graph, client, model, values)
    selections.append({"question": question, "action": sel.action, "attempts": sel.attempts, "message": sel.message,
                       "spec": json.loads(json.dumps(sel.spec.__dict__, default=lambda o: o.__dict__
                                                     if hasattr(o, "__dict__") else str(o))) if sel.spec else None})
props = schema["properties"]
evidence = {
    "run_at": datetime.now(UTC).isoformat(timespec="seconds"),
    "commit": subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"],
                             capture_output=True, text=True).stdout.strip(),
    "command": "uv run --env-file .env python scripts/evidence/m1_11_selector_smoke.py .",
    "python": sys.version.split()[0],
    "anthropic": anthropic.__version__,
    "requested_model": model,
    "catalog": "tests/unit/fixtures/semantic",
    "definitions_version": catalog.definitions_version,
    "schema_bytes": len(json.dumps(schema)),
    "schema_enum_sizes": {
        "metrics": len(props["metrics"]["items"]["enum"]),
        "group_by": len(props["group_by"]["items"]["enum"]),
        "order_by_field": len(props["order_by"]["items"]["properties"]["field"]["enum"]),
    },
    "calls": calls,
    "second_call_cache_hit": len(calls) == 2 and (calls[1]["cache_read_input_tokens"] or 0) > 0,
    "selections": selections,
}
out = root / "docs/evidence/m1.11-selector-smoke.json"
out.write_text(json.dumps(evidence, indent=2) + "\n")
print(json.dumps(evidence, indent=2))
