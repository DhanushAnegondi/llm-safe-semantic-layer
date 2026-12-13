from semlayer.graph import references
from semlayer.model import Catalog, JoinGraph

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


def dimension_refs(catalog: Catalog, graph: JoinGraph) -> list[str]:
    grains = {g for m in catalog.models.values() for d in m.dimensions if d.type == "time" for g in d.grains}
    return sorted(set(references(graph, catalog)) | {f"metric_time__{g}" for g in grains})


def ambiguous_refs(catalog: Catalog, graph: JoinGraph) -> dict[str, list[str]]:
    return {}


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
