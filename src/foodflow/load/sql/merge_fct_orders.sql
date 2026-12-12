with merged as (
  select
    i.order_id,
    coalesce(t.customer_id, i.customer_id) as customer_id,
    coalesce(t.restaurant_id, i.restaurant_id) as restaurant_id,
    coalesce(t.courier_id, i.courier_id) as courier_id,
    coalesce(t.delivery_zone_id, i.delivery_zone_id) as delivery_zone_id,
    case when t.order_id is null or i.last_seq > t.last_seq then i.status else t.status end as status,
    coalesce(t.placed_at, i.placed_at) as placed_at,
    coalesce(t.accepted_at, i.accepted_at) as accepted_at,
    coalesce(t.courier_assigned_at, i.courier_assigned_at) as courier_assigned_at,
    coalesce(t.picked_up_at, i.picked_up_at) as picked_up_at,
    coalesce(t.delivered_at, i.delivered_at) as delivered_at,
    coalesce(t.cancelled_at, i.cancelled_at) as cancelled_at,
    coalesce(t.rejected_at, i.rejected_at) as rejected_at,
    coalesce(t.cancel_reason, i.cancel_reason) as cancel_reason,
    coalesce(t.distance_m, i.distance_m) as distance_m,
    coalesce(t.subtotal_cents, i.subtotal_cents) as subtotal_cents,
    coalesce(t.delivery_fee_cents, i.delivery_fee_cents) as delivery_fee_cents,
    coalesce(t.service_fee_cents, i.service_fee_cents) as service_fee_cents,
    coalesce(t.small_order_fee_cents, i.small_order_fee_cents) as small_order_fee_cents,
    coalesce(t.discount_cents, i.discount_cents) as discount_cents,
    coalesce(t.tip_cents, i.tip_cents) as tip_cents,
    coalesce(t.total_cents, i.total_cents) as total_cents,
    coalesce(t.promo_code, i.promo_code) as promo_code,
    coalesce(t.item_count, i.item_count) as item_count,
    greatest(t.last_seq, i.last_seq) as last_seq,
    greatest(t.last_arrival_hour, i.last_arrival_hour) as last_arrival_hour
  from in_orders i
  left join fct_orders t on t.order_id = i.order_id
)
insert into fct_orders as t (
  order_id, customer_id, restaurant_id, courier_id, delivery_zone_id, region, status, placed_at, placed_at_local,
  placed_date_local, placed_hour_utc, accepted_at, courier_assigned_at, picked_up_at, delivered_at, cancelled_at,
  rejected_at, cancel_reason, distance_m, subtotal_cents, delivery_fee_cents, service_fee_cents,
  small_order_fee_cents, discount_cents, tip_cents, total_cents, promo_code, item_count, delivery_minutes,
  last_seq, last_arrival_hour
)
select
  m.order_id, m.customer_id, m.restaurant_id, m.courier_id, m.delivery_zone_id, z.region, m.status, m.placed_at,
  m.placed_at at time zone 'America/Los_Angeles',
  (m.placed_at at time zone 'America/Los_Angeles')::date,
  date_trunc('hour', m.placed_at, 'UTC'),
  m.accepted_at, m.courier_assigned_at, m.picked_up_at, m.delivered_at, m.cancelled_at, m.rejected_at,
  m.cancel_reason, m.distance_m, m.subtotal_cents, m.delivery_fee_cents, m.service_fee_cents,
  m.small_order_fee_cents, m.discount_cents, m.tip_cents, m.total_cents, m.promo_code, m.item_count,
  round(extract(epoch from m.delivered_at - m.placed_at) / 60, 2),
  m.last_seq, m.last_arrival_hour
from merged m
join dim_zone z on z.zone_id = m.delivery_zone_id
on conflict (order_id) do update set
  customer_id = excluded.customer_id, restaurant_id = excluded.restaurant_id, courier_id = excluded.courier_id,
  status = excluded.status, placed_at = excluded.placed_at, placed_at_local = excluded.placed_at_local,
  placed_date_local = excluded.placed_date_local, placed_hour_utc = excluded.placed_hour_utc,
  accepted_at = excluded.accepted_at, courier_assigned_at = excluded.courier_assigned_at,
  picked_up_at = excluded.picked_up_at, delivered_at = excluded.delivered_at,
  cancelled_at = excluded.cancelled_at, rejected_at = excluded.rejected_at, cancel_reason = excluded.cancel_reason,
  distance_m = excluded.distance_m, subtotal_cents = excluded.subtotal_cents,
  delivery_fee_cents = excluded.delivery_fee_cents, service_fee_cents = excluded.service_fee_cents,
  small_order_fee_cents = excluded.small_order_fee_cents, discount_cents = excluded.discount_cents,
  tip_cents = excluded.tip_cents, total_cents = excluded.total_cents, promo_code = excluded.promo_code,
  item_count = excluded.item_count, delivery_minutes = excluded.delivery_minutes, last_seq = excluded.last_seq,
  last_arrival_hour = excluded.last_arrival_hour
where row(t.*) is distinct from row(excluded.*)
