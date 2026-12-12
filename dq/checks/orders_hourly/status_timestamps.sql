with batch as (
    select
        order_id,
        status,
        delivered_at is not null as has_delivered,
        cancelled_at is not null as has_cancelled,
        rejected_at is not null as has_rejected,
        case status
            when 'placed' then placed_at is not null
            when 'accepted' then accepted_at is not null
            when 'courier_assigned' then courier_assigned_at is not null
            when 'picked_up' then picked_up_at is not null
            when 'delivered' then delivered_at is not null
            when 'refunded' then delivered_at is not null
            when 'cancelled' then cancelled_at is not null
            when 'rejected' then rejected_at is not null
        end as has_own_timestamp
    from core.fct_orders
    where last_arrival_hour = %(interval_start)s::timestamptz
)

select 'status_timestamps' as rule_id, order_id::text as key
from batch
where coalesce(not has_own_timestamp, true)
   or (has_delivered and status not in ('delivered', 'refunded'))
   or (has_cancelled and status <> 'cancelled')
   or (has_rejected and status <> 'rejected')
