# Operation Lantern — Wave 1 ledger (2026-12-22)

Supersedes: nothing (new file; `artifacts/phase15-wave1-2026-12-22/LEDGER.md` did not exist).
Linked from: `docs/planning/OPERATION_LANTERN_ENGINEERING_BLUEPRINT.md` §6.3 companion ledger path.
Owner instruction: "Capture evidence and record gate results in the ledger as the blueprint requires."

Blueprint: `docs/planning/OPERATION_LANTERN_ENGINEERING_BLUEPRINT.md` §6.3.
Scope spec: `docs/planning/TBR-19_WAVE1_SCOPE_SPEC.md` (W1-A…W1-D).
Acceptance: `docs/planning/APPROVALS.md` — "TBR-19 Wave 1 scope (WP-05, WP-06 part A): Accepted (2026-12-22, owner)".
Branch: `feat/operation-compass-c0-source-typing` @ `e3c0730`, working tree only — no branch, commit, merge, rebase or push.

## Ledger

| WP | Wave | Scope spec accepted (APPROVALS entry, date) | Commands run (result) | Evidence paths | Gate result | Date | Status |
|---|---|---|---|---|---|---|---|
| WP-01 | 1 (pre) | TBR-19 / D2 (2026-12-21) | pytest 106 / 186 pass; node --check ok; ruff clean | `tests/test_rem_wave1_console_trust.py:233` | static green; live re-check pending | 2026-12-22 | DONE (uncommitted) |
| WP-05 | 1 | `APPROVALS.md` Wave 1 entry (2026-12-22) | pytest targeted 124 pass; dashboard.js-reading 198 pass; full pytest 5070 pass / 2 pre-existing fail / 11 skip; ruff `web tests src` clean; mypy src clean (356 files); `node --check` ok; a11y 19/19; live harness 0 console errors, 0 failed admin reads | `artifacts/phase15-wave1-2026-12-22/shots/dark-1440-overview.png`, `.../light-1440-overview.png`, `.../dark-390-overview.png`, `.../light-390-overview.png`, `.../dark-390-overview-nav-open.png`, `.../dark-390-tokens-nav-open.png`, `.../dark-390-spend-nav-open.png`, `.../a11y-tree-live-run.json`, `.../shots/live-report.json` | GATE PASS | 2026-12-22 | DONE (uncommitted, working tree) |
| WP-06A | 1 | `APPROVALS.md` Wave 1 entry (2026-12-22) | same run; `tests/test_tbr19_wave1_scope.py` (Node-executed CSV helpers) pass; `a11y` A17 added | `artifacts/phase15-wave1-2026-12-22/shots/dark-1440-spend.png`, `.../light-1440-spend.png`, `.../dark-390-spend.png`, `.../light-390-spend.png`, `.../shots/live-report.json` | GATE PASS | 2026-12-22 | DONE (uncommitted, working tree) |
| WP-04 | 2 | — | — | — | — | — | NOT STARTED |
| WP-03 | 2 | — | — | — | — | — | NOT STARTED |
| WP-02 | 3 | — | — | — | — | — | NOT STARTED |
| WP-10 | 3 | — | — | — | — | — | NOT STARTED |
| WP-07 | 4 | — | — | — | — | — | NOT STARTED |
| WP-08 | 4 | — | — | — | — | — | NOT STARTED |
| WP-09 | 4 | — | — | — | — | — | CONDITIONAL (D5) |
| WP-11 | — | D6 | — | — | — | 2026-12-21 | DEFERRED (TBR-17/TBR-18 A7) |

## Files changed (Wave 1, working tree)

- `web/dashboard/index.html` — `button#rail-toggle` (`aria-controls="rail"`, `aria-expanded="false"`) and `div#rail-scrim` (`aria-hidden="true"`, `hidden`) in `.shell` outside `#rail`; asset query `?v=16`.
- `web/dashboard/dashboard.css` — `.rail-toggle`/`.rail-scrim` base hidden; ≤900 px rail off-canvas (`position: fixed`, `translateX(-100%)`, `visibility: hidden`, `overflow-y: auto`), `.rail.is-open` slides in; 44 px toggle; fixed scrim.
- `web/dashboard/dashboard.js` — `initMobileNav()` (called once from `boot()`, before `renderRail()`): toggle/scrim/link/Esc/media-query close, focus trap, focus return, `aria-expanded` sync, no `role="dialog"`/storage/network. `buildCostsPanel` reads `payload.by_deployment` and renders the row-count basis caption; `downloadCSV` shared helper; `exportUsageCSV` output unchanged (9 columns, `sabiroute-usage-<day>.csv`); `exportCostsCSV` (`sabiroute-spend-<day>.csv`, blank for unknown) and `exportPricingCSV` (`sabiroute-pricing-<day>.csv`, blank for null) buttons created only after each panel's empty-rows return.
- `tests/test_phase15_dashboard_static.py` — 6 new tests (WP-05 toggle/scrim, CSS off-canvas, boot wiring; WP-06A caption + `by_deployment`, export-after-empty, usage CSV contract).
- `tests/test_tbr19_wave1_scope.py` — new; Node-executed tests of the CSV helpers (escaping, unknown→blank, pricing null→blank, usage bytes, export triggers, no fetch/mutation verb).
- `tests/test_pl7_t5_honesty.py` — `test_pl7_t5_01_responsive_layout_rules_exist` updated from `position: static` to the accepted off-canvas contract.
- `scripts/phase15_a11y_tree_verify.mjs` — new check A17 (mobile nav at 390 px); `EXPECTED_CHECKS` 18 → 19.
- `artifacts/phase15-wave1-2026-12-22/capture-wave1.mjs` — CDP capture of 21 views × 4 combos + 3 nav-open shots; writes `shots/live-report.json`.

## Gate results (VERIFIED BY RUNTIME, 2026-12-22)

| Gate | Command | Result |
|---|---|---|
| Targeted Wave 1 + Phase 15 dashboard tests | `./.venv/bin/python -m pytest -q tests/test_tbr19_wave1_scope.py tests/test_phase15_dashboard_static.py tests/test_phase15_dashboard_serving.py tests/test_phase15_console_routing_table.py tests/test_rem_wave1_console_trust.py tests/test_pl7_t5_honesty.py` | 124 passed |
| `dashboard.js`-reading tests | `./.venv/bin/python -m pytest -q $(grep -rl "dashboard.js" tests/*.py)` | 198 passed |
| Full pytest baseline | `./.venv/bin/python -m pytest -q` | 5070 passed, 2 failed, 11 skipped — the 2 failures are pre-existing `tests/test_harness_conformance_r2b.py` (`test_pinned_versions_are_what_the_runners_report`, `test_claude_code_conformance_passes`) from Claude Code version drift in this environment; unrelated to the dashboard, unchanged from before Wave 1 |
| ruff | `./.venv/bin/ruff check web tests src` | All checks passed (note: `ruff check .` reports pre-existing errors in untracked scripts/dirs, not touched here) |
| mypy | `./.venv/bin/mypy src` | Success: no issues found in 356 source files |
| JS syntax | `node --check web/dashboard/dashboard.js` | OK |
| Live harness | `scripts/phase15_browser_verify.py` on :8099 with throwaway Postgres on 127.0.0.1:55433 | 21 views × 4 combos (dark/light × 1440/390), consoleErrors 0, failedAdminRequests 0, 0 views showing "admin reads failed"; toggle hidden at 1440 / shown at 390; Overview 390: stage top 56 px, title top 72 px (in first viewport) |
| a11y | `node scripts/phase15_a11y_tree_verify.mjs --url http://127.0.0.1:8099/admin/dashboard/` | 19/19 checks passed (18 baseline + A17) |

## Notes surfaced during the gate

- **Spend rows came from `itemsOf(payload)` before this change**, which ran `window`/`totals`/`definitions` objects through `toRecords` and rendered 5 fabricated rows (seen in the live harness). Fixed in scope by reading `payload.by_deployment` only; pinned by `test_tbr19_wp06a_costs_caption_is_row_count_and_built_from_payload`. `[BE-check]` not raised — the response contract is already `by_deployment`.
- In the live harness the costs ledger reports `rows_read: 0`, so Spend shows the basis caption, zero cost rows, and no costs Export button (per W1-B "zero rows → no button"). The costs export button and output are verified by the Node-executed and static tests; the pricing Export button was observed live. A populated costs ledger was not exercised live.
- Pre-existing `tests/test_pl7_t5_honesty.py` asserted `.rail { position: static; }` at ≤900 px; updated to the accepted WP-05 off-canvas contract rather than keeping stale CSS.
- Temp Postgres cluster `/tmp/sabiroute-p15-pg` and the harness on :8099 were stopped after capture.

## Untouched (confirmed by diff inspection)

- WP-01 fix hunk in `dashboard.js` and `tests/test_rem_wave1_console_trust.py` — preserved, not reverted or edited.
- C0 edits (`docs/planning/C0_SOURCE_TYPING_SCOPE_SPEC.md` etc.) — untouched.
- `APPROVALS.md`, `PHASE_MAP.md`, accepted docs, specs — not edited by this build.
- Waves 2–4 (WP-02/03/04/07/08/09/10) and WP-11 — not started.
- No backend file, flag default, write route, D02, TBR-14, or Phase 20 → 58 → 59 change.
