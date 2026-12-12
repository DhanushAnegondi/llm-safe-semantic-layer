# Unishare ai

## Routing
| Work | Agent |
|---|---|
| Code that calls a language model, RAG, evals | `ai-engineer` |
| From-scratch ML code: models, training loops, tokenizers | `ml-builder` |
| Review of ML code, tests and training correctness | `ml-reviewer` |
| Catalog, ledger, journal, mechanical checks | `ml-scribe` |
| Long runs: state, loss, stalls (read-only) | `run-monitor` |
| Paper fidelity vs the written claims and deviations | `fidelity-monitor` |
| Read a paper into brief, claims, topics, steps | `paper-analyst` |

## Skills: when to load
- Paper work: `paper-deconstruct`, then `laptop-fit`, `paper-diagrams`, `topic-lab`, `paper-results-page`, `reproduction-report`.
- Build and verify: `ml-python-standards`, `ml-testing`, `ml-verification-gate`.
- LLM apps: `llm-engineering`, `rag-engineering`, `llm-evals`.

## Rules
- Fit first: write `docs/scale-plan.md` with a measured fit check before any training run. Laptop, then quantized, Colab only for a step that failed the fit.
- From scratch: the thing being learned is written in `src/`, not called from a library that hides it. A library version appears only as a cross-check in a test.
- Every component names its paper source. Every difference from the paper is a row in `docs/deviations.md`; a silent difference is a defect.
- Tolerances are set before the run that tests them and never moved. One verdict per claim.
- "Reproduced" needs the paper's own setup; a scaled or subset run earns "at scale" or "partial" at most.
- Test split only for the final evaluation; model selection uses a validation split carved from train. Fit tokenizers and baselines on train only.
- Compare language models in bits per character or per byte on the full validation split, not loss per token.
- Seeds and devices are parameters, never set at import. Single-seed results are labeled so; comparisons use 3 or more seeds where budget allows.
- Metrics files record commit, command, config, seed, data and model revisions, device and versions.
- Honesty: no number on a page or README without a captured run; say measured, cited or planned. "Better" sentences are generated from metrics files.
- Long runs go in the background with output to a file; checkpoint, resume, skip a run whose metrics file exists. `run-monitor` reports state.
- Colab: call the browser connection once, and on `false` stop and ask. Code and results move via Drive.
- Capture every sprint: as-built diagram, internal diagrams (`diagram-design`) with the project's real tensors and values, results page with charts, verbatim run output. Open every image.
- Windows console is cp1252: keep printed output ASCII.
