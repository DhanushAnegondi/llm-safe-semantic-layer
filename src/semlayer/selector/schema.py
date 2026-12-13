from semlayer.catalog import metric_measures
from semlayer.graph import agg_time_grains, paths, references
from semlayer.model import Catalog, JoinGraph, SpecError
from semlayer.validate import GRAINS, _dimension

FILTER_OPS = ["eq", "ne", "in", "not_in", "gt", "gte", "lt", "lte", "between"]
METRIC_FILTER_OPS = ["gt", "gte", "lt", "lte", "eq", "ne"]
DATE = {"type": "string", "pattern": r"^\d{4}-\d{2}-\d{2}$"}


def obj(**properties: dict) -> dict:
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


def enum(values: list[str]) -> dict:
    return {"type": "string", "enum": values}


def array(items: dict) -> dict:
    return {"type": "array", "items": items}


def nullable(schema: dict) -> dict:
    return {"anyOf": [schema, {"type": "null"}]}


def ambiguous_refs(catalog: Catalog, graph: JoinGraph) -> dict[str, list[str]]:
    """Bare references that match several paths from some metric's model, with those paths (resolve rejects them)."""
    found: dict[str, set[str]] = {}
    refs = references(graph, catalog)
    for model in {m for ms in graph.metric_models.values() for m in ms}:
        names = [p.name for p in paths(graph, model)]
        for ref in refs:
            matches = [n for n in names if n == ref or n.endswith("__" + ref)]
            if len(matches) > 1:
                found.setdefault(ref, set()).update(matches)
    return {ref: sorted(found[ref]) for ref in sorted(found)}


def dimension_refs(catalog: Catalog, graph: JoinGraph) -> list[str]:
    """Every reference the model may return: ambiguous bare names are left out, their full paths stay."""
    grains = {g for m in catalog.models.values() for d in m.dimensions if d.type == "time" for g in d.grains}
    refs = set(references(graph, catalog)) - set(ambiguous_refs(catalog, graph))
    return sorted(refs | {f"metric_time__{g}" for g in grains})


def reachable_refs(catalog: Catalog, graph: JoinGraph) -> dict[tuple[str, ...], list[str]]:
    """Metrics grouped by the models they read, with each full path the validator resolves from all of those models."""
    groups: dict[tuple[str, ...], list[str]] = {}
    for name in sorted(catalog.metrics):
        groups.setdefault(graph.metric_models[name], []).append(name)
    return {tuple(metrics): _time_refs(catalog, metrics) + sorted({p.name for m in models for p in paths(graph, m)
                                                                 if _resolves(catalog, graph, models, p.name)})
            for models, metrics in groups.items()}


def _time_refs(catalog: Catalog, metrics: list[str]) -> list[str]:
    measures = [ref for name in metrics for ref in metric_measures(catalog, name)]
    return [f"metric_time__{g}" for g in GRAINS if all(g in agg_time_grains(catalog, ref) for ref in measures)]


def _resolves(catalog: Catalog, graph: JoinGraph, models: tuple[str, ...], reference: str) -> bool:
    """The validator's own rule; time fields are left out because they group only through metric_time."""
    try:
        return _dimension(catalog, graph, list(models), reference)[1].type != "time"
    except SpecError:
        return False


def output_schema(catalog: Catalog, graph: JoinGraph) -> dict:
    metrics = sorted(catalog.metrics)
    refs = dimension_refs(catalog, graph)
    return obj(
        action=enum(["query", "ask_back"]),
        clarification=nullable({"type": "string"}),
        metrics=array(enum(metrics)),
        group_by=array(enum(refs)),
        filters=array(obj(dimension=enum(refs), op=enum(FILTER_OPS), values=array({"type": "string"}))),
        metric_filters=array(obj(metric=enum(metrics), op=enum(METRIC_FILTER_OPS), value={"type": "number"})),
        time_range=nullable(obj(start=DATE, end=DATE)),
        order_by=array(obj(field=enum(sorted(metrics + refs)), direction=enum(["asc", "desc"]))),
        limit=nullable({"type": "integer"}),
    )
