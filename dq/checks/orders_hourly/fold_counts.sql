with manifest as (
    select
        to_char(interval_start at time zone 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"') as label,
        coalesce((rows_in ->> 'landed_lines')::int, 0) as landed_lines,
        coalesce((rows_in ->> 'parsed')::int, 0) as parsed,
        coalesce((rows_in ->> 'parse_failed')::int, 0) as parse_failed,
        coalesce((rows_in ->> 'payload_conflicts')::int, 0) as payload_conflicts,
        coalesce((rows_in ->> 'seq_conflicts')::int, 0) as seq_conflicts
    from ops.batch_log
    where pipeline = 'orders_hourly' and interval_start = %(interval_start)s::timestamptz
)

select 'landed_unreconciled' as rule_id, label as key from manifest where landed_lines <> parsed + parse_failed
union all
select 'parse_failures' as rule_id, label as key from manifest where parse_failed > 0
union all
select 'payload_conflicts' as rule_id, label as key from manifest where payload_conflicts > 0
union all
select 'seq_conflicts' as rule_id, label as key from manifest where seq_conflicts > 0
