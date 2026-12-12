import json
import types
from pathlib import Path

import pytest

from semlayer.catalog import load_catalog
from semlayer.compiler import compile
from semlayer.graph import build_graph
from semlayer.model import SpecError
from semlayer.selector.select import select
from semlayer.selector.values import DbValueIndex
from semlayer.spec import from_json
from semlayer.validate import validate

CATALOG = load_catalog(Path(__file__).parent / "fixtures" / "semantic")
INDEX = DbValueIndex({"zones.region": ["northeast", "northwest", "southeast", "southwest"],
                      "orders.status": ["placed", "delivered", "cancelled", "refunded"]})


class OneReply:
    def __init__(self, obj):
        self.obj, self.calls, self.messages = obj, 0, self

    def create(self, **kwargs):
        self.calls += 1
        usage = types.SimpleNamespace(input_tokens=1, output_tokens=1)
        block = types.SimpleNamespace(type="text", text=json.dumps(self.obj))
        return types.SimpleNamespace(content=[block], stop_reason="end_turn", usage=usage, _request_id="r")


def region_filter(value):
    return {"action": "query", "clarification": None, "metrics": ["orders"], "group_by": [],
            "filters": [{"dimension": "delivery_zone__region", "op": "eq", "values": [value]}],
            "metric_filters": [], "time_range": None, "order_by": [], "limit": None}


def test_canonical_is_case_insensitive_exact_and_nearest_uses_difflib():
    assert INDEX.canonical("zones.region", "NorthEast") == "northeast"
    assert INDEX.canonical("zones.region", "north") is None
    assert INDEX.canonical("cuisine", "thai") is None
    assert INDEX.nearest("zones.region", "nrtheast", n=1) == ["northeast"]


def test_orders_in_northeast_filters_on_the_stored_value():
    sel = select("orders in Northeast", CATALOG, build_graph(CATALOG), OneReply(region_filter("Northeast")),
                 "claude-haiku-5-5", INDEX)
    assert sel.action == "query"
    sql = compile(sel.spec, CATALOG).sql
    assert "= 'northeast'" in sql and "Northeast" not in sql


def test_unknown_value_asks_back_with_nearest_values():
    client = OneReply(region_filter("Northest"))
    sel = select("orders in Northest", CATALOG, build_graph(CATALOG), client, "claude-haiku-5-5", INDEX)
    assert sel.action == "ask_back" and client.calls == 1
    assert "northeast" in sel.message and "northwest" in sel.message


def test_values_are_scoped_to_the_model_that_owns_the_dimension():
    index = DbValueIndex({"restaurants.name": ["Taqueria"], "menu_items.name": ["Burrito"]})
    spec = from_json({"metrics": ["orders"], "filters": [{"dimension": "restaurant__name", "op": "eq",
                                                          "values": ["burrito"]}]})
    with pytest.raises(SpecError) as caught:
        validate(spec, CATALOG, build_graph(CATALOG), index)
    assert caught.value.kind == "bad_filter_value"
    ok = from_json({"metrics": ["orders"], "filters": [{"dimension": "restaurant__name", "op": "eq",
                                                        "values": ["taqueria"]}]})
    assert validate(ok, CATALOG, build_graph(CATALOG), index).filters[0].values == ("Taqueria",)
