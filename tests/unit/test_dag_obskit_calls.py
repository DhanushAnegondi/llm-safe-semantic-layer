import ast
import inspect
from pathlib import Path

import pytest

from obskit import emit

DAGS = sorted((Path(__file__).resolve().parents[2] / "dags").glob("*.py"))


def emit_keywords(path: Path) -> list[set[str]]:
    calls = [n for n in ast.walk(ast.parse(path.read_text())) if isinstance(n, ast.Call)]
    return [{k.arg for k in c.keywords} for c in calls if getattr(c.func, "id", None) == "emit"]


@pytest.mark.parametrize("path", DAGS, ids=lambda p: p.stem)
def test_every_dag_emit_call_passes_only_keywords_emit_accepts_so_the_obskit_task_cannot_typeerror(path):
    accepted = set(inspect.signature(emit).parameters)
    for keywords in emit_keywords(path):
        assert keywords <= accepted, f"{path.name}: {sorted(keywords - accepted)}"


def dq_run_calls(path: Path) -> list[ast.Call]:
    calls = [n for n in ast.walk(ast.parse(path.read_text())) if isinstance(n, ast.Call)]
    return [c for c in calls if isinstance(c.func, ast.Attribute) and ast.unparse(c.func) == "dqkit.run"]


@pytest.mark.parametrize("path", DAGS, ids=lambda p: p.stem)
def test_every_dag_dq_run_passes_results_dsn_so_ops_dq_result_records_the_gate(path):
    for call in dq_run_calls(path):
        assert "results_dsn" in {k.arg for k in call.keywords}, f"{path.name}:{call.lineno}"
