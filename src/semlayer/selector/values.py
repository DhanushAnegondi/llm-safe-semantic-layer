import difflib
from collections import defaultdict
from collections.abc import Iterable, Mapping

import psycopg
from psycopg import sql

from semlayer.model import Catalog

INSERT = """
insert into ops.dimension_values (dimension, value)
select distinct {name}, {column}::text from {table} where {column} is not null
on conflict do nothing
"""


class DbValueIndex:
    """Keyed by <model>.<dimension>: all paths to zones.region share one set; names never pool across models."""

    def __init__(self, values: Mapping[str, Iterable[str]]) -> None:
        self._by_lower = {dimension: {v.lower(): v for v in vals} for dimension, vals in values.items()}

    def canonical(self, dimension: str, value: str) -> str | None:
        return self._by_lower.get(dimension, {}).get(value.lower())

    def nearest(self, dimension: str, value: str, n: int = 3) -> list[str]:
        known = self._by_lower.get(dimension, {})
        return [known[m] for m in difflib.get_close_matches(value.lower(), known, n=n, cutoff=0)]


def load_value_index(conn: psycopg.Connection) -> DbValueIndex:
    values: dict[str, list[str]] = defaultdict(list)
    for dimension, value in conn.execute("select dimension, value from ops.dimension_values"):
        values[dimension].append(value)
    return DbValueIndex(values)


def refresh_value_index(conn: psycopg.Connection, catalog: Catalog) -> int:
    """semantic_nightly, as loader: full rebuild in one transaction, so readers never see a half-built table."""
    inserted = 0
    with conn.transaction():
        conn.execute("delete from ops.dimension_values")
        for model in sorted(catalog.models.values(), key=lambda m: m.name):
            for dimension in (d for d in model.dimensions if d.type == "categorical"):
                inserted += conn.execute(sql.SQL(INSERT).format(
                    name=sql.Literal(f"{model.name}.{dimension.name}"), column=sql.Identifier(dimension.column),
                    table=sql.Identifier(*model.table.split(".")))).rowcount
    return inserted
