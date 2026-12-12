update ops.batch_log set status = 'success', rows_changed = %(changed)s, finished_at = %(now)s
where pipeline = %(pipeline)s and interval_start = %(start)s
