# AI-02 interfaces

Status: proposed (M0.3). The contract every M1 builder codes against; a change here goes through the lead.
Design and reasons: `docs/design.md`. Section numbers are referenced from design.md 13.

Conventions: Python 3.12, typed signatures, frozen dataclasses for records, library functions take explicit arguments
(env vars are read only in `cli.py` modules and DAG files). Times are UTC `datetime` with tzinfo; local business time is
America/Los_Angeles (constant `BUSINESS_TZ` in `foodflow.events`). Money is `int` cents.

## 1. Environment variables

`.env` is git-ignored; `.env.example` (M1.1) lists every name below with a placeholder. Never print values.

| Name | Used by | Example / note |
|---|---|---|
| `ANTHROPIC_API_KEY` | selector | exists |
| `NVIDIA_API_KEY` | Auto Ontology model roles (C-8) | exists |
| `POSTGRES_PASSWORD` | postgres superuser (init and migrations only) | |
| `WH_LOADER_PASSWORD`, `WH_RUNNER_PASSWORD`, `WH_ONTOLOGY_PASSWORD`, `WH_SIM_PASSWORD` | role passwords set by migrations | |
| `WH_LOADER_DSN` | DAGs, loaders, dqkit, obskit, `semlayer verify` | `postgresql://loader:...@postgres:5432/warehouse` |
| `WH_RUNNER_DSN` | `semlayer.runner`, value index reads | `postgresql://semlayer_runner:...@postgres:5432/warehouse` |
| `WH_SIM_DSN` | simulator | `postgresql://sim_reader:...@postgres:5432/warehouse` |
| `AO_DB_PASSWORD` | Auto Ontology app DB on `ao-postgres` (D-002, R2) | |
| `RABBITMQ_DEFAULT_USER`, `RABBITMQ_DEFAULT_PASS` | broker | |
| `RABBITMQ_URL` | simulator, collector, obskit | `amqp://user:pass@rabbitmq:5672/%2F` |
| `LANDING_DIR` | collector, Spark server, Airflow | `/data/landing` (same mount path in all three) |
| `STAGING_DIR` | Spark server (read-write), Airflow (read-only) | `/data/staging` (folded-hour CSV, ADR-0001) |
| `SIM_DIR` | simulator, reconcile | `/data/sim` |
| `SIM_SEED` | simulator | `20261212` |
| `SIM_HISTORY_DAYS` | simulator | `30` |
| `SIM_ORDERS_PER_DAY` | simulator | `1300` |
| `ORDERS_START_DATE` | `orders_hourly` start_date (catchup begins here) | first arrival hour, `2026-12-13T00:00Z` |
| `SPARK_REMOTE` | Airflow tasks | `sc://spark-connect:15002` (SPK-5) |
| `AIRFLOW__CORE__EXECUTOR` | Airflow | `LocalExecutor` |
| `AIRFLOW__DATABASE__SQL_ALCHEMY_CONN` | Airflow | `postgresql+psycopg2://airflow:...@postgres:5432/airflow` |
| `AIRFLOW__CORE__FERNET_KEY`, `AIRFLOW__API_AUTH__JWT_SECRET`, `AIRFLOW_ADMIN_PASSWORD` | Airflow | M1.1 confirms the 3.4.1 names (unverified) |
| `AUTH_SECRET`, `APP_URL`, `AUTO_ONTOLOGY_ADMIN_EMAIL`, `AUTO_ONTOLOGY_ADMIN_PASSWORD` | Auto Ontology (C-7) | `APP_URL=http://localhost:3000` |
| `EMBED_ENDPOINT`, `EMBED_MODEL`, `RERANK_ENDPOINT`, `RERANK_MODEL` | Auto Ontology (C-8) | values from `vendor/auto-ontology/.env.example:56-62` |
| `AO_API_URL` | ontology bridge, eval | `http://ao-frontend:3000` (C-17) |
| `AO_TOKEN_FILE` | ontology bridge | `/data/secrets/ao_token` (0600, git-ignored) |
| `SEMANTIC_DIR` | semlayer | `semantic` |
| `SEMANTIC_DRAFTS_DIR` | `semantic_nightly` ontology refresh output | `/data/semantic/drafts` |
| `SEED_DIR` | `reference_daily` committed id seeds (`restaurant_ids.csv`, `zone_ids.csv`) | `seed` |
| `SELECTOR_MODEL` | selector | `claude-haiku-5-5` (CL-1); second value `claude-sonnet-5-5` |
| `DQ_CHECKS_DIR` | dqkit | `dq/checks` |
| `OBSKIT_WEBHOOK_URL` | obskit | empty = webhook sink off |

## 2. Services and ports (M1.1)

| Service | Image | Host port | Notes |
|---|---|---|---|
| `postgres` | `postgres:17.12` | 55432 | databases `warehouse`, `airflow` |
| `ao-postgres` | `pgvector/pgvector:pg17` | not published | Auto Ontology app DB only (D-002, ruling R2); AO's own migrations own it |
| `rabbitmq` | `rabbitmq:4.3` | 55672 (AMQP) | no management plugin needed (obskit uses passive declare) |
| `airflow-init` (one-shot), `airflow-apiserver`, `airflow-scheduler`, `airflow-dag-processor` | `apache/airflow:3.4.1` + project wheel + `pyspark-client==4.3.0` | 58080 (api) | LocalExecutor |
| `spark-connect` | `apache/spark:4.3.0` + `start-connect-server.sh --master local[2]` | none | mounts `LANDING_DIR` read-only, `STAGING_DIR` read-write |
| `simulator`, `collector` | `docker/app.Dockerfile` (project wheel) | none | mount `SIM_DIR`, `LANDING_DIR` |
| `ao-migrate`, `ao-frontend-migrate` (one-shot), `ao-backend`, `ao-ingestion`, `ao-frontend` | built from `vendor/auto-ontology` (C-2) | 3000 (frontend only) | 3001/3002 never published (C-4); no pgadmin; no MCP server (R5, M8) |

Host ports are high to avoid other projects' containers; M1.1 checks them free before `make up`.

## 3. Event contract v1

File: `src/foodflow/contracts/order_event.v1.json` (package data, loaded with `importlib.resources`) (JSON Schema draft 2020-12, M1.4). Python mirror: `foodflow.events`.

```json
{
  "schema_version": 1,
  "event_id": "8a0e2c1e-3b0f-5c39-9d0e-6f1e0b6a4f21",
  "event_type": "order_placed",
  "order_id": "4b8f6a7e-0d4c-5d1a-8f53-2a9c7c1e9b10",
  "seq": 1,
  "event_time": "2026-11-20T02:03:11.482Z",
  "zone_id": 17,
  "producer": "simulator/1",
  "payload": {}
}
```

Envelope: all fields required, `additionalProperties: false`. `event_id` uuid5 (design 3); `seq` int >= 1, unique per
order; `event_time` UTC ISO-8601 with `Z`; `zone_id` smallint delivery zone (0 = unknown).

| event_type | routing key | payload (all required unless marked) |
|---|---|---|
| `order_placed` | `order.order_placed` | `customer_id` uuid, `restaurant_id` int64, `distance_m` int, `items` [{`line_no` int, `menu_item_id` uuid, `quantity` int, `unit_price_cents` int}], `subtotal_cents`, `delivery_fee_cents`, `service_fee_cents`, `small_order_fee_cents`, `discount_cents`, `tip_cents`, `total_cents` int, `promo_code` string or null |
| `order_accepted` | `order.order_accepted` | `{}` |
| `order_rejected` | `order.order_rejected` | `reason` enum `closed|too_busy|item_unavailable` |
| `order_cancelled` | `order.order_cancelled` | `by` enum `customer|restaurant`, `reason` string enum `changed_mind|too_slow|other` |
| `courier_assigned` | `order.courier_assigned` | `courier_id` uuid |
| `order_picked_up` | `order.order_picked_up` | `{}` |
| `order_delivered` | `order.order_delivered` | `{}` |
| `order_refunded` | `order.order_refunded` | `refund_id` uuid, `amount_cents` int, `reason` enum `missing_item|late_delivery|quality`, `menu_item_id` uuid or null, `order_placed_at` UTC timestamp (cohort time, M6) |

Status after each type: placed, accepted, rejected, cancelled, courier_assigned, picked_up, delivered, refunded
(an order's `status` is that of its max `seq`; `refunded` orders keep `delivered_at`).

```python
# foodflow/events.py (M1.4)
BUSINESS_TZ = "America/Los_Angeles"
EVENT_TYPES: tuple[str, ...]
@dataclass(frozen=True)
class Event:
    schema_version: int; event_id: str; event_type: str; order_id: str; seq: int
    event_time: datetime; zone_id: int; producer: str; payload: dict
def to_json(e: Event) -> bytes                 # compact, sorted keys, no newline
def parse(body: bytes) -> Event                # raises InvalidEvent (deterministic -> DLQ)
class InvalidEvent(ValueError): ...
```

## 4. RabbitMQ declarations (declared idempotently by both publisher and collector at start)

```python
exchange_declare("orders.events", "topic", durable=True)
exchange_declare("orders.dlx", "fanout", durable=True)
queue_declare("orders.events.dlq", durable=True, arguments={"x-queue-type": "quorum"})
queue_bind("orders.events.dlq", "orders.dlx")
queue_declare("orders.events.q", durable=True, arguments={
    "x-queue-type": "quorum", "x-delivery-limit": -1,
    "x-dead-letter-exchange": "orders.dlx",
    "x-dead-letter-strategy": "at-least-once", "x-overflow": "reject-publish"})   # last two unverified (RMQ-4)
queue_bind("orders.events.q", "orders.events", routing_key="order.#")
```

Publisher: `confirm_delivery()`, `basic_publish(..., mandatory=True, properties=BasicProperties(delivery_mode=2,
content_type="application/json", message_id=event_id))`. Collector: `basic_qos(prefetch_count=500)`, batch 200 or 1 s,
fsync, `basic_ack(tag, multiple=True)`.

## 5. Files on disk

```
data/landing/events/arrival_date=YYYY-MM-DD/arrival_hour=HH/part-c1-<start_epoch>-<seg:05d>.jsonl(.open)
data/landing/events/arrival_date=YYYY-MM-DD/arrival_hour=HH/_CLOSED
data/landing/reference/{osm,datasf,mealdb}/fetch_date=YYYY-MM-DD/response.json
data/landing/weather/{forecast,archive}/fetch_hour=YYYY-MM-DDTHH/response.json
data/staging/fold/arrival_hour=YYYY-MM-DDTHH/{orders,items,refunds}/part-*.csv   Spark output, overwritten per run, COPYed by the task
data/sim/schedule/sim_date=YYYY-MM-DD.jsonl        one Event JSON + "emit_time" per line, sorted by emit_time
data/sim/cursor.json                               {"sim_date=YYYY-MM-DD.jsonl": <lines confirmed>, ...}
data/semantic/drafts/YYYY-MM-DD/export.ossie.yaml raw Auto Ontology export (refresh output, M1.10)
data/semantic/drafts/YYYY-MM-DD/<model>.yaml, metrics.yaml, verify_report.json (with drafts_sha256)
data/secrets/ao_token
```

Landing line = the message body bytes exactly as received + `\n`. Arrival date/hour are UTC.
`_CLOSED` (written temp + rename):

```json
{"arrival_hour": "2026-12-12T18:00:00Z", "collector_id": "c1",
 "files": [{"name": "part-c1-1765562400-00003.jsonl", "lines": 812, "bytes": 529311, "sha256": "..."}]}
```

## 6. DDL sketch (M1.2, `sql/migrations/NNNN_name.sql`, applied in order by `make migrate`)

```sql
create schema staging; create schema core; create schema ops;

create table core.dim_zone (
  zone_id smallint primary key, neighborhood text not null, region text not null
    check (region in ('northeast','northwest','southeast','southwest','unknown')),
  centroid_lat numeric(9,6), centroid_lon numeric(9,6), area_km2 numeric(8,3), geojson jsonb);
create table core.dim_restaurant (
  restaurant_id bigint primary key, name text not null, cuisine text not null,
  zone_id smallint not null references core.dim_zone, lat numeric(9,6) not null, lon numeric(9,6) not null,
  price_tier smallint not null, is_active boolean not null);
create table core.dim_menu_item (
  menu_item_id uuid primary key, restaurant_id bigint not null references core.dim_restaurant,
  meal_id int not null, name text not null, category text not null, area text not null,
  price_cents int not null check (price_cents > 0), is_active boolean not null, unique (restaurant_id, meal_id));
create table core.dim_customer (
  customer_id uuid primary key, home_zone_id smallint not null references core.dim_zone,
  segment text not null check (segment in ('new','regular','power')), signup_date date not null);
create table core.dim_courier (
  courier_id uuid primary key, vehicle text not null check (vehicle in ('bike','scooter','car')),
  home_zone_id smallint not null references core.dim_zone, onboard_date date not null);
create table core.dim_date (
  date_key date primary key, day_of_week smallint not null, day_name text not null, is_weekend boolean not null,
  week_start date not null, month_start date not null, year smallint not null);

create table core.fct_orders (
  order_id uuid primary key,
  customer_id uuid, restaurant_id bigint, courier_id uuid,
  delivery_zone_id smallint not null, region text not null, status text not null,
  placed_at timestamptz, placed_at_local timestamp, placed_date_local date, placed_hour_utc timestamptz,
  accepted_at timestamptz, courier_assigned_at timestamptz, picked_up_at timestamptz, delivered_at timestamptz,
  cancelled_at timestamptz, rejected_at timestamptz, cancel_reason text,
  distance_m int, subtotal_cents int, delivery_fee_cents int, service_fee_cents int, small_order_fee_cents int,
  discount_cents int, tip_cents int, total_cents int, promo_code text, item_count int,
  delivery_minutes numeric(8,2),   -- round(extract(epoch from delivered_at - placed_at) / 60, 2); null unless both set
  last_seq int not null, last_arrival_hour timestamptz not null);
create table core.fct_order_items (
  order_id uuid not null, line_no smallint not null, menu_item_id uuid not null, restaurant_id bigint not null,
  region text not null, quantity smallint not null, unit_price_cents int not null, line_total_cents int not null,
  placed_at_local timestamp not null, placed_date_local date not null, primary key (order_id, line_no));
create table core.fct_refunds (
  refund_id uuid primary key, order_id uuid not null, region text not null, delivery_zone_id smallint not null,
  menu_item_id uuid, reason text not null, amount_cents int not null check (amount_cents > 0),
  refunded_at timestamptz not null, refunded_at_local timestamp not null, refunded_date_local date not null,
  order_placed_at_local timestamp not null, order_placed_date_local date not null);
create table core.fct_weather_hourly (
  hour_utc timestamptz primary key, hour_local timestamp not null, temperature_c numeric(4,1),
  precipitation_mm numeric(5,2), weather_code smallint, weather_label text, is_rainy boolean,  -- nullable since 0006
  source text not null check (source in ('archive','forecast')), source_rank smallint not null,
  as_of_hour timestamptz not null);
```

Foreign keys (M4: `semlayer verify` auto-accepts only declared edges), all `deferrable initially deferred` so the
merge transaction checks them at commit: `fct_orders.customer_id -> dim_customer`, `restaurant_id -> dim_restaurant`,
`courier_id -> dim_courier`, `delivery_zone_id -> dim_zone`, `placed_date_local -> dim_date`;
`fct_order_items.order_id -> fct_orders`, `menu_item_id -> dim_menu_item`, `restaurant_id -> dim_restaurant`;
`fct_refunds.order_id -> fct_orders`, `menu_item_id -> dim_menu_item`. A refund's order row exists at commit because
the fold makes an order row from any event of that order. No FK `fct_orders.placed_hour_utc -> fct_weather_hourly`:
a missing weather hour must not block orders, so that edge is certified by a person. Indexes:
`fct_orders (placed_date_local)`, `(region)`, `fct_order_items (menu_item_id)`, `fct_refunds (order_id)`,
`(refunded_date_local)`.

```sql
create table staging.osm_restaurant (...);  create table staging.datasf_zone (...);
create table staging.mealdb_meal (...);      -- typed copies of the landed reference responses, truncated per run

create table ops.batch_log (
  pipeline text not null, interval_start timestamptz not null, interval_end timestamptz not null,
  attempt int not null, status text not null, rows_in jsonb not null, rows_changed jsonb not null,
  started_at timestamptz not null, finished_at timestamptz, primary key (pipeline, interval_start));
create table ops.dq_result (
  pipeline text not null, check_name text not null, interval_start timestamptz not null, severity text not null,
  violations int not null, sample jsonb not null, status text not null, checked_at timestamptz not null,
  primary key (pipeline, check_name, interval_start));
create table ops.alert (
  alert_id bigint generated always as identity primary key, dedup_key text not null unique,
  raised_at timestamptz not null, source text not null, check_name text not null,
  severity text not null check (severity in ('warn','fail')), message text not null, details jsonb not null);
create table ops.metric_drift (
  metric text not null, day date not null, compiled_value numeric, reference_value numeric, delta numeric,
  definitions_version text not null, primary key (metric, day));
create table ops.dimension_values (dimension text not null, value text not null, primary key (dimension, value));
create table ops.analyst_region (role_name text primary key, region text not null);
create table ops.query_audit (
  audit_id bigint generated always as identity primary key, asked_at timestamptz not null default now(),
  session_user_name text not null, caller_role text not null, question text, spec jsonb, sql_text text,
  sql_sha256 text, metric_versions jsonb, definitions_version text, row_count int, status text not null,
  error text, duration_ms int, data_as_of timestamptz);
```

Roles and policies:

```sql
create role loader login password :'loader_pw';          -- owner of staging, core, ops
create role admin nologin;  create role analyst nologin;
create role analyst_northeast nologin in role analyst;   -- and northwest, southeast, southwest
create role semlayer_runner login noinherit password :'runner_pw';
grant admin, analyst_northeast, analyst_northwest, analyst_southeast, analyst_southwest
  to semlayer_runner with inherit false, set true;
create role ontology_reader login password :'ontology_pw';
create role sim_reader login password :'sim_pw';

grant usage on schema core to admin, analyst, ontology_reader, sim_reader;
grant select on all tables in schema core to admin, analyst, ontology_reader;
grant select on core.dim_zone, core.dim_restaurant, core.dim_menu_item, core.dim_customer, core.dim_courier,
  core.fct_weather_hourly to sim_reader;
grant usage on schema ops to semlayer_runner;
grant insert on ops.query_audit to semlayer_runner; grant select on ops.dimension_values, ops.analyst_region, ops.batch_log to semlayer_runner;
grant usage on schema ops to analyst; grant select on ops.analyst_region to analyst;   -- policy subquery runs as the caller (PG-3)

alter table core.fct_orders enable row level security;          -- same for fct_order_items, fct_refunds
create policy all_rows on core.fct_orders for select to admin, ontology_reader using (true);
create policy own_region on core.fct_orders for select to analyst
  using (region = (select r.region from ops.analyst_region r where r.role_name = current_user));
```

## 7. Module signatures

### 7.1 Sources and reference (M1.3)

```python
# foodflow/world.py   shared by reference, sources and simulator (M1.3, written first)
@dataclass(frozen=True)
class Zone: zone_id: int; neighborhood: str; region: str; centroid_lat: float; centroid_lon: float
            area_km2: float; polygons: tuple[tuple[tuple[float, float], ...], ...]
@dataclass(frozen=True)
class Restaurant: restaurant_id: int; name: str; cuisine: str; zone_id: int; lat: float; lon: float; price_tier: int
@dataclass(frozen=True)
class MenuItem: menu_item_id: str; restaurant_id: int; meal_id: int; name: str; category: str; area: str; price_cents: int
@dataclass(frozen=True)
class Customer: customer_id: str; home_zone_id: int; segment: str; signup_date: date
@dataclass(frozen=True)
class Courier: courier_id: str; vehicle: str; home_zone_id: int; onboard_date: date
@dataclass(frozen=True)
class WeatherRow: hour_utc: datetime; temperature_c: Decimal | None; precipitation_mm: Decimal | None
                  weather_code: int | None; source: str; as_of_hour: datetime
def population(seed: int, zones: Sequence[Zone]) -> tuple[tuple[Customer, ...], tuple[Courier, ...]]   # feeds dims and simulator
# foodflow/sources/{osm,datasf,mealdb}.py
def fetch(landing_dir: Path, fetch_date: date, client: httpx.Client) -> Path   # writes response.json once; returns path; raises SourceDown
# foodflow/sources/weather.py
def fetch_forecast(landing_dir: Path, fetch_hour: datetime, client: httpx.Client) -> Path   # past_days=2, forecast_days=1, timezone=GMT
def fetch_archive(landing_dir: Path, start: date, end: date, client: httpx.Client) -> Path
def weather_rows(response_path: Path, source: str, as_of_hour: datetime) -> list[WeatherRow]
def upsert_weather(conn: psycopg.Connection, rows: list[WeatherRow]) -> int     # guard (source_rank, as_of_hour)
class SourceDown(RuntimeError): ...
def latest_landed(landing_dir: Path, source: str, on_or_before: date) -> Path   # fallback snapshot
# foodflow/reference/sample.py
def sample_restaurants(osm_response: Path, per_cuisine: dict[str, int]) -> list[int]   # deterministic; writes seed/restaurant_ids.csv via cli
# foodflow/reference/geo.py
def zone_of(lat: float, lon: float, zones: list[Zone]) -> int                   # ray casting; 0 when outside
def region_of(centroid_lat: float, centroid_lon: float) -> str
# foodflow/reference/dims.py
def load_staging(conn, paths: dict[str, Path]) -> dict[str, int]
def build_dims(conn, seed: int) -> dict[str, int]    # one transaction: zones, restaurants, menu items, customers, couriers; soft delete
```

### 7.2 Simulator (M1.4)

```python
# foodflow/simulator/model.py   (pure)
@dataclass(frozen=True)
class World: zones: tuple[Zone, ...]; restaurants: tuple[Restaurant, ...]; menu: tuple[MenuItem, ...]
             customers: tuple[Customer, ...]; couriers: tuple[Courier, ...]
def demand(local_hour: datetime, weather: WeatherRow | None, orders_per_day: int) -> float
def simulate_day(seed: int, sim_date: date, world: World, weather: Mapping[datetime, WeatherRow],
                 orders_per_day: int) -> list[ScheduledEvent]                   # sorted by emit_time
@dataclass(frozen=True)
class ScheduledEvent: emit_time: datetime; event: Event
# foodflow/simulator/schedule.py
def ensure_schedule(sim_dir: Path, sim_date: date, make: Callable[[], list[ScheduledEvent]]) -> Path   # create once, temp + rename
def due_events(sim_dir: Path, cursor: Mapping[str, int], now: datetime) -> Iterator[tuple[str, int, Event]]
# foodflow/simulator/publisher.py
class Publisher:                                         # state: channel + cursor
    def __init__(self, url: str, sim_dir: Path) -> None
    def publish_due(self, now: datetime) -> int         # confirms each, advances cursor.json after confirm
# foodflow/reconcile.py
def reconcile(sim_dir: Path, landing_dir: Path) -> ReconcileReport   # missing, extra, duplicates_landed; exit 1 if missing
```

### 7.3 Collector (M1.4)

```python
# foodflow/collector/landing.py
class HourWriter:                                        # owns the open segment of the current arrival hour
    def __init__(self, landing_dir: Path, collector_id: str) -> None
    def write_batch(self, bodies: list[bytes], arrival: datetime) -> None   # append, flush, fsync; rotates hour
    def close_hours_before(self, hour: datetime) -> list[datetime]          # rename .open, write _CLOSED
def recover(landing_dir: Path, collector_id: str, now: datetime) -> list[datetime]   # truncate torn lines, close past hours
# foodflow/collector/consumer.py
def run(url: str, landing_dir: Path, collector_id: str = "c1", batch_size: int = 200,
        batch_seconds: float = 1.0, dlq_cap: tuple[int, int] = (10, 1000)) -> None
```

### 7.4 Spark fold and load (M1.5)

```python
# foodflow/spark/fold.py
def closed_files(landing_dir: Path, arrival_hour: datetime) -> list[Path] | None   # None if no _CLOSED
def fold_hour(spark: SparkSession, files: list[Path], out_dir: Path) -> FoldStats
    # writes out_dir/{orders,items,refunds}/part-*.csv (header, mode overwrite); returns counts only, no collect()
@dataclass(frozen=True)
class FoldStats: lines: int; parsed: int; parse_failed: int; duplicates: int
                 payload_conflicts: int; seq_conflicts: int; orders: int; items: int; refunds: int
# foodflow/load/merge.py
def merge_hour(conn: psycopg.Connection, interval_start: datetime, interval_end: datetime,
               fold_dir: Path, stats: FoldStats, gate: Callable[[psycopg.Connection], None]) -> dict[str, int]
    # one transaction: temp tables, COPY streamed from fold_dir CSV, load/sql/merge_fct_orders.sql,
    # merge_fct_order_items.sql, merge_fct_refunds.sql, gate(conn) (dqkit), ops.batch_log upsert
def rebuild(conn, spark, landing_dir: Path, staging_dir: Path, schema: str = "core_rebuild") -> dict[str, int]
```

CSV columns = `core.fct_orders` columns minus derived ones (local date/hour, region, delivery_minutes are computed in
the merge SQL from `dim_zone` and the timestamps); items and refunds mirror their tables. `FoldStats` feeds the
`empty_interval` and reconciliation checks.

### 7.5 DAGs (M1.6)

`dags/reference_daily.py`, `dags/weather_hourly.py`, `dags/orders_hourly.py`, `dags/semantic_nightly.py`. Each task body
is one call into the functions of this section with `data_interval_start/end`; no business logic in DAG files. Every
DAG sets `schedule=CronDataIntervalTimetable(<cron>, timezone="UTC")` (crons, retries, `max_active_runs` in design 6;
M7). `orders_hourly`: `arrival_hour = data_interval_start`, assert `data_interval_end - data_interval_start ==
timedelta(hours=1)`. `semantic_nightly` tasks: `ontology.verify.verify_certified`, `drift.golden_drift`,
`selector.values.refresh_value_index`, `ontology.client.refresh` (7.8, 7.9).

### 7.6 obskit (M1.7)

```python
@dataclass(frozen=True)
class CheckResult: name: str; status: Literal["ok", "warn", "fail"]; observed: float | None
                   threshold: float | None; details: dict
def freshness(conn, table: str, column: str, max_age: timedelta, as_of: datetime) -> CheckResult
def volume(conn, table: str, time_column: str, start: datetime, end: datetime, min_rows_per_hour: int) -> CheckResult
def missing(conn, table: str, columns: Sequence[str], max_null_share: float, where: Composable | None = None) -> CheckResult
def queue_depth(url: str, queue: str, max_ready: int) -> CheckResult
def volume(...)   # start and end must be hour-aligned; ValueError otherwise
def emit(results: Sequence[CheckResult], *, source: str, interval_start: datetime, dsn: str | None = None,
         webhook_url: str | None = None, raised_at: datetime | None = None) -> int
# own autocommit connection on dsn, so an alert survives the caller's rollback; ops.alert + JSON log + webhook
# dedup_key = source:name:status:interval_start
```

Table and column names are passed as `psycopg.sql.Identifier`-checked strings from code constants, never user input.

### 7.7 dqkit (M1.8)

```python
@dataclass(frozen=True)
class CheckOutcome: name: str; severity: Literal["block", "warn"]; violations: int; sample: list[dict]
@dataclass(frozen=True)
class Report: pipeline: str; interval_start: datetime; outcomes: tuple[CheckOutcome, ...]
def run(pipeline: str, conn, start: datetime, end: datetime,
        checks_dir: Path | None = None, results_dsn: str | None = None) -> Report   # checks_dir default DQ_CHECKS_DIR
def gate(report: Report) -> None                      # raises DQFailed(report) on a block check over max_rows
class DQFailed(RuntimeError): ...
```

### 7.8 Selector, runner, CLI (M1.11)

```python
# semlayer/selector/schema.py
def output_schema(catalog: Catalog, graph: JoinGraph) -> dict   # byte-stable for one definitions_version
# semlayer/selector/prompt.py
def system_prompt(catalog: Catalog, graph: JoinGraph) -> str   # names, descriptions, synonyms, units, grains, path lines; no table names
# semlayer/selector/values.py
class DbValueIndex:                                   # implements model.ValueIndex; whole table in memory (a few thousand values)
    def __init__(self, values: Mapping[str, Iterable[str]]) -> None   # key = bare dimension name, the key validate() looks up
    def canonical(self, dimension: str, value: str) -> str | None   # case-insensitive exact match
    def nearest(self, dimension: str, value: str, n: int = 3) -> list[str]   # difflib
def load_value_index(conn) -> DbValueIndex                # reads all of ops.dimension_values (runner has SELECT)
def refresh_value_index(conn, catalog: Catalog) -> int    # semantic_nightly as loader: one transaction, delete then
    # insert select distinct of every categorical dimension; every path to zones.region shares the 'region' set
# semlayer/selector/select.py
@dataclass(frozen=True)
class Selection: action: Literal["query", "ask_back", "rejected"]; spec: Spec | None
                 message: str | None; attempts: int; usage: dict
def select(question: str, catalog: Catalog, graph: JoinGraph, client: anthropic.Anthropic, model: str,
           values: ValueIndex | None, max_tokens: int = 1024) -> Selection   # client built with timeout=30, max_retries=0; <= 2 calls;
    # ambiguous and bad_filter_value ask back with the options; a 429 waits retry-after (<= 10 s) inside the 2 calls, else fails
def nearest_metrics(text: str, catalog: Catalog, n: int = 3) -> list[str]
# semlayer/runner.py
@dataclass(frozen=True)
class Answer: columns: list[str]; rows: list[tuple]; metric_versions: dict[str, int]
              definitions_version: str; sql_sha256: str; caller_role: str; data_as_of: datetime | None
class AuditFailed(RuntimeError): ...                  # fail-closed: no Answer is returned
def run_spec(spec: Spec, caller_role: str, catalog: Catalog, dsn: str, timeout_ms: int = 10_000,
             question: str | None = None) -> Answer   # executes with prepare=True (one statement only)
def ask(question: str, caller_role: str, catalog: Catalog, client, model: str, dsn: str) -> Answer | Selection
    # checks the role before any LLM call, loads the value index, passes it to select
    # caller_role comes from the trusted entry point (CLI --role in the demo), asserted, not authenticated
# semlayer/cli.py   argparse entry point `semlayer`; imports only, no logic
#   compile | check | verify | certify | ontology {token,refresh,convert} | ask
```

### 7.9 Ontology bridge, certify, drift (M1.10)

```python
# semlayer/ontology/client.py
class AOClient:                                        # state: base url + token
    def __init__(self, base_url: str, token: str) -> None
    def ensure_connection(self, host: str, database: str, user: str, password: str, schemas: list[str]) -> str
    def enable_compilation(self) -> None
    def wait_ready(self, deadline_s: int = 1800, every_s: int = 15) -> dict
    def database_id(self, name: str) -> str
    def export_ossie(self, database_ids: list[str]) -> str
    def ask(self, question: str, timeout_s: int = 900) -> dict   # SSE; returns the result event (C-32)
def mint_token(base_url: str, email: str, password: str, token_file: Path) -> None   # never prints the token
def refresh(client: AOClient, conn, out_dir: Path, day: date, reference_sql_dir: Path) -> VerifyReport
    # semantic_nightly: compile, wait, export, convert, verify; writes out_dir/<day>/
# semlayer/ontology/convert.py
def ossie_to_drafts(ossie_yaml: str) -> tuple[list[ModelDef], list[MetricDef], list[Verdict]]   # unconvertible -> rejected verdicts
# semlayer/ontology/verify.py
@dataclass(frozen=True)
class Verdict: object_kind: Literal["key", "relationship", "measure", "metric"]; name: str
               verdict: Literal["accepted", "proposed", "rejected", "agrees"]; reason: str | None; evidence: dict
@dataclass(frozen=True)
class VerifyReport: verdicts: tuple[Verdict, ...]; summary: dict[str, int]   # accepted, proposed, rejected, agrees, human_added
def verify(models: list[ModelDef], metrics: list[MetricDef], conn, certified: Catalog | None,
           reference_sql_dir: Path) -> VerifyReport
def verify_certified(conn, catalog: Catalog, reference_sql_dir: Path) -> VerifyReport   # semantic_nightly
# semlayer/ontology/certify.py
class CertifyRefused(RuntimeError): ...
def certify(object_ref: str, report: VerifyReport, drafts_dir: Path, semantic_dir: Path, owner: str,
            reference_sql_dir: Path, reviewed_by: str | None = None, origin_reason: str | None = None) -> Path
    # object_ref "model:orders" | "metric:gmv" | "relationship:orders.customer"; writes status certified,
    # origin auto-ontology, version + 1; refuses rejected, proposed without reviewed_by + origin_reason,
    # and a metric without reference SQL + values.yaml row
# semlayer/drift.py
@dataclass(frozen=True)
class DriftRow: metric: str; day: date; compiled_value: Decimal | None; reference_value: Decimal | None; delta: Decimal | None
def golden_drift(conn, catalog: Catalog, reference_sql_dir: Path, day: date) -> list[DriftRow]   # upserts ops.metric_drift
```

Verdict reasons: `no_constraint` (also: draft table missing or empty `primary_key`), `duplicates`, `orphans`, `many_to_many`, `cardinality_mismatch`, `no_reference`, `value_mismatch`, `no_evidence` (measure row count 0 or either value NULL), `unconvertible_sql`, `expression_field`, `definition_changed` (draft contradicts a certified object) (design 8).

As built in M1.10 (accepted by the lead): `Verdict.object_kind` also takes `dimension` (for `expression_field`); `VerifyReport.drafts_sha256: dict[str, str]` (draft file name -> sha256, written by `refresh`; certify refuses a draft whose bytes differ); `golden_drift(..., compile_fn=semlayer.compiler.compile)` test seam, a metric whose compiled and reference values are both NULL has delta 0, exactly one NULL has delta NULL (drift); `AOClient(..., transport: httpx.BaseTransport | None = None)` and `mint_token(..., transport=None)` test seams; `is_ready(status, t0) -> bool` (running false, calculated true, last_success_at > t0, no later failure; a time without offset is UTC); `refresh` writes everything to `out_dir/<day>/` including `export.ossie.yaml`. Reference SQL returns one value and takes `%(start)s`/`%(end)s` (a literal `%` is written `%%`). Certify refuses `agrees` (already certified) and any human-origin model or metric in `semantic/` (edit by hand); certifying a relationship changes only that relationship and the model version.

### 7.10 semlayer core (M1.9; `model.py` first)

```python
# semlayer/model.py   every shared semlayer type; other modules import, never redefine
@dataclass(frozen=True)
class FilterDef: column: str; op: str; value: str | int | Decimal | bool | date | tuple
@dataclass(frozen=True)
class RelationshipDef: name: str; column: str; to: str; cardinality: Literal["many_to_one", "one_to_one"] | None
@dataclass(frozen=True)
class DimensionDef: name: str; column: str; type: Literal["categorical", "time", "number", "boolean"]; grains: tuple[str, ...]
@dataclass(frozen=True)
class MeasureDef: name: str; agg: str; column: str; agg_time: str; filter: tuple[FilterDef, ...]
@dataclass(frozen=True)
class ModelDef: name: str; table: str; entity: str; primary_key: tuple[str, ...]; owner: str; status: str
                version: int; origin: Literal["auto-ontology", "human"]; origin_reason: str | None; description: str
                relationships: tuple[RelationshipDef, ...]; dimensions: tuple[DimensionDef, ...]; measures: tuple[MeasureDef, ...]
@dataclass(frozen=True)
class MetricDef: name: str; type: str; owner: str; status: str; version: int; origin: str; origin_reason: str | None
                 unit: str; description: str; synonyms: tuple[str, ...]; measure: str | None; numerator: str | None
                 denominator: str | None; expr: str | None; metrics: tuple[str, ...]; window_days: int | None
@dataclass(frozen=True)
class Catalog: models: Mapping[str, ModelDef]; metrics: Mapping[str, MetricDef]; definitions_version: str
@dataclass(frozen=True)
class Hop: from_model: str; relationship: str; to_model: str
@dataclass(frozen=True)
class JoinPath: from_model: str; hops: tuple[Hop, ...]; dimension: str; name: str   # roles + dimension joined by "__"
@dataclass(frozen=True)
class JoinGraph: edges: Mapping[str, tuple[Hop, ...]]; dimensions: Mapping[str, tuple[str, ...]]
                 metric_models: Mapping[str, tuple[str, ...]]   # name -> reachable qualified dims; metric -> models
@dataclass(frozen=True)
class Filter: dimension: str; op: str; values: tuple[str, ...]
@dataclass(frozen=True)
class MetricFilter: metric: str; op: str; value: Decimal
@dataclass(frozen=True)
class TimeRange: start: date; end: date                # half-open, business local dates
@dataclass(frozen=True)
class OrderBy: field: str; direction: Literal["asc", "desc"]
@dataclass(frozen=True)
class Spec: metrics: tuple[str, ...]; group_by: tuple[str, ...]; filters: tuple[Filter, ...]
            metric_filters: tuple[MetricFilter, ...]; time_range: TimeRange | None
            order_by: tuple[OrderBy, ...]; limit: int
class ValueIndex(Protocol):
    def canonical(self, dimension: str, value: str) -> str | None: ...
    def nearest(self, dimension: str, value: str, n: int = 3) -> list[str]: ...
class SpecError(ValueError): kind: str; message: str; options: tuple[str, ...]
@dataclass(frozen=True)
class Compiled: sql: str; sql_sha256: str; metric_versions: dict[str, int]; definitions_version: str
# semlayer/catalog.py
def load_catalog(semantic_dir: Path, statuses: frozenset[str] = frozenset({"certified"})) -> Catalog
# semlayer/graph.py
def build_graph(catalog: Catalog) -> JoinGraph
def paths(graph: JoinGraph, from_model: str, max_hops: int = 4) -> list[JoinPath]   # many_to_one / one_to_one only
def references(graph: JoinGraph, catalog: Catalog) -> list[str]   # bare names + every prefixed suffix: the LLM enum (M3)
def resolve(graph: JoinGraph, from_model: str, reference: str) -> JoinPath   # SpecError unreachable | ambiguous(options)
# semlayer/spec.py
def from_json(obj: dict) -> Spec;  def normalize(spec: Spec, graph: JoinGraph) -> Spec;  def cache_key(spec, version, dialect) -> str
# semlayer/validate.py
def validate(spec: Spec, catalog: Catalog, graph: JoinGraph, values: ValueIndex | None) -> Spec   # normalized
# semlayer/compiler.py
def compile(spec: Spec, catalog: Catalog, dialect: Literal["postgres", "bigquery"] = "postgres") -> Compiled
```

`SpecError.kind` enum: `unknown_name`, `unreachable`, `ambiguous`, `bad_grain`, `bad_operator`, `bad_filter_value`,
`bad_filter_shape`, `bad_order_by`, `bad_metric_filter`, `bad_limit`, `bad_cumulative`, `unsupported_for_dialect`. Time filters take local dates only; `ne`/`not_in` keep NULL keys.

## 8. Semantic YAML

`semantic/schema.json` (JSON Schema) validates every file; CI fails on an unknown key.

```yaml
# semantic/models/orders.yaml
name: orders
table: core.fct_orders
entity: order
primary_key: [order_id]
owner: ops-analytics
status: certified            # draft | certified | deprecated
version: 1
origin: auto-ontology        # auto-ontology | human (R1)
origin_reason: null          # required when origin is human or the object was proposed
description: One row per order placed through the marketplace (simulated on real SF places).
relationships:
  - {name: customer, column: customer_id, to: customers, cardinality: many_to_one}
  - {name: restaurant, column: restaurant_id, to: restaurants, cardinality: many_to_one}
  - {name: delivery_zone, column: delivery_zone_id, to: zones, cardinality: many_to_one}
  - {name: courier, column: courier_id, to: couriers, cardinality: many_to_one}
  - {name: placed_hour, column: placed_hour_utc, to: weather_hourly, cardinality: many_to_one}
  - {name: placed_date, column: placed_date_local, to: dates, cardinality: many_to_one}
dimensions:
  - {name: placed_at, column: placed_at_local, type: time, grains: [hour, day, week, month]}
  - {name: status, column: status, type: categorical}
  - {name: promo_code, column: promo_code, type: categorical}
measures:
  - {name: order_count, agg: count, column: order_id, agg_time: placed_at}
  - {name: delivered_count, agg: count, column: order_id, agg_time: placed_at,
     filter: [{column: status, op: in, value: [delivered, refunded]}]}
  - {name: cancelled_order_count, agg: count, column: order_id, agg_time: placed_at,
     filter: [{column: status, op: in, value: [cancelled, rejected]}]}
  - {name: delivered_subtotal, agg: sum, column: subtotal_cents, agg_time: placed_at,
     filter: [{column: status, op: in, value: [delivered, refunded]}]}
  - {name: customers_distinct, agg: count_distinct, column: customer_id, agg_time: placed_at}
```

```yaml
# semantic/metrics.yaml
metrics:
  - {name: gmv, type: simple, measure: orders.delivered_subtotal, unit: usd_cents, owner: finance, status: certified,
     version: 1, description: Food subtotal before fees, discounts and tips., synonyms: [gross merchandise value, sales]}
  - {name: average_order_value, type: ratio, numerator: orders.delivered_subtotal, denominator: orders.delivered_count,
     unit: usd_cents, owner: finance, status: certified, version: 1, description: ..., synonyms: [aov]}
  - {name: net_revenue, type: derived, expr: "gross_bookings - order_refund_amount", metrics: [gross_bookings, order_refund_amount],
     unit: usd_cents, owner: finance, status: certified, version: 1, description: ..., synonyms: []}
  - {name: gmv_rolling_7d, type: cumulative, measure: orders.delivered_subtotal, window_days: 7, unit: usd_cents, ...}
```

Keys and enums: `relationships[].cardinality` in `many_to_one|one_to_one`; `dimensions[].type` in
`categorical|time|number|boolean`; `grains` subset of `hour|day|week|month`; `measures[].agg` in
`sum|count|count_distinct|min|max`; filter `op` in `eq|ne|in|not_in|gt|gte|lt|lte`; metric `type` in
`simple|ratio|derived|cumulative`; `unit` in `usd_cents|count|minutes|ratio|celsius`. `origin` in `auto-ontology|human`; `origin_reason` string, required for `human`. Measure `filter`: list of
`{column, op, value}` on the model's own columns, typed value (a list for `in|not_in`), no SQL text (M6). Names match `^[a-z][a-z0-9_]*$`
and contain no `__`. `semantic/golden/reference/<metric>.sql` holds the hand-written reference query per metric;
`semantic/golden/values.yaml` holds `{metric, slice, value}` on the fixture; both are owned by M2.1 and written
independently of the compiler (M9).

## 9. Query spec

Internal spec (what `semlayer.spec.from_json` accepts; the CLI and the runner use it):

```json
{"metrics": ["gmv", "average_order_value"],
 "group_by": ["metric_time__week", "delivery_zone__region"],
 "filters": [{"dimension": "status", "op": "in", "values": ["delivered", "refunded"]}],
 "metric_filters": [{"metric": "gmv", "op": "gt", "value": 100000}],
 "time_range": {"start": "2026-11-12", "end": "2026-12-12"},
 "order_by": [{"field": "gmv", "direction": "desc"}],
 "limit": 100}
```

`time_range` is half-open `[start, end)` on `metric_time` in business local dates. `order_by[].field` names a
requested metric or group_by entry, `direction` `asc|desc`; `limit` 1..1,000 (default 1,000);
`metric_filters[].metric` is a requested metric; group_by and filter dimensions are bare names or prefixed
references (M2, M3). LLM output = this object plus
`action` (`query|ask_back`) and `clarification` (string or null), all keys required (design 9).

## 10. Answer and audit

```json
{"columns": ["metric_time__week", "delivery_zone__region", "gmv", "average_order_value"],
 "rows": [["2026-11-16", "northeast", 1234500, 2875.4]],
 "metric_versions": {"gmv": 1, "average_order_value": 1},
 "definitions_version": "sha256:...", "sql_sha256": "...", "caller_role": "analyst_northeast",
 "data_as_of": "2026-12-12T18:00:00Z"}
```

Audit row: section 6 `ops.query_audit`, committed before the answer is returned; an audit failure returns an error,
never the answer (fail-closed). `caller_role` is asserted by the entry point, not authenticated. `status` in `ok|rejected|ask_back|error|timeout`.

## 11. Commands (Makefile targets call these; M1.1 wires them)

One owner per file (M10): each foodflow package has its own `__main__.py`; `semlayer` has one entry point,
`semlayer/cli.py` (M1.11), that only imports.

| Command | Implemented by |
|---|---|
| `make up`, `make down`, `make migrate`, `make check` (lint + unit + property) | M1.1 |
| `uv run python -m foodflow.reference sample|build`, `uv run python -m foodflow.sources.weather archive --days 30` | M1.3 |
| `uv run python -m foodflow.simulator history --days 30|live`, `python -m foodflow.collector run|dlq-replay --limit N`, `python -m foodflow.reconcile` | M1.4 |
| `uv run python -m foodflow.load rebuild --schema core_rebuild` | M1.5 |
| `uv run semlayer compile '<spec json>' [--dialect bigquery]`, `semlayer check` | M1.9 functions, M1.11 CLI |
| `uv run semlayer verify [--certified]`, `semlayer certify <kind>:<name> --owner <o> [--reviewed-by <p> --origin-reason <t>]`, `semlayer ontology token|refresh|convert` | M1.10 functions; CLI wiring M3.2 (first real AO run on the loaded warehouse) |
| `uv run semlayer ask "<question>" --role analyst_northeast` | M1.11 |
| CI: `scripts/ci/{unit-skips,dags,golden}.sh`, `scripts/ci/engines.sh up|test|down` (jobs in `docs/ci.md`) | M2.3 |

## 12. Dependencies (M1.1 writes them into `pyproject.toml` once)

| Package | Pin | Why |
|---|---|---|
| `sqlglot` | `==30.40.0` | SG-1 (minor is breaking) |
| `anthropic` | `>=2.20,<3` | CL-17 |
| `pyspark-client` | `==4.3.0` | SPK-4 (match server) |
| `psycopg[binary]` | `>=3.2,<4` | COPY, `sql.Identifier` |
| `pika` | `>=1.3,<2` | blocking confirms (PIKA-1); exact pin unverified |
| `httpx` | `>=0.27,<1` | sources, AO client, SSE |
| `pyyaml`, `jsonschema`, `pydantic>=2` | latest at M1.1 | YAML, schemas |
| dev: `pytest`, `hypothesis`, `ruff` | latest at M1.1 | tests |

Airflow image installs the project wheel without `pyspark-client` conflicts; `apache-airflow` itself is not a project
dependency (DAG tests import `airflow.sdk` inside the image only).
