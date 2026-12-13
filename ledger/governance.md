# Governance

| date | milestone | agent | verdict | violations | evidence |
|---|---|---|---|---|---|
| 2026-12-12 | M1 | governor (Fable) | SEND-BACK 5/11: M1.3, M1.5, M1.7, M1.10, M1.11; ACCEPT 6 with violations | 16 PLAN skills unloaded (etl-developer `pipeline-design-patterns` x2, ai-engineer `llm-engineering` x2, `security-and-hardening` installed but unread); partial SKILL.md reads via head; RED not separable by commit; no saved handoffs; reviewers' named gates left open (M1.10 re-review, M1.11 re-review after lead fix) | run 2026-12-12-M1-governor; trace line refs in its report |
| 2026-12-12 | M1 remediation | lead | M1.7 closed with rerun (queue_depth unproven, broker start failure); re-reviews launched for M1.3+M1.5 and M1.10+M1.11; M2 briefs amended with governor rules 1-3 | see ledger/reviews/M1.7-review.md closure |
| 2026-12-13 | Final gate (M3.1-M4.2) | governor (Fable) | SEND-BACK | p95 latency unmeasured; weather_hourly and semantic_nightly not proven green; walkthrough lacks simulated note; M4.2 technical-writing unloaded; M3.1 and lead a94d933 bundle test and fix (ESCALATE); M3.2e lead-authored source, no handoff; M3.2c on Sonnet | make check exit 0, 283 passed 1 skipped; gh run 49066981382 success |
