#!/usr/bin/env bash
# Four questions through the real `semlayer` CLI on the live warehouse (stack up, warehouse loaded).
# Run from the repo root: uv run --env-file .env bash scripts/demo.sh
# Four Claude calls (claude-haiku-5-5), well under $0.01. Prints no key or DSN.
set -uo pipefail
export WH_RUNNER_DSN="$WH_RUNNER_DSN_HOST" SEMANTIC_DIR=semantic

run() {
  echo
  echo "== $1"
  shift
  echo "\$ semlayer $(printf '%q ' "$@")"
  semlayer "$@"
  echo "exit $?"
}

q="How many orders did we get in November 2026?"
echo "rev $(git rev-parse --short HEAD), $(date -u +%FT%TZ), selector $SELECTOR_MODEL"
run "0. the certified catalog" check
run "1. a normal question, as admin: the answer carries metric_versions, sql_sha256 and data_as_of" ask "$q" --role admin
run "2. the same question as analyst_northeast: same SQL hash, row-level security keeps one region" \
  ask "$q" --role analyst_northeast
run "3. a metric nobody certified: the selector has no name to emit, so it asks back (exit 3)" \
  ask "What was our adjusted gross margin in November 2026?" --role admin
run "4a. a fan-out request through Claude: delivery fees (order grain) by menu item category (item grain)" \
  ask "Show delivery fees by menu item category for November 2026" --role admin
echo
echo "== 4b. the same fan-out as a hand-written spec, straight to the validator (no LLM)"
spec='{"metrics": ["delivery_fees"], "group_by": ["menu_item__category"]}'
echo "\$ semlayer compile '$spec'"
# The validator raises; keep only the error line, not the traceback with local paths.
semlayer compile "$spec" 2>&1 | tail -n 1
echo "exit ${PIPESTATUS[0]}"
