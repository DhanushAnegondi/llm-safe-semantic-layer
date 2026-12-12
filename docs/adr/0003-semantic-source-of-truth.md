# ADR-0003 Semantic definitions: own YAML in git, Ossie as input

Status: proposed (M0.3, 2026-12-12). Door: one-way (the public contract of every metric, the LLM enums, CI goldens).

## Context
Auto Ontology drafts the semantic layer and exports Apache Ossie YAML (C-23, C-24). The compiler needs grain,
cardinality, aggregation type, owner, status and version for every object, because fan-out and chasm prevention depend
on them.

## Options

| | A. Own YAML (`semantic/`), JSON Schema, Ossie converted to drafts | B. Ossie YAML as the source of truth, extensions for what is missing |
|---|---|---|
| Cardinality | declared per relationship, verified on data | not stated; exporter writes N:1 by default, 1:1 only for unique keys (C-26) |
| Measures and agg type | explicit `agg` | none: metrics are full SQL text (C-27) |
| Owner, status, version | first-class keys | dropped on export (C-28); would live in custom extensions |
| SQL text in definitions | none (columns + structured filters only) | every metric is SQL the compiler would have to parse and trust |
| Round-trip with AO | one way: export -> convert -> verify -> PR | two way, but AO import rejects legacy wrappers and embeds a native blob (C-24, C-30) |
| Build cost | schema + loader ~300 lines (inferred) | converter extensions + SQL-metric parser + guard (inferred larger) |
| Change at 10x catalog | same files, CI scales linearly | same |

## Decision
A. The YAML in git is the only thing the compiler and the LLM catalog read. Ossie exports are evidence and draft input:
`semlayer ontology convert` maps datasets, keys, fields and simple single-table metric SQL to drafts; `semlayer verify`
accepts or rejects each against data and reference SQL; a reviewed PR certifies (CODEOWNERS on `semantic/`).

## Consequences
- (lead ruling R1) v1 certified catalog is SEEDED by the AI: `semlayer certify <object>` promotes an accepted draft into
  `semantic/` with `origin: auto-ontology`; objects the draft lacks or got wrong are written by a person with
  `origin: human` and the reason. Design 7 is the target shape, not a parallel hand-written catalog. Golden values come
  from hand-written reference SQL owned by M2.1, independent of both the drafts and the compiler (M9). The README reports
  proposed / accepted / rejected / human-added from `verify_report.json` `summary` (M5).
- Interface (M5): YAML keys `origin` (auto-ontology|human) and `origin_reason`; `semlayer certify` (interfaces 7.9)
  refuses rejected objects, `proposed` objects without a reviewer and reason, and metrics without reference SQL.
- Verify gate (M4): a key needs a PRIMARY KEY or UNIQUE constraint, a relationship needs a FOREIGN KEY, both plus
  agreeing data; data alone gives at most `proposed`. An AI metric without reference SQL is rejected `no_reference`.
- No SQL text in YAML: a computed value becomes a warehouse column at load.

## Reverse triggers
- Ossie gains cardinality and aggregation semantics and AO preserves owner/status: reconsider importing directly.
