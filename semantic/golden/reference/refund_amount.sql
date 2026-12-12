with refunded as (
  select amount_cents
  from core.fct_refunds
  where refunded_at_local >= %(start)s
    and refunded_at_local < %(end)s
)
select sum(amount_cents) from refunded
