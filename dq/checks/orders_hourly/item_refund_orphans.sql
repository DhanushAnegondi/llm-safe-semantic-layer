select 'item_orphan' as rule_id, i.order_id::text || '/' || i.line_no::text as key
from core.fct_order_items as i
left join core.fct_orders as o on o.order_id = i.order_id
where o.order_id is null

union all

select 'refund_orphan' as rule_id, r.refund_id::text as key
from core.fct_refunds as r
left join core.fct_orders as o on o.order_id = r.order_id
where o.order_id is null
