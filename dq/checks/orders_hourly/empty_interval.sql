with hour as (
    select to_char(%(interval_start)s::timestamptz at time zone 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"') as label
),

manifest as (
    select
        coalesce((rows_in ->> 'landed_lines')::int, 0) as landed_lines,
        coalesce((rows_in ->> 'parsed')::int, 0) as parsed
    from ops.batch_log
    where pipeline = 'orders_hourly' and interval_start = %(interval_start)s::timestamptz
),

merged as (
    select count(*) as orders
    from core.fct_orders
    where last_arrival_hour = %(interval_start)s::timestamptz
)

select 'no_manifest' as rule_id, h.label as key
from hour as h
where not exists (select 1 from manifest)

union all

select 'empty_interval' as rule_id, h.label as key
from hour as h
cross join manifest as m
cross join merged as g
where m.landed_lines > 0 and (m.parsed = 0 or g.orders = 0)
