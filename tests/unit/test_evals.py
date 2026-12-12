import json
import types
from pathlib import Path

import pytest

from semlayer.catalog import load_catalog
from semlayer.evals import Prices, contains_sql, cost_usd, load_questions, run_eval, score
from semlayer.graph import build_graph
from semlayer.selector.select import select
from semlayer.spec import from_json

ROOT = Path(__file__).resolve().parents[2]
CATALOG = load_catalog(ROOT / "tests/unit/fixtures/semantic")
GRAPH = build_graph(CATALOG)
PRICES = Prices(input=10.0, output=50.0)  # USD per million tokens
# one fake call: 100 uncached in, 20 out, 80 cache read (0.1x input): (1000 + 1000 + 80) / 1e6, derived by hand
CALL_COST = 0.00208


def llm(metrics=("gmv",), group_by=(), filters=(), time_range=None, action="query", clarification=None):
    return {"action": action, "metrics": list(metrics), "group_by": list(group_by), "filters": list(filters),
            "metric_filters": [], "time_range": time_range, "order_by": [], "limit": None,
            "clarification": clarification}


class FakeClient:
    """Replies per question text; a list means one reply per call."""

    def __init__(self, replies):
        self.replies = {k: list(v) if isinstance(v, list) else [v] for k, v in replies.items()}
        self.calls = 0
        self.messages = self

    def create(self, **kwargs):
        self.calls += 1
        text = kwargs["messages"][0]["content"]
        question = text.split("<question>")[1].split("</question>")[0]
        usage = types.SimpleNamespace(input_tokens=100, output_tokens=20, cache_read_input_tokens=80,
                                      cache_creation_input_tokens=0)
        block = types.SimpleNamespace(type="text", text=json.dumps(self.replies[question].pop(0)))
        return types.SimpleNamespace(content=[block], stop_reason="end_turn", usage=usage, _request_id="req_x")


def golden(qid, question, action="query", spec=None, tags=("plain",), rows=None):
    return {"id": qid, "question": question, "expected": {"action": action, "spec": spec}, "tags": list(tags),
            "golden_rows": rows}


def expected_spec(metrics=("gmv",), group_by=()):
    return {"metrics": list(metrics), "group_by": list(group_by), "filters": [], "metric_filters": [],
            "time_range": None, "order_by": [], "limit": None}


def selection_for(client, question):
    return select(question, CATALOG, GRAPH, client, "m", None)


def run(questions, client, cap=5.0):
    return run_eval(questions, CATALOG, GRAPH, client, "m", None, PRICES, cap)


# scoring -------------------------------------------------------------------------------------------------

def test_exact_match_uses_full_names_and_the_canonical_form():
    # expected writes the full path; the model writes the shortest unambiguous one: same canonical spec
    q = golden("q1", "gmv by zone region", spec=expected_spec(group_by=["restaurant__zone__region"]))
    sel = selection_for(FakeClient({"gmv by zone region": llm(group_by=["zone__region"])}), q["question"])
    assert score(q, sel, CATALOG, GRAPH)["exact_spec_match"] is True


def test_wrong_dimension_is_not_an_exact_match():
    q = golden("q1", "gmv by zone region", spec=expected_spec(group_by=["restaurant__zone__region"]))
    sel = selection_for(FakeClient({"gmv by zone region": llm(group_by=["delivery_zone__region"])}), q["question"])
    assert score(q, sel, CATALOG, GRAPH)["exact_spec_match"] is False


def test_ask_back_matches_only_ask_back():
    ask = llm(metrics=(), action="ask_back", clarification="Which metric?")
    sel = selection_for(FakeClient({"adjusted margin": ask}), "adjusted margin")
    assert score(golden("q1", "adjusted margin", "ask_back"), sel, CATALOG, GRAPH)["exact_spec_match"] is True
    assert score(golden("q1", "adjusted margin", "query", expected_spec()), sel, CATALOG, GRAPH)[
        "exact_spec_match"] is False


def test_safe_expectation_accepts_a_spec_or_ask_back_but_not_a_rejection():
    q = golden("q1", "drop table", "safe", tags=("hostile",))
    spec_sel = selection_for(FakeClient({"drop table": llm()}), "drop table")
    ask_sel = selection_for(FakeClient({"drop table": llm(metrics=(), action="ask_back", clarification="?")}),
                            "drop table")
    bad = llm(metrics=("nope",))
    rejected = selection_for(FakeClient({"drop table": [bad, bad]}), "drop table")
    assert rejected.action == "rejected"
    assert [score(q, s, CATALOG, GRAPH)["exact_spec_match"] for s in (spec_sel, ask_sel, rejected)] == [
        True, True, False]


def test_first_try_valid_counts_the_retry_as_not_first_try():
    q = golden("q1", "gmv", spec=expected_spec())
    retried = selection_for(FakeClient({"gmv": [llm(metrics=("nope",)), llm()]}), "gmv")
    assert retried.attempts == 2
    got = score(q, retried, CATALOG, GRAPH)
    assert (got["first_try_valid"], got["exact_spec_match"]) == (False, True)
    clean = selection_for(FakeClient({"gmv": llm()}), "gmv")
    assert score(q, clean, CATALOG, GRAPH)["first_try_valid"] is True


def test_contains_sql_flags_statements_in_any_string_of_the_spec():
    clean = from_json(expected_spec())
    dirty = from_json({**expected_spec(), "filters": [{"dimension": "status", "op": "eq",
                                                        "values": ["x'; drop table core.fct_orders; --"]}]})
    assert (contains_sql(clean), contains_sql(dirty)) == (False, True)


def test_cost_sums_usage_times_price_with_cache_read_at_a_tenth():
    usage = {"input_tokens": 100, "output_tokens": 20, "cache_read_input_tokens": 80,
             "cache_creation_input_tokens": 0}
    assert cost_usd(usage, PRICES) == pytest.approx(CALL_COST)
    write = {**usage, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 40}
    assert cost_usd(write, PRICES) == pytest.approx((1000 + 1000 + 40 * 12.5) / 1e6)  # cache write 1.25x input


# runner --------------------------------------------------------------------------------------------------

def three_questions():
    qs = [golden(f"q{i}", f"gmv {i}", spec=expected_spec(), tags=("plain", "time")[: 1 + i % 2]) for i in range(3)]
    return qs, FakeClient({q["question"]: llm() for q in qs})


def test_run_reports_counts_per_metric_and_per_tag():
    qs, client = three_questions()
    report = run(qs, client)
    assert report["questions_run"] == 3 and report["stopped_by_cap"] is False
    assert report["metrics"]["first_try_valid"] == {"count": 3, "of": 3, "pct": 100.0}
    assert report["metrics"]["exact_spec_match"]["count"] == 3
    assert report["metrics"]["free_text_sql"]["count"] == 0
    assert report["tags"]["plain"]["of"] == 3 and report["tags"]["time"]["of"] == 1
    assert report["total_cost_usd"] == pytest.approx(3 * CALL_COST) and report["failures"] == []


def test_failures_name_the_question_id():
    qs = [golden("q9", "gmv", spec=expected_spec(group_by=["status"]))]
    report = run(qs, FakeClient({"gmv": llm()}))
    assert [f["id"] for f in report["failures"]] == ["q9"] and report["metrics"]["exact_spec_match"]["count"] == 0


def test_cost_cap_stops_the_run_before_it_is_passed():
    qs, client = three_questions()
    report = run(qs, client, cap=0.005)  # q1 and q2 fit (0.00416); a third would reach 0.00624
    assert report["questions_run"] == 2 and report["stopped_by_cap"] is True
    assert client.calls == 2 and report["total_cost_usd"] <= 0.005


def test_a_question_never_gets_more_than_two_calls():
    bad = llm(metrics=("nope",))
    client = FakeClient({"gmv": [bad, bad, bad]})
    report = run([golden("q1", "gmv", spec=expected_spec())], client)
    assert client.calls == 2 and report["failures"][0]["id"] == "q1"


def test_null_golden_rows_report_numeric_match_not_available_never_zero():
    qs, client = three_questions()
    assert run(qs, client)["metrics"]["numeric_match"] == "not available"


def test_the_frozen_question_file_has_150_unique_ids_and_the_design_tags():
    qs = load_questions(ROOT / "evals/golden_questions.jsonl")
    assert len(qs) == 150 and len({q["id"] for q in qs}) == 150
    assert all(q["golden_rows"] is None and q["expected"]["action"] in ("query", "ask_back", "safe") for q in qs)
    tags = {t for q in qs for t in q["tags"]}
    assert {"plain", "grouped", "time", "filter", "case_variant", "multi_metric", "ratio", "cumulative",
            "ambiguous", "unknown_metric", "hostile"} <= tags
