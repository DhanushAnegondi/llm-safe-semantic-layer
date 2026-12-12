# STATE
- 2026-12-12 M0.1: project created; skills/agents installed from upstream (.claude/SOURCES.md); keys in .env
  (Anthropic, NVIDIA verified 200); PLAN.md written. Next: M0.2a/b source cards, M0.3 design.
- 2026-12-12 M0.2 CLOSED: 8 source cards (docs/sources), fact-check 64 confirmed / 4 wrong (fixed a03179d).
  Overpass main instance bans this IP -> maps.mail.ru mirror (D-001). AO images built from vendor @7070611.
- M0.3 design + interfaces + ADR 0001-0003 (05bb347), lead rulings R1-R5. Review: Opus data-reviewer running;
  Neon failed on quota at ~18:45 UTC (resets ~23:30 UTC) -> Sonnet data-reviewer (PLAN fallback, L-010).
- 2026-12-12 M0.3 CLOSED (rulings M1-M11, re-check measured union-all combine 224 ms vs spine 25 s). M1.2 CLOSED
  (20 RLS tests; review SHIP WITH FIXES, shared-cluster findings downgraded). M1.1 built (5490f0b): 10 services healthy,
  ~2.3 GB resident, limits total 6,178 MB (dag-processor/apiserver raised to 384m after OOM 137), Spark Connect 4.3.0
  round trip, restart persistence proven. Lead verified: compose ps, migrate no-op, RLS 20/20 on the stack Postgres.
