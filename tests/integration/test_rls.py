import conftest
import psycopg
import psycopg.sql
import pytest
from psycopg import errors

REGIONS = ["northeast", "northwest", "southeast", "southwest"]
FACTS = ["fct_orders", "fct_order_items", "fct_refunds"]

OIDS = [f"00000000-0000-0000-0000-00000000000{i}" for i in range(1, 6)]
R = [f"00000000-0000-0000-0000-0000000000a{i}" for i in range(1, 4)]
MENU = "00000000-0000-0000-0000-0000000000b1"
CUSTOMER = "00000000-0000-0000-0000-0000000000c1"

EXPECTED = {
    "analyst_northeast": {"fct_orders": 3, "fct_order_items": 2, "fct_refunds": 1},
    "analyst_northwest": {"fct_orders": 2, "fct_order_items": 1, "fct_refunds": 2},
    "analyst_southeast": {"fct_orders": 0, "fct_order_items": 0, "fct_refunds": 0},
    "analyst_southwest": {"fct_orders": 0, "fct_order_items": 0, "fct_refunds": 0},
    "admin": {"fct_orders": 5, "fct_order_items": 3, "fct_refunds": 3},
}

EXPECTED_PK = {
    "core.dim_zone": ["zone_id"],
    "core.dim_restaurant": ["restaurant_id"],
    "core.dim_menu_item": ["menu_item_id"],
    "core.dim_customer": ["customer_id"],
    "core.dim_courier": ["courier_id"],
    "core.dim_date": ["date_key"],
    "core.fct_orders": ["order_id"],
    "core.fct_order_items": ["order_id", "line_no"],
    "core.fct_refunds": ["refund_id"],
    "core.fct_weather_hourly": ["hour_utc"],
    "ops.batch_log": ["pipeline", "interval_start"],
    "ops.dq_result": ["pipeline", "check_name", "interval_start"],
    "ops.alert": ["alert_id"],
    "ops.metric_drift": ["metric", "day"],
    "ops.dimension_values": ["dimension", "value"],
    "ops.analyst_region": ["role_name"],
    "ops.query_audit": ["audit_id"],
}
EXPECTED_UNIQUE = {
    ("core.dim_menu_item", ("restaurant_id", "meal_id")),
    ("ops.alert", ("dedup_key",)),
}
EXPECTED_FK = {
    ("core.dim_restaurant", "zone_id", "core.dim_zone"),
    ("core.dim_menu_item", "restaurant_id", "core.dim_restaurant"),
    ("core.dim_customer", "home_zone_id", "core.dim_zone"),
    ("core.dim_courier", "home_zone_id", "core.dim_zone"),
    ("core.fct_orders", "customer_id", "core.dim_customer"),
    ("core.fct_orders", "restaurant_id", "core.dim_restaurant"),
    ("core.fct_orders", "courier_id", "core.dim_courier"),
    ("core.fct_orders", "delivery_zone_id", "core.dim_zone"),
    ("core.fct_orders", "placed_date_local", "core.dim_date"),
    ("core.fct_order_items", "order_id", "core.fct_orders"),
    ("core.fct_order_items", "menu_item_id", "core.dim_menu_item"),
    ("core.fct_order_items", "restaurant_id", "core.dim_restaurant"),
    ("core.fct_refunds", "order_id", "core.fct_orders"),
    ("core.fct_refunds", "menu_item_id", "core.dim_menu_item"),
}


@pytest.fixture(scope="module")
def seeded(warehouse):
    with psycopg.connect(warehouse["super"], autocommit=True) as conn:
        conn.execute("insert into core.dim_zone (zone_id, neighborhood, region) values "
                     "(1, 'Marina', 'northwest'), (2, 'Mission', 'northeast')")
        conn.execute("insert into core.dim_restaurant (restaurant_id, name, cuisine, zone_id, lat, lon, "
                     "price_tier, is_active) values (10, 'r', 'thai', 1, 37.8, -122.4, 2, true)")
        conn.execute("insert into core.dim_menu_item (menu_item_id, restaurant_id, meal_id, name, category, "
                     "area, price_cents, is_active) values (%s, 10, 1, 'm', 'c', 'a', 900, true)", (MENU,))
        conn.execute("insert into core.dim_customer (customer_id, home_zone_id, segment, signup_date) "
                     "values (%s, 1, 'new', date '2026-01-01')", (CUSTOMER,))
        regions = ["northeast"] * 3 + ["northwest"] * 2
        zones = [2] * 3 + [1] * 2
        for oid, region, zone in zip(OIDS, regions, zones):
            conn.execute("insert into core.fct_orders (order_id, delivery_zone_id, region, status, last_seq, "
                         "last_arrival_hour) values (%s, %s, %s, 'placed', 1, timestamptz '2026-12-01 00:00+00')",
                         (oid, zone, region))
        for oid, line, region in [(OIDS[0], 1, "northeast"), (OIDS[0], 2, "northeast"), (OIDS[3], 1, "northwest")]:
            conn.execute("insert into core.fct_order_items (order_id, line_no, menu_item_id, restaurant_id, "
                         "region, quantity, unit_price_cents, line_total_cents, placed_at_local, "
                         "placed_date_local) values (%s, %s, %s, 10, %s, 1, 900, 900, "
                         "timestamp '2026-12-01 12:00', date '2026-12-01')", (oid, line, MENU, region))
        for rid, oid, region, zone in [(R[0], OIDS[0], "northeast", 2), (R[1], OIDS[3], "northwest", 1),
                                       (R[2], OIDS[4], "northwest", 1)]:
            conn.execute("insert into core.fct_refunds (refund_id, order_id, region, delivery_zone_id, reason, "
                         "amount_cents, refunded_at, refunded_at_local, refunded_date_local, "
                         "order_placed_at_local, order_placed_date_local) values (%s, %s, %s, %s, 'late', 100, "
                         "timestamptz '2026-12-02 00:00+00', timestamp '2026-12-01 16:00', date '2026-12-01', "
                         "timestamp '2026-12-01 12:00', date '2026-12-01')", (rid, oid, region, zone))
    return warehouse


def counts_as(dsn, role, via_set_role):
    out = {}
    with psycopg.connect(dsn) as conn:
        conn.execute("set transaction read only")
        if via_set_role:
            conn.execute(psycopg.sql.SQL("set local role {}").format(psycopg.sql.Identifier(role)))
        for table in FACTS:
            out[table] = conn.execute(f"select count(*) from core.{table}").fetchone()[0]
    return out


@pytest.mark.parametrize("role", list(EXPECTED))
def test_runner_set_local_role_sees_only_its_region(seeded, role):
    assert counts_as(seeded["as"]("semlayer_runner"), role, True) == EXPECTED[role]


def test_analyst_rows_all_carry_its_region(seeded):
    with psycopg.connect(seeded["as"]("semlayer_runner")) as conn:
        conn.execute("set transaction read only")
        conn.execute("set local role analyst_northeast")
        regions = {r[0] for r in conn.execute("select region from core.fct_orders")}
    assert regions == {"northeast"}


def test_current_user_is_switched_role(seeded):
    with psycopg.connect(seeded["as"]("semlayer_runner")) as conn:
        conn.execute("set local role analyst_northwest")
        assert conn.execute("select current_user, session_user").fetchone() == (
            "analyst_northwest", "semlayer_runner")


def test_runner_without_set_role_reads_no_core(seeded):
    with psycopg.connect(seeded["as"]("semlayer_runner")) as conn:
        with pytest.raises(errors.InsufficientPrivilege):
            conn.execute("select count(*) from core.fct_orders")


def test_runner_cannot_become_loader_or_ontology_reader(seeded):
    for role in ("loader", "ontology_reader", "sim_reader"):
        with psycopg.connect(seeded["as"]("semlayer_runner")) as conn:
            with pytest.raises(errors.InsufficientPrivilege):
                conn.execute(psycopg.sql.SQL("set local role {}").format(psycopg.sql.Identifier(role)))


def test_analyst_role_cannot_write_in_read_only_txn(seeded):
    with psycopg.connect(seeded["as"]("semlayer_runner")) as conn:
        conn.execute("set transaction read only")
        conn.execute("set local role analyst_northeast")
        with pytest.raises(errors.ReadOnlySqlTransaction):
            conn.execute("update ops.analyst_region set region = region")


def test_runner_writes_audit_and_reads_value_index(seeded):
    with psycopg.connect(seeded["as"]("semlayer_runner")) as conn:
        conn.execute("insert into ops.query_audit (session_user_name, caller_role, status) "
                     "values ('semlayer_runner', 'admin', 'ok')")
        assert conn.execute("select count(*) from ops.dimension_values").fetchone()[0] == 0
        with pytest.raises(errors.InsufficientPrivilege):
            conn.execute("select count(*) from ops.query_audit")


def test_ontology_reader_selects_core_all_rows_not_ops_or_staging(seeded):
    dsn = seeded["as"]("ontology_reader")
    assert counts_as(dsn, "ontology_reader", False) == EXPECTED["admin"]
    for table in ("ops.alert", "ops.analyst_region", "staging.osm_restaurant"):
        with psycopg.connect(dsn) as conn:
            with pytest.raises(errors.InsufficientPrivilege):
                conn.execute(f"select count(*) from {table}")


def test_sim_reader_reads_dims_not_facts(seeded):
    with psycopg.connect(seeded["as"]("sim_reader")) as conn:
        assert conn.execute("select count(*) from core.dim_zone").fetchone()[0] == 2
        assert conn.execute("select count(*) from core.fct_weather_hourly").fetchone()[0] == 0
        with pytest.raises(errors.InsufficientPrivilege):
            conn.execute("select count(*) from core.fct_orders")


def test_loader_owner_bypasses_rls_and_owns_schemas(seeded):
    dsn = seeded["as"]("loader")
    assert counts_as(dsn, "loader", False) == EXPECTED["admin"]
    with psycopg.connect(dsn) as conn:
        owners = conn.execute("select nspname, pg_get_userbyid(nspowner) from pg_namespace "
                              "where nspname in ('staging','core','ops')").fetchall()
    assert sorted(owners) == [("core", "loader"), ("ops", "loader"), ("staging", "loader")]


def test_rls_enabled_on_the_three_facts_only(seeded):
    with psycopg.connect(seeded["super"]) as conn:
        rows = conn.execute("select relname, relrowsecurity from pg_class where relnamespace = "
                            "'core'::regnamespace and relkind = 'r' order by relname").fetchall()
    assert {n for n, on in rows if on} == set(FACTS)


def test_analyst_region_maps_each_analyst_role(seeded):
    with psycopg.connect(seeded["super"]) as conn:
        rows = conn.execute("select role_name, region from ops.analyst_region order by 1").fetchall()
    assert rows == [(f"analyst_{r}", r) for r in REGIONS]


def test_primary_keys_and_uniques(seeded):
    with psycopg.connect(seeded["super"]) as conn:
        rows = conn.execute(
            "select c.contype, c.conrelid::regclass::text, "
            "(select array_agg(a.attname::text order by k.ord) "
            "from unnest(c.conkey) with ordinality k(attnum, ord) "
            "join pg_attribute a on a.attrelid = c.conrelid and a.attnum = k.attnum) "
            "from pg_constraint c where c.contype in ('p', 'u') "
            "and c.connamespace in ('core'::regnamespace, 'ops'::regnamespace)"
        ).fetchall()
    assert {t: cols for kind, t, cols in rows if kind == "p"} == EXPECTED_PK
    assert {(t, tuple(cols)) for kind, t, cols in rows if kind == "u"} == EXPECTED_UNIQUE


def test_foreign_keys_exist_and_are_deferred(seeded):
    with psycopg.connect(seeded["super"]) as conn:
        rows = conn.execute(
            "select c.conrelid::regclass::text, a.attname::text, c.confrelid::regclass::text, "
            "c.condeferrable, c.condeferred, c.convalidated from pg_constraint c "
            "join pg_attribute a on a.attrelid = c.conrelid and a.attnum = c.conkey[1] "
            "where c.contype = 'f' and c.connamespace = 'core'::regnamespace"
        ).fetchall()
    assert {(t, col, ref) for t, col, ref, *_ in rows} == EXPECTED_FK
    assert all(d and i and v for *_, d, i, v in rows)


def test_missing_parent_fails_at_commit_not_at_insert(seeded):
    orphan = "00000000-0000-0000-0000-0000000000ff"
    with psycopg.connect(seeded["super"]) as conn:
        conn.execute("insert into core.fct_orders (order_id, customer_id, delivery_zone_id, region, status, "
                     "last_seq, last_arrival_hour) values (%s, %s, 1, 'northwest', 'placed', 1, now())",
                     (orphan, "00000000-0000-0000-0000-0000000000ee"))
        with pytest.raises(errors.ForeignKeyViolation):
            conn.commit()


def test_migrations_reapply_as_noop(seeded):
    migrate = conftest.load_migrate()
    before = len(list(migrate.MIGRATIONS.glob("*.sql")))
    assert before >= 4
    assert migrate.apply(seeded["super"], {}) == []
    with psycopg.connect(seeded["super"]) as conn:
        assert conn.execute("select count(*) from public.schema_migrations").fetchone()[0] == before
