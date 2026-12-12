# Where every skill and agent came from (installed 2026-12-12 by scripts/setup_agents.sh)

Upstream HEADs checked with `git ls-remote` before install; changed repos diffed before copying.

| What | Source | Version | Notes |
|---|---|---|---|
| core, de, design, ai packs (skills, role agents) | github.com/DhanushAnegondi/Unishare_asc | b07240f | copied, real files; ai pack added for this project (ai-engineer, llm-engineering, llm-evals) |
| pstack (skills, poteto-agent, comment-sicko, harness docs) | github.com/cursor/plugins/tree/main/pstack | c6a1d764ee9e | sparse clone of upstream |
| ponytail (6 skills) | github.com/DietrichGebert/ponytail | 4b36f09 | `npx skills add --copy`, unchanged since DE-05 |
| stack-diagram | github.com/caru-ini/stack-diagram | 7165b89 | unchanged. Never run `share.py submit` (public upload) |
| diagram-design | github.com/cathrynlavery/diagram-design | bba7a08 | 8 commits since 65ed610: tests and manifest bumps, 1 line in plantuml_extract.py; no new network calls (diffed) |
| agent-browser skill + CLI 0.45 | github.com/vercel-labs/agent-browser | 8e9f220 | CLI in tools/browser (npm), Chrome for Testing 159 |
| nvidia-ontology-* (3 skills) | github.com/NVIDIA/auto-ontology | 7070611 | skills; the runtime itself is cloned to vendor/auto-ontology at the same commit (M1.1) |
| mattpocock engineering (6) | github.com/mattpocock/skills | 8497ce4 | the 6 skills have no diff vs 26fa27a |
| governor, tracer agents; trace hook | this repo | - | `.claude/agents/`, `.claude/hooks/trace.py` logs every tool call to `ledger/trace.jsonl` |

Telemetry: every `npx skills` call ran with `DISABLE_TELEMETRY=1`.
