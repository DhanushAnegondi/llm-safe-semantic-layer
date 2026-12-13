"""M3.2a step 2: verify the live AO export, certify accepted AO models, add the human gaps, re-verify semantic/.

Run from the repo root on the host (rebuilds semantic/models and semantic/metrics.yaml from committed inputs):
    uv run --env-file .env python scripts/evidence/m3_2a_certify.py > docs/evidence/m3.2a-certify.log 2>&1
Input: docs/evidence/m3.2a-ao-export.ossie.yaml (raw AO export, untrusted). Every AO object reaches semantic/ only
through `semlayer certify` after `semlayer verify` accepted it; every human edit below is printed with its reason.
"""
import json
import os
import shutil
import subprocess
from pathlib import Path

import psycopg
import yaml

EXPORT = "docs/evidence/m3.2a-ao-export.ossie.yaml"
DRAFTS = Path("data/ontology/drafts/2026-12-13")
SEMANTIC = Path("semantic")
DELIVERED = [{"column": "status", "op": "in", "value": ["delivered", "refunded"]}]
TIME_GRAINS = ["day", "week", "month"]
# AO model -> owner. weather_data_refresh and weather_source are left out: AO split core.fct_weather_hourly into three
# datasets on one key; a person keeps one model per table (weather_observation).
AO_MODELS = {"order": "ops-analytics", "refund": "finance", "customer": "ops-analytics", "courier": "ops-analytics",
             "restaurant": "ops-analytics", "menu_item": "ops-analytics", "dim_zone": "ops-analytics",
             "date_dimension": "ops-analytics", "weather_observation": "ops-analytics"}
# Role names are vocabulary (paths like delivery_zone__region); the verified column and target are unchanged.
ROLES = {"order_delivery_zone_id_to_dim_zone": "delivery_zone", "order_customer_id_to_customer": "customer",
         "order_restaurant_id_to_restaurant": "restaurant", "order_courier_id_to_courier": "courier",
         "order_placed_date_local_to_date_dimension": "placed_date", "refund_order_id_to_order": "order",
         "refund_menu_item_id_to_menu_item": "menu_item", "customer_home_zone_id_to_dim_zone": "home_zone",
         "courier_home_zone_id_to_dim_zone": "home_zone", "restaurant_zone_id_to_dim_zone": "zone"}
# design.md section 7: menu_items -> restaurants is deliberately not certified in v1 (ambiguous-path injection).
DROP_ROLES = {"menu_item_restaurant_id_to_restaurant"}
# Not groupable categories: AO typed every field categorical, including GeoJSON blobs and float coordinates.
NOT_CATEGORICAL = {"json", "jsonb", "double precision", "real", "numeric", "USER-DEFINED"}
NUMBER = {"smallint", "integer", "bigint"}
TIME_DIMS = {"order": ("placed_at", "placed_at_local"), "refund": ("refunded_at", "refunded_at_local")}
MEASURES = {
    "order": [{"name": "order_count", "agg": "count", "column": "order_id", "agg_time": "placed_at"},
              {"name": "delivered_count", "agg": "count", "column": "order_id", "agg_time": "placed_at",
               "filter": DELIVERED},
              {"name": "delivered_subtotal", "agg": "sum", "column": "subtotal_cents", "agg_time": "placed_at",
               "filter": DELIVERED},
              {"name": "delivered_fees", "agg": "sum", "column": "delivery_fee_cents", "agg_time": "placed_at",
               "filter": DELIVERED}],
    "refund": [{"name": "amount", "agg": "sum", "column": "amount_cents", "agg_time": "refunded_at"},
               {"name": "refund_count", "agg": "count", "column": "refund_id", "agg_time": "refunded_at"}],
}
NO_AO_METRICS = "AO export 2026-12-13 has no metrics key; definition from design.md section 7 and the golden catalog"
ORDER_ITEMS = {
    "name": "order_items", "table": "core.fct_order_items", "entity": "order_line",
    "primary_key": ["order_id", "line_no"],
    "owner": "ops-analytics", "status": "certified", "version": 1, "origin": "human",
    "origin_reason": "AO proposed key (order_id, line_number); line_number does not exist, verify rejected "
                     "no_constraint (declared fct_order_items_pkey (order_id, line_no)); its order and menu_item "
                     "edges were accepted by verify (fct_order_items_order_id_fkey, fct_order_items_menu_item_id_fkey)",
    "description": "One row per order line.",
    "relationships": [{"name": "order", "column": "order_id", "to": "order", "cardinality": "many_to_one"},
                      {"name": "menu_item", "column": "menu_item_id", "to": "menu_item", "cardinality": "many_to_one"}],
    "dimensions": [{"name": "placed_at", "column": "placed_at_local", "type": "time", "grains": TIME_GRAINS},
                   {"name": "region", "column": "region", "type": "categorical", "grains": []}],
    "measures": [{"name": "quantity", "agg": "sum", "column": "quantity", "agg_time": "placed_at"},
                 {"name": "line_total", "agg": "sum", "column": "line_total_cents", "agg_time": "placed_at"}],
}


def metric(name, kind, unit, owner, description, synonyms=(), **definition):
    return {"name": name, "type": kind, **definition, "unit": unit, "owner": owner, "status": "certified",
            "version": 1, "origin": "human", "origin_reason": NO_AO_METRICS, "description": description,
            "synonyms": list(synonyms)}


METRICS = [
    metric("orders", "simple", "count", "ops", "Every placed order, any status.", measure="order.order_count"),
    metric("delivered_orders", "simple", "count", "ops", "Orders delivered or refunded (a refunded order was "
           "delivered).", measure="order.delivered_count"),
    metric("gmv", "simple", "usd_cents", "finance", "Food subtotal of delivered orders, before fees, discounts, tips "
           "and refunds.", ["sales"], measure="order.delivered_subtotal"),
    metric("delivery_fees", "simple", "usd_cents", "finance", "Delivery fees of delivered orders.",
           measure="order.delivered_fees"),
    metric("items_ordered", "simple", "count", "ops", "Units on every placed line, any final status.",
           measure="order_items.quantity"),
    metric("ordered_item_value", "simple", "usd_cents", "finance", "Line totals of every placed line.",
           measure="order_items.line_total"),
    metric("refund_amount", "simple", "usd_cents", "finance", "Refunded amount by refund day (cash view).",
           measure="refund.amount"),
    metric("average_order_value", "ratio", "usd_cents", "finance", "gmv / delivered_orders.", ["aov"],
           numerator="order.delivered_subtotal", denominator="order.delivered_count"),
    metric("order_share", "derived", "ratio", "ops", "Delivered share of placed orders.",
           expr="delivered_orders / orders", metrics=["delivered_orders", "orders"]),
    metric("net_sales", "derived", "usd_cents", "finance", "gmv minus refunds on the same slice.",
           expr="gmv - refund_amount", metrics=["gmv", "refund_amount"]),
    metric("gmv_rolling_2d", "cumulative", "usd_cents", "finance", "gmv over the day and the day before.",
           measure="order.delivered_subtotal", window_days=2),
]


def run(*args: str) -> str:
    out = subprocess.run(["semlayer", *args], capture_output=True, text=True)
    print("$ semlayer", " ".join(args), "-> exit", out.returncode)
    if out.returncode:
        raise SystemExit(out.stderr)
    return out.stdout.strip()


os.environ["WH_LOADER_DSN"] = os.environ["WH_LOADER_DSN_HOST"]
os.environ["SEMANTIC_DIR"] = str(SEMANTIC)
print("commit", subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip())
shutil.rmtree(SEMANTIC / "models", ignore_errors=True)
(SEMANTIC / "metrics.yaml").unlink(missing_ok=True)
print("ao verify summary", json.loads(run("verify", EXPORT, "--out", str(DRAFTS)))["summary"])
for name, owner in AO_MODELS.items():
    print("certified", run("certify", f"model:{name}", "--owner", owner, "--drafts", str(DRAFTS)))

with psycopg.connect(os.environ["WH_LOADER_DSN"]) as conn:
    columns: dict[str, dict[str, str]] = {}
    for table, column, data_type in conn.execute(
            "select table_schema || '.' || table_name, column_name::text, data_type::text"
            " from information_schema.columns where table_schema = 'core'"):
        columns.setdefault(table, {})[column] = data_type
for path in sorted((SEMANTIC / "models").glob("*.yaml")):
    doc = yaml.safe_load(path.read_text())
    name = doc["name"]
    for r in doc["relationships"]:
        if r["name"] in ROLES:
            print(f"human edit {name}: role {r['name']} -> {ROLES[r['name']]}")
            r["name"] = ROLES[r["name"]]
    for r in [r for r in doc["relationships"] if r["name"] in DROP_ROLES]:
        print(f"human edit {name}: drop accepted edge {r['name']} (design.md section 7, not certified in v1)")
    doc["relationships"] = [r for r in doc["relationships"] if r["name"] not in DROP_ROLES]
    missing = [d["name"] for d in doc["dimensions"] if d["column"] not in columns[doc["table"]]]
    if missing:
        print(f"rejected dimensions {name}: column_missing {missing}")
    doc["dimensions"] = [d for d in doc["dimensions"] if d["column"] in columns[doc["table"]]]
    typed = {d["name"]: columns[doc["table"]][d["column"]] for d in doc["dimensions"]
             if columns[doc["table"]][d["column"]] in NOT_CATEGORICAL}
    if typed:
        print(f"rejected dimensions {name}: not_categorical {typed}")
    doc["dimensions"] = [d for d in doc["dimensions"] if d["name"] not in typed]
    # M3.2d: keys are join columns, not categories; they bloat the selector enums and the value index
    keys = [d["name"] for d in doc["dimensions"] if d["column"] in doc["primary_key"] or d["column"].endswith("_id")]
    if keys:
        print(f"human edit {name}: drop id/key dimensions {keys} (joins use relationships, not dimensions)")
    doc["dimensions"] = [d for d in doc["dimensions"] if d["name"] not in keys]
    for d in doc["dimensions"]:
        if columns[doc["table"]][d["column"]] in NUMBER:
            print(f"human edit {name}: {d['name']} categorical -> number "
                  f"({columns[doc['table']][d['column']]}; comparisons such as gt need it)")
            d["type"] = "number"
    if name in TIME_DIMS:
        dim, column = TIME_DIMS[name]
        print(f"human edit {name}: time dimension {dim} on {column} (AO marked no field is_time)")
        # AO also names the UTC column placed_at / refunded_at: replace by name and by column, never duplicate a name
        doc["dimensions"] = [d for d in doc["dimensions"] if column != d["column"] and d["name"] != dim] + [
            {"name": dim, "column": column, "type": "time", "grains": TIME_GRAINS}]
    if name in MEASURES:
        print(f"human edit {name}: measures {[m['name'] for m in MEASURES[name]]} (AO proposed no measures)")
        doc["measures"] = MEASURES[name]
    path.write_text(yaml.safe_dump(doc, sort_keys=False))
(SEMANTIC / "models" / "order_items.yaml").write_text(yaml.safe_dump(ORDER_ITEMS, sort_keys=False))
print("human model order_items:", ORDER_ITEMS["origin_reason"])
(SEMANTIC / "metrics.yaml").write_text(yaml.safe_dump({"metrics": METRICS}, sort_keys=False))
print("human metrics", [m["name"] for m in METRICS])
print("check", run("check"))
certified = json.loads(run("verify", "--certified"))
print("verify --certified summary", certified["summary"])
for v in certified["verdicts"]:
    print("certified verdict", v["object_kind"], v["name"], v["verdict"], v["reason"], json.dumps(v["evidence"]))
