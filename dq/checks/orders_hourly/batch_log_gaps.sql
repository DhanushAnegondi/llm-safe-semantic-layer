with first_ok as (
    select min(interval_start) as first_hour
    from ops.batch_log
    where pipeline = 'orders_hourly' and status = 'success'
),

expected as (
    select generate_series(f.first_hour, %(interval_start)s::timestamptz - interval '1 hour', interval '1 hour') as hour_utc
    from first_ok as f
)

select
    'batch_log_gap' as rule_id,
    to_char(e.hour_utc at time zone 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"') as key
from expected as e
left join ops.batch_log as l
    on l.pipeline = 'orders_hourly' and l.interval_start = e.hour_utc and l.status = 'success'
where l.interval_start is null
