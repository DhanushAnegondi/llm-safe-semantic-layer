select 'delivered_after_placed' as rule_id, o.order_id::text as key
from core.fct_orders as o
where o.last_arrival_hour = %(interval_start)s::timestamptz
  and o.placed_at is not null
  and o.delivered_at is not null
  and o.delivered_at <= o.placed_at
