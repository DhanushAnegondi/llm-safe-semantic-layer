# CI

Workflow: `.github/workflows/ci.yml`, on every pull request and on pushes to `main`. No secrets, no Claude or NVIDIA
calls (the live eval stays local). Actions are pinned by commit SHA, `permissions: contents: read`, a new push cancels
the older run. Make `ci-gate` the one required status check: it fails if any job failed, was skipped or was cancelled.

| Job | Proves | Run locally |
|---|---|---|
| `lint-unit` | `ruff check .` is clean; `tests/unit` passes and skips nothing except `test_dags.py` | `uv run ruff check . && scripts/ci/unit-skips.sh` |
| `dags` | The DAG tests pass inside the Airflow 3.4.1 image with 0 skipped (the uv env has no airflow) | `scripts/ci/dags.sh` |
| `integration-pg` | `tests/integration` against `postgres:17.12` (migrations, RLS, compiler, DQ, obskit), minus the engine files | `PG_TEST_DSN=<superuser dsn> uv run pytest tests/integration --ignore=...` (ignore list in the YAML) |
| `integration-engines` | Spark Connect 4.3.0 fold, merge, hourly rerun, plus RabbitMQ 4.3 publish, restart, collector and queue depth | `PG_TEST_DSN=... scripts/ci/engines.sh up && scripts/ci/engines.sh test; scripts/ci/engines.sh down` |
| `golden` | Metric golden values and property tests; a changed definition fails and prints the per-slice delta. Catalog: `semantic/` (the certified one; `GOLDEN_CATALOG_DIR` overrides) | `PG_TEST_DSN=... scripts/ci/golden.sh` |
| `ci-gate` | Every job above succeeded | n/a |

Notes:
- `engines.sh` uses container `m14-rmq` and ports 55611 (broker, override `CI_RMQ_PORT`) and 15002 (Spark), the ones the tests
  expect. Stop any local container holding them first.
- `golden` fails with a message if `tests/golden` or `tests/property` is missing.
