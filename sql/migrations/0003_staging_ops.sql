set local role loader;

create table staging.osm_restaurant (
  osm_id bigint primary key,
  name text,
  cuisine text,
  lat numeric(9,6) not null,
  lon numeric(9,6) not null,
  tags jsonb not null
);

create table staging.datasf_zone (
  zone_id smallint primary key,
  neighborhood text not null,
  region text not null,
  centroid_lat numeric(9,6),
  centroid_lon numeric(9,6),
  area_km2 numeric(8,3),
  geojson jsonb
);

create table staging.mealdb_meal (
  meal_id int primary key,
  name text not null,
  category text,
  area text
);

create table ops.batch_log (
  pipeline text not null,
  interval_start timestamptz not null,
  interval_end timestamptz not null,
  attempt int not null,
  status text not null,
  rows_in jsonb not null,
  rows_changed jsonb not null,
  started_at timestamptz not null,
  finished_at timestamptz,
  primary key (pipeline, interval_start)
);

create table ops.dq_result (
  pipeline text not null,
  check_name text not null,
  interval_start timestamptz not null,
  severity text not null,
  violations int not null,
  sample jsonb not null,
  status text not null,
  checked_at timestamptz not null,
  primary key (pipeline, check_name, interval_start)
);

create table ops.alert (
  alert_id bigint generated always as identity primary key,
  dedup_key text not null unique,
  raised_at timestamptz not null,
  source text not null,
  check_name text not null,
  severity text not null check (severity in ('warn', 'fail')),
  message text not null,
  details jsonb not null
);

create table ops.metric_drift (
  metric text not null,
  day date not null,
  compiled_value numeric,
  reference_value numeric,
  delta numeric,
  definitions_version text not null,
  primary key (metric, day)
);

create table ops.dimension_values (
  dimension text not null,
  value text not null,
  primary key (dimension, value)
);

create table ops.analyst_region (
  role_name text primary key,
  region text not null
);

create table ops.query_audit (
  audit_id bigint generated always as identity primary key,
  asked_at timestamptz not null default now(),
  session_user_name text not null,
  caller_role text not null,
  question text,
  spec jsonb,
  sql_text text,
  sql_sha256 text,
  metric_versions jsonb,
  definitions_version text,
  row_count int,
  status text not null,
  error text,
  duration_ms int,
  data_as_of timestamptz
);

insert into ops.analyst_region (role_name, region) values
  ('analyst_northeast', 'northeast'),
  ('analyst_northwest', 'northwest'),
  ('analyst_southeast', 'southeast'),
  ('analyst_southwest', 'southwest');
