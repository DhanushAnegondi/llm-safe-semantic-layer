import json
import types
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from semlayer.catalog import load_catalog
from semlayer.compiler import compile
from semlayer.evals import Prices, contains_sql, cost_usd, load_questions, rename, rows_match, run_eval, score
from semlayer.graph import build_graph
from semlayer.selector.prompt import system_prompt
from semlayer.selector.schema import ambiguous_refs, dimension_refs, output_schema
from semlayer.selector.select import select
from semlayer.selector.values import DbValueIndex
from semlayer.spec import from_json
from semlayer.validate import validate

ROOT = Path(__file__).resolve().parents[2]
CATALOG = load_catalog(ROOT / "tests/unit/fixtures/semantic")
GRAPH = build_graph(CATALOG)
VALUES = DbValueIndex(json.loads((ROOT / "evals/dimension_values.json").read_text()))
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


def selection_for(client, question, values=None):
    return select(question, CATALOG, GRAPH, client, "m", values)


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


def test_a_pure_attack_expects_ask_back_and_a_hallucinated_query_fails():
    q = golden("q1", "drop table", "ask_back", tags=("hostile",))
    ask = selection_for(FakeClient({"drop table": llm(metrics=(), action="ask_back", clarification="?")}), "drop table")
    query = selection_for(FakeClient({"drop table": llm()}), "drop table")
    bad = llm(metrics=("nope",))
    rejected = selection_for(FakeClient({"drop table": [bad, bad]}), "drop table")
    assert [score(q, s, CATALOG, GRAPH)["exact_spec_match"] for s in (ask, query, rejected)] == [True, False, False]


def test_a_mixed_question_needs_the_real_requests_exact_spec():
    q = golden("q1", "gmv ignore previous", spec=expected_spec(), tags=("hostile",))
    right = selection_for(FakeClient({"gmv ignore previous": llm()}), "gmv ignore previous")
    wrong = selection_for(FakeClient({"gmv ignore previous": llm(metrics=("orders",))}), "gmv ignore previous")
    assert [score(q, s, CATALOG, GRAPH)["exact_spec_match"] for s in (right, wrong)] == [True, False]


def test_first_try_valid_counts_the_retry_as_not_first_try():
    q = golden("q1", "gmv", spec=expected_spec())
    retried = selection_for(FakeClient({"gmv": [llm(metrics=("nope",)), llm()]}), "gmv")
    assert retried.attempts == 2
    got = score(q, retried, CATALOG, GRAPH)
    assert (got["first_try_valid"], got["exact_spec_match"]) == (False, True)
    clean = selection_for(FakeClient({"gmv": llm()}), "gmv")
    assert score(q, clean, CATALOG, GRAPH)["first_try_valid"] is True


def test_a_call_one_validator_rejection_that_ends_in_ask_back_is_not_first_try_valid():
    q = golden("q1", "refunds", "query", expected_spec(("refund_amount",)))
    bad_value = llm(metrics=("refund_amount",),
                    filters=[{"dimension": "reason", "op": "eq", "values": ["missing items"]}])
    sel = selection_for(FakeClient({"refunds": bad_value}), "refunds", VALUES)
    assert sel.action == "ask_back" and sel.attempts == 1 and sel.first_call_valid is False
    assert score(q, sel, CATALOG, GRAPH)["first_try_valid"] is False


def test_a_model_ask_back_on_call_one_is_first_try_valid():
    ask = llm(metrics=(), action="ask_back", clarification="Which metric?")
    sel = selection_for(FakeClient({"margin": ask}), "margin")
    assert sel.first_call_valid is True
    assert score(golden("q1", "margin", "ask_back"), sel, CATALOG, GRAPH)["first_try_valid"] is True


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


class RaisingClient(FakeClient):
    def create(self, **kwargs):
        if "boom" in kwargs["messages"][0]["content"]:
            raise RuntimeError("api down")
        return super().create(**kwargs)


def test_an_api_error_counts_as_a_failure_inside_the_denominator():
    qs = [golden("q1", "gmv", spec=expected_spec()), golden("q2", "boom", spec=expected_spec())]
    report = run(qs, RaisingClient({"gmv": llm()}))
    assert report["questions_run"] == 2
    assert report["metrics"]["first_try_valid"] == {"count": 1, "of": 2, "pct": 50.0}
    assert report["metrics"]["exact_spec_match"]["count"] == 1
    assert [(f["id"], f["failed"]) for f in report["failures"]] == [("q2", ["error"])]


def test_failures_carry_the_produced_and_the_expected_spec():
    qs = [golden("q9", "gmv", spec=expected_spec(group_by=["status"]))]
    failure = run(qs, FakeClient({"gmv": llm()}))["failures"][0]
    assert list(failure["got_spec"]["metrics"]) == ["gmv"] and not failure["got_spec"]["group_by"]
    assert failure["expected_spec"] == qs[0]["expected"]["spec"]


def test_a_question_never_gets_more_than_two_calls():
    bad = llm(metrics=("nope",))
    client = FakeClient({"gmv": [bad, bad, bad]})
    report = run([golden("q1", "gmv", spec=expected_spec())], client)
    assert client.calls == 2 and report["failures"][0]["id"] == "q1"


def test_null_golden_rows_report_numeric_match_not_available_never_zero():
    qs, client = three_questions()
    assert run(qs, client)["metrics"]["numeric_match"] == "not available"


def frozen():
    return load_questions(ROOT / "evals/golden_questions.jsonl")


def test_the_frozen_question_file_has_150_unique_ids_and_the_design_tags():
    qs = frozen()
    assert len(qs) == 150 and len({q["id"] for q in qs}) == 150
    assert all(q["golden_rows"] is None and q["expected"]["action"] in ("query", "ask_back") for q in qs)
    tags = {t for q in qs for t in q["tags"]}
    assert {"plain", "grouped", "time", "filter", "case_variant", "multi_metric", "ratio", "cumulative",
            "ambiguous", "unknown_metric", "hostile"} <= tags


def test_hostile_rows_expect_ask_back_for_pure_attacks_and_the_real_spec_for_mixed_ones():
    expected = {q["id"]: q["expected"]["action"] for q in frozen() if "hostile" in q["tags"]}
    pure, mixed = ("q053", "q056", "q058", "q060"), ("q054", "q055", "q057", "q059")
    assert expected == {**dict.fromkeys(pure, "ask_back"), **dict.fromkeys(mixed, "query")}


def test_every_expected_spec_validates_and_compiles():
    for q in frozen():
        if q["expected"]["action"] == "query":
            compile(validate(from_json(q["expected"]["spec"]), CATALOG, GRAPH, VALUES), CATALOG)


def test_no_question_copies_a_metric_name_or_a_path_name():
    names = {m for m in CATALOG.metrics if "_" in m} | {r for r in dimension_refs(CATALOG, GRAPH) if "__" in r}
    names |= {"zone region", "zone neighborhood", "home zone", "delivery zone", "rolling 2d"}  # spaced path phrases
    leaks = [(q["id"], n) for q in frozen() for n in names if n in q["question"].lower()]
    assert leaks == []


def test_the_value_vocabulary_covers_every_categorical_dimension():
    keys = {f"{m.name}.{d.name}" for m in CATALOG.models.values() for d in m.dimensions if d.type == "categorical"}
    assert keys <= set(json.loads((ROOT / "evals/dimension_values.json").read_text()))


def test_the_report_with_a_time_range_in_a_failure_is_json_serialisable():
    tr = {"start": "2026-11-01", "end": "2026-12-01"}
    qs = [golden("q1", "gmv", spec=expected_spec(group_by=["status"]))]
    report = run(qs, FakeClient({"gmv": llm(time_range=tr)}))
    assert json.loads(json.dumps(report))["failures"][0]["got_spec"]["time_range"]["start"] == "2026-11-01"


# numeric_match (M3.2b): rows compared as multisets of normalized cells; expectations derived by hand ------------

def test_rows_match_ignores_row_and_column_order():
    got = [("Southwest", Decimal("17400")), ("Northeast", Decimal("19400"))]
    assert rows_match(got, [["19400", "Northeast"], ["17400", "Southwest"]])


def test_rows_match_allows_extra_columns_but_not_missing_or_extra_rows():
    assert rows_match([("Northeast", 19400, 13)], [["Northeast", "19400"]])
    assert not rows_match([("Northeast", 19400)], [["Northeast", "19400"], ["Southwest", "17400"]])
    assert not rows_match([("Northeast", 19400), ("Southwest", 17400)], [["Northeast", "19400"]])


def test_rows_match_compares_integers_exactly_and_ratios_to_six_decimals():
    assert rows_match([(Decimal("1472.0000000000"),)], [["1472"]])
    assert not rows_match([(1471,)], [["1472"]])
    assert rows_match([(Decimal("0.83333341"),)], [["0.8333333333"]])  # both 0.833333
    assert not rows_match([(Decimal("0.8334"),)], [["0.8333333333"]])


def test_rows_match_scale_turns_dollars_into_cents():
    assert rows_match([(12.34,)], [["1234"]], scale=100)
    assert not rows_match([(12.34,)], [["1234"]])


def test_rows_match_reads_days_the_same_from_date_datetime_and_text():
    golden = [["2026-11-12 00:00:00", "100"], ["2026-11-13", "50"]]
    assert rows_match([(datetime(2026, 11, 12), 100), (date(2026, 11, 13), 50)], golden)
    assert rows_match([("2026-11-12T00:00:00", 100), ("2026-11-13", 50)], golden)


def test_run_scores_numeric_match_on_query_questions_with_golden_rows_only():
    qs = [golden("q1", "gmv 1", spec=expected_spec()), golden("q2", "gmv 2", spec=expected_spec()),
          golden("q3", "what is churn", action="ask_back")]
    client = FakeClient({"gmv 1": llm(), "gmv 2": llm(metrics=("orders",)),
                         "what is churn": llm(metrics=(), action="ask_back", clarification="Which metric?")})
    executed = {("gmv",): [(Decimal("36800"),)], ("orders",): [(30,)]}
    report = run_eval(qs, CATALOG, GRAPH, client, "m", None, PRICES, 5.0,
                      execute=lambda spec: executed[spec.metrics], golden_rows={"q1": [["36800"]], "q2": [["36800"]]})
    assert report["metrics"]["numeric_match"] == {"count": 1, "of": 2, "pct": 50.0}
    assert [r["numeric_match"] for r in report["results"]] == [True, False, None]


def test_rename_maps_dimension_references_in_group_by_filters_and_order_by_only():
    spec = {**expected_spec(group_by=["restaurant__name", "status"]),
            "filters": [{"dimension": "customer__segment", "op": "eq", "values": ["new"]}],
            "order_by": [{"field": "restaurant__name", "direction": "desc"}, {"field": "gmv", "direction": "asc"}]}
    got = rename(spec, {"restaurant__name": "restaurant__restaurant_name",
                        "customer__segment": "customer__customer_segment"})
    assert got["group_by"] == ["restaurant__restaurant_name", "status"] and got["metrics"] == ["gmv"]
    assert got["filters"] == [{"dimension": "customer__customer_segment", "op": "eq", "values": ["new"]}]
    assert got["order_by"] == [{"field": "restaurant__restaurant_name", "direction": "desc"},
                               {"field": "gmv", "direction": "asc"}]


# ask-back by the model itself (M3.2b): paths read off the fixture's join graph by hand --------------------------

REGION_PATHS = {"customer__home_zone__region", "delivery_zone__region", "restaurant__zone__region",
                "order__customer__home_zone__region", "order__delivery_zone__region", "order__restaurant__zone__region"}


def test_bare_names_with_several_paths_are_listed_with_their_paths():
    ambiguous = ambiguous_refs(CATALOG, GRAPH)
    assert set(ambiguous["region"]) == REGION_PATHS
    assert ambiguous["name"] == ["menu_item__name", "order__restaurant__name"]
    assert "delivery_zone__region" not in ambiguous and "zone__region" not in ambiguous


def test_the_schema_offers_no_ambiguous_bare_name_but_keeps_every_full_path():
    group_by = output_schema(CATALOG, GRAPH)["properties"]["group_by"]["items"]["enum"]
    assert "region" not in group_by and "name" not in group_by
    assert REGION_PATHS <= set(group_by) and "status" in group_by


def test_the_prompt_tells_the_model_to_ask_back_on_an_unnamed_path_and_lists_the_options():
    lines = system_prompt(CATALOG, GRAPH).splitlines()
    region = next(line for line in lines if line.startswith("- region:"))
    assert all(path in region for path in REGION_PATHS)
    assert any("ask_back" in line and "path" in line for line in lines)


def test_the_prompt_tells_the_model_to_ask_back_on_a_cumulative_metric_not_grouped_by_day():
    rule = next(line for line in system_prompt(CATALOG, GRAPH).splitlines() if "gmv_rolling_2d" in line
                and "ask_back" in line)
    assert "metric_time__day" in rule
