# Reviewer brief

Every reviewer (Neon, Sonnet, Opus, Fable) reads this before a verdict.

## What this project is
AI-02: a semantic layer an LLM cannot misuse, on a food delivery warehouse in Postgres 17. Real SF places, zones,
dishes and weather; simulated orders through RabbitMQ -> collector (arrival-hour landing files) -> hourly Spark merge
into facts; Airflow runs 4 pipelines. NVIDIA Auto Ontology drafts the ontology; `semlayer` verifies it against data,
keeps certified YAML in git, compiles JSON specs to SQL with sqlglot; Claude only emits a spec.

## What good means here
- No number can be wrong because of a join: no fan-out, no chasm trap, no re-aggregated ratio or distinct count.
  The proof is a property test or a golden value, not an argument.
- The LLM cannot reach SQL: closed vocabulary, structured filters, validation before compile, caller-role execution.
- Pipelines are idempotent: rerun an interval, get identical rows. No raw event lands in a database.
- Code a principal engineer would sign: small, typed at boundaries, no framework, SQL a human would write.

## Checks the reviewer must run
1. Read the unit's diff and the connected code, not only the diff.
2. Run the unit's own test command from the handoff; report exit code and counts.
3. For any correctness claim, name the input that would break it and the test that covers it.
4. Findings: blocking (wrong number, data loss, duplicate, SQL reachable by the LLM, policy bypass) vs later.
   Max 10 findings, each with file:line and a one-line failure scenario. Never patch.
