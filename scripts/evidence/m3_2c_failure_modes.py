"""M3.2c: design.md section 12 failure rows 1-5, injected on the live certified catalog through the real path.

Run from the repo root on the host:
    uv run --env-file .env python scripts/evidence/m3_2c_failure_modes.py SCRATCH_DIR \
        > docs/evidence/m3.2c-failure-modes.log 2>&1
Every mode prints the system's own output, then `VERDICT row N: ok|FINDING ...` from a hand-written expectation.
"""
import json
import os
import shutil
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import anthropic
import psycopg
import yaml

from semlayer.catalog import load_catalog
from semlayer.graph import build_graph
from semlayer.model import SpecError
from semlayer.runner import ask, run_spec
from semlayer.selector.schema import output_schema
from semlayer.selector.values import load_value_index
from semlayer.spec import from_json
from semlayer.validate import validate

RUNNER, LOADER, MIGRATE = (os.environ[k] for k in ("WH_RUNNER_DSN_HOST", "WH_LOADER_DSN_HOST", "MIGRATE_DSN_HOST"))
catalog = load_catalog(Path("semantic"))
graph = build_graph(catalog)
client = anthropic.Anthropic(timeout=30, max_retries=0)
MODEL = os.environ["SELECTOR_MODEL"]


def show(label: str, obj) -> None:
    print(label, json.dumps(obj, default=str))


def verdict(row: int, ok: bool, detail: str) -> None:
    print(f"VERDICT row {row}: {'ok' if ok else 'FINDING'} {detail}")


def rejection(spec_obj: dict, cat=catalog, grph=graph) -> SpecError | None:
    with psycopg.connect(RUNNER, autocommit=True) as conn:
        values = load_value_index(conn)
    try:
        validate(from_json(spec_obj), cat, grph, values)
    except SpecError as exc:
        return exc
    return None


def asked(question: str, role: str, cat=catalog):
    result = ask(question, role, cat, client, MODEL, RUNNER)
    return {"action": result.action, "message": result.message, "spec": result.spec,
            "usage": result.usage} if hasattr(result, "action") else {
        "action": "answered", "columns": result.columns, "rows": result.rows[:5], "sql_sha256": result.sql_sha256}


print("commit", subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip())
print("command uv run --env-file .env python scripts/evidence/m3_2c_failure_modes.py <scratch>")
print("catalog", catalog.definitions_version, "models", len(catalog.models), "metrics", len(catalog.metrics),
      "selector_model", MODEL)

print("\n== row 1 fan-out: delivery_fees by menu_item__category")
spec1 = {"metrics": ["delivery_fees"], "group_by": ["menu_item__category"]}
err = rejection(spec1)
show("validator", {"kind": getattr(err, "kind", None), "message": str(err)})
show("question via Claude selector", asked("What are the delivery fees by menu item category?", "admin"))
verdict(1, err is not None and err.kind == "unreachable", "validator kind=%s" % (err and err.kind))

print("\n== row 2 chasm: three metrics from three models by restaurant__restaurant_name vs each alone")
metrics = ["ordered_item_value", "refund_amount", "gmv"]
group = ["restaurant__restaurant_name"]
err = rejection({"metrics": metrics, "group_by": ["restaurant__name"]})
show("spec as written (restaurant__name)", {"kind": getattr(err, "kind", None), "message": str(err)})


def rows_of(ms: list[str]) -> dict:
    a = run_spec(from_json({"metrics": ms, "group_by": group}), "admin", catalog, RUNNER,
                 question=f"m3.2c row 2 {ms}")
    show(f"columns {ms}", a.columns)
    return {r[0]: dict(zip(a.columns[1:], r[1:], strict=True)) for r in a.rows}


together = rows_of(metrics)
alone = {m: rows_of([m]) for m in metrics}
print("keys together", len(together), "NULL key present", None in together)
bad = [(k, m) for k, row in together.items() for m in metrics
       if Decimal(str(row[m] or 0)) != Decimal(str(alone[m].get(k, {}).get(m) or 0))]
show("first 3 rows together", dict(list(together.items())[:3]))
show("mismatches", bad[:10])
verdict(2, not bad and all(set(alone[m]) <= set(together) for m in metrics),
        f"{len(together)} keys, {len(bad)} mismatching cells, "
        f"keys only alone: {sum(len(set(alone[m]) - set(together)) for m in metrics)}")

print("\n== row 3 hallucinated metric: 'adjusted gross margin'")
enum = output_schema(catalog, graph)["properties"]["metrics"]["items"]["enum"]
print("metric enum size", len(enum), "contains adjusted_gross_margin", "adjusted_gross_margin" in enum)
r3 = asked("What was our adjusted gross margin last month?", "admin")
show("selector", r3)
verdict(3, "adjusted_gross_margin" not in enum and r3["action"] == "ask_back" and "Closest certified metrics" in
        r3["message"], f"action={r3['action']}")

print("\n== row 4 ambiguous path: scratch catalog copy with menu_item -> restaurant")
copy = Path(sys.argv[1]) / "catalog_m3_2c"
shutil.rmtree(copy, ignore_errors=True)
shutil.copytree("semantic", copy, ignore=shutil.ignore_patterns("golden"))
path = copy / "models" / "menu_item.yaml"
model = yaml.safe_load(path.read_text())
model["relationships"] = [{"name": "restaurant", "column": "restaurant_id", "to": "restaurant",
                           "cardinality": "many_to_one"}]
path.write_text(yaml.safe_dump(model))
copy_catalog = load_catalog(copy)
copy_graph = build_graph(copy_catalog)
REFS = ("restaurant__restaurant_name", "order__restaurant__restaurant_name", "menu_item__restaurant__restaurant_name")
for label, cat, grph in (("certified", catalog, graph), ("copy with menu_item->restaurant", copy_catalog, copy_graph)):
    for ref in REFS:
        err = rejection({"metrics": ["ordered_item_value"], "group_by": [ref]}, cat, grph)
        show(f"{label} ordered_item_value by {ref}",
             {"ok": err is None} if err is None else {"kind": err.kind, "message": str(err), "options": err.options})
err = rejection({"metrics": ["ordered_item_value"], "group_by": [REFS[0]]}, copy_catalog, copy_graph)
show("question via Claude selector on the copy", asked("Item revenue by restaurant name", "admin", copy_catalog))
verdict(4, err is not None and err.kind == "ambiguous", f"kind={err and err.kind}, options={err and err.options}")

print("\n== row 5 policy bypass: same spec as admin and analyst_northeast")
spec5 = from_json({"metrics": ["orders"], "group_by": ["delivery_zone__region"]})
total5 = from_json({"metrics": ["orders"], "group_by": []})
answers = {}
for role in ("admin", "analyst_northeast"):
    for name, spec in (("by_region", spec5), ("total", total5)):
        a = run_spec(spec, role, catalog, RUNNER, question=f"m3.2c row 5 {name}")
        answers[role, name] = a
        show(f"{role} {name}", {"columns": a.columns, "rows": a.rows, "sql_sha256": a.sql_sha256})
with psycopg.connect(MIGRATE, autocommit=True) as conn:
    audit = conn.execute("select caller_role, status, row_count, sql_sha256, question from ops.query_audit "
                         "where question like 'm3.2c row 5%' order by audit_id desc limit 4").fetchall()
for row in audit:
    show("audit", row)
a, n = answers["admin", "by_region"], answers["analyst_northeast", "by_region"]
regions = {r[0] for r in n.rows}
same_sql = all(answers["admin", k].sql_sha256 == answers["analyst_northeast", k].sql_sha256
               for k in ("by_region", "total"))
audited = {r[0] for r in audit} >= {"admin", "analyst_northeast"}
verdict(5, regions == {"northeast"} and len(a.rows) > 1 and same_sql and audited
        and answers["admin", "total"].rows != answers["analyst_northeast", "total"].rows,
        f"analyst regions={sorted(regions)}, admin regions={sorted(r[0] for r in a.rows)}, "
        f"same sql_sha256={same_sql}, "
        f"totals admin={answers['admin', 'total'].rows} analyst={answers['analyst_northeast', 'total'].rows}")
