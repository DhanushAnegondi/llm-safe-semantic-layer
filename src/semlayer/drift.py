from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import psycopg

from semlayer.compiler import compile
from semlayer.model import Catalog, Compiled, Spec, TimeRange
from semlayer.ontology.verify import reference_value
from semlayer.validate import CUMULATIVE_KEY

UPSERT = """
insert into ops.metric_drift (metric, day, compiled_value, reference_value, delta, definitions_version)
values (%s, %s, %s, %s, %s, %s)
on conflict (metric, day) do update
set compiled_value = excluded.compiled_value, reference_value = excluded.reference_value,
    delta = excluded.delta, definitions_version = excluded.definitions_version
"""


@dataclass(frozen=True)
class DriftRow:
    metric: str
    day: date
    compiled_value: Decimal | None
    reference_value: Decimal | None
    delta: Decimal | None


def golden_drift(conn: psycopg.Connection, catalog: Catalog, reference_sql_dir: Path, day: date,
                 compile_fn: Callable[[Spec, Catalog], Compiled] = compile) -> list[DriftRow]:
    end = day + timedelta(days=1)
    rows = []
    for name in sorted(catalog.metrics):
        group_by = (CUMULATIVE_KEY,) if catalog.metrics[name].type == "cumulative" else ()
        spec = Spec((name,), group_by, (), (), TimeRange(day, end), (), 1)
        value = conn.execute(compile_fn(spec, catalog).sql).fetchone()[-1]
        compiled = None if value is None else Decimal(value)
        path = reference_sql_dir / f"{name}.sql"
        reference = reference_value(conn, path, day, end) if path.exists() else None
        delta = (Decimal(0) if compiled is None and reference is None
                 else None if compiled is None or reference is None else compiled - reference)
        rows.append(DriftRow(name, day, compiled, reference, delta))
        conn.execute(UPSERT, (name, day, compiled, reference, delta, catalog.definitions_version))
    return rows
