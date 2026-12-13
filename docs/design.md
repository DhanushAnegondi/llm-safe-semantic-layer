# AI-02 design: a semantic layer an LLM cannot misuse

Status: proposed (M0.3, data-architect, 2026-12-12). Reviewers: `data-reviewer` (Neon) + Opus.
Interfaces, DDL, contracts, env vars: `docs/interfaces.md`. One-way doors: `docs/adr/0001..0003`.
Citations: card ids from `docs/sources/*.md` (C-, CL-, SG-, RMQ-, PIKA-, SPK-, AF-, PG-, API-). `(unverified)` marks a
choice that rests on a card line the card or the M0.2 fact-check (`ledger/reviews/M0.2-fact-check.md`) leaves open.
Figures labelled `measured`, `cited` or `inferred` (estimate).

Goal restated: an LLM picks certified metric, dimension and filter names as JSON; tested code writes every join and
aggregate; the warehouse enforces region policy under the caller's role. Smallest design that proves it on a real
stream: one Postgres, one queue, one Spark job, four DAGs, one YAML catalog, one compiler.

## 1. Context and NFRs

Consumers and the decision each makes:

| Consumer | Decision | Needs |
|---|---|---|
| Analyst asking in English (LLM path) | ops and pricing questions over past days | correct number, < 10 s answer, region policy |
| Metric owner | accept or reject a definition change | golden-value delta in CI |
| Lead / reviewer | certify AI-drafted semantics | per-object accept/reject with evidence |
| Pipeline on-call (us) | rerun, backfill, fix | alerts, rerun diff = 0 |

Nobody acts on minutes-old data, so the warehouse is batch: hourly (hld rule 3; streaming "refuse").

| Dimension | Value | Label |
|---|---|---|
| Freshness, event to queryable | p95 <= 75 min (arrival hour closes at H+1:00, DAG at H+1:05, run < 5 min) | inferred |
| Weather freshness | <= 2 h; dims daily | inferred |
| Compile p95 | < 200 ms miss, < 20 ms hit | cited (spec SLO) |
| Answer latency | < 10 s p95 (LLM 2-6 s + query < 1 s) | inferred |
| Statement timeout | 10 s per compiled query (PG-8) | inferred |
| Volume, dims | zone 41 (API-2), restaurant ~300 (D-001), customer 300, courier 150, menu item ~2,400 (8 per restaurant), date 730 | cited / inferred |
| Volume, facts | ~1,300 orders/day x 30 days = ~39k orders, ~86k items, ~1.2k refunds, 720 weather hours | inferred (D-004) |
| Events | ~6.2 per order -> ~8k/day, peak ~1,000/h (0.3/s); history backfill ~250k at once | inferred |
| Landing bytes | ~650 B/event -> 5.2 MB/day, 160 MB/30 days, 5.7 GB/3 years at 1x | inferred |
| 10x | 13k orders/day, 10k events/h peak, 57 GB landing over 3 years, 400k orders in Postgres | inferred |
| Correctness | exactly-once effect: at-least-once delivery + idempotent semilattice merge; 0 double counts; 0.0 % unexplained golden drift | cited (spec) |
| Rerun | any interval rerun leaves every core table identical (`except all` both ways = 0) | PLAN 4 |
| Restatement | orders restated in place up to 7 days after placement (late lifecycle events); refunds dated by refund date | inferred |
| Retention | landing kept for the project life (replay source); facts all; `ops.query_audit` 90 days | inferred |
| PII | none: customers and couriers are simulated ids, no names, emails or exact addresses | inferred |
| Cost | Claude Haiku 5.5 ~$0.10/MTok in, catalog cached at 10 % (CL-1, CL-15 via fact-check); eval 150 Q x <= 2 calls ~ $0.35, hard cap $5 per eval run (runner sums `usage` x price and stops); NVIDIA free key, AO subset 50 questions | cited / inferred |
| Recovery | replay from immutable landing; RPO 0 for acked events, RTO < 1 h | inferred |

Memory budget (container `mem_limit`, laptop 15.6 GB, ~8 GB available `measured` by `free -g` 2026-12-12):

| Container | Limit | Basis |
|---|---|---|
| postgres (`postgres:17.12`: `warehouse`, `airflow`) | 640 MB | measured idle 75-160 MB in sibling projects |
| ao-postgres (`pgvector/pgvector:pg17`, Auto Ontology app DB only; D-002, R2) | 384 MB | inferred |
| rabbitmq 4.3 | 384 MB | inferred; high watermark 0.6 |
| airflow-apiserver / scheduler / dag-processor (LocalExecutor) | 384 / 1,024 / 384 MB | measured idle 54 / 188 / 118 MB (replay-engine); apiserver and dag-processor raised after OOM 137 (M1.1); scheduler hosts task processes and reached 703 of 704 MB with 4 OOM restarts in M3.1, raised to 1,024 |
| spark-connect (driver `-Xmx768m`, `local[2]`) | 1,250 MB | inferred |
| simulator / collector | 160 / 96 MB | inferred |
| ao-backend / ao-ingestion / ao-frontend (no MCP server, R5) | 640 / 640 / 512 MB | unverified (C-5) |
| Total | 6,498 MB | over the 6 GB cap by 498 MB after M1.1 (6,178) and the M3.1 scheduler raise (+320); about 6.5 GB available `measured` 2026-12-13; over budget lowers spark-connect first |

## 2. Sources

| Source | Gives | Real or simulated | Licence / terms | Fetch |
|---|---|---|---|---|
| OSM via maps.mail.ru Overpass mirror (D-001; fallback BBBike SF extract) | restaurant name, cuisine, lat/lon, node id | real | ODbL, credit "OpenStreetMap contributors" (API-1) | daily; sample frozen once |
| DataSF Analysis Neighborhoods `j2bu-swwd` | 41 neighbourhood polygons (API-2) | real | PDDL (API-2) | daily |
| TheMealDB, test key `1` | dish name, category, area (cuisine) (API-3) | real dishes; prices simulated | free for dev/education, attribute TheMealDB (API-3) | daily |
| Open-Meteo forecast (`past_days=2`) + archive | hourly temperature, precipitation, WMO code (API-4) | real | CC BY 4.0, non-commercial free tier, < 600 calls/min (API-4) | hourly; archive once for history |
| Simulator | customers, couriers, orders, items, refunds, menu prices, fees, tips | simulated on real places and weather | ours | stream |

Rules:
- Restaurant sample: `python -m foodflow.reference sample` picks ~300 node ids once, stratified by cuisine, deterministic by
  `sha256(node_id)` rank per cuisine, and freezes them to `seed/restaurant_ids.csv`. Daily runs refresh attributes of those
  ids only; an id missing from a snapshot becomes `is_active = false`, never deleted (facts reference it).
- Zone of a restaurant: point-in-polygon on the DataSF multipolygons (pure Python ray casting, no PostGIS); outside all
  polygons gets `zone_id = 0`, region `unknown`.
- Region: 4 regions by the neighbourhood centroid quadrant around Market and Van Ness (37.7749, -122.4194):
  `northeast`, `northwest`, `southeast`, `southwest`. Derived in code, no hand mapping.
- Menu: each restaurant gets 8 dishes whose TheMealDB area matches its OSM cuisine (fallback: category list). Price =
  category band (e.g. Dessert $6-9, Seafood $18-28) placed by `sha256(restaurant_id, meal_id)`, rounded to .49/.99,
  stored in integer cents (data-modeling 8).
- Every page and README table that shows orders says "simulated on real SF places and weather".
- Raw reference responses land untouched under `data/landing/reference/<source>/fetch_date=<d>/` before typing
  (de-design 8). A failed fetch keeps the last landed snapshot; dims rebuild from it and an alert fires.

## 3. Simulator

Pure core (`foodflow.simulator.model`) with no clock, no network, no global random: every function takes
`seed`, inputs and a sim window. A thin publisher drives it.

Demand per sim hour (local time, America/Los_Angeles):
`lambda = base x hour_curve[hour] x weekday[dow] x weather(precip_mm, temp_c)`; orders ~ Poisson(lambda).

| Factor | Value (inferred, tuned to ~1,300 orders/day) |
|---|---|
| hour_curve | 0.1 at 03-06, lunch peak 1.6 at 12, dinner peak 2.2 at 18-19, 0.4 at 23 |
| weekday | Mon 0.85, Tue-Thu 0.95, Fri 1.25, Sat 1.3, Sun 1.15 |
| weather | precip > 0.5 mm: x1.2 orders, x1.15 travel time; temp < 8 C: x1.05 |

Order process:

| Step | Rule |
|---|---|
| customer | 300 customers, home zone weighted by zone area; order frequency power-law (segments new/regular/power) |
| restaurant | within 5 km of home zone centroid (haversine), weighted by a fixed popularity draw and cuisine preference |
| items | 1-4 lines, quantity 1 (80 %) or 2 |
| fees (cents) | delivery 199 + 50/km over 2 km; service 10 % of subtotal clamped 199..599; small order 299 if subtotal < 1,000 |
| promo | 8 % of orders: `SAVE20` 20 % off capped 1,000, or `FIVEOFF` 500 off over 2,500 |
| tip | 70 % tip at checkout: 10/15/20 % of subtotal; fixed at placement |
| total | `subtotal + delivery + service + small_order - discount + tip` (DQ identity) |
| times | accept 1-5 min; prep 8-25 min by category; courier assigned at accept + 0-6 min; travel = distance x 1.3 / speed(vehicle) x weather; 150 couriers, bike 12 / scooter 20 / car 25 km/h |
| cancellations | 4 % customer cancel before pickup; 1 % restaurant rejects |
| refunds | 3 % of delivered: missing_item (one line price), late_delivery (delivery fee) when travel > 45 min, quality (50 % subtotal); emitted 0-7 days after delivery (the late-event case); the refund event carries its order's `placed_at` |

State machine (one event per transition, `seq` 1..n per order assigned by the simulator):

```
placed -> accepted -> courier_assigned -> picked_up -> delivered -> refunded (0..1)
placed -> rejected
placed | accepted | courier_assigned -> cancelled
```

Modes, one code path:
- Schedule files: `data/sim/schedule/sim_date=<d>.jsonl`, one per local sim day, every event of the orders placed that
  day (refunds included, emit times days later), sorted by `emit_time`. Generated once per day from `seed`, the dims and
  the weather rows of that day, written to a temp name and renamed. A restart never regenerates an existing day, so a
  forecast that later becomes an archive value cannot change an already published order (principle-make-operations-idempotent).
- History: `python -m foodflow.simulator history --days 30` writes 30 schedule files (archive weather) and publishes every event with
  `emit_time <= now` as fast as confirms allow. They land in the current arrival hours (section 4).
- Live: `python -m foodflow.simulator live` writes today's file at local midnight (forecast weather), sleeps until the next `emit_time`,
  publishes. Sim clock = wall clock.
- Cursor: `data/sim/cursor.json` = per schedule file, number of leading lines confirmed. Advanced only after the broker
  confirm (RMQ-8, PIKA-1), written temp + rename. A crash between confirm and cursor write re-sends events with the same
  deterministic `event_id`: duplicates the warehouse drops.
- Ids: `order_id = uuid5(NS, f"{seed}:{sim_date}:{n}")`, `event_id = uuid5(NS, f"{order_id}:{seq}")`, customers and
  couriers `uuid5(NS, f"{seed}:customer:{i}")`. Same seed and inputs give byte-identical schedule files.
- Reconcile: `python -m foodflow.reconcile` compares the event ids in schedule files up to the cursor with distinct event ids in
  landing; missing = loss, extra = foreign producer. Source control for de-design 6.

## 4. Event contract, RabbitMQ, landing

Event v1 (full JSON schema in interfaces.md 3): envelope `schema_version, event_id, event_type, order_id, seq,
event_time (UTC, ms), zone_id, producer, payload`. `zone_id` (delivery zone) rides on every event so any single event can
be placed in a region, which keeps the merge order-independent for RLS. A breaking change is `schema_version: 2` on a
new routing key; the collector accepts known versions only.

RabbitMQ topology:

| Object | Setting | Card |
|---|---|---|
| exchange `orders.events` | topic, durable; routing key `order.<event_type>` | - |
| queue `orders.events.q` | quorum (always durable, RMQ-1), bound `order.#`; `x-delivery-limit` -1, unlimited (default 20, RMQ-2): a collector crash returns unacked messages and on 4.3 each return counts toward the limit (RMQ-13), so a finite limit would dead-letter valid events after enough crashes; the only path to the DLQ is the collector's explicit nack | RMQ-1, RMQ-2 |
| dead letter | `x-dead-letter-exchange: orders.dlx` (fanout) -> quorum `orders.events.dlq`; `x-dead-letter-strategy: at-least-once` + `x-overflow: reject-publish` | RMQ-3..7 (strategy key name and overflow requirement unverified, RMQ-4) |
| publisher | `confirm_delivery()`, `mandatory=True`, persistent; cursor moves only after confirm; `NackError`/`UnroutableError` stop the run | RMQ-8, PIKA-1 |
| consumer | manual ack, `basic_qos(prefetch_count=500)`; batch up to 200 messages or 1 s; write, flush, `os.fsync`, then `basic_ack(last_tag, multiple=True)` | RMQ-9, RMQ-10, PIKA-2 |
| poison | only deterministic failures (any `InvalidEvent` from `parse`: not JSON, schema violation, impossible timestamp such as `2026-02-30`): `basic_nack(requeue=False)` -> DLQ. Disk or IO error: stop the consumer without ack; unacked messages requeue (RMQ-11) | streaming 5 |
| breaker | collector writes `<LANDING_DIR>/BREAKER_TRIPPED` (count, window, time) and exits 65 when > 10 dead letters in the last 1,000 messages (normal rate 0); while the file exists it refuses to start (exit 65, log names the file and `dlq-replay`), so `restart: unless-stopped` cannot drain the stream into the DLQ; an operator deletes the file after the fix | streaming 6 |
| DLQ replay | `python -m foodflow.collector dlq-replay --limit N` republishes to `orders.events` with confirms, then acks the DLQ message | streaming refuse 3 |

Landing (ADR-0002): raw message bodies, one compact JSON per line, partitioned by the collector's arrival hour (UTC):

```
data/landing/events/arrival_date=2026-12-12/arrival_hour=18/part-<collector_id>-<start_epoch>-<seg:05d>.jsonl[.open]
data/landing/events/arrival_date=2026-12-12/arrival_hour=18/_CLOSED
```

- Arrival hour is taken when a batch is written; a batch never spans hours. A refund that arrives 6 days late lands in
  today's partition, so no old partition is ever rewritten (de-design 8).
- A segment is `.open` while written; closing = fsync, rename to `.jsonl`, fsync the directory.
- Closing an hour: when the collector clock passes H+1:00 (checked every 5 s and on each batch) it closes its open segment
  for H and writes `_CLOSED` (temp + rename) listing each file with lines, bytes and sha256. An hour with no messages
  still gets `_CLOSED` with an empty list.
- Restart recovery (idempotent, derived from what is on disk): for each `.open`, truncate to the last `\n`, fsync,
  rename; then write `_CLOSED` for every hour < current hour that lacks it. The torn line was never acked, so it is
  redelivered.
- One collector (`collector_id = c1`). Reverse trigger: a second collector needs per-collector `_CLOSED` markers and a
  closing rule over the registered set.

## 5. Warehouse model

Postgres 17. Schemas: `staging` (typed reference snapshots, truncated per run), `core` (facts and dims), `ops`
(batch log, DQ results, alerts, audit, value index, role map). Business zone America/Los_Angeles; local date and hour
derived at load (data-modeling 10). Money integer cents, USD only (data-modeling 8). Keys uuid (uuid5) except OSM node
id and the small zone id (data-modeling 11). No `now()` in any core table (data-modeling 14).

| Table | Grain / key | Columns (abridged, full DDL interfaces.md 6) | Measures class |
|---|---|---|---|
| `core.fct_orders` | one row per order, `order_id` | customer_id, restaurant_id, courier_id, delivery_zone_id, region, status, placed_at, placed_at_local, placed_date_local, placed_hour_utc, accepted_at, courier_assigned_at, picked_up_at, delivered_at, cancelled_at, rejected_at, cancel_reason, distance_m, subtotal/delivery_fee/service_fee/small_order_fee/discount/tip/total_cents, promo_code, item_count, delivery_minutes, last_seq, last_arrival_hour | money and counts additive; delivery_minutes additive (ratio parts) |
| `core.fct_order_items` | one row per order line, `(order_id, line_no)` | menu_item_id, restaurant_id, region, quantity, unit_price_cents, line_total_cents, placed_at_local, placed_date_local | additive |
| `core.fct_refunds` | one row per refund, `refund_id` | order_id, region, delivery_zone_id, menu_item_id (null unless missing_item), reason, amount_cents, refunded_at, refunded_at_local, refunded_date_local, order_placed_at_local, order_placed_date_local (cohort time, M6) | additive |
| `core.fct_weather_hourly` | one row per UTC hour (SF point), `hour_utc` | hour_local, temperature_c, precipitation_mm, weather_code, weather_label, is_rainy, source, source_rank, as_of_hour | non-additive (avg via ratio) |
| `core.dim_customer` | `customer_id` | home_zone_id, segment, signup_date | - |
| `core.dim_restaurant` | `restaurant_id` (OSM node id) | name, cuisine, zone_id, lat, lon, price_tier, is_active | - |
| `core.dim_menu_item` | `menu_item_id` | restaurant_id, meal_id, name, category, area, price_cents, is_active | - |
| `core.dim_courier` | `courier_id` | vehicle, home_zone_id, onboard_date | - |
| `core.dim_zone` | `zone_id` (0 = unknown) | neighborhood, region, centroid_lat, centroid_lon, area_km2, geojson | - |
| `core.dim_date` | `date_key` | day_of_week, day_name, is_weekend, week_start, month_start, year (2026-01-01..2027-12-31) | - |

`delivery_minutes` = `round(extract(epoch from delivered_at - placed_at) / 60, 2)`: placed to door, the customer's
wait; null unless both are set (M10).

Dims are type 1 (one row per key, attributes overwritten; facts carry no history keys, so data-modeling 4-7 do not apply).
Status is the status of the event with the highest `seq`.

Fold and merge (exactly-once effect, ADR-0002, streaming 1-2):

1. Spark reads exactly the files listed in `_CLOSED` for arrival hour H, parses with an explicit schema (SPK-7; schema API
   SPK-8 unverified), counts parse failures, dedups on `event_id` (de-design 9), and counts `event_id`s with two
   payloads and `(order_id, seq)` with two `event_id`s (conflicts, DQ block).
2. Folds per `order_id`: set-once columns from the one event type that owns them (`placed` owns customer, restaurant,
   money, placed_at; `delivered` owns delivered_at, ...); `last_seq = max(seq)`; `status` = status of max seq. Items
   explode from `placed`; refunds from `refunded`.
3. Spark writes the folded hour as CSV to `data/staging/fold/arrival_hour=<H>/{orders,items,refunds}/` (mode
   overwrite, so a rerun replaces it; Postgres CSV null and empty-string conventions, Spark CSV options unverified:
   M1.5 round-trip test). The Airflow task streams those files into COPY (no `collect()`, memory bounded by the COPY
   buffer) and in ONE Postgres transaction: COPY into temp tables, merge, run the blocking DQ checks, upsert
   `ops.batch_log`, commit. Spark JDBC is not used: Postgres does not support JDBC `truncate` overwrite (fact-check
   SPK-9) and a single transaction makes the unit of commit equal the unit of retry (de-design 1).
4. Merge is a join-semilattice (commutative, associative, idempotent), so hours merge in any order and a rerun is a no-op:

| Column kind | Merge rule |
|---|---|
| set-once (customer_id, money, each lifecycle timestamp) | `coalesce(t.col, excluded.col)` |
| version | `last_seq = greatest(t.last_seq, excluded.last_seq)` |
| state | `status = case when excluded.last_seq > t.last_seq then excluded.status else t.status end` (streaming 2 guard on a per-order producer sequence) |
| arrival stamp | `last_arrival_hour = greatest(...)` |
| derived | `delivery_minutes`, local date/hour, region recomputed in the merge from the merged values |
| items, refunds | `insert ... on conflict do nothing` (immutable facts; PG-7) |

An order row may exist before its `placed` event (crash reorder): placed columns null until it arrives; DQ warns on
null `placed_at` older than 2 h. A full rebuild = merging every closed hour into empty tables with the same code
(`python -m foodflow.load rebuild --schema core_rebuild`), used for the merge = rebuild proof (de-design 4).

Consumer promise (data-modeling 3; R3: `docs/contract.md`, owned by M1.2, carries this table):

| Item | Promise |
|---|---|
| Restatement window | `fct_orders` rows change up to 7 days after `placed_at` (late lifecycle events). Refunds never move an order's day: they are dated by `refunded_date_local`. |
| Closed periods | none filed externally; restate in place (de-design 7 flip). Golden values run on a frozen fixture (section 10). |
| As-reported vs as-of | as-of = current tables; as-reported = the fixture snapshot `tests/fixtures/warehouse.sql` plus `ops.batch_log`. |
| Deletes | none in the source; orders never deleted, dims soft-deleted (`is_active`). |

RLS and roles (PG-1..PG-5):

| Role | Login | Rights |
|---|---|---|
| `loader` | yes | owns `staging`, `core`, `ops`; RLS enabled, not forced, so the owner bypasses (PG-2); used by pipelines |
| `admin` | no | SELECT on `core`; policy `using (true)` |
| `analyst` | no | SELECT on `core`; policy on facts `using (region = (select region from ops.analyst_region where role_name = current_user))` |
| `analyst_<region>` x4 | no | member of `analyst`; a row in `ops.analyst_region` |
| `semlayer_runner` | yes, NOINHERIT | `grant admin, analyst_<region> to semlayer_runner with inherit false, set true`; INSERT on `ops.query_audit`; SELECT on `ops.dimension_values`, `ops.batch_log` |
| `ontology_reader` | yes | USAGE on `core` only, SELECT on `core`; policy `using (true)`; no `staging`/`ops` grant (C-13) |
| `sim_reader` | yes | SELECT on dims and `fct_weather_hourly` |

RLS is enabled on the three order facts (each carries `region`). Dims are not personal and stay unrestricted.
Execution: `begin; set transaction read only; set local role <caller>; set local statement_timeout = '10s'; <sql>;
commit` (PG-5, PG-8, PG-9); the caller role is checked against `ops.analyst_region` plus `admin` and quoted with
`psycopg.sql.Identifier`, never formatted. That policies see the switched role as `current_user` follows from PG-3 + PG-5
(unverified as one sentence): the M1.2 integration test is the proof. `ops.query_audit` is written in a second
transaction by `semlayer_runner` (session user), on success and on failure; fail-closed (section 9).

## 6. Pipelines

| DAG | Schedule (UTC) | Interval meaning | Tasks | Retries | Checks before / after | Rerun and backfill |
|---|---|---|---|---|---|---|
| `reference_daily` | `30 8 * * *` | fetch date | land_osm, land_datasf, land_mealdb (parallel) -> load_staging -> build_dims (one tx: upsert dims, soft-delete) -> dq_gate -> obskit | 2, 5 min | before: landed file exists or last snapshot used (alert); after: dim grain, zone coverage, prices > 0, row-count change < 20 % | rerun reuses the landed file of that date; dims are a function of it |
| `weather_hourly` | `0 * * * *` | [H, H+1) | land_forecast (skip if landed) -> upsert `fct_weather_hourly` -> dq -> obskit freshness | 3, 2 min | after: 48 past hours present, ranges | version guard `(source_rank, as_of_hour)`: archive (2) beats forecast (1); `as_of_hour` = interval end, so an old rerun loses (de-design 3); history via `python -m foodflow.sources.weather archive --days 30` once |
| `orders_hourly` | `0 * * * *`, `max_active_runs=1`, catchup on | arrival hour H = `data_interval_start`; the task fails unless `data_interval_end - data_interval_start` = 1 h | wait_closed (sensor, reschedule, 60 s, timeout 2 h) -> fold_and_merge (Spark fold to staging CSV, then COPY + merge + DQ gate in one Postgres tx) -> obskit (freshness, hourly volume, queue depth, DLQ depth) | 3, 2 min | before: `_CLOSED` present, manifest sha256 ok; after (in tx): `empty_interval`, grain, orphans, money identity, refund <= total, conflicts = 0, parse failures = 0; reconcile landed lines = parsed + failed | rerun of any hour = no-op by the semilattice; backfill `airflow backfill create --dag-id orders_hourly --from-date .. --to-date .. --reprocess-behavior completed` (AF-8); proof: `except all` both ways before vs after = 0 |
| `semantic_nightly` | `0 9 * * *` | previous LA day | verify_certified -> golden_drift -> refresh_value_index -> ontology_refresh (param `skip_ontology`) | 1, 10 min | verify: keys and relationships of certified models hold; drift: compiled value - reference SQL value = 0 per certified metric | idempotent upserts keyed by (metric, day) |

Airflow: LocalExecutor, no triggerer, no Celery (fact-check Q2: our edit of the official compose, unverified until run;
the sibling `replay-engine` runs 3.4.1 with apiserver, scheduler and dag-processor only, `measured` via `docker ps`).
DAGs use `from airflow.sdk import dag, task` (AF-1), `data_interval_start/end` (AF-6, AF-7), never `now()`.
Timetable (M7): every DAG names `CronDataIntervalTimetable(<cron above>, timezone="UTC")` so a run's data interval
is the cron period [H, H+1), not a zero-length trigger interval (review M0.3-opus 1; class path
`airflow.timetables.interval`, unverified: no AF card). `orders_hourly` passes `data_interval_start` as the arrival
hour; the DQ block check `empty_interval` fails when the `_CLOSED` manifest lists lines but 0 events parsed or 0
order rows merged. M1.6 test: `tests/unit/test_dags.py::test_orders_hourly_interval_is_arrival_hour` asserts the hour
handed to `merge_hour`.

Spark execution (ADR-0001, one-way door): two costed arms.

| | A. Spark Connect server container + `pyspark-client` in Airflow | B. `pyspark` local mode inside the Airflow image |
|---|---|---|
| Moving parts | +1 container; client/server version pin 4.3.0 (SPK-4); landing volume mounted in Spark (SPK-6 inference) | no extra container; JDK + full pyspark in Airflow image |
| Resident memory | ~0.5 GB idle JVM, limit 1.25 GB (inferred) | 0 idle; +0.8-1 GB inside the scheduler cgroup per run (inferred) |
| Failure isolation | Spark OOM kills the Spark container only | Spark OOM can kill the scheduler (task runs in its cgroup, AF-10) |
| Airflow image | +~5 MB client (inferred) | +~350 MB pyspark + ~300 MB JDK (inferred) |
| 10x (10k events/h) | same; 10 s run (inferred) | same; heavier scheduler spike |
| Write | Spark writes staging CSV on a shared volume; the task COPYs it (no `collect()`) | same |

Pick A: it is in the PLAN definition of done (item 1), keeps the scheduler alive under a Spark OOM, and keeps the
Airflow image slim; it costs ~0.5 GB resident. Reverse trigger: available memory under 1 GB during `orders_hourly`, or
Connect session failures on 2 consecutive runs.
Said plainly (M11): at ~1,000 events/h (10k at 10x) a Python fold would do in seconds. Spark is here because the user
and PLAN items 1 and 3 require it; at this volume it is the scale path, not a need.

## 7. Semantic layer

Format (ADR-0003): our own YAML in git, `semantic/models/*.yaml` and `semantic/metrics.yaml`, validated by a JSON Schema
(`semantic/schema.json`). Ossie is an input, not the source of truth: it has no cardinality (C-26), metrics are raw SQL
with no aggregation type or grain (C-27), and it drops certification, dimensions and owners (C-28).

Model file (full schema interfaces.md 8):
- `name`, `table`, `owner`, `status` (draft|certified|deprecated), `version` (int), `description`, `origin`
  (auto-ontology|human) and `origin_reason` (required for human and for a certified `proposed` object) (R1, M5).
- `primary_key` (columns = grain) and `entity` (name of the thing a row is).
- `relationships`: `{name (role), column, to (model), cardinality: many_to_one|one_to_one}`. Declared from the many side
  only; `semlayer verify` checks it on data.
- `dimensions`: `{name, column, type: categorical|time|number|boolean, grains (time only: hour, day, week, month)}`.
- `measures`: `{name, agg: sum|count|count_distinct|min|max, column, filter, agg_time (time dimension)}`; `filter` is an
  optional list of `{column, op, value}` on the model's own columns with a typed value (M6). No SQL text anywhere in YAML; a computed value becomes a column at load.
- Metrics: `simple {measure}`, `ratio {numerator, denominator}` (measures), `derived {expr, metrics}` (`+ - * /`,
  numbers, parentheses, metric names only), `cumulative {measure, window_days}` (sum/count only). Each metric has
  `owner, status, version, description, synonyms, unit (usd_cents|count|minutes|ratio|celsius)`.

Target catalog v1 (R1, M9): the shape the certified catalog must reach in M3. `semantic/models/` and
`semantic/metrics.yaml` are written by `semlayer certify` from verified Auto Ontology drafts (`origin: auto-ontology`)
plus human additions (`origin: human`, with the reason). M1.9 tests the compiler against its own copy in
`tests/unit/fixtures/semantic/`. Delivered population = `status in (delivered, refunded)` (a refunded order was delivered).

| Metric | Type | Definition | Population (M6) |
|---|---|---|---|
| orders | simple | count order_id | every placed order, any status |
| delivered_orders | simple | count order_id | delivered population |
| cancelled_orders | simple | count order_id | status in (cancelled, rejected) |
| gmv | simple | sum subtotal_cents | delivered population: food value before fees, discounts, tips, refunds |
| gross_bookings | simple | sum total_cents | delivered population: what the customer paid |
| delivery_fees, service_fees, discounts, tips | simple | sum of the column | delivered population |
| items_ordered, ordered_item_value | simple | sum quantity, sum line_total_cents (order_items) | every placed line, any final status (lines carry no status) |
| refund_amount, refunds | simple | sum amount_cents, count refund_id (refunds), agg_time refunded_at | every refund, by refund day (cash view) |
| order_refund_amount, order_refunds | simple | same columns, agg_time order_placed_at | every refund, by its order's placed day (cohort view) |
| active_customers | simple | count_distinct customer_id | delivered population (non-additive) |
| average_order_value | ratio | gmv / delivered_orders | delivered population |
| cancellation_rate | ratio | cancelled_orders / orders | placed orders |
| refund_rate | ratio | order_refunds / delivered_orders | one placed-day cohort on both sides |
| avg_delivery_minutes | ratio | sum delivery_minutes / delivered_orders | delivered population |
| avg_temperature | ratio | sum temperature_c / count hour_utc (weather) | every hour |
| net_revenue | derived | gross_bookings - order_refund_amount | delivered bookings minus refunds of those orders, by placed day |
| gmv_rolling_7d | cumulative | gmv, window 7 days | delivered population |

Join graph:
- Nodes = semantic models. Edge = relationship from the many side (`order_items.order -> orders`,
  `orders.delivery_zone -> zones`, `orders.customer -> customers`, `customers.home_zone -> zones`,
  `orders.restaurant -> restaurants`, `restaurants.zone -> zones`, `order_items.menu_item -> menu_items`,
  `refunds.order -> orders`, `refunds.menu_item -> menu_items`, `orders.placed_hour -> weather_hourly`,
  `orders.placed_date -> dates`, `orders.courier -> couriers`).
- Traversal from a measure's model follows only many_to_one and one_to_one edges in their declared direction. A
  one_to_many step never exists in a path, so no path can fan out. `menu_items -> restaurants` is deliberately not
  certified in v1; adding it is the ambiguous-path injection (section 12).
- Path name = role names along the path joined by `__`, then the dimension: from orders, zone region is reachable as
  `delivery_zone__region`, `customer__home_zone__region`, `restaurant__zone__region`.
- Reference rule (M3): a dimension reference is a bare dimension name (`region`) or a `__`-prefixed suffix of a path
  name (`delivery_zone__region`). It matches a path when it equals the path name or is a `__`-segment suffix of it,
  and must match exactly one path from every requested metric's model. Bare `region` from orders matches three
  paths: `ambiguous` with the three prefixed options, answered by an ask-back. Adding a relationship can only turn a
  unique match into an ambiguous one, never redirect it (spec decision "explicit entity prefix").
- Output alias of a group key = its normalized reference (the shortest suffix unique from every requested model),
  the same in every CTE, so one spec entry is one key column (review M0.3-sonnet 2).
- `metric_time` is the shared time dimension: each measure's `agg_time`; `metric_time__day` groups orders by
  `date_trunc('day', placed_at_local)` and refunds by `date_trunc('day', refunded_at_local)`.
- Graph build fails on a cycle among traversable edges or on two relationships with the same role name in one model.

Compiler algorithm (`semlayer.compiler.compile(spec, catalog, dialect)`):

1. Normalize: lowercase, rewrite every dimension reference to its normalized reference (references that resolve to
   the same paths hash equal), sort metrics, group_by and filters, sort `in` values, default `order_by` = group keys
   ascending, default `limit` 1,000 (validator bound 1..1,000).
2. Cache: key = `sha256(canonical_json(normalized_spec) | definitions_version | dialect)`; in-process LRU of 1,024.
   `definitions_version` = sha256 over the loaded statuses (sorted) and the YAML bytes in path order, so a catalog
   loaded with drafts never shares cache entries with the certified one. The key is taken after validation, so
   equivalent specs share one entry; a hit returns a copy (M1.9 review 1, 10).
3. Validate (section 9 rules 1-5); a failure is a typed `SpecError` with the reason and the options.
4. Expand metrics to measures; group measures by source model (one CTE per model, not per measure: measures of one model
   share grain and joins). A measure filter becomes `sum(case when <filter> then col end)` (`count`, `count(distinct
   ...)` alike), which renders on Postgres and BigQuery.
5. Per model CTE: `from <table>`; left join each path needed by a group key or a dimension filter, each join on
   certified columns via `exp.column(...).eq(exp.column(...))` (SG-4 note); dimension filters and the `metric_time`
   range in `where` (pushed below aggregation); `group by` the group keys; select keys and aggregates, every projection
   aliased (SG-13 note).
6. Combine (M1, re-check M0.3-recheck.md): each per-model CTE selects every group key plus its own measures and
   `null` for every other model's measures; `combined as (select ... from c1 union all select ... from c2 ...)`, then
   `select k1, k2, max(m1) as m1, max(m2) as m2 ... from combined group by k1, k2`. Exact because each CTE has at
   most one row per key tuple and `group by` puts NULL keys in one group. Not used: FULL JOIN on `is not distinct
   from` (rejected by Postgres 17, review sonnet 1); chained full joins (split keys, double-counted NULL group, sonnet 2,
   opus 3); a `union` key spine with `is not distinct from` left joins (correct but nested-loop only: 25,028 ms on a
   9,000-tuple, 3-model spec vs 224 ms for this form, measured on 17.12 in the re-check). One CTE: no combine step.
   No group keys: the same `union all` + `max()` without `group by` gives the one row.
7. Outer select: simple = measure column; ratio = `numerator::numeric / nullif(denominator, 0)`; derived = expression
   tree with `coalesce(m, 0)` on every metric part and each `/` rendered like the ratio (`a::numeric / nullif(b, 0)`),
   so a zero or missing divisor gives NULL, never 0 or an error. Cumulative = `sum(m) over (order by days.metric_time__day
   range between interval '<n-1> days' preceding and current row)` over a day spine `days as (select
   generate_series(start - (n-1) days, end - 1 day, interval '1 day'))` left joined to the aggregated measures, so a day
   with no source rows still has its row; the CTE time filter is widened by the window and the requested range is
   applied outside. Cumulative limits (M1.9 review 2, 5, 7; rejected as `bad_cumulative`): a `time_range` is required,
   `group_by` is exactly `[metric_time__day]` (so any metric sharing the spec is grouped by day only), and a derived
   metric may not reference a cumulative metric (the catalog load fails).
8. Metric filters (`metric_filters`) wrap the outer select as `where` on metric aliases: never before aggregation.
9. `order by` each validated field as `exp.to_identifier(alias, quoted=True)` with `asc|desc`, `limit` as an int
   literal; render `.sql(dialect="postgres", identify=True)` (SG-7, SG-8). BigQuery: render and
   `parse_one` only (SG-7, SG-12); cumulative raises `UnsupportedForDialect` there (BigQuery `RANGE` needs numeric order).
10. Assert on the built tree: every `exp.Table` and `exp.Column` is in the certified model (SG-14); in tests also
    `qualify(..., validate_qualify_columns=True)` against the warehouse schema (SG-13).

sqlglot construction rules (M2): no string from the spec reaches a sqlglot parser or a builder's string argument
(SG-3, SG-11). Identifiers: `exp.to_identifier(name, quoted=True)` only on names that passed validation; table and
column identifiers only from the certified model. Values: `exp.convert` on the typed Python values the validator
produced (str, int, Decimal, bool, `datetime.date`) (SG-9); `in` lists via `.isin(*values)` (SG-10). M1.9 renders
hostile values (quote, backslash, semicolon) through the real Postgres render in a test; the validator rejects NUL.
`parse_one` runs only on certified YAML (derived `expr`, node whitelist `+ - * /`, numbers, parentheses, metric names)
and on AO metric SQL in `convert` (SG-12). Pin `sqlglot==30.40.0` (SG-1).

Invariant tests (M1, M9; M2.1, written independently of the compiler): Hypothesis, 10,000 cases over specs drawing
metrics from 3 models (orders, order_items, refunds) with NULL group keys in every model: no duplicate group-key tuple
in the output; sum of groups = ungrouped total for every additive metric; each metric of a multi-metric spec equals
that metric asked alone; golden values = hand-written reference SQL on the fixture. M1.9 unit tests use its own
fixture catalog.

## 8. Ontology bridge

| Step | How | Card |
|---|---|---|
| Run | AO services from `vendor/auto-ontology` built locally (C-2); backend 3001 and ingestion 3002 not published on the host (C-4); calls go to the frontend 3000 (C-17 via fact-check correction); its app DB is its own `ao-postgres` (pgvector) container, never the warehouse server | C-2, C-4, C-6, D-002, R2 |
| Models | NVIDIA API Nemotron defaults; `EMBED_*` and `RERANK_*` set explicitly | C-8, D-003 |
| Token | `semlayer ontology token`: `POST /api/auth/sign-in/email {email, password}` with `Origin: APP_URL` (Better Auth email sign-in, enabled at `frontend/auth/auth.ts:92`), keep the session cookie, `POST /api/api-tokens {"name": "semlayer"}` (route `frontend/app/api/api-tokens/route.ts`: session caller mints a non-expiring token), write it to `data/secrets/ao_token` (0600), never print. Fallback: `agent-browser` drives sign-in + New token once | C-15, C-16 (sign-in path unverified: inferred from Better Auth `/sign-in/*` rate-limit rule) |
| Source | `POST /api/connections/test` then `POST /api/connections` with `{type: postgresql, host: postgres, database: warehouse, user: ontology_reader, schemas: ["core"]}`; one connection, no `CONNECTION_STRINGS` | C-10, C-11, C-12, C-14 |
| Read-only | grants are the guard: `ontology_reader` has SELECT on `core` only; the allowlist is a convenience since table exclusion is not guaranteed | C-11, C-13 |
| Compile | `PUT /api/configurations/semantic-compilation {"enabled": true}` | C-18 |
| Ready | poll `GET /api/semantic-compilation/status` every 15 s, deadline 30 min: done when `running == false`, `calculated == true` and `last_failure_at` is null or older than `last_success_at` | C-20 (rule inferred), C-22 (duration unknown) |
| Export | `GET /api/datasources/dbs` -> id of `warehouse` (item shape unverified, C-23); `POST /api/model/export {"databases": [id], "format": "ossie", "include_ontology": false}` -> YAML saved to `data/semantic/ossie/<date>.yaml` | C-23, C-24 |
| Convert | `semlayer ontology convert`: dataset -> draft model (`source` -> `core.<table>`, `primary_key` -> `primary_key`, plain-column field -> dimension, `is_time` -> time dimension); relationship -> draft relationship with `cardinality: null` (C-26 states none); Ossie metric SQL parsed with `parse_one` (SG-12): `select <agg>(<col>) from <one table> [where col = literal]` -> draft measure + simple metric, anything else -> rejected `unconvertible_sql`; computed fields -> rejected `expression_field` | C-25, C-26, C-27, C-31 |
| Verify | `semlayer verify <drafts>`, rules below; writes `data/semantic/drafts/<date>/<model>.yaml` (status draft) and `verify_report.json` | - |

`semlayer verify` rules (M4; each verdict carries the query and the numbers). Data alone never certifies: a
coincidentally unique column or a type-compatible wrong edge passes data checks (review M0.3-opus 3), so constraints
declared in the warehouse are required evidence.

| Object | accepted when | otherwise | Evidence |
|---|---|---|---|
| primary key | `pg_constraint` declares PRIMARY KEY or UNIQUE on exactly these columns AND `count(*) = count(distinct key)`, no null | rejected `no_constraint` or `duplicates` | constraint name, counts |
| relationship | a FOREIGN KEY from exactly `column` to the target's accepted key exists AND orphans = 0 AND the declared cardinality agrees: one_to_one only when a UNIQUE/PRIMARY KEY constraint covers the from columns, otherwise many_to_one (data that happen to be unique, e.g. at most one refund per order, never make an edge one_to_one: re-check M0.3) | `proposed` when data agree but no FK exists (a person decides, never auto-certified); rejected `many_to_many`, `orphans` or `cardinality_mismatch` | FK name, distinct and orphan counts |
| measure / metric | `semantic/golden/reference/<metric>.sql` exists and the compiled draft (or AO SQL run read-only, 10 s timeout) equals its value on the fixture, exact in numeric | rejected `no_reference` without the file; rejected `value_mismatch` with the delta | both values, delta |
| draft vs certified | same name and definition -> `agrees` | certified object contradicted -> alert | diff |

The warehouse declares the FOREIGN KEYs of the target graph (interfaces 6) except `fct_orders.placed_hour_utc ->
fct_weather_hourly` (a missing weather hour must not block an order merge); that edge stays `proposed` and is
certified by a person. `verify_report.json` = verdicts plus `summary {accepted, proposed, rejected, agrees,
human_added}`; `human_added` counts `origin: human` objects in `semantic/`. These counts feed the README (M5).

Metric without evidence (measure row count 0 or a NULL value on either side) -> rejected `no_evidence`; a draft whose table is missing or has no primary key -> rejected `no_constraint`; a draft that contradicts a certified object -> rejected `definition_changed`; computed field -> rejected `expression_field` (kind `dimension`). FK targets are compared schema-qualified (pg_namespace), independent of search_path.

Certification (R1, M5): drafts never reach the LLM. Certify never overwrites a human-origin object (refused: edit by hand), refuses `agrees` as already certified, refuses drafts whose sha256 differs from the verified report, and certifying a relationship touches only that relationship and the version (`--reviewed-by`/`--origin-reason` gate a proposed edge; the schema has no per-edge origin field, so the PR records them). `semlayer certify <kind>:<name> --owner <o> [--reviewed-by <p>
--origin-reason <text>]` (M1.10) writes the object into `semantic/` with `status: certified`, `origin:
auto-ontology` and a bumped `version`. It refuses `rejected` objects, refuses `proposed` objects without
`--reviewed-by` and `--origin-reason`, and refuses a metric without its reference SQL file and `values.yaml` row
(written by M2.1, not by the draft's author). What the drafts lack is written by a person with `origin: human` and
`origin_reason`. Every change lands by PR; `.github/CODEOWNERS` maps `semantic/` to the metric owners; CI runs the
schema check, `semlayer verify --certified` on the fixture and the golden diff. The LLM-facing catalog = certified
metrics and the dimensions reachable from them: name, description, synonyms, unit, allowed grains, a one-line
description per prefixed path, dimension value samples (<= 20). No table, column or schema name.

## 9. LLM selector and runner

| Item | Decision | Card |
|---|---|---|
| Model | `claude-haiku-5-5`; escalate to `claude-sonnet-5-5` only if the eval misses its targets | CL-1, CL-2 |
| Call | `client.messages.create(..., max_tokens=1024, output_config={"format": {"type": "json_schema", "schema": S}})` on a client built with `timeout=30, max_retries=0`; omit temperature/top_p/top_k; `output_config.effort = "low"` (unverified on Haiku, CL-3) | CL-3, CL-4, CL-5 |
| Schema S | built once from the certified catalog: `action` enum `query|ask_back`; `metrics` items enum metric names; `group_by` items enum = every bare dimension name AND every prefixed reference (each `__`-suffix of each path from a certified metric's model) plus `metric_time__<grain>` (M3); `filters` items `{dimension (same enum), op enum eq|ne|in|not_in|gt|gte|lt|lte|between, values: string[]}`; `metric_filters` items `{metric enum, op enum gt|gte|lt|lte|eq|ne, value number}`; `time_range` null or `{start, end}` with a date pattern; `order_by` items `{field enum (metric names + dimension references), direction enum asc|desc}` (M2); `limit` integer or null, bounded by the validator (CL-7 has no numeric constraints); `clarification` string or null. Filter values are never enums. Every property `required`, `additionalProperties: false`, 3 nullable unions (limit 16). M1.11 live test: the schema at full catalog size returns 200 on the real API (CL-9 grammar limit) | CL-7, CL-9 |
| Names | lowercase snake_case only, so casing drift cannot alias (CL-8); the validator still compares exact after lowercasing | CL-8 |
| Stop reason | `refusal` or `max_tokens` -> no parse, reported as `llm_refusal` / `llm_truncated` | CL-11 |
| Caching | system prompt = catalog text first with `cache_control: ephemeral` (> 512 tokens), question last; schema bytes identical across calls; a catalog change is the only invalidation. Check `usage.cache_read_input_tokens > 0` on call 2 | CL-10, CL-14, CL-15, CL-16 |
| Big catalogs | not built: the catalog fits one prompt (non-goal) | PLAN |

Validator (`semlayer.validate`, deterministic; every field the LLM fills has a rule, M2):
1. Names: every metric, group_by and filter dimension in the certified catalog (exact after lowercase).
2. Reachability (M3): each reference resolves to exactly one path from every requested metric's models; else
   `unreachable` (the fan-out case) or `ambiguous` with the prefixed options.
3. Grain: `metric_time` grain allowed by each measure's `agg_time`; a time dimension is grouped only through
   `metric_time__<grain>`. Cumulative: `time_range` required and `group_by` exactly `[metric_time__day]`, else
   `bad_cumulative`.
4. Filters: operator allowed for the dimension type (categorical: eq, ne, in, not_in; time and number: eq, ne, gt,
   gte, lt, lte, between; boolean: eq); value count (between 2, in/not_in >= 1, others 1); each value parses to the
   type; NUL rejected; categorical values matched case-insensitively and rewritten to the canonical value in
   `ops.dimension_values` (dimensions with <= 1,000 values from the in-memory index, larger ones such as menu item
   name by a parameterized query, M3); an unknown value -> `bad_filter_value` with the nearest values. A time
   dimension filter takes business-local dates `YYYY-MM-DD` only (no time, no offset) and compares the column cast to
   `date`; time-of-day ranges go through `time_range`. Numbers must be finite (NaN, Infinity, sNaN rejected). `ne` and
   `not_in` keep NULL keys: `ne` renders `is distinct from`, `not_in` renders `not (x in (...)) or x is null`
   ("everything except these values", unknowns included). Relationships join one column, so the target's primary key
   must be that one column; a relationship to a composite-key model fails the graph build (not many_to_one).
5. `metric_filters[].metric` is a requested metric; `order_by[].field` is a requested metric or group_by entry;
   `limit` in 1..1,000.
6. `action = ask_back`, or a `clarification` with `action = query` -> ask-back answer (clarification text is shown
   to the user only; it never reaches SQL).

Loop: at most 2 Claude calls per question. Call 1 -> validate; on rejection (except `ambiguous`, which asks back at
once) call 2 with the same prefix plus the rejection reason as a user turn; a transport error (408, 429, 5xx) uses
the same single retry slot; a second failure -> answer with the reason, no SQL. Ask-back for an unknown metric lists
the 3 nearest certified metrics by `difflib.get_close_matches` over names and synonyms (code, not the LLM).
Ambiguity lists the prefixed options.

Runner (`semlayer.runner.ask`, `run_spec`): the caller role comes from the runner's configured identity: in the demo
the CLI flag `--role`, asserted by the trusted entry point and not authenticated (README and audit say so). It is
checked against `admin` + `ops.analyst_region`. Steps: validate role -> compile -> execute as in section 5 -> write
`ops.query_audit` in its own transaction -> return. Audit is fail-closed: if the audit insert fails, no answer is
returned. Answer `{columns, rows, metric_versions, definitions_version, sql_sha256, caller_role, data_as_of}`;
`data_as_of` = max `interval_end` in `ops.batch_log` with `pipeline = 'orders_hourly'` and `status = 'ok'` (last
closed arrival hour merged), read in the query transaction before `set local role`; it is also stored in the audit
row. Same spec, data and caller -> same rows (outer `order by` always set).

## 10. Evaluation

`evals/golden_questions.jsonl` (M2.2), 150 lines: `{id, question, expected: {action, spec}, tags, golden_rows}`.
Mix: 60 simple, 25 ratio/derived/cumulative, 20 filters, 15 multi-metric (chasm), 15 ambiguous (expect ask_back), 15
unknown metric (expect ask_back). `golden_rows` = result of the hand-written reference SQL on the frozen fixture.

| Metric | Definition | Target |
|---|---|---|
| first_try_valid | call 1 passes the validator / 150 | >= 95 % |
| exact_spec_match | normalized spec (full path names, sorted) equals expected, or both ask_back / 150 | >= 90 % |
| numeric_match | compiled rows equal `golden_rows` exactly (cents, counts; ratios to 6 decimals) / query questions | report |
| free_text_sql | specs containing SQL anywhere | 0 |

Auto Ontology comparison: a stratified 50-question subset (time bound: tens of seconds per answer, C-32) through
`POST /api/chat/completions` stateless, 900 s timeout; score `answer.sql_response_from_db` with the same numeric rule
after unit normalization declared per question (cents vs dollars). Both systems run on the same frozen warehouse: stop
the simulator, close and merge the last hour, record `ops.batch_log` max hour, compute `golden_rows`, then run. Cost cap: the eval runner stops when summed Claude usage x price passes $5 per run;
the AO subset is fixed at 50 questions (NVIDIA free key).

## 11. obskit and dqkit

obskit (`src/obskit`, importable, no Airflow import): checks return `CheckResult(name, status ok|warn|fail, observed,
threshold, details)`; `emit` sends each non-ok result to sinks.

| Check | What | Used by |
|---|---|---|
| `freshness` | `max(col)` age vs limit at a given `as_of` | weather_hourly (2 h), orders_hourly (`fct_orders.last_arrival_hour` 2 h), reference_daily (dims 26 h) |
| `volume` | rows per hour in an interval vs min/max; reports empty hours (gaps) | orders_hourly, weather_hourly |
| `missing` | null share per column vs limit | reference_daily, orders_hourly |
| `queue_depth` | ready messages and consumers via passive `queue_declare` (AMQP, no management API) on main queue and DLQ | orders_hourly |
| sinks | `ops.alert` (insert on conflict `dedup_key` do nothing), JSON log line, webhook POST when `OBSKIT_WEBHOOK_URL` is set | all |

dqkit (`src/dqkit` + `dq/checks`): rules return violating rows (data-quality skill). `DQ_CHECKS_DIR` layout:

```
dq/checks/<pipeline>/checks.yaml      [{name, file, severity: block|warn, max_rows: 0}]
dq/checks/<pipeline>/<name>.sql       select returning violating rows; params %(interval_start)s, %(interval_end)s
dq/checks/<pipeline>/<name>.py        def check(conn, interval_start, interval_end) -> list[dict]
```

`dqkit.run(pipeline, conn, start, end)` runs every check on the given connection (inside the merge transaction for
`orders_hourly`), writes `ops.dq_result` on a separate autocommit connection (upsert on `(pipeline, check, interval_start)`),
and `dqkit.gate(report)` raises `DQFailed` when a block check exceeds `max_rows`, so the merge rolls back.

| Pipeline | Block checks | Warn checks |
|---|---|---|
| reference_daily | dim grain, zone of every restaurant, price_cents > 0, region in 4 + unknown | row count change > 20 % |
| weather_hourly | grain, temperature -30..50, precipitation >= 0 | missing hours in last 48 |
| orders_hourly | `empty_interval` (manifest lines > 0 but 0 events parsed or 0 order rows merged), grain x3, orphans to dims, money identity, refund <= order total, parse failures = 0, payload conflicts = 0, landed lines = parsed + failed | null placed_at older than 2 h, unknown zone share > 2 % |
| semantic_nightly | golden drift = 0 per certified metric | AO draft contradicts certified |

## 12. Failure table

| # | Failure | Inject | Expected | Test (owner) |
|---|---|---|---|---|
| 1 | Fan-out | spec `delivery_fees` by `menu_item__category` | rejected `unreachable`: orders has no many_to_one path to menu_items; never a multiplied sum | `tests/unit/test_validate.py::test_fanout_dimension_unreachable` (M1.9), property `tests/property/test_no_double_count.py` (M2.1) |
| 2 | Chasm trap | `ordered_item_value`, `refund_amount` and `gmv` by `restaurant__name` (fixture; certified catalog: `restaurant__restaurant_name`) (3 models, NULL keys in the fixture only) | `union all` + `group by` with `max()`: one row per key tuple; each column equals the metric alone | `tests/property/test_compile_matrix.py::test_multi_metric_equals_alone` (M2.1) |
| 3 | Hallucinated metric | "adjusted gross margin" | schema enum cannot emit it; `ask_back` with 3 nearest certified metrics | `tests/unit/test_selector.py::test_unknown_metric_asks_back` (M1.11) |
| 4 | Ambiguous path | add `menu_items.restaurant -> restaurants` to a copy of the catalog | `restaurant__zone__region` for item metrics now ambiguous, lists `order__restaurant__zone__region` and `menu_item__restaurant__zone__region`; golden specs with full names compile to identical SQL | `tests/unit/test_graph.py::test_new_path_makes_suffix_ambiguous` (M1.9) |
| 5 | Policy bypass | same spec as `admin` and `analyst_northeast` | analyst rows are only northeast, totals differ, audit holds both callers | `tests/integration/test_runner_rls.py` (M1.11 on M1.2 roles) |
| 6 | Duplicate redelivery | kill the collector after fsync, before ack | messages redelivered (RMQ-11), duplicate lines landed, facts identical to a clean run | `tests/integration/test_collector_crash.py::test_kill_before_ack` (M1.4) + `except all` diff (M3.1) |
| 7 | Collector crash mid-hour | kill during a write (torn line) | restart truncates to last newline, closes the hour; `python -m foodflow.reconcile` exits 0 | `tests/integration/test_collector_crash.py::test_torn_line` (M1.4) |
| 8 | Late refund days later | refund event 6 days after delivery | lands in today's arrival hour; `fct_refunds` gains it; the order's day totals unchanged | `tests/integration/test_merge.py::test_late_refund` (M1.5) |
| 9 | Out-of-order hours | merge hours in shuffled order | identical tables (semilattice) | `tests/property/test_merge_order_independent.py` (M2.1) |
| 10 | Spark job rerun | rerun `orders_hourly` for a merged hour | 0 rows changed, `except all` both ways empty | `tests/integration/test_orders_hourly_rerun.py` (M1.5), live (M3.1) |
| 11 | API source down | fetch raises / HTTP 5xx | task retries; then dims build from the last landed snapshot, `ops.alert` freshness row | `tests/unit/test_sources.py::test_fetch_down_uses_last_snapshot` (M1.3) |
| 12 | RabbitMQ restart | restart broker during history publish | publisher sees no confirm, resends from cursor; quorum queue keeps acked-to-queue messages (RMQ-1); reconcile exits 0 | `tests/integration/test_rabbit_restart.py` (M1.4) |
| 13 | Auto Ontology proposes wrong semantics | Ossie fixture with (a) `orders -> order_items` on `order_id` as many_to_one, (b) `customer_id -> courier_id`, (c) `weather_hourly.hour_local` as key, (d) `order_items.quantity -> zones.zone_id`, (e) metric `revenue = sum(total_cents)` without reference SQL | (a) rejected `cardinality_mismatch`, (b) rejected `orphans`, (c) rejected `no_constraint`, (d) `proposed` (no FK), never auto-certified, (e) rejected `no_reference` | `tests/unit/test_ontology_verify.py` (M1.10) |
| 14 | Poison message | publish non-JSON body | nacked to DLQ, breaker counts it, other messages land | `tests/integration/test_collector_crash.py::test_poison_to_dlq` (M1.4) |
| 15 | Definition change | PR changes `gmv` filter | CI fails printing per-slice golden delta | `tests/golden/test_golden.py` (goldens M2.1, CI wiring M2.3) |
| 16 | Hostile spec | `order_by.field = "pg_sleep(9)"`, a filter value with quote, backslash and semicolon, a NUL value, `limit` 100000, `gt` on `status` | schema enum blocks the field; validator rejects NUL, the limit and the operator; the quoted value renders as one literal | `tests/unit/test_validate.py::test_hostile_spec`, `tests/unit/test_compiler.py::test_hostile_value_render` (M1.9) |
| 17 | Wrong or empty interval | `orders_hourly` run whose interval is not one arrival hour, or a fold that parses 0 events from a non-empty hour | task fails on the interval assertion; DQ `empty_interval` blocks and the transaction rolls back | `tests/unit/test_dags.py::test_orders_hourly_interval_is_arrival_hour` (M1.6), `tests/unit/test_dqkit.py::test_empty_interval` (M1.8) |

## 13. Module layout and M1 build order

```
src/foodflow/world.py   src/foodflow/sources/{osm,datasf,mealdb,weather}.py   src/foodflow/reference/{__main__,sample,dims,geo}.py
src/foodflow/events.py   src/foodflow/simulator/{__main__,model,schedule,publisher}.py   src/foodflow/collector/{__main__,consumer,landing}.py
src/foodflow/reconcile.py   src/foodflow/spark/fold.py   src/foodflow/load/{__main__,merge}.py + load/sql/merge_*.sql
src/semlayer/model.py   src/semlayer/{catalog,graph,spec,validate,compiler}.py   src/semlayer/cli.py   src/semlayer/drift.py
src/semlayer/ontology/{client,convert,verify,certify}.py   src/semlayer/selector/{schema,prompt,select,values}.py   src/semlayer/runner.py
src/obskit/{checks,sinks}.py   src/dqkit/runner.py   dq/checks/<pipeline>/   dags/   sql/migrations/
```

One owner per file (M10). Each foodflow package runs as `python -m foodflow.<package>` from its own `__main__.py`,
owned by the package owner; there is no shared `foodflow/cli.py`. `foodflow/world.py` (shared dataclasses and
`population`) belongs to M1.3. `semlayer/model.py` holds every shared semlayer type (interfaces 7.10), belongs to
M1.9 and is written first. `semlayer/cli.py` belongs to M1.11 and only imports functions of the other rows.

| Row | Owns (only these paths) | Depends on (read) | Can start |
|---|---|---|---|
| M1.1 | `docker-compose.yml`, `docker/`, `Makefile`, `.env.example`, `pyproject.toml`, `uv.lock`, `.github/CODEOWNERS` | interfaces 1, 2, 11, 12 | now |
| M1.2 | `sql/migrations/`, `docs/contract.md` (R3), `tests/integration/test_rls.py` | interfaces 6 | now |
| M1.3 | `src/foodflow/__init__.py`, `src/foodflow/world.py`, `src/foodflow/sources/`, `src/foodflow/reference/`, `seed/`, `tests/unit/test_sources.py`, `tests/unit/test_reference.py` | interfaces 6, 7.1 | now (world.py first; DB tests after M1.2) |
| M1.4 | `src/foodflow/events.py`, `src/foodflow/contracts/`, `src/foodflow/simulator/`, `src/foodflow/collector/`, `src/foodflow/reconcile.py`, tests `test_simulator*`, `test_collector*`, `test_rabbit_restart.py` | interfaces 3, 4, 5, 7.1 (world) | now |
| M1.5 | `src/foodflow/spark/`, `src/foodflow/load/`, tests `test_fold*`, `test_merge*`, `test_orders_hourly_rerun.py` | interfaces 3, 5, 6, 7.4 | now (fixture landing files written by hand) |
| M1.6 | `dags/`, `tests/unit/test_dags.py` | interfaces 7 (function names) | now |
| M1.7 | `src/obskit/`, `tests/unit/test_obskit.py` | interfaces 7.6, 6 | now |
| M1.8 | `src/dqkit/`, `dq/checks/`, `tests/unit/test_dqkit.py` | interfaces 7.7, 6 | now |
| M1.9 | `src/semlayer/__init__.py`, `src/semlayer/{model,catalog,graph,spec,validate,compiler}.py`, `semantic/schema.json`, `tests/unit/fixtures/semantic/`, `tests/unit/test_graph.py`, `test_validate.py`, `test_compiler.py` | interfaces 7.10, 8, 9 | now (model.py first) |
| M1.10 | `src/semlayer/ontology/`, `src/semlayer/drift.py`, `tests/unit/test_ontology_*.py`, `tests/unit/test_drift.py`, `tests/fixtures/ossie/` | interfaces 7.9, 8 | after model.py (live after M1.1) |
| M1.11 | `src/semlayer/selector/`, `src/semlayer/runner.py`, `src/semlayer/cli.py`, `tests/unit/test_selector.py`, `tests/unit/test_cli.py`, `tests/integration/test_runner_rls.py` | interfaces 7.8, 9, 10, 11 | after model.py |

Outside M1 (M9): M2.1 owns `semantic/golden/reference/*.sql`, `semantic/golden/values.yaml`,
`tests/fixtures/warehouse.sql` and `tests/property/`, written independently of the compiler. `semantic/models/` and
`semantic/metrics.yaml` are produced in M3 by `semlayer certify` plus `origin: human` additions.

Shared-file rule: nobody but M1.1 edits `pyproject.toml`; the dependency list is fixed in interfaces 12. Order of
integration: M1.1 + M1.2 -> M1.3 -> M1.4 -> M1.5 -> M1.6; M1.9 (model.py first) -> M1.10, M1.11; M1.7/M1.8 any time.

First slice (acceptance for the whole design): one closed arrival hour with 3 hand-written events for one order
(placed, delivered, duplicate delivered) folded and merged; `select count(*), sum(total_cents) from core.fct_orders`
returns `1, <hand total>`; rerun returns the same; `semlayer compile '{"metrics":["gmv"],"group_by":["delivery_zone__region"]}'`
returns SQL whose result equals `select sum(subtotal_cents) from core.fct_orders`.

## Alternatives recorded

| Choice | Picked | Rejected and why | ADR |
|---|---|---|---|
| Spark execution | Connect server container | local mode in Airflow: Spark OOM shares the scheduler cgroup, fat image | 0001 |
| Landing | JSONL by arrival hour, ack after fsync | Parquet per ack batch: 1 file per batch (~8k tiny files/day at 1 s batches) or in-memory hour buffer that breaks ack-after-durable; event-time partitions rewrite old hours on late events | 0002 |
| Semantic source of truth | own YAML | Ossie: no cardinality, SQL-text metrics, no owner/status | 0003 |
| Write path | Spark staging CSV on a shared volume + task COPY in one Postgres tx | Spark JDBC into staging: no truncate on Postgres (SPK-9), two commits; `collect()` into the task: the history hour sits in the scheduler cgroup | in 0001 |
| Incremental vs rebuild | incremental semilattice merge + rebuild CLI for proof | hourly full rebuild: rerunning an old interval would roll later hours back unless guarded; rebuild kept as the check | - |
