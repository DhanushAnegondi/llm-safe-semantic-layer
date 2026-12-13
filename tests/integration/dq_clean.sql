insert into core.dim_zone (zone_id, neighborhood, region) values (1, 'Mission', 'southeast');
insert into core.dim_restaurant (restaurant_id, name, cuisine, zone_id, lat, lon, price_tier, is_active)
  values (10, 'Pad Thai House', 'thai', 1, 37.76, -122.42, 2, true);
insert into core.dim_menu_item (menu_item_id, restaurant_id, meal_id, name, category, area, price_cents, is_active)
  values ('00000000-0000-0000-0000-0000000000d1', 10, 1, 'Pad Thai', 'noodles', 'thai', 1000, true);
insert into core.dim_customer (customer_id, home_zone_id, segment, signup_date)
  values ('00000000-0000-0000-0000-0000000000c1', 1, 'new', '2026-01-01');
insert into core.dim_courier (courier_id, vehicle, home_zone_id, onboard_date)
  values ('00000000-0000-0000-0000-0000000000b1', 'bike', 1, '2026-01-01');
insert into core.dim_date (date_key, day_of_week, day_name, is_weekend, week_start, month_start, year)
  values ('2026-12-12', 6, 'Saturday', true, '2026-12-07', '2026-12-01', 2026)
  on conflict (date_key) do nothing;
insert into core.fct_orders (order_id, customer_id, restaurant_id, courier_id, delivery_zone_id, region, status,
  placed_at, placed_at_local, placed_date_local, placed_hour_utc, accepted_at, courier_assigned_at, picked_up_at,
  delivered_at, distance_m, subtotal_cents, delivery_fee_cents, service_fee_cents, small_order_fee_cents,
  discount_cents, tip_cents, total_cents, item_count, last_seq, last_arrival_hour)
  values ('00000000-0000-0000-0000-0000000000a1', '00000000-0000-0000-0000-0000000000c1', 10, '00000000-0000-0000-0000-0000000000b1', 1,
  'southeast', 'delivered', '2026-12-12 18:10+00', '2026-12-12 10:10', '2026-12-12', '2026-12-12 18:00+00',
  '2026-12-12 18:11+00', '2026-12-12 18:12+00', '2026-12-12 18:20+00', '2026-12-12 18:40+00', 1000,
  2000, 300, 100, 0, 200, 150, 2350, 2, 5, '2026-12-12 18:00+00');
insert into core.fct_orders (order_id, customer_id, restaurant_id, delivery_zone_id, region, status, placed_at,
  placed_at_local, placed_date_local, placed_hour_utc, cancelled_at, distance_m, subtotal_cents, delivery_fee_cents,
  service_fee_cents, small_order_fee_cents, discount_cents, tip_cents, total_cents, item_count, last_seq,
  last_arrival_hour)
  values ('00000000-0000-0000-0000-0000000000a2', '00000000-0000-0000-0000-0000000000c1', 10, 1, 'southeast', 'cancelled', '2026-12-12 18:15+00',
  '2026-12-12 10:15', '2026-12-12', '2026-12-12 18:00+00', '2026-12-12 18:20+00', 800, 1000, 300, 100, 0, 0, 0,
  1400, 1, 3, '2026-12-12 18:00+00');
insert into core.fct_order_items (order_id, line_no, menu_item_id, restaurant_id, region, quantity,
  unit_price_cents, line_total_cents, placed_at_local, placed_date_local)
  values ('00000000-0000-0000-0000-0000000000a1', 1, '00000000-0000-0000-0000-0000000000d1', 10, 'southeast', 2, 1000, 2000,
  '2026-12-12 10:10', '2026-12-12');
insert into core.fct_refunds (refund_id, order_id, region, delivery_zone_id, reason, amount_cents, refunded_at,
  refunded_at_local, refunded_date_local, order_placed_at_local, order_placed_date_local)
  values ('00000000-0000-0000-0000-0000000000e1', '00000000-0000-0000-0000-0000000000a1', 'southeast', 1, 'late', 500, '2026-12-12 18:50+00', '2026-12-12 10:50', '2026-12-12',
  '2026-12-12 10:10', '2026-12-12');
insert into core.fct_weather_hourly (hour_utc, hour_local, is_rainy, source, source_rank, as_of_hour)
  select h, h at time zone 'America/Los_Angeles', false, 'archive', 2, h
  from generate_series('2026-12-10 19:00+00'::timestamptz, '2026-12-12 18:00+00', interval '1 hour') as h;
insert into ops.batch_log (pipeline, interval_start, interval_end, attempt, status, rows_in, rows_changed, started_at)
  select 'orders_hourly', h, h + interval '1 hour', 1, 'success', '{}', '{}', h
  from generate_series('2026-12-12 15:00+00'::timestamptz, '2026-12-12 17:00+00', interval '1 hour') as h;
insert into ops.batch_log (pipeline, interval_start, interval_end, attempt, status, rows_in, rows_changed, started_at)
  values ('orders_hourly', '2026-12-12 18:00+00', '2026-12-12 19:00+00', 1, 'running',
  '{"landed_lines": 10, "parsed": 10, "parse_failed": 0, "payload_conflicts": 0, "seq_conflicts": 0}', '{}',
  '2026-12-12 19:00+00');
set constraints all immediate;
set constraints all deferred;
create temp table batch_order_ids (order_id uuid primary key) on commit drop;
insert into batch_order_ids (order_id) values ('00000000-0000-0000-0000-0000000000a1'), ('00000000-0000-0000-0000-0000000000a2');
