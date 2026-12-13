"""M3.2a steps 4-5: refresh ops.dimension_values from semantic/, run 3 golden questions' specs as analyst and admin.

Run from the repo root on the host:
    uv run --env-file .env python scripts/evidence/m3_2a_live.py > docs/evidence/m3.2a-live.log 2>&1
q001's orders count is cross-checked by hand-written SQL as the loader (sees every region), per region for the analyst.
"""
import json
import os
import subprocess
from pathlib import Path

import psycopg

from semlayer.catalog import load_catalog
from semlayer.runner import run_spec
from semlayer.selector.values import refresh_value_index
from semlayer.spec import from_json

ROLES = ("analyst_northeast", "admin")
NOV = "select region, count(*) from core.fct_orders where placed_at_local >= '2026-11-01' and placed_at_local < " \
      "'2026-12-01' group by region"

print("commit", subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip())
catalog = load_catalog(Path("semantic"))
print("catalog", catalog.definitions_version, "models", len(catalog.models), "metrics", len(catalog.metrics))
with psycopg.connect(os.environ["WH_LOADER_DSN_HOST"]) as conn:
    print("dimension_values inserted", refresh_value_index(conn, catalog))
    for row in conn.execute("select dimension, count(*) from ops.dimension_values group by 1 order by 1"):
        print("dimension_values", *row)
    by_region = dict(conn.execute(NOV).fetchall())
print("hand SQL q001 orders Nov 2026 by region", by_region, "total", sum(by_region.values()))

questions = [json.loads(line) for line in Path("evals/golden_questions.jsonl").read_text().splitlines()]
picks = [next(q for q in questions if q["id"] == "q001"),
         next(q for q in questions if q["expected"]["action"] == "query"
              and "delivery_zone__region" in q["expected"]["spec"]["group_by"]),
         next(q for q in questions if q["expected"]["action"] == "query"
              and q["expected"]["spec"]["metrics"] == ["average_order_value"])]
for q in picks:
    spec = from_json(q["expected"]["spec"])
    for role in ROLES:
        a = run_spec(spec, role, catalog, os.environ["WH_RUNNER_DSN_HOST"], question=q["question"])
        print(q["id"], role, json.dumps({"question": q["question"], "columns": a.columns, "rows": a.rows[:12],
                                         "row_count": len(a.rows), "metric_versions": a.metric_versions,
                                         "sql_sha256": a.sql_sha256, "caller_role": a.caller_role,
                                         "data_as_of": a.data_as_of}, default=str))
