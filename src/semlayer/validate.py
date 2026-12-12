import dataclasses
from datetime import date
from decimal import Decimal, InvalidOperation

from semlayer.catalog import metric_measures
from semlayer.graph import agg_time_grains, resolve
from semlayer.model import Catalog, DimensionDef, Filter, JoinGraph, JoinPath, Scalar, Spec, SpecError, ValueIndex
from semlayer.spec import METRIC_TIME, normalize

MAX_LIMIT = 1000
CUMULATIVE_KEY = METRIC_TIME + "day"
GRAINS = ("hour", "day", "week", "month")
OPS_BY_TYPE = {
    "categorical": ("eq", "ne", "in", "not_in"),
    "time": ("eq", "ne", "gt", "gte", "lt", "lte", "between"),
    "number": ("eq", "ne", "gt", "gte", "lt", "lte", "between"),
    "boolean": ("eq",),
}
METRIC_FILTER_OPS = ("gt", "gte", "lt", "lte", "eq", "ne")
DIRECTIONS = ("asc", "desc")
MAX_IN_VALUES = 1000
VALUE_COUNTS = {"between": (2, 2), "in": (1, MAX_IN_VALUES), "not_in": (1, MAX_IN_VALUES)}


def validate(spec: Spec, catalog: Catalog, graph: JoinGraph, values: ValueIndex | None) -> Spec:
    spec = _lowercased(spec)
    unknown = [m for m in spec.metrics if m not in catalog.metrics]
    if unknown or not spec.metrics:
        raise SpecError("unknown_name", f"metrics {unknown} are not certified" if unknown else "no metric requested")
    measures = [ref for m in spec.metrics for ref in metric_measures(catalog, m)]
    models = sorted({ref.split(".")[0] for ref in measures})
    for ref in spec.group_by:
        if ref.startswith(METRIC_TIME):
            _check_grain(catalog, measures, ref.removeprefix(METRIC_TIME))
        elif _dimension(catalog, graph, models, ref)[1].type == "time":
            raise SpecError("bad_grain", f"group time by metric_time__<grain>, not {ref}")
    cumulative = [m for m in spec.metrics if catalog.metrics[m].type == "cumulative"]
    if cumulative and (spec.time_range is None or spec.group_by != (CUMULATIVE_KEY,)):
        raise SpecError("bad_cumulative", f"{cumulative} need a time_range and group_by exactly [{CUMULATIVE_KEY}]")
    filters = tuple(_checked_filter(f, *_dimension(catalog, graph, models, f.dimension), values) for f in spec.filters)
    _check_outputs(spec)
    return normalize(dataclasses.replace(spec, filters=filters), graph)


def _lowercased(spec: Spec) -> Spec:
    return dataclasses.replace(
        spec,
        metrics=tuple(m.lower() for m in spec.metrics),
        group_by=tuple(g.lower() for g in spec.group_by),
        filters=tuple(dataclasses.replace(f, dimension=f.dimension.lower(), op=f.op.lower()) for f in spec.filters),
        metric_filters=tuple(dataclasses.replace(f, metric=f.metric.lower()) for f in spec.metric_filters),
        order_by=tuple(dataclasses.replace(o, field=o.field.lower()) for o in spec.order_by),
    )


def _check_grain(catalog: Catalog, measures: list[str], grain: str) -> None:
    if grain not in GRAINS:
        raise SpecError("bad_grain", f"metric_time grain {grain!r} not in {GRAINS}")
    refused = sorted({ref for ref in measures if grain not in agg_time_grains(catalog, ref)})
    if refused:
        raise SpecError("bad_grain", f"measures {refused} do not allow grain {grain}")


def _dimension(catalog: Catalog, graph: JoinGraph, models: list[str], reference: str) -> tuple[str, DimensionDef]:
    if reference.split("__")[-1] not in {d for dims in graph.dimensions.values() for d in dims}:
        raise SpecError("unknown_name", f"dimension {reference} is not certified")
    found = {_end_model(path): dimension_of(catalog, path) for path in (resolve(graph, m, reference) for m in models)}
    if len(found) > 1:
        raise SpecError("ambiguous", f"{reference} names different dimensions per model", tuple(sorted(found)))
    model, dimension = next(iter(found.items()))
    return f"{model}.{dimension.name}", dimension


def _end_model(path: JoinPath) -> str:
    return path.hops[-1].to_model if path.hops else path.from_model


def dimension_of(catalog: Catalog, path: JoinPath) -> DimensionDef:
    return next(d for d in catalog.models[_end_model(path)].dimensions if d.name == path.dimension)


def _checked_filter(f: Filter, key: str, dimension: DimensionDef, values: ValueIndex | None) -> Filter:
    if f.op not in OPS_BY_TYPE[dimension.type]:
        raise SpecError("bad_operator", f"{f.op} is not allowed on {dimension.type} dimension {f.dimension}")
    low, high = VALUE_COUNTS.get(f.op, (1, 1))
    if not low <= len(f.values) <= high:
        raise SpecError("bad_filter_shape", f"{f.op} on {f.dimension} needs {low}..{high} values, got {len(f.values)}")
    for text in f.values:
        typed_value(dimension.type, text)
    if dimension.type != "categorical" or values is None:
        return f
    canonical = []
    for text in f.values:
        found = values.canonical(key, text)
        if found is None:
            raise SpecError("bad_filter_value", f"{text!r} is not a value of {f.dimension}",
                            tuple(values.nearest(key, text)))
        canonical.append(found)
    return dataclasses.replace(f, values=tuple(canonical))


def typed_value(dimension_type: str, text: str) -> Scalar:
    if "\x00" in text:
        raise SpecError("bad_filter_value", "filter values may not contain NUL")
    try:
        match dimension_type:
            case "number" if Decimal(text).is_finite():
                return Decimal(text)
            case "number":
                raise ValueError(f"{text!r} is not finite")
            case "time":
                return date.fromisoformat(text)
            case "boolean" if text in ("true", "false"):
                return text == "true"
            case "boolean":
                raise ValueError(f"{text!r} is not true or false")
    except (ValueError, InvalidOperation) as err:
        hint = ": time filters take a business-local date YYYY-MM-DD; use time_range for metric_time" * (
            dimension_type == "time"
        )
        raise SpecError("bad_filter_value", f"{text!r} is not a {dimension_type} value{hint}") from err
    return text


def _check_outputs(spec: Spec) -> None:
    for f in spec.metric_filters:
        if f.metric not in spec.metrics or f.op not in METRIC_FILTER_OPS:
            raise SpecError("bad_metric_filter", f"metric filter {f.metric} {f.op} needs a requested metric and "
                            f"an operator in {METRIC_FILTER_OPS}")
    fields = set(spec.metrics) | set(spec.group_by)
    for o in spec.order_by:
        if o.field not in fields or o.direction not in DIRECTIONS:
            raise SpecError("bad_order_by", f"order_by {o.field!r} {o.direction!r} must name a requested metric or "
                            "group_by entry with asc or desc", tuple(sorted(fields)))
    if not 1 <= spec.limit <= MAX_LIMIT:
        raise SpecError("bad_limit", f"limit {spec.limit} not in 1..{MAX_LIMIT}")
