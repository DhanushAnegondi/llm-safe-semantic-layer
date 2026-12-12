with placed as (
  select order_id
  from core.fct_orders
  where placed_at_local >= %(start)s
    and placed_at_local < %(end)s
)
select count(*) from placed
