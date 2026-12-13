set -u
cd "$(dirname "$0")/../.."
date -u +%T
docker compose --profile app run --rm --no-deps -T simulator python -m foodflow.simulator history --days 30 > logs/m3.1/row6-sim.log 2>&1 &
sim=$!
sleep 8
date -u +%T
docker kill -s KILL ai02-collector-1
docker compose exec -T rabbitmq rabbitmqctl list_queues -q name messages_ready messages_unacknowledged consumers
sleep 3
docker compose --profile app up -d --wait --no-deps collector
date -u +%T
wait $sim
echo "sim exit=$?"
grep "history published" logs/m3.1/row6-sim.log
date -u +%T
