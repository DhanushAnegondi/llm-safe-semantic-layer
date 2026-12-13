#!/usr/bin/env bash
# Metric golden gate plus property tests. Fails loudly when M2.1's directories are not in the tree.
set -euo pipefail
for d in tests/golden tests/property; do
  [ -d "$d" ] || { echo "FAIL: $d is missing; merge M2.1 before this gate can run" >&2; exit 1; }
done
GOLDEN_CATALOG_DIR=${GOLDEN_CATALOG_DIR:-tests/unit/fixtures/semantic} \
  uv run pytest -p no:cacheprovider -q -ra tests/golden tests/property \
  --ignore=tests/property/test_merge_order_independent.py
