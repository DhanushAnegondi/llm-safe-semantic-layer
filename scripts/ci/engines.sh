#!/usr/bin/env bash
# up | test | down: Spark Connect 4.3.0 and RabbitMQ 4.3 as docker containers, then the engine-bound integration tests.
# Needs PG_TEST_DSN (a throwaway postgres:17 superuser DSN). Container and port names are the ones the test files use.
set -euo pipefail
STAGING=${CI_STAGING:-${RUNNER_TEMP:-/tmp}/m15-staging}
RMQ_PORT=${CI_RMQ_PORT:-55611}
FIXTURES=$PWD/tests/fixtures
wait_healthy() {
  for _ in $(seq 60); do
    [ "$(docker inspect -f '{{.State.Health.Status}}' "$1")" = healthy ] && return 0
    sleep 3
  done
  docker logs "$1" | tail -30
  echo "FAIL: $1 not healthy" >&2
  return 1
}
case "$1" in
up)
  mkdir -p "$STAGING"
  chmod 777 "$STAGING"
  docker run -d --name m14-rmq -p 127.0.0.1:$RMQ_PORT:5672 \
    -e RABBITMQ_SERVER_ADDITIONAL_ERL_ARGS="-rabbit loopback_users none" \
    --health-cmd "rabbitmq-diagnostics -q ping" --health-interval 5s rabbitmq:4.3
  # Spark reads the landing fixtures and writes staging at the same absolute paths the test process uses.
  docker run -d --name m23-spark -p 127.0.0.1:15002:15002 --user 185:0 -e SPARK_NO_DAEMONIZE=1 -e HOME=/tmp \
    -v "$FIXTURES:$FIXTURES:ro" -v "$STAGING:$STAGING" \
    --health-cmd "bash -c '</dev/tcp/127.0.0.1/15002'" --health-interval 5s apache/spark:4.3.0 \
    /opt/spark/sbin/start-connect-server.sh --master 'local[2]' --driver-memory 768m \
    --conf spark.ui.enabled=false --conf spark.jars.ivy=/tmp/ivy
  wait_healthy m14-rmq
  wait_healthy m23-spark
  ;;
test)
  AMQP_TEST_URL=amqp://guest:guest@127.0.0.1:$RMQ_PORT/%2F RABBIT_TEST_URL=amqp://guest:guest@127.0.0.1:$RMQ_PORT/%2F \
  SPARK_REMOTE=sc://127.0.0.1:15002 M15_STAGING=$STAGING uv run pytest -p no:cacheprovider -q \
    tests/integration/test_fold.py tests/integration/test_merge.py tests/integration/test_orders_hourly_rerun.py \
    tests/integration/test_obskit_pg.py tests/integration/test_rabbit_publish.py tests/integration/test_rabbit_restart.py \
    tests/integration/test_collector_live.py tests/integration/test_collector_crash.py \
    tests/property/test_merge_order_independent.py
  ;;
down)
  docker rm -f m14-rmq m23-spark
  ;;
esac
