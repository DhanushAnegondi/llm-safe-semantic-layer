with delivered as (
  select delivery_fee_cents
  from core.fct_orders
  where status in ('delivered', 'refunded')
    and placed_at_local >= %(start)s
    and placed_at_local < %(end)s
)
select sum(delivery_fee_cents) from delivered
