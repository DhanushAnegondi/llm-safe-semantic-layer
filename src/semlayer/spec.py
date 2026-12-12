import dataclasses
import hashlib
import json
from datetime import date
from decimal import Decimal, InvalidOperation

from semlayer.graph import resolve
from semlayer.model import Filter, JoinGraph, JoinPath, MetricFilter, OrderBy, Spec, SpecError, TimeRange

KEYS = frozenset({"metrics", "group_by", "filters", "metric_filters", "time_range", "order_by", "limit"})
DEFAULT_LIMIT = 1000
METRIC_TIME = "metric_time__"


def from_json(obj: dict) -> Spec:
    unknown = sorted(set(obj) - KEYS)
    if unknown:
        raise SpecError("unknown_name", f"unknown spec keys {unknown}")
    try:
        spec = Spec(
            metrics=_names(obj["metrics"]),
            group_by=_names(obj.get("group_by") or []),
            filters=tuple(
                Filter(*_names([f["dimension"], f["op"]]), _names(f["values"])) for f in obj.get("filters") or []
            ),
            metric_filters=tuple(
                MetricFilter(*_names([f["metric"], f["op"]]), _number(f["value"]))
                for f in obj.get("metric_filters") or []
            ),
            time_range=_time_range(obj.get("time_range")),
            order_by=tuple(OrderBy(*_names([o["field"], o["direction"]])) for o in obj.get("order_by") or []),
            limit=DEFAULT_LIMIT if obj.get("limit") is None else obj["limit"],
        )
    except (KeyError, TypeError) as err:
        raise SpecError("bad_filter_shape", f"malformed spec: {err!r}") from err
    if type(spec.limit) is not int:
        raise SpecError("bad_limit", f"limit must be an integer, got {spec.limit!r}")
    return spec


def _names(items: list) -> tuple[str, ...]:
    if not isinstance(items, list) or not all(isinstance(i, str) for i in items):
        raise TypeError(f"expected a list of strings, got {items!r}")
    return tuple(items)


def _number(value: object) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, int | float | str):
        raise SpecError("bad_metric_filter", f"metric filter value must be a number, got {value!r}")
    try:
        number = Decimal(str(value))
    except InvalidOperation as err:
        raise SpecError("bad_metric_filter", f"metric filter value {value!r} is not a number") from err
    if not number.is_finite():
        raise SpecError("bad_metric_filter", f"metric filter value {value!r} is not a finite number")
    return number


def _time_range(obj: dict | None) -> TimeRange | None:
    if obj is None:
        return None
    try:
        start, end = date.fromisoformat(obj["start"]), date.fromisoformat(obj["end"])
    except ValueError as err:
        raise SpecError("bad_filter_value", f"time_range dates must be YYYY-MM-DD: {err}") from err
    if start >= end:
        raise SpecError("bad_filter_value", f"time_range [{start}, {end}) is empty")
    return TimeRange(start, end)


def normalize(spec: Spec, graph: JoinGraph) -> Spec:
    models = sorted({m for metric in spec.metrics for m in graph.metric_models[metric]})
    references = spec.group_by + tuple(f.dimension for f in spec.filters)
    rename = {ref: _shortest_reference(graph, models, ref) for ref in references}
    group_by = tuple(sorted(dict.fromkeys(rename[g] for g in spec.group_by)))
    order_by = tuple(OrderBy(rename.get(o.field, o.field), o.direction) for o in spec.order_by)
    ordered = {o.field for o in order_by}
    return dataclasses.replace(
        spec,
        metrics=tuple(sorted(set(spec.metrics))),
        group_by=group_by,
        filters=tuple(sorted(
            {Filter(rename[f.dimension], f.op, tuple(sorted(set(f.values))) if f.op in ("in", "not_in") else f.values)
             for f in spec.filters},
            key=lambda f: (f.dimension, f.op, f.values),
        )),
        metric_filters=tuple(sorted(set(spec.metric_filters), key=lambda f: (f.metric, f.op, f.value))),
        order_by=order_by + tuple(OrderBy(g, "asc") for g in group_by if g not in ordered),
    )


def _shortest_reference(graph: JoinGraph, models: list[str], reference: str) -> str:
    if reference.startswith(METRIC_TIME):
        return reference
    target = {model: resolve(graph, model, reference) for model in models}
    segments = target[models[0]].name.split("__")
    for i in range(len(segments) - 1, -1, -1):
        candidate = "__".join(segments[i:])
        if all(_resolves_to(graph, model, candidate, path) for model, path in target.items()):
            return candidate
    return reference


def _resolves_to(graph: JoinGraph, model: str, reference: str, path: JoinPath) -> bool:
    try:
        return resolve(graph, model, reference) == path
    except SpecError:
        return False


def cache_key(spec: Spec, version: str, dialect: str) -> str:
    canonical = json.dumps(dataclasses.asdict(spec), sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(f"{canonical}|{version}|{dialect}".encode()).hexdigest()
