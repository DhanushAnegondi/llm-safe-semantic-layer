"""M3.2a step 1: register the warehouse in Auto Ontology, compile the draft ontology, export Ossie YAML.

Run from the repo root on the host (AO frontend published on 127.0.0.1:3000):
    uv run --env-file .env python scripts/evidence/m3_2a_ao_run.py > docs/evidence/m3.2a-ao-run.log 2>&1
Writes docs/evidence/m3.2a-ao-export.ossie.yaml (the raw export, untrusted) and prints AO's own status JSON.
"""
import json
import os
import platform
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import httpx

from semlayer.ontology.client import WAREHOUSE, AOClient

URL = "http://localhost:3000"
EXPORT = Path("docs/evidence/m3.2a-ao-export.ossie.yaml")


def git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True).stdout.strip() or "unknown"


print("started", datetime.now(UTC).isoformat())
print("commit", git("rev-parse", "--short", "HEAD"), "| auto-ontology vendor", git("-C", "vendor/auto-ontology",
                                                                                      "rev-parse", "--short", "HEAD"))
print("python", platform.python_version(), "| httpx", httpx.__version__)
client = AOClient(URL, Path("data/secrets/ao_token").read_text().strip())
print("status before", json.dumps(client.status()))
name = client.ensure_connection("postgres", WAREHOUSE, "ontology_reader", os.environ["WH_ONTOLOGY_PASSWORD"], ["core"])
print("connection", name)
client.enable_compilation()
print("compilation enabled at", client.t0.isoformat())
print("status ready", json.dumps(client.wait_ready(deadline_s=2700)))
for d in client.databases():
    print("datasource", d["id"], d.get("name"))
export = client.export_ossie([client.database_id(WAREHOUSE)])
EXPORT.write_text(export)
print("export bytes", len(export), "->", EXPORT)
print("finished", datetime.now(UTC).isoformat())
