# Wave 3 build-time `[BE-check]` register — 2026-12-22

Each row is one `[BE-check]` item the accepted spec (`docs/planning/TBR-19_WAVE3_SCOPE_SPEC.md` §10) said the builder must verify at build time. Labels: VERIFIED BY RUNTIME = read back from the live harness page; VERIFIED BY INSPECTION = test/source read; STATIC-ANALYSIS FINDING = code path reasoned, not exercised; INFERRED = not exercised.

| Item | Result | Evidence |
|---|---|---|
| B1 `[BE-check]` alias-in-place | PASS — VERIFIED BY RUNTIME (Node probe) + runtime A20: `#routing`, `#radar`, `#providers`, `#cooldowns`, `#chains`, `#tools` each set `state.view="routes"` and the tab, hash unchanged after resolution, `history.replaceState`/`pushState` never called | `tests/test_tbr19_wave3_scope.py::test_wave3_route_from_hash_aliases_resolve_in_place`; `a11y-tree-live-run.json` A20 `alias` all true |
| B2 `[BE-check]` missing/unknown tab | PASS — VERIFIED BY RUNTIME: `#routes`, `#routes?tab=`, `#routes?tab=bogus`, `#routes?tab=%20radar` all land on Deployments | same probe; A20 `alias.bogus` |
| B3 `[BE-check]` unknown query keys ignored, `focus=` deferred | PASS — VERIFIED BY RUNTIME: `parseHashQuery("focus=abc")` → `{tab:""}`; `tab=radar&focus=abc` → `tab:"radar"`; `tab=a&tab=b` → last wins; no `focus=` string in `dashboard.js` | `test_wave3_parse_hash_query_grammar`; `test_wave3_models_link_retargets_to_canonical_routes_hash` |
| B4 `[BE-check]` A11 target size of tabs and group toggles | PASS — VERIFIED BY RUNTIME: 6 `.routes-tab` and 7 `.nav-group-toggle` all measure 44px height at 1440 and 390; 15 visible `.nav-item` links; A15 ringless list empty (58 stops) | layout probe; `a11y-tree-live-run.json` A15 `ringless: []` |
| B5 `[BE-check]` sticky header + row ring computed style | PASS — VERIFIED BY RUNTIME: `position: sticky`, `top: 0px`, `background: rgb(14, 14, 13)` at both widths; focused trace row ring `solid 2px rgb(138, 180, 255)` = `--focus-ring` | A21 payload; CSS pinned in static tests |
| B6 `[BE-check]` a16-count | PASS — VERIFIED BY RUNTIME: A16 visits all 13 views; the five folded ones in A16 expect `nav:routes` (`currentKey`), `#routing` covered by A20; 23/23 | `a11y-tree-live-run.json` A16 `views[*].ok == true` |
| B7 `[BE-check]` a15-ring | PASS — VERIFIED BY RUNTIME: A15 stops 58, `ringless: []` (tab list + group toggles carry `:focus-visible` + `--focus-ring`) | `a11y-tree-live-run.json` A15 |
| Contrast dark `--text-3` | PASS — VERIFIED BY RUNTIME (computed): 5.54 / 5.28 / 5.01 / 5.85 / 6.00 on panel / panel-2 / panel-3 / canvas-2 / canvas, each ≥ 5.0 and > pre-Wave-3 | `test_wave3_text3_tokens_and_contrast`; `visual-review.md` |
| Contrast light `--text-3` | PASS — VERIFIED BY RUNTIME (computed): 5.78 / 5.39 / 5.02 / 5.25 / 5.54, each ≥ 4.5 and > pre-Wave-3 | same |
| 390 tab strip | STATIC-ANALYSIS FINDING: horizontal scroller holds its width — `scrollWidth 590 > clientWidth 358`, `overflow-x: auto`, no `<select>`, tabs 44px; the selected tab is NOT auto-scrolled into view when selection comes from a hash or keyboard (operator scrolls the strip) | layout probe; `visual-review.md` UNVERIFIED note |
| `dataTable()` DOM equivalence | VERIFIED BY INSPECTION + Node probe: same `table.data` inside `.table-wrap`, same header labels/`num` classes, same row attributes (`data-request-id`, `tabindex="0"`, `aria-label`, `.trace-row`), trace table keeps `tabindex="-1"`, null/undefined → `—` never `0`, strings via `textContent` | `test_wave3_data_table_*`; existing traces/keys/pricing/cost tests green |
| Console errors / failed admin reads | PASS — VERIFIED BY RUNTIME: 0 and 0 across the 92-shot capture | `shots/live-report.json` |
| WP-04 drawer A18 under full-suite load | FINDING: A18 (`focusOnTitle`) failed once in the first full-suite run under load; standalone harness 3/3 and census test passed after. Harness now polls up to 3 s for title focus before sampling. Residual flake risk under heavy parallel load noted | `pytest-full.log`; harness A18 block |

Hand-run evidence (each probe reused the harness CDP helper):
- `node scripts/phase15_a11y_tree_verify.mjs --url http://127.0.0.1:8099/admin/dashboard/ --out artifacts/phase15-wave3-2026-12-22/a11y-tree-live-run.json` → 23/23 (twice).
- `./.venv/bin/python -m pytest -q tests/test_phase15_a11y_tree_census.py` → 1 passed (×4).
- Layout probe → sticky/tabs/toggles/items as listed above.
