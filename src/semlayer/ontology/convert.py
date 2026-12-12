from decimal import Decimal

import sqlglot
import yaml
from sqlglot import exp

from semlayer.model import DimensionDef, FilterDef, MeasureDef, MetricDef, ModelDef, RelationshipDef
from semlayer.ontology.verify import Verdict

TIME_GRAINS = ("hour", "day", "week", "month")
CARDINALITY = {None: None, "ManyToOne": "many_to_one", "OneToOne": "one_to_one"}
AGGS = {exp.Sum: "sum", exp.Count: "count", exp.Min: "min", exp.Max: "max"}


def ansi(obj: dict) -> str:
    return next(d["expression"] for d in obj["expression"]["nonportable_dialects"] if d["dialect"] == "ANSI_SQL")


def parse(sql: str) -> exp.Expression | None:
    try:
        return sqlglot.parse_one(sql)
    except sqlglot.errors.SqlglotError:
        return None


def simple_measure(sql: str) -> tuple[str, MeasureDef] | None:
    """`select <agg>(<col>) from <table> [where <col> = <literal>]` -> (table, measure), else None."""
    tree = parse(sql)
    if not isinstance(tree, exp.Select) or {k for k, v in tree.args.items() if v} - {"expressions", "from_", "where"}:
        return None
    if len(tree.expressions) != 1 or not isinstance(tree.args["from_"].this, exp.Table):
        return None
    agg = tree.expressions[0].unalias()
    arg = agg.this if type(agg) in AGGS else None
    name = AGGS.get(type(agg))
    if isinstance(arg, exp.Distinct) and name == "count" and len(arg.expressions) == 1:
        name, arg = "count_distinct", arg.expressions[0]
    if not isinstance(arg, exp.Column):
        return None
    filters: tuple[FilterDef, ...] = ()
    if where := tree.args.get("where"):
        cond = where.this
        if not (isinstance(cond, exp.EQ) and isinstance(cond.this, exp.Column) and isinstance(cond.expression,
                                                                                               exp.Literal)):
            return None
        lit = cond.expression
        value = lit.this if lit.is_string else (int(lit.this) if lit.this.isdigit() else Decimal(lit.this))
        filters = (FilterDef(cond.this.name, "eq", value),)
    table = tree.args["from_"].this
    return ".".join(p for p in (table.db, table.name) if p), MeasureDef("", name, arg.name, "", filters)


def ossie_to_drafts(ossie_yaml: str) -> tuple[list[ModelDef], list[MetricDef], list[Verdict]]:
    doc = yaml.safe_load(ossie_yaml)
    rejected: list[Verdict] = []
    models: dict[str, dict] = {}
    for ds in doc.get("datasets") or []:
        dims = []
        for field in ds.get("fields") or []:
            sql = ansi(field)
            column = parse(sql)
            if not isinstance(column, exp.Column) or column.table:
                rejected.append(Verdict("dimension", f"{ds['name']}.{field['name']}", "rejected", "expression_field",
                                        {"sql": sql}))
                continue
            is_time = field.get("dimension", {}).get("is_time", False)
            dims.append(DimensionDef(field["name"], column.name, "time" if is_time else "categorical",
                                     TIME_GRAINS if is_time else ()))
        models[ds["name"]] = {
            "name": ds["name"], "table": ".".join(ds["source"].split(".")[-2:]),
            "entity": ds["name"], "primary_key": tuple(ds.get("primary_key") or ()), "owner": "", "status": "draft",
            "version": 0, "origin": "auto-ontology", "origin_reason": None, "description": ds.get("description") or "",
            "relationships": [], "dimensions": tuple(dims), "measures": [],
        }
    for rel in doc.get("relationships") or []:
        if len(rel["from_columns"]) != 1:
            raise ValueError(f"relationship {rel['name']}: composite join columns are not supported")
        models[rel["from"]]["relationships"].append(
            RelationshipDef(rel["name"], rel["from_columns"][0], rel["to"], CARDINALITY[rel.get("cardinality")]))
    metrics = []
    for m in doc.get("metrics") or []:
        sql = ansi(m)
        found = simple_measure(sql)
        owner = found and next((d for d in models.values() if d["table"] == found[0]
                                or d["table"].endswith("." + found[0])), None)
        if not owner:
            rejected.append(Verdict("metric", m["name"], "rejected", "unconvertible_sql", {"sql": sql}))
            continue
        agg_time = next((d.name for d in owner["dimensions"] if d.type == "time"), "")
        owner["measures"].append(MeasureDef(m["name"], found[1].agg, found[1].column, agg_time, found[1].filter))
        metrics.append(MetricDef(m["name"], "simple", "", "draft", 0, "auto-ontology", None, "",
                                 m.get("description") or "", (), f"{owner['name']}.{m['name']}", None, None, None, (),
                                 None))
    drafts = [ModelDef(**{**d, "relationships": tuple(d["relationships"]), "measures": tuple(d["measures"])})
              for d in models.values()]
    return drafts, metrics, rejected
