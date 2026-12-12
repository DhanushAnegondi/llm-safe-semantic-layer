select
  (select count(*) from in_orders i where not exists (select 1 from dim_zone z where z.zone_id = i.delivery_zone_id)),
  (select count(*) from in_items i where not exists (select 1 from dim_zone z where z.zone_id = i.delivery_zone_id)),
  (select count(*) from in_refunds i where not exists (select 1 from dim_zone z where z.zone_id = i.delivery_zone_id))
