# Operation Lantern — engineering blueprint (Waves 1–4, WP-05 … WP-10, WP-11 deferred)

- **Status:** DRAFT — engineering blueprint for coding agents. It is **not** an accepted scope spec and grants no permission to write code. Every wave still needs its own accepted scope spec in `docs/planning/APPROVALS.md` (D1).
- **Parent:** TBR-19 "Phase 15 console upgrade" — accepted 2026-12-21 by the owner (`docs/planning/TBR-19_phase15_console_upgrade.md`, `APPROVALS.md` §"TBR-19"). D1–D7 accepted.
- **Tree inspected (start of draft, 2026-12-22):** branch `feat/operation-compass-c0-source-typing` @ `e3c0730`. The task brief said `main` @ `d69e799`; the checkout is on a feature branch. No branch was switched. Dirty tracked files: `web/dashboard/dashboard.js` (uncommitted WP-01 gate), `tests/test_rem_wave1_console_trust.py` (DSH-05 update + WP-01 test), `docs/planning/APPROVALS.md` (TBR-19 entry). Many pre-existing untracked files; none cleaned.
- **Sources read:** 10 Phase 15 docs in `docs/planning/phase15-console-upgrade/`, `TBR-19_phase15_console_upgrade.md`, `OPERATION_LANTERN_BUILD_BRIEF.md`, `TBR-19_WAVE1_SCOPE_SPEC.md`, `APPROVALS.md` (read-only), `artifacts/phase15-upgrade-2026-12-21/` (25 PNG, `shots/live-report.json`, `a11y-tree-live-run.json`, `live-capture.mjs`), and the code/harness/tests/API named below.
- **Evidence tags:** every line number below was read from the current tree. Items not proven by code are tagged `[BE-check]`; items the sources leave undecided are tagged `PROPOSED — owner confirmation needed`.

---

## 1. Verified-state register

### 1.1 Repository state

| Item | Verified value |
|---|---|
| Branch / HEAD | `feat/operation-compass-c0-source-typing` @ `e3c0730` |
| Uncommitted tracked edits | `web/dashboard/dashboard.js` (+19/-3 incl. WP-01), `tests/test_rem_wave1_console_trust.py` (+27/-2), `docs/planning/APPROVALS.md` (+41) |
| Phase 15 docs | `docs/planning/phase15-console-upgrade/SABIROUTE_PHASE15_*.md` (10 files; moved from `docs/planning/` on 2026-12-22) |
| Evidence | `artifacts/phase15-upgrade-2026-12-21/` — `shots/view-*.png` (25 PNG), `shots/live-report.json` (21 views, 0 console errors, 0 failed requests), `a11y-tree-live-run.json` (18 passed / 0 failed), `live-capture.mjs` |
| Accepted register | TBR-19 accepted 2026-12-21; D1–D7 accepted; WP-01 approved as P0 corrective fix (D2) |
| Wave 1 | `docs/planning/TBR-19_WAVE1_SCOPE_SPEC.md` drafted 2026-12-21, **Proposed** — boxes in its §9 are unticked, no Wave 1 acceptance entry in `APPROVALS.md` (last entry is TBR-19 at `APPROVALS.md:1224-1263`) |
| Wave 2–4 | No scope spec exists yet |
| `tests/test_tbr19_wave1_scope.py` | Does not exist yet (proposed by the Wave 1 spec §6) |

### 1.2 Files and sizes

| File | Lines | Role |
|---|---|---|
| `web/dashboard/index.html` | 41 | bare shell; inline theme bootstrap; `aside#rail` (`:35`), `main#stage` (`:36`), `#announcer`, `#toast` (`:39-40`); `dashboard.js?v=15` |
| `web/dashboard/dashboard.js` | 5,680 | vanilla IIFE, hash router, 15 s poll |
| `web/dashboard/dashboard.css` | 2,007 | dark-first tokens + `:root[data-theme="light"]` (`:137-170`), responsive rules |
| `src/sabiroute/api/admin.py` | 1,872 | admin reads (health, latency, usage, costs, pricing, requests, api-keys …) |
| `src/sabiroute/api/radar_admin.py` | — | `GET /admin/radar` (`:191`), `GET /admin/tool-catalog` (`:239`), router prefix `/admin`, admin-key dependency on the router (`:38-42`) |
| `src/sabiroute/api/agent_admin.py` | — | `GET /admin/console` (`:30`) returns `writes_enabled`, `playground_enabled`, `seat_dashboard_enabled` |
| `src/sabiroute/api/config_admin.py` | — | `GET /admin/config/policy` (`:24`) returns identity only (policy_name, schema_version, digest, loaded_at) — **no route table** |
| `scripts/phase15_a11y_tree_verify.mjs` | 1,070 | 18 checks (A0–A16 + Z0), CDP tree dump; usage in header `:22-24` |
| `scripts/phase15_browser_verify.py` | 98 | live harness; seeds usage/latency/health/metrics/errors only (`seed()` `:66-82`) — **no request-log rows, no API keys** |
| `scripts/phase15_console_table_probe.mjs` | 737 | static-bundle Chrome probe, scenarios `default|empty|filter|targets|greyscale` |
| `tests/test_phase15_dashboard_static.py` | 1,659 | static assertions on `index.html`/`dashboard.js`/`dashboard.css` |
| `tests/test_phase15_dashboard_serving.py` | 157 | served assets |
| `tests/test_phase15_console_routing_table.py` | 129 | routing table (14) |
| `tests/test_rem_wave1_console_trust.py` | 250 | DSH-01…DSH-08 + `test_tbr19_wp01_plugins_use_the_seat_dashboard_gate` (`:233`) |

### 1.3 Baseline measured this draft (2026-12-22)

| Command | Result |
|---|---|
| `./.venv/bin/python -m pytest -q tests/test_phase15_dashboard_static.py tests/test_phase15_dashboard_serving.py tests/test_phase15_console_routing_table.py tests/test_rem_wave1_console_trust.py` | **106 passed** |
| same pytest over every test file containing `dashboard.js` (11 files) | **186 passed** |
| `node --check web/dashboard/dashboard.js` | OK |
| `./.venv/bin/ruff check web tests src` | All checks passed |
| `./.venv/bin/mypy src` | not re-run this draft; it is a gate (§6) |

### 1.4 What the uncommitted WP-01 fix does (done, uncommitted)

| Point | Verified code |
|---|---|
| Gate helper | `gatedViewOff(id)` at `dashboard.js:3405-3407`: returns true for `"seats"` or `"plugins"` while `!seatDashboardEnabled()` (`seatDashboardEnabled()` `:3397-3399`) |
| Nav row | `renderRail()` `:645` skips gated views (was `seats` only) |
| Poll loop | `load()` `:5518` skips endpoints whose name is gated (was `seats` only); plugin route is `/dashboard/plugins` (`ENDPOINTS.plugins`, `:134`) and mounts only when `seat_dashboard.enabled` is on (TBR-19 §Why) |
| Hash route | `routeFromHash()` `:5597` rejects gated ids → falls back to `overview` |
| Plugins off-state | `buildPluginsPanel()` `:3435-3440` shows `tierEmpty(... "Plugin catalogue is off" ...)` when the gate is off |
| Test | `tests/test_rem_wave1_console_trust.py:233` `test_tbr19_wp01_plugins_use_the_seat_dashboard_gate`; DSH-05 updated (`:184-186`) |
| Not changed | no endpoint, no flag, no backend, no CSS; `ENDPOINTS.plugins` still in the map (skipped by gate) |

### 1.5 What the Wave 1 draft spec covers (TBR-19_WAVE1_SCOPE_SPEC.md, Proposed)

- WP-05 mobile slide-over nav: static `button#rail-toggle.rail-toggle[type=button][aria-controls="rail"][aria-expanded="false"]` + `div#rail-scrim.rail-scrim[aria-hidden="true"][hidden]` in `index.html` inside `.shell` before `#rail` (§4.1); CSS off-canvas ≤900 px (§4.2); `initMobileNav()` called once from `boot()` (§4.3).
- WP-06 part A: honest Spend window caption from payload `window.basis`/`rows_read` + shared `downloadCSV` helper + `Export CSV` on Costs and Pricing panels; A8 usage CSV bytes unchanged (§5).
- W1-A…W1-D gate boxes (§9) — all unticked.

### 1.6 What is still missing (today in code)

| Gap | Evidence |
|---|---|
| No toggle/scrim/drawer in shell; ≤900 px `.rail` is `position: static; height: auto` stacked above stage; `.rail-foot` hidden | `index.html:34-37`; `dashboard.css:1041-1053` |
| Spend has no CSV and the caption only echoes `window.basis` + `rows_read` without saying it is a row-count window; no caption at all when `window.basis` missing | `dashboard.js:3040-3061` (`buildCostsPanel`) |
| CSV plumbing lives only inside `exportUsageCSV` | `dashboard.js:5020-5047`; button only in `buildUsagePanel` `:5087-5090` |
| Requests table: 6 columns (Time, Level, Deployment, Status, Attempts, Latency), no row focus, no detail, no CSV | `dashboard.js:2887-2905`; `live-report.json` traces rows 0 in default harness |
| No Models view; no `GET /admin/models` | `VIEWS` `:140-174`; `grep /admin/models` → none |
| Nav groups `Console/Observe/Tier A`, title "Traces" | `dashboard.js:140-174`, `renderRail` groups `:638` |
| No `/admin/config/summary`; only `/admin/config/policy` (identity, no route table) | `config_admin.py:24`; `agent_admin.py:30` |
| `/admin/latency` returns avg + last + samples only; tracker **does** store per-model samples in memory | `latency.py:11-21`, `:65-74`; `admin.py:340-343` |
| `/admin/costs` window is row-count only, no query params | `admin.py:1052-1054, 1109-1112, 1049` |
| `/dashboard/plugins` polls 404 in captured baseline (WP-01 fix not yet in capture) | `live-report.json` every view `plugins HTTP 404`, `1 of 22 admin reads failed` |

---

## 2. Locked invariants (every run)

Copied from TBR-19, the build brief §2 and the Wave 1 spec §3. A run that breaks any of these fails its gate.

1. **Read-only console.** No new write route. TBR-14 six key-lifecycle console write routes unchanged. Write controls are **absent, not disabled**, while `console.writes_enabled` is false (TBR-14 D-08 exception only).
2. **Flags stay default-off:** `console.writes_enabled`, `cloud_account.enabled`, `seat_dashboard.enabled` (and `playground_enabled`, `harness_plane.enabled`) — no flip, no default change.
3. **Honest surfaces:** absent ≠ zero (unknown price/cost renders `—` or `unknown`, never `0`); unobserved ≠ healthy; stale values keep their **as-of** stamp; no prompt or completion is stored or displayed (`content: None`; the privacy line "No prompt or completion is stored." is stated wherever request detail is shown).
4. **Every legacy hash id keeps resolving** (existing 21 view ids); new routes are additive and back-compatible.
5. **Accessibility:** baseline 18/18 a11y-tree checks stay green plus checks added for each new surface; dark + light; 1440 px + 390 px.
6. **Vanilla JS, no new dependency, no build step**; no external fonts/assets; `dashboard.css?v=` / `dashboard.js?v=` cache-bust bumped on each shipped change.
7. **No new phase number; no edit to `PHASE_MAP.md`, `APPROVALS.md`, accepted docs, accepted specs or protected paths** (`.env*`, `uv.lock`, `.github/**`, `.mcp.json`, `.claude/**`, `.playwright-cli/**`, `brag-output/**`, `reports/provider_verification.json`). The **implementer** never edits `APPROVALS.md` — only the owner's acceptance is recorded there, append-only.
8. **Stay on the current checkout;** no branch, commit, merge, rebase or push without separate owner instruction (D7).
9. **Uncommitted WP-01 and C0 edits stay untouched** — add adjacent code only; never revert or amend.
10. **Backend reads are admin-authenticated GETs only**; secrets never in UI, logs or URLs; key material never re-shown after issuance; `/admin/config/summary` is allowlist-only: env-var **names** + set/empty booleans, never values.
11. **No new browser storage** beyond the existing keys (`sabiroute.console.admincredential` sessionStorage; `sabiroute.theme`, `sabiroute.mapFilter` localStorage). New UI state is in-memory or URL only.
12. **No new admin read enters the 15 s poll** unless the WP contract says so; one poll cycle; new on-demand reads fire only on explicit operator action.

---

## 3. Wave and dependency schedule

| Wave | WPs | Prerequisite scope spec | `APPROVALS.md` entry that unlocks it | Parallelism |
|---|---|---|---|---|
| (pre) | **WP-01** — done, uncommitted | none (D2) | TBR-19 entry exists (`APPROVALS.md:1224-1263`) | needs owner commit instruction |
| **1** — make the default console honest | WP-05, WP-06 part A | `docs/planning/TBR-19_WAVE1_SCOPE_SPEC.md` (Proposed) | append-only entry titled `## TBR-19 Wave 1 scope (WP-05, WP-06A): **Accepted (date, owner)**` quoting the §9 ticked boxes W1-A…W1-D verbatim | WP-05 and WP-06A touch disjoint code (rail/toggle vs Spend/CSV); both may run in parallel; the shared CSV helper is WP-06A's alone |
| **2** — make routing legible | WP-04, WP-03 | `docs/planning/TBR-19_WAVE2_SCOPE_SPEC.md` (**to be drafted**) — must carry the WP-04 trace fixture and WP-03 `GET /admin/models` contract below | `## TBR-19 Wave 2 scope (WP-04, WP-03): **Accepted …**` with its own ticked decision boxes | WP-04 (frontend + harness fixture) and WP-03 (backend read + view) are independent; either order |
| **3** — restructure around operator questions | WP-02, WP-10 | `docs/planning/TBR-19_WAVE3_SCOPE_SPEC.md` (**to be drafted**) | `## TBR-19 Wave 3 scope (WP-02, WP-10): **Accepted …**` | WP-10 **depends on WP-02** (same wave, sequential: WP-02 first, then WP-10) |
| **4** — depth where the data already exists | WP-07, WP-08, WP-09 (conditional D5) | `docs/planning/TBR-19_WAVE4_SCOPE_SPEC.md` (**to be drafted**); must record the D5 ruling and the D4 security review result | `## TBR-19 Wave 4 scope (WP-07, WP-08, WP-09): **Accepted …**` | WP-07 (frontend keys row), WP-08 (new read + providers header), WP-09 (latency read + columns) independent of each other; WP-09 only if D5 holds |
| **deferred** | WP-11 | none — deferred by D6 to TBR-17 / TBR-18 A7 | a separate scope review entry under TBR-17/TBR-18 A7 | not buildable here |

Rules:
- A wave starts **only after** its entry exists in `APPROVALS.md`. Drafting the spec file is not acceptance.
- Wave N+1 may be drafted while Wave N is being built but not implemented before Wave N's ledger rows are COMPLETE.
- Scope spec file paths for Waves 2–4, the entry titles above and the `TBR-19_WAVE<N>_SCOPE_SPEC.md` naming are `PROPOSED — owner confirmation needed` (the sources only fix the Wave 1 file name `docs/planning/TBR-19_WAVE1_SCOPE_SPEC.md`).
- Exception for D5: the tracker **does** store samples (§1.6, `latency.py:11-21, 65-74`), so `WP-09` is buildable under D5 without a new backend storage change; the backend change is only exposing percentiles from existing samples.

---

## 4. Per-WP build contracts

### 4.0 WP-01 — `plugins` poll gate (P0) — **DONE (uncommitted)**

- Objective: default console stops polling the unmounted `/dashboard/plugins` route.
- What is already in the tree: see §1.4. Test `test_tbr19_wp01_plugins_use_the_seat_dashboard_gate`.
- Remaining: owner commit instruction (D7); no further code. A future builder must not revert it.
- Effort: 0 (done).

---

### 4.1 WP-05 — Mobile slide-over nav (Wave 1, P1) — contract per `TBR-19_WAVE1_SCOPE_SPEC.md` §4 and W1-A

**Objective.** At ≤900 px the rail leaves the flow and becomes a slide-over opened by a menu button, so the stage starts in the first viewport at 390 px.

**Files and insertion points**

| File | Change |
|---|---|
| `web/dashboard/index.html` | Inside `.shell` (`:34`), before `aside#rail` (`:35`): add `<button class="rail-toggle" id="rail-toggle" type="button" aria-controls="rail" aria-expanded="false">Navigation menu</button>` (accessible name may come from the button text or `aria-label`; either way the name must be "Navigation menu" — verify in the tree). Add sibling `<div id="rail-scrim" class="rail-scrim" aria-hidden="true" hidden></div>`. Both **outside** `#rail` (so `renderRail()`'s `clear(railEl)` never removes them). No inline script, no inline style. Bump `dashboard.js?v=` and `dashboard.css?v=` (`:30`, `:40`). |
| `web/dashboard/dashboard.css` | Add `.rail-toggle` and `.rail-scrim` rules; inside `@media (max-width: 900px)` (`:1041-1053`) replace `position: static; height: auto` with off-canvas: `.rail { position: fixed; top: 0; left: 0; bottom: 0; width: 280px; max-width: 85vw; height: 100vh (or 100dvh fallback); transform: translateX(-100%); visibility: hidden; z-index: …; overflow-y: auto; transition: transform …; }` and `.rail.is-open { transform: translateX(0); visibility: visible; }`; `.rail-scrim` fixed inset translucent backdrop above stage / under rail, `[hidden]` respected; `.rail-foot` visible again inside the panel (remove `display: none` at `:1049`); `.rail-toggle { display: none }` above 900 px and shown ≤900 px in the stage header row. Tokens only (`--surface`/`--panel`, `--bg`/`--canvas`, `--border`, `--shadow-ambient`, `--focus-ring`); no palette redefinition; existing `prefers-reduced-motion` rule `:1060-1065` collapses the transition to 1 ms. |
| `web/dashboard/dashboard.js` | One `initMobileNav()` defined near `buildTopbar()`/`renderRail()` (`:604`) and called **once** from `boot()` (`:5602`) before `renderRail()`. Not from `renderRail()` (15 s rebuild). |
| tests | `tests/test_phase15_dashboard_static.py` (WP-05 assertions, below). |

**DOM / ARIA / URL contract**

- Toggle: `button#rail-toggle` with `aria-controls="rail"`, `aria-expanded="false"` initially, accessible name "Navigation menu". It is not inside `#rail`; `aria-label` not required if text present.
- Scrim: `div#rail-scrim[aria-hidden="true"][hidden]`; on open remove `hidden`, on close set it.
- Rail: `aside#rail[aria-label="Console navigation"]` keeps its landmark; while closed ≤900 px its links must leave the tab order and the a11y tree (`visibility: hidden` does both).
- **No** `role="dialog"`, **no** `aria-modal`, stage is not `inert`; `#announcer` keeps announcing.
- URL contract unchanged: `#<view-id>`; the existing rail link click handler (`renderRail` `:659-663`) changes hash, which triggers `hashchange` → `routeFromHash()`; the delegated link-select close listens on `railEl` in capture phase.
- Focus behaviour: open → focus first focusable element in the rail (the `#rail-search` input or first nav link; first in DOM order is deterministic); close → focus returns to `#rail-toggle`. While open, `Tab`/`Shift+Tab` cycle first ↔ last focusable inside the rail (trap released on close). `renderRail()`'s own `captureFocus()`/`restoreFocus()` (`:849-890`) is preserved.
- Close triggers: toggle click, scrim click, `Escape` while open, nav-link select (delegated on `railEl`), `matchMedia("(max-width: 900px)")` change event crossing to >900 px (never leave a hidden open panel or a stale `aria-expanded`). Esc handling must not conflict with the existing document `keydown` Esc in `boot()` (`:5615-5622`) — if the menu is open, the menu's handler closes it and the view-selection handler still runs harmlessly (or the menu handler returns first — pick one and pin it in a test).
- No new `localStorage`/`sessionStorage` key; no new state field read by the poll; no new endpoint/fetch.

**API contract.** None (frontend-only).

**Test matrix**

| File | Add / keep |
|---|---|
| `tests/test_phase15_dashboard_static.py` | `test_wp05_index_has_rail_toggle_and_scrim` (ids, `aria-controls="rail"`, `aria-expanded="false"`, `aria-hidden="true"`, `hidden`, both outside `#rail`); `test_wp05_css_hides_toggle_above_900_and_makes_rail_off_canvas` (`.rail-toggle` display none default; `max-width: 900px` block has `position: fixed`, `translateX(-100%)`, `visibility: hidden`, `.is-open`); `test_wp05_init_mobile_nav_called_once_from_boot_and_binds_escape_resize_scrim_link` (function text: `Escape`, `matchMedia`, `aria-expanded`, `focus`, no `aria-modal`, no `role="dialog"`, no `localStorage.setItem`/`sessionStorage.setItem` inside `initMobileNav`). |
| `tests/test_phase15_dashboard_serving.py` | unchanged — still green. |
| `tests/test_rem_wave1_console_trust.py` | unchanged — WP-01 test and DSH-05 still green. |
| `scripts/phase15_a11y_tree_verify.mjs` | add checks (A17+): at 390 px the toggle exists with accessible name, `expanded` false; no rail link reachable while closed; after click `expanded: true` and rail links reachable; `Escape` closes and focus returns to toggle. |

**Evidence.** §6.4 screenshots: 390 px Overview/Tokens/Spend closed (stage title in first viewport) + open slide-over; 1440 px one view shows no toggle; a11y JSON with new checks ≥ 18+3.

**Rollback.** Revert the WP-05 diff (index.html block, CSS block, `initMobileNav`, tests); no state, no backend.

**Definition of Done.** `index.html` has the toggle + scrim outside `#rail`; ≤900 px rail is off-canvas with `visibility: hidden` closed; `initMobileNav()` in `boot()` only; 5 close triggers + trap + focus restore; all new static tests green; a11y ≥ 18/18 + WP-05 checks; 390 px screenshot shows stage title in first viewport; 1440 px desktop byte-for-byte unchanged (no `.rail-toggle` rendered); dark + light both captured; `node --check`, ruff, mypy clean; ledger row.

**Effort.** S–M (~0.5 day).

---

### 4.2 WP-06 part A — Honest Spend window label + CSV export (Wave 1, P1) — contract per `TBR-19_WAVE1_SCOPE_SPEC.md` §5 and W1-B

**Objective.** Spend states that its cost window is a row count, not a time range; Costs and Pricing panels export CSV from payloads already held, with blank-for-unknown; A8 usage CSV output unchanged.

**Backend truth (verified).**
- `GET /admin/costs` (`admin.py:1052-1134`): no query params; reads `COST_WINDOW_ROWS = 500` recent settled ledger rows (`:1049, 1068-1070`); returns `window: { basis: "most recent 500 settled requests", rows_read: <n> }` (`:1109-1112`), `totals: { requests, cost_usd, unknown_cost_requests }`, `by_deployment: [{ deployment, requests, total_tokens, cost_usd (string decimal), unknown_cost_requests }]`, `unpriced_deployments: [names]`, `definitions` (`:1124-1133`). Fail-closed fallback: if `window` or `window.basis` is absent → caption "Window basis not reported by the server." — never a guessed range.
- `GET /admin/pricing` (`admin.py:1008-1043`): no query params; `count`, `priced_count`, `items: [{ deployment, input_per_million_tokens (string|null), output_per_million_tokens (string|null), priced (bool), currency: "USD" }]`, `definitions` (`:1040-1042`). Unknown price = `null`, `priced: false`.
- Window parity, URL persistence, `/admin/costs` or `/admin/latency` window query parameters are **out** of part A (W1-C).

**Files and insertion points**

| File | Change |
|---|---|
| `web/dashboard/dashboard.js` | Extract `csvCell` (`:5020-5023`) + blob/download plumbing (`:5039-5046`) into `downloadCSV(filename, cols, rows, rowNoun)` (or equivalent) used by `exportUsageCSV` (`:5025-5047`) **byte-identically** — same 9 columns, header, blank-for-null, filename `sabiroute-usage-<localDay>.csv`, toast `"<n> day rows exported"`. `buildCostsPanel()` (`:3040-3089`): caption from `window.basis` / `window.rows_read` stating row-count not time range (e.g. `Basis: most recent 500 settled requests — a row-count window, not a time range (500 read).`), built from payload values only — **no hard-coded `500`**; missing basis → `Window basis not reported by the server.`; add `Export CSV` button in the panel head **only after** the `if (!rows.length)` early return (`:3063-3067`) so zero rows/unreachable never creates it (same rule as A8 `buildUsagePanel` `:5087-5090`). `buildPricingPanel()` (`:3004-3038`): same rule after its `if (!rows.length)` early return (`:3014-3019`); no window label. Columns: costs `deployment,requests,total_tokens,cost_usd,unknown_cost_requests`; pricing `deployment,input_per_million_tokens,output_per_million_tokens`. Unknown handling: a null/missing value is a blank cell, never `0`; displayed `unknown` price/cost meaning preserved (no summed/fabricated cost). For a costs bucket that is fully unknown (`unknown_cost_requests === requests`) export a blank `cost_usd` cell (payload `cost_usd` is `"0"` in that case — the Wave 1 spec §5.4 requires a blank cost cell and the unknown count, never `0`); otherwise export the payload string. Filenames `sabiroute-spend-<localDay>.csv`, `sabiroute-pricing-<localDay>.csv`; toast states row count as A8 does. |
| `web/dashboard/dashboard.css` | only if button placement needs a rule (panel-head already hosts A8's button). |
| tests | `tests/test_phase15_dashboard_static.py` + new `tests/test_tbr19_wave1_scope.py` (or section in the static file). |

**State/unknown handling.** `readDisplay("costs")`/`readDisplay("pricing")` return `null` when unreachable → existing `tierEmpty` path, no button. `itemsOf(payload)` (`:2641`) yields rows. Numbers via `fmt` (`:359`) where displayed.

**API contract.** Reads only existing `ENDPOINTS.costs`, `ENDPOINTS.pricing` from the poll; no new fetch/getJSON.

**Test matrix**

| File | Add |
|---|---|
| `tests/test_phase15_dashboard_static.py` | `test_wp06a_costs_caption_is_row_count_and_built_from_payload` (function text has "row-count window, not a time range", "Window basis not reported", references `window.basis`/`rows_read`, no literal `500` in `buildCostsPanel`); `test_wp06a_costs_and_pricing_export_only_after_empty_returns` (button created after the `!rows.length` return in both); `test_wp06a_usage_csv_columns_and_filename_unchanged` (9 columns in order; `sabiroute-usage-`). |
| `tests/test_tbr19_wave1_scope.py` (new) | helper escaping (comma, quote, newline), blank-for-null; only three download triggers (`exportUsageCSV`, costs export, pricing export); no `fetch`/`getJSON`/mutating verb inside the added code. |
| `tests/test_rem_wave1_console_trust.py`, `test_phase15_dashboard_serving.py` | unchanged green. |

**Evidence.** Exported CSV samples (usage, spend, pricing) recorded with row counts and the unknown-cost blank cell check; a11y 18/18 unchanged; screenshots of Spend at 1440/390 dark/light showing the caption + button.

**Rollback.** Revert the diff; helper refactor is byte-pinned so reverting restores A8 output exactly.

**Definition of Done.** Caption present with seeded costs payload (`live-report.json` fixture gives `window.basis`/`rows_read`); missing basis sentence; `Export CSV` on both panels only with rows; unknown cost/price exported blank; A8 byte-identical; tests and gate green; ledger row.

**Effort.** S (~0.5 day).

---

### 4.3 WP-04 — Requests detail drawer + Outcome column + CSV (Wave 2, P1)

**Objective.** Each request row can be opened to show why a deployment was chosen: candidates, capability exclusions, attempts, latency, tokens, cost; outcome is a row-level word; rows export as CSV honouring the current filters.

**Backend truth (verified).**
- `GET /admin/requests` (`admin.py:678-731`): query `level` (`all|info|warn|error`, warn means warn and above), `since` (preset `1h|24h|7d|…` via `_SINCE_PRESETS` `:630-635` or ISO), `q` (matches `deployment`, `requested_model`, `request_id`, `failure_category` — `request_log.py:195-204`), `pause` (watermark or `now`), `before` (cursor strictly older), `limit` (1–200, default 50). Response: `level`, `since`, `q`, `pause`, `paused`, `before`, `limit`, `capacity` (`REQUEST_LOG.capacity`, default 500), `count`, `items`, `definitions` (`:716-730`: level, attempts, candidates, capability_excluded, content, pause, before).
- Row shape (`request_log.py:136-160`, `serialise` `:219-227`): `request_id`, `ts` (ISO seconds), `level`, `protocol`, `requested_model`, `deployment`, `status` (int), `surface`, `failure_category` (nullable), `prompt_tokens`, `completion_tokens`, `total_tokens` (nullable ints), `actual_cost_usd` (string decimal | **null**), `latency_ms` (int), `attempts` (**int count**, not a list), `policy` (routing policy id | null), `candidates` (list[str], policy order), `capability_excluded` (dict deployment → list[str] reason), `unhealthy` (list[str]), `selection_reason` (string | null).
- **Not in payload today:** per-attempt latency, per-candidate ruling beyond `capability_excluded`/`unhealthy`, streaming flag. Fallback: show only what the payload carries; `policy`/`selection_reason` rendered as words if present else `—`; per-attempt timing line omitted (never invented). Per-candidate ruling rule (pure frontend, no backend): winner (`deployment`) = Served/Failed; in `capability_excluded` → "capability excluded (reasons)"; in `unhealthy` → "unhealthy / held"; otherwise → "not reached / not chosen". If a candidate is both excluded and unhealthy, capability-excluded wins (shown first).
- Outcome derivation (design spec §3.4): `level === "info"` and `attempts ≤ 1` → `Served`; `level === "info"` and `attempts > 1` → `Fallback ×(attempts−1)`; `level === "warn"` or `"error"` → `Failed` (+ `failure_category` or status if present); winner null with non-empty `capability_excluded` → `Capability-excluded`; missing evidence → `—` (unknown), never a green word. **The exact `Fallback n` label format (`Fallback ×1` vs `Fallback (1)`) is `PROPOSED — owner confirmation needed`; the default is `Fallback ×n` with the word + count (never colour alone).**
- Seeded fixture **does not exist** (`scripts/phase15_browser_verify.py` `seed()` `:66-82` seeds metrics/health/latency/usage/errors only). The Wave 2 implementer must add a fixture that calls `state.request_log.record(...)` (or `REQUEST_LOG.record`) with 2–3 rows: a served first-attempt row, a fallback row (2 attempts with `candidate_deployments` and `capability_excluded_deployments`), a failed row (`status=502`, `failure_category="timeout"`), each with `actual_cost_usd=None` on one row to prove `—`. Row fields that must be set so the drawer shows candidates/exclusions: `attempts=[{"routing_policy_id": "...", "candidate_deployments": [...], "capability_excluded_deployments": {name: ["tool_use"]}, "unhealthy_deployments": [...], "selection_reason": "..."}]`. Helper `_explanation` (`request_log.py:55-95`) folds these into the row. `REQUEST_LOG` is process-local — fixture must run in the same process as the served app (the harness `main()` already builds `state`, so seed after `build_gateway_state`).
- `GET /admin/requests/recent?limit=10` (overview) is separate (`admin.py:610-624`); not changed by WP-04.

**Files and insertion points**

| File | Change |
|---|---|
| `web/dashboard/dashboard.js` | `buildTracesPanel()` (`:2803-2940`): keep filters/pause/auto-scroll/Load More; add columns `Time · Request id · Capability/Model · Outcome · Deployment · Attempts · Latency · Tokens · Cost` (replace the current 6-column table `:2887-2905`; "Level" folded into Outcome word + symbol); rows get `tabindex="0"`, `aria-label="Request <id>, <outcome>"`, Enter/Space opens; `click`/`Enter` → `openDrawer(row)`. New `openDrawer(row)` + `closeDrawer()`; new hash parsing for `#requests/<id>` and `#requests?level=…&q=…&since=…`; keep `#traces` alias resolving to the same view. Capacity line from payload `capacity`: `"Showing newest 50 of last 500 kept"` (from payload values, not hard-coded). CSV: `Export CSV` in the toolbar built after the empty return, columns `ts,request_id,level,outcome,deployment,attempts,latency_ms,total_tokens,actual_cost_usd,prompt_tokens,completion_tokens` (exact column list `PROPOSED — owner confirmation needed`; default order above), null cost → blank, filename `sabiroute-requests-<localDay>.csv`; export honours the current filters because rows are the filtered `allRows`. Copy button on request id (`copyText` `:4562` exists). Privacy line: "This is a routing trace, not a transcript. No prompt or completion is stored." |
| `web/dashboard/dashboard.css` | Drawer/sheet styles: non-modal right-side drawer ≥640 px, full-width sheet ≤640 px; `role="dialog"` (non-modal per design spec §2.3), `aria-labelledby` = request id heading; focus ring; drawer tokens (`--panel-2`, `--border`, `--shadow-ambient`). |
| `web/dashboard/index.html` | optionally one static `<div id="drawer-root"></div>` or build dynamically — keep inside `.stage`/body; no inline script. |
| `scripts/phase15_a11y_tree_verify.mjs` | new checks A22+: rows focusable and open drawer on Enter; drawer heading announces request id + outcome; `Esc` closes and focus returns to the originating row; non-modal (stage still readable). |
| `scripts/phase15_browser_verify.py` | seed 2–3 trace rows (see above) so the drawer is observed with data. |
| tests | `tests/test_phase15_dashboard_static.py` new WP-04 tests; new `tests/test_tbr19_wave2_scope.py` if the Wave 2 spec asks. |

**URL / hash contract.** `#requests/<id>` opens the drawer for that id; `#traces` stays an alias; `#requests?level=error&q=timeout&since=1h` filters (read in `routeFromHash()` `:5594` and `tracesReload`); if the id is not in the loaded page → drawer body says `"Not in the current window"` and offers Load more; opening/closing does not change the view hash beyond the id suffix; closing returns to `#traces` (or `#requests`) without page reload.

**Focus contract.** Open: focus moves to the drawer heading (tabindex=-1, `<h2>`), drawer `role="dialog"` non-modal; stage remains scrollable/readable; Tab stays within drawer while open (non-modal dialog may keep tab order inside; pin choice in test). Esc closes; focus returns to the originating row (`tr`); row `Enter` opens. Close button in drawer header.

**API contract.** None new; `/admin/requests` is the existing poll read (`ENDPOINTS.traces = "/admin/requests?limit=50"`, `:110`). `tracesPath()`/`tracesReload()` (`:2770-2789`, `:2942-2952`) build filter query. On-demand only: no new poll entry.

**Unknown/empty states.** No payload → "Traces unavailable" (existing); filtered no match → existing "No traces match these filters"; empty ring → existing "No traces"; row fields null → `—` (unknown cost `—` with "price unknown" note in drawer Usage section; token null → `—`; attempts null → `—`; `policy`/`selection_reason` null → `—`).

**Permission/security.** Read-only; content never stored/displayed; drawer shows no key, no prompt/completion; CSV has no request content; no mutating verb in added code.

**Test matrix**

| File / test name (suggested) | Assertion |
|---|---|
| `test_wp04_outcome_derives_served_fallback_failed_from_level_and_attempts` | pure function text/logic: info+1 → Served; info+n → Fallback ×(n−1); warn/error → Failed |
| `test_wp04_rows_are_focusable_and_enter_opens_drawer` | `tabindex`, keydown Enter |
| `test_wp04_hash_requests_id_and_legacy_traces_alias_resolve` | `routeFromHash` handles `#traces`, `#requests`, `#requests/<id>` |
| `test_wp04_drawer_shows_candidates_exclusions_winner_attempts_and_privacy_line` | template strings present; "No prompt or completion is stored" |
| `test_wp04_csv_columns_and_blank_cost` | column order, null cost blank |
| `test_wp04_capacity_line_uses_payload_capacity` | no hard-coded 500 |
| `tests/test_phase15_console_routing_table.py` | unchanged green |
| a11y harness | new A22+ checks pass |

**Evidence.** Seeded harness live-report with ≥2 trace rows (non-zero), screenshots of Traces list + open drawer (1440, 390, dark, light), a11y JSON ≥ 18+new, CSV sample with unknown cost blank, pytest baseline.

**Rollback.** Revert dashboard.js + css + harness + fixture + tests; no migration/server state; harness fixture is test-only.

**Definition of Done.** Seeded fixture observed in live harness; drawer opens on click/Enter; candidates/exclusions/winner/attempts shown; privacy line; outcome word per row; deep link round-trips; CSV with blank unknown; focus returns; a11y ≥ 18/18 + new; gate green; ledger row.

**Effort.** M (~1–1.5 days incl. fixture + a11y checks).

---

### 4.4 WP-03 — Models view + `GET /admin/models` (Wave 2, P1, D3 accepted)

**Objective.** One Models view answering "what logical models exist, which deployments serve them, via which provider, at what price, with what capability?"; backend read per D3: `GET /admin/models` logical model → ordered deployments.

**Backend truth (verified).**
- Existing reads a Models view could consume today: `GET /admin/radar` (`radar_admin.py:191-237`) returns `count`, `total`, `items` (one per deployment: `deployment`, `upstream_model`, `provider` (prefix of `upstream_model` before `/` or null), `status`, `observed`, `healthy`, `available`, `consecutive_failures`, `total_successes`, `total_failures`, `last_failure_class`, `cooldown_remaining_seconds`, `input_per_million_tokens`, `output_per_million_tokens`, `priced`, `currency`, `capabilities` (dict name→true/false/"unknown"), `unknown_capabilities`), `concurrency` (`_concurrency_gates` `:165-188`: `gate`, `limit`, `in_use`, one row per bounded executor, never summed), `definitions` (`:226-234`).
- `GET /admin/tool-catalog` (`:239-287`): `count`, `total`, `items` (same radar rows filtered), `available: {capability: [deployments]}`, `unknown: {capability: [deployments]}`, `definitions` (`available` = declared true; `unknown` = not declared; not an available capability).
- `GET /admin/pricing` (`admin.py:1008-1043`) per-deployment `input_per_million_tokens`, `output_per_million_tokens` (string|null), `priced`, `currency`. Prices also on radar rows.
- `GET /admin/api-endpoints` (`admin.py:380+`) alias inventory — see `ENDPOINTS.endpoints` and `buildEndpointsPanel` (`dashboard.js:4198`).
- `GET /admin/combos` (`admin.py:303-333`) combo cascades; combo files `config/combos/reliable.yaml` declare `name`, `deployments: [ordered]`, `strategy` (`priority` here), `max_attempts`.
- Route policy files `config/routes/*.yaml`: `name` (`cheap`, `coding`, `fast`, `reasoning`, `research`, `ultimate`), `deployments: [ordered]`, `strategy: measured`, `max_attempts`, optional `required_capabilities` (`coding`, `reasoning`, `chat`). These are the "logical model → ordered deployments" sources; the registry model `src/sabiroute/routing/combos.py:39` (`Combo`), policy model `src/sabiroute/policy.py:47-62` (`RoutePolicy` alias/policy/deployment; `PolicyDocument`), config `config/config.yaml` `model_list` (deployment = `model_name`, upstream = `litellm_params.model`, e.g. `sabiroute-groq` → `groq/openai/gpt-oss-120b`).
- **No `GET /admin/models` route exists** (`grep` none in `src/sabiroute`). **No logical-model grouping exists in the API today.** `GET /admin/config/policy` (`config_admin.py:24-61`) returns identity only (no route table).
- **Backend contract to add (D3):** `GET /admin/models` admin-key-protected (router-level `dependencies=[Depends(require_admin_key)]`, prefix `/admin`, same pattern as `radar_admin.py:38-42`), read-only GET, no flag, no migration. Proposed response:
  ```json
  {"count": <logical count>,
   "items": [
     {"logical_model": "<route/combo/policy name>",
      "source": "routes" | "combos" | "policies",
      "strategy": "measured" | "priority" | null,
      "max_attempts": <int|null>,
      "deployments": [
        {"order": 0, "deployment": "<name>", "upstream_model": "<model|null>", "provider": "<prefix|null>",
         "priced": true|false, "input_per_million_tokens": "<str|null>", "output_per_million_tokens": "<str|null>",
         "unknown_price": true|false, "status": "<health status>", "observed": bool, "healthy": bool|null,
         "capabilities": {"chat": true|false|"unknown", ...}, "unknown_capabilities": [...]}
      ]}
   ],
   "definitions": {"ordered": "deployments are listed in policy order", "price": "unknown price is null, never 0", "capability_unknown": "not declared is not available"}}
  ```
  `PROPOSED — owner confirmation needed` on: exact field names, whether a configuration context window appears (no context-window field exists in radar/pricing today — audit §C class 7 "not observed"; **do not invent it**: absent → omit or null, captured in `[BE-check]`), whether combos + route files both appear (default: union, `routes` first, `combos` second, dedup by name) and whether `provider` is derived from `upstream_model` prefix (`_provider_of`, `radar_admin.py:49-59`).
- **Fail-closed fallback if the read is absent in a build:** the Models view is not rendered (nav row absent) and no call is made; if the route returns 404/error, the view shows `tierEmpty` "Models read unavailable" with the endpoint named and does not flip poll state (same as any failed read — but do not add it to the poll; on-demand only). Never fabricate grouping in JS (D3 chose backend read over JS join).
- New route must be added to `ENDPOINTS.models` only if the view needs it; if added to the 15 s poll it becomes an admin read counted in "x of N admin reads failed" — that is acceptable only while the route exists on default flags. **Recommended: poll it like radar (route always mounted, admin auth only, no flag).**
- Deployments: 14 deployments over 13 prefixes in the seeded config (`live-report.json` overview rows 14; `config/models/*.yaml` 9 model entries; config has 14 deployments). Context window: not in payloads today.

**Frontend contract**

| Item | Contract |
|---|---|
| View id | `models` (`VIEWS` entry `{ id: "models", title: "Models", sub: "Logical models and deployments", group: <group per WP-02 later> }`); reachable until WP-02, which places it under the Routes group |
| `renderModels()` + `buildModelsPanel()` | new functions near `renderProviders`/`buildProvidersPanel`; `renderStage()` switch (`:901-945`) routes `models` |
| DOM | master list (`role="tablist"` with logical model tabs, or `<select>` below 640 px) + detail table (deployment · provider · upstream model · state · price in/out · capability chips Available/Unknown); price unknown → `—`; capabilities `true` → "Available", `"unknown"` → "Unknown" (never colour alone; word + symbol); row link to `#routes?tab=deployments&focus=<deployment>` (after WP-02) or `#routing` (before) |
| States | loading skeleton `aria-busy="true"`; empty "No logical models are configured" (config fact); unreachable radar/pricing/capabilities → degrade with named failure chip; 401 → existing credential-required state |
| a11y | tablist named; arrow keys move tabs; detail table labelled; each row focusable; new checks A17+ (Models tablist + tabpanel labels) |
| No write | no model editing; no secrets; read-only |

**Tests**

| File | Add |
|---|---|
| `tests/test_phase15_dashboard_static.py` | `renderModels` registered in `VIEWS`; `—` on unknown price; no hard-coded `0` for null price; tablist ARIA. |
| new `tests/test_admin_models.py` (name `PROPOSED`) | unit tests for `GET /admin/models`: logical-model grouping from `config/routes` + `config/combos`, ordered deployments preserved, unknown price `null` not `0`, capability `"unknown"` preserved, 401 without admin key, no write route. |
| `tests/test_phase15_console_routing_table.py` | legacy hash set may grow; existing 14 green. |
| a11y | new Models checks pass. |

**Evidence.** Unit test output for `/admin/models`; live harness shows Models with all defaults and a logical model with unknown price (`—`); screenshots 1440/390 dark/light; a11y JSON.

**Rollback.** Remove `models` route + `renderModels`/`buildModelsPanel` + tests; backend route file removal; no migration/flag.

**Definition of Done.** D3 read implemented and tested; view shows logical model → ordered deployments with provider, price/capability unknown preserved; every row links to Routes/deployments; a11y new checks; gate green (incl. mypy/ruff); ledger row.

**Effort.** M (~1–1.5 days; backend read + frontend view + tests).

---

### 4.5 WP-02 — Navigation regroup + Routes workspace (Wave 3, P1, pure UI)

**Objective.** Replace build-phase groups (`Console`/`Observe`/`Tier A`) with operator groups; fold `routing`, `radar`, `providers`, `cooldowns`, `chains`, `tools` into one `routes` view with tabs; keep every legacy hash resolving; rename "Traces" → "Requests".

**Frontend truth (verified).**
- Today `VIEWS` (`dashboard.js:140-174`) has 21 ids: `overview, routing, latency, errors, tokens, chains, traces, spend, cooldowns, protocol, webhooks, keys, endpoints, compare, radar, providers, flags, tools, playground, seats, plugins`; groups `Console`, `Observe`, `Tier A` (`renderRail` groups array `:638`); "Traces" title `:152`.
- `renderRail()` (`:604-700`) builds `nav-item` anchors with `data-a11y-key="nav:<id>"`, `href="#<id>"`, `aria-current="page"`; link click sets `window.location.hash` (`:659-663`); `countFor(v.id)` (`:775`); `routeFromHash()` (`:5594-5600`) matches exact `VIEWS[i].id`; `renderStage()` (`:901-945`) switches renderers (`renderRoutes`, `renderRadar`, `renderProviders`, `renderCooldowns`, `renderChains`, `buildToolCatalogPanel`, etc.).
- `hashchange` listener in `boot()` (`:5608-5612`) calls `routeFromHash(); renderRail(); renderStage();`.
- No existing `?tab=` or hash-query parsing in `dashboard.js` (`routeFromHash` strips only `#`); WP-02 must add parsing of `#routes?tab=…` and an alias redirect map.
- `test_phase15_console_routing_table.py` (14 tests) pins the routing table view behaviour; `test_phase15_dashboard_static.py` pins nav.

**Contract**

| Item | Rule |
|---|---|
| Groups | `Overview` (overview) · `Traffic` (requests, errors, latency) · `Routes` (routes [tabs: deployments, radar, providers, cooldowns, chains, capabilities] + models) · `Usage` (tokens, spend) · `Access` (keys, endpoints) · `Configuration` (flags, playground*, seats*, plugins*) · `Developer` (protocol, webhooks, compare). `*` shown only when the server flag says so (existing `gatedViewOff` / `playgroundEnabled`). |
| Views | `routes` is one view; tabs `?tab=deployments|radar|providers|cooldowns|chains|capabilities`; `traces` → title "Requests" (id may stay `traces` for alias compatibility or become `requests` — **PROPOSED — owner confirmation needed**; default: keep id `traces` and add `requests` as a new canonical hash with `traces` alias, so old bookmarks work); `models` from WP-03 placed under Routes |
| Alias hashes | `#routing` → `#routes?tab=deployments`; `#radar` → `#routes?tab=radar`; `#providers` → `#routes?tab=providers`; `#cooldowns` → `#routes?tab=cooldowns`; `#chains` → `#routes?tab=chains`; `#tools` → `#routes?tab=capabilities`; every one must resolve (redirect in `routeFromHash` via an `ALIASES` table) |
| Tabs ARIA | `role="tablist"` with accessible name ("Routes sections"); each tab `role="tab"`, `aria-selected`, `aria-controls`, arrow-key navigation; tabpanel `role="tabpanel"` `aria-labelledby`; state in URL (`?tab=`) and survives `hashchange`/reload |
| Poll | one poll cycle, same reads; tabs render from existing `readDisplay` payloads; a tab whose backend read is absent shows "not available on this gateway", never flips poll state |
| Mobile | uses WP-05 slide-over; links grouped collapsibly (header per group) — keep WP-05's toggle/scrim contract |
| Test | every legacy id maps to a destination; routing-table tests 14 green (update only where the old id legitimately moved); a11y tree named tablist + tabs; A16 "every Tier A view labelled" adapts to new views (don't regress count); no view dropped |

**Tests.** `tests/test_phase15_dashboard_static.py` — alias map, groups, tab ARIA; `tests/test_phase15_console_routing_table.py` — update expectations for folded views while keeping the table assertions; a11y harness new check for tablist + arrow keys.

**Evidence.** Screenshots of all 21 views + Routes tabs (1440/390 dark/light); live-report 21 views/0 console errors; a11y ≥ 18/18 + new; pytest baseline.

**Rollback.** Revert JS/CSS/tests; alias table removed; no server state.

**Definition of Done.** Every legacy hash resolves; tab state in URL; named tablist in a11y tree; existing 75+14 tests (or their updated fold equivalents) pass; screenshots; ledger row.

**Effort.** M (~1 day).

---

### 4.6 WP-10 — Visual consistency pass (Wave 3, P2, after WP-02)

**Objective.** Raise contrast headroom on dark, sticky table headers, row focus ring, shared table builder, drawer tokens — one table component across views.

**Truth (verified).**
- Tokens: dark `--text-3: #82827A` (`dashboard.css:18`) — computed 4.72:1 on `--panel #151513` (audit §5; design spec §4 "lift to ≥5:1"); light `--text-3: #6E6E66` (`:147`); focus ring dark `#8AB4FF` (`:57`) light `#1C4FD8` (`:169`). Palette values in `:root` (`:8-99`) and `:root[data-theme="light"]` (`:137-170`). Motion reduced rule `:1060-1065`.
- Tables: `el("table", "data")` built in many panel builders (`buildPricingPanel`, `buildCostsPanel`, `radarTable`, `routeTable`, keys, endpoints, flags, traces …); no shared builder today; no sticky headers; `routeTable` (`:2469`) is the closest.
- `--surface`/`--bg` mentioned in the Wave 1 spec are not token names in this CSS (tokens are `--canvas`, `--panel` …) — use existing token names.

**Contract.** Change tokens only in `:root`/light block (dark `--text-3` to a value ≥ 5.0:1 on `--panel`; exact hex `PROPOSED — owner confirmation needed`, e.g. `#8E8E86` from product vision §6); sticky `thead th { position: sticky; top: 0; background: var(--panel); }`; focus-visible ring token (`--focus-ring`) on `tr:focus-visible`/interactive rows; drawer tokens; extract a `dataTable(cols, rows, opts)` helper used by at least pricing/costs/traces/keys and keep existing callers' DOM equivalent (or opt-in per panel to limit churn); `aria-sort` only on columns made sortable (do not make all sortable in WP-10 unless the WP-02/WP-03 spec says). No new dependency/font.

**Tests.** Contrast recomputation in a static test (relative-luminance ratio from token literals for `--text-3` on `--panel` dark/light ≥ 4.5, dark ≥ 5.0); a11y 18/18 + new focus-ring check (A15 already covers ringless focusables — keep green); screenshots of 21 views dark/light/1440/390; visual review against `artifacts/phase15-upgrade-2026-12-21/shots/`.

**Evidence.** Contrast numbers in test output; screenshots; a11y JSON; pytest.

**Rollback.** Revert CSS/JS helper/tests.

**Definition of Done.** Contrast ≥ target; sticky headers and focus ring observed in screenshots; a11y ≥ 18/18 + new; all 21 views captured; gate green; ledger row.

**Effort.** S–M (~0.5 day).

---

### 4.7 WP-07 — Keys read-only depth (Wave 4, P2)

**Objective.** Per-key expand shows usage, budget, rate-limit read on demand; no write controls; no key material.

**Backend truth (verified).**
- `GET /admin/api-keys` (`admin.py:1326-1413`): paginated (`limit` 1–200, `offset` ≥ 0); items already include `key_id`, `project_id`, `name`, `created_at`, `revoked_at`, `lineage_id`, `allowed_models` (list|null), `rate_limit` (`{requests_per_minute, burst_capacity}`|null), `budget` (`{daily_tokens, monthly_tokens, daily_cost_usd, monthly_cost_usd}`|null), `budget_usage`; returns `items, count, limit, offset`.
- `GET /admin/api-keys/{key_id}/usage?limit=50&offset=0` (`admin.py:1731-1780`): 404 if key missing; returns `key_id, project_id, limit, offset, total, items: [{request_id, created_at, requested_alias, final_deployment, …}]`.
- `GET /admin/api-keys/{key_id}/budget` (`:1832-1853`): 404 if missing; returns `key_id, budget: {daily_tokens, monthly_tokens, daily_cost_usd (str|null), monthly_cost_usd (str|null)}|null, usage: {period: {tokens, cost_usd}}`.
- `GET /admin/api-keys/{key_id}/rate-limit` (`:1601-1618`): 404 if missing; returns `key_id, project_id, requests_per_minute|null, burst_capacity|null`.
- All four are GET, admin-auth; write routes (`POST /api-keys`, rotate, revoke, PUT/DELETE budget/rate-limit) exist behind `console_writes_enabled` (TBR-14) and are **not** called by this WP.

**Frontend contract.** `buildKeysPanel()` (`dashboard.js:3956-4026`) rows get an expand control (`button` with `aria-expanded`, `aria-controls`) **only for active keys**; on expand fire the three GETs on demand (`getJSON(path)` `:248`), cache in memory per key (session), show `Used / Limit budget (USD, reset period)`, rate limit `requests/min` + burst, recent usage count (`total`), or `No budget set` / `Not configured` when null; 404 → "Key no longer exists" (do not invent 0); errors → inline named error; no `consoleWritesEnabled()` → no write controls (existing `appendKeyWriteForm` unchanged). The existing keys list already shows budget/rate_limit from the list payload — the expand adds on-demand usage/budget/usage-period detail.

**Permission/security.** Only fires when a key exists; no key material; no write verbs; no new storage.

**Tests.** Static: expand button + on-demand fetch only for `/usage`, `/budget`, `/rate-limit` (assert no `POST/PUT/DELETE` in added code; `getJSON` only); a11y: expanded row announces state, `aria-expanded` flips; live harness key fixture (`phase15_browser_verify.py` seed one key or a test fixture) — with seeded key expanded row shows budget/rate-limit.

**Evidence.** Seeded harness with one key; screenshot Keys expanded (dark/light, 1440/390); a11y JSON; pytest.

**Rollback.** Revert JS/CSS/tests/fixture.

**Definition of Done.** With one seeded key, expanded row shows budget/rate-limit/usage; with `writes_enabled=false` no write control in DOM; on-demand only; gate green; ledger row.

**Effort.** S (~0.5 day).

---

### 4.8 WP-08 — Provider credential / config status `GET /admin/config/summary` (Wave 4, P2, D4 accepted with security review)

**Objective.** Answer "is this provider configured?" in the providers header/tab using an allowlist-only read: provider names, env-var **names**, set/empty booleans, validation status — never values.

**Backend truth (verified).**
- No `/admin/config/summary` exists. Closest: `GET /admin/config/policy` (`config_admin.py:24-61`) returns identity only; `GET /admin/feature-flags` (`flag_register`, `admin.py:521-531`) returns the flag register; `GET /admin/console` (`agent_admin.py:30-52`) returns the three booleans; `src/sabiroute/config/remote_access.py` has `DEFAULT_HOST "127.0.0.1"`, `HOST_ENV "SABIROUTE_HOST"`, `OPT_IN_ENV "SABIROUTE_ALLOW_NON_LOOPBACK_BIND"`; `config/loader.py:20` `DEFAULT_CONFIG_PATH = REPO_ROOT/"config"/"config.yaml"`; env refs in `config/models/*.yaml` are `os.environ/<NAME>` (e.g. `CEREBRAS_API_KEY`, `CLOUDFLARE_API_KEY`, `CLOUDFLARE_ACCOUNT_ID`, `COHERE_API_KEY`, `DEEPINFRA_API_KEY`, `GROQ_API_KEY`, `MOONSHOT_API_KEY`, `NVIDIA_NIM_API_KEY`, `POLLINATION_API_KEY`, `TOGETHERAI_API_KEY`); harness plane `HarnessPlaneSettings.enabled` false (`models.py:523`); `SeatDashboardSettings.enabled` false (`models.py:955+`); `PlaygroundSettings` (`:739`); `ConsoleSettings.writes_enabled` (`:691`).
- **Contract to add (D4):** `GET /admin/config/summary`, admin-key protected, GET, read-only, allowlist construction (not denylist): e.g.
  ```json
  {"providers": [{"provider": "groq", "env_var": "GROQ_API_KEY", "set": true|false}],
   "flags": {"writes_enabled": false, "playground_enabled": false, "seat_dashboard_enabled": false},
   "bind": {"host": "127.0.0.1", "non_loopback_opt_in": false},
   "config": {"path": "config/config.yaml", "loaded": true},
   "validation": "ok" | "not_available",
   "definitions": {"set": "env var name is present and non-empty; the value is never read into the response"}}
  ```
  Exact field list/names `PROPOSED — owner confirmation needed` at the Wave 4 spec; hard rules: never read/store/echo the env **value**; env-var names only; a test proving no env value can appear; security review sign-off recorded in the Wave 4 spec/APPROVALS entry (D4 condition). If no allowlist can be agreed → endpoint not built, providers header unchanged (fail closed).
- **Fail-closed fallback:** if the read is absent/404, providers tab shows no credential column (never a fake "not set" for every provider); "credential status not reported by this gateway".

**Frontend contract.** `buildProvidersPanel()` (`dashboard.js:3319+`) / providers tab header (`#routes?tab=providers` after WP-02): header row provider name · credential variable **name** · set/empty · models count · worst state; `set` true → "set", false → "empty", absent → "—"; never render an env value (even if a server bug returned one, the client displays only `provider`, `env_var`, `set`). Read is on-demand when the providers tab opens (not the 15 s poll) — or a poll read if the Wave 4 spec says; default on-demand.

**Tests.** Backend: unit tests for allowlist, `set` true/false with monkeypatched env (value never in response), 401 unauth, no write route; static: providers header renders names only, no `os.environ` value string; a11y: header table labelled.

**Evidence.** Unit tests; live harness with e.g. `GROQ_API_KEY` set/empty; screenshots providers tab; a11y JSON; pytest; security review note.

**Rollback.** Remove route + frontend header + tests; no flag/migration.

**Definition of Done.** D4 read with allowlist + tests proving no env value appears; providers header shows name + set/empty; security review recorded; gate green; ledger row.

**Effort.** S–M (~0.5–1 day).

---

### 4.9 WP-09 — Latency percentiles (Wave 4, P2, conditional D5)

**Objective.** Show p50/p95 per deployment **if** the tracker stores samples; otherwise keep "avg only" and defer.

**D5 ruling check (verified in code).** `LatencyTracker` (`src/sabiroute/monitoring/latency.py:11-74`): stores `samples: dict[str, list[float]]` in memory (and backend `append_latency`), `_observations` with timestamps; `snapshot()` (`:65-74`) returns per model `{samples: len(values), average_ms, last_ms}` only. So **samples exist** → the D5 condition holds in code today; the read just does not expose percentiles. Adding p50/p95 is a small additive backend read change, no new storage.
- **Contract to add:** extend `snapshot()`/`GET /admin/latency` (`admin.py:340-343`) with `p50_ms`, `p95_ms` computed from sorted `samples[model]`; null when samples empty; keep `average_ms`, `last_ms`, `samples` unchanged. Exact field names/quantile method (nearest-rank vs interpolation) `PROPOSED — owner confirmation needed`; default nearest-rank on sorted samples, null for empty.
- Frontend: `renderLatency()` (`dashboard.js:2593-2628`) adds columns p50 / p95 when the payload has the fields; if missing (older gateway) show `avg only` label (audit acceptance "avg only label until percentiles exist in payload"); never compute a percentile in JS from an average.
- Fail-closed fallback: payload lacks p50/p95 → columns hidden and "avg only" shown; no error.

**Tests.** Unit test on `LatencyTracker` percentiles: known samples → expected nearest-rank p50/p95; one sample → p50=p95=sample; empty → null; `admin.py` test `/admin/latency` includes fields, adds no write; static test `renderLatency` shows `avg only` when fields absent and columns when present; a11y: new table headers labelled.

**Evidence.** Unit test output; live-report latency columns; screenshots latency 1440/390 dark/light; a11y; pytest.

**Rollback.** Remove additive fields/columns/tests.

**Definition of Done.** If D5 holds: p50/p95 present with tests and UI; if the Wave 4 spec re-checks and finds D5 does not hold: keep avg-only, record deferral in ledger and APPROVALS (owner). Gate green when built.

**Effort.** M (~0.5–1 day).

---

### 4.10 WP-11 — Playground / Compare depth — **DEFERRED** by D6

- Not buildable in this blueprint. Deferred to a separate scope review under TBR-17 / TBR-18 A7; needs explicit owner scope decision and a new register row for model picker, streaming display, copy-curl, compare runner behind `console.writes_enabled`, trace → playground re-run.
- Record in the ledger as `WP-11 — DEFERRED (D6; scope review under TBR-17/TBR-18 A7)`, never as COMPLETE.

---

## 5. Shared design and layout contract

### 5.1 Component inventory (existing primitives to reuse)

| Component | Where | Contract |
|---|---|---|
| Shell | `index.html:34-37`; CSS `.shell` `:244`, `.rail` `:253`, `.stage` `:500`, `.topbar` `:508` | grid `var(--rail-w) 1fr`; rail sticky 100vh; ≤900 px rail off-canvas (WP-05) |
| Panel | `panel`, `panel-head`, `panel-title`, `panel-sub`, `freshHead` (`:1477`), `tierHead` (`:2652`), `tierEmpty` (`:2669`) | `<section aria-labelledby>`, title + sub + as-of, empty/error slot with source name |
| Table | `el("table", "data")`, `routeTable` (`:2469`), `radarTable` (`:3191`) | sticky header, numeric right-aligned, row focus (`tabindex=0`), `aria-sort` only on sortable; WP-10 extracts shared builder |
| Controls | `trace-controls`, `traceSelect` (`:2789`), `traceControl` (`:2781`), `btn`, `btn ghost`, `btn quiet`, `btn is-danger` | labelled groups, `aria-label` on groups, button text names the action |
| Map/topology | `buildTopologyPanel` (`:1621`), `buildTopoSvg` (`:1667`), `buildTopoSpine` (`:1816`), `buildMapFilter` (`:1565`) | 900 px swap ellipse → spine (`TOPO_NARROW` in `boot`) |
| Live region | `#announcer` (`index.html:39`), `announce` (`:5497`), `toast` (`:525`) | poll changes and operator actions announced; toast only for actions |
| Icons | `icon(name, size)` (`:207`) inline SVG | no external assets |
| Copy | `copyText` (`:4562`), `copyButton` (`:4582`) | `aria-label` carries the target |
| CSV | `csvCell` (`:5020`), `exportUsageCSV` (`:5025`) | WP-06A extracts `downloadCSV`; blank for null |
| Drawer (new, WP-04) | `openDrawer` / `closeDrawer` | non-modal `role="dialog"`, labelled by request id; Esc closes; focus returns to row |
| Tabs (new, WP-02/WP-03) | `role=tablist` + `role=tab` + `role=tabpanel` | arrow keys, `aria-selected`, URL `?tab=` |

State vocabulary (design spec §2.5): `serving` · `held` · `failing` · `unobserved` · `gated off` · `unreachable` · `unknown` — always word + symbol, never colour alone.

### 5.2 Theme tokens (dark default, light override)

| Token | Dark (`:root`) | Light (`:root[data-theme="light"]`) | Use |
|---|---|---|---|
| `--canvas` | `#0A0A0A` | `#FAFAF9` | page background |
| `--canvas-2` | `#0E0E0D` | `#F4F4F2` | rail |
| `--panel` / `--panel-2` / `--panel-3` | `#151513` / `#1A1A18` / `#1F1F1C` | `#FFFFFF` / `#F7F7F5` / `#EFEFEC` | panels / surfaces / raised |
| `--text` / `--text-2` / `--text-3` | `#F2F2F0` / `#A0A09A` / `#82827A` | `#121210` / `#55554E` / `#6E6E66` | text; `--text-3` lifted in WP-10 (dark ≥ 5:1) |
| `--border` / `--border-soft` | `#2E2E2A` / `#242422` | `#D8D8D2` / `#E9E9E3` | boundaries |
| `--lime` / `--cyan` / `--violet` / `--amber` / `--bad` | `#C8FF7A` / `#6FD8E8` / `#A98BF5` / `#E3A73C` / `#FF6B5E` | `#4C7A0B` / `#0E7C8C` / `#6C4FC4` / `#8A6100` / `#B42318` | accent / ok / info / warn / bad |
| `--focus-ring` | `#8AB4FF` | `#1C4FD8` | focus-visible only |
| `--shadow-ambient` | `rgba(0,0,0,0.42)` | same token family | drawers/scrims |
| `--chart-track` / `--chart-succeeded` / `--chart-failed` / `--chart-unfinished` / `--state-stale-stroke` | `#23231F` / lime / bad / amber / amber | `#E4E4DE` / … | charts |

Rules: theme via `data-theme` attribute set by the inline bootstrap (`index.html:10-28`) and `applyTheme` (`dashboard.js:557`); `prefers-color-scheme` default; manual choice stored in `sabiroute.theme` (existing; optional toggle is P3 and not in this slice). No new colour literal outside the token blocks; check every new surface in both themes (contrast ≥ AA; `--text-3` ≥ 5:1 dark after WP-10).

### 5.3 Breakpoints

| Width | Behaviour |
|---|---|
| ≥1025 | rail 232 px + stage; 2-col home rows (existing) |
| 901–1024 | rail retained; stage padding 18/24 (`dashboard.css:1037-1040`); home row stacks |
| ≤900 | rail off-canvas slide-over (WP-05); topbar single row: menu button + view title + poll badge (`buildTopbar` `:1053`); topology swaps ellipse → spine; `.rail-foot` visible inside panel |
| ≤640 | stage gutter 16 px (`:1055-1057`); tables collapse to 2-line rows; drawer full-width sheet (WP-04); Models master list → `<select>` |
| ≤380 | existing tweaks (`:1611-1616`) retained |

Mobile pattern (WP-05): toggle `button#rail-toggle[aria-controls="rail"][aria-expanded]` outside `#rail`; scrim `#rail-scrim[aria-hidden][hidden]`; rail `position: fixed; width: 280px; max-width: 85vw;` `transform: translateX(-100%)`; `visibility: hidden` closed (removes from tab order + a11y tree); `.is-open` slides in; focus trap inside rail while open; Esc / scrim / link select / resize >900 close; focus restored to toggle. No `role="dialog"`, no `aria-modal`, stage not `inert`.

### 5.4 A11y checks each new surface adds (to the 18/18 tree baseline)

Baseline checks (from `artifacts/phase15-upgrade-2026-12-21/a11y-tree-live-run.json`): A0 settled, A1 landmarks, A2 unnamed panels, A3 heading skips, A4 broken refs, A5 focusable hidden, A6 focusables named, A7 announcer, A8 theme radios, A9 stale panels, A10 gateway unreachable announcement, A11 map keyboard select, A12 pressed buttons, A13 clear selection, A14 reduced motion, A15 focus rings (56 stops, 0 ringless), A16 every Tier A view labelled, Z0 complement.

| Surface | Checks to add (naming A17+; exact ids `PROPOSED`) |
|---|---|
| WP-05 mobile menu | 390 px: toggle named + `expanded:false`; no rail link reachable when closed; after click `expanded:true` + rail links reachable; Esc closes + focus back to toggle; 1440 px: no toggle in tree |
| WP-06A Spend | caption is plain text (no ARIA role change); `Export CSV` button has accessible name; existing 18 unchanged |
| WP-04 drawer | row focus + Enter opens; drawer named by request id + outcome heading; non-modal (stage readable); Esc closes; focus returns to row; privacy line exposed |
| WP-03 Models | tablist/listbox named; tabs arrow-key navigable; detail table labelled; price/capability unknown has word + symbol |
| WP-02 Routes | `role=tablist` named "Routes sections"; every tab `aria-selected`; tabpanel labelled; legacy hashes no duplicate landmark |
| WP-10 visual | row focus ring visible on every row; `aria-sort` only where sortable; no new ringless focusables (A15 stays 0) |
| WP-07 keys | expand button `aria-expanded` flips; expanded region labelled |
| WP-08 config | providers header table labelled; "set/empty" words present |
| WP-09 latency | new column headers labelled; `avg only` word visible when percentiles absent |

---

## 6. Verification and completion protocol

### 6.1 Commands (run from repo root `"/Users/airm2/My ML Hub/SabiRoute"`, `.venv` present)

```bash
# pytest baseline (dashboard suites + touched + new)
./.venv/bin/python -m pytest -q tests/test_phase15_dashboard_static.py tests/test_phase15_dashboard_serving.py tests/test_phase15_console_routing_table.py tests/test_rem_wave1_console_trust.py <new/touched test files>

# every test that reads dashboard.js (186 at draft time; must not drop)
./.venv/bin/python -m pytest -q $(grep -rl "dashboard.js" tests/*.py)

# backend read tests (Wave 2/4)
./.venv/bin/python -m pytest -q tests/test_admin_models.py tests/test_phase15_*.py <new backend tests>

# lint/type
./.venv/bin/ruff check .
./.venv/bin/mypy src

# JS syntax
node --check web/dashboard/dashboard.js

# a11y tree (live app on 8099)
PHASE15_ADMIN_KEY=<key> node scripts/phase15_a11y_tree_verify.mjs --url http://127.0.0.1:8099/admin/dashboard/ --out artifacts/<wave>/a11y-tree-live-run.json

# live seeded harness (throwaway Postgres for the key store: run migrate, then serve)
SABIROUTE_ADMIN_KEY=<key> PYTHONPATH=src ./.venv/bin/python scripts/phase15_browser_verify.py

# static bundle probe
node scripts/phase15_console_table_probe.mjs --scenario default

# screenshots (live)
node artifacts/phase15-upgrade-2026-12-21/live-capture.mjs --url http://127.0.0.1:8099/admin/dashboard/ --key <key> --out artifacts/<wave>/shots
```

Harness notes: `phase15_browser_verify.py` uses `SABIROUTE_ADMIN_KEY` (refuses without), `SABIROUTE_P15_PORT` (default 8099), binds via `resolve_bind_host` (loopback by default); it seeds metrics/health/latency/usage/errors only today — WP-04/WP-07 need a seed extension in the harness or a test fixture. `live-capture.mjs` args `--url --key --out`; `phase15_a11y_tree_verify.mjs` args `--url --out`; Chrome path override `PHASE15_CHROME`. Throwaway Postgres details are in the Phase 15 audit (`127.0.0.1:55433`, `python -m sabiroute.migrate`).

### 6.2 Per-wave acceptance gates (TBR-19 / roadmap §Gates)

1. `pytest` for touched test files + dashboard baseline passes (106 at draft; 186 dashboard-reading tests must not drop; new tests must pass).
2. `ruff check` and `mypy src` clean.
3. Default-config live harness: **0 failed admin reads**, 21 views render, 0 console errors.
4. `scripts/phase15_a11y_tree_verify.mjs` **≥ 18/18** plus every check added for the new surfaces.
5. Screenshots of all views in **dark, light, 1440 px, 390 px** stored with the change (under `artifacts/phase15-wave<N>-<date>/shots/` — path `PROPOSED`).
6. No protected path touched; no write flag flipped; no phase number created; uncommitted WP-01/C0 edits intact.

### 6.3 COMPLETED ledger template (append to this file or a companion `artifacts/phase15-wave<N>-<date>/LEDGER.md`; never to APPROVALS)

| WP | Wave | Scope spec accepted (APPROVALS entry, date) | Commands run (result) | Evidence paths | Gate result | Date | Status |
|---|---|---|---|---|---|---|---|
| WP-01 | 1 (pre) | TBR-19 / D2 (2026-12-21) | pytest 106 / 186 pass; node --check ok; ruff clean | `tests/test_rem_wave1_console_trust.py:233` | static green; live re-check pending | 2026-12-22 | DONE (uncommitted) |
| WP-05 | 1 | `APPROVALS.md` Wave 1 entry (pending) | … | … | … | … | PENDING ACCEPTANCE |
| WP-06A | 1 | same | … | … | … | … | PENDING ACCEPTANCE |
| WP-04 | 2 | Wave 2 entry (pending) | … | … | … | … | NOT STARTED |
| WP-03 | 2 | same | … | … | … | … | NOT STARTED |
| WP-02 | 3 | Wave 3 entry (pending) | … | … | … | … | NOT STARTED |
| WP-10 | 3 | same | … | … | … | … | NOT STARTED |
| WP-07 | 4 | Wave 4 entry (pending) | … | … | … | … | NOT STARTED |
| WP-08 | 4 | same | … | … | … | … | NOT STARTED |
| WP-09 | 4 | same + D5 ruling | … | … | … | … | CONDITIONAL (D5) |
| WP-11 | — | D6 | — | — | — | 2026-12-21 | DEFERRED (TBR-17/TBR-18 A7) |

Rules:
- A WP is **COMPLETE** only when its gate evidence (§6.2) passes and is recorded in the ledger with evidence paths.
- **Operation Lantern is COMPLETE** only when every non-deferred WP (WP-01, WP-05, WP-06A, WP-04, WP-03, WP-02, WP-10, WP-07, WP-08, WP-09 or its recorded D5 deferral) is COMPLETE and WP-11 is recorded as deferred (D6).
- The **final declaration remains the owner's**, recorded in `APPROVALS.md` / `PHASE_MAP.md` by the owner, not by an implementer.
- A failed gate is never waived by the builder; stop and report.

---

## 7. Contradictions and errata (reconciled)

| # | Conflict | Source A | Source B / code | Resolution (who wins) |
|---|---|---|---|---|
| 1 | Phase 15 docs path | TBR-19, build brief, FINAL_REPORT cite `docs/planning/SABIROUTE_PHASE15_*.md` | actual `docs/planning/phase15-console-upgrade/SABIROUTE_PHASE15_*.md` (moved 2026-12-22) | **Real tree wins**: use `docs/planning/phase15-console-upgrade/`. Old path in TBR-19/brief is stale text; do not move files back. |
| 2 | Deliverables folder | Owner approval brief: `/Users/airm2/My ML Hub/SABIROUTE_PHASE15_UPGRADE_2026-12-21/` outside repo | D7 approved: `docs/planning/` + `artifacts/phase15-upgrade-2026-12-21/` | **D7 wins** (accepted). |
| 3 | Branch / HEAD | Task briefs say `main` @ `d69e799` | actual `feat/operation-compass-c0-source-typing` @ `e3c0730` with WP-01+C0 uncommitted | **Actual checkout wins**; do not switch; verify before editing. |
| 4 | `plugins` gate | Design spec §1: optional distinct `plugins_enabled` field | TBR-19/WP-01: shared `seat_dashboard_enabled`; code `gatedViewOff` `:3405-3407` (no `plugins_enabled` in `/admin/console` `agent_admin.py:45-52`) | **WP-01 / code wins**: shared gate; `plugins_enabled` is not built (gates do not diverge today). |
| 5 | WP-06 scope | Implementation blueprint + build brief WP-06: "usageWindow shared by tokens/spend/latency; URL param; `/admin/costs` window" | Wave 1 spec §2/W1-C: part A only = label + CSV; part B (window parity, URL persistence, `/admin/costs` or `/admin/latency` params) out | **Wave 1 spec wins** for Wave 1 (accepted-gate doc is more specific and later). `/admin/costs` row-count basis verified (`admin.py:1049-1112`). Part B is future scope, unscheduled. |
| 6 | WP-04 outcome "Capability-excluded" | Design spec §3.4: only when a row marks it | Row has no dedicated flag; only `capability_excluded` dict + `deployment` | Derive per §4.3 rule; where a row lacks the evidence show `Failed`/`—`, never a guess. |
| 7 | WP-04 trace fixture | Audit §6.3: "no seeded trace rows existed in the harness" | `phase15_browser_verify.py` `seed()` `:66-82` seeds no request-log rows | **Wave 2 must seed the fixture first** (build brief WP-04). |
| 8 | WP-09 D5 | D5 "only if tracker stores samples" | `LatencyTracker.samples` exists (`latency.py:11-21, 65-74`), snapshot exposes avg/last/samples only | D5 condition **holds**; small additive backend extension (percentiles from existing samples). If the Wave 4 spec re-checks and finds otherwise (e.g. memory bound), keep avg-only and defer. |
| 9 | WP-03 context window | Design spec §3.2: "context window" in detail rows | No context-window field in radar/pricing (`radar_admin.py:103-137`, `admin.py:1008-1033`); audit §C class 7 "not observed" | Show context window **only if payload carries it**; otherwise omit (do not invent). |
| 10 | WP-08 config summary fields | Design spec §3.15: bind host, config path, enabled flags, mode, auth mode present/absent | `remote_access.py` has host/opt-in env; `config_admin` identity only; `/admin/console` three flags | Build allowlist read per §4.8; exact field set `PROPOSED` at Wave 4 spec; never env values. |
| 11 | Nav group count | Build brief WP-02: "Overview / Traffic / Routes / Usage / Access / Configuration / Developer" (7 incl. Overview) | Roadmap "six groups"; design spec §1 has 7 rows incl. Overview | Same layout; treat `Overview` as its own group (7 labels), pin in WP-02 tests. |
| 12 | "Seats" group placement | Vision: Seats/Plugins under Developer; design spec §1: Seats/Plugins under Configuration | — | **Design spec §1 wins** (page spec authoritative): Configuration group. |
| 13 | CSS token names | Wave 1 spec §4.2: tokens `--surface`, `--bg`, `--border`, `--shadow-ambient` | `dashboard.css` has `--canvas`, `--panel`, `--border`, `--shadow-ambient`; no `--surface`/`--bg` | **Real CSS wins**: use `--canvas`/`--panel`; the spec's names are aliases to existing tokens (do not add a parallel token set). |
| 14 | a11y check numbering | Implementation blueprint: "A17–A22 (Models, Routes tabs, drawer, focus return, mobile menu, contrast token)" | Harness has A0–A16 + Z0; checks are added by id via `results.push({id,…})` | Numbering is `PROPOSED`; keep 18 baseline + add per surface (§5.4). |
| 15 | Dashboard.js line count | Audit/FINAL_REPORT: 5,667 lines; brief: ~5.6k | actual 5,680 (after WP-01 +19) | **Actual tree wins**; citations here use 5,680 lines. |
| 16 | "21 views" reachable | All sources: 21 views declared; 20 reachable default flags (seats gated) | `VIEWS` `:140-174` has 21 entries; `live-report.json` captured 21 view keys (seats rendered Overview) | **Actual behaviour after WP-01**: both `seats` and `plugins` gated → 19 reachable by default, 21 with flags on; a11y "every Tier A view" count adjusts with WP-02. |
| 17 | CSS breakpoint citations | Wave 1 spec cites `dashboard.css:1041-1053` etc. | verified: `:1041-1053` ≤900 block; `:1037-1040` ≤1024; `:1055-1057` ≤640; `:1060-1065` reduced motion; `:1611-1616` ≤380 | Verified — citations valid. |
| 18 | `test_tbr19_wave1_scope.py` existence | Wave 1 spec §6 names it | file does not exist (to be created by the Wave 1 implementer) | **Create** it in Wave 1; until then "new" in the spec means to be added. |
| 19 | Wave 1 approval status | TBR-19 header: "each wave still needs its own accepted scope spec" | `APPROVALS.md` has no Wave 1 entry | **Not yet accepted**; no implementation until the entry exists. |
| 20 | Owner approval brief D7 wording | "nine deliverables" | Ten Phase 15 docs exist (`SABIROUTE_PHASE15_*`: 10) | Count typo; all 10 live in `docs/planning/phase15-console-upgrade/`. |
| 21 | Roadmap "not on roadmap" vs WP-08 | Roadmap: "config editing from browser" out | Design spec §3.15 + D4: read-only non-secret config summary | **Read-only summary allowed** (D4); editing stays out. |
| 22 | WP-10 `aria-sort`/sortable columns | Design spec §2.2 mentions sortable numeric columns | Today no table has sort controls; WP-10 scope is visual consistency | Keep `aria-sort` only where a table is actually made sortable; do not imply sorting that does not exist (honest UI). |

---

## 8. Coding-agent execution protocol

### 8.1 Kickoff card (paste at the start of every run)

```
OPERATION LANTERN — builder kickoff
Goal: build the named WP(s) of the accepted wave to COMPLETED with gate evidence.
Invariants: read-only console; no new write route; TBR-14 unchanged; console.writes_enabled /
  cloud_account.enabled / seat_dashboard.enabled stay default-off; absent != zero (unknown price
  renders —), unobserved != healthy, as-of on stale, no prompt/completion stored; legacy hash ids
  resolve; a11y >= 18/18 + new checks; dark+light; 1440+390; vanilla JS, no new dep, no build step;
  no new phase number; never edit PHASE_MAP.md, APPROVALS.md or accepted docs; stay on current
  branch; no commit/merge/rebase/push without owner instruction; leave uncommitted WP-01/C0 edits.
Wave order: WP-01 (done) -> Wave 1 WP-05, WP-06A -> Wave 2 WP-04, WP-03 -> Wave 3 WP-02, WP-10
  -> Wave 4 WP-07, WP-08, WP-09 (conditional D5) -> WP-11 deferred (D6).
Gates: pytest (106 baseline; 186 dashboard-reading tests; new) | ruff check | mypy src |
  live harness 0 failed admin reads, 0 console errors | a11y >= 18/18 + new | screenshots
  dark/light 1440/390 | no protected path touched / no flag flipped / no phase number.
Commands: see blueprint section 6.1. Stop at any unaccepted gate. Write evidence. Never edit accepted docs.
```

### 8.2 Read order (compact)

1. `docs/planning/OPERATION_LANTERN_ENGINEERING_BLUEPRINT.md` (this file) §1–§6, §8.
2. `docs/planning/TBR-19_phase15_console_upgrade.md` (TBR-19 + D1–D7).
3. `docs/planning/TBR-19_WAVE<N>_SCOPE_SPEC.md` for the wave being built — **must** be accepted in `APPROVALS.md`.
4. `docs/planning/APPROVALS.md` §"TBR-19" (read-only) and the Wave N entry.
5. Only the per-WP section(s) of this blueprint (§4.x) plus the design spec pages it cites: `docs/planning/phase15-console-upgrade/SABIROUTE_PHASE15_DASHBOARD_DESIGN_SPEC.md` §2–§5, and the tests/scripts named.
6. The code files the WP touches (table in each §4.x).
7. Do **not** re-read the research/comparison/vision docs to build; they are background.

### 8.3 One wave at a time

- Start a wave only when its `APPROVALS.md` entry exists. Verify by reading the file's tail; do not trust a summary.
- Run `git branch --show-current`, `git rev-parse --short HEAD`, `git status --short` and record them in the ledger.
- Build WPs in the wave order; parallel WPs only where §3 marks them independent and they touch disjoint files (WP-05 ∩ WP-06A = none; WP-04 ∩ WP-03 = none).
- Each WP: implement → run its test matrix → run its evidence commands → append a ledger row → stop.
- Any failing gate, missing backend capability, or ambiguity marked `PROPOSED — owner confirmation needed` → **stop** and report; do not invent behaviour, do not flip a flag, do not add a dependency.
- Evidence goes to `artifacts/phase15-wave<N>-<YYYY-MM-DD>/` (`PROPOSED` path) alongside the existing `artifacts/phase15-upgrade-2026-12-21/` baseline; the baseline is never overwritten.
- Never modify: `docs/planning/APPROVALS.md`, `docs/planning/PHASE_MAP.md`, any accepted spec, the Phase 15 docs, `artifacts/phase15-upgrade-2026-12-21/`, or the uncommitted WP-01/C0 hunks.
- If a WP must deviate from this blueprint because the real tree differs, record the deviation in the ledger with the `file:line` proof and stop for owner review; do not silently amend accepted docs.

---

## 9. Open `[BE-check]` and owner items

| # | Item | Tag | Owner of the check |
|---|---|---|---|
| 1 | Wave 2–4 scope spec file names and `APPROVALS.md` entry titles | `PROPOSED — owner confirmation needed` | owner |
| 2 | `GET /admin/models` exact response shape, `routes`+`combos` union, provider field, context-window omission | `PROPOSED — owner confirmation needed` | owner + backend |
| 3 | WP-04 outcome label format (`Fallback ×n`), CSV column list, `#requests/<id>` + `#requests?...` query grammar | `PROPOSED — owner confirmation needed` | owner |
| 4 | WP-04 fixture rows: exact `attempts` dict shape accepted by `_explanation` (`request_log.py:55-95`) and seeding path in `phase15_browser_verify.py` | `[BE-check]` | builder (verify with a unit test of `REQUEST_LOG.record`) |
| 5 | `GET /admin/config/summary` allowlist fields + security review sign-off (D4) | `PROPOSED — owner confirmation needed` + `[BE-check]` | owner security review before code |
| 6 | WP-09 percentile field names / quantile method; re-confirm D5 against `latency.py` memory bound | `PROPOSED — owner confirmation needed` | owner + backend (D5 holds in code today) |
| 7 | WP-06 part B (window parity, URL persistence, `/admin/costs` `/admin/latency` window params) | out of Wave 1 (W1-C); no spec yet | owner (future scope) |
| 8 | WP-02 view id for Requests (`traces` vs `requests`) and alias handling | `PROPOSED — owner confirmation needed` | owner |
| 9 | WP-10 dark `--text-3` hex target (≥ 5:1; e.g. `#8E8E86`) | `PROPOSED — owner confirmation needed` | owner |
| 10 | Evidence folder naming `artifacts/phase15-wave<N>-<date>/` | `PROPOSED — owner confirmation needed` | owner |
| 11 | WP-11 scope + register row under TBR-17 / TBR-18 A7 | deferred by D6 | owner |
| 12 | Uncommitted WP-01/C0 commit instruction and branch choice (`feat/operation-compass-c0-source-typing` vs `main`) | owner decision (D7) | owner |

---

*SabiRoute decides. LiteLLM executes. Evidence guides the path.*
