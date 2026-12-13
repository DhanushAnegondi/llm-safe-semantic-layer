with lines as (
  select line_total_cents
  from core.fct_order_items
  where placed_at_local >= %(start)s
    and placed_at_local < %(end)s
)
select sum(line_total_cents) from lines
