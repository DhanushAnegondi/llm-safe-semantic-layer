insert into ops.batch_log (pipeline, interval_start, interval_end, attempt, status, rows_in, rows_changed, started_at)
values (%(pipeline)s, %(start)s, %(end)s, 1, 'running', %(rows_in)s, '{}'::jsonb, %(now)s)
on conflict (pipeline, interval_start) do update set
  interval_end = excluded.interval_end, attempt = ops.batch_log.attempt + 1, status = 'running',
  rows_in = excluded.rows_in, rows_changed = '{}'::jsonb, started_at = excluded.started_at, finished_at = null
