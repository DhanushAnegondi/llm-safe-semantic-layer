"""Eval runner for the Claude selector (M2.2). Stub: behaviour lands in the next commit."""
import json
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Prices:
    input: float
    output: float


def load_questions(path: Path) -> list[dict]:
    return [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]


def score(question, selection, catalog, graph) -> dict:
    return {"first_try_valid": False, "exact_spec_match": False, "free_text_sql": False}


def cost_usd(usage, prices) -> float:
    return 0.0


def contains_sql(spec) -> bool:
    return False


def run_eval(questions, catalog, graph, client, model, values, prices, cap_usd) -> dict:
    return {}
