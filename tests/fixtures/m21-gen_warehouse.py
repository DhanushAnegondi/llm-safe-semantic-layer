import sys

ORDERS = [
    (1, "delivered", 1, 1, 9, 1000, 200, "r10", "c1"),
    (2, "delivered", 1, 1, 12, 1500, 250, "r10", "c2"),
    (3, "delivered", 2, 1, 13, 2000, 300, "r20", "c1"),
    (4, "refunded", 2, 1, 18, 2500, 300, "r20", "c2"),
    (5, "cancelled", 1, 1, 19, 900, 100, "r10", "c1"),
    (6, "delivered", 2, 1, 20, 800, 150, None, "c2"),
    (7, "delivered", 1, 1, 23, 1200, 200, "r10", None),
    (8, "delivered", 2, 2, 8, 1100, 150, "r20", "c2"),
    (9, "delivered", 1, 2, 10, 1700, 250, "r10", "c1"),
    (10, "refunded", 1, 2, 12, 2200, 300, "r10", "c2"),
    (11, "cancelled", 2, 2, 13, 600, 100, "r20", "c1"),
    (12, "delivered", 1, 2, 15, 1300, 200, None, "c2"),
    (13, "delivered", 2, 2, 19, 1900, 300, "r20", "c1"),
    (14, "placed", 1, 2, 21, 700, 100, "r10", "c2"),
    (15, "delivered", 1, 1, 10, 1100, 200, "r10", "c1"),
    (16, "delivered", 2, 1, 11, 1400, 200, "r20", "c2"),
    (17, "delivered", 1, 1, 14, 1600, 250, None, "c1"),
    (18, "delivered", 1, 1, 15, 1800, 250, "r10", "c2"),
    (19, "refunded", 2, 1, 16, 2100, 300, "r20", None),
    (20, "delivered", 2, 2, 9, 1000, 150, "r20", "c2"),
    (21, "delivered", 2, 2, 11, 900, 150, None, "c1"),
    (22, "delivered", 1, 2, 14, 1400, 200, "r10", "c2"),
    (23, "cancelled", 2, 2, 16, 500, 100, "r20", "c1"),
    (24, "delivered", 1, 2, 18, 2000, 300, "r10", "c2"),
    (25, "delivered", 1, 1, 17, 1000, 200, "r10", "c1"),
    (26, "delivered", 2, 1, 21, 1200, 150, "r20", "c2"),
    (27, "delivered", 2, 2, 17, 1500, 250, "r20", "c1"),
    (28, "delivered", 1, 2, 20, 1600, 250, "r10", "c2"),
    (29, "cancelled", 1, 1, 22, 800, 100, "r10", "c1"),
    (30, "delivered", 2, 2, 12, 1000, 200, None, "c2"),
]
REFUNDS = [
    (1, 1, 100, "2026-12-01 11:00", "m1", "late"),
    (2, 4, 700, "2026-12-04 10:00", "m2", "missing_item"),
    (3, 4, 200, "2026-12-04 11:00", "m2", "late"),
    (4, 10, 500, "2026-12-03 09:00", None, "cold"),
    (5, 19, 300, "2026-12-03 15:00", "m2", "late"),
    (6, 12, 400, "2026-12-02 16:00", None, "cold"),
]
REST = {"r10": "10", "r20": "20"}
REGION = {1: "northeast", 2: "southwest"}
ITEM = {1: "00000000-0000-0000-0000-0000000000a1", 2: "00000000-0000-0000-0000-0000000000a2"}
ITEM_OF = {"m1": ITEM[1], "m2": ITEM[2]}
CUSTOMER = {"c1": "00000000-0000-0000-00c1-000000000001", "c2": "00000000-0000-0000-00c2-000000000002"}


def uid(prefix, n):
    return f"00000000-0000-0000-{prefix}-{n:012d}"


def q(value):
    return "null" if value is None else f"'{value}'"


def lines():
    yield ("insert into core.dim_zone (zone_id, neighborhood, region) values "
           "(1, 'Mission', 'northeast'), (2, 'Sunset', 'southwest');")
    yield ("insert into core.dim_restaurant (restaurant_id, name, cuisine, zone_id, lat, lon, price_tier, is_active) "
           "values (10, 'Taqueria', 'mexican', 1, 37.7, -122.4, 1, true), "
           "(20, 'Pho Place', 'vietnamese', 2, 37.7, -122.5, 2, true);")
    yield ("insert into core.dim_customer (customer_id, home_zone_id, segment, signup_date) values "
           f"('{CUSTOMER['c1']}', 1, 'new', '2026-01-01'), ('{CUSTOMER['c2']}', 2, 'power', '2026-01-01');")
    yield ("insert into core.dim_menu_item (menu_item_id, restaurant_id, meal_id, name, category, area, price_cents, "
           f"is_active) values ('{ITEM[1]}', 10, 1, 'Burrito', 'tacos', 'Mexican', 200, true), "
           f"('{ITEM[2]}', 20, 2, 'Pho', 'soup', 'Vietnamese', 500, true);")
    for n, status, zone, day, hour, sub, fee, rest, cust in ORDERS:
        local = f"2026-12-{day:02d} {hour:02d}:{30 if hour == 23 else 0:02d}"
        yield ("insert into core.fct_orders (order_id, customer_id, restaurant_id, delivery_zone_id, region, status, "
               "placed_at, placed_at_local, subtotal_cents, delivery_fee_cents, last_seq, last_arrival_hour) values "
               f"('{uid('0001', n)}', {q(CUSTOMER.get(cust))}, {q(REST.get(rest))}, {zone}, "
               f"'{REGION[zone]}', '{status}', timestamp '{local}' at time zone 'America/Los_Angeles', '{local}', "
               f"{sub}, {fee}, 1, '2026-12-03 00:00+00');")
        rest_id = REST.get(rest) or {1: "10", 2: "20"}[zone]
        parts = [(1, 1, sub)] if n % 2 == 0 else [(1, 2, sub - 200), (2, 1, 200)]
        values = ", ".join(
            f"('{uid('0001', n)}', {line}, '{ITEM[zone]}', {rest_id}, '{REGION[zone]}', {qty}, {total // qty}, "
            f"{total}, '{local}', '{local[:10]}')" for line, qty, total in parts)
        yield ("insert into core.fct_order_items (order_id, line_no, menu_item_id, restaurant_id, region, quantity, "
               f"unit_price_cents, line_total_cents, placed_at_local, placed_date_local) values {values};")
    placed = {order[0]: order for order in ORDERS}
    for rid, order, amount, local, item, reason in REFUNDS:
        _, _, zone, day, hour, *_ = placed[order]
        yield ("insert into core.fct_refunds (refund_id, order_id, region, delivery_zone_id, menu_item_id, reason, "
               "amount_cents, refunded_at, refunded_at_local, refunded_date_local, order_placed_at_local, "
               "order_placed_date_local) values "
               f"('{uid('00f1', rid)}', '{uid('0001', order)}', '{REGION[zone]}', {zone}, {q(ITEM_OF.get(item))}, "
               f"'{reason}', {amount}, timestamp '{local}' at time zone 'America/Los_Angeles', '{local}', "
               f"'{local[:10]}', '2026-12-{day:02d} {hour:02d}:00', '2026-12-{day:02d}');")


if __name__ == "__main__":
    sys.stdout.write("\n".join(lines()) + "\n")
