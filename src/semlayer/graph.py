from semlayer.catalog import metric_measures
from semlayer.model import Catalog, Hop, JoinGraph, JoinPath, SpecError

TRAVERSABLE = ("many_to_one", "one_to_one")


def build_graph(catalog: Catalog) -> JoinGraph:
    edges = {}
    for model in catalog.models.values():
        roles = [r.name for r in model.relationships]
        duplicates = sorted({role for role in roles if roles.count(role) > 1})
        if duplicates:
            raise ValueError(f"model {model.name}: relationship roles {duplicates} declared twice")
        edges[model.name] = tuple(
            Hop(model.name, r.name, r.to)
            for r in model.relationships
            if r.cardinality in TRAVERSABLE and r.to in catalog.models
        )
        for hop in edges[model.name]:
            key = catalog.models[hop.to_model].primary_key
            if len(key) != 1:
                raise ValueError(f"{model.name}.{hop.relationship} joins one column but {hop.to_model} has "
                                 f"primary key {key}: not many_to_one")
    for start in edges:
        _reject_cycle(edges, start, (start,))
    return JoinGraph(
        edges=edges,
        dimensions={m.name: tuple(d.name for d in m.dimensions) for m in catalog.models.values()},
        metric_models={
            name: tuple(sorted({ref.split(".")[0] for ref in metric_measures(catalog, name)}))
            for name in catalog.metrics
        },
    )


def _reject_cycle(edges: dict[str, tuple[Hop, ...]], model: str, trail: tuple[str, ...]) -> None:
    for hop in edges[model]:
        if hop.to_model in trail:
            raise ValueError(f"relationship cycle: {' -> '.join(trail + (hop.to_model,))}")
        _reject_cycle(edges, hop.to_model, trail + (hop.to_model,))


def paths(graph: JoinGraph, from_model: str, max_hops: int = 4) -> list[JoinPath]:
    found = []

    def walk(model: str, hops: tuple[Hop, ...]) -> None:
        prefix = "".join(f"{h.relationship}__" for h in hops)
        found.extend(JoinPath(from_model, hops, dim, prefix + dim) for dim in graph.dimensions[model])
        if len(hops) < max_hops:
            for hop in graph.edges[model]:
                walk(hop.to_model, hops + (hop,))

    walk(from_model, ())
    return found


def references(graph: JoinGraph, catalog: Catalog) -> list[str]:
    models = {m for ms in graph.metric_models.values() for m in ms}
    refs = set()
    for model in models:
        for path in paths(graph, model):
            segments = path.name.split("__")
            refs.update("__".join(segments[i:]) for i in range(len(segments)))
    for metric in catalog.metrics:
        for ref in metric_measures(catalog, metric):
            refs.update(f"metric_time__{grain}" for grain in agg_time_grains(catalog, ref))
    return sorted(refs)


def agg_time_grains(catalog: Catalog, measure_ref: str) -> tuple[str, ...]:
    model_name, measure_name = measure_ref.split(".")
    model = catalog.models[model_name]
    agg_time = next(m.agg_time for m in model.measures if m.name == measure_name)
    return next(d.grains for d in model.dimensions if d.name == agg_time)


def resolve(graph: JoinGraph, from_model: str, reference: str) -> JoinPath:
    matches = [p for p in paths(graph, from_model) if p.name == reference or p.name.endswith("__" + reference)]
    if not matches:
        raise SpecError("unreachable", f"{reference} has no many_to_one path from {from_model}")
    if len(matches) > 1:
        options = tuple(sorted(p.name for p in matches))
        raise SpecError("ambiguous", f"{reference} matches {len(matches)} paths from {from_model}", options)
    return matches[0]
