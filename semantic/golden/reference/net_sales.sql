with sales as (
  select sum(subtotal_cents) as cents
  from core.fct_orders
  where status in ('delivered', 'refunded')
    and placed_at_local >= %(start)s
    and placed_at_local < %(end)s
),
refunded as (
  select sum(amount_cents) as cents
  from core.fct_refunds
  where refunded_at_local >= %(start)s
    and refunded_at_local < %(end)s
)
select sales.cents - refunded.cents from sales cross join refunded
