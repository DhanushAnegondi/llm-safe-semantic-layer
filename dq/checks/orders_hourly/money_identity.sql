select 'money_identity' as rule_id, o.order_id::text as key
from core.fct_orders as o
where o.last_arrival_hour = %(interval_start)s::timestamptz
  and o.placed_at is not null
  and coalesce(
        o.total_cents <> o.subtotal_cents + o.delivery_fee_cents + o.service_fee_cents
                         + o.small_order_fee_cents - o.discount_cents + o.tip_cents,
        true
      )
