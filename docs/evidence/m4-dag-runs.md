# M4 DAG runs on the certified catalog (final gate item 2)

Captured 2026-12-13 by the lead from `airflow dags list-runs` and `airflow tasks states-for-dag-run`
(Airflow 3.4.1, compose stack). The catalog is `semantic/`, definitions_version `sha256:d592e8a31736`.

## semantic_nightly

Four runs before the green one each failed on a real defect. Each defect got a RED test, then a fix:

| run | result | cause | RED | fix |
|---|---|---|---|---|
| manual__2026-12-13T04:35:40 | `verify_certified` failed: 7 certified metrics rejected | DAG read reference SQL from `semantic/reference_sql`, which does not exist; the CLI reads `semantic/golden/reference` | 2bd77b5 | 3080c8c |
| same run, retry | `verify_certified` success; `golden_drift` failed: `'NoneType' object has no attribute 'astimezone'` | a manual run has no data interval, so `data_interval_end` is None | 6e45ade | c64f697 |
| manual__2026-12-13T04:57:03 | `golden_drift` failed: `bad_cumulative: ['gmv_rolling_2d']` | drift built every spec without `group_by`; a cumulative metric needs `[metric_time__day]` | 8efc86f | 65b5bc3 |
| manual__2026-12-13T05:10:53 | 3 tasks success; `ontology_refresh` failed: `Permission denied: '/data/semantic'` | `SEMANTIC_DRAFTS_DIR` had no mounted volume | fa2a390 | 87a4e5c |
| manual__2026-12-13T05:23:31 | **success**, all 4 tasks | - | - | - |

The 65b5bc3 fix needed an Airflow image rebuild (`src/` is baked in). The earlier run
`manual__2026-12-13T01:37:22` (M3.1) failed before `semantic/` was certified.

Task states of the green run:

```
task_id              state    start_date                        end_date
verify_certified     success  2026-12-13T05:23:33.193939+00:00  2026-12-13T05:23:38.595754+00:00
golden_drift         success  2026-12-13T05:23:39.221458+00:00  2026-12-13T05:23:39.809861+00:00
refresh_value_index  success  2026-12-13T05:23:40.448922+00:00  2026-12-13T05:23:43.493500+00:00
ontology_refresh     success  2026-12-13T05:23:44.281743+00:00  2026-12-13T05:24:00.811609+00:00
```

`golden_drift` for LA day 2026-12-11 (`ops.metric_drift`): every one of the 11 certified metrics has delta 0 against its
reference SQL. Examples: gmv 5,954,191 = 5,954,191; gmv_rolling_2d 10,277,925 = 10,277,925; orders 1,528 = 1,528;
refund_amount 65,912 = 65,912.

`ontology_refresh` exported the existing AO ontology (no re-ingestion, 16 s) to `data/semantic/drafts/2026-12-11/`
(git-ignored). Its `verify_report.json`: accepted 25, rejected 1. The rejected object is the key of `order_item`,
`no_constraint`: AO proposed `(order_id, line_number)`; the declared key is `(order_id, line_no)`. That is the same result as
M3.2a. `semantic/` is not changed by this task; certifying stays a person's step.

`semantic_nightly` was paused again after the run (`is_paused True`), as it was before.

## weather_hourly

```
run_id                                    state
scheduled__2026-12-13T05:00:00+00:00      success
scheduled__2026-12-13T04:00:00+00:00      success
scheduled__2026-12-13T03:00:00+00:00      success
scheduled__2026-12-13T02:00:00+00:00      success
scheduled__2026-12-13T01:00:00+00:00      failed
manual__2026-12-13T00:57:31.870031+00:00  failed
scheduled__2026-12-13T00:00:00+00:00      failed
```

The three failed runs failed in `obskit` with `AttributeError: 'datetime.timedelta' object has no attribute
'_to_microseconds'` (pendulum interval divided by timedelta). M3.1 fixed that in f454245. Every scheduled run since
02:00 UTC is green. Task states of `scheduled__2026-12-13T04:00`: land_forecast, upsert_weather, dq_gate and obskit
all success. No rerun diff was captured for `weather_hourly`; its write is an upsert keyed on `hour_utc`.

## Lead notes
- The lead wrote these four fixes itself, with no builder agent. ponytail-review ran on the diff afterwards: Ship.
  One nice-to-have was applied: the drafts mount now follows `SEMANTIC_DRAFTS_DIR`
  (`./data/semantic/drafts:${SEMANTIC_DRAFTS_DIR}`).
- Fix 65b5bc3 also edits its RED test (8efc86f). With the fix in place, the test still failed with
  `(None, 3000, None)`. The cause was the test's input, not the fix: the seed sets `placed_date_local` only, and the
  measure's time column is `placed_at_local`. The edit sets `placed_at_local` on the seeded orders and swaps the
  hand-written reference SQL for the real `semantic/golden/reference/gmv_rolling_2d.sql`. The assertion (3,000 = 3,000,
  delta 0, derived by hand from the seed) is unchanged. Mutation check: reading `fetchone()[0]` (the day column)
  instead of `[-1]` fails the test.
- RED 6e45ade fails on `TypeError` (the task did not accept `dag_run`), not on the live `astimezone` error. The live
  failed run `manual__2026-12-13T04:35:40` (retry) is the real reproduction.
