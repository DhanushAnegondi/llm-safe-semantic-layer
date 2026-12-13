# Figure captions (M4.1)

Style: `docs/style/figure-style.md`. Sources: `docs/figures/src/g_<fig>.py`, render with
`uv run --no-project --with playwright python docs/figures/src/render.py`. Official logos fetched with the stack-diagram
`fetch_icons.py` (svgl, devicon, gilbarbara, Wikimedia for OpenStreetMap; Open-Meteo and DataSF use the favicon each site serves).

## stack.png: as-built stack
Sources (OpenStreetMap via Overpass, DataSF, TheMealDB, Open-Meteo) and the simulator feed Airflow 3.4 DAGs and a RabbitMQ 4.3
quorum queue; the collector writes arrival-hour files closed by `_CLOSED`; a Spark 4.3 Connect fold merges into Postgres 17
(`core`, `ops`); Auto Ontology (Nemotron) drafts, `semlayer` verifies and certifies into `semantic/`; Claude picks a JSON spec,
the validator, compiler and runner answer under the caller's role.
Source: `docs/design.md`, `docs/evidence/m3.1-live-run.md`, `docs/evidence/m3.2a-ontology.md`, `docs/evidence/m2.3-first-ci-run.txt` (6 CI job names).

## fig-1-stream.png: no raw event in a database
Events are published with confirms to the quorum queue `orders.events.q`; the collector writes, fsyncs, then acks; the hour closes
with `_CLOSED`; a Spark fold feeds one Postgres transaction (merge, `dq_gate`). 197,485 events published = 197,485 landed, DLQ 0,
39,946 orders; rerunning hour 00 changed 0 rows (orders, items, refunds). The merge is a semilattice, so a rerun is a no-op.
Hour 00 shown: 33,181 lines. Source: `docs/evidence/m3.1-live-run.md` sections 3 to 5.

## fig-2-trust.png: trusting AI-drafted semantics
Auto Ontology proposed 12 datasets, 14 edges and 0 metrics. `semlayer verify` accepted 25 and rejected 1 (key `order_item` used the
column `line_number`, which does not exist). A person added the model `order_items` and 11 metrics (`origin: human`); certified
catalog: 10 models, 11 metrics; `verify --certified` accepted 29, rejected 0; the golden CI gate runs on `semantic/`.
Source: `docs/evidence/m3.2a-ontology.md`.

## fig-3-question.png: one question end to end
Golden question q001 (`evals/golden_questions.jsonl`) and its expected spec. The selector (`claude-haiku-5-5`) fills enum fields with
certified names only and never writes SQL; the validator answers ask_back, reject or ok (red chips: the delivery_fees by
`menu_item__category` case, rejected `unreachable`, then ask_back); the compiler writes one CTE per measure combined by union all and
group by max; the runner executes under the caller's role (`SET LOCAL ROLE`, RLS). Live record of q001 as two roles: `analyst_northeast` 2,389 orders, `admin` 25,909; identical `sql_sha256` b69a583a..., `metric_versions` orders: 1,
`data_as_of` 2026-12-13 02:00:00+00:00; hand SQL by region gives the same total, 25,909. The answer carries metric versions, `sql_sha256` and `data_as_of`.
Sources: `docs/evidence/m3.2a-live.log` lines 80-82 (q001 record), `docs/evidence/m3.2c-failure-modes.md` row 1 (the ask_back case); spec from `evals/golden_questions.jsonl` q001.

## fig-4-selector-vs-ao.png: selector vs Auto Ontology free SQL
Left: numeric matches on the same 50 questions (stratified subset of the 74 non-empty goldens): Auto Ontology free SQL 11/50;
selector v2 47, v3 46/45/46, v4 47/48/46, v5 48/47/48 (headline v5: 47-48/50 vs 11/50). Two of AO's 11 matches (q004, q088) are 0 = 0 answers.
Right: means over 150 questions, 3 runs: first_try_valid 86.0, 89.6, 99.3, 98.9 and exact_spec_match 88.7, 90.7, 86.9, 92.4 for v2 to v5
(v5 lower 95% bounds 97.9 and 89.9; each v5 run met both targets).
Fairness: the selector picks from the certified catalog; AO's own ontology had no metric definitions, so this compares certified
definitions against free SQL, not model quality. numeric_match counts 113 scored questions (114 query questions, q101 excluded).
Sources: `docs/evidence/m3.2b-eval.md`, `m3.2d-eval.md`, `m3.2e-eval.md` (v2-v5 subset counts, fairness caveat, q004/q088 0 = 0 note); `m3.2e-eval.md` (v5 lower 95% bounds 97.9% / 89.9%).

## fig-5-governance.png: a one-line change fails CI
PR #1 (not merged) changes the `gmv` measure in `semantic/models/order.yaml` to `delivered_subtotal` with filter `status eq delivered`.
Run 49061468111: golden and ci-gate failed, the other 4 jobs passed; `1 failed, 13 passed`. Six of the 18 delta rows in the log
are shown (including gmv_rolling_2d): gmv total 36800 -> 30000 (-6800).
Source: `docs/evidence/m3.2c-governance-pr.md`.
