# SABIROUTE PHASE 15 — IMPLEMENTATION BLUEPRINT

- **Date:** 2026-12-21 · Status: **proposed — no implementation authorised**
- **Register:** the work packages below are UI-only unless marked **[BE]**. They need a new slice in the append-only register (suggested id **TBR-19**, owner to confirm) before any branch; this document does not create a phase number and does not edit `PHASE_MAP.md`.
- **Legacy id compatibility:** every existing hash id keeps resolving (alias table in design spec §1). Existing tests (`test_phase15_dashboard_static.py`, `test_phase15_dashboard_serving.py`, `test_phase15_console_routing_table.py`) are the regression floor: 75 + 14 pass today.

## Work packages

### WP-01 — Fix `plugins` 404 poll defect (P0)
- **Files:** `web/dashboard/dashboard.js` (`ENDPOINTS.plugins`, view gating in `renderRail`/`load`, `renderStage` guard), `tests/test_phase15_dashboard_static.py` (new assertion), optionally `src/sabiroute/api/agent_admin.py` to add `plugins_enabled` to `/admin/console`.
- **Change:** mirror the `seats` gate: when `!seatDashboardEnabled()`, skip the `plugins` nav row, route and poll; `#plugins` falls back to Overview.
- **API:** `/admin/console` (existing `seat_dashboard_enabled`).
- **Backend:** none preferred; optional `plugins_enabled` field if the gate should ever differ from seats.
- **Tests:** static test — `plugins` endpoint is only polled under the gate; runtime — default harness `1 of 22 failed` becomes `0 of 21`; a11y 18/18 unchanged.
- **Phase:** 15 (defect fix).
- **Complexity:** S. **Value:** high (default console no longer looks broken).

### WP-02 — Navigation regroup and Routes workspace (P1)
- **Files:** `dashboard.js` (`VIEWS`, `renderRail`, `routeFromHash`, `renderStage`), `dashboard.css` (rail groups, tabs), static tests.
- **Change:** replace group labels `CONSOLE`/`OBSERVE`/`TIER A` with `Overview / Traffic / Routes / Usage / Access / Configuration / Developer`; fold `routing`, `radar`, `providers`, `cooldowns`, `chains`, `tools` into one `routes` view with a tab bar backed by the same renderers; keep alias hashes; rename "Traces" → "Requests".
- **API:** unchanged (same reads, one poll cycle).
- **Tests:** every legacy hash maps to a destination; tab state in URL; a11y tree includes a named tablist; all 75+14 existing tests still pass.
- **Phase:** 15 improvement. **Complexity:** M. **Value:** high (navigation tells a story).

### WP-03 — Models view (P1)
- **Files:** `dashboard.js` (new `renderModels`), `dashboard.css`, static tests; possibly `src/sabiroute/api/admin.py` **[BE]** for a read exposing route policies (logical model → ordered deployments) and, if not already present, context window.
- **API:** `/admin/radar`, `/admin/pricing`, `/admin/tool-catalog`, `/admin/combos`, `/admin/api-endpoints` (all existing); **[BE]** `/admin/models` or extend `/admin/radar` with `logical_models`.
- **Decision needed:** client-side join vs backend read model. Recommendation: **backend read** — one authoritative ordering matching the router's policy, avoids duplicating policy logic in JS. Cost: a new read route + Pydantic model + tests; benefit: no JS policy mirroring.
- **Tests:** unit test for the new read (ordering, unknown price null not 0, capability unknown preserved); static test for `—` on unknown price; a11y check.
- **Phase:** 15 (UI) + 03/11 (read model).
- **Complexity:** M. **Value:** high.

### WP-04 — Requests detail drawer (P1)
- **Files:** `dashboard.js` (`renderTraces` → rows with focus, `openDrawer`, `#requests/<id>` routing), `dashboard.css` (drawer, sheet), tests; `scripts/phase15_a11y_tree_verify.mjs` (new checks).
- **API:** `/admin/requests?limit=50` only — fields `candidates`, `attempts`, `capability_excluded`, `level`, `latency`, tokens, cost, timestamp are in the payload (confirmed via `definitions`; row-level names to be confirmed against a seeded fixture).
- **Backend:** none unless a row lacks `candidates` detail; **[BE-check]** seed a fixture in the test harness (`phase15_browser_verify.py`) with 2–3 trace rows so the drawer is observed, not assumed.
- **Tests:** drawer opens/closes; focus returns; deep link; outcome derivation (Served / Fallback n / Failed); "no prompt or completion is stored" line present; CSV export of the filtered rows.
- **Phase:** 15 + 07 (observability surface).
- **Complexity:** M. **Value:** highest (product promise).

### WP-05 — Mobile nav (P1)
- **Files:** `dashboard.css` (≤900 px: rail off-canvas, top-bar menu button), `dashboard.js` (toggle, `aria-expanded`, focus trap in the menu, close on select/Esc), tests.
- **Tests:** 390 px capture — stage title visible within the first viewport; menu button toggles; `aria-expanded` flips; a11y check.
- **Phase:** 15. **Complexity:** S–M. **Value:** high for phone/narrow windows.

### WP-06 — Usage window and export parity (P1)
- **Files:** `dashboard.js` (`usageWindow` shared by tokens/spend/latency; URL param), `dashboard.css` (window control component reuse), tests.
- **API:** existing `/admin/usage/daily` (needs `from`/`to` query — verified required), `/admin/costs`, `/admin/latency`.
- **Backend:** **[BE-check]** whether `/admin/latency` and `/admin/costs` accept a window; if not, label the window as "last 500 settled requests" on Spend instead of pretending parity. Recommendation: label first, extend only Spend if cheap.
- **Tests:** window selection persists in URL; CSV button on Spend; label matches backend basis.
- **Phase:** 15 + 07. **Complexity:** S–M. **Value:** medium-high.

### WP-07 — Keys read-only depth (P2)
- **Files:** `dashboard.js` (`renderKeys` row expand → fetch usage/budget/rate-limit on demand), tests.
- **API:** existing `GET /admin/api-keys/{id}/usage|budget|rate-limit`.
- **Security:** only fires when a key exists; no write controls; no key material displayed.
- **Tests:** no request made while `writes_enabled=false` other than the three GETs; expanded row shows USD budget or "no budget set".
- **Phase:** 09/10 read surfaces + 15. **Complexity:** S. **Value:** medium.

### WP-08 — Provider credential/config status (P2)
- **Files:** **[BE]** new read `GET /admin/config/summary` (allowlist: provider names, env-var **names**, set/empty booleans, validation status; never values), `dashboard.js` providers tab header, tests.
- **Security:** allowlist construction; test that no env value can appear; CLAUDE.md §9 names/set/empty only.
- **Phase:** 17 (security-sensitive read) + 15. **Complexity:** S–M. **Value:** medium ("is this provider configured?").

### WP-09 — Latency percentiles/trend (P2, **[BE]**)
- **Files:** `src/sabiroute/api/admin.py` (`/admin/latency` adds p50/p95 if the tracker keeps samples; else bucket counters), `dashboard.js` columns, tests.
- **Phase:** 07 + 15. **Complexity:** M. **Value:** medium. **Prerequisite:** confirm what the latency tracker stores.

### WP-10 — Visual consistency pass (P2)
- **Files:** `dashboard.css` (lift `--text-3` on dark; sticky table headers; row focus ring; drawer tokens), `dashboard.js` (shared table builder), tests/screenshots.
- **Tests:** contrast recomputation; a11y 18/18 + new checks; visual diff of 21 views.
- **Phase:** 15. **Complexity:** S–M. **Value:** medium (clarity, accessibility headroom).

### WP-11 — Playground/Compare depth (P3, **[OWNER]**)
- Only after an explicit owner scope decision: model picker, streaming display, copy-curl, compare runner behind `console.writes_enabled`. TBR-17 / TBR-18 A7 already define the write boundaries; this WP would need a scope review and a new register row.
- **Phase:** 15 with TBR-17/TBR-18 A7. **Complexity:** M. **Value:** medium, gated.

## Backend changes summary

| Change | Why | New route? | Flag-gated? |
|---|---|---|---|
| `plugins` gate (preferred: client-side using existing `seat_dashboard_enabled`) | P0 defect | no | no |
| `GET /admin/models` (or radar extension) | authoritative logical-model → deployment order | yes, read | admin auth only |
| `GET /admin/config/summary` | provider credential status, non-secret | yes, read | admin auth only |
| `/admin/latency` p50/p95 | parity with benchmark products | extend existing | no |
| `/admin/costs` window param | align with usage window | extend existing | no |
| `plugins_enabled` in `/admin/console` | only if gates diverge | extend existing | no |

No database migrations proposed. No change to `PHASE_MAP.md`, accepted specs, `console.writes_enabled`, `cloud_account.enabled`, or protected paths.

## Test plan

| Layer | What to add |
|---|---|
| Unit (Python) | new read models (`/admin/models`, `/admin/config/summary`) — ordering, null-not-zero, allowlist secrecy |
| Static (JS) | plugins gate; alias hash map; drawer outcome derivation; CSV column order |
| Serving (Live HTTP) | default harness has zero failed reads; gated views return 404 only when called directly |
| Browser/a11y | extend `phase15_a11y_tree_verify.mjs` with A17–A22 (Models, Routes tabs, drawer, focus return, mobile menu, contrast token) |
| Visual | capture 21 views dark/light + 390 px; diff against `shots/` baseline |
| Fixture | seed request-log rows into `phase15_browser_verify.py` so Traces and the drawer are observed with data |

## Phase mapping (no new phase numbers)

| WP | Roadmap phase | Type |
|---|---|---|
| WP-01 | 15 | Phase 15 defect fix |
| WP-02, WP-03, WP-04, WP-05, WP-10 | 15 | Phase 15 improvement |
| WP-06, WP-09 | 07 (observability) + 15 | cross-phase |
| WP-07 | 09 / 10 read surfaces + 15 | cross-phase |
| WP-08 | 17 (security read) + 15 | cross-phase |
| WP-11 | 15 within TBR-17 / TBR-18 A7 | owner-gated |
| Cloud billing/budgets/account plane | 58–61 | explicitly out of scope here |
