import dataclasses
import functools
import hashlib
from collections import OrderedDict
from datetime import timedelta
from typing import Literal

import sqlglot
from sqlglot import exp

from semlayer.catalog import metric_measures
from semlayer.graph import build_graph, resolve
from semlayer.model import Catalog, Compiled, JoinGraph, MeasureDef, ModelDef, Scalar, Spec, SpecError
from semlayer.spec import METRIC_TIME, cache_key
from semlayer.validate import dimension_of, typed_value, validate

CACHE_SIZE = 1024
COMPARISONS = {"eq": exp.EQ, "ne": exp.NEQ, "gt": exp.GT, "gte": exp.GTE, "lt": exp.LT, "lte": exp.LTE}
AGGREGATES = {"sum": exp.Sum, "count": exp.Count, "min": exp.Min, "max": exp.Max}
DERIVED_NODES = (exp.Add, exp.Sub, exp.Mul, exp.Div, exp.Paren, exp.Literal, exp.Column, exp.Identifier)
CUMULATIVE_KEY = METRIC_TIME + "day"

_cache: OrderedDict[str, Compiled] = OrderedDict()  # design 7 step 2: in-process LRU, one per process


def compile(spec: Spec, catalog: Catalog, dialect: Literal["postgres", "bigquery"] = "postgres") -> Compiled:
    graph = build_graph(catalog)
    spec = validate(spec, catalog, graph, None)
    key = cache_key(spec, catalog.definitions_version, dialect)
    if key not in _cache:
        if dialect == "bigquery" and any(catalog.metrics[m].type == "cumulative" for m in spec.metrics):
            raise SpecError("unsupported_for_dialect", "cumulative metrics need a numeric RANGE order on BigQuery")
        sql = _query(spec, catalog, graph).sql(dialect=dialect, identify=True)
        _cache[key] = Compiled(
            sql=sql,
            sql_sha256=hashlib.sha256(sql.encode()).hexdigest(),
            metric_versions={m: catalog.metrics[m].version for m in spec.metrics},
            definitions_version=catalog.definitions_version,
        )
        if len(_cache) > CACHE_SIZE:
            _cache.popitem(last=False)
    _cache.move_to_end(key)
    return dataclasses.replace(_cache[key], metric_versions=dict(_cache[key].metric_versions))


def _query(spec: Spec, catalog: Catalog, graph: JoinGraph) -> exp.Select:
    refs = tuple(dict.fromkeys(ref for m in spec.metrics for ref in metric_measures(catalog, m)))
    units: dict[tuple[str, str], list[MeasureDef]] = {}
    for ref in refs:
        model, name = ref.split(".")
        measure = next(m for m in catalog.models[model].measures if m.name == name)
        units.setdefault((model, measure.agg_time), []).append(measure)
    columns = [_alias(ref) for ref in refs]
    keys = list(spec.group_by)
    query = exp.select()
    for (model, agg_time), measures in units.items():
        name = model if sum(u[0] == model for u in units) == 1 else f"{model}__{agg_time}"
        own = {f"{model}__{m.name}": m for m in measures}
        query = query.with_(name, as_=_model_cte(spec, catalog, graph, model=model, own=own, columns=columns))
    source = next(iter(units))[0] if len(units) == 1 else "aggregated"
    if len(units) > 1:
        names = [cte.alias for cte in query.ctes]
        branches = [exp.select(*map(exp.column, keys + columns)).from_(n) for n in names]
        query = query.with_("combined", as_=functools.reduce(lambda a, b: exp.union(a, b, distinct=False), branches))
        aggregated = exp.select(*map(exp.column, keys), *(exp.Max(this=exp.column(c)).as_(c) for c in columns))
        aggregated = aggregated.from_("combined")
        query = query.with_("aggregated", as_=aggregated.group_by(*map(exp.column, keys)) if keys else aggregated)
    metric_columns = [_metric(catalog, m).as_(m) for m in spec.metrics]
    if any(catalog.metrics[m].type == "cumulative" for m in spec.metrics):
        query = query.with_("days", as_=exp.select(_day_spine(spec, catalog).as_(CUMULATIVE_KEY)))
        on = exp.column(CUMULATIVE_KEY, "days").eq(exp.column(CUMULATIVE_KEY, source))
        metrics = exp.select(exp.column(CUMULATIVE_KEY, "days").as_(CUMULATIVE_KEY), *metric_columns)
        metrics = metrics.from_("days").join(exp.to_identifier(source), on=on, join_type="left")
    else:
        metrics = exp.select(*map(exp.column, keys), *metric_columns).from_(source)
    query = query.with_("metrics", as_=metrics)
    outer = query.select(*map(exp.column, keys + list(spec.metrics))).from_("metrics")
    for f in spec.metric_filters:
        outer = outer.where(COMPARISONS[f.op](this=exp.column(f.metric), expression=exp.convert(f.value)))
    if spec.time_range and CUMULATIVE_KEY in keys:
        outer = outer.where(_in_range(exp.column(CUMULATIVE_KEY), spec.time_range.start, spec.time_range.end))
    ordered = [exp.Ordered(this=exp.column(o.field), desc=o.direction == "desc") for o in spec.order_by]
    outer = (outer.order_by(*ordered) if ordered else outer).limit(spec.limit)
    _assert_certified(outer, catalog)
    return outer


def _alias(measure_ref: str) -> str:
    return measure_ref.replace(".", "__")


def _model_cte(
    spec: Spec, catalog: Catalog, graph: JoinGraph, *, model: str, own: dict[str, MeasureDef], columns: list[str]
) -> exp.Select:
    definition = catalog.models[model]
    agg_time = next(iter(own.values())).agg_time
    joins: dict[str, tuple[ModelDef, exp.Expression]] = {}

    def column_for(reference: str) -> tuple[exp.Column, str]:
        path = resolve(graph, model, reference)
        alias = model
        for hop in path.hops:
            parent, alias = alias, hop.relationship if alias == model else f"{alias}__{hop.relationship}"
            rel = next(r for r in catalog.models[hop.from_model].relationships if r.name == hop.relationship)
            target = catalog.models[hop.to_model]
            on = exp.column(rel.column, parent).eq(exp.column(target.primary_key[0], alias))
            joins.setdefault(alias, (target, on))
        dimension = dimension_of(catalog, path)
        return exp.column(dimension.column, alias), dimension.type

    time_column = exp.column(next(d.column for d in definition.dimensions if d.name == agg_time), model)
    keys = [
        exp.TimestampTrunc(this=time_column.copy(), unit=exp.var(key.removeprefix(METRIC_TIME).upper()))
        if key.startswith(METRIC_TIME) else column_for(key)[0]
        for key in spec.group_by
    ]
    conditions = []
    for f in spec.filters:
        column, dimension_type = column_for(f.dimension)
        column = exp.cast(column, "date") if dimension_type == "time" else column
        conditions.append(_condition(column, f.op, tuple(typed_value(dimension_type, v) for v in f.values)))
    if spec.time_range:
        start = spec.time_range.start - timedelta(days=_widening(spec, catalog))
        conditions.append(_in_range(time_column.copy(), start, spec.time_range.end))
    cte = exp.select(
        *(k.as_(name) for k, name in zip(keys, spec.group_by)),
        *(_aggregate(own[c], model).as_(c) if c in own else exp.cast(exp.null(), "numeric").as_(c) for c in columns),
    ).from_(_table(definition, model))
    for alias, (target, on) in joins.items():
        cte = cte.join(_table(target, alias), on=on, join_type="left")
    cte = cte.where(*conditions) if conditions else cte
    return cte.group_by(*(k.copy() for k in keys)) if keys else cte


def _table(model: ModelDef, alias: str) -> exp.Table:
    schema, table = model.table.split(".")
    return exp.table_(table, db=schema, alias=alias)


def _aggregate(measure: MeasureDef, model: str) -> exp.Expression:
    value: exp.Expression = exp.column(measure.column, model)
    if measure.filter:
        conditions = [_condition(exp.column(f.column, model), f.op, _as_tuple(f.value)) for f in measure.filter]
        value = exp.Case().when(exp.and_(*conditions), value)
    if measure.agg == "count_distinct":
        return exp.Count(this=exp.Distinct(expressions=[value]))
    return AGGREGATES[measure.agg](this=value)


def _as_tuple(value: Scalar | tuple[Scalar, ...]) -> tuple[Scalar, ...]:
    return value if isinstance(value, tuple) else (value,)


def _condition(column: exp.Expression, op: str, values: tuple[Scalar, ...]) -> exp.Expression:
    literals = [exp.convert(v) for v in values]
    match op:
        case "in":
            return column.isin(*literals)
        case "not_in":
            return exp.or_(exp.not_(column.isin(*literals)), column.copy().is_(exp.null()))
        case "ne":
            return exp.NullSafeNEQ(this=column, expression=literals[0])
        case "between":
            return column.between(*literals)
    return COMPARISONS[op](this=column, expression=literals[0])


def _in_range(column: exp.Expression, start, end) -> exp.Expression:
    return exp.and_(exp.GTE(this=column, expression=exp.convert(start)),
                    exp.LT(this=column.copy(), expression=exp.convert(end)))


def _widening(spec: Spec, catalog: Catalog) -> int:
    return max((catalog.metrics[m].window_days or 1) for m in spec.metrics) - 1


def _day_spine(spec: Spec, catalog: Catalog) -> exp.Expression:
    first = spec.time_range.start - timedelta(days=_widening(spec, catalog))
    last = spec.time_range.end - timedelta(days=1)
    return exp.GenerateSeries(
        start=exp.cast(exp.convert(first), "timestamp"),
        end=exp.cast(exp.convert(last), "timestamp"),
        step=exp.Interval(this=exp.Literal.string("1"), unit=exp.var("DAY")),
    )


def _divided(numerator: exp.Expression, divisor: exp.Expression) -> exp.Div:
    return exp.Div(this=exp.cast(numerator, "numeric"), expression=exp.Nullif(this=divisor, expression=exp.convert(0)))


def _metric(catalog: Catalog, name: str) -> exp.Expression:
    metric = catalog.metrics[name]
    match metric.type:
        case "ratio":
            return _divided(exp.column(_alias(metric.numerator)), exp.column(_alias(metric.denominator)))
        case "derived":
            tree = sqlglot.parse_one(metric.expr, dialect="postgres")
            stray = [n for n in tree.walk() if not isinstance(n, DERIVED_NODES)]
            parts = {c.name for c in tree.find_all(exp.Column)}
            if stray or not parts <= set(metric.metrics):
                raise ValueError(f"derived metric {name}: expr may use + - * / numbers and {metric.metrics} only")
            tree = tree.transform(
                lambda n: exp.Coalesce(this=_metric(catalog, n.name), expressions=[exp.convert(0)])
                if isinstance(n, exp.Column) else n
            )
            return tree.transform(lambda n: _divided(n.this, n.expression) if isinstance(n, exp.Div) else n)
        case "cumulative":
            window = exp.WindowSpec(
                kind="RANGE", start_side="PRECEDING", end="CURRENT ROW",
                start=exp.Interval(this=exp.Literal.string(str(metric.window_days - 1)), unit=exp.var("DAY")),
            )
            return exp.Window(
                this=exp.Sum(this=exp.column(_alias(metric.measure))),
                order=exp.Order(expressions=[exp.Ordered(this=exp.column(CUMULATIVE_KEY, "days"))]),
                spec=window,
            )
    return exp.column(_alias(metric.measure))


def _assert_certified(query: exp.Select, catalog: Catalog) -> None:
    allowed = {m.table for m in catalog.models.values()}
    ctes = {cte.alias for cte in query.ctes}
    stray = {t.sql() for t in query.find_all(exp.Table) if t.name not in ctes and f"{t.db}.{t.name}" not in allowed}
    if stray:
        raise RuntimeError(f"compiled SQL reads uncertified tables {sorted(stray)}")
