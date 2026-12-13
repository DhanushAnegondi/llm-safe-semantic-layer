"""M3.2b step 1: freeze the live warehouse state and compute golden rows for every query question.

    uv run --env-file .env python scripts/evidence/m3_2b_freeze.py CATALOG_DIR > docs/evidence/m3.2b-freeze.log

CATALOG_DIR is semantic/ as committed (`git archive HEAD semantic`), so a dirty working tree cannot leak in.
Golden rows = the frozen v2 expected spec (renamed by evals/catalog_map-semantic.json) compiled from the
certified catalog and run as admin. Independent
cross-check: every question that is one metric over a time range (no grouping, no filter) is also answered by the
hand-written semantic/golden/reference/<metric>.sql and must match. Writes evals/golden_rows-live.json.
"""
import hashlib
import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import psycopg

from semlayer.catalog import load_catalog
from semlayer.evals import load_questions, rename, rows_match
from semlayer.graph import build_graph
from semlayer.model import SpecError
from semlayer.runner import run_spec
from semlayer.selector.values import load_value_index
from semlayer.spec import from_json
from semlayer.validate import validate

QUESTIONS = Path("evals/golden_questions.jsonl")
OUT = Path("evals/golden_rows-live.json")
NAME_MAP = Path("evals/catalog_map-semantic.json")
REFERENCE = Path("semantic/golden/reference")
STATE = """
select pipeline, max(interval_end) filter (where status = 'success') as last_success, count(*) as intervals
from ops.batch_log
group by pipeline
order by pipeline
"""
COUNTS = """
select 'core.fct_orders', count(*) from core.fct_orders
union all select 'core.fct_order_items', count(*) from core.fct_order_items
union all select 'core.fct_refunds', count(*) from core.fct_refunds
"""


def state(conn: psycopg.Connection) -> dict:
    return {"batch_log": [[p, str(t), n] for p, t, n in conn.execute(STATE)],
            "row_counts": dict(conn.execute(COUNTS).fetchall())}


catalog_dir = Path(sys.argv[1])
catalog = load_catalog(catalog_dir)
graph = build_graph(catalog)
commit = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
with psycopg.connect(os.environ["WH_LOADER_DSN_HOST"]) as conn:
    before = state(conn)
    values = load_value_index(conn)
    rows, unresolved, cross = {}, {}, {}
    for q in load_questions(QUESTIONS):
        if q["expected"]["action"] != "query":
            continue
        spec = from_json(rename(q["expected"]["spec"], json.loads(NAME_MAP.read_text())["dimensions"]))
        try:
            validate(spec, catalog, graph, values)
        except SpecError as exc:
            unresolved[q["id"]] = str(exc)
            continue
        rows[q["id"]] = json.loads(json.dumps(run_spec(spec, "admin", catalog, os.environ["WH_RUNNER_DSN_HOST"],
                                                       question=q["question"]).rows, default=str))
        ref = REFERENCE / f"{spec.metrics[0]}.sql"
        simple = len(spec.metrics) == 1 and not (spec.group_by or spec.filters or spec.metric_filters)
        if simple and spec.time_range and ref.exists():
            try:
                with conn.transaction():
                    hand = conn.execute(ref.read_text(), {"start": spec.time_range.start,
                                                          "end": spec.time_range.end}).fetchall()
                cross[q["id"]] = {"metric": spec.metrics[0], "hand": json.loads(json.dumps(hand, default=str)),
                                  "match": rows_match(hand, rows[q["id"]])}
            except psycopg.Error as exc:
                cross[q["id"]] = {"metric": spec.metrics[0], "error": str(exc).splitlines()[0]}
    after = state(conn)

empty = sorted(i for i, r in rows.items() if not r or all(c is None for row in r for c in row))
report = {
    "frozen_at": datetime.now(UTC).isoformat(timespec="seconds"), "commit": commit,
    "command": "python scripts/evidence/m3_2b_freeze.py " + " ".join(sys.argv[1:]),
    "catalog": "semantic/ at HEAD", "definitions_version": catalog.definitions_version,
    "questions": str(QUESTIONS), "questions_sha256": hashlib.sha256(QUESTIONS.read_bytes()).hexdigest(),
    "name_map": str(NAME_MAP), "role": "admin",
    "state_before": before, "state_after": after, "unchanged": before == after,
    "unresolved_specs": unresolved, "empty_or_null": empty, "cross_check": cross, "rows": rows,
}
OUT.write_text(json.dumps(report, indent=1) + "\n")
print("commit", commit, "| definitions_version", catalog.definitions_version)
print("state before", json.dumps(before, default=str))
print("state unchanged during freeze:", before == after)
print(f"golden rows: {len(rows)} query questions, unresolved {len(unresolved)}: {unresolved}")
print(f"empty or null golden ({len(empty)}):", " ".join(empty))
ok = [i for i, c in cross.items() if c.get("match")]
print(f"cross-check vs hand reference SQL: {len(ok)}/{len(cross)} match;",
      "misses:", {i: c for i, c in cross.items() if not c.get("match")})
print("file", OUT, hashlib.sha256(OUT.read_bytes()).hexdigest())
