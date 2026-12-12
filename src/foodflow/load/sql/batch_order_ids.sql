create temp table batch_order_ids (order_id uuid primary key) on commit drop;
insert into batch_order_ids (order_id) select distinct order_id from in_orders;
