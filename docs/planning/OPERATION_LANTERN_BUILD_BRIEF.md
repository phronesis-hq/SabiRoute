# Operation Lantern — design & build brief (DRAFT)

**Operation:** Operation Lantern — SABIROUTE Phase 15 Dashboard Competitor Reverse Engineering, Product Synthesis & Implementation Mission
**Register:** TBR-19, accepted 2026-12-21 (owner; D1–D7). This brief is a design/build index for handoff; it is **not** an accepted scope spec. Each wave still needs its own accepted scope spec in `docs/planning/APPROVALS.md` before any code (D1).
**Status:** DRAFT (2026-12-21) — prepared for dev.design → builder handoff. No new decisions.
**Basis:** `docs/planning/SABIROUTE_PHASE15_*.md` (10 documents), `docs/planning/TBR-19_phase15_console_upgrade.md`, `artifacts/phase15-upgrade-2026-12-21/` (25 screenshots, `live-report.json`, `a11y-tree-live-run.json`, `live-capture.mjs`).

## 1. Tech stack (fixed — no new dependency, no build step)

| Layer | What | Where |
|---|---|---|
| Console | vanilla JS single-page app, hash routing, 21 views | `web/dashboard/dashboard.js` (~5.6k lines), `dashboard.css`, `index.html` |
| Backend reads | FastAPI read endpoints (existing admin routers) | `src/sabiroute/api/*.py` |
| Runtime | Python ≥3.11 <3.14, FastAPI, Pydantic v2 | `pyproject.toml` |
| Tests | pytest (dashboard baseline 75 + routing 14), `ruff`, `mypy src` | `tests/test_phase15_*.py`, `tests/test_rem_wave1_console_trust.py` |
| Live / visual | CDP a11y harness (node), browser/flight harness, live FastAPI run | `scripts/phase15_a11y_tree_verify.mjs`, `phase15_browser_verify.py`, `phase15_console_table_probe.mjs` |

## 2. Global invariants (every run)

- Read-only console. No new write route. TBR-14 six key-lifecycle console write routes unchanged; `console.writes_enabled`, `cloud_account.enabled`, `seat_dashboard.enabled` stay default-off.
- Honest surfaces: absent ≠ zero (unknown price renders `—`), unobserved ≠ healthy, as-of on stale values, "no prompt or completion is stored".
- Every legacy hash id keeps resolving; accessibility baseline 18/18 plus checks added for new surfaces; dark + light; 1440 px + 390 px.
- No new phase number; implementer does not edit `PHASE_MAP.md`, `APPROVALS.md` or any accepted doc; stay on `main`; branch/commit only on owner instruction; no merge, rebase or push.

## 3. Runs

| Run | Wave | Design spec (§) | Priority | Status / gate |
|---|---|---|---|---|
| WP-01 | 1 | §3.14 Seats/Plugins | P0 | **Done** in working tree (uncommitted): shared `gatedViewOff(id)` gates `seats` + `plugins` in rail, poll loop, hash routing and Plugins off-state; tests updated. Needs commit instruction |
| WP-05 | 1 | §4 Responsive | P1 | Next — Wave 1 scope spec acceptance |
| WP-06 | 1 | §3.8 Spend | P1 | Next (part A only: honest window label + CSV); `[BE-check]`; part B parity after |
| WP-04 | 2 | §3.4 Requests + §2.3 Drawer | P1 | Needs scope spec; seed trace fixture first (`[BE-check]`) |
| WP-03 | 2 | §3.2 Models | P1 | Needs scope spec; D3 backend read `GET /admin/models` approved |
| WP-02 | 3 | §1 Navigation | P1 | Needs scope spec; pure UI |
| WP-10 | 3 | §2 Components, §4 Theme | P2 | After WP-02; same wave |
| WP-07 | 4 | §3.9 Keys | P2 | Needs scope spec; seeded key |
| WP-08 | 4 | §3.15 Config summary | P2 | Needs scope spec; D4 allowlist read + security review |
| WP-09 | 4 | §3.6 Latency | P2 | Conditional — only if D5 holds (tracker stores samples); else keep "avg only" and defer |
| WP-11 | — | §3.11 / §3.12 | P3 | **Deferred** by D6 to TBR-17 / TBR-18 A7; not in this slice |

## 4. Per-run engineering brief

### WP-01 — `plugins` poll gate (P0) — DONE (uncommitted)
- Files: `web/dashboard/dashboard.js`, `tests/test_rem_wave1_console_trust.py`.
- Change: `gatedViewOff(id)` returns true for `seats` and `plugins` while `seat_dashboard_enabled` is not true; applied in `renderRail`, `load`, `routeFromHash`, `buildPluginsPanel`.
- Evidence: `test_tbr19_wp01_plugins_use_the_seat_dashboard_gate`; DSH-05 updated; default harness 0 failed admin reads.

### WP-05 — Mobile slide-over nav (P1)
- Files: `dashboard.css` (≤900 px: rail off-canvas, top-bar menu button), `dashboard.js` (toggle, `aria-expanded`, focus trap, close on select / Esc), static tests.
- Acceptance: 390 px capture shows stage title in first viewport; toggle and `aria-expanded` flip; a11y check added.

### WP-06 — Usage window honesty + CSV (P1, part A only)
- Files: `dashboard.js` (`usageWindow` shared by tokens/spend/latency, URL param `window=all|7d|30d`), `dashboard.css`, tests.
- API: existing `/admin/usage/daily` (from/to), `/admin/costs`, `/admin/latency`.
- `[BE-check]`: whether `/admin/costs` accepts a window — if not, Spend shows "last 500 settled requests" rather than claiming parity. CSV button on Spend; label matches backend basis.

### WP-04 — Requests detail drawer (P1)
- Files: `dashboard.js` (rows focusable, `openDrawer`, `#requests/<id>` routing, outcome column, CSV of filtered rows), `dashboard.css` (drawer/sheet), `scripts/phase15_a11y_tree_verify.mjs`, harness fixture.
- API: `/admin/requests?limit=50` — fields `candidates`, `attempts`, `capability_excluded`, `level`, `latency`, tokens, cost, timestamp (row names to confirm against seeded fixture).
- Behaviour: outcome derivation Served / Fallback n / Failed; focus returns on close; "no prompt or completion is stored" line; seed 2–3 trace rows in `phase15_browser_verify.py` first.

### WP-03 — Models view (P1)
- Files: `dashboard.js` (`renderModels`), `dashboard.css`, tests; `[BE]` `GET /admin/models` (D3 approved): logical model → ordered deployments, context window, unknown price null not 0.
- Shows all 14 deployments over 13 prefixes; `—` on unknown price; capability unknown preserved; a11y check.

### WP-02 — Navigation regroup + Routes workspace (P1)
- Groups: Overview / Traffic / Routes / Usage / Access / Configuration / Developer; fold `routing`, `radar`, `providers`, `cooldowns`, `chains`, `tools` into `#routes?tab=deployments|radar|providers|cooldowns|chains|capabilities`; alias hashes retained; "Traces" → "Requests".
- Acceptance: every legacy hash maps; tab state in URL; named tablist in a11y tree; 75+14 tests pass.

### WP-10 — Visual consistency pass (P2)
- Files: `dashboard.css` (raise `--text-3` on dark, sticky table headers, row focus ring, drawer tokens), `dashboard.js` (shared table builder).
- Acceptance: contrast recomputation; a11y 18/18 + new checks; screenshots of 21 views dark/light/1440/390.

### WP-07 — Keys read-only depth (P2)
- Files: `dashboard.js` (`renderKeys` row expand → on-demand fetch).
- API (existing): `GET /admin/api-keys/{id}/usage`, `/budget`, `/rate-limit`. Only fires when a key exists; no write controls; no key material shown; USD budget or "no budget set".

### WP-08 — Provider credential status (P2, D4)
- Files: `[BE]` new read `GET /admin/config/summary` — allowlist only: provider names, env-var **names**, set/empty booleans, validation status; never values; subject to security review. `dashboard.js` providers tab header; tests proving no env value can appear.

### WP-09 — Latency percentiles (P2, conditional D5)
- Files: `[BE]` `src/sabiroute/api/admin.py` (`/admin/latency` adds p50/p95 only if the tracker keeps samples; else bucket counters), `dashboard.js` columns.
- If D5 does not hold: keep "avg only", defer.

### WP-11 — Playground / Compare depth (P3, deferred)
- Only after explicit owner scope review under TBR-17 / TBR-18 A7 (D6): model picker, streaming display, copy-curl, compare runner behind `console.writes_enabled`.

## 5. Wave acceptance gates (TBR-19)

1. `pytest` touched test files + dashboard baseline passes.
2. `ruff check` and `mypy src` clean.
3. Default-config live harness: **0 failed admin reads**.
4. `scripts/phase15_a11y_tree_verify.mjs` ≥ 18/18 plus checks added for new surfaces.
5. Screenshots of all views dark, light, 1440 px, 390 px stored with the change.
6. No protected path touched; no write flag flipped; no phase number created.

## 6. Handoff

- dev.design: `SABIROUTE_PHASE15_DASHBOARD_DESIGN_SPEC.md`, `SABIROUTE_PHASE15_DASHBOARD_PRODUCT_VISION.md`, `SABIROUTE_PHASE15_DASHBOARD_GAP_ANALYSIS.md`, screenshots in `artifacts/phase15-upgrade-2026-12-21/shots/`.
- builder: `TBR-19_phase15_console_upgrade.md`, `SABIROUTE_PHASE15_IMPLEMENTATION_BLUEPRINT.md`, this brief; one wave at a time, each wave only after its scope spec is accepted in `APPROVALS.md`.
