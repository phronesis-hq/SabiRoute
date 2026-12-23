# Operation Lantern — Wave 2 ledger (2026-12-22)

Supersedes: nothing (new file; `artifacts/phase15-wave2-2026-12-22/LEDGER.md` did not exist).
Linked from: `docs/planning/OPERATION_LANTERN_ENGINEERING_BLUEPRINT.md:599` ("companion `artifacts/phase15-wave<N>-<date>/LEDGER.md`").
Owner instruction: "implement Wave 2 exactly per spec + blueprint, run the full Wave 2 gate, save evidence under `artifacts/phase15-wave2-<date>/`, record the ledger row, and STOP."

Blueprint: `docs/planning/OPERATION_LANTERN_ENGINEERING_BLUEPRINT.md` §6.3.
Scope spec: `docs/planning/TBR-19_WAVE2_SCOPE_SPEC.md` (W2-A…W2-F; §9 confirmations #1, #5, #6, #7; W2-C backend exception).
Acceptance: `docs/planning/APPROVALS.md` — "TBR-19 Wave 2 scope (WP-04, WP-03): Accepted (2026-12-22, owner)".
Branch: `feat/operation-compass-c0-source-typing` @ `e3c0730`, working tree only — no branch, commit, merge, rebase or push.

## Ledger

| WP | Wave | Scope spec accepted (APPROVALS entry, date) | Commands run (result) | Evidence paths | Gate result | Date | Status |
|---|---|---|---|---|---|---|---|
| WP-04 | 2 | `APPROVALS.md` Wave 2 entry (2026-12-22) | pytest focused 144 pass; dashboard.js-reading 214 pass; full pytest 5193 pass / 8 fail (none in Wave 2 files, see below) / 11 skip; ruff clean; mypy src clean (362 files); `node --check` ok; a11y 21/21 incl. A18; live capture 22 views × 4 combos, 0 console errors, 0 failed admin reads | `.../shots/dark-1440-traces.png`, `.../light-1440-traces.png`, `.../dark-1440-traces-drawer.png`, `.../light-1440-traces-drawer.png`, `.../dark-390-traces.png`, `.../dark-390-traces-drawer.png`, `.../a11y-tree-live-run.json`, `.../shots/live-report.json` | GATE PASS | 2026-12-22 | DONE (uncommitted, working tree) |
| WP-03 | 2 | `APPROVALS.md` Wave 2 entry (2026-12-22) | same run; `tests/test_admin_models.py` and `tests/test_tbr19_wave2_scope.py` pass; a11y A19 added; live `/admin/models` returns 7 logical models (6 routes + `reliable` combo) | `.../shots/dark-1440-models.png`, `.../light-1440-models.png`, `.../dark-1440-models-coding.png`, `.../light-1440-models-coding.png`, `.../dark-390-models.png`, `.../light-390-models.png`, `.../shots/live-report.json` | GATE PASS | 2026-12-22 | DONE (uncommitted, working tree) |
| WP-02 | 3 | — | — | — | — | — | NOT STARTED |
| WP-10 | 3 | — | — | — | — | — | NOT STARTED |
| WP-07 | 4 | — | — | — | — | — | NOT STARTED |
| WP-08 | 4 | — | — | — | — | — | NOT STARTED |
| WP-09 | 4 | — | — | — | — | — | CONDITIONAL (D5) |
| WP-11 | — | D6 | — | — | — | 2026-12-21 | DEFERRED (TBR-17/TBR-18 A7) |

## Files changed (Wave 2, working tree)

- `src/sabiroute/api/models_admin.py` — NEW, read-only. `GET /admin/models` (admin key via router-level `require_admin_key`): logical models in policy order (routes from `state.policies`, combos from `state.combos`, deployment fields from `_radar_rows`), unknown price `null` + `priced: false`, undeclared capability `"unknown"`, route wins on a name clash. No write, no cache, no persistence.
- `src/sabiroute/main.py` — mount `models_admin_router` (W2-C). Only the two Wave 2 lines in this file are mine; the S1 `tenant_admin` hunk below them is another workstream's uncommitted edit, left as found.
- `tests/test_admin_models.py` — NEW backend tests for the read.
- `web/dashboard/dashboard.js` — `ENDPOINTS.models`; WP-04: `traceOutcome` (5 rules), 9-column Traces table, `Export CSV` (11 cols, `sabiroute-requests-<day>.csv`), non-modal `role="dialog"` drawer in `#drawer-root` (Outcome / Decision / Timing / Usage and cost / Privacy), candidate rulings, non-candidate unhealthy lines, "Not in the current window." + Load more, Tab trap, Esc → focus back to row, `#traces/<id>` and `#requests/<id>` deep links, `syncDrawer()`. WP-03: `renderModels()` / `buildModelsPanel()`, vertical tablist, Arrow/Home/End, `state.modelTab` in memory, ≤640 px `<select>` swap, `Open in Routing` link (`#routing` + `data-deployment`).
- `web/dashboard/dashboard.css` — drawer, trace rows, models layout and tightening rules; no hex/rgb literals added.
- `web/dashboard/index.html` — `<div id="drawer-root"></div>` before `#announcer`; asset query `?v=17`.
- `tests/test_tbr19_wave2_scope.py` — NEW; Node-executed tests of `traceOutcome`, CSV bytes, `parseTraceQuery`, `candidateRuling`, drawer render, null price, markup contract (no `aria-modal`, no storage/fetch in the blocks).
- `tests/test_phase15_dashboard_static.py` — RETAINED set adds `"models"`.
- `scripts/phase15_a11y_tree_verify.mjs` — checks A18 (drawer) and A19 (Models tablist); `EXPECTED_CHECKS` 19 → 21.
- `scripts/phase15_browser_verify.py` — `seed_traces()` (3 rows via `REQUEST_LOG.record`); harness `main()` now loads runtime routes/combos from the repo config so `/admin/models` is populated live.
- `tests/test_phase15_a11y_tree_census.py` — in-process census app seeds the same 3 trace rows through the harness's `seed_traces()`.
- `artifacts/phase15-wave2-2026-12-22/capture-wave2.mjs` — CDP capture, 22 views × 4 combos + traces-drawer and models-coding shots; writes `shots/live-report.json`.
- `docs/planning/APPROVALS.md` — Wave 2 acceptance entry (recorded before build).
- `docs/planning/TBR-19_WAVE2_SCOPE_SPEC.md` — Status Accepted; §9 W2-A…W2-F ticked (recorded before build).

## Gate results (VERIFIED BY RUNTIME, 2026-12-22)

| Gate | Command | Result |
|---|---|---|
| Focused Wave 2 + Phase 15 dashboard tests + census | `./.venv/bin/python -m pytest -q tests/test_admin_models.py tests/test_tbr19_wave2_scope.py tests/test_phase15_dashboard_static.py tests/test_phase15_dashboard_serving.py tests/test_phase15_console_routing_table.py tests/test_rem_wave1_console_trust.py tests/test_tbr19_wave1_scope.py tests/test_pl7_t5_honesty.py tests/test_phase15_a11y_tree_census.py` | 144 passed |
| `dashboard.js`-reading tests | `./.venv/bin/python -m pytest -q $(grep -rl "dashboard.js" tests/*.py)` | 214 passed |
| Full pytest | `./.venv/bin/python -m pytest -q` | 5193 passed, 8 failed, 11 skipped. None of the 8 is in a Wave 2 file: 2 pre-existing `tests/test_harness_conformance_r2b.py` (Claude Code version drift), 5 `tests/test_schema_validators.py` (validator misses the S1 tables added by the uncommitted `security/store.py` work), 1 `tests/test_s1_sessions_and_roles.py` (uncommitted S1 test, latest edit after this build's last edit). Not caused by Wave 2; not fixed here (outside scope). |
| ruff | `./.venv/bin/ruff check web tests src scripts/phase15_browser_verify.py` | All checks passed |
| mypy | `./.venv/bin/mypy src` | Success: no issues found in 362 source files |
| JS syntax | `node --check web/dashboard/dashboard.js` | OK |
| Live harness | `scripts/phase15_browser_verify.py` on :8099, throwaway Postgres on 127.0.0.1:55433 | 22 views × 4 combos (dark/light × 1440/390), consoleErrors 0, failedAdminRequests 0; Traces shows 3 seeded rows + Export CSV; drawer title `Request trc-fallback-002` |
| a11y | `PHASE15_ADMIN_KEY=… node scripts/phase15_a11y_tree_verify.mjs --url http://127.0.0.1:8099/admin/dashboard/ --out artifacts/phase15-wave2-2026-12-22/a11y-tree-live-run.json` | 21/21 checks passed (19 baseline + A18 + A19) |

## Notes surfaced during the gate

- The capture showed "2 failures since start, avg 1306.6 ms" in the header banner: that is the harness's seeded trace rows counted in the console header, not a Wave 2 error.
- `/admin/models` first returned 6 policies with no deployments on the harness because `build_gateway_state(config=…)` (injected-config path) does not load runtime routes/combos. Fixed inside the harness `main()` (load `PolicyRegistry.from_directory(DEFAULT_ROUTES_PATH, …)` and `ComboRegistry.from_directory(DEFAULT_COMBOS_PATH, …)`); product code unchanged.
- `artifacts/phase15-wave2-2026-12-22/shots/live-report.json` capturedAt 16:49Z is the run after the final CSS tightening.
- Temp Postgres cluster `/tmp/sabiroute-p15-pg` and the harness on :8099 were stopped after capture; the ephemeral admin key file `/tmp/.p15-w2-key` was deleted.

## Untouched (confirmed by diff inspection)

- Glasshouse S0 files, S0 ledger, and the S1 workstream edits (`security/store.py`, `tests/test_s1_*.py`, `tests/test_compass_*.py`, the `tenant_admin` hunk in `main.py`) — not edited by this build.
- Wave 1 code, tests and evidence (`artifacts/phase15-wave1-2026-12-22/`) — preserved.
- WP-01 fix, C0 edits (`src/sabiroute/config/models.py`, `docs/planning/C0_SOURCE_TYPING_SCOPE_SPEC.md`), `.impeccable/config.json` — preserved, not edited by this build.
- `PHASE_MAP.md`, accepted docs, specs beyond the Wave 2 entry — not edited.
- Waves 3–4 (WP-02/07/08/09/10), WP-06 part B, WP-11 — not started.
- No flag default change, write route, or migration.
