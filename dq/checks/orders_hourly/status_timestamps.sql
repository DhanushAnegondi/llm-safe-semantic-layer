with batch as (
    select
        o.order_id,
        o.status,
        o.delivered_at is not null as has_delivered,
        o.cancelled_at is not null as has_cancelled,
        o.rejected_at is not null as has_rejected,
        case o.status
            when 'placed' then o.placed_at is not null
            when 'accepted' then o.accepted_at is not null
            when 'courier_assigned' then o.courier_assigned_at is not null
            when 'picked_up' then o.picked_up_at is not null
            when 'delivered' then o.delivered_at is not null
            when 'refunded' then o.delivered_at is not null
            when 'cancelled' then o.cancelled_at is not null
            when 'rejected' then o.rejected_at is not null
        end as has_own_timestamp
    from core.fct_orders as o
    inner join batch_order_ids as k on k.order_id = o.order_id
)

select 'status_timestamps' as rule_id, order_id::text as key
from batch
where coalesce(not has_own_timestamp, true)
   or (has_delivered and status not in ('delivered', 'refunded'))
   or (has_cancelled and status <> 'cancelled')
   or (has_rejected and status <> 'rejected')
