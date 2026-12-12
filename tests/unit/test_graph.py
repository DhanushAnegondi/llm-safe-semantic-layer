import dataclasses
import shutil
from pathlib import Path

import pytest

from semlayer.catalog import load_catalog
from semlayer.graph import build_graph, paths, references, resolve
from semlayer.model import Catalog, RelationshipDef, SpecError

FIXTURE = Path(__file__).parent / "fixtures" / "semantic"
CATALOG = load_catalog(FIXTURE)
GRAPH = build_graph(CATALOG)

REGION_FROM_ORDERS = ["customer__home_zone__region", "delivery_zone__region", "restaurant__zone__region"]


def with_relationship(catalog: Catalog, model: str, rel: RelationshipDef) -> Catalog:
    changed = dataclasses.replace(catalog.models[model], relationships=catalog.models[model].relationships + (rel,))
    return dataclasses.replace(catalog, models={**catalog.models, model: changed})


def test_catalog_loads_only_certified_and_versions_the_bytes():
    assert "draft_metric" not in CATALOG.metrics
    assert set(CATALOG.models) == {
        "orders", "order_items", "refunds", "customers", "restaurants", "zones", "menu_items"
    }
    assert CATALOG.definitions_version.startswith("sha256:")
    assert "draft_metric" in load_catalog(FIXTURE, frozenset({"certified", "draft"})).metrics


def test_region_reachable_three_ways_from_orders():
    names = sorted(p.name for p in paths(GRAPH, "orders") if p.dimension == "region")
    assert names == REGION_FROM_ORDERS


def test_no_path_walks_from_the_one_side_to_the_many_side():
    assert not [p for p in paths(GRAPH, "orders") if any(h.to_model in {"order_items", "refunds"} for h in p.hops)]
    assert not [p for p in paths(GRAPH, "orders") if p.dimension == "category"]


def test_bare_region_is_ambiguous_with_prefixed_options():
    with pytest.raises(SpecError) as caught:
        resolve(GRAPH, "orders", "region")
    assert caught.value.kind == "ambiguous"
    assert list(caught.value.options) == REGION_FROM_ORDERS


def test_prefixed_suffix_resolves_one_path():
    path = resolve(GRAPH, "order_items", "restaurant__zone__region")
    assert path.name == "order__restaurant__zone__region"
    assert [h.relationship for h in path.hops] == ["order", "restaurant", "zone"]


def test_suffix_must_match_whole_segments():
    assert resolve(GRAPH, "orders", "zone__region").name == "restaurant__zone__region"


def test_fanout_dimension_is_unreachable_from_orders():
    with pytest.raises(SpecError) as caught:
        resolve(GRAPH, "orders", "menu_item__category")
    assert caught.value.kind == "unreachable"


def test_new_path_makes_suffix_ambiguous():
    injected = with_relationship(
        CATALOG, "menu_items", RelationshipDef("restaurant", "restaurant_id", "restaurants", "many_to_one")
    )
    with pytest.raises(SpecError) as caught:
        resolve(build_graph(injected), "order_items", "restaurant__zone__region")
    assert caught.value.kind == "ambiguous"
    assert list(caught.value.options) == ["menu_item__restaurant__zone__region", "order__restaurant__zone__region"]
    assert resolve(build_graph(injected), "order_items", "order__restaurant__zone__region") == resolve(
        GRAPH, "order_items", "order__restaurant__zone__region"
    )


def test_references_hold_bare_and_prefixed_names_and_metric_time():
    refs = references(GRAPH, CATALOG)
    assert {"region", "delivery_zone__region", "zone__region", "customer__home_zone__region"} <= set(refs)
    assert {"metric_time__day", "metric_time__week", "metric_time__month"} <= set(refs)
    assert "category" in refs and "metric_time__hour" not in refs
    assert refs == sorted(set(refs))


def test_cycle_among_traversable_edges_fails_the_build():
    looped = with_relationship(CATALOG, "zones", RelationshipDef("busiest_order", "order_id", "orders", "many_to_one"))
    with pytest.raises(ValueError, match="cycle"):
        build_graph(looped)


def test_duplicate_role_in_one_model_fails_the_build():
    twice = with_relationship(CATALOG, "orders", RelationshipDef("customer", "courier_id", "customers", "many_to_one"))
    with pytest.raises(ValueError, match="customer"):
        build_graph(twice)


def test_untyped_relationship_is_not_traversed():
    untyped_rel = RelationshipDef("restaurant", "restaurant_id", "restaurants", None)
    untyped = with_relationship(CATALOG, "menu_items", untyped_rel)
    assert resolve(build_graph(untyped), "order_items", "restaurant__zone__region").name == (
        "order__restaurant__zone__region"
    )


def test_relationship_must_cover_the_targets_whole_key():
    partial = with_relationship(CATALOG, "refunds", RelationshipDef("line", "order_id", "order_items", "many_to_one"))
    with pytest.raises(ValueError, match="primary key"):
        build_graph(partial)


def test_definitions_version_includes_loaded_statuses():
    assert load_catalog(FIXTURE, frozenset({"certified", "draft"})).definitions_version != CATALOG.definitions_version


def test_derived_metric_over_cumulative_fails_the_load(tmp_path):
    copy = tmp_path / "semantic"
    shutil.copytree(FIXTURE, copy)
    with (copy / "metrics.yaml").open("a") as metrics:
        metrics.write(
            "  - {name: rolling_net, type: derived, expr: gmv_rolling_2d - refund_amount, metrics: [gmv_rolling_2d, "
            "refund_amount], unit: usd_cents, owner: finance, status: certified, version: 1, origin: human, "
            "origin_reason: attack, description: x, synonyms: []}\n"
        )
    with pytest.raises(ValueError, match="cumulative"):
        load_catalog(copy)
