import dataclasses
import hashlib
import shutil
from pathlib import Path

import pytest
import sqlglot
from sqlglot import exp

from semlayer import compiler as compiler_module
from semlayer.catalog import load_catalog
from semlayer.compiler import compile
from semlayer.graph import build_graph
from semlayer.model import SpecError
from semlayer.spec import from_json
from semlayer.validate import validate

FIXTURE = Path(__file__).parent / "fixtures" / "semantic"
CATALOG = load_catalog(FIXTURE)
GRAPH = build_graph(CATALOG)
CERTIFIED_TABLES = {m.table.split(".")[1] for m in CATALOG.models.values()}


def compiled(obj: dict, dialect: str = "postgres", catalog=CATALOG):
    return compile(validate(from_json(obj), catalog, GRAPH, None), catalog, dialect)


def tree(obj: dict) -> exp.Select:
    return sqlglot.parse_one(compiled(obj).sql, dialect="postgres")


def ctes(select: exp.Select) -> dict[str, exp.Expression]:
    return {cte.alias: cte.this for cte in select.find_all(exp.CTE)}


def tables_of(node: exp.Expression) -> set[str]:
    return {t.name for t in node.find_all(exp.Table)}


def test_fanout_order_fee_by_item_dimension_never_joins_items():
    select = tree({"metrics": ["delivery_fees", "ordered_item_value"], "group_by": ["restaurant__name"]})
    fact_ctes = {name: tables_of(body) for name, body in ctes(select).items() if tables_of(body) & CERTIFIED_TABLES}
    assert sorted(fact_ctes.values(), key=sorted) == [
        {"dim_restaurant", "fct_order_items", "fct_orders"},
        {"dim_restaurant", "fct_orders"},
    ]


def test_chasm_combines_with_union_all_and_max_never_full_join():
    sql = compiled({"metrics": ["gmv", "refund_amount", "ordered_item_value"], "group_by": ["restaurant__name"]}).sql
    select = sqlglot.parse_one(sql, dialect="postgres")
    assert len(list(select.find_all(exp.Union))) == 2
    assert all(not u.args.get("distinct") for u in select.find_all(exp.Union))
    assert not [j for j in select.find_all(exp.Join) if j.side == "FULL"]
    assert {m.this.name for m in select.find_all(exp.Max)} == {
        "orders__delivered_subtotal", "refunds__amount", "order_items__line_total"
    }


def test_single_model_has_no_combine_step():
    select = tree({"metrics": ["gmv", "delivered_orders"], "group_by": ["restaurant__name"]})
    assert not list(select.find_all(exp.Union)) and not list(select.find_all(exp.Max))


def test_measure_population_filter_is_a_case_inside_the_aggregate():
    sql = compiled({"metrics": ["gmv", "orders"]}).sql
    population = "CASE WHEN \"orders\".\"status\" IN ('delivered', 'refunded') THEN \"orders\".\"subtotal_cents\" END"
    assert f"SUM({population})" in sql
    assert "COUNT(\"orders\".\"order_id\")" in sql


def test_ratio_recomputed_from_parts_at_target_grain():
    select = tree({"metrics": ["average_order_value"], "group_by": ["delivery_zone__region"]})
    assert not list(select.find_all(exp.Avg))
    div = next(select.find_all(exp.Div))
    assert div.this.find(exp.Cast) and div.this.find(exp.Column).name == "orders__delivered_subtotal"
    nullif = div.expression.find(exp.Nullif)
    assert nullif.this.name == "orders__delivered_count"


def test_metric_filter_after_aggregation_dimension_filter_before():
    select = tree({
        "metrics": ["gmv"], "group_by": ["restaurant__name"],
        "filters": [{"dimension": "status", "op": "eq", "values": ["delivered"]}],
        "metric_filters": [{"metric": "gmv", "op": "gt", "value": 1000}],
    })
    outer_where = select.args["where"]
    assert outer_where.find(exp.GT).this.name == "gmv"
    model_cte = ctes(select)["orders"]
    assert model_cte.args["where"].find(exp.EQ).this.name == "status"
    assert model_cte.args.get("having") is None
    assert not model_cte.find(exp.GT)


def test_order_by_and_limit_rendered_from_validated_enums():
    select = tree({
        "metrics": ["gmv"], "group_by": ["delivery_zone__region"],
        "order_by": [{"field": "gmv", "direction": "desc"}], "limit": 7,
    })
    order = select.args["order"].expressions
    assert [(o.this.name, bool(o.args.get("desc"))) for o in order] == [("gmv", True), ("delivery_zone__region", False)]
    assert select.args["limit"].expression.to_py() == 7


def test_time_range_and_metric_time_use_each_measures_agg_time():
    sql = compiled({
        "metrics": ["gmv", "refund_amount"], "group_by": ["metric_time__day"],
        "time_range": {"start": "2026-12-01", "end": "2026-12-08"},
    }).sql
    assert "DATE_TRUNC('DAY', \"orders\".\"placed_at_local\")" in sql
    assert "DATE_TRUNC('DAY', \"refunds\".\"refunded_at_local\")" in sql
    assert "\"refunds\".\"refunded_at_local\" < CAST('2026-12-08' AS DATE)" in sql


def test_cumulative_widens_the_scan_and_filters_outside():
    select = tree({
        "metrics": ["gmv_rolling_2d"], "group_by": ["metric_time__day"],
        "time_range": {"start": "2026-12-02", "end": "2026-12-04"},
    })
    assert "CAST('2026-12-01' AS DATE)" in ctes(select)["orders"].sql("postgres")
    assert select.find(exp.Window) is not None
    assert "'2026-12-02'" in select.args["where"].sql("postgres")


def test_derived_metric_coalesces_its_parts():
    sql = compiled({"metrics": ["net_sales"], "group_by": ["restaurant__name"]}).sql
    assert 'COALESCE("orders__delivered_subtotal", 0) - COALESCE("refunds__amount", 0) AS "net_sales"' in sql


def test_hostile_value_render():
    hostile = "it's\\; drop table core.fct_orders; --"
    sql = compiled({"metrics": ["gmv"], "filters": [{"dimension": "status", "op": "eq", "values": [hostile]}]}).sql
    statements = sqlglot.parse(sql, dialect="postgres")
    assert len(statements) == 1
    literals = [lit.this for lit in statements[0].find_all(exp.Literal) if lit.is_string]
    assert hostile in literals


def test_every_table_is_certified_or_a_cte():
    select = tree({"metrics": ["gmv", "refund_amount", "items_ordered"], "group_by": ["zone__region"]})
    assert tables_of(select) <= CERTIFIED_TABLES | set(ctes(select))


def test_compiled_stamp():
    result = compiled({"metrics": ["average_order_value", "gmv"]})
    assert result.metric_versions == {"average_order_value": 2, "gmv": 3}
    assert result.sql_sha256 == hashlib.sha256(result.sql.encode()).hexdigest()
    assert result.definitions_version == CATALOG.definitions_version


def test_compile_cache_keyed_by_normalized_spec_and_definitions_version():
    first = compiled({"metrics": ["gmv", "refund_amount"], "group_by": ["restaurant__zone__region"]})
    again = compiled({"metrics": ["REFUND_AMOUNT", "gmv"], "group_by": ["zone__region"]})
    assert again == first
    bumped = dataclasses.replace(CATALOG, definitions_version="sha256:other")
    other = compiled({"metrics": ["gmv", "refund_amount"], "group_by": ["zone__region"]}, catalog=bumped)
    assert other.definitions_version != first.definitions_version and other.sql == first.sql


def test_bigquery_render_parses():
    result = compiled({"metrics": ["gmv", "refund_amount"], "group_by": ["restaurant__name", "metric_time__week"]},
                      "bigquery")
    assert sqlglot.parse_one(result.sql, dialect="bigquery").find(exp.Union) is not None


def test_cumulative_unsupported_on_bigquery():
    with pytest.raises(SpecError) as caught:
        compiled({"metrics": ["gmv_rolling_2d"], "group_by": ["metric_time__day"],
                  "time_range": {"start": "2026-12-01", "end": "2026-12-03"}}, "bigquery")
    assert caught.value.kind == "unsupported_for_dialect"


def test_cache_never_serves_a_metric_the_catalog_does_not_certify():
    with_drafts = load_catalog(FIXTURE, frozenset({"certified", "draft"}))
    compile(from_json({"metrics": ["draft_metric"]}), with_drafts)
    with pytest.raises(SpecError) as caught:
        compile(from_json({"metrics": ["draft_metric"]}), CATALOG)
    assert caught.value.kind == "unknown_name"


def test_cache_keys_the_canonical_spec_and_hands_out_copies():
    first = compile(from_json({"metrics": ["gmv", "orders"], "group_by": ["DELIVERY_ZONE__REGION"]}), CATALOG)
    first.metric_versions["gmv"] = 99
    cached = len(compiler_module._cache)
    again = compile(from_json({"metrics": ["orders", "gmv"], "group_by": ["delivery_zone__region"]}), CATALOG)
    assert again.sql == first.sql and again.metric_versions == {"gmv": 3, "orders": 1}
    assert len(compiler_module._cache) == cached


def test_derived_division_is_numeric_and_null_on_zero():
    sql = compiled({"metrics": ["order_share"], "group_by": ["restaurant__name"]}).sql
    assert ('CAST(COALESCE("orders__delivered_count", 0) AS DECIMAL) / NULLIF(COALESCE("orders__order_count", 0), 0)'
            in sql)


def test_ne_and_not_in_keep_null_keys():
    ne = compiled({"metrics": ["orders"], "filters": [{"dimension": "status", "op": "ne", "values": ["x"]}]}).sql
    assert "\"orders\".\"status\" IS DISTINCT FROM 'x'" in ne
    not_in = {"dimension": "status", "op": "not_in", "values": ["x"]}
    assert "OR \"orders\".\"status\" IS NULL" in compiled({"metrics": ["orders"], "filters": [not_in]}).sql


def test_cumulative_reads_a_day_spine():
    sql = compiled({"metrics": ["gmv_rolling_2d"], "group_by": ["metric_time__day"],
                    "time_range": {"start": "2026-12-02", "end": "2026-12-05"}}).sql
    assert "GENERATE_SERIES(CAST(CAST('2026-12-01' AS DATE) AS TIMESTAMP), CAST(CAST('2026-12-04' AS DATE)" in sql


def test_catalog_rejects_two_dimensions_with_the_same_name_in_one_model(tmp_path):
    copy = tmp_path / "semantic"
    shutil.copytree(FIXTURE, copy)
    orders = copy / "models" / "orders.yaml"
    orders.write_text(orders.read_text().replace(
        "  - {name: status, column: status, type: categorical}\n",
        "  - {name: status, column: status, type: categorical}\n"
        "  - {name: placed_at, column: placed_at, type: time, grains: [day]}\n"))
    with pytest.raises(ValueError, match="orders: duplicate dimension placed_at"):
        load_catalog(copy)
