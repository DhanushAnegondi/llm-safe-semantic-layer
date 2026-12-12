select 'null_placed_at_stale' as rule_id, o.order_id::text as key
from core.fct_orders as o
where o.placed_at is null
  and o.last_arrival_hour + interval '2 hours' <= %(interval_end)s::timestamptz
