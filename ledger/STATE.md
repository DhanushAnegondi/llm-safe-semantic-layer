# STATE
- 2026-12-12 M0.1: project created; skills/agents installed from upstream (.claude/SOURCES.md); keys in .env
  (Anthropic, NVIDIA verified 200); PLAN.md written. Next: M0.2a/b source cards, M0.3 design.
- 2026-12-12 M0.2 CLOSED: 8 source cards (docs/sources), fact-check 64 confirmed / 4 wrong (fixed a03179d).
  Overpass main instance bans this IP -> maps.mail.ru mirror (D-001). AO images built from vendor @7070611.
- M0.3 design + interfaces + ADR 0001-0003 (05bb347), lead rulings R1-R5. Review: Opus data-reviewer running;
  Neon failed on quota at ~18:45 UTC (resets ~23:30 UTC) -> Sonnet data-reviewer (PLAN fallback, L-010).
- 2026-12-12 M0.3 CLOSED (rulings M1-M11, re-check measured union-all combine 224 ms vs spine 25 s). M1.2 CLOSED
  (20 RLS tests; review SHIP WITH FIXES, shared-cluster findings downgraded). M1.1 built (5490f0b): 10 services healthy,
  ~2.3 GB resident, limits total 6,178 MB (dag-processor/apiserver raised to 384m after OOM 137; 6,498 MB after M3.1 raised the scheduler to 1024m), Spark Connect 4.3.0
  round trip, restart persistence proven. Lead verified: compose ps, migrate no-op, RLS 20/20 on the stack Postgres.
- 2026-12-12 ~22:40 UTC wave 2 merged (M1.3-M1.9) on main: unit 145 passed / 1 skipped, ruff clean, 119 integration
  collected (Spark/PG tests moved out of tests/unit, 9595590). M1.7 CLOSED (fix ec79cd2). Running: M1.8 fix round
  (batch_order_ids scoping, touches load/merge.py), reviews M1.3/5/6 (Sonnet), M1.4 (Opus, Neon fallback), M1.9
  (Fable); builders M1.10, M1.11. Pushed to GitHub: dcf89fe only; push after make check green with M1 merged.
- 2026-12-12 ~22:55 UTC M1 build complete on main and pushed (843ae0a). Review fix rounds closed: M1.3 (zone seed),
  M1.4 (contract in package, DLQ only on InvalidEvent, delivery-limit -1, persisted breaker), M1.5 (zone orphans
  raise), M1.6 (red on failed land), M1.8 (batch scoping), M1.9 (7 compiler blockers; cumulative limited to
  metric_time__day). Lead: SEED_DIR wiring, 0006 is_rainy nullable, module-scoped warehouse fixture, real-compiler
  RLS test. Evidence: unit 208/1 skip, PG integration 105 passed (throwaway PG), DAG tests 26 in airflow image.
  Running: M1.10 review (Opus data-reviewer), M1.11 review (Opus code-reviewer). Next: tracer + governor at M1 close, M2.
- 2026-12-13 ~00:05 UTC Governor M1 SEND-BACK (5/11) remediated: re-reviews CLOSED M1.3, M1.5 (38 engine tests), M1.10,
  M1.11 (68 unit + 25 PG); M1.7 closed by lead rerun (queue_depth unproven: broker start failure here, CI engines job).
  M1.11 evidence rerun from committed script (c752f35). M2.3 CI merged (6 jobs, ci-gate); ruff src root fixed. M2.2
  merged: 150 questions, live Haiku eval first_try_valid 98.0 %, exact_spec_match 92.0 %, $0.0167; fact-check on Neon
  running. M2.1 (property, goldens, crash tests) running. Push held until M2.1 merges (golden job red by design).
- 2026-12-13 M2 merged and pushed (af16e7c): M2.1 golden 4 + property 9 (10,000 cases) + crash 3; M2.2 v2 eval
  first_try_valid 90.0 % MISS (strict rule kept), exact 92.7 %; M2.3 CI 6 jobs, engines job local 48 passed. First
  GitHub CI run 49044389621 in progress. Next: M3.1 live run, M3.2 AO + eval, then M4 diagrams/README, final gate.
- 2026-12-13 00:15 UTC first GitHub CI run 49044389621 on af16e7c: all 6 jobs success (docs/evidence/m2.3-first-ci-run.txt). M2 CLOSED.
- 2026-12-13 ~03:00 UTC M3.1 CLOSED (live run: 197,485 events, 39,946 orders, rerun 0 rows changed; data_as_of fix
  a94d933). M3.1b CLOSED: reference snapshot freshness alert (ops.alert 9) and arrival-hour volume (alert 7) live.
  M3.2a CLOSED: AO proposed 12 datasets, 14 edges, 0 metrics; verify accepted 25, rejected 1 (invented key column);
  semantic/ certified 10 models + 11 human metrics; live verify --certified 29/0, human_added 12. Lead fixes:
  duplicate dimension names rejected, human_added counted. Pushed db10cfa; CI run 49057210631 green on e89b824.
  Running: M3.2b (Opus) eval 150 + AO 50 subset + ask-back fix; M3.2c (Sonnet) failure modes 1-5 live + CI golden
  gate on semantic/ + gmv patch. Next: lead opens governance PR, Fable fact-check of M3.2, M4.1, M4.2, final gate.
- 2026-12-13 ~05:30 UTC Final gate (Fable) SEND-BACK, 4 must-fix items, remediated by the lead: p95 compile latency
  captured (miss 9.85 ms, hit 0.691 ms; docs/evidence/m4-compile-latency.txt); walkthrough says orders are simulated;
  ledger fixes (M3.1 header, M3.2e entry, M3.2c model note, M4.2 technical-writing note: the skill is user-invoked
  only, governance row). semantic_nightly run live on the certified catalog found 4 defects, each RED then fix
  (2bd77b5/3080c8c, 6e45ade/c64f697, 8efc86f/65b5bc3, fa2a390/87a4e5c); run manual__2026-12-13T05:23:31 green,
  golden drift 0 on 11 metrics; DAG paused again. weather_hourly scheduled 02-05 UTC green
  (docs/evidence/m4-dag-runs.md). README semicolon pass f700526 (results-capturer, Sonnet). Next: push, governor
  re-check of the fix diff.
- 2026-12-13 ~06:35 UTC Final gate re-check (Fable): ACCEPT (ledger/reviews/final-gate-recheck.md). ponytail-review on
  the lead's source fixes: Ship, 1 nice-to-have applied (drafts mount follows SEMANTIC_DRAFTS_DIR, 0ec9c6c). CI run
  49072123655 on b03e02d: all 6 jobs success. Open for the user: run `/technical-writing` on README.md (agents
  cannot load it); the ESCALATE that the lead wrote source itself (M3.2e, gate fixes); the tracer ledger-write
  question; PR #1 (governance demo) stays open by design. The pushing token file was deleted after this push.
