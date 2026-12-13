"""PLAN result 7: p95 compile latency, cache miss and cache hit, on every query spec of the golden questions.

Run from the repo root: uv run python scripts/evidence/m4_compile_latency.py > docs/evidence/m4-compile-latency.txt
"""
import json
import platform
import statistics
import subprocess
import sys
import time
from pathlib import Path

from semlayer import compiler
from semlayer.catalog import load_catalog
from semlayer.evals import load_questions, rename
from semlayer.graph import build_graph
from semlayer.spec import from_json
from semlayer.validate import validate

PASSES = 5


def p95(samples: list[float]) -> float:
    return statistics.quantiles(samples, n=20)[-1]


catalog = load_catalog(Path("semantic"))
graph = build_graph(catalog)
names = json.loads(Path("evals/catalog_map-semantic.json").read_text())["dimensions"]
specs = []
for q in load_questions(Path("evals/golden_questions.jsonl")):
    if q["expected"]["action"] != "query":
        continue
    try:
        specs.append(validate(from_json(rename(q["expected"]["spec"], names)), catalog, graph, None))
    except Exception as error:  # a spec the certified catalog cannot express (q101) is reported, not timed
        print(f"skip {q['id']}: {type(error).__name__}: {error}")

miss, hit = [], []
for _ in range(PASSES):
    compiler._cache.clear()
    for spec in specs:
        start = time.perf_counter()
        compiler.compile(spec, catalog)
        miss.append((time.perf_counter() - start) * 1000)
    for spec in specs:
        start = time.perf_counter()
        compiler.compile(spec, catalog)
        hit.append((time.perf_counter() - start) * 1000)

commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
print(f"commit {commit}")
print(f"command uv run python {sys.argv[0]}")
print(f"python {platform.python_version()} machine {platform.machine()}")
print(f"definitions_version {catalog.definitions_version[:19]}")
print(f"specs {len(specs)} passes {PASSES} samples {len(miss)} each")
print(f"cache miss ms: p50 {statistics.median(miss):.2f} p95 {p95(miss):.2f} max {max(miss):.2f} (target p95 < 200)")
print(f"cache hit  ms: p50 {statistics.median(hit):.3f} p95 {p95(hit):.3f} max {max(hit):.3f} (target p95 < 20)")
