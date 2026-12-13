# Final gate (governor, Fable), run 2026-12-13-final-gate, HEAD 23373ae

Verdict: SEND-BACK (4 must-fix items, all small; everything else is accepted and needs no re-review).
Skills loaded: verification-gate, agent-contract. Judge only; no code, README or ledger file other than this one edited.

## Commands rerun by this gate
- `make check`: exit 0; ruff clean; unit 283 passed, 1 skipped; property step NOT RUN locally (PG_TEST_DSN unset).
- `gh run list`: run 49066981382 on 23373ae, push, success (property and golden run in the `golden` job there).
- Secret scan of the tracked tree (sk-ant, nvapi-, ghp_, github_pat_, AKIA, private key, password literals): 0 hits.
  `.env` ignored by `.gitignore:7`; only `.env.example` tracked. CI uses throwaway postgres/guest service credentials.
- LLM boundary: `src/semlayer/selector/select.py` parses model text with `json.loads`, then `from_json` and `validate`;
  the only `execute` of question SQL is `runner.py:72` on `compiled.sql`; filter values reach SQL through
  `typed_value` and `exp.convert` (`compiler.py:121,155`). No path from model text to the compiler or database.
- M4.2 BLOCK items re-verified: 8 measures / 3 time dimensions / 11 human metrics (yaml count); fig-4 alt text
  `README.md:191`; mem_limit sum 6,784 (`README.md:317`); `semlayer ontology token` before the AO run (`README.md:339`).

## Expected results
| # | Verdict | Evidence | Note |
|---|---|---|---|
| 1 | PARTIAL | m3.1-live-run.md §1; Makefile:19 | `make up` starts 10 services; simulator and collector sit behind profile `app` (README "Run it" says how) |
| 2 | PARTIAL | README.md:21; m3.1-live-run.md §2 | real sources proven; `docs/demo/walkthrough.html` never says orders are simulated ("every page says so") |
| 3 | MET | m3.1-live-run.md §3, §5 | 197,485 = 197,485; redelivery same arrival hour only (stated) |
| 4 | PARTIAL | m3.1-live-run.md §2, §5, §7, line 51 | rerun diff for 2 of 4 DAGs (stated); semantic_nightly only ever ran red (stated); weather_hourly DAG run "result was not read" (not stated in README) |
| 5 | MET | sql/migrations/0004_grants_rls.sql; m3.2c-failure-modes.md row 5 | |
| 6 | MET | m3.2a-ontology.md | AO proposed 0 metrics; metrics are human-written (stated first in README) |
| 7 | PARTIAL | m3.2a-ontology.md; CI run 49066981382 | 4 derived metrics fixture only (stated); 10,000-case count has no capture (stated); p95 compile latency never measured (stated, open) |
| 8 | MET | m3.2e-eval.md; m3.2b-eval.md | exact_spec_match 92.4% mean, 89.9% at lower 95% bound (stated); AO ran once on a 50-question subset (stated) |
| 9 | MET | m3.2c-failure-modes.md; m3.2c-governance-pr.md; demo-run.txt | PR #1 run 49061468111 fails golden with 18 delta rows |
| 10 | MET | m3.1b-alerts.md; no GE/Soda/DuckDB in pyproject, src, dags, dq | |
| 11 | MET | run 49066981382 on HEAD; m2.3-first-ci-run.txt | README cites the af16e7c run only |
| 12 | MET | README.md; docs/figures; docs/demo | |

## Process findings
- M3.1 (pipeline-maintainer, opus, trace L2307): skills loaded (L2310-2313; pipeline-operations preloaded by the agent
  file). Rule 2 broken: fix commits bundle test and source (f454245; bc5a370 and 62795ba per the handoff), and the
  lead's a94d933 does the same. Same finding as M1 ("RED not separable by commit"): ESCALATE. Handoff header says
  "data-engineer, Sonnet"; the trace says pipeline-maintainer, opus. No separate Fable gate ran; the lead closed it.
- M3.1b (data-engineer, sonnet, L2557): RED 52f606f before fix c689865. Clean.
- M3.2a (opus, L2554): skills L2567-2571; RED a5a0dd2, 05ca9af, 206a8fc each before its fix. Clean.
- M3.2b (opus, L2697): skills L2709-2712; RED cbd319c, 07fb46f, f1b4b87 before fixes. Clean.
- M3.2c (L2698): ran on sonnet, PLAN says Opus, no reason recorded. `nvidia-ontology-query` not loaded in M3.2c or
  M3.2d and no reason given (neither queried AO, so low risk). RED e5dd9e6 before d251d63.
- M3.2e: no builder and no handoff. The lead edited `src/semlayer/selector/schema.py` itself with sed (L2886-2891);
  fix commit 2405bfa also edits the RED test from 5a25080; no ponytail-review. The Fable fact-check ran after it.
- M3.2 review: BLOCK ab9935b, fix 31b13a5, re-review PASS 96bfc63 (L2996). Clean.
- M4.1 (sonnet, L2906): skills L2912-2913. Neon SEND BACK, one fix round 7ff0c38, two items declined with a reason,
  no re-review (PLAN allows one round). Handoff is a lead summary, not verbatim (rule 3).
- M4.2 (opus, L3047): `technical-writing` is installed but was neither invoked nor read (L3052-3055, L3119) and the
  handoff gives no reason. Neon BLOCK closed by the lead without a re-review of the fix diff (rule 2); this gate
  re-verified the 4 items, so that BLOCK is now closed.
- `ledger/governance.md` has no row after M1 and `ledger/agent-runs.md` is header-only (README states the latter).

## Must fix
1. Measure p95 compile latency (miss and cache hit) with a committed script and capture, or have the user accept
   result 7 without it; update the README row either way.
2. Run `weather_hourly` and `semantic_nightly` once on the certified catalog and capture the run states; if not run,
   add to README Limits that the `weather_hourly` DAG run was never read.
3. Add one line to `docs/demo/walkthrough.html` saying orders, customers and couriers are simulated.
4. Ledger: results-capturer loads `technical-writing` and rechecks the README against it (or the lead records the
   reason); fix the M3.1 handoff header; add an M3.2e entry naming the lead as author of 2405bfa; record the M3.2c
   model deviation; append the row below to `ledger/governance.md`.

Governance row: `| 2026-12-13 | Final gate (M3.1-M4.2) | governor (Fable) | SEND-BACK | p95 latency unmeasured; weather_hourly and semantic_nightly not proven green; walkthrough lacks simulated note; M4.2 technical-writing unloaded; M3.1 and lead a94d933 bundle test and fix (ESCALATE); M3.2e lead-authored source, no handoff; M3.2c on Sonnet | make check exit 0, 283 passed 1 skipped; gh run 49066981382 success |`
