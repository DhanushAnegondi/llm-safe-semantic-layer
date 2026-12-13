with last_two_days as (
  select subtotal_cents
  from core.fct_orders
  where status in ('delivered', 'refunded')
    and placed_at_local >= %(end)s::date - 2
    and placed_at_local < %(end)s
)
select sum(subtotal_cents) from last_two_days
