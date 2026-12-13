select 'fct_orders' as tbl, 'before_minus_after' as side, count(*) from (select * from m31_evidence.fct_orders except all select * from core.fct_orders) d
union all
select 'fct_orders', 'after_minus_before', count(*) from (select * from core.fct_orders except all select * from m31_evidence.fct_orders) d
union all
select 'fct_order_items', 'before_minus_after', count(*) from (select * from m31_evidence.fct_order_items except all select * from core.fct_order_items) d
union all
select 'fct_order_items', 'after_minus_before', count(*) from (select * from core.fct_order_items except all select * from m31_evidence.fct_order_items) d
union all
select 'fct_refunds', 'before_minus_after', count(*) from (select * from m31_evidence.fct_refunds except all select * from core.fct_refunds) d
union all
select 'fct_refunds', 'after_minus_before', count(*) from (select * from core.fct_refunds except all select * from m31_evidence.fct_refunds) d;
