with lines as (
  select quantity
  from core.fct_order_items
  where placed_at_local >= %(start)s
    and placed_at_local < %(end)s
)
select sum(quantity) from lines
