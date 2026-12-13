from hypothesis import given, settings
from strategies import key_of, multi_metric_specs

CASES = settings(max_examples=2_500, deadline=None)


@CASES
@given(spec=multi_metric_specs)
def test_multi_metric_equals_alone(run, spec):
    together = run(spec)
    for metric in spec["metrics"]:
        alone = {key_of(r, spec["metrics"]): r[metric] for r in run({**spec, "metrics": [metric]})}
        in_spec = {key_of(r, spec["metrics"]): r[metric] for r in together}
        assert {k: v for k, v in in_spec.items() if v is not None} == {
            k: v for k, v in alone.items() if v is not None}


def test_example_two_metrics_from_two_models_by_restaurant(run):
    rows = run({"metrics": ["gmv", "refund_amount"], "group_by": ["restaurant__name"]})
    assert {r["restaurant__name"]: (r["gmv"], r["refund_amount"]) for r in rows} == {
        "Taqueria": (16500, 600), "Pho Place": (14700, 1200), None: (5600, 400)}
