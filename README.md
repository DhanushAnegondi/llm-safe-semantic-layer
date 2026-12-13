# llm-safe-semantic-layer: a semantic layer an LLM cannot misuse

`semlayer` answers business questions about a food delivery warehouse in Postgres 17, and the LLM in it never writes
SQL. Claude only picks metric, dimension and filter names from a certified catalog, deterministic tested code compiles
the SQL, and every answer comes back stamped with its metric versions, the `sql_sha256` of the SQL that ran, and
`data_as_of`.

The result, from the captured demo run ([docs/demo/demo-run.txt](docs/demo/demo-run.txt), rev `4f7cabe`). Two lines are shortened here. The file has them in full:

```text
$ semlayer ask How\ many\ orders\ did\ we\ get\ in\ November\ 2026\? --role admin
{"columns": ["orders"], "rows": [[25909]], "metric_versions": {"orders": 1}, ..., "sql_sha256": "b69a583a7c25aaba533d40ad6a36992149ae64b645d4c7ebe96ba27377733778", "caller_role": "admin", "data_as_of": "2026-12-13 02:00:00+00:00"}
$ semlayer ask What\ was\ our\ adjusted\ gross\ margin\ in\ November\ 2026\? --role admin
{"action": "ask_back", "spec": null, "message": "Adjusted gross margin is not a certified metric; ...", ...}
exit 3
```

Next: step through this run in [docs/demo/walkthrough.html](docs/demo/walkthrough.html). Open it from a clone, with no install and no key.

The warehouse is built from real San Francisco places, neighbourhoods, dishes and weather. Orders, customers and
couriers are simulated on top of them. The simulated events go through RabbitMQ, the collector writes them to landing files, and a Spark fold
loads them into Postgres. NVIDIA Auto Ontology (AO) drafted the semantic layer, `semlayer verify` checked every draft
against the warehouse, and people certified the result into [semantic/](semantic/). It follows the AI-02 spec, cut down as described in
[PLAN.md](PLAN.md) (expected results 1-12). Where the README and the plan differ, [Limits](#limits-and-open-items)
says so.

## Caveats

Read these before the numbers.

- **The certified metrics are human-written, not AI-generated.** AO proposed structure only: 12 datasets, 14
  relationships, **0 metrics** and no time field ([m3.2a-ontology.md](docs/evidence/m3.2a-ontology.md)). All 11
  metrics, all 8 measures and all 3 time dimensions were written by people. In the YAML, the 11 metrics and the model
  `order_items` carry `origin: human`. The schema has no per-measure or per-dimension origin field, so the human edits
  on the AO-origin models are listed in [m3.2a-ontology.md](docs/evidence/m3.2a-ontology.md). AO's keys, tables
  and joins were kept after verification. Decision R1 asked the README to say this if the drafts turned out this weak
  ([decisions.md](ledger/decisions.md)).
- **7 of the 11 metrics are checked against hand-written SQL on live data, 4 only on a fixture.** The 7 simple
  metrics equal their reference SQL in [semantic/golden/reference/](semantic/golden/reference/) on the live warehouse,
  delta 0 (for example gmv 154,275,121 = 154,275,121). The 4 derived ones (average_order_value, order_share,
  net_sales, gmv_rolling_2d) rest on the golden tests over a frozen fixture warehouse
  ([M3.2a handoff](ledger/handoffs/2026-12-13-M3.2a.md), fact-check correction).
- **The selector-vs-AO comparison compares definitions, not models.** The selector picks from the certified
  catalog. AO's free-SQL agent works from its own ontology, which has no metric definitions. Two of AO's 11 matches
  (q004, q088) are 0 = 0 answers. AO ran once ([m3.2b-eval.md](docs/evidence/m3.2b-eval.md)).
- **exact_spec_match clears 90% on the mean and in each of 3 runs, but not at the lower 95% bound** (89.9%). Three runs
  of one model on one day are not enough to claim it at that confidence ([m3.2e-eval.md](docs/evidence/m3.2e-eval.md)).
- **Each failure mode ran once.** LLM variance on them is not measured, and row 4 shows the ambiguity with a different
  dimension than the design names ([m3.2c-failure-modes.md](docs/evidence/m3.2c-failure-modes.md), finding 4).
- **Everything ran on one laptop.** Local Docker, 10 services. One Postgres holds both the warehouse and Airflow's database. The host
  ran other projects' containers during the live run ([m3.1-live-run.md](docs/evidence/m3.1-live-run.md), Memory).
- **The caller role is asserted, not authenticated.** `semlayer ask --role` is trusted by the CLI. The warehouse
  enforces the role it is given. Nothing checks who typed it ([cli.py](src/semlayer/cli.py)).

## How can an AI-drafted semantic layer be trusted?

The question this project answers: if an LLM writes the SQL, a wrong join or a wrong measure gives a confident wrong
number. If an AI drafts the semantic layer instead, the same risk moves one level up. Here each step narrows what
the AI can get wrong, and each one leaves evidence.

![Trusting AI-drafted semantics: Auto Ontology (Nemotron) drafts 12 datasets, 14 edges and 0 metrics as Ossie YAML; semlayer verify accepts 25 and rejects 1 (invented key column line_number); a person adds order_items and 11 metrics; certify writes semantic/ in git with 10 models and 11 metrics; verify --certified accepts 29 and rejects 0; the golden CI gate runs on tests/golden](docs/figures/fig-2-trust.png)

Auto Ontology proposed 12 datasets, 14 edges and 0 metrics. `semlayer verify` accepted 25 and rejected 1 (key `order_item` used the
column `line_number`, which does not exist). A person added the model `order_items` and 11 metrics (`origin: human`). The certified
catalog has 10 models and 11 metrics. `verify --certified` accepted 29 and rejected 0. The golden CI gate runs on `semantic/`.
Source: [m3.2a-ontology.md](docs/evidence/m3.2a-ontology.md). Figure source: [fig-2-trust.html](docs/figures/fig-2-trust.html).

| # | Step | What it rules out | Evidence |
|---|---|---|---|
| 1 | **AO drafts** (Nemotron via the NVIDIA API) keys, joins and fields from the warehouse, exported as Ossie YAML | Nothing yet. The export is untrusted input | [m3.2a-ao-export.ossie.yaml](docs/evidence/m3.2a-ao-export.ossie.yaml), [m3.2a-ao-run.log](docs/evidence/m3.2a-ao-run.log) |
| 2 | **Verify against constraints and data.** A key is accepted only if the primary key is declared, rows = distinct and 0 nulls. An edge is accepted only if a foreign key sits on exactly that column and there are 0 orphans | Invented keys and joins. AO's key on the missing column `line_number` was rejected `no_constraint` | `semlayer verify`: accepted 25, rejected 1 ([m3.2a-certify.log](docs/evidence/m3.2a-certify.log)) |
| 3 | **People certify** each object into `semantic/` with an owner, status, version and origin (`semlayer certify kind:name --owner`) | Missing or wrong meaning. People wrote every metric and measure. A certify-script type rule (not `semlayer verify`) dropped 9 "categorical" dimensions AO had put on numeric and jsonb columns | `verify --certified`: accepted 29, rejected 0, human_added 12 ([m3.2a-ontology.md](docs/evidence/m3.2a-ontology.md)) |
| 4 | **Golden CI gate.** `tests/golden` compares every metric slice with hand values in [values.yaml](semantic/golden/values.yaml) | A definition change nobody noticed. A one-line gmv change failed CI with 18 delta rows | [m3.2c-golden-gate.md](docs/evidence/m3.2c-golden-gate.md), [PR #1](https://github.com/DhanushAnegondi/llm-safe-semantic-layer/pull/1) |
| 5 | **Constrained selector.** Claude's structured output has enums made of certified names only. It returns a JSON spec or asks back | Free-text SQL and made-up metric names. free_text_sql was 0 in every eval run | [m3.2e-eval.md](docs/evidence/m3.2e-eval.md) |
| 6 | **Validator** checks names, reachability, grain and filter values | Fan-out and ambiguous joins. An unreachable dimension is rejected; a name with two paths needs a prefix | Failure modes 1 and 4 ([m3.2c-failure-modes.md](docs/evidence/m3.2c-failure-modes.md)) |
| 7 | **Compiler** writes one CTE per measure at its own grain, combined by `union all` and `group by` | Double counting across facts (chasm trap) | Failure mode 2: 284 keys, 0 mismatching cells |
| 8 | **Runner** runs the SQL under the caller's role (`set local role`), Postgres row-level security filters by region, and every call writes `ops.query_audit` | Seeing another region's rows | Failure mode 5: analyst 3,593 vs admin 39,946, same `sql_sha256` |

## Demo

[scripts/demo.sh](scripts/demo.sh) asks four questions through the real `semlayer` CLI on the live warehouse (stack
up, warehouse loaded, collector stopped). It makes four Claude calls (`claude-haiku-5-5`) and prints no key or DSN.
Captured once on 2026-12-13T04:16:21Z at rev `4f7cabe` with `uv run --env-file .env bash scripts/demo.sh`, exit 0
([docs/demo/demo-run.txt](docs/demo/demo-run.txt), verbatim apart from the command line added at the top). Excerpt:

```text
== 1. a normal question, as admin: the answer carries metric_versions, sql_sha256 and data_as_of
$ semlayer ask How\ many\ orders\ did\ we\ get\ in\ November\ 2026\? --role admin
{"columns": ["orders"], "rows": [[25909]], "metric_versions": {"orders": 1}, "definitions_version": "sha256:d592e8a31736ad55cbbc4f03c24bc9e1fb2c6a5ebfdbf7654f65db68940ab808", "sql_sha256": "b69a583a7c25aaba533d40ad6a36992149ae64b645d4c7ebe96ba27377733778", "caller_role": "admin", "data_as_of": "2026-12-13 02:00:00+00:00"}
exit 0

== 2. the same question as analyst_northeast: same SQL hash, row-level security keeps one region
$ semlayer ask How\ many\ orders\ did\ we\ get\ in\ November\ 2026\? --role analyst_northeast
{"columns": ["orders"], "rows": [[2389]], "metric_versions": {"orders": 1}, "definitions_version": "sha256:d592e8a31736ad55cbbc4f03c24bc9e1fb2c6a5ebfdbf7654f65db68940ab808", "sql_sha256": "b69a583a7c25aaba533d40ad6a36992149ae64b645d4c7ebe96ba27377733778", "caller_role": "analyst_northeast", "data_as_of": "2026-12-13 02:00:00+00:00"}
exit 0

== 3. a metric nobody certified: the selector has no name to emit, so it asks back (exit 3)
{"action": "ask_back", "spec": null, "message": "Adjusted gross margin is not a certified metric; the closest certified metrics are gmv, net_sales, and refund_amount, ...", "attempts": 1, ...}
exit 3

== 4a. a fan-out request through Claude: delivery fees (order grain) by menu item category (item grain)
{"action": "ask_back", "spec": null, "message": "Delivery fees cannot be broken down by menu item category because that dimension is not reachable from the delivery_fees metric; ...", ...}
exit 3

== 4b. the same fan-out as a hand-written spec, straight to the validator (no LLM)
$ semlayer compile '{"metrics": ["delivery_fees"], "group_by": ["menu_item__category"]}'
semlayer.model.SpecError: unreachable: menu_item__category has no many_to_one path from order
exit 1
```

What the run shows:

| Step | Question or spec | Role | Result | Exit |
|---|---|---|---|---|
| 0 | `semlayer check` | | `sha256:d592e8a3...` models=10 metrics=11 | 0 |
| 1 | orders, November 2026 | admin | 25,909, `orders: 1`, `sql_sha256 b69a583a...`, `data_as_of 2026-12-13 02:00 UTC` | 0 |
| 2 | the same | analyst_northeast | 2,389, same `sql_sha256` | 0 |
| 3 | "adjusted gross margin" | admin | `ask_back`, `spec: null` | 3 |
| 4a | delivery fees by menu item category | admin | `ask_back`: dimension not reachable from delivery_fees | 3 |
| 4b | the same as a spec, no LLM | | `SpecError: unreachable` | 1 |

Claude never produced a spec for the fan-out: it asked back (4a), saying the dimension is not reachable from
delivery_fees (since v4 the prompt lists only the references each metric can reach). So the validator's rejection is
shown with a hand-written spec (4b). The 25,909 and 2,389 equal the M3.2a live record of q001 and a hand-written SQL count by region
([m3.2a-ontology.md](docs/evidence/m3.2a-ontology.md), end to end table).

The step-by-step walkthrough of this run is a small HTML page with Next, Back, Play and Reset:
[docs/demo/walkthrough.html](docs/demo/walkthrough.html) (spec: [walkthrough.json](docs/demo/walkthrough.json)).
GitHub does not render it inline. Open it from a clone.

## Architecture

![As-built stack: OpenStreetMap Overpass, DataSF, TheMealDB and Open-Meteo feed four Airflow 3.4 DAGs; the simulator publishes with confirms to the RabbitMQ 4.3 quorum queue orders.events.q with a DLQ; the collector writes, fsyncs, then acks into arrival-hour files closed by _CLOSED; a Spark 4.3 Connect fold loads Postgres 17 core and ops in one transaction; obskit and dqkit write ops.alert and ops.dq_result; Auto Ontology (Nemotron) reads the warehouse and sends Ossie YAML to semlayer verify and certify, which write semantic/ in git; a question goes to Claude (JSON spec only), the validator, the compiler and the runner under SET LOCAL ROLE and RLS, giving a stamped answer; GitHub Actions runs 6 jobs](docs/figures/stack.png)

Sources (OpenStreetMap via Overpass, DataSF, TheMealDB, Open-Meteo) and the simulator feed Airflow 3.4 DAGs and a RabbitMQ 4.3
quorum queue. The collector writes arrival-hour files closed by `_CLOSED`. A Spark 4.3 Connect fold merges into Postgres 17
(`core`, `ops`). Auto Ontology (Nemotron) drafts, and `semlayer` verifies and certifies into `semantic/`. Claude picks a JSON spec, and
the validator, compiler and runner answer under the caller's role.
Source: [design.md](docs/design.md), [m3.1-live-run.md](docs/evidence/m3.1-live-run.md),
[m3.2a-ontology.md](docs/evidence/m3.2a-ontology.md), [m2.3-first-ci-run.txt](docs/evidence/m2.3-first-ci-run.txt).
Figure source: [stack.html](docs/figures/stack.html).

`semlayer`, the part a question goes through:

| Module | Lines | Owns |
|---|---|---|
| [`selector/`](src/semlayer/selector/) | 306 | Claude structured output: enums from the catalog, per-metric reference lists, ask-back, one retry |
| [`validate.py`](src/semlayer/validate.py) | 136 | Names, reachability, grain, filter values; `unreachable`, `ambiguous`, `bad_operator` |
| [`compiler.py`](src/semlayer/compiler.py) | 225 | Spec to sqlglot to Postgres SQL, one CTE per measure, `sql_sha256` |
| [`runner.py`](src/semlayer/runner.py) | 106 | `set local role`, statement timeout, `ops.query_audit`, stamp with `data_as_of` |
| [`catalog.py`](src/semlayer/catalog.py), [`model.py`](src/semlayer/model.py), [`graph.py`](src/semlayer/graph.py), [`spec.py`](src/semlayer/spec.py) | 78, 164, 84, 113 | Load and hash `semantic/`, the join graph, the JSON spec |
| [`ontology/`](src/semlayer/ontology/) | 545 | AO client, Ossie convert, `verify` against constraints and data, `certify` |
| [`evals.py`](src/semlayer/evals.py) | 300 | The 150-question eval: first_try_valid, exact_spec_match, numeric_match |
| [`cli.py`](src/semlayer/cli.py) | 141 | `semlayer check`, `compile`, `ask`, `verify`, `certify`, `ontology` |

Line counts are `wc -l` at rev `4f7cabe`. The rest of `src/`: `foodflow` (sources, simulator, collector, Spark fold),
`obskit` (alerts), `dqkit` (data-quality checks).

## Data

| Source | What | Notes |
|---|---|---|
| OpenStreetMap via Overpass | San Francisco restaurants | 300 sampled. Through the `maps.mail.ru` mirror, because the main instance bans this IP ([D-001](ledger/decisions.md)) |
| DataSF | Neighbourhood zones | 41 zones; `dim_zone` has 42 rows by region: northeast 7, northwest 12, southeast 8, southwest 14, unknown 1 |
| TheMealDB | Dishes | 793 meals, 8 menu items per restaurant (2,400) |
| Open-Meteo | Hourly weather archive | 744 archive rows, 2026-11-12 00:00 to 2026-12-12 23:00 UTC, at M3.1 (768 rows at M3.2a) |
| `foodflow.simulator` | Orders, customers, couriers, refunds: **simulated** | 197,485 events over 30 days on the real places and weather |

Warehouse after the live run ([m3.1-live-run.md](docs/evidence/m3.1-live-run.md), [m3.2b-eval.md](docs/evidence/m3.2b-eval.md)):
`fct_orders` 39,946, `fct_order_items` 90,123, `fct_refunds` 1,085. Dims: zone 42, restaurant 300, menu item 2,400,
customer 1,500, courier 150. Orders fall between 2026-11-12 and 2026-12-11. Money is stored as integer cents.

## How it works, in figures

![No raw event in a database: simulator published 197,485 with confirms to RabbitMQ 4.3 orders.events.q (quorum queue, DLQ 0); the collector batches 200 or 1 s, writes, fsyncs, then acks; the hour closes with rename and _CLOSED (arrival_hour=00, 33,181 lines); Spark 4.3 Connect parses to staging CSV, COPY into Postgres 17 core.fct_orders with merge and dq_gate in one transaction; 197,485 published = 197,485 landed, DLQ 0, 39,946 orders, rerun 0 rows changed](docs/figures/fig-1-stream.png)

Events are published with confirms to the quorum queue `orders.events.q`. The collector writes, fsyncs, then acks. The hour closes
with `_CLOSED`. A Spark fold feeds one Postgres transaction (merge, `dq_gate`). The counts: 197,485 events published = 197,485 landed, DLQ 0,
39,946 orders. Rerunning hour 00 changed 0 rows (orders, items, refunds). The merge is a semilattice, so a rerun is a no-op.
Hour 00 shown: 33,181 lines. Source: [m3.1-live-run.md](docs/evidence/m3.1-live-run.md) sections 3 to 5.

![One question end to end, golden question q001: the Claude selector (claude-haiku-5-5, certified enums, no SQL) emits the spec metrics orders, group_by empty, time_range 2026-11-01..2026-12-01; the validator answers ask_back, reject or ok (example: delivery_fees by menu_item__category is unreachable); the compiler writes one CTE per measure with union all and group by max; the runner uses SET LOCAL ROLE and RLS: analyst_northeast 2,389 orders, admin 25,909, same sql_sha256 b69a583a; the stamped answer carries metric versions, sql_sha256 and data_as_of](docs/figures/fig-3-question.png)

Golden question q001 ([golden_questions.jsonl](evals/golden_questions.jsonl)) and its expected spec. The selector (`claude-haiku-5-5`) fills enum fields with
certified names only and never writes SQL. The validator answers ask_back, reject or ok (red chips: the delivery_fees by
`menu_item__category` case, rejected `unreachable`, then ask_back). The compiler writes one CTE per measure combined by union all and
group by max. The runner executes under the caller's role (`SET LOCAL ROLE`, RLS). Live record of q001 as two roles: `analyst_northeast` 2,389 orders and `admin` 25,909. Both have identical `sql_sha256` b69a583a..., `metric_versions` orders: 1 and
`data_as_of` 2026-12-13 02:00:00+00:00. Hand SQL by region gives the same total, 25,909. The answer carries metric versions, `sql_sha256` and `data_as_of`.
Sources: [m3.2a-live.log](docs/evidence/m3.2a-live.log) lines 80-82 (q001 record), [m3.2c-failure-modes.md](docs/evidence/m3.2c-failure-modes.md) row 1 (the ask_back case).

![Selector vs Auto Ontology free SQL: left, numeric matches on the same 50 questions: Auto Ontology free SQL 11 of 50, selector v2 47, v3 46, 45, 46, v4 47, 48, 46, v5 48, 47, 48; right, means over 150 questions for v2 (1 run) and v3 to v5 (3 runs each): first_try_valid 86.0, 89.6, 99.3, 98.9 (target 95) and exact_spec_match 88.7, 90.7, 86.9, 92.4 (target 90)](docs/figures/fig-4-selector-vs-ao.png)

Left: numeric matches on the same 50 questions (stratified subset of the 74 non-empty goldens): Auto Ontology free SQL 11/50.
Selector v2 47, v3 46/45/46, v4 47/48/46, v5 48/47/48 (headline v5: 47-48/50 vs 11/50). Two of AO's 11 matches (q004, q088) are 0 = 0 answers.
Right: means over 150 questions, 3 runs (v2: 1 run): first_try_valid 86.0, 89.6, 99.3, 98.9 and exact_spec_match 88.7, 90.7, 86.9, 92.4 for v2 to v5
(v5 lower 95% bounds 97.9 and 89.9). Each v5 run met both targets.
Fairness: the selector picks from the certified catalog. AO's own ontology had no metric definitions, so this compares certified
definitions against free SQL, not model quality. numeric_match counts 113 scored questions (114 query questions, q101 excluded).
Sources: [m3.2b-eval.md](docs/evidence/m3.2b-eval.md), [m3.2d-eval.md](docs/evidence/m3.2d-eval.md), [m3.2e-eval.md](docs/evidence/m3.2e-eval.md).

![A one-line change fails CI: an author edits order.yaml so gmv uses delivered_subtotal with filter status eq delivered and opens PR #1 (not merged); GitHub Actions: golden FAILED, ci-gate FAILED, 4 jobs passed; the job log shows metric, slice, expected, got and delta rows such as gmv total 36800 to 30000, -6800; 1 failed, 13 passed; 18 delta rows in the log](docs/figures/fig-5-governance.png)

PR #1 (not merged) changes the `gmv` measure in `semantic/models/order.yaml` to `delivered_subtotal` with filter `status eq delivered`.
Run 49061468111: golden and ci-gate failed, the other 4 jobs passed. The result was `1 failed, 13 passed`. Six of the 18 delta rows in the log
are shown (including gmv_rolling_2d): gmv total 36800 -> 30000 (-6800).
Source: [m3.2c-governance-pr.md](docs/evidence/m3.2c-governance-pr.md).

Figure captions are kept in [docs/figures/CAPTIONS.md](docs/figures/CAPTIONS.md). Each figure's HTML source sits beside its PNG.

## Spec targets and measured results

Environment: local Docker on one laptop, Postgres 17, RabbitMQ 4.3, Airflow 3.4.1, Spark Connect 4.3.0, Auto Ontology
built from `vendor/auto-ontology` at `7070611`, selector `claude-haiku-5-5` at low effort. Targets are from
[PLAN.md](PLAN.md). Measured values are from [docs/evidence/](docs/evidence/).

| PLAN target | Measured | Verdict | Source |
|---|---|---|---|
| 1. `make up` starts the stack | 10 services healthy after `docker compose up -d --wait` | pass | [m3.1-live-run.md](docs/evidence/m3.1-live-run.md) §1 |
| 3. Stream: no event lost, none in a database | 197,485 published = 197,485 landed, 197,485 distinct, missing 0, extra 0; DLQ 0 during publish | pass | [m3.1-live-run.md](docs/evidence/m3.1-live-run.md) §3 |
| 3. Redelivery is absorbed | Collector killed with 117 unacked after a cursor rewind: 7,540 duplicates landed. Warehouse equals the expectation computed from the schedule files without Spark or SQL: 39,946 orders, 90,123 items, 1,085 refunds, 204,049,871 total cents, 1,955,389 refund cents | pass, same arrival hour only | [m3.1-live-run.md](docs/evidence/m3.1-live-run.md) §5 |
| 4. Rerunning an interval gives identical rows | `reference_daily`: md5 of all 5 dims unchanged. `orders_hourly` hour 00: `rows_changed` 0 for orders, items and refunds; `except all` 0 rows both ways | pass for these two DAGs. `weather_hourly` (scheduled 02:00-05:00 UTC) and `semantic_nightly` (one manual run, golden drift 0 on all 11 metrics) are green, but no rerun diff was captured for them | [m3.1-live-run.md](docs/evidence/m3.1-live-run.md) §2, §5; [m4-dag-runs.md](docs/evidence/m4-dag-runs.md) |
| 4. DQ gate blocks bad data | 11 checks `ok` on both hours; 3 unparseable lines in an injected hour gave `DQBlock`, rolled back, no `batch_log` row | pass | [m3.1-live-run.md](docs/evidence/m3.1-live-run.md) §4, §6 |
| 10. Alerts reach `ops.alert` | freshness 9 (`datasf` 32.5 h against 24 h), volume 7 (empty arrival hour 05), freshness 6, queue_depth 8 (1 message in the DLQ) | pass | [m3.1b-alerts.md](docs/evidence/m3.1b-alerts.md) |
| 6. AO drafts are verified with evidence | AO: 12 datasets, 14 edges, 0 metrics. `verify`: accepted 25, rejected 1. `verify --certified`: accepted 29, rejected 0, human_added 12 | pass | [m3.2a-ontology.md](docs/evidence/m3.2a-ontology.md) |
| 7. Golden values equal hand-written reference SQL | 7 simple metrics, live data, delta 0; all 11 equal `values.yaml` on the fixture warehouse | pass (4 metrics fixture only) | [m3.2a-ontology.md](docs/evidence/m3.2a-ontology.md) |
| 7. Property test, 10,000 cases, 0 double counts | M2.1: property 9, 10,000 cases | pass per [STATE.md](ledger/STATE.md); no capture in `docs/evidence/` | [STATE.md](ledger/STATE.md) |
| 7. p95 compile < 200 ms, < 20 ms on a cache hit | 114 golden specs, 5 passes each: cache miss p95 9.85 ms (max 124 ms), cache hit p95 0.691 ms | pass, on one laptop | [m4-compile-latency.txt](docs/evidence/m4-compile-latency.txt) |
| 8. first_try_valid >= 95% | v5: 98.7 / 98.7 / 99.3%, mean 98.9%, lower 95% bound 97.9% | pass | [m3.2e-eval.md](docs/evidence/m3.2e-eval.md) |
| 8. exact_spec_match >= 90% | v5: 91.3 / 92.7 / 93.3%, mean 92.4%, lower 95% bound 89.9% | pass on the mean and each run; not at the lower bound | [m3.2e-eval.md](docs/evidence/m3.2e-eval.md) |
| 8. 0 free-text SQL | 0 in all 10 eval runs (v2 to v5) | pass | [m3.2b](docs/evidence/m3.2b-eval.md), [m3.2d](docs/evidence/m3.2d-eval.md), [m3.2e](docs/evidence/m3.2e-eval.md) |
| 8. Same questions through AO's free-SQL agent | 50-question subset: AO 11/50, selector v5 48 / 47 / 48 | reported, see fairness caveat | [m3.2b-eval.md](docs/evidence/m3.2b-eval.md) |
| 9. Caller role, audit, stamp | analyst_northeast 3,593 vs admin 39,946 orders, same `sql_sha256`; 4 audit rows naming both callers | pass | [m3.2c-failure-modes.md](docs/evidence/m3.2c-failure-modes.md) row 5 |
| 9. A revenue-definition PR fails CI with the exact delta | PR #1, run 49061468111: golden and ci-gate failed, 4 jobs passed; 18 delta rows; `1 failed, 13 passed` | pass | [m3.2c-governance-pr.md](docs/evidence/m3.2c-governance-pr.md) |
| 11. CI green on GitHub | Run 49044389621 on `af16e7c`: all 6 jobs success | pass | [m2.3-first-ci-run.txt](docs/evidence/m2.3-first-ci-run.txt) |
| 12. README with stack diagram, figures, evidence, demo | This file | | |

### The eval, run by run

150 golden questions ([evals/golden_questions.jsonl](evals/golden_questions.jsonl), v2, frozen). first_try_valid: the
first selection passes the validator. exact_spec_match: the spec equals the labelled one. numeric_match: the rows equal
the frozen live golden rows, over 113 scored questions (114 query questions, q101 left out). Lower bounds use t = 4.30
over 3 runs. Command (from [m3.2e-eval.md](docs/evidence/m3.2e-eval.md)):

```bash
uv run --env-file .env python src/semlayer/evals.py --catalog semantic --golden-rows evals/golden_rows-live.json \
  --name-map evals/catalog_map-semantic.json --label=-v5-live --out docs/evidence/m3.2e-eval-claude-haiku-5-5-v5-live.json --cap-usd 5
```

| Prompt | Runs | first_try_valid (target >= 95%) | exact_spec_match (target >= 90%) | numeric_match (/113) | Cost per 150 | Source |
|---|---|---|---|---|---|---|
| v2 | 1 | 86.0% | 88.7% | 108 | $0.0267 | [m3.2b](docs/evidence/m3.2b-eval.md) |
| v3: ambiguous names leave the schema | 3 | 90.7 / 88.7 / 89.3%, mean 89.6, bound 87.0 | 91.3 / 90.7 / 90.0%, mean 90.7, bound 89.0 | 106 / 106 / 106 | about $0.033 | [m3.2b](docs/evidence/m3.2b-eval.md) |
| v4: retyped catalog, references per metric | 3 | 99.3 / 99.3 / 99.3%, bound 99.3 | 86.0 / 88.7 / 86.0%, mean 86.9, bound 83.0 | 102 / 104 / 101 | $0.0347, $0.0321, $0.0328 | [m3.2d](docs/evidence/m3.2d-eval.md) |
| v5: `metric_time` listed per metric group | 3 | 98.7 / 98.7 / 99.3%, mean 98.9, bound 97.9 | 91.3 / 92.7 / 93.3%, mean 92.4, bound 89.9 | 106 / 106 / 107 | $0.0326, $0.0312, $0.0311 | [m3.2e](docs/evidence/m3.2e-eval.md) |

v3 missed first_try_valid. The definition was not changed. v4 fixed it but dropped exact_spec_match. Of its three
measured causes, the first was that the per-metric lists left out `metric_time__<grain>`, so the model grouped by raw
date columns. v5 put them back. The other two causes are open (see [Limits](#limits-and-open-items)). Each version was
measured on the same frozen questions and golden rows ([m3.2d-eval.md](docs/evidence/m3.2d-eval.md)).

### Selector vs Auto Ontology free SQL

The same 50 questions: a stratified subset of the 74 query questions with non-empty goldens, seed 20261213, committed
before the AO run. The numeric rule was declared before the runs. For AO, a question in cents also accepts dollars
([m3.2b-eval.md](docs/evidence/m3.2b-eval.md)).

| System | numeric_match (50) | Answer time per question (AO on the 50; selector over its 150-question run) |
|---|---|---|
| Auto Ontology free-SQL agent (`/api/chat/completions`), 1 run | 11/50 | mean 29.2 s, max 88.8 s |
| Selector v2, 1 run | 47/50 | mean 1.49 s, p95 2.22 s |
| Selector v3, 3 runs | 46, 45, 46 | mean 1.68-1.74 s |
| Selector v4, 3 runs | 47, 48, 46 | mean 1.77-1.96 s |
| Selector v5, 3 runs | 48, 47, 48 | not reported in m3.2e |

Fairness: the selector picks from definitions people wrote and checked. AO's agent had no metric definitions, so this
measures certified definitions against free SQL, not one model against another. Two of AO's 11 matches (q004, q088)
are 0 = 0 answers. Under a zero-fill convention, q037 and q082 would also count, giving 13/50. By the M3.2b agent's
reading of AO's SQL (a judgment, not a code grader), AO's 39 misses were 19 wrong measure, 14 wrong population and 6 no
answer. AO by tag: plain 3/5, ratio 0/5, multi_metric 0/5, hostile 0/3.

## Failure modes, and the run that shows each one

From [design.md](docs/design.md) section 12, rows 1-5, run on the live certified catalog (`sha256:d592e8a3...`, the
v5 eval catalog) by [m3_2c_failure_modes.py](scripts/evidence/m3_2c_failure_modes.py) at `ab9935b`. Each `VERDICT`
line is a hand-written expectation. Each mode ran once.

| # | Failure | What must hold | Observed |
|---|---|---|---|
| 1 | Fan-out: delivery_fees (order) by `menu_item__category` (item) | Rejected, never summed over items | Validator `unreachable: menu_item__category has no many_to_one path from order`; the question through Claude asks back |
| 2 | Chasm trap: gmv, ordered_item_value and refund_amount from three facts by restaurant | Each metric equals itself queried alone | 284 restaurant keys, 0 mismatching cells. The NULL-key clause is not exercised (no NULL key in live data) |
| 3 | Hallucinated metric: "adjusted gross margin" | No name emitted | Not in the 11-name enum; `ask_back`, `spec: null` |
| 4 | Ambiguous path | A bare name with two paths is refused with the options | On a scratch copy with `menu_item -> restaurant` added: `ambiguous: restaurant__restaurant_name matches 2 paths`; Claude asks which one. Deviation (finding 4): a different dimension than design.md names, and the "identical SQL for full names" clause is not exercised |
| 5 | Policy bypass: same spec as two roles | The analyst sees only their region; audit names the caller | analyst_northeast: northeast 3,593 only; admin: 4 regions, total 39,946; same `sql_sha256`; 4 `ops.query_audit` rows |

## Why the results can be trusted

- **An independent fact-check blocked, then passed.** Fable checked every M3.2 number against the evidence files: BLOCK
  on 8 wrong or overstated statements, all fixed (failure modes rerun on the clean catalog, all 18 PR delta rows
  restored, subset counts recounted), then PASS on all 8 ([M3.2-review.md](ledger/reviews/M3.2-review.md),
  [m3.2-fact-check.md](docs/evidence/m3.2-fact-check.md)).
- **Expectations come from outside the code.** The redelivery check was computed from the simulator's schedule files
  with no Spark and no SQL ([m3.1-live-run.md](docs/evidence/m3.1-live-run.md) §5). q001 was cross-checked with hand
  SQL. The 7 simple metrics compare with hand-written reference SQL. The failure-mode verdicts are written by hand.
- **Gates were seen failing.** The old golden gate passed a broken gmv on the fixture catalog (12 passed). Rewired to
  `semantic/`, it fails with the delta table, and swapping the delta sign fails its test
  ([m3.2c-golden-gate.md](docs/evidence/m3.2c-golden-gate.md)). Live defects were reproduced from the engine's own
  error before each fix, with RED and GREEN counts ([m3.1-live-run.md](docs/evidence/m3.1-live-run.md) §1).
- **Running the DAG found what the tests missed.** The first `semantic_nightly` runs on the certified catalog failed
  four times: a wrong reference SQL path, no data interval on a manual run, a cumulative metric compiled without its day
  grain, and an unmounted drafts folder. Each got a RED test, then a fix ([m4-dag-runs.md](docs/evidence/m4-dag-runs.md)).
- **Misses were kept as misses.** v3 missed first_try_valid and v4 missed exact_spec_match. Neither target was moved,
  and both are in the tables above.
- **The AI's mistakes are on file.** AO invented a key column, typed a jsonb polygon as categorical (it broke the value
  index), split one table into three datasets and proposed no metrics ([m3.2a-ontology.md](docs/evidence/m3.2a-ontology.md), findings).
- **Agents were audited.** The governor sent back 5 of 11 M1 handoffs for skipped skills and open review gates
  ([governance.md](ledger/governance.md)).

## Run it

Prerequisites: Docker with room for the containers' memory limits (6,784 MB summed over every service's `mem_limit` in [docker-compose.yml](docker-compose.yml)), [uv](https://docs.astral.sh/uv/), an
Anthropic API key (selector) and an NVIDIA API key (Auto Ontology). Ports 55432, 55672, 58080 and 3000 must be free.

```bash
make env        # creates .env from .env.example, generates passwords; then put ANTHROPIC_API_KEY and NVIDIA_API_KEY in .env
make up         # clones NVIDIA/auto-ontology at 7070611, builds its images, checks ports, docker compose up -d --build --wait
make migrate    # applies sql/migrations to the warehouse (a no-op when up to date)
```

Load data (the commands the live run used, [m3.1-live-run.md](docs/evidence/m3.1-live-run.md)):

```bash
docker compose --profile app up -d --wait --no-deps collector
docker compose --profile app run --rm --no-deps -T simulator python -m foodflow.simulator history --days 30
```

Then trigger `reference_daily` and `weather_hourly` in Airflow (`localhost:58080`). Unpause `orders_hourly`,
which folds each closed arrival hour.

Draft, verify and certify the semantic layer ([m3.2a-ontology.md](docs/evidence/m3.2a-ontology.md)):

```bash
AO_API_URL=http://localhost:3000 AO_TOKEN_FILE=data/secrets/ao_token uv run --env-file .env semlayer ontology token
uv run --env-file .env python scripts/evidence/m3_2a_ao_run.py    # AO registers the warehouse, compiles, exports Ossie YAML
uv run --env-file .env python scripts/evidence/m3_2a_certify.py   # semlayer verify, certify, verify --certified
```

Ask (the runner needs the host DSN outside Docker):

```bash
WH_RUNNER_DSN=$(grep '^WH_RUNNER_DSN_HOST=' .env | cut -d= -f2-) \
  uv run --env-file .env semlayer ask "How many orders did we get in November 2026?" --role analyst_northeast
uv run --env-file .env bash scripts/demo.sh   # the four-question demo above
make down
```

`semlayer ask` exits 0 with an answer, 3 on ask-back and 1 on rejection ([cli.py](src/semlayer/cli.py)).

When a first run fails:

| You see | Cause | Fix |
|---|---|---|
| `host port 55432 is taken` from `make up` | Another process holds one of the four host ports | Stop it, or change the port in `docker-compose.yml` |
| `KeyError: 'SELECTOR_MODEL'` (or another variable) from `semlayer` | The command ran without `.env` | Prefix it with `uv run --env-file .env` |
| A connection error from `semlayer ask` on the host | `WH_RUNNER_DSN` in `.env` names the compose host `postgres` | Set `WH_RUNNER_DSN` to `WH_RUNNER_DSN_HOST`, as above and in `scripts/demo.sh` |
| `PermissionError: unknown caller role` | The role is neither `admin` nor in `ops.analyst_region` | Use `admin` or `analyst_northeast` ([runner.py](src/semlayer/runner.py)) |
| `property step NOT RUN: PG_TEST_DSN is unset` from `make check` | No throwaway Postgres given | Point `PG_TEST_DSN` at a throwaway `postgres:17.12`, never at the stack |

## Tests and checks

| Command | Runs | Last captured result |
|---|---|---|
| `make check` | ruff, `tests/unit`; the property tests too when `PG_TEST_DSN` is set | Exit 0: ruff clean, 283 passed, 1 skipped; property step not run (`PG_TEST_DSN` unset). Run in M4.2 on 2026-12-13 at `4f7cabe` plus this README and `docs/demo/`; the output was read, not saved to a file |
| `bash scripts/ci/golden.sh` | Golden values for every metric slice on `semantic/` (throwaway Postgres via `PG_TEST_DSN`) | 14 passed; with the gmv patch 1 failed, 13 passed ([m3.2c-golden-gate.md](docs/evidence/m3.2c-golden-gate.md)) |
| CI, 6 jobs ([ci.md](docs/ci.md)) | `lint-unit`, `dags` (in the Airflow image), `integration-pg` (Postgres 17.12), `integration-engines` (Spark Connect, RabbitMQ), `golden`, `ci-gate` | All 6 success, run 49044389621 ([m2.3-first-ci-run.txt](docs/evidence/m2.3-first-ci-run.txt)); PR #1 red by design |

CI runs no Claude or NVIDIA call and holds no secret. The evals and the demo stay local ([ci.md](docs/ci.md)).
`PG_TEST_DSN` must not point at the stack's cluster: the fixture refuses a cluster that holds `warehouse` (M3.1).

## How it was built

Claude Code agents built it from [PLAN.md](PLAN.md): an owner table gives each task an agent, the skills it must
load, a model (Opus, Sonnet, Haiku) and a reviewer, often on another model (Neon, Fable). A hook logged every tool call to
`ledger/trace.jsonl` (git-ignored, not in a clone). The governor (Fable) audited each milestone's handoffs against
the owner table from that trace and sent back those that skipped a skill or a reviewer
([governance.md](ledger/governance.md)). A fact-checker (Fable) re-read every M3.2 number
([M3.2-review.md](ledger/reviews/M3.2-review.md)). Agent definitions: [.claude/agents/](.claude/agents/).

The project memory is in [ledger/](ledger/): [STATE.md](ledger/STATE.md) (milestone log),
[decisions.md](ledger/decisions.md), [lessons.md](ledger/lessons.md), [handoffs/](ledger/handoffs/) (each worker's
report with the lead's verification and closure) and [reviews/](ledger/reviews/).

| Milestone | What landed | Evidence |
|---|---|---|
| M0 | Source cards, design, ADRs 0001-0003 | [docs/sources/](docs/sources/), [design.md](docs/design.md), [docs/adr/](docs/adr/) |
| M1 | Compose stack, DDL and RLS, sources, simulator and collector, Spark fold, 4 DAGs, obskit, dqkit, compiler, ontology bridge, selector and runner | [reviews/](ledger/reviews/) M1.1-M1.11 |
| M2 | Property and golden tests, 150 golden questions, CI | [M2.2](ledger/handoffs/2026-12-12-M2.2.md), [M2.3](ledger/handoffs/2026-12-12-M2.3.md) |
| M3 | Live run, alerts, AO and certification, eval v2-v5, failure modes, governance PR | [M3.1](ledger/handoffs/2026-12-13-M3.1.md), [M3.2a](ledger/handoffs/2026-12-13-M3.2a.md)-[M3.2d](ledger/handoffs/2026-12-13-M3.2d.md) |
| M4 | Stack diagram, figures, this README and the demo | [M4.1](ledger/handoffs/2026-12-13-M4.1.md) |

## Limits and open items

- **Mixed metric groups.** Questions that mix metric groups see different full paths for the same field (`status` vs
  `order__status`), so some ask back: q109, q114, q120. q013 asks back although it names the path. q099 is the one
  first-try miss in every v4 run ([m3.2e-eval.md](docs/evidence/m3.2e-eval.md), [M3.2d handoff](ledger/handoffs/2026-12-13-M3.2d.md)).
- **numeric_match is 106-107 of 113 in v5.** Of the 113 golden rows, only the 12 single-metric totals were checked
  against hand SQL. The other 101 come from the compiler, and 39 are empty months before the data window
  ([m3.2b-eval.md](docs/evidence/m3.2b-eval.md)).
- **One model, few runs.** `claude-haiku-5-5` at low effort, 3 runs per prompt on one day, and v2 and AO ran once. LLM
  variance beyond that is not measured.
- **Failure modes ran once each,** and row 2's NULL-key clause and row 4's identical-SQL clause are not exercised live.
- **Partial refunds.** `refund_id` is a uuid5 of the order, so there is one refund per order. A second partial refund
  on one order would be blocked by the fold as a payload conflict ([M1.5-review.md](ledger/reviews/M1.5-review.md)).
- **Retry timing.** The reference freshness alert was forced with `airflow dags test`, which runs each task once, so
  the three-try retry timing was not repeated ([M3.1b handoff](ledger/handoffs/2026-12-13-M3.1b.md)).
- **Redelivery** landed in the same arrival hour as the originals, so the cross-hour merge path was not exercised live
  ([m3.1-live-run.md](docs/evidence/m3.1-live-run.md) §5).
- **`semantic_nightly`** ran green once, as a manual run on the certified catalog. No scheduled 09:00 UTC run is
  captured, and the DAG is paused ([m4-dag-runs.md](docs/evidence/m4-dag-runs.md)).
- **Catalog typing.** Date and timestamp columns are still categorical (about 160,000 of the 161,032 values in
  `ops.dimension_values`). Integer codes typed `number` (price_tier, day_of_week) lost the `in` operator
  ([M3.2d handoff](ledger/handoffs/2026-12-13-M3.2d.md)).
- **Ask-back suggestions are weak.** "Closest certified metrics" is a difflib match on names and can disagree with the
  model's own prose (demo step 3 and failure mode 3).
- **Small backlog.** `selector/schema.py` imports the private `validate._dimension`. `ontology refresh --day` defaults
  to the UTC date while the DAG uses the LA day.
- **The tracer's run table is empty.** [agent-runs.md](ledger/agent-runs.md) holds only its header. The per-agent
  record is the handoffs and the git-ignored trace.

### Not built

From [PLAN.md](PLAN.md), non-goals: Kafka (RabbitMQ is the queue), dbt (SQL migrations and views), rollup tables,
catalog retrieval (the catalog fits in one prompt), execution on a second warehouse (BigQuery SQL is rendered and
parsed only), Kubernetes, Vault. The AO MCP server is not in `make up`. The eval uses its REST endpoint
([R5](ledger/decisions.md)).

## Repository layout

| Path | What it holds |
|---|---|
| `src/semlayer/` | Catalog, join graph, validator, compiler, runner, LLM selector, ontology bridge, evals, CLI |
| `src/foodflow/` | Sources, simulator, collector, Spark fold |
| `src/obskit/`, `src/dqkit/`, `dq/checks/` | Alerts to `ops.alert`; data-quality checks |
| `semantic/` | The certified catalog: `models/*.yaml`, `metrics.yaml`, `golden/` (reference SQL and values) |
| `dags/` | `reference_daily`, `weather_hourly`, `orders_hourly`, `semantic_nightly` |
| `sql/` | Migrations, roles and RLS |
| `docker/`, `docker-compose.yml`, `Makefile` | The stack |
| `evals/` | 150 golden questions, frozen live golden rows, AO subset |
| `tests/` | Unit, property, integration, golden |
| `scripts/` | `demo.sh`, `ci/`, `evidence/` (the scripts behind each evidence file), `ops/` |
| `docs/` | [design.md](docs/design.md), [interfaces.md](docs/interfaces.md), [contract.md](docs/contract.md), `adr/`, `sources/`, `evidence/`, `figures/`, `demo/` |
| `ledger/` | State, decisions, lessons, handoffs, reviews, governance |
