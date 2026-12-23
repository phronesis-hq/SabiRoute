# TBR-19 Wave 1 scope spec — honest defaults: mobile nav + Spend label/CSV

- **Status:** **Accepted (2026-12-22, owner) — Wave 1 only.** The owner's
  verbatim acceptance is recorded in `docs/planning/APPROVALS.md` under
  `TBR-19 Wave 1 scope (WP-05, WP-06 part A)`, and the §9 gate is ticked. No
  code may be written for WP-05 or WP-06 part A until the owner gives the
  separate build instruction.
- **Parent slice:** TBR-19 "Phase 15 console upgrade" (accepted 2026-12-21,
  `docs/planning/TBR-19_phase15_console_upgrade.md`).
- **Tree inspected:** working tree at `feat/operation-compass-c0-source-typing`
  @ `e3c0730` with the uncommitted WP-01 fix and C0 edits present. The task
  brief said `main` @ `d69e799`; the checkout had moved, no branch was changed
  by this draft, and both files below read the same in this tree.
- **Files cited (verified by reading this tree):**
  `web/dashboard/dashboard.js` (5,680 lines), `web/dashboard/index.html`
  (41 lines), `web/dashboard/dashboard.css` (2,007 lines),
  `tests/test_rem_wave1_console_trust.py`,
  `tests/test_phase15_dashboard_static.py`,
  `tests/test_phase15_dashboard_serving.py`,
  `scripts/phase15_a11y_tree_verify.mjs`.
- **Baseline measured before this spec:** `node --check` ok; `ruff` clean;
  186 tests pass across every test file that reads `dashboard.js`
  (including `test_phase15_dashboard_static.py`,
  `test_phase15_dashboard_serving.py`, `test_rem_wave1_console_trust.py` with
  the WP-01 gate test).

## 1. What is true today (verified)

| Area | Current state | Where |
|---|---|---|
| Shell markup | `<div class="shell">` holds `aside#rail[aria-label="Console navigation"]` and `main#stage`; no toggle button, no scrim, no drawer element | `web/dashboard/index.html:32-36` |
| Rail contents | Built by `renderRail()`: brand, route search, grouped nav links, foot stats, key form; rebuilt on state change with focus capture/restore | `dashboard.js:605-703` |
| ≤900 px layout | `.shell` becomes one column; `.rail` goes `position: static; height: auto` and stacks **above** the stage; `.rail-foot` hidden | `dashboard.css:1041-1053` |
| ≤640 px layout | Stage gutter 16 px | `dashboard.css:1055-1057` |
| Motion preference | Global `prefers-reduced-motion` rule already forces transition/animation duration to 1 ms | `dashboard.css:1060-1065` |
| Navigation model | Hash routing (`#<view-id>`); `routeFromHash()` falls back to `overview`; `boot()` listens to `hashchange` | `dashboard.js:5585-5600` |
| Usage window | Tokens panel has a server-applied window select (`all`/`1h`/`24h`/`7d`/`30d`); `usageSubtitle()` prints the server's reported window; overview "Requests per day" has an `Export CSV` button calling `exportUsageCSV()` (A8, client-side from the already-fetched daily payload) | `dashboard.js:4435-4443, 4455-4466, 5020-5045, 5087-5090` |
| Spend view | `renderSpend()` = `buildPricingPanel()` ("Price table") + `buildCostsPanel()` ("Observed spend"). Costs shows the server's `window.basis` + `rows_read` when present. **No window control, no CSV.** | `dashboard.js:2990-2993, 3004-3089` |
| Costs basis (server) | `/admin/costs` returns `window.basis = "most recent 500 settled requests"` (`COST_WINDOW_ROWS = 500`) and `rows_read`; it is a row-count window, not a time window | `src/sabiroute/api/admin.py:1049, 1110-1111` |
| CSV coverage | Only the overview daily ledger exports. No other panel exports. | `dashboard.js:5025-5045` |
| a11y harness | Headless-CDP tree dump against the served app; 18 checks; run with `PHASE15_ADMIN_KEY=… node scripts/phase15_a11y_tree_verify.mjs --url http://127.0.0.1:8099/admin/dashboard/` | `scripts/phase15_a11y_tree_verify.mjs` |

## 2. Scope — the only two work packages in this spec

| WP | Title | Why it is Wave 1 |
|---|---|---|
| WP-05 | Mobile slide-over nav | On a 390 px viewport the entire rail (brand, search, 21 links, stats, key form) renders above the stage, pushing the view off the first screen. Pure frontend fix. |
| WP-06 part A | Honest Spend window label + CSV export | Spend's window is a row count, not a time range; the label must say so. Export parity for the tables that already hold their rows client-side. No new window plumbing. |

**Explicitly out of this spec** (later waves or deferred):
- WP-06 part B — URL persistence of the usage window, window selectors on
  Spend/Latency/Requests, `/admin/costs` or `/admin/latency` window query
  parameters **[BE-check]**, provider rollup rows on Spend (design spec §3.8
  later half) → Wave 4 or its own scope.
- WP-02 navigation regroup, WP-03 Models, WP-04 request drawer, WP-07, WP-08,
  WP-09, WP-10, WP-11 → untouched.
- Any change to the 15 s poll, the endpoint map, `ENDPOINTS`, `/admin/console`
  or any backend module.

## 3. Permissions and hard constraints

- **Frontend-only.** Files touched: `web/dashboard/dashboard.js`,
  `web/dashboard/dashboard.css`, `web/dashboard/index.html` (one static
  button), and the test files named in §6. No `src/` change, no migration, no
  new dependency, no build step.
- **No write route, no flag change, no backend change.** All default-off flags
  stay off (`console.writes_enabled`, `console.playground_enabled`,
  `seat_dashboard.enabled`, `harness_plane.enabled`, `cloud_account.enabled`).
  No new admin read is added to the poll: CSV is generated from payloads
  already held in `readDisplay()`.
- **D02, TBR-14 and the Phase 20 → 58 → 59 sequence are unchanged.** This spec
  reopens nothing; the key-lifecycle write surface of TBR-14 is untouched.
- **No new browser storage.** No new `localStorage`/`sessionStorage` key; the
  menu's open state and any export state are in-memory only. (The only allowed
  `localStorage` key stays `sabiroute.mapFilter`; theme and credential keys are
  pre-existing.)
- **Read-only posture in the UI.** Neither package adds a control that mutates
  server state. The only side effect of either package is a browser file
  download generated locally.
- **No new phase number, no edit to `PHASE_MAP.md`, `APPROVALS.md` or any
  accepted document.**
- **Protected paths untouched** (`.env*`, `uv.lock`, `.github/**`, `.mcp.json`,
  `.claude/**`, `.playwright-cli/**`, `brag-output/**`,
  `reports/provider_verification.json`).
- **Uncommitted WP-01 and C0 edits stay untouched.** The WP-01 helper
  `gatedViewOff` in `dashboard.js` and any C0 changes are not edited except
  where WP-05/WP-06 must add adjacent code; no revert, no amend.

## 4. WP-05 — Mobile slide-over nav: behaviour

**Files:** `web/dashboard/index.html`, `web/dashboard/dashboard.css`,
`web/dashboard/dashboard.js`, tests.

1. **Markup (`index.html`).** Inside `.shell`, before `aside#rail`, add one
   static button `button#rail-toggle.rail-toggle[type=button]` with
   `aria-controls="rail"`, `aria-expanded="false"`, and an accessible name
   ("Navigation menu"); add one sibling `<div id="rail-scrim" class="rail-scrim"
   aria-hidden="true" hidden></div>`. Both live outside `#rail` so
   `renderRail()`'s `clear(railEl)` never removes them or resets their state.
   No inline script, no inline style.
2. **CSS (`dashboard.css`).**
   - Above 900 px: `.rail-toggle` and `.rail-scrim` are `display: none`; the
     desktop two-column shell is byte-for-byte unchanged.
   - At `max-width: 900px`: `.rail` leaves the flow — fixed, off-canvas to the
     left (`transform: translateX(-100%)`), full height, its own scroll, a
     defined width (280 px, capped at `85vw`), `visibility: hidden` while
     closed so its links leave the tab order and the accessibility tree; with
     `.rail.is-open` it slides in; `.rail-scrim` is a fixed, translucent
     backdrop shown while open; `.rail-foot` stays visible inside the panel
     (today it is hidden at ≤900 px). `.rail-toggle` is shown in the stage
     header row. Existing `prefers-reduced-motion` rule already collapses the
     transition to 1 ms; no new animation code.
   - Tokens only (`--surface`, `--bg`, `--border`, `--shadow-ambient`); no
     palette value redefined; dark and light themes both checked.
3. **JS (`dashboard.js`).**
   - One `initMobileNav()` called once from `boot()` (not from `renderRail()`,
     so the 15 s rebuild cannot double-bind or reset it). It reads
     `railEl`, `#rail-toggle`, `#rail-scrim`.
   - Open: toggle adds `.is-open` to `#rail`, sets `aria-expanded="true"`,
     unhides the scrim, focuses the first focusable element in the rail.
     Close: removes `.is-open`, sets `aria-expanded="false"`, hides the scrim,
     returns focus to the toggle.
   - Close triggers: the toggle, the scrim, `Escape` while open, picking a nav
     link (delegated on `railEl`), and a `matchMedia("(max-width: 900px)")`
     change event that crosses back above 900 px (so a resize never leaves a
     hidden open panel or a stale `aria-expanded`).
   - Focus containment: while open, `Tab` / `Shift+Tab` cycle within the rail
     (first ↔ last focusable); this trap is released on close. Focus restore
     already inside `renderRail()` is preserved.
   - No `aria-modal`, no `role="dialog"`: the panel is navigation, not a dialog;
     the stage is not `inert` (screen readers can still read it), and the
     existing `#announcer` keeps announcing poll changes.
   - No new endpoint, no new poll, no state field added to `state` that the
     poll reads.
4. **Acceptance.**
   - At 390 px: the stage title and first panel content are inside the first
     viewport; the menu button is visible and named.
   - Toggle opens the rail; `aria-expanded` flips true/false; `Escape`,
     scrim, link select and resize ≥901 px each close it and restore focus to
     the button.
   - At 1440 px: no toggle button rendered (`display: none`, not focusable),
     rail identical to today.
   - a11y tree at 390 px shows the button with `expanded: false|true` and no
     rail links reachable while closed.

## 5. WP-06 part A — Honest Spend window label + CSV export: behaviour

**Files:** `web/dashboard/dashboard.js`, `web/dashboard/dashboard.css` (button
placement only if needed), tests.

1. **Spend window label (honest, from the server).**
   - `buildCostsPanel()` keeps printing `window.basis` and `rows_read` when the
     server sends them, and now states plainly what the window is **not**:
     the caption reads e.g. `Basis: most recent 500 settled requests — a
     row-count window, not a time range (500 read).` The sentence is built
     from the payload's `window.basis` / `window.rows_read`; numbers are never
     hard-coded in the client (500 comes from the server's own text and
     `rows_read`).
   - When `window.basis` is missing, the caption says `Window basis not
     reported by the server.` — never a guessed time range.
   - The Price table panel gains no window label: it is config-derived, not
     windowed. Its subtitle already says "from config.yaml".
   - Untouched: Tokens window selector and `usageSubtitle()`, which already
     read the server's answer; overview "Requests per day" `usageWindow()`
     label and its A8 CSV. No window selector is added to Spend in part A
     (backend has no time window for `/admin/costs` — verified row-count basis;
     adding one is part B `[BE-check]`).
2. **CSV export, client-side, from payloads already held.**
   - Extract the existing `csvCell` + blob/download plumbing (`dashboard.js:5020-5045`)
     into one shared helper `downloadCSV(filename, cols, rows)` (or equivalent)
     used by `exportUsageCSV` **without changing the bytes it writes** — the
     existing A8 columns, header order, blank-for-null rule and filename
     `sabiroute-usage-<day>.csv` stay identical (pinned by a test, §6).
   - `buildCostsPanel()` gains an `Export CSV` button, placed in the panel
     head and created **only past the empty/unreachable early returns**, the
     same rule A8 uses so a file is never written from nothing. Columns:
     `deployment,requests,total_tokens,cost_usd,unknown_cost_requests`; a null
     or missing value is a blank cell, never `0`; the displayed `unknown` cost
     meaning is preserved (no summed/fabricated cost). Filename
     `sabiroute-spend-<local-day>.csv`. Toast states the row count, as A8
     does.
   - `buildPricingPanel()` gains the same button under the same rule, with
     columns `deployment,input_per_million_tokens,output_per_million_tokens`
     (the displayed `unknown` price exports as a blank cell, never 0);
     filename `sabiroute-pricing-<local-day>.csv`.
   - No CSV of request content exists anywhere and none is added: exported
     columns are the counts/prices the panel already renders.
3. **No parity claims.** Requests/Latency/Errors/Cooldowns keep their current
   fixed windows and gain no label or export in this spec.
4. **Acceptance.**
   - With a seeded costs payload: the caption names the server's basis, says
     it is a row-count window and not a time range, and shows `rows_read`.
   - Missing `window.basis` renders the "not reported" sentence, not a range.
   - With rows present each panel shows `Export CSV`; with zero rows or an
     unreachable payload no button is created.
   - Exported costs CSV for a row with unknown cost writes a blank cost cell
     and the unknown count, never `0`.
   - The A8 usage CSV output is byte-identical to before the refactor.

## 6. Tests

| Test file | Added / changed assertions |
|---|---|
| `tests/test_rem_wave1_console_trust.py` | Unchanged behaviour; still passes. |
| `tests/test_phase15_dashboard_static.py` | WP-05: `index.html` has `#rail-toggle` (`aria-controls="rail"`, `aria-expanded="false"`) and `#rail-scrim`; CSS hides the toggle above 900 px and makes `.rail` off-canvas under `max-width: 900px`; `initMobileNav()` is called from `boot()` and binds `Escape`; no `aria-modal`, no new `localStorage`/`sessionStorage` write. WP-06A: `buildCostsPanel` and `buildPricingPanel` create `Export CSV` only after their empty returns; no hard-coded `500` in the caption logic; `exportUsageCSV` still emits the same nine columns in the same order. |
| `tests/test_phase15_dashboard_serving.py` | Still passes: `index.html` / `dashboard.js` / `dashboard.css` served with existing headers; no new route. |
| New `tests/test_tbr19_wave1_scope.py` (or section in `test_phase15_dashboard_static.py`) | Pins the shared CSV helper's escaping (comma, quote, newline) and blank-for-null rule; pins that the only download triggers are the three export buttons; pins that the added code issues no `fetch`/`getJSON` call and no mutating verb. |

Commands for the gate run:
`./.venv/bin/python -m pytest -q <touched test files>` (plus the dashboard
baseline) · `./.venv/bin/ruff check .` · `./.venv/bin/mypy src` ·
`node --check web/dashboard/dashboard.js`.

## 7. Evidence to produce with the implementation

1. Pytest output for the touched files and the nine dashboard.js-reading test
   files (186 passing at time of drafting; count may only grow).
2. `ruff check` and `mypy src` clean.
3. Default-flags live harness (`SABIROUTE_P15_PORT=8099`, throwaway Postgres as
   in the Phase 15 review): **0 failed admin reads**, 21 views render, 0
   console errors.
4. `PHASE15_ADMIN_KEY=… node scripts/phase15_a11y_tree_verify.mjs --url …`:
   ≥18/18, plus checks added for the mobile toggle (`aria-expanded`, name,
   hidden-when-closed rail links at 390 px).
5. Screenshots of all views: dark + light, 1440 px and 390 px, with the 390 px
   set showing the closed stage first viewport and the open slide-over at
   least for Overview, Tokens and Spend.
6. Recorded exported CSV files (usage, spend, pricing) with their row counts
   and the unknown-cost row check.

## 8. Rollback

- Both packages are frontend-only and additive in the same three assets. A
  revert of the implementation diff restores today's behaviour exactly: no
  data migration, no server state, no flag, no stored browser value to clean
  up. If only one package is wanted, WP-06A and WP-05 touch disjoint code
  (rail/toggle vs Spend panels/CSV helper) and can be reverted independently;
  the one shared point is the CSV helper refactor, whose usage-CSV output is
  pinned byte-for-byte.

## 9. Owner gate

Ticked on acceptance 2026-12-22 (owner). The acceptance entry is in
`docs/planning/APPROVALS.md`; no implementation starts until the owner gives
the separate build instruction.

- [x] **Accept Wave 1 scope** `docs/planning/TBR-19_WAVE1_SCOPE_SPEC.md`:
      WP-05 mobile slide-over nav and WP-06 part A only.
- [x] **W1-A:** WP-05 is frontend-only; the toggle is a static button in
      `index.html`; no `role="dialog"`/`aria-modal`; rail links out of the tab
      order while closed; no new stored state.
- [x] **W1-B:** WP-06 part A is label + client-side CSV only; no window
      selector on Spend; no backend or window-parameter change; A8 usage CSV
      output unchanged; blank export cell for unknown values, never `0`.
- [x] **W1-C:** WP-06 part B (window parity, URL persistence, `/admin/costs`
      or `/admin/latency` window support) is out of this spec.
- [x] **W1-D:** Uncommitted WP-01 and C0 edits remain untouched; no branch,
      commit, merge, rebase or push without a separate owner instruction.

Approved by: owner Date: 2026-12-22 Conditions: Wave 1 only, under TBR-19 and D1–D7
