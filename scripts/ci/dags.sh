#!/usr/bin/env bash
# Build the airflow image and run tests/unit/test_dags.py inside it; fail on any skip or zero passes.
set -euo pipefail
IMAGE=ai02/airflow:3.4.1
LIB=$(mktemp -d)
docker build -f docker/airflow.Dockerfile -t "$IMAGE" .
run() {
  docker run --rm --user "$(id -u):0" -e HOME=/tmp -e AIRFLOW_HOME=/tmp/af -e AIRFLOW__CORE__LOAD_EXAMPLES=false \
    -e PYTHONPATH=/probe/pylib -e PYTHONDONTWRITEBYTECODE=1 --entrypoint "" -v "$LIB:/probe" -v "$PWD:/work:ro" \
    -w /work "$IMAGE" "$@"
}
run python -m pip install -q --no-cache-dir --target /probe/pylib pytest
log=$(mktemp)
status=0
run python -m pytest tests/unit/test_dags.py -q -rs -p no:cacheprovider 2>&1 | tee "$log" || status=${PIPESTATUS[0]}
[ "$status" -eq 0 ] || exit "$status"
if grep -Eq '(^|[ ,])[0-9]+ skipped' "$log" || ! grep -Eq '[1-9][0-9]* passed' "$log"; then
  echo "FAIL: test_dags.py skipped tests or passed none" >&2
  exit 1
fi
