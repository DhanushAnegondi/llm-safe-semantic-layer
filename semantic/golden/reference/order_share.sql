with window_orders as (
  select status
  from core.fct_orders
  where placed_at_local >= %(start)s
    and placed_at_local < %(end)s
)
select count(*) filter (where status in ('delivered', 'refunded'))::numeric / count(*) from window_orders
