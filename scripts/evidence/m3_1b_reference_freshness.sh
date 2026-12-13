#!/usr/bin/env bash
set -euo pipefail
psql() { docker compose exec -T postgres psql -U postgres -d warehouse "$@"; }
echo "landed snapshots"
docker compose exec -T airflow-scheduler sh -c 'ls "$LANDING_DIR"/reference/*/'
echo "alerts before"
psql -c "select count(*) as reference_daily_alerts from ops.alert where source = 'reference_daily'"
echo "airflow dags test with data.sf.gov unreachable (proxy on this process only)"
docker compose exec -T -e HTTPS_PROXY=http://10.255.255.1:9 -e NO_PROXY=maps.mail.ru,www.themealdb.com \
  airflow-scheduler airflow dags test reference_daily 2026-12-13T08:30:00+00:00 2>&1 \
  | grep -E "SourceDown|obskit|state=|Task instance|DagRun .* (failed|success)" || true
echo "alerts after"
psql -c "select alert_id, source, check_name, severity, message, details from ops.alert where source = 'reference_daily' order by alert_id"
