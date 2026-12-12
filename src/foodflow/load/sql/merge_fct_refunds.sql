insert into fct_refunds (
  refund_id, order_id, region, delivery_zone_id, menu_item_id, reason, amount_cents, refunded_at,
  refunded_at_local, refunded_date_local, order_placed_at_local, order_placed_date_local
)
select
  r.refund_id, r.order_id, z.region, r.delivery_zone_id, r.menu_item_id, r.reason, r.amount_cents, r.refunded_at,
  r.refunded_at at time zone 'America/Los_Angeles',
  (r.refunded_at at time zone 'America/Los_Angeles')::date,
  r.order_placed_at at time zone 'America/Los_Angeles',
  (r.order_placed_at at time zone 'America/Los_Angeles')::date
from in_refunds r
join dim_zone z on z.zone_id = r.delivery_zone_id
on conflict (refund_id) do nothing
