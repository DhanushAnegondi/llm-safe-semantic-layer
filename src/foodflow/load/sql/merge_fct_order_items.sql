insert into fct_order_items (
  order_id, line_no, menu_item_id, restaurant_id, region, quantity, unit_price_cents, line_total_cents,
  placed_at_local, placed_date_local
)
select
  i.order_id, i.line_no, i.menu_item_id, i.restaurant_id, z.region, i.quantity, i.unit_price_cents,
  i.quantity * i.unit_price_cents,
  i.placed_at at time zone 'America/Los_Angeles',
  (i.placed_at at time zone 'America/Los_Angeles')::date
from in_items i
join dim_zone z on z.zone_id = i.delivery_zone_id
on conflict (order_id, line_no) do nothing
