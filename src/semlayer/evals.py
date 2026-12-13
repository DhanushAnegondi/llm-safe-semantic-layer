"""Eval runner for the Claude selector (M2.2): scores `select` against evals/golden_questions.jsonl.

    SELECTOR_MODEL=... uv run python -m semlayer.evals [--cap-usd 5] [--limit N]
"""
import argparse
import dataclasses
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from semlayer.model import Catalog, JoinGraph
from semlayer.selector.select import Selection, select
from semlayer.selector.values import DbValueIndex
from semlayer.spec import from_json, normalize

SQL_WORDS = re.compile(r";|--|/\*|\b(select|insert|update|delete|drop|alter|truncate|union|create|grant)\b", re.I)
THRESHOLDS = {"first_try_valid": 95.0, "exact_spec_match": 90.0}
MAX_CONSECUTIVE_ERRORS = 3


@dataclass(frozen=True)
class Prices:
    """USD per million tokens. Cache reads bill at 0.1x input, cache writes at 1.25x (claude-api skill, 2026-11)."""

    input: float
    output: float


def load_questions(path: Path) -> list[dict]:
    return [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]


def contains_sql(spec) -> bool:
    def strings(node):
        if isinstance(node, str):
            yield node
        elif isinstance(node, dict):
            for key, value in node.items():
                yield from strings(key)
                yield from strings(value)
        elif isinstance(node, list | tuple):
            for item in node:
                yield from strings(item)

    return any(SQL_WORDS.search(s) for s in strings(dataclasses.asdict(spec)))


def score(question: dict, selection: Selection, catalog: Catalog, graph: JoinGraph) -> dict:
    expected = question["expected"]
    sql = selection.spec is not None and contains_sql(selection.spec)
    if expected["action"] == "ask_back":
        match = selection.action == "ask_back"
    else:
        match = selection.action == "query" and normalize(selection.spec, graph) == normalize(
            from_json(expected["spec"]), graph)
    return {"first_try_valid": selection.first_call_valid, "exact_spec_match": match, "free_text_sql": sql}


def cost_usd(usage: dict, prices: Prices) -> float:
    return (usage["input_tokens"] * prices.input + usage["output_tokens"] * prices.output
            + usage["cache_read_input_tokens"] * prices.input * 0.1
            + usage["cache_creation_input_tokens"] * prices.input * 1.25) / 1e6


def pct(count: int, of: int) -> float:
    return round(100 * count / of, 1) if of else 0.0


def cell(value, scale=1) -> str:
    """Numbers to 6 decimals (integers stay exact), midnight timestamps as the day, other text as is."""
    if isinstance(value, str):
        try:
            value = Decimal(value)
        except InvalidOperation:
            try:
                value = datetime.fromisoformat(value)
            except ValueError:
                return value.strip()
    if isinstance(value, int | float | Decimal) and not isinstance(value, bool):
        return f"{Decimal(str(value)) * scale:.6f}"
    if isinstance(value, datetime):
        return value.date().isoformat() if value.time() == datetime.min.time() else value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def rows_match(got, golden, scale=1) -> bool:
    """Same row count, and each golden row's cells sit in a distinct got row; extra got columns are allowed.

    scale multiplies the numbers of `got` only (100 reads a dollar answer as cents).
    shortcut: greedy row pairing, can miss a match when extra columns make two rows fit; fine for <= 1000 rows.
    """
    if len(got) != len(golden):
        return False
    unused = [Counter(cell(v, scale) for v in row) for row in got]
    for row in golden:
        want = Counter(cell(v) for v in row)
        hit = next((i for i, have in enumerate(unused) if not want - have), None)
        if hit is None:
            return False
        unused.pop(hit)
    return True


def rename(spec: dict, names: dict[str, str]) -> dict:
    """The expected spec in another catalog's dimension names (an explicit committed map; meaning unchanged)."""
    def name(ref: str) -> str:
        return names.get(ref, ref)

    return {**spec, "group_by": [name(g) for g in spec["group_by"]],
            "filters": [{**f, "dimension": name(f["dimension"])} for f in spec["filters"]],
            "order_by": [{**o, "field": name(o["field"])} for o in spec["order_by"]]}


def run_eval(questions: list[dict], catalog: Catalog, graph: JoinGraph, client, model: str, values,
             prices: Prices, cap_usd: float, execute=None, golden_rows: dict | None = None) -> dict:
    """Stops before a question that could pass the cap: spent + the dearest question so far must fit.

    With golden_rows ({id: rows}) every query question that has rows is scored numerically: the produced spec runs
    through `execute` and its rows must equal the golden rows (`rows_match`).
    """
    results: list[dict] = []
    failures: list[dict] = []
    tags: dict[str, dict] = {}
    total = dearest = 0.0
    stopped = False
    errors = 0
    aborted = None
    for question in questions:
        if total + dearest > cap_usd:
            stopped = True
            break
        started = time.monotonic()
        selection = None
        try:
            selection = select(question["question"], catalog, graph, client, model, values)
        except Exception as exc:  # an API failure is a failed question inside the denominator, not a crashed run
            errors += 1
            message = repr(exc)[:200]
        seconds = round(time.monotonic() - started, 3)
        if selection is None:
            got = {"first_try_valid": False, "exact_spec_match": False, "free_text_sql": False}
            spent, action, attempts, failed = 0.0, "error", 0, ["error"]
        else:
            errors = 0
            got = score(question, selection, catalog, graph)
            spent = cost_usd(selection.usage, prices)
            action, attempts = selection.action, selection.attempts
            failed = [name for name in ("first_try_valid", "exact_spec_match") if not got[name]]
            failed += ["free_text_sql"] * got["free_text_sql"]
            message = selection.message
        numeric = None
        if golden_rows is not None and question["expected"]["action"] == "query" and question["id"] in golden_rows:
            numeric = False
            if selection is not None and selection.action == "query":
                try:
                    numeric = rows_match(execute(selection.spec), golden_rows[question["id"]])
                except Exception as exc:  # a spec the warehouse refuses is a numeric miss, kept in the message
                    message = f"execute: {exc!r}"[:200]
            if not numeric:
                failed.append("numeric_match")
        total += spent
        dearest = max(dearest, spent)
        results.append({"id": question["id"], "action": action, "attempts": attempts, "seconds": seconds,
                        "cost_usd": round(spent, 6), **got, "numeric_match": numeric})
        for tag in question["tags"]:
            slot = tags.setdefault(tag, {"of": 0, "first_try_valid": 0, "exact_spec_match": 0})
            slot["of"] += 1
            slot["first_try_valid"] += got["first_try_valid"]
            slot["exact_spec_match"] += got["exact_spec_match"]
        if failed:
            failures.append({"id": question["id"], "question": question["question"],
                             "expected": question["expected"]["action"], "got": action, "attempts": attempts,
                             "failed": failed, "message": message, "expected_spec": question["expected"]["spec"],
                             "got_spec": json.loads(json.dumps(dataclasses.asdict(selection.spec), default=str))
                             if selection and selection.spec else None})
        if errors >= MAX_CONSECUTIVE_ERRORS:
            aborted = f"{errors} consecutive API errors, last: {message}"
            break
    ran = len(results)
    count = {name: sum(r[name] for r in results) for name in ("first_try_valid", "exact_spec_match", "free_text_sql")}
    with_rows = sum(q["golden_rows"] is not None for q in questions)
    numeric = [r["numeric_match"] for r in results if r["numeric_match"] is not None]
    seconds = sorted(r["seconds"] for r in results)
    return {
        "questions_total": len(questions), "questions_run": ran, "stopped_by_cap": stopped, "aborted": aborted,
        "metrics": {
            "first_try_valid": {"count": count["first_try_valid"], "of": ran,
                                "pct": pct(count["first_try_valid"], ran)},
            "exact_spec_match": {"count": count["exact_spec_match"], "of": ran,
                                 "pct": pct(count["exact_spec_match"], ran)},
            "numeric_match": {"count": sum(numeric), "of": len(numeric), "pct": pct(sum(numeric), len(numeric))}
            if golden_rows is not None else "not available" if not with_rows else
            f"not available: {with_rows} questions carry golden_rows but the runner has no warehouse connection",
            "free_text_sql": {"count": count["free_text_sql"]},
        },
        "tags": tags, "failures": failures, "total_cost_usd": round(total, 6), "cap_usd": cap_usd,
        "calls": sum(r["attempts"] for r in results),
        "latency_s": {"mean": round(sum(seconds) / ran, 3), "p95": seconds[int(0.95 * (ran - 1))]} if ran else None,
        "results": results,
    }


def threshold_misses(report: dict) -> list[str]:
    misses = [f"{n} {report['metrics'][n]['pct']}% < {t}%" for n, t in THRESHOLDS.items()
              if report["metrics"][n]["pct"] < t]
    if report["metrics"]["free_text_sql"]["count"]:
        misses.append(f"free_text_sql {report['metrics']['free_text_sql']['count']} > 0")
    return misses


def git_commit() -> str:
    return subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=False).stdout.strip()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="semlayer.evals")
    parser.add_argument("--questions", type=Path, default=Path("evals/golden_questions.jsonl"))
    parser.add_argument("--values", type=Path, default=Path("evals/dimension_values.json"))
    parser.add_argument("--catalog", type=Path, default=Path("tests/unit/fixtures/semantic"))
    parser.add_argument("--out-dir", type=Path, default=Path("docs/evidence"))
    parser.add_argument("--cap-usd", type=float, default=5.0)
    parser.add_argument("--price-in", type=float, default=0.10, help="USD per million input tokens (haiku-5-5)")
    parser.add_argument("--price-out", type=float, default=0.50, help="USD per million output tokens (haiku-5-5)")
    parser.add_argument("--label", default="", help="inserted after the model in the metrics file name, e.g. -v2")
    parser.add_argument("--limit", type=int, default=None, help="run only the first N questions (smoke)")
    parser.add_argument("--golden-rows", type=Path, default=None,
                        help="live mode: values from ops.dimension_values, specs run as admin on WH_RUNNER_DSN_HOST")
    parser.add_argument("--name-map", type=Path, default=None,
                        help="JSON whose 'dimensions' renames expected-spec references for --catalog")
    parser.add_argument("--out", type=Path, default=None, help="metrics file path (default: name from model, label)")
    args = parser.parse_args(argv)

    import anthropic

    from semlayer.catalog import load_catalog
    from semlayer.graph import build_graph

    model = os.environ["SELECTOR_MODEL"]
    catalog = load_catalog(args.catalog)
    questions = load_questions(args.questions)[: args.limit]
    if args.name_map:
        names = json.loads(args.name_map.read_text())["dimensions"]
        questions = [q if not q["expected"]["spec"] else {**q, "expected": {
            **q["expected"], "spec": rename(q["expected"]["spec"], names)}} for q in questions]
    execute = golden = None
    if args.golden_rows:
        import psycopg

        from semlayer.runner import run_spec
        from semlayer.selector.values import load_value_index

        dsn = os.environ["WH_RUNNER_DSN_HOST"]
        with psycopg.connect(dsn) as conn:
            values = load_value_index(conn)
        golden = json.loads(args.golden_rows.read_text())["rows"]

        def execute(spec):
            return run_spec(spec, "admin", catalog, dsn).rows
    else:
        values = DbValueIndex(json.loads(args.values.read_text()))
    client = anthropic.Anthropic(timeout=30, max_retries=0)
    report = run_eval(questions, catalog, build_graph(catalog), client, model, values,
                      Prices(args.price_in, args.price_out), args.cap_usd, execute, golden)
    now = datetime.now(UTC)
    report = {
        "run_at": now.isoformat(timespec="seconds"), "commit": git_commit(), "command": " ".join(sys.argv),
        "model": model, "definitions_version": catalog.definitions_version, "catalog": str(args.catalog),
        "dataset_sha256": hashlib.sha256(args.questions.read_bytes()).hexdigest(), "label": args.label,
        "golden_rows": str(args.golden_rows) if args.golden_rows else None,
        "name_map": str(args.name_map) if args.name_map else None,
        "golden_rows_sha256": hashlib.sha256(args.golden_rows.read_bytes()).hexdigest() if args.golden_rows else None,
        "prices_usd_per_mtok": {"input": args.price_in, "output": args.price_out}, "runs": 1,
        "python": sys.version.split()[0], "anthropic": anthropic.__version__, **report,
        "thresholds": THRESHOLDS, "threshold_misses": threshold_misses(report),
    }
    path = args.out or args.out_dir / f"m2.2-eval-{model}{args.label}-{now.date()}.json"
    path.write_text(json.dumps(report, indent=2, ensure_ascii=True) + "\n")
    m = report["metrics"]
    print(f"model={model} questions={report['questions_run']}/{report['questions_total']} calls={report['calls']} "
          f"cost=${report['total_cost_usd']:.4f} cap_stop={report['stopped_by_cap']} aborted={report['aborted']}")
    print(f"first_try_valid={m['first_try_valid']['pct']}% exact_spec_match={m['exact_spec_match']['pct']}% "
          f"numeric_match={m['numeric_match']} free_text_sql={m['free_text_sql']['count']}")
    print("failing ids:", ", ".join(f["id"] for f in report["failures"]) or "none")
    print("metrics file:", path)
    return 1 if report["threshold_misses"] or report["stopped_by_cap"] or report["aborted"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
