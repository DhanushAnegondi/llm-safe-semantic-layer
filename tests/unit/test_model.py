import dataclasses
from decimal import Decimal

import pytest

from semlayer.model import Filter, MetricFilter, Spec, SpecError


def test_spec_error_carries_kind_and_options():
    err = SpecError("ambiguous", "region matches 2 paths", ("customer__region", "delivery_zone__region"))
    assert isinstance(err, ValueError)
    assert (err.kind, err.message, err.options) == (
        "ambiguous",
        "region matches 2 paths",
        ("customer__region", "delivery_zone__region"),
    )
    assert "ambiguous" in str(err) and "customer__region" in str(err)


def test_spec_error_options_default_empty():
    assert SpecError("bad_limit", "limit 0 not in 1..1000").options == ()


def test_spec_is_frozen_and_hashable():
    spec = Spec(
        metrics=("gmv",),
        group_by=("region",),
        filters=(Filter("status", "in", ("delivered",)),),
        metric_filters=(MetricFilter("gmv", "gt", Decimal(10)),),
        time_range=None,
        order_by=(),
        limit=1000,
    )
    with pytest.raises(dataclasses.FrozenInstanceError):
        spec.limit = 5
    assert hash(spec) == hash(dataclasses.replace(spec))
