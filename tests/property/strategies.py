from datetime import date, timedelta

from hypothesis import strategies as st

ADDITIVE = ["orders", "delivered_orders", "gmv", "delivery_fees", "items_ordered", "ordered_item_value",
            "refund_amount"]
ORDER_LEVEL = ["orders", "delivered_orders", "gmv", "delivery_fees"]
DIMENSIONS = ["restaurant__name", "customer__segment", "delivery_zone__region", "metric_time__day"]
LINE_LEVEL = ["menu_item__category", "menu_item__name"]
DAYS = st.integers(0, 6).map(lambda i: date(2026, 11, 30) + timedelta(days=i))


def spec_object(metrics, group_by, window):
    obj = {"metrics": metrics, "group_by": group_by}
    if window is not None:
        obj["time_range"] = {"start": window[0].isoformat(), "end": window[1].isoformat()}
    return obj


windows = st.none() | st.tuples(DAYS, DAYS).filter(lambda p: p[0] < p[1])
metric_sets = st.lists(st.sampled_from(ADDITIVE), min_size=1, max_size=3, unique=True)
group_sets = st.lists(st.sampled_from(DIMENSIONS), max_size=3, unique=True)

specs = st.builds(spec_object, metric_sets, group_sets, windows)
multi_metric_specs = st.builds(spec_object, st.lists(st.sampled_from(ADDITIVE), min_size=2, max_size=3, unique=True),
                               group_sets, windows)
fan_out_specs = st.builds(
    spec_object,
    st.tuples(st.sampled_from(ORDER_LEVEL), st.lists(st.sampled_from(ADDITIVE), max_size=2, unique=True)).map(
        lambda p: list(dict.fromkeys([p[0], *p[1]]))),
    st.tuples(st.lists(st.sampled_from(LINE_LEVEL), min_size=1, max_size=2, unique=True), group_sets).map(
        lambda p: list(dict.fromkeys(p[0] + p[1]))),
    windows,
)


def key_of(row: dict, metrics: list[str]) -> tuple:
    return tuple(sorted(repr(v) for k, v in row.items() if k not in metrics))
