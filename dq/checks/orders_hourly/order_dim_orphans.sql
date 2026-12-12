with batch as (
    select o.order_id, o.customer_id, o.restaurant_id, o.courier_id, o.delivery_zone_id
    from core.fct_orders as o
    inner join batch_order_ids as k on k.order_id = o.order_id
)

select 'orphan_customer' as rule_id, b.order_id::text as key
from batch as b
where b.customer_id is not null
  and not exists (select 1 from core.dim_customer as d where d.customer_id = b.customer_id)

union all

select 'orphan_restaurant' as rule_id, b.order_id::text as key
from batch as b
where b.restaurant_id is not null
  and not exists (select 1 from core.dim_restaurant as d where d.restaurant_id = b.restaurant_id)

union all

select 'orphan_courier' as rule_id, b.order_id::text as key
from batch as b
where b.courier_id is not null
  and not exists (select 1 from core.dim_courier as d where d.courier_id = b.courier_id)

union all

select 'orphan_zone' as rule_id, b.order_id::text as key
from batch as b
where not exists (select 1 from core.dim_zone as d where d.zone_id = b.delivery_zone_id)

union all

select 'orphan_menu_item' as rule_id, i.order_id::text || '/' || i.line_no::text as key
from core.fct_order_items as i
where i.order_id in (select order_id from batch)
  and not exists (select 1 from core.dim_menu_item as d where d.menu_item_id = i.menu_item_id)
