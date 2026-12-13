set local role loader;

alter table ops.batch_log add constraint batch_log_status check (status in ('running', 'success', 'failed'));
