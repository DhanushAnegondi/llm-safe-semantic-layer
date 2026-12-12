from pathlib import Path

from semlayer.model import DimensionDef, FilterDef, MeasureDef, RelationshipDef
from semlayer.ontology.convert import ossie_to_drafts

FIXTURES = Path(__file__).parents[1] / "fixtures" / "ossie"


def by_name(items):
    return {i.name: i for i in items}


def test_real_sales_export_maps_datasets_fields_and_relationships():
    models, metrics, verdicts = ossie_to_drafts((FIXTURES / "sales.ossie.yaml").read_text())
    models = by_name(models)
    orders, customers = models["orders"], models["customers"]

    assert orders.table == "public.orders"
    assert orders.primary_key == ("order_id",)
    assert (orders.status, orders.origin, orders.version) == ("draft", "auto-ontology", 0)
    assert orders.dimensions == (
        DimensionDef("order_id", "order_id", "categorical", ()),
        DimensionDef("customer_id", "customer_id", "categorical", ()),
        DimensionDef("order_date", "order_date", "time", ("hour", "day", "week", "month")),
    )
    assert customers.dimensions[1] == DimensionDef("customer_name", "name", "categorical", ())
    assert orders.relationships == (RelationshipDef("orders_to_customers", "customer_id", "customers", None),)
    assert customers.relationships == ()

    assert metrics == []
    got = {(v.object_kind, v.name, v.verdict, v.reason) for v in verdicts}
    assert got == {
        ("dimension", "orders.net_total", "rejected", "expression_field"),
        ("metric", "revenue_per_customer", "rejected", "unconvertible_sql"),
    }


def test_simple_sum_becomes_measure_and_metric_anything_else_is_rejected():
    models, metrics, verdicts = ossie_to_drafts((FIXTURES / "foodflow.ossie.yaml").read_text())
    models = by_name(models)
    metrics = by_name(metrics)

    assert set(metrics) == {"gmv", "revenue", "refund_amount"}
    gmv = metrics["gmv"]
    assert (gmv.type, gmv.measure, gmv.status) == ("simple", "orders.gmv", "draft")
    measures = by_name(models["orders"].measures)
    assert measures["gmv"] == MeasureDef(
        "gmv", "sum", "subtotal_cents", "placed_at", (FilterDef("status", "eq", "delivered"),)
    )
    assert measures["revenue"] == MeasureDef("revenue", "sum", "total_cents", "placed_at", ())
    assert by_name(models["refunds"].measures)["refund_amount"].column == "amount_cents"

    refunds_rel = by_name(models["refunds"].relationships)["refunds_to_orders"]
    assert refunds_rel.cardinality == "one_to_one"

    rejected = {(v.name, v.reason) for v in verdicts}
    assert rejected == {
        ("orders.net_subtotal", "expression_field"),
        ("avg_basket", "unconvertible_sql"),
        ("orders_by_status", "unconvertible_sql"),
    }
    assert all(v.verdict == "rejected" and v.evidence["sql"] for v in verdicts if v.object_kind == "metric")
