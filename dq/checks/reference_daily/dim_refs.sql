select 'orphan_restaurant_zone' as rule_id, r.restaurant_id::text as key
from core.dim_restaurant as r
where not exists (select 1 from core.dim_zone as z where z.zone_id = r.zone_id)

union all

select 'orphan_menu_item_restaurant' as rule_id, m.menu_item_id::text as key
from core.dim_menu_item as m
where not exists (select 1 from core.dim_restaurant as r where r.restaurant_id = m.restaurant_id)

union all

select 'orphan_customer_zone' as rule_id, c.customer_id::text as key
from core.dim_customer as c
where not exists (select 1 from core.dim_zone as z where z.zone_id = c.home_zone_id)

union all

select 'orphan_courier_zone' as rule_id, c.courier_id::text as key
from core.dim_courier as c
where not exists (select 1 from core.dim_zone as z where z.zone_id = c.home_zone_id)
