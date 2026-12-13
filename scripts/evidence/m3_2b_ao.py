"""M3.2b step 3b: the fixed 50-question subset through Auto Ontology's own free-SQL agent, scored on golden rows.

    uv run --env-file .env python scripts/evidence/m3_2b_ao.py > docs/evidence/m3.2b-ao-run.log 2>&1

Design section 10: `POST /api/chat/completions` stateless (no conversation_id), 900 s timeout, SSE until [DONE];
`answer.sql_response_from_db` is scored with evals.rows_match under the per-question scales of evals/ao_subset-v2.json.
AO output is untrusted data: it is parsed as JSON and compared, never executed. Resumable: ids already in the
output file are skipped. Writes docs/evidence/m3.2b-ao-subset.json after every question.
"""
import json
import platform
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx

from semlayer.evals import rows_match

URL = "http://localhost:3000"
SUBSET = Path("evals/ao_subset-v2.json")
OUT = Path("docs/evidence/m3.2b-ao-subset.json")


def git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True).stdout.strip() or "unknown"


def table(value) -> list[list] | None:
    """sql_response_from_db as rows: a list of dicts, possibly JSON text, possibly wrapped once in a list."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return None
    if isinstance(value, list) and len(value) == 1 and isinstance(value[0], str):
        return table(value[0])
    if isinstance(value, list) and all(isinstance(r, dict) for r in value):
        return [list(r.values()) for r in value]
    return None


def ask(http: httpx.Client, question: str) -> dict:
    answer, error = None, None
    with http.stream("POST", "/api/chat/completions", json={"question": question}) as response:
        if response.status_code != 200:
            return {"error": f"HTTP {response.status_code}: {response.read().decode()[:300]}"}
        for line in response.iter_lines():
            payload = line.removeprefix("data:").strip()
            if not line.startswith("data:") or not payload:
                continue
            if payload == "[DONE]":
                break
            event = json.loads(payload)
            if event.get("type") == "result":
                answer = event["answer"]
            elif event.get("type") == "error":
                error = event.get("message")
    if answer is None:
        return {"error": error or "no result event"}
    return {"response": answer.get("response"), "sql": answer.get("sql_code"),
            "raw_rows": answer.get("sql_response_from_db"), "error": error}


subset = json.loads(SUBSET.read_text())
golden = json.loads(Path("evals/golden_rows-live.json").read_text())["rows"]
done = json.loads(OUT.read_text()) if OUT.exists() else {
    "started_at": datetime.now(UTC).isoformat(timespec="seconds"), "commit": git("rev-parse", "HEAD"),
    "command": "python scripts/evidence/m3_2b_ao.py", "endpoint": f"{URL}/api/chat/completions (stateless)",
    "auto_ontology_vendor": git("-C", "vendor/auto-ontology", "rev-parse", "HEAD"), "timeout_s": 900,
    "subset": str(SUBSET), "subset_seed": subset["seed"], "golden_rows_sha256": subset["golden_rows_sha256"],
    "python": platform.python_version(), "httpx": httpx.__version__, "answers": {}}
token = Path("data/secrets/ao_token").read_text().strip()
with httpx.Client(base_url=URL, headers={"x-api-key": token}, timeout=httpx.Timeout(900, connect=10)) as http:
    status = http.get("/api/semantic-compilation/status")
    print("readiness", status.status_code, status.text[:300], flush=True)
    status.raise_for_status()
    for q in subset["questions"]:
        if q["id"] in done["answers"]:
            continue
        started = time.monotonic()
        try:
            got = ask(http, q["question"])
        except httpx.HTTPError as exc:
            print(q["id"], "transport error, stopping:", repr(exc), flush=True)
            break
        rows = table(got.get("raw_rows"))
        got |= {"seconds": round(time.monotonic() - started, 1), "rows": rows,
                "numeric_match": rows is not None and any(rows_match(rows, golden[q["id"]], s) for s in q["scales"])}
        done["answers"][q["id"]] = {"question": q["question"], "tag": q["tag"], "scales": q["scales"], **got}
        OUT.write_text(json.dumps(done, indent=1, default=str) + "\n")
        print(q["id"], got["numeric_match"], got["seconds"], "s", (got.get("error") or "")[:120], flush=True)
answers = done["answers"].values()
print(f"AO numeric_match {sum(a['numeric_match'] for a in answers)}/{len(answers)} of {len(subset['questions'])}")
