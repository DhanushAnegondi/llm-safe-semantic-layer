from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Literal

import psycopg
from psycopg import sql

from semlayer.model import Catalog, MeasureDef, MetricDef, ModelDef, RelationshipDef

WHOLE_FIXTURE = {"start": date.min, "end": date.max}
AGG_SQL = {"sum": "sum({})", "count": "count({})", "count_distinct": "count(distinct {})", "min": "min({})",
           "max": "max({})"}
FILTER_SQL = {"eq": "{} = %s", "in": "{} = any(%s)"}

CONSTRAINTS = """
select c.conname, c.contype,
       array(select a.attname::text from unnest(c.conkey) k join pg_attribute a
             on a.attrelid = c.conrelid and a.attnum = k) as cols,
       (select n.nspname || '.' || r.relname from pg_class r join pg_namespace n on n.oid = r.relnamespace
        where r.oid = c.confrelid) as ref_table,
       array(select a.attname::text from unnest(c.confkey) k join pg_attribute a
             on a.attrelid = c.confrelid and a.attnum = k) as ref_cols
from pg_constraint c
where c.conrelid = %s::regclass and c.contype = any(%s)
"""


@dataclass(frozen=True)
class Verdict:
    object_kind: Literal["key", "relationship", "measure", "metric", "dimension"]
    name: str
    verdict: Literal["accepted", "proposed", "rejected", "agrees"]
    reason: str | None
    evidence: dict


@dataclass(frozen=True)
class VerifyReport:
    verdicts: tuple[Verdict, ...]
    summary: dict[str, int]
    drafts_sha256: dict[str, str] = field(default_factory=dict)


def report(verdicts: list[Verdict], certified: Catalog | None) -> VerifyReport:
    counts = Counter(v.verdict for v in verdicts)
    human = [o for o in [*certified.models.values(), *certified.metrics.values()] if o.origin == "human"] \
        if certified else []
    summary = {k: counts[k] for k in ("accepted", "proposed", "rejected", "agrees")} | {"human_added": len(human)}
    return VerifyReport(tuple(verdicts), summary)


def ident(dotted: str) -> sql.Identifier:
    return sql.Identifier(*dotted.split("."))


def constraints(conn: psycopg.Connection, table: str, types: str) -> list[tuple]:
    return conn.execute(CONSTRAINTS, (table, list(types))).fetchall()


def check_key(conn: psycopg.Connection, m: ModelDef) -> Verdict:
    if not m.primary_key or conn.execute("select to_regclass(%s)", (m.table,)).fetchone()[0] is None:
        return Verdict("key", m.name, "rejected", "no_constraint", {"table": m.table, "primary_key": m.primary_key})
    keys = constraints(conn, m.table, "pu")
    present = conn.execute("select count(*) from pg_attribute where attrelid = %s::regclass and attnum > 0"
                           " and not attisdropped and attname = any(%s)", (m.table, list(m.primary_key))).fetchone()[0]
    if present < len(set(m.primary_key)):  # an AI-proposed key column that does not exist
        return Verdict("key", m.name, "rejected", "no_constraint", {
            "primary_key": m.primary_key, "declared": [[c[0], c[2]] for c in keys]})
    cols = sql.SQL(", ").join(map(sql.Identifier, m.primary_key))
    null_any = sql.SQL(" or ").join(sql.SQL("{} is null").format(sql.Identifier(c)) for c in m.primary_key)
    rows, distinct, nulls = conn.execute(sql.SQL(
        "select count(*), count(distinct ({cols})), count(*) filter (where {nulls}) from {t}"
    ).format(cols=cols, nulls=null_any, t=ident(m.table))).fetchone()
    evidence = {"rows": rows, "distinct": distinct, "nulls": nulls, "constraint": None}
    declared = [c[0] for c in keys if set(c[2]) == set(m.primary_key)]
    if not declared:
        return Verdict("key", m.name, "rejected", "no_constraint", evidence)
    evidence["constraint"] = declared[0]
    if rows != distinct or nulls:
        return Verdict("key", m.name, "rejected", "duplicates", evidence)
    return Verdict("key", m.name, "accepted", None, evidence)


def check_relationship(conn: psycopg.Connection, m: ModelDef, r: RelationshipDef, target: ModelDef) -> Verdict:
    name = f"{m.name}.{r.name}"
    evidence: dict = {"column": r.column, "to": target.table, "to_key": list(target.primary_key)}
    reversed_fk = [c[0] for c in constraints(conn, target.table, "f") if c[3] == m.table and c[4] == [r.column]]
    if reversed_fk:
        return Verdict("relationship", name, "rejected", "cardinality_mismatch", evidence | {
            "reversed_fk": reversed_fk[0]})
    if len(target.primary_key) != 1:
        return Verdict("relationship", name, "rejected", "cardinality_mismatch", evidence)
    key = target.primary_key[0]
    orphans, dupes = conn.execute(sql.SQL("""
        select (select count(*) from {f} f
                where f.{c} is not null and not exists (select 1 from {t} t where t.{k} = f.{c})),
               (select count(*) - count(distinct {k}) from {t})
    """).format(f=ident(m.table), t=ident(target.table), c=sql.Identifier(r.column), k=sql.Identifier(key))).fetchone()
    evidence |= {"orphans": orphans, "target_duplicates": dupes}
    if orphans:
        return Verdict("relationship", name, "rejected", "orphans", evidence)
    if dupes:
        return Verdict("relationship", name, "rejected", "many_to_many", evidence)
    unique = any(c[2] == [r.column] for c in constraints(conn, m.table, "pu"))
    evidence["cardinality"] = "one_to_one" if unique else "many_to_one"
    fk = [c[0] for c in constraints(conn, m.table, "f") if c[2] == [r.column] and c[3] == target.table
          and c[4] == [key]]
    if not fk:
        return Verdict("relationship", name, "proposed", None, evidence)
    evidence["fk"] = fk[0]
    if r.cardinality not in (None, evidence["cardinality"]):
        return Verdict("relationship", name, "rejected", "cardinality_mismatch", evidence)
    return Verdict("relationship", name, "accepted", None, evidence)


def measure_value(conn: psycopg.Connection, m: ModelDef, measure: MeasureDef) -> tuple[Decimal | None, int]:
    query = sql.SQL("select {agg}, count(*) from {t}").format(
        agg=sql.SQL(AGG_SQL[measure.agg]).format(sql.Identifier(measure.column)), t=ident(m.table))
    params = []
    if measure.filter:
        query += sql.SQL(" where ") + sql.SQL(" and ").join(
            sql.SQL(FILTER_SQL[f.op]).format(sql.Identifier(f.column)) for f in measure.filter)
        params = [list(f.value) if f.op == "in" else f.value for f in measure.filter]
    value, rows = conn.execute(query, params).fetchone()
    return (None if value is None else Decimal(value)), rows


def reference_value(conn: psycopg.Connection, path: Path, start: date, end: date) -> Decimal | None:
    value = conn.execute(path.read_text(), {"start": start, "end": end}).fetchone()[0]
    return None if value is None else Decimal(value)


def find_measure(models: dict[str, ModelDef], ref: str) -> tuple[ModelDef, MeasureDef]:
    model, measure = ref.split(".", 1)
    return models[model], next(x for x in models[model].measures if x.name == measure)


def check_metric(conn: psycopg.Connection, metric: MetricDef, models: dict[str, ModelDef], ref_dir: Path) -> Verdict:
    model, measure = find_measure(models, metric.measure)
    evidence: dict = {"measure": metric.measure}
    path = ref_dir / f"{metric.name}.sql"
    if not path.exists():
        return Verdict("metric", metric.name, "rejected", "no_reference", evidence)
    draft, rows = measure_value(conn, model, measure)
    reference = reference_value(conn, path, **WHOLE_FIXTURE)
    delta = None if draft is None or reference is None else draft - reference
    evidence |= {"draft": draft, "reference": reference, "delta": delta, "rows": rows}
    if not rows or draft is None or reference is None:
        return Verdict("metric", metric.name, "rejected", "no_evidence", evidence)
    if draft != reference:
        return Verdict("metric", metric.name, "rejected", "value_mismatch", evidence)
    return Verdict("metric", metric.name, "accepted", None, evidence)


def metric_definition(metric: MetricDef, models: dict[str, ModelDef]) -> dict:
    if metric.measure is None:
        return {"type": metric.type}
    model, measure = find_measure(models, metric.measure)
    return {"type": metric.type, "table": model.table} | {k: v for k, v in asdict(measure).items() if k != "name"}


def compare(kind: str, name: str, draft: object, certified: object) -> Verdict:
    if draft == certified:
        return Verdict(kind, name, "agrees", None, {})
    return Verdict(kind, name, "rejected", "definition_changed", {"draft": draft, "certified": certified})


def verify(models: list[ModelDef], metrics: list[MetricDef], conn: psycopg.Connection, certified: Catalog | None,
           reference_sql_dir: Path) -> VerifyReport:
    by_name = {m.name: m for m in models}
    known = dict(certified.models) if certified else {}
    verdicts = []
    for m in models:
        cm = known.get(m.name)
        key = check_key(conn, m)
        verdicts.append(compare("key", m.name, (m.table, m.primary_key), (cm.table, cm.primary_key))
                        if cm and key.verdict == "accepted" else key)
        certified_rels = {r.name: r for r in cm.relationships} if cm else {}
        for r in m.relationships:
            if r.name in certified_rels:
                c = certified_rels[r.name]
                verdicts.append(compare("relationship", f"{m.name}.{r.name}", (r.column, r.to), (c.column, c.to)))
            else:
                verdicts.append(check_relationship(conn, m, r, by_name.get(r.to) or known[r.to]))
    for metric in metrics:
        if metric.type != "simple":  # shortcut: only simple metrics are value-checked; others need the compiler (M1.9)
            continue
        if certified and metric.name in certified.metrics:
            verdicts.append(compare("metric", metric.name, metric_definition(metric, by_name),
                                    metric_definition(certified.metrics[metric.name], known)))
        else:
            verdicts.append(check_metric(conn, metric, by_name, reference_sql_dir))
    return report(verdicts, certified)


def verify_certified(conn: psycopg.Connection, catalog: Catalog, reference_sql_dir: Path) -> VerifyReport:
    checked = verify(list(catalog.models.values()), list(catalog.metrics.values()), conn, None, reference_sql_dir)
    return report(list(checked.verdicts), catalog)
