select 'delivered_after_placed' as rule_id, o.order_id::text as key
from core.fct_orders as o
inner join batch_order_ids as k on k.order_id = o.order_id
where o.placed_at is not null
  and o.delivered_at is not null
  and o.delivered_at <= o.placed_at
