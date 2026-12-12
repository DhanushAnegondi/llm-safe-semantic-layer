with delivered as (
  select subtotal_cents
  from core.fct_orders
  where status in ('delivered', 'refunded')
    and placed_at_local >= %(start)s
    and placed_at_local < %(end)s
)
select sum(subtotal_cents)::numeric / count(*) from delivered
