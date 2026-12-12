#!/usr/bin/env bash
# Run tests/unit and fail on any skip except tests/unit/test_dags.py (it needs airflow; the dags job runs it).
set -euo pipefail
log=$(mktemp)
status=0
uv run pytest tests/unit -q -rs -p no:cacheprovider 2>&1 | tee "$log" || status=${PIPESTATUS[0]}
[ "$status" -eq 0 ] || exit "$status"
if grep '^SKIPPED' "$log" | grep -v 'tests/unit/test_dags.py'; then
  echo "FAIL: tests/unit skipped something other than test_dags.py" >&2
  exit 1
fi
