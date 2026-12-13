#!/usr/bin/env bash
set -euo pipefail
psql() { docker compose exec -T postgres psql -U postgres -d warehouse "$@"; }
task() { docker compose exec -T airflow-scheduler python - "$@" < scripts/evidence/m3_1b_obskit_task.py 2>&1 | grep -E "obskit|task done"; }
check() { docker compose exec -T airflow-scheduler python -c "
import os, sys, psycopg
from datetime import UTC, datetime, timedelta
from obskit import volume
h = datetime.fromisoformat(sys.argv[1])
with psycopg.connect(os.environ['WH_LOADER_DSN']) as c:
    r = volume(c, 'core.fct_orders', 'last_arrival_hour', h, h + timedelta(hours=1), 1)
print(r.status, r.observed, r.details)
" "$1"; }
echo "rows per arrival hour vs per placed hour (hour 01 loaded, hour 05 empty)"
psql -c "select (select count(*) from core.fct_orders where last_arrival_hour = '2026-12-13 01:00+00') as arrival_01, (select count(*) from core.fct_orders where placed_hour_utc = '2026-12-13 01:00+00') as placed_01, (select count(*) from core.fct_orders where last_arrival_hour = '2026-12-13 05:00+00') as arrival_05"
echo "ok: loaded hour 01"
check 2026-12-13T01:00:00+00:00
task orders_hourly 2026-12-13T01:00:00+00:00
psql -c "select source, check_name, severity, dedup_key from ops.alert where source = 'orders_hourly' and check_name = 'volume' order by alert_id"
echo "fail: hour 05 has no data"
check 2026-12-13T05:00:00+00:00
task orders_hourly 2026-12-13T05:00:00+00:00
psql -c "select alert_id, source, check_name, severity, message, details from ops.alert where source = 'orders_hourly' and dedup_key like '%2026-12-13T05:00:00%' order by alert_id"
