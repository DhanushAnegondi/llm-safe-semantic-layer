from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal, Protocol

Scalar = str | int | Decimal | bool | date


@dataclass(frozen=True)
class FilterDef:
    column: str
    op: str
    value: Scalar | tuple[Scalar, ...]


@dataclass(frozen=True)
class RelationshipDef:
    name: str
    column: str
    to: str
    cardinality: Literal["many_to_one", "one_to_one"] | None


@dataclass(frozen=True)
class DimensionDef:
    name: str
    column: str
    type: Literal["categorical", "time", "number", "boolean"]
    grains: tuple[str, ...]


@dataclass(frozen=True)
class MeasureDef:
    name: str
    agg: str
    column: str
    agg_time: str
    filter: tuple[FilterDef, ...]


@dataclass(frozen=True)
class ModelDef:
    name: str
    table: str
    entity: str
    primary_key: tuple[str, ...]
    owner: str
    status: str
    version: int
    origin: Literal["auto-ontology", "human"]
    origin_reason: str | None
    description: str
    relationships: tuple[RelationshipDef, ...]
    dimensions: tuple[DimensionDef, ...]
    measures: tuple[MeasureDef, ...]


@dataclass(frozen=True)
class MetricDef:
    name: str
    type: str
    owner: str
    status: str
    version: int
    origin: str
    origin_reason: str | None
    unit: str
    description: str
    synonyms: tuple[str, ...]
    measure: str | None
    numerator: str | None
    denominator: str | None
    expr: str | None
    metrics: tuple[str, ...]
    window_days: int | None


@dataclass(frozen=True)
class Catalog:
    models: Mapping[str, ModelDef]
    metrics: Mapping[str, MetricDef]
    definitions_version: str


@dataclass(frozen=True)
class Hop:
    from_model: str
    relationship: str
    to_model: str


@dataclass(frozen=True)
class JoinPath:
    from_model: str
    hops: tuple[Hop, ...]
    dimension: str
    name: str


@dataclass(frozen=True)
class JoinGraph:
    edges: Mapping[str, tuple[Hop, ...]]
    dimensions: Mapping[str, tuple[str, ...]]
    metric_models: Mapping[str, tuple[str, ...]]


@dataclass(frozen=True)
class Filter:
    dimension: str
    op: str
    values: tuple[str, ...]


@dataclass(frozen=True)
class MetricFilter:
    metric: str
    op: str
    value: Decimal


@dataclass(frozen=True)
class TimeRange:
    start: date
    end: date


@dataclass(frozen=True)
class OrderBy:
    field: str
    direction: Literal["asc", "desc"]


@dataclass(frozen=True)
class Spec:
    metrics: tuple[str, ...]
    group_by: tuple[str, ...]
    filters: tuple[Filter, ...]
    metric_filters: tuple[MetricFilter, ...]
    time_range: TimeRange | None
    order_by: tuple[OrderBy, ...]
    limit: int


class ValueIndex(Protocol):
    def canonical(self, dimension: str, value: str) -> str | None: ...

    def nearest(self, dimension: str, value: str, n: int = 3) -> list[str]: ...


class SpecError(ValueError):
    def __init__(self, kind: str, message: str, options: tuple[str, ...] = ()) -> None:
        super().__init__(f"{kind}: {message}" + (f" (options: {', '.join(options)})" if options else ""))
        self.kind = kind
        self.message = message
        self.options = options


@dataclass(frozen=True)
class Compiled:
    sql: str
    sql_sha256: str
    metric_versions: dict[str, int]
    definitions_version: str
