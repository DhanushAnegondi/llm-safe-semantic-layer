import os
import shutil
from datetime import date, datetime, timedelta
from fractions import Fraction
from pathlib import Path

import psycopg
import pytest
import yaml

from semlayer.catalog import load_catalog
from semlayer.compiler import compile
from semlayer.spec import from_json

ROOT = Path(__file__).resolve().parents[2]
GOLDEN = ROOT / "semantic" / "golden"
CATALOG_DIR = ROOT / os.environ.get("GOLDEN_CATALOG_DIR", "semantic")
FIXTURE_CATALOG = ROOT / "tests" / "unit" / "fixtures" / "semantic"
VALUES = yaml.safe_load((GOLDEN / "values.yaml").read_text())
FIRST_DAY, END_DAY = date(2026, 12, 1), date(2026, 12, 5)
TOLERANCE = Fraction(1, 10**6)


def shown(value) -> str:
    if value is None or isinstance(value, str):
        return str(value)
    return str(int(value)) if value.denominator == 1 else f"{float(value):.6f}"


def day_of(value) -> date:
    return value.date() if isinstance(value, datetime) else value


def grouped(conn, catalog, metric: str, kind: str) -> dict:
    group = {"total": [], "region": ["delivery_zone__region"], "day": ["metric_time__day"]}[kind]
    obj = {"metrics": [metric], "group_by": group}
    if kind == "day":
        obj["time_range"] = {"start": FIRST_DAY.isoformat(), "end": END_DAY.isoformat()}
    rows = conn.execute(compile(from_json(obj), catalog).sql).fetchall()
    if kind == "total":
        return {"total": rows[0][0]}
    return {f"{kind}:{day_of(r[0]) if kind == 'day' else r[0]}": r[1] for r in rows}


def deltas(conn, catalog_dir: Path) -> list[tuple]:
    catalog = load_catalog(catalog_dir)
    cache, found = {}, []
    for entry in VALUES:
        metric, name = entry["metric"], entry["slice"]
        expected = Fraction(str(entry["value"]))
        if metric not in catalog.metrics:
            found.append((metric, name, expected, "missing from catalog", None))
            continue
        kind = name.partition(":")[0]
        if (metric, kind) not in cache:
            cache[metric, kind] = grouped(conn, catalog, metric, kind)
        raw = cache[metric, kind].get(name)
        got = None if raw is None else Fraction(str(raw))
        delta = None if got is None else got - expected
        if delta is None or abs(delta) > TOLERANCE:
            found.append((metric, name, expected, got, delta))
    return found


def table(found: list[tuple]) -> str:
    return "\n".join(["metric | slice | expected | got | delta"] + [
        " | ".join([metric, name, shown(expected), shown(got), shown(delta)])
        for metric, name, expected, got, delta in found])


@pytest.fixture(scope="module")
def conn(frozen):
    with psycopg.connect(frozen, autocommit=True) as c:
        yield c


def copy_catalog(tmp_path: Path) -> Path:
    copy = tmp_path / "catalog"
    shutil.copytree(FIXTURE_CATALOG, copy, ignore=shutil.ignore_patterns("golden"))
    return copy


def test_every_golden_slice_matches_the_hand_value(conn):
    found = deltas(conn, CATALOG_DIR)
    assert not found, "\n" + table(found)


def test_reference_sql_agrees_with_the_hand_values(conn):
    windows = {"total": (FIRST_DAY, END_DAY)}
    windows.update({f"day:{d}": (d, d + timedelta(days=1)) for d in (FIRST_DAY + timedelta(days=i) for i in range(4))})
    checked = 0
    for entry in VALUES:
        if entry["slice"] not in windows:
            continue
        sql = (GOLDEN / "reference" / f"{entry['metric']}.sql").read_text()
        start, end = windows[entry["slice"]]
        got = conn.execute(sql, {"start": start, "end": end}).fetchone()[0]
        assert abs(Fraction(str(got)) - Fraction(str(entry["value"]))) <= TOLERANCE, (
            entry["metric"], entry["slice"], got, entry["value"])
        checked += 1
    assert checked == sum(1 for e in VALUES if e["slice"] in windows) > 30


def test_metric_missing_from_the_catalog_fails(conn, tmp_path):
    copy = copy_catalog(tmp_path)
    metrics = yaml.safe_load((copy / "metrics.yaml").read_text())
    metrics["metrics"] = [m for m in metrics["metrics"] if m["name"] != "order_share"]
    (copy / "metrics.yaml").write_text(yaml.safe_dump(metrics))

    found = deltas(conn, copy)

    assert {(m, s) for m, s, *_ in found} == {("order_share", s) for s in
            ("total", "region:northeast", "region:southwest", "day:2026-12-01", "day:2026-12-02")}
    assert all(got == "missing from catalog" for *_, got, _ in found)


def test_changing_the_gmv_filter_fails_with_the_exact_slice_deltas(conn, tmp_path):
    copy = copy_catalog(tmp_path)
    ref = next(m for m in yaml.safe_load((copy / "metrics.yaml").read_text())["metrics"]
               if m["name"] == "gmv")["measure"]
    model_name, measure_name = ref.split(".")
    path = copy / "models" / f"{model_name}.yaml"
    model = yaml.safe_load(path.read_text())
    measure = next(m for m in model["measures"] if m["name"] == measure_name)
    assert measure["filter"][0]["value"] == ["delivered", "refunded"]
    measure["filter"][0]["value"] = ["delivered"]
    path.write_text(yaml.safe_dump(model))

    found = deltas(conn, copy)

    gmv = {name: delta for metric, name, _exp, _got, delta in found if metric == "gmv"}
    assert gmv == {"total": -6800, "region:northeast": -2200, "region:southwest": -4600,
                   "day:2026-12-01": -4600, "day:2026-12-02": -2200}
    assert "gmv | total | 36800 | 30000 | -6800" in table(found)
