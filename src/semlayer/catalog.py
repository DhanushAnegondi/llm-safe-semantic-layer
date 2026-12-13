import hashlib
import json
from pathlib import Path

import jsonschema
import yaml

from semlayer.model import Catalog, DimensionDef, FilterDef, MeasureDef, MetricDef, ModelDef, RelationshipDef


def load_catalog(semantic_dir: Path, statuses: frozenset[str] = frozenset({"certified"})) -> Catalog:
    validator = jsonschema.Draft202012Validator(json.loads((semantic_dir / "schema.json").read_text()))
    files = sorted(semantic_dir.glob("models/*.yaml")) + [semantic_dir / "metrics.yaml"]
    digest = hashlib.sha256(",".join(sorted(statuses)).encode())
    docs = []
    for path in files:
        raw = path.read_bytes()
        digest.update(raw)
        doc = yaml.safe_load(raw)
        validator.validate(doc)
        docs.append(doc)
    models = {m.name: m for m in map(_model, docs[:-1]) if m.status in statuses}
    for model in models.values():
        names = [d.name for d in model.dimensions]
        if dupes := sorted({n for n in names if names.count(n) > 1}):
            raise ValueError(f"model {model.name}: duplicate dimension {', '.join(dupes)}")
    metrics = {m.name: m for m in map(_metric, docs[-1]["metrics"]) if m.status in statuses}
    for metric in metrics.values():
        for ref in filter(None, (metric.measure, metric.numerator, metric.denominator)):
            model, measure = ref.split(".")
            if model not in models or measure not in {m.name for m in models[model].measures}:
                raise ValueError(f"metric {metric.name}: measure {ref} is not in a loaded model")
        missing = set(metric.metrics) - set(metrics)
        if missing:
            raise ValueError(f"metric {metric.name}: metrics {sorted(missing)} are not loaded")
        if any(metrics[part].type == "cumulative" for part in metric.metrics):
            raise ValueError(f"derived metric {metric.name} may not reference a cumulative metric")
    return Catalog(models, metrics, "sha256:" + digest.hexdigest())


def _model(doc: dict) -> ModelDef:
    return ModelDef(
        name=doc["name"], table=doc["table"], entity=doc["entity"], primary_key=tuple(doc["primary_key"]),
        owner=doc["owner"], status=doc["status"], version=doc["version"], origin=doc["origin"],
        origin_reason=doc.get("origin_reason"), description=doc["description"],
        relationships=tuple(RelationshipDef(**r) for r in doc.get("relationships", [])),
        dimensions=tuple(
            DimensionDef(d["name"], d["column"], d["type"], tuple(d.get("grains", [])))
            for d in doc.get("dimensions", [])
        ),
        measures=tuple(
            MeasureDef(
                m["name"], m["agg"], m["column"], m["agg_time"],
                tuple(
                    FilterDef(f["column"], f["op"], tuple(f["value"]) if isinstance(f["value"], list) else f["value"])
                    for f in m.get("filter", [])
                ),
            )
            for m in doc.get("measures", [])
        ),
    )


def _metric(doc: dict) -> MetricDef:
    return MetricDef(
        name=doc["name"], type=doc["type"], owner=doc["owner"], status=doc["status"], version=doc["version"],
        origin=doc["origin"], origin_reason=doc.get("origin_reason"), unit=doc["unit"],
        description=doc["description"], synonyms=tuple(doc.get("synonyms", [])), measure=doc.get("measure"),
        numerator=doc.get("numerator"), denominator=doc.get("denominator"), expr=doc.get("expr"),
        metrics=tuple(doc.get("metrics", [])), window_days=doc.get("window_days"),
    )


def metric_measures(catalog: Catalog, metric: str) -> tuple[str, ...]:
    m = catalog.metrics[metric]
    if m.type == "derived":
        return tuple(dict.fromkeys(ref for part in m.metrics for ref in metric_measures(catalog, part)))
    return tuple(ref for ref in (m.measure, m.numerator, m.denominator) if ref)
