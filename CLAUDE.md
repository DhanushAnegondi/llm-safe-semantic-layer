# llm-safe-semantic-layer (AI-02)

A semantic layer an LLM cannot misuse, on a food delivery warehouse: real SF places and weather, simulated orders
through RabbitMQ, Spark + Airflow into Postgres 17, NVIDIA Auto Ontology drafts the semantics, `semlayer` verifies and
compiles, Claude only picks a JSON spec. Objective, expected result and owner table: `PLAN.md`. Design:
`docs/design.md`. Interfaces: `docs/interfaces.md`. Spec: `docs/spec/ai-02.json` (local only).

## Every agent, every task
- Read your `PLAN.md` row. Load each listed skill with the Skill tool before writing code. Skills the Skill tool
  refuses (`poteto-mode`, `principle-*`, `tdd`) are loaded by reading `.claude/skills/<name>/SKILL.md` with Read,
  by the main-repo absolute path. The governor checks `ledger/trace.jsonl`; a skipped skill is a send-back.
- First Bash call prints `TRACE_CONTEXT agent=<your agent type> run_id=<run_id from the brief>`.
- Code style: `ponytail` while writing, `ponytail-review` on your diff before handoff. Process: `poteto-mode`.
- Handoff in the `agent-contract` shape (Status, Changed, Checks with command + exit code, Test RED/GREEN,
  Skills loaded, Problems noticed, Open). Max 15 lines.
- Simple beats clever: no class without two callers, no config without two values, no comments that restate code.
  Reusable behaviour with state gets a small class; everything else is a function.
- SQL reads like a human wrote it: lowercase keywords, CTEs over nesting, explicit column lists, parameters only.
- The LLM never writes SQL and never sees table names. Only `semlayer.compiler` emits SQL for questions.
- Secrets come from `.env` (git-ignored); never print, log or commit a key.
- Run only the tests of the unit you changed (`uv run pytest tests/unit/test_<x>.py -q`).
- Start every Bash command with `cd <root> &&` (root from your brief). Scratch files go to your scratchpad.
  Never poll or sleep; wait for notifications. SQL via `docker compose exec postgres psql` (no host psql).
- Commit locally per green unit, `type(scope): summary`. Never push; the lead pushes.

## Layout
`src/foodflow` sources, simulator, collector, Spark job; `src/semlayer` model, compiler, ontology bridge, LLM
selector, runner; `src/obskit` observability; `src/dqkit` + `dq/checks` data quality; `semantic/` certified YAML;
`dags/` Airflow; `sql/` migrations; `docker/` images; `tests/` unit, property, integration; `evals/` golden
questions; `ledger/` state, trace, governance, lessons; `docs/` design, sources, evidence, figures.

## Session start
Resume from `ledger/STATE.md`.
