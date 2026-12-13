import pytest
from hypothesis import given, settings
from strategies import fan_out_specs, key_of, specs

from semlayer.model import SpecError

CASES = settings(max_examples=2_500, deadline=None)
THREE = ["gmv", "ordered_item_value", "refund_amount"]


@CASES
@given(spec=specs)
def test_no_duplicate_group_key_tuple(run, spec):
    keys = [key_of(row, spec["metrics"]) for row in run(spec)]
    assert len(keys) == len(set(keys))


@CASES
@given(spec=specs)
def test_groups_sum_to_the_ungrouped_total(run, spec):
    total = run({**spec, "group_by": []})
    grouped = run(spec)
    for metric in spec["metrics"]:
        assert sum(row[metric] or 0 for row in grouped) == ((total[0][metric] or 0) if total else 0)


@CASES
@given(spec=fan_out_specs)
def test_fan_out_spec_is_rejected_never_multiplied(run, spec):
    with pytest.raises(SpecError) as err:
        run(spec)
    assert err.value.kind == "unreachable"


def test_example_three_models_by_restaurant_with_null_key(run):
    rows = run({"metrics": THREE, "group_by": ["restaurant__name"]})
    assert {r["restaurant__name"]: (r["gmv"], r["ordered_item_value"], r["refund_amount"]) for r in rows} == {
        "Taqueria": (16500, 18900, 600), "Pho Place": (14700, 15800, 1200), None: (5600, 5600, 400)}
    assert len(rows) == 3


def test_example_line_level_metric_by_line_level_dimension_is_accepted(run):
    rows = run({"metrics": ["ordered_item_value"], "group_by": ["menu_item__category"]})
    assert {r["category"]: r["ordered_item_value"] for r in rows} == {"tacos": 21800, "soup": 18500}


def test_example_order_level_fee_by_line_level_dimension_is_rejected(run):
    with pytest.raises(SpecError) as err:
        run({"metrics": ["delivery_fees"], "group_by": ["menu_item__category"]})
    assert err.value.kind == "unreachable"
