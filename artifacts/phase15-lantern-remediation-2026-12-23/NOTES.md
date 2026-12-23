# Phase 15 visual remediation — Operation Lantern finish (2026-12-23)

Seeded harness: `scripts/phase15_browser_verify.py` on :8098 with throwaway Postgres 17
(:55433) and Redis (:56379); admin key `lantern-review-throwaway-key` (throwaway, not a secret).
Before: `before/` (104 shots, capture-wave4.mjs). After: `after/` (measure.mjs: 12 full-page
shots dark/light x 1440/390 x overview/latency/routes + 1 error-state shot + 6 panel crops +
`measure-report.json`). The earlier 43 MB exploration scratch was moved out of the repository to `/tmp/lantern-superseded-scratch-2026-12-23`; only curated evidence remains here.

## Fixes (structural, not overrides)
| Defect | Root cause | Fix |
|---|---|---|
| "Open table" stretched across panel head | `.btn { flex: 1 }` applied to every `.btn`; meant for `.rail-actions` pair | moved `flex:1` to `.rail-actions .btn`; `.panel-head > .btn { flex: none }` |
| Quickstart curl clipped | `.home-row.two` grid item `min-width:auto` widened the track; `pre` then clipped at viewport. Copy sat in a row under the snippet | `.home-row > *, .split > *, .grid > * { min-width: 0 }`; `.qs-snippet { white-space: pre-wrap; overflow-wrap: anywhere }`; "Copy curl" moved into `.panel-head` |
| Map filter read as 14-radio status bar | 3 native radios + legend in a flex fieldset | same fieldset/legend/radios (AT + keyboard untouched), native inputs visually hidden, labels are segmented pills with `:has(input:checked)`, 44px min-height kept |
| Repeated "• UNKNOWN" pills in Latency STATE column | `routeTable` always rendered the health badge | `routeTable(opts.stateDash)` renders an em dash with title "No health sample" for unknown rows in Latency only; `stateOf` untouched |
| 390px spine labels on top of nodes | `.node text { text-anchor: middle }` (0,1,1) beat `.spine-name` (0,1,0) | `.node .spine-name` (0,2,0); hover scale scoped to `:not(.spine-row)` |
| 503 chip storm in topbar | one `.ep-chip` per failed read | one `.ep-chip` "N admin reads unavailable <statuses>" (title lists each read) + "Retry" button that calls `load()`; per-panel unreachable states unchanged |
| Ambient pipeline loops + earlier override block | plFlood/plBreath/plTick loops; 39-line override block from previous turn | removed ambient loops (one-shot `.pl-dash` kept, live dot kept); override block folded into base rules and deleted |
| Topology map height | SVG full aspect height pushed route cards below fold | `.topo-svg { max-height: 420px }`; `.topo-spine { max-height: none }` |

## Computed layout (measure-report.json, seeded data)
| Check | 1440 dark | 390 dark | 1440 error-state |
|---|---|---|---|
| `scrollWidth - innerWidth` (overview/latency/routes) | 0 | 0 | 0 |
| quickstart pre clientW / scrollW, copy in head | 368 / 368, true | 354 / 354, true | n/a |
| "Open table" overlaps title / same row | false / true | n/a | n/a |
| map filter labels / visible native radios / 44px | 3 / 0 / 44,44,44 | 3 / 0 / 44,44,44 | 3 / 0 / 44,44,44 |
| Latency `.badge.unknown` / dash cells | 0 / 10 | 0 / 10 | 0 / 10 |
| topbar `.ep-chip` count | 0 | 0 | 1 ("6 admin reads unavailable failed" + Retry) |

Gates: `node --check` OK; 210 dashboard/a11y/contract tests pass; a11y tree verifier 26/26;
console table probe 12/12; full pytest excluding `tests/test_harness_conformance_r2b.py`: 5435 passed, 11 skipped, 2 warnings (271s).

## Final pass (same day, owner review)
| Defect (frame-by-frame review of light 1440/390) | Fix |
|---|---|
| Light topology labels low-contrast (pale-blue label body, translucent node edges on white) | light `:root[data-theme="light"]` sets `--node-body:#1B2430`, `--node-body-muted:#55554E`, `--lime-node-edge:#4C7A0B`, `--lime-node-hover:#3F6609`, `--amber-node-edge:#8A6100`, `--bad-node-edge:#B42318`; unknown nodes use `--node-body-muted`. Measured light-1440 labelFill `rgb(85,85,78)`, edge `rgb(76,122,11)`; dark values unchanged. Hierarchy kept: healthy nodes darker than unknown nodes. |
| Requests-per-day card taller than its data (dead bottom) | `.home-row.two { align-items: start }`; card heights at 1440 `[441.3, 655.1]` (usage, quick start) — usage card now ends above Quick start |
| Recent-requests header columns abutted ("TOKENSFAILURE") | `.req-table th + th, .req-table td + td { padding-left: 12px }` |
| Recent-requests table collided/clipped at 390 | table wrapped in `.table-wrap` (same scroll pattern as other tables); `.req-table th { white-space: nowrap }`; `@media (max-width: 640px) { .req-table { min-width: 560px } }` |
| Stray verdict vertical bars at 390 wrap points | `@media (max-width: 640px) { .verdict-sep { display: none } }` |

Gates after final pass: `node --check` OK; 210 passed (same suite list); a11y tree 26/26
(`a11y-tree-after.log`); console table probe 12/12 (`console-table-probe-after.log`);
`docScrollW == vw` (390) on every shot. `.usage-col.is-focused rect` focus ring kept (static test pins it).
