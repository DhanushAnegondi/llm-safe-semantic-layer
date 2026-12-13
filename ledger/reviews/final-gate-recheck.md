# Final gate re-check (governor, Fable), run 2026-12-13-final-gate-recheck, fix range 9e3e9fb..12ca25e

Saved verbatim by the lead (one local scratchpad path replaced by `<session scratchpad>`).

  Verdict: ACCEPT (all 4 must-fix items MET at 12ca25e = origin/main; one repeated process finding from the lead, flagged ESCALATE, non-blocking). Run 2026-12-13-final-gate-recheck. No file edited.
  Skills loaded: verification-gate, agent-contract (both via Skill).

  1. p95 latency: MET. `uv run python scripts/evidence/m4_compile_latency.py` exit 0 at 12ca25e: 114 specs, 570 samples, miss p95 9.44 ms (max 122.56), hit p95 0.538 ms. The capture (9.85 / 0.691, commit 287edbb) and README row 7 agree with it and with the targets.
  2. DAG runs: MET. Live `airflow dags list-runs` matches `docs/evidence/m4-dag-runs.md` row for row: semantic_nightly `manual__2026-12-13T05:23:31.985861` success, 4 earlier runs failed; its 4 tasks all success; `is_paused True`; weather_hourly scheduled 02:00-05:00 success, 3 earlier failed. `ops.metric_drift` day 2026-12-11: 11 rows, every delta 0 (gmv 5954191, gmv_rolling_2d 10277925, orders 1528, refund_amount 65912). README row 4, the Limits line and the new bullet say no more than this.
     - 2bd77b5/3080c8c: MET. RED is tests only and precedes the fix. Rerun in the Airflow image from a `git archive` copy: RED `1 failed, 31 passed` (`semantic/reference_sql/gmv.sql` is_file False), fix `32 passed`. One-line fix, smallest.
     - 6e45ade/c64f697: MET, with a note. RED is tests only; RED `1 failed, 32 passed`, fix `33 passed`. The RED fails on `TypeError: golden_drift() got an unexpected keyword argument 'dag_run'`, a signature error, not the live `'NoneType' ... astimezone`. The live failed run is the real reproduction. Fix mirrors reference_daily, smallest.
     - 8efc86f/65b5bc3: MET, with a finding. I ran it on my own throwaway `postgres:17.12` (127.0.0.1:55531, removed after): RED fails `SpecError: bad_cumulative: ['gmv_rolling_2d']`, the live error; HEAD `tests/integration/test_verify_pg.py` 13 passed. Fix to `src/semlayer/drift.py` is smallest. Finding: 65b5bc3 also edits the RED test. The RED test on the fixed source fails `(None, 3000, None)` because the fixture has no `placed_at_local`; the lead added an `update ... set placed_at_local` and swapped the hand-written reference for `semantic/golden/reference/gmv_rolling_2d.sql`. Assertion unchanged, and a mutation check ran (trace L3255), but no ledger line records the edit.
     - fa2a390/87a4e5c: MET. RED is tests only; RED fails `{'SEMANTIC_DRAFTS_DIR': '/data/semantic/drafts'} == {}`, fix `1 passed`. One mount plus one mkdir, smallest. Note: the mount is hard-coded `/data/semantic` while the env var is configurable, and the test reads `.env.example`, not `.env`.
     - `bash scripts/ci/dags.sh` at HEAD: exit 0, 33 passed, 0 skipped.
  3. Walkthrough: MET. Both `docs/demo/walkthrough.html` and `.json` intro now say "the orders, customers and couriers are simulated".
  4. Ledger: MET. M3.1 header reads pipeline-maintainer, Opus (trace L2307); `ledger/handoffs/2026-12-13-M3.2e.md` names the lead as author of 2405bfa with 3 deviations; M3.2c model note present; governance row appended verbatim. technical-writing: `disable-model-invocation: true` confirmed in the SKILL.md front matter, so the recorded reason closes the item; reading the file around that flag would defeat it. f700526: numbers 1073 = 1073, links 148 = 148, code spans 252 = 252, all identical in order; semicolons 104 to 57.
  `make check`: exit 0, ruff clean, 284 passed, 1 skipped; property step NOT RUN (PG_TEST_DSN unset). Secret grep of `9e3e9fb..12ca25e` added lines: 0 hits.

  Not checked by me: CI on 12ca25e (`integration-pg` and the other jobs); `gh` is not authenticated for me. The property suite was not run.

  New findings:
  - ESCALATE (lead, second time; first was M3.2e 2405bfa): source written by the lead itself (`dags/semantic_nightly.py`, `src/semlayer/drift.py`, compose) with no builder and no ponytail-review, and fix commit 65b5bc3 edits its RED test with no record. One change: add a line to `docs/evidence/m4-dag-runs.md` (or an M4 remediation handoff) saying 65b5bc3 changed the test's fixture and reference file, and why.
  - A plaintext GitHub token file sits at <session scratchpad>/gh_token (trace L3287, L3289). I did not read or use it. It is outside the repo; delete it once the CI check is done.
  - PLAN lists `technical-writing` for M4.2, which no agent can load. The user should run `/technical-writing` on README.md or drop it from PLAN.
  - I left `git archive` copies (`t-<sha>/`, `lib/`, `dags-head.log`) in the same scratchpad directory; safe to delete.

## Lead closure (2026-12-13)
- 65b5bc3 test edit: recorded in docs/evidence/m4-dag-runs.md ("Lead notes"), with the reason.
- ponytail-review ran on the lead's source diff 9e3e9fb..12ca25e: Ship, 1 nice-to-have (mount followed a hard-coded
  path, not `SEMANTIC_DRAFTS_DIR`). Applied: mount `./data/semantic/drafts:${SEMANTIC_DRAFTS_DIR}`, test_compose 1
  passed, live write check in the scheduler ok, drafts of the green run still visible.
- ESCALATE (lead writes source itself) is for the user; listed in the final report.
- technical-writing: left for the user (`/technical-writing` on README.md); listed in the final report.
- Token file and scratchpad copies: deleted after the last push and CI check.
