# TBR-19 Wave 3 — evidence ledger (COMPLETED)

- **Status:** COMPLETED (build + evidence) — 2026-12-22/23, branch `feat/operation-compass-c0-source-typing` @ `e3c0730` (+ working tree, uncommitted by constraint).
- **Scope built:** WP-02 (navigation regroup + Routes workspace) then WP-10 (visual consistency). **Not started:** Wave 4, WP-06 part B, WP-11, Glasshouse, Compass, backend/flags/migrations, `aria-sort`.
- **Acceptance:** `docs/planning/APPROVALS.md` § "TBR-19 Wave 3 scope (WP-02, WP-10): Accepted (2026-12-22, owner)" (verbatim owner message); spec Status line Accepted (2026-12-22, owner) — Phase 15; §9 W3-A…W3-F ticked; owner amendment recorded (`#routes?tab=deployments` retarget keeping `data-deployment`; `focus=<deployment>` deferred).
- **Labels:** VERIFIED BY RUNTIME / VERIFIED BY INSPECTION / STATIC-ANALYSIS FINDING / INFERRED / UNVERIFIED.

## Files touched

| File | Change |
|---|---|
| `docs/planning/APPROVALS.md` | appended the owner acceptance entry (verbatim) |
| `docs/planning/TBR-19_WAVE3_SCOPE_SPEC.md` | Status → Accepted; W3-A…W3-F ticked; §9 item 13 records the deferral |
| `web/dashboard/dashboard.js` | WP-02: `GROUPS` (7), `ROUTES_TABS` (6), `ROUTE_ALIASES` (6), `VIEWS` 17 rows with `group`, `traces` titled "Requests"; `renderRail()` group disclosure buttons (`role=group`, `aria-labelledby`, `aria-expanded`, `aria-controls`, in-memory `state.railCollapsed`); `renderRoutesWorkspace()` + `renderRoutesTab()` (named horizontal tablist "Routes sections", roving tabindex, Arrow/Home/End, `#routes?tab=`, focus restore); `renderStage` routes branch; `routeFromHash` routes branch + `parseHashQuery` + `validRoutesTab` (aliases resolved in place, no `replaceState`); `countFor("routes")`; Models row link → `#routes?tab=deployments` ("Open in Routes"), keeps `data-deployment`. WP-10: `dataTable(cols, rows, opts)` adopted by `buildPricingPanel`, `buildCostsPanel`, `buildTracesPanel`, `buildKeysPanel` (same DOM/attrs; trace table keeps `tabindex="-1"`). |
| `web/dashboard/dashboard.css` | WP-10: `--text-3 #8E8E86` (dark), `#66665F` (light) — the only two token changes; WP-02: `.nav-group-toggle` (44px, `:focus-visible`), `.nav-group-list[hidden]`, `.routes-tabs` (horizontal scroller), `.routes-tab` (44px, `:focus-visible`, `.is-active`), `.routes-panel:focus-visible`; WP-10: `table.data tbody tr:focus-visible` ring. Sticky `table.data thead th { position: sticky; top: 0; background: var(--canvas-2) }` kept unchanged. |
| `scripts/phase15_a11y_tree_verify.mjs` | A16 alias-aware (`current: "routes"` for chains/cooldowns/radar/tools/providers), A19 href `#routes?tab=deployments`, new A20 (Routes tablist + ArrowRight + 6 aliases + bogus tab) and A21 (sticky header + row ring computed style), A18 title-focus poll (≤3 s), `EXPECTED_CHECKS = 23`. |
| `tests/test_tbr19_wave2_scope.py` | two pins updated: `group: "Routes"` and `a.href = "#routes?tab=deployments"`. |
| `tests/test_tbr19_wave3_scope.py` | **new** — 14 tests (hash grammar, valid tab fallback, aliases in place w/o history, `dataTable()` behaviour + purity + adoption, `--text-3` contrast, registry/tabs/rail/fold/count/link/sticky/harness contract). |
| `tests/test_phase15_dashboard_static.py` | +6 Wave 3 static tests (rail regroup, Routes workspace contract, Models retarget + no `focus=`, `--text-3` contrast ×5 surfaces, sticky + row-ring pin, `dataTable` adoption). |
| `artifacts/phase15-wave3-2026-12-22/` | this ledger, `a11y-tree-live-run.json`, `shots/` (92 PNG + `live-report.json`), `capture-wave3.mjs`, `pytest-full.log`, `pytest-targeted.log`, `pytest-dashboard-js-reading.log`, `ruff.txt`, `mypy.txt`, `node-check.txt`, `visual-review.md`, `build-time-register.md` |

## Gates

| Gate | Command | Result |
|---|---|---|
| Targeted suites | `./.venv/bin/python -m pytest -q tests/test_phase15_dashboard_static.py tests/test_tbr19_wave3_scope.py tests/test_tbr19_wave2_scope.py tests/test_phase15_console_routing_table.py tests/test_phase15_a11y_tree_census.py tests/test_phase15_dashboard_serving.py tests/test_rem_wave1_console_trust.py tests/test_tbr19_wave1_scope.py` | **147 passed** (0 failed) |
| Routing table | inside the targeted set (`tests/test_phase15_console_routing_table.py`) | unchanged, passed |
| `dashboard.js`-reading tests | `./.venv/bin/python -m pytest -q $(grep -rl "dashboard.js" tests/*.py)` | 1 failed, 233 passed — the one failure is `tests/test_api_freshness.py::test_every_console_source_declares_freshness[/admin/usage/savings-60]` (404 from the pre-existing uncommitted SC-13 savings router, not touched by this build). Excluding that file: **207 passed** |
| Full pytest (minus `test_harness_conformance_r2b.py`) | `./.venv/bin/python -m pytest -q --ignore=tests/test_harness_conformance_r2b.py` | **5233 passed, 11 skipped, 0 failed** (RC=0, 217 s) — `pytest-full.log` |
| ruff | `./.venv/bin/ruff check web tests src scripts/phase15_browser_verify.py` | `tests/test_tbr19_wave3_scope.py` + `tests/test_phase15_dashboard_static.py` clean (`All checks passed!`). Whole-tree run: 23 pre-existing findings in `src/sabiroute/api/admin.py` (B008/F401/I001, pre-existing uncommitted work), `tests/test_compass_*` (E501) — none in Wave 3 files |
| mypy | `./.venv/bin/mypy src` | 6 pre-existing errors in `src/sabiroute/routing/router.py` (1) and `src/sabiroute/api/admin.py` (5) — no `src/` file touched by this build |
| `node --check` | `dashboard.js`, `phase15_a11y_tree_verify.mjs`, `capture-wave3.mjs` | OK |
| Live a11y census | `PHASE15_ADMIN_KEY=… node scripts/phase15_a11y_tree_verify.mjs --url http://127.0.0.1:8099/admin/dashboard/ --out artifacts/phase15-wave3-2026-12-22/a11y-tree-live-run.json` | **23/23 passed** (twice); in-process `tests/test_phase15_a11y_tree_census.py` passed 4× |
| 92-shot capture | `node artifacts/phase15-wave3-2026-12-22/capture-wave3.mjs --url … --key … --out artifacts/phase15-wave3-2026-12-22/shots` | **92 PNG** (4 combos × (17 destinations + 6 tabs)), `consoleErrors 0`, `failedAdminRequests 0` |

Live harness setup: `scripts/phase15_browser_verify.py` on 127.0.0.1:8099 with a throwaway Postgres at 127.0.0.1:55433 (re-migrated with `python -m sabiroute.migrate`), ephemeral admin key in a mode-600 temp file (never printed, removed).

## Evidence notes

- A16/A19/A20/A21 payloads in `a11y-tree-live-run.json`: A20 `a20Before`/`a20After`/`alias` all true (selected tab `routes-tab-radar`, `focusOnTab: true`, hash `#routes?tab=radar`); A21 sticky `top: 0px`, `bg: rgb(14, 14, 13)`, row ring `solid 2px rgb(138, 180, 255)` = `--focus-ring`; A15 `ringless: []` (58 stops).
- Layout probe (VERIFIED BY RUNTIME): 6 tabs + 7 group toggles all 44px; 15 visible nav items; 7 groups; active href `#routes?tab=chains`; at 390px tab strip `scrollWidth 590` in `clientWidth 358` (`overflow-x: auto`, no `<select>`); traces `.table-wrap` `scrollWidth 1136` in `clientWidth 356` with `overflow-x: auto`; `docScrollW == innerW == 390`; 3 focusable trace rows, 0 inert rows with tabindex.
- `visual-review.md`: INSPECTED `dark-1440-routes.png`, `light-390-routes-chains.png`; runtime report readback (`dataTheme`, `--text-3`, active nav per combo). **UNVERIFIED**: manual screen-reader pass; 390px selected-tab auto-scroll (not implemented — operator scrolls the strip).
- `build-time-register.md`: B1–B7 each verified; the one STATIC-ANALYSIS FINDING is the 390px tab-strip auto-scroll gap.
- Discovery beyond the spec's "single Wave 2 test line": the owner's retarget amendment required a **second** `tests/test_tbr19_wave2_scope.py` line (`a.href = "#routes?tab=deployments"`, was `"#routing"`) and an **A19 href update** in `scripts/phase15_a11y_tree_verify.mjs`; A16 needed `current: "routes"` for the five folded views it visits (per spec §10 B6).
- A18 (`focusOnTitle`) flaked once in the first full-suite run under load; the harness now polls for title focus (≤3 s). Second full run + 4 census runs + 3 standalone runs passed.

## Fences observed

- No commit, branch, merge, rebase, or push; branch unchanged `feat/operation-compass-c0-source-typing` @ `e3c0730`.
- Wave 1/2 code, Glasshouse S1/S2, Compass C-WP-01/02 and `.impeccable/config.json` untouched; `PHASE_MAP.md` untouched; no `src/` changes; no flag default change; no migration; no `aria-sort`; no `focus=` implementation.
- `.env`/`secrets/**` never read; no API key printed.
- Not started: Wave 4 (WP-07–WP-09), WP-06 part B, WP-11.
