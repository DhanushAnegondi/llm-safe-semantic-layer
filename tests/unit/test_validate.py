from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from semlayer.catalog import load_catalog
from semlayer.graph import build_graph
from semlayer.model import Filter, OrderBy, SpecError, TimeRange
from semlayer.spec import cache_key, from_json
from semlayer.validate import validate

FIXTURE = Path(__file__).parent / "fixtures" / "semantic"
CATALOG = load_catalog(FIXTURE)
GRAPH = build_graph(CATALOG)


class StatusValues:
    known = ("cancelled", "delivered", "refunded", "rejected")

    def canonical(self, dimension: str, value: str) -> str | None:
        return value.lower() if dimension == "orders.status" and value.lower() in self.known else None

    def nearest(self, dimension: str, value: str, n: int = 3) -> list[str]:
        return ["delivered"]


def check(obj: dict, values=None):
    return validate(from_json(obj), CATALOG, GRAPH, values)


def kind_of(obj: dict, values=None) -> str:
    with pytest.raises(SpecError) as caught:
        check(obj, values)
    return caught.value.kind


def test_fanout_dimension_unreachable():
    assert kind_of({"metrics": ["delivery_fees"], "group_by": ["menu_item__category"]}) == "unreachable"


def test_dimension_must_reach_every_requested_model():
    assert kind_of({"metrics": ["gmv", "items_ordered"], "group_by": ["category"]}) == "unreachable"


def test_bare_region_is_ambiguous_with_options():
    with pytest.raises(SpecError) as caught:
        check({"metrics": ["gmv"], "group_by": ["region"]})
    assert caught.value.kind == "ambiguous"
    assert caught.value.options == ("customer__home_zone__region", "delivery_zone__region", "restaurant__zone__region")


def test_hostile_spec():
    assert kind_of({"metrics": ["gmv"], "order_by": [{"field": "pg_sleep(9)", "direction": "asc"}]}) == "bad_order_by"
    assert kind_of({"metrics": ["gmv"], "order_by": [{"field": "gmv", "direction": "sideways"}]}) == "bad_order_by"
    nul = {"metrics": ["gmv"], "filters": [{"dimension": "status", "op": "eq", "values": ["deliv\x00ered"]}]}
    assert kind_of(nul) == "bad_filter_value"
    assert kind_of({"metrics": ["gmv"], "limit": 100000}) == "bad_limit"
    assert kind_of({"metrics": ["gmv"], "limit": 0}) == "bad_limit"
    gt_status = {"metrics": ["gmv"], "filters": [{"dimension": "status", "op": "gt", "values": ["a"]}]}
    assert kind_of(gt_status) == "bad_operator"


def test_unknown_and_uncertified_names():
    assert kind_of({"metrics": ["adjusted_gross_margin"]}) == "unknown_name"
    assert kind_of({"metrics": ["draft_metric"]}) == "unknown_name"
    assert kind_of({"metrics": ["gmv"], "group_by": ["colour"]}) == "unknown_name"
    assert kind_of({"metrics": ["gmv"], "sql": "select 1"}) == "unknown_name"


def test_metric_filter_must_name_a_requested_metric():
    spec = {"metrics": ["gmv"], "metric_filters": [{"metric": "refund_amount", "op": "gt", "value": 1}]}
    assert kind_of(spec) == "bad_metric_filter"
    assert kind_of({"metrics": ["gmv"], "metric_filters": [{"metric": "gmv", "op": "in", "value": 1}]}) == (
        "bad_metric_filter"
    )


def test_grain_rules():
    assert kind_of({"metrics": ["gmv"], "group_by": ["metric_time__hour"]}) == "bad_grain"
    assert kind_of({"metrics": ["gmv_rolling_2d"], "group_by": ["metric_time__week"]}) == "bad_cumulative"
    assert kind_of({"metrics": ["gmv"], "group_by": ["placed_at"]}) == "bad_grain"


def test_filter_shapes_and_typed_values():
    between_one = {"metrics": ["gmv"], "filters": [{"dimension": "distance_m", "op": "between", "values": ["1"]}]}
    assert kind_of(between_one) == "bad_filter_shape"
    eq_two = {"metrics": ["gmv"], "filters": [{"dimension": "status", "op": "eq", "values": ["a", "b"]}]}
    assert kind_of(eq_two) == "bad_filter_shape"
    not_number = {"metrics": ["gmv"], "filters": [{"dimension": "distance_m", "op": "gt", "values": ["far"]}]}
    assert kind_of(not_number) == "bad_filter_value"
    bad_bool = {"metrics": ["gmv"], "filters": [{"dimension": "is_active", "op": "eq", "values": ["yes"]}]}
    assert kind_of(bad_bool) == "bad_filter_value"
    assert kind_of({"metrics": ["gmv"], "time_range": {"start": "2026-12-05", "end": "2026-12-01"}}) == (
        "bad_filter_value"
    )


def test_categorical_values_rewritten_to_canonical_or_rejected_with_nearest():
    spec = check(
        {"metrics": ["gmv"], "filters": [{"dimension": "status", "op": "in", "values": ["Refunded", "DELIVERED"]}]},
        StatusValues(),
    )
    assert spec.filters == (Filter("status", "in", ("delivered", "refunded")),)
    with pytest.raises(SpecError) as caught:
        check({"metrics": ["gmv"], "filters": [{"dimension": "status", "op": "eq", "values": ["delivred"]}]},
              StatusValues())
    assert (caught.value.kind, caught.value.options) == ("bad_filter_value", ("delivered",))


def test_normalize_rewrites_references_sorts_and_defaults():
    long_form = check({"metrics": ["refund_amount", "GMV"], "group_by": ["RESTAURANT__ZONE__REGION"]})
    short_form = check({"metrics": ["gmv", "refund_amount"], "group_by": ["zone__region"]})
    assert long_form == short_form
    assert short_form.metrics == ("gmv", "refund_amount")
    assert short_form.group_by == ("zone__region",)
    assert short_form.order_by == (OrderBy("zone__region", "asc"),)
    assert kind_of({"metrics": ["gmv"], "group_by": ["order__restaurant__name"]}) == "unreachable"
    assert short_form.limit == 1000
    assert check({"metrics": ["gmv"], "group_by": ["restaurant__zone__region"]}).group_by == ("zone__region",)


def test_from_json_types_values():
    spec = from_json({
        "metrics": ["gmv"], "metric_filters": [{"metric": "gmv", "op": "gt", "value": 100000}],
        "time_range": {"start": "2026-11-12", "end": "2026-12-12"}, "limit": None,
    })
    assert spec.metric_filters[0].value == Decimal(100000)
    assert spec.time_range == TimeRange(date(2026, 11, 12), date(2026, 12, 12))
    assert spec.limit == 1000


def test_cache_key_depends_on_spec_version_and_dialect():
    spec = check({"metrics": ["gmv"]})
    key = cache_key(spec, "sha256:a", "postgres")
    assert key == cache_key(check({"metrics": ["GMV"]}), "sha256:a", "postgres")
    assert len({key, cache_key(spec, "sha256:b", "postgres"), cache_key(spec, "sha256:a", "bigquery")}) == 3


CUMULATIVE_RANGE = {"start": "2026-12-02", "end": "2026-12-05"}


@pytest.mark.parametrize("spec", [
    {"metrics": ["gmv_rolling_2d"], "group_by": ["metric_time__day", "metric_time__month"],
     "time_range": CUMULATIVE_RANGE},
    {"metrics": ["gmv_rolling_2d"], "group_by": ["metric_time__day", "restaurant__name"],
     "time_range": CUMULATIVE_RANGE},
    {"metrics": ["gmv_rolling_2d"], "group_by": ["metric_time__day"]},
    {"metrics": ["gmv_rolling_2d"], "time_range": CUMULATIVE_RANGE},
])
def test_cumulative_needs_time_range_and_day_only(spec):
    assert kind_of(spec) == "bad_cumulative"


def test_time_filter_takes_business_dates_only():
    for text in ("2026-12-02T00:00:00Z", "2026-12-02T08:00", "2026-12-02 00:00+00:00"):
        with pytest.raises(SpecError) as caught:
            check({"metrics": ["orders"], "filters": [{"dimension": "placed_at", "op": "gte", "values": [text]}]})
        assert caught.value.kind == "bad_filter_value" and "time_range" in caught.value.message
    assert check({"metrics": ["orders"], "filters": [{"dimension": "placed_at", "op": "gte",
                                                    "values": ["2026-12-02"]}]}).filters


@pytest.mark.parametrize("text", ["NaN", "Infinity", "-Infinity", "sNaN"])
def test_non_finite_numbers_rejected(text):
    assert kind_of({"metrics": ["gmv"], "metric_filters": [{"metric": "gmv", "op": "gt", "value": text}]}) == (
        "bad_metric_filter"
    )
    assert kind_of({"metrics": ["gmv"], "filters": [{"dimension": "distance_m", "op": "gt", "values": [text]}]}) == (
        "bad_filter_value"
    )


def test_certified_catalog_types_numbers_and_certifies_no_id_dimension():
    certified = load_catalog(Path(__file__).parents[2] / "semantic")
    # q101 by hand: fct_orders.distance_m is an integer column, so "more than 5000 meters" is a gt filter
    spec = validate(from_json({"metrics": ["delivered_orders"], "filters": [
        {"dimension": "distance_m", "op": "gt", "values": ["5000"]}]}), certified, build_graph(certified), None)
    assert spec.filters[0].op == "gt"
    ids = [f"{m.name}.{d.name}" for m in certified.models.values() for d in m.dimensions
           if d.column.endswith("_id") or d.column in m.primary_key]
    assert ids == []
