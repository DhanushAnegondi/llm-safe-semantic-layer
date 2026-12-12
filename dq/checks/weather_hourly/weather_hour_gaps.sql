with expected as (
    select generate_series(
        date_trunc('hour', %(interval_end)s::timestamptz, 'UTC') - interval '48 hours',
        date_trunc('hour', %(interval_end)s::timestamptz, 'UTC') - interval '1 hour',
        interval '1 hour'
    ) as hour_utc
)

select
    'weather_hour_gap' as rule_id,
    to_char(e.hour_utc at time zone 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"') as key
from expected as e
left join core.fct_weather_hourly as w on w.hour_utc = e.hour_utc
where w.hour_utc is null
