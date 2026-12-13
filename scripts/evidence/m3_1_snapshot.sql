select 'core.dim_zone' as tbl, count(*) as n, md5(string_agg(t::text, '|' order by t::text)) from core.dim_zone t
union all
select 'core.dim_restaurant', count(*), md5(string_agg(t::text, '|' order by t::text)) from core.dim_restaurant t
union all
select 'core.dim_menu_item', count(*), md5(string_agg(t::text, '|' order by t::text)) from core.dim_menu_item t
union all
select 'core.dim_customer', count(*), md5(string_agg(t::text, '|' order by t::text)) from core.dim_customer t
union all
select 'core.dim_courier', count(*), md5(string_agg(t::text, '|' order by t::text)) from core.dim_courier t
union all
select 'core.dim_date', count(*), md5(string_agg(t::text, '|' order by t::text)) from core.dim_date t
union all
select 'core.fct_weather_hourly', count(*), md5(string_agg(t::text, '|' order by t::text)) from core.fct_weather_hourly t
union all
select 'core.fct_orders', count(*), md5(string_agg(t::text, '|' order by t::text)) from core.fct_orders t
union all
select 'core.fct_order_items', count(*), md5(string_agg(t::text, '|' order by t::text)) from core.fct_order_items t
union all
select 'core.fct_refunds', count(*), md5(string_agg(t::text, '|' order by t::text)) from core.fct_refunds t;
