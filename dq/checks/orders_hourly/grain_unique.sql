with batch as (
    select order_id
    from core.fct_orders
    where last_arrival_hour = %(interval_start)s::timestamptz
)

select 'grain_orders' as rule_id, o.order_id::text as key
from core.fct_orders as o
where o.order_id in (select order_id from batch)
group by o.order_id
having count(*) > 1

union all

select 'grain_items' as rule_id, i.order_id::text || '/' || i.line_no::text as key
from core.fct_order_items as i
where i.order_id in (select order_id from batch)
group by i.order_id, i.line_no
having count(*) > 1

union all

select 'grain_refunds' as rule_id, r.refund_id::text as key
from core.fct_refunds as r
where r.order_id in (select order_id from batch)
group by r.refund_id
having count(*) > 1
