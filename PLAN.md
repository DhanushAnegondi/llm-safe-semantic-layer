# PLAN: AI-02 Semantic layer an LLM cannot misuse

Tier: High - new project, one-way doors (warehouse grain, semantic model format, LLM boundary), money-like metrics.

## Objective
Build a food delivery marketplace warehouse in Postgres from real public data and a real message stream, let NVIDIA
Auto Ontology draft its semantic layer with an LLM, and prove that neither the AI-drafted ontology nor the question-
answering LLM can produce a wrong number: the LLM only picks certified metrics, dimensions and filters as a JSON
spec, and deterministic, tested code writes every join and aggregation.

## Expected result (definition of done)
1. `make up` starts Postgres 17 (databases `warehouse`, `airflow`), RabbitMQ 4.3,
   Airflow 3.4.1, a Spark 4 Connect server, the order simulator and collector, and Auto Ontology (backend,
   ingestion, frontend, its own pgvector Postgres; D-002). Nothing else.
2. Real data: San Francisco restaurants (OpenStreetMap Overpass), neighbourhoods (DataSF), dishes (TheMealDB),
   hourly weather (Open-Meteo). Orders, customers and couriers are simulated on top of those real places and the
   real weather, and every page says so.
3. Stream path, no raw event in a database: simulator -> RabbitMQ (durable quorum queue, publisher confirms,
   dead-letter queue) -> collector appends to arrival-hour landing files and acks after fsync -> hourly Spark job
   dedups by `event_id`, folds events per order key and merges into Postgres facts.
4. Four Airflow pipelines: `reference_daily` (places, zones, menus -> dims), `weather_hourly` (Open-Meteo -> fact),
   `orders_hourly` (Spark landing -> facts, DQ gate), `semantic_nightly` (ontology re-verify, golden-value drift).
   Rerunning any interval gives identical rows (proved by a rerun diff).
5. Warehouse: facts `orders`, `order_items`, `refunds` (+ `weather_hourly`), dims customer, restaurant, menu item,
   courier, zone, date. Row-level security by region.
6. Auto Ontology (Nemotron via the NVIDIA API) compiles a draft ontology from the warehouse; its Ossie YAML export is
   converted to draft semantic models; `semlayer verify` checks every AI-proposed relationship, key and measure
   against the data and reports accepted / rejected with evidence. Certified definitions live in git as YAML with
   owner, status and version.
7. Compiler: spec -> sqlglot plan -> Postgres SQL. Per-measure aggregation at its own grain (no fan-out, no chasm
   trap), ambiguous join paths need an entity prefix, ratios recomputed from parts. Hypothesis: 10,000 cases, sum of
   groups = ungrouped total, 0 double counts over the full metric x dimension matrix. Golden values equal
   hand-written reference SQL. p95 compile < 200 ms (miss), < 20 ms (cache hit).
8. LLM selector: Claude with structured output whose enums are the certified catalog; validator (names,
   reachability, grain, filter values), retry on rejection, ask-back on ambiguity. 150 golden questions:
   >= 95% valid on first try, >= 90% exact spec match, 0 free-text SQL. The same questions (or a stated subset) go
   through Auto Ontology's own free-SQL agent and both are scored against golden values.
9. Governance: compiled SQL runs under the caller's role (a restricted analyst sees only their region, the audit log
   records the caller); answers are stamped with metric versions and the SQL hash; a PR that changes a revenue
   definition fails CI on GitHub with the exact golden-value delta.
10. `obskit` (importable: missing values, freshness, volume gaps, queue depth, alerts to `ops.alert`, log, webhook)
    and `dqkit` (SQL + Python checks found through `DQ_CHECKS_DIR`) are used by the pipelines. No Great
    Expectations, no Soda, no DuckDB.
11. CI green on GitHub: lint, unit, property, integration (Postgres + RabbitMQ services), metric golden CI.
12. README in the replay-engine / lakehouse pattern: stack diagram, internal figures (agent-harness article style),
    evidence, demo.

## Non-goals (100x simple)
No Kafka (RabbitMQ is the queue), no dbt (SQL migrations and views), no rollup tables or rollup routing, no catalog
retrieval (the certified catalog fits in one prompt), no execution on a second warehouse (BigQuery SQL is rendered
and parsed only), no Kubernetes/Helm, Vault, Kumo, pgAdmin, MinIO. One review round per milestone.

## Owners, skills, models
Governor (Fable) audits each handoff against this table using `ledger/trace.jsonl`; tracer (Haiku) keeps
`ledger/agent-runs.md` and turns mistakes into lessons. A handoff that skipped a listed skill or reviewer is sent
back. pstack: every builder reads `poteto-mode` (SKILL.md) and the named `principle-*` leaves; ponytail while
writing, `ponytail-review` on its own diff before handoff.

| # | Task | Agent | Skills (must load) | Model | Reviewer |
|---|---|---|---|---|---|
| M0.1 | Install skills/agents from upstream, provenance, harness, repo | lead | `apiv-method`, `stack-selection` | Opus | - |
| M0.2a | Source cards: RabbitMQ, Spark Connect + JDBC, Airflow 3, Postgres RLS/MERGE, live probes of the 4 data APIs | `docs-researcher` | `official-docs-only`, `research` | Sonnet | `fact-checker` (Sonnet) |
| M0.2b | Source cards: Auto Ontology (compose, Postgres source, compile, Ossie export, ask_question), Claude structured output, sqlglot | `docs-researcher` | `official-docs-only`, `research`, `nvidia-ontology-setup`, `claude-api` | Sonnet | `fact-checker` (Sonnet) |
| M0.3 | Design: sources, event contract, landing, grain and keys, 4 pipelines, semantic YAML, compiler, ontology verify, LLM boundary, RLS, failure table, 2 costed alternatives, interfaces | `data-architect` | `de-design-principles`, `data-modeling`, `hld-principles`, `streaming`, `codebase-design`, `poteto-mode`, `principle-make-operations-idempotent` | Opus | `data-reviewer` (Neon) + Opus |
| M1.1 | Compose, images, Makefile, env, Auto Ontology wiring | `data-engineer` | `orchestration`, `nvidia-ontology-setup`, `official-docs-only`, `ponytail` | Sonnet | `code-reviewer` (Sonnet) |
| M1.2 | DDL, migrations, roles, RLS | `db-developer` | `db-development`, `sql-standards`, `data-governance` | Sonnet | `data-reviewer` |
| M1.3 | Reference + weather sources -> dims and weather fact | `etl-developer` | `pipeline-design-patterns`, `python-standards`, `legit-data`, `ponytail`, `tdd` | Sonnet | `code-reviewer` + `ponytail-review` |
| M1.4 | Simulator + RabbitMQ publisher + collector -> landing | `etl-developer` | `streaming`, `pipeline-design-patterns`, `python-standards`, `legit-data`, `poteto-mode`, `tdd` | Opus | `data-reviewer` (Neon) |
| M1.5 | Spark hourly fact build + merge | `etl-developer` | `spark-engineering`, `de-design-principles`, `principle-make-operations-idempotent`, `ponytail` | Sonnet | `code-reviewer` |
| M1.6 | Airflow DAGs (4) | `data-engineer` | `orchestration`, `ponytail` | Sonnet | `code-reviewer` |
| M1.7 | `obskit` library | `python-agent` | `python-standards`, `lld-principles`, `design-patterns`, `ponytail` | Sonnet | `code-reviewer` |
| M1.8 | `dqkit` + SQL checks | `data-quality-checker` | `data-quality`, `sql-standards`, `ponytail` | Sonnet | `data-reviewer` |
| M1.9 | `semlayer` model, join graph, compiler, cache | `software-engineer` | `codebase-design`, `lld-principles`, `sql-standards`, `code-principles`, `poteto-mode`, `tdd`, `ponytail` | Opus | `code-reviewer` (Fable) |
| M1.10 | Ontology bridge: compile on warehouse, Ossie export, convert, verify | `ai-engineer` | `nvidia-ontology-setup`, `nvidia-ontology-management`, `nvidia-ontology-query`, `llm-engineering`, `ponytail` | Opus | `data-reviewer` (Neon) |
| M1.11 | LLM selector, validator, runner (caller role, stamping, audit) | `ai-engineer` | `llm-engineering`, `claude-api`, `security-and-hardening`, `poteto-mode`, `ponytail` | Opus | `code-reviewer` (Neon) |
| M2.1 | Property tests, golden values, failure injections | `test-engineer` | `software-testing`, `pipeline-testing`, `principle-test-behavior-not-implementation` | Sonnet | `ponytail-review` on tests |
| M2.2 | Golden question set (150) + eval runner | `ai-engineer` | `llm-evals`, `legit-data` | Sonnet | `fact-checker` (Neon) |
| M2.3 | CI workflow incl. metric golden CI | `cicd-engineer` | `cicd-data` | Sonnet | `code-reviewer` |
| M3.1 | Live run: stream, 4 DAGs, rerun diff, DQ, alerts | `pipeline-maintainer` | `pipeline-operations`, `verification-gate`, `principle-prove-it-works` | Opus | Fable gate |
| M3.2 | Eval: Claude selector vs Auto Ontology free SQL; 5 failure modes; governance PR | `ai-engineer` | `llm-evals`, `nvidia-ontology-query`, `verification-gate` | Opus | `fact-checker` (Fable) |
| M4.1 | Stack diagram + internal figures | `diagram-maker` | `stack-diagram`, `diagram-design` | Sonnet | `design-reviewer` (Neon) |
| M4.2 | README, evidence, demo | `results-capturer` | `results-capture`, `whiteboard`, `technical-writing`, `verification-gate` | Opus | `fact-checker` (Neon) |
| Gate | Final acceptance | `governor` | `verification-gate`, `agent-contract` | Fable | - |

Fallback: if Neon is out of quota, the same brief runs on Sonnet (review) or Opus (critical).

## Commit policy
One commit per green unit (`type(scope): summary`). Push to `github.com/DhanushAnegondi/llm-safe-semantic-layer`
only after `make check` passes; GitHub holds working code only.
