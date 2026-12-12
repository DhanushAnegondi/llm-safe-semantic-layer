set local role loader;

create table core.dim_zone (
  zone_id smallint primary key,
  neighborhood text not null,
  region text not null check (region in ('northeast', 'northwest', 'southeast', 'southwest', 'unknown')),
  centroid_lat numeric(9,6),
  centroid_lon numeric(9,6),
  area_km2 numeric(8,3),
  geojson jsonb
);

create table core.dim_restaurant (
  restaurant_id bigint primary key,
  name text not null,
  cuisine text not null,
  zone_id smallint not null references core.dim_zone (zone_id) deferrable initially deferred,
  lat numeric(9,6) not null,
  lon numeric(9,6) not null,
  price_tier smallint not null,
  is_active boolean not null
);

create table core.dim_menu_item (
  menu_item_id uuid primary key,
  restaurant_id bigint not null references core.dim_restaurant (restaurant_id) deferrable initially deferred,
  meal_id int not null,
  name text not null,
  category text not null,
  area text not null,
  price_cents int not null check (price_cents > 0),
  is_active boolean not null,
  unique (restaurant_id, meal_id)
);

create table core.dim_customer (
  customer_id uuid primary key,
  home_zone_id smallint not null references core.dim_zone (zone_id) deferrable initially deferred,
  segment text not null check (segment in ('new', 'regular', 'power')),
  signup_date date not null
);

create table core.dim_courier (
  courier_id uuid primary key,
  vehicle text not null check (vehicle in ('bike', 'scooter', 'car')),
  home_zone_id smallint not null references core.dim_zone (zone_id) deferrable initially deferred,
  onboard_date date not null
);

create table core.dim_date (
  date_key date primary key,
  day_of_week smallint not null,
  day_name text not null,
  is_weekend boolean not null,
  week_start date not null,
  month_start date not null,
  year smallint not null
);

create table core.fct_weather_hourly (
  hour_utc timestamptz primary key,
  hour_local timestamp not null,
  temperature_c numeric(4,1),
  precipitation_mm numeric(5,2),
  weather_code smallint,
  weather_label text,
  is_rainy boolean not null,
  source text not null check (source in ('archive', 'forecast')),
  source_rank smallint not null,
  as_of_hour timestamptz not null
);

create table core.fct_orders (
  order_id uuid primary key,
  customer_id uuid references core.dim_customer (customer_id) deferrable initially deferred,
  restaurant_id bigint references core.dim_restaurant (restaurant_id) deferrable initially deferred,
  courier_id uuid references core.dim_courier (courier_id) deferrable initially deferred,
  delivery_zone_id smallint not null references core.dim_zone (zone_id) deferrable initially deferred,
  region text not null,
  status text not null,
  placed_at timestamptz,
  placed_at_local timestamp,
  placed_date_local date references core.dim_date (date_key) deferrable initially deferred,
  placed_hour_utc timestamptz,
  accepted_at timestamptz,
  courier_assigned_at timestamptz,
  picked_up_at timestamptz,
  delivered_at timestamptz,
  cancelled_at timestamptz,
  rejected_at timestamptz,
  cancel_reason text,
  distance_m int,
  subtotal_cents int,
  delivery_fee_cents int,
  service_fee_cents int,
  small_order_fee_cents int,
  discount_cents int,
  tip_cents int,
  total_cents int,
  promo_code text,
  item_count int,
  delivery_minutes numeric(8,2),
  last_seq int not null,
  last_arrival_hour timestamptz not null
);

create table core.fct_order_items (
  order_id uuid not null references core.fct_orders (order_id) deferrable initially deferred,
  line_no smallint not null,
  menu_item_id uuid not null references core.dim_menu_item (menu_item_id) deferrable initially deferred,
  restaurant_id bigint not null references core.dim_restaurant (restaurant_id) deferrable initially deferred,
  region text not null,
  quantity smallint not null,
  unit_price_cents int not null,
  line_total_cents int not null,
  placed_at_local timestamp not null,
  placed_date_local date not null,
  primary key (order_id, line_no)
);

create table core.fct_refunds (
  refund_id uuid primary key,
  order_id uuid not null references core.fct_orders (order_id) deferrable initially deferred,
  region text not null,
  delivery_zone_id smallint not null,
  menu_item_id uuid references core.dim_menu_item (menu_item_id) deferrable initially deferred,
  reason text not null,
  amount_cents int not null check (amount_cents > 0),
  refunded_at timestamptz not null,
  refunded_at_local timestamp not null,
  refunded_date_local date not null,
  order_placed_at_local timestamp not null,
  order_placed_date_local date not null
);

create index fct_orders_placed_date_local_idx on core.fct_orders (placed_date_local);
create index fct_orders_region_idx on core.fct_orders (region);
create index fct_order_items_menu_item_id_idx on core.fct_order_items (menu_item_id);
create index fct_refunds_order_id_idx on core.fct_refunds (order_id);
create index fct_refunds_refunded_date_local_idx on core.fct_refunds (refunded_date_local);
