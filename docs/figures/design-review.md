# Design Review: M4.1 Figures (`llm-safe-semantic-layer`)
Reviewed against `docs/style/figure-style.md`, `docs/style/ref/*.png`, and `docs/figures/CAPTIONS.md` at 900 px README width (`0.62x` of 1456 px canvas).

## `stack.png` (1456x2230)
- **Style**: 18 px mono used for prose (`write, fsync, then ack`, `Connect fold`, `warehouse`, `Nemotron`, `verify, certify`, `JSON spec only`, `SQL from spec`); white `collector` wears core-box black tab (`arrival-hour files`); floating unattached red chip (`ask_back, reject`) & purple pill (`stamped answer`); `TheMealDB` duplicates its wordmark logo in bold text; unpaletted white boxes (`semlayer`, `validator`, `compiler`, `runner`, `obskit, dqkit`).
- **Legibility (~900 px)**: Scales to 900x1378 px (>1.5 viewports tall); 18 px labels (CI jobs, DAG cards, `foodflow.simulator`, `ops.alert, ops.dq_result`) shrink to ~11 px; `TheMealDB` box is vertically cramped; tiny Spark/NVIDIA marks.
- **Clarity**: Clear top-to-bottom flow, but `semantic_nightly` has no outgoing arrow to AO/semlayer, the red `ask_back, reject` chip repeats `validator` text, and `GitHub Actions` has no visible tie to `semantic/ (git)`.
- **Fixes**: 1) Switch prose subtitles from 18 px mono to >=20 px Inter and delete the duplicate `TheMealDB` title; 2) Connect separate `ask_back` / `reject` chips with an arrow (removing repeated box text) and make `collector` lavender or drop its tab; 3) Trim vertical padding to shorten height and bump 18 px CI/DAG labels to 20 px.

## `fig-1-stream.png` (1456x860)
- **Style**: White `collector` wears core-box black tabs (`write | fsync | then ack`); prose in 18 px mono (`batch 200 or 1 s`, `33,181 lines`, `Connect fold`); stray full-width dotted divider above purple pills (dotted rules are for comparisons); omits curved open-V loop arrow for reruns.
- **Legibility (~900 px)**: Well-proportioned (900x532 px) and airy; 18 px mono (`orders.events.q`, `core.fct_orders`, `33,181 lines`) scales to ~11 px (readable, slightly small); Spark logo is tiny.
- **Clarity**: Tells the single idea well, but the `hour closes` arrow exits from `fsync` rather than `then ack` (implying close-before-ack), `arrival_hour=00` (`33,181 lines`) is not labeled as one sample hour vs full-run `197,485`, and `core.fct_orders` omits `items`/`refunds`.
- **Fixes**: 1) Make `collector` lavender and exit the `hour closes` arrow from `then ack` (or right edge); 2) Change prose (`batch 200 or 1 s`, `33,181 lines`, `Connect fold`) to >=20 px Inter and enlarge the Spark icon; 3) Remove the footer dotted line and add a curved open-V rerun arrow over `Spark 4.3 -> Postgres 17`.

## `fig-2-trust.png` (1456x900)
- **Style**: Prose in 18 px mono (`Nemotron draft`, `10 models`, `11 metrics`); loose red text `line_number` violates "red only as small chips"; white boxes (`semlayer`, `certify`, `verify`); `Auto Ontology` black tabs hold counts rather than stages; floating `accepted 29, rejected 0` pill; stray empty dotted line at bottom; human editor lacks a cream actor box.
- **Legibility (~900 px)**: Clean 900x556 px canvas with excess dead space above the bottom dotted line; 18 px mono shrinks to ~11 px; NVIDIA mark is tiny.
- **Clarity**: Direct arrow `semlayer -> certify` buries human authorship in a grey label, and `12+14 -> accepted 25 -> 10 models, 11 metrics -> accepted 29` does not add up on sight without mentioning edges/checks.
- **Fixes**: 1) Add a cream `Human` actor box feeding `certify` and delete the stray bottom dotted line; 2) Switch prose to >=20 px Inter, render `line_number` in neutral grey or a chip, and connect `accepted 29, rejected 0` to `verify` via arrow; 3) Reconcile the `25 -> 10+11 -> 29` arithmetic in the `semantic/ (git)` card or pill.

## `fig-3-question.png` (1456x1260)
- **Style**: Prose in 18 px mono (`per-measure CTE`, `one CTE per measure`, `northeast only`, `all regions`); mustard file cards misused for role results (`analyst_northeast`, `admin`); mint container misused for output (`stamped answer`); `validator`/`runner` white vs `compiler` lavender; stray vertical dotted line collides with the `runner -> analyst_northeast` arrow.
- **Legibility (~900 px)**: 900x779 px fits one viewport, but pervasive 18 px mono (~11 px scaled) strains readability; `admin` floats with no incoming arrow; concrete stamp values sit disconnected from `stamped answer`.
- **Clarity**: **Misleading label** — `compiler -> runner` says `sql_sha256` (runner executes SQL, not its hash); injecting a different question's failure (`e.g. delivery_fees by menu_item__category`) dilutes one-idea focus; `stamped answer` duplicates generic field names separately from q001's actual values.
- **Fixes**: 1) Relabel `compiler -> runner` to `SQL`, delete the colliding vertical dotted line, and branch `runner` cleanly to both `analyst_northeast` and `admin`; 2) Place q001's concrete values (`orders: v1`, `b69a583a...`, `2026-12-13 02:00 UTC`) inside `stamped answer`; 3) Switch prose to >=20 px Inter and restyle role cards so they are not mustard file cards.

## `fig-4-selector-vs-ao.png` (1456x960)
- **Style**: Crisp split comparison matching the vertical dotted rule and rounded teal bars; right chart deviates with borderless square teal bars vs 2 px black-bordered mustard bars (same mismatch in legend; mustard is a file-card fill).
- **Legibility (~900 px)**: Most legible figure in the set (all text >=20 px, >=12.4 px at 900 px); `89.6` and `90.7` sit slightly tight above adjacent bars.
- **Clarity**: **Two misleading chart encodings** — right chart omits `%` everywhere under `(150 questions, 3 runs, means)` so `86.0` and `target 95` read as raw counts out of 150; left chart plots **max** (`48`) instead of **mean**, making v4 (`47, 48, 46`) and v5 (`48, 47, 48`) identical width with no `50` ceiling mark or drawn 95%/90% target lines.
- **Fixes**: 1) Add `%` units to right subtitle, legend (`target 95%` / `90%`), and bar labels, and draw dashed target lines at 95% and 90%; 2) Plot left bar widths to run means (`45.7`, `47.0`, `47.7`) with a `50` scale tick; 3) Give both right-side bar series and legend swatches matching 2 px black borders.

## `fig-5-governance.png` (1456x880)
- **Style**: Strong palette/arrow adherence; `PR #1` is an unpaletted white box; bottom mustard delta table is **center-aligned**, causing `|` separators to zig-zag; purple result pill carries `1 failed, 13 passed`.
- **Legibility (~900 px)**: Crisp 900x544 px layout, but centered 18 px (~11 px scaled) pipe-delimited rows hinder scanning `expected | got | delta`.
- **Clarity**: Clearest single-idea narrative in the set; minor ambiguities — `1 failed, 13 passed` (pytest golden suite) can be confused with the 6 CI jobs, 6 shown rows vs `18 delta rows in the log` lacks an ellipsis, and `order.yaml` shows 2 lines for a "one-line change".
- **Fixes**: 1) Left-align and pad columns in the mustard delta table so `|` lines up vertically, and add `... (+12 more rows)`; 2) Label `golden tests: 1 failed, 13 passed` to distinguish from CI jobs; 3) Mark the single added line (`+ filter: status eq delivered`) in `order.yaml`.

## Verdict: **SEND BACK**
Strong visual foundation (flat 2x crispness, cohesive palette, clear stories), but five concrete defects block shipping:
1. **`fig-4`**: Add `%` units + 95%/90% target lines on the right chart; plot left bar widths by **mean** (not max) with a `50` scale mark.
2. **`fig-3`**: Fix `compiler -> runner` label (`sql_sha256` -> `SQL`), remove the dotted line crossing the arrow, attach `admin`, and unify `stamped answer` with its concrete values.
3. **`stack`**: Delete duplicate `TheMealDB` label under its wordmark and connect/dedupe the floating `ask_back, reject` red chip.
4. **`fig-5`**: Left-align fixed-width columns in the delta table and disambiguate `golden tests: 1 failed, 13 passed`.
5. **All (`stack`, `fig-1`–`fig-3`)**: Replace 18 px monospace prose with >=20 px Inter, remove stray dotted lines (`fig-1`, `fig-2`), fix `collector` arrow anchor (`fig-1`), and remove loose red text / add cream `Human` box (`fig-2`).
