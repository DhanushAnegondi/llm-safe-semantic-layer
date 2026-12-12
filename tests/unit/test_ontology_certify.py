from dataclasses import replace

import pytest
import yaml

from semlayer.ontology.certify import CertifyRefused, certify, digest
from semlayer.ontology.verify import Verdict, VerifyReport

ORDERS_DRAFT = {
    "name": "orders", "table": "core.fct_orders", "entity": "orders", "primary_key": ["order_id"], "owner": "",
    "status": "draft", "version": 0, "origin": "auto-ontology", "origin_reason": None, "description": "Orders",
    "relationships": [
        {"name": "orders_to_customers", "column": "customer_id", "to": "customers", "cardinality": None},
        {"name": "orders_to_couriers", "column": "customer_id", "to": "couriers", "cardinality": None},
        {"name": "orders_to_zones", "column": "delivery_zone_id", "to": "zones", "cardinality": None},
    ],
    "dimensions": [{"name": "status", "column": "status", "type": "categorical", "grains": []}],
    "measures": [
        {"name": "gmv", "agg": "sum", "column": "subtotal_cents", "agg_time": "placed_at",
         "filter": [{"column": "status", "op": "eq", "value": "delivered"}]},
        {"name": "revenue", "agg": "sum", "column": "total_cents", "agg_time": "placed_at", "filter": []},
    ],
}
GMV_DRAFT = {"name": "gmv", "type": "simple", "owner": "", "status": "draft", "version": 0, "origin": "auto-ontology",
             "origin_reason": None, "unit": "", "description": "Delivered food subtotal", "synonyms": [],
             "measure": "orders.gmv", "numerator": None, "denominator": None, "expr": None, "metrics": [],
             "window_days": None}


def v(kind, name, verdict, reason=None, **evidence):
    return Verdict(kind, name, verdict, reason, evidence)


REPORT = VerifyReport(
    verdicts=(
        v("key", "orders", "accepted"),
        v("key", "weather_hourly", "rejected", "no_constraint"),
        v("relationship", "orders.orders_to_customers", "accepted", cardinality="many_to_one"),
        v("relationship", "orders.orders_to_couriers", "rejected", "orphans"),
        v("relationship", "orders.orders_to_zones", "proposed", cardinality="many_to_one"),
        v("metric", "gmv", "accepted", measure="orders.gmv"),
        v("metric", "revenue", "rejected", "no_reference", measure="orders.revenue"),
        v("key", "zones", "agrees"),
        v("relationship", "orders.orders_to_restaurants", "agrees"),
    ),
    summary={},
)
HUMAN_ORDERS = ORDERS_DRAFT | {"status": "certified", "version": 3, "origin": "human", "owner": "ops",
                               "origin_reason": "hand-written by ops", "relationships": [], "measures": []}


@pytest.fixture
def dirs(tmp_path):
    drafts, semantic, reference = tmp_path / "drafts", tmp_path / "semantic", tmp_path / "golden" / "reference"
    drafts.mkdir()
    reference.mkdir(parents=True)
    (drafts / "orders.yaml").write_text(yaml.safe_dump(ORDERS_DRAFT))
    (drafts / "metrics.yaml").write_text(yaml.safe_dump({"metrics": [GMV_DRAFT]}))
    report = replace(REPORT, drafts_sha256={p.name: digest(p) for p in drafts.glob("*.yaml")})
    return drafts, semantic, reference, report


def run(dirs, ref, **kw):
    drafts, semantic, reference, report = dirs
    return certify(ref, report, drafts, semantic, kw.pop("owner", "ops-analytics"), reference, **kw)


def write_certified(semantic, doc):
    (semantic / "models").mkdir(parents=True, exist_ok=True)
    (semantic / "models" / "orders.yaml").write_text(yaml.safe_dump(doc))


def test_human_model_or_metric_is_never_overwritten(dirs):
    _, semantic, reference, _ = dirs
    write_certified(semantic, HUMAN_ORDERS)
    with pytest.raises(CertifyRefused, match="human"):
        run(dirs, "model:orders")
    (reference / "gmv.sql").write_text("select 1")
    (reference.parent / "values.yaml").write_text(yaml.safe_dump([{"metric": "gmv", "slice": "all", "value": 1}]))
    (semantic / "metrics.yaml").write_text(yaml.safe_dump({"metrics": [GMV_DRAFT | {"origin": "human"}]}))
    with pytest.raises(CertifyRefused, match="human"):
        run(dirs, "metric:gmv", owner="finance")
    assert yaml.safe_load((semantic / "models" / "orders.yaml").read_text()) == HUMAN_ORDERS


def test_agrees_is_refused_as_already_certified(dirs):
    write_certified(dirs[1], HUMAN_ORDERS)
    for ref in ("model:zones", "relationship:orders.orders_to_restaurants"):
        with pytest.raises(CertifyRefused, match="already certified"):
            run(dirs, ref)


def test_relationship_certify_leaves_the_model_origin_alone(dirs):
    write_certified(dirs[1], HUMAN_ORDERS)
    doc = yaml.safe_load(run(dirs, "relationship:orders.orders_to_customers").read_text())
    assert doc == HUMAN_ORDERS | {"version": 4, "relationships": [
        {"name": "orders_to_customers", "column": "customer_id", "to": "customers", "cardinality": "many_to_one"}]}


def test_refuses_when_drafts_changed_after_verify(dirs):
    drafts = dirs[0]
    (drafts / "orders.yaml").write_text(yaml.safe_dump(ORDERS_DRAFT | {"table": "core.no_such_table"}))
    with pytest.raises(CertifyRefused, match="changed"):
        run(dirs, "model:orders")


def test_model_certified_with_only_accepted_edges_and_measures_and_version_bumps(dirs):
    path = run(dirs, "model:orders")
    assert path == dirs[1] / "models" / "orders.yaml"
    doc = yaml.safe_load(path.read_text())
    assert (doc["status"], doc["origin"], doc["owner"], doc["version"]) == ("certified", "auto-ontology",
                                                                           "ops-analytics", 1)
    assert doc["relationships"] == [
        {"name": "orders_to_customers", "column": "customer_id", "to": "customers", "cardinality": "many_to_one"}
    ]
    assert [m["name"] for m in doc["measures"]] == ["gmv"]
    assert yaml.safe_load(run(dirs, "model:orders").read_text())["version"] == 2


def test_refuses_rejected_unknown_and_unreviewed_proposed(dirs):
    for ref in ("relationship:orders.orders_to_couriers", "model:weather_hourly", "metric:revenue", "model:nope"):
        with pytest.raises(CertifyRefused):
            run(dirs, ref)
    run(dirs, "model:orders")
    with pytest.raises(CertifyRefused):
        run(dirs, "relationship:orders.orders_to_zones")
    with pytest.raises(CertifyRefused):
        run(dirs, "relationship:orders.orders_to_zones", reviewed_by="ana")


def test_reviewed_proposed_relationship_lands_with_reason(dirs):
    run(dirs, "model:orders")
    path = run(dirs, "relationship:orders.orders_to_zones", reviewed_by="ana",
               origin_reason="zone FK missing by design")
    doc = yaml.safe_load(path.read_text())
    assert doc["version"] == 2
    assert doc["relationships"][-1] == {"name": "orders_to_zones", "column": "delivery_zone_id", "to": "zones",
                                        "cardinality": "many_to_one"}
    assert doc["origin_reason"] is None


def test_relationship_needs_a_certified_model(dirs):
    with pytest.raises(CertifyRefused):
        run(dirs, "relationship:orders.orders_to_zones", reviewed_by="ana", origin_reason="r")


def test_metric_needs_reference_sql_and_values_row(dirs):
    _, semantic, reference, _ = dirs
    with pytest.raises(CertifyRefused):
        run(dirs, "metric:gmv", owner="finance")
    (reference / "gmv.sql").write_text("select 1")
    with pytest.raises(CertifyRefused):
        run(dirs, "metric:gmv", owner="finance")
    (reference.parent / "values.yaml").write_text(yaml.safe_dump([{"metric": "gmv", "slice": "all", "value": 3000}]))
    path = run(dirs, "metric:gmv", owner="finance")
    assert path == semantic / "metrics.yaml"
    (gmv,) = yaml.safe_load(path.read_text())["metrics"]
    assert (gmv["name"], gmv["status"], gmv["owner"], gmv["version"], gmv["origin"]) == (
        "gmv", "certified", "finance", 1, "auto-ontology")
