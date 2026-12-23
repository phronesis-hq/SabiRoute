# SABIROUTE PHASE 15 — CURRENT DASHBOARD AUDIT

- **Date:** 2026-12-21 · **Repo:** `/Users/airm2/My ML Hub/SabiRoute` · **Branch:** `main` @ `d69e799`
- **Method:** VERIFIED BY INSPECTION of source + VERIFIED BY RUNTIME on a live seeded harness
- **Runtime evidence:** `phase15_browser_verify.py` harness (seeded telemetry, throwaway Postgres 17 on `127.0.0.1:55433` migrated with `python -m sabiroute.migrate`), serving `127.0.0.1:8099`; headless-Chrome CDP capture of all 21 views (`shots/view-*.png`, `shots/live-report.json`); `phase15_a11y_tree_verify.mjs` → **18/18 checks passed** (`a11y-tree-live-run.json`)

## 1. What Phase 15 is today

| Item | Value | Label |
|---|---|---|
| Entry point | `GET /admin/dashboard/` → `web/dashboard/index.html` (41 lines) | VERIFIED BY INSPECTION |
| Script | `web/dashboard/dashboard.js` — 5,667 lines, vanilla IIFE, no framework, no build step, no external asset | VERIFIED BY INSPECTION |
| Styles | `web/dashboard/dashboard.css` — 2,007 lines; `landing.html` / `landing.css` also in `web/dashboard/` | VERIFIED BY INSPECTION |
| Routing | Hash routing (`#overview` … `#plugins`); `routeFromHash`; a gated view falls back to `overview` | VERIFIED BY INSPECTION (live: `#seats` rendered Overview with flag off) |
| Auth | Admin key; `Authorization: Bearer`; unauthenticated `/admin/health` → 401 on the live harness | VERIFIED BY RUNTIME |
| Data model | One 15 s poll cycle; 22 admin reads + daily-usage window read; pauses when tab hidden; one cycle at a time; per-endpoint freshness `As of` stamp; `RETAINED` last-good payloads only for as-of-marked sources; `readLive` for verdict | VERIFIED BY INSPECTION + RUNTIME |
| Flags | `/admin/console` → `{"writes_enabled":false,"playground_enabled":false,"seat_dashboard_enabled":false}` | VERIFIED BY RUNTIME |
| Write posture | Read-only by default; write controls are **absent, not disabled** (TBR-14); `console.writes_enabled` default-off | VERIFIED BY INSPECTION |
| Engine | "SabiRoute decides. LiteLLM executes." footer; no prompt/completion stored in traces ("This is a routing trace, not a transcript") | VERIFIED BY INSPECTION (payload `definitions.content`) |
| Tests | `test_phase15_dashboard_static.py` + `test_phase15_dashboard_serving.py` → **75 passed**; `test_phase15_console_routing_table.py` → **14 passed** (2026-12-21) | VERIFIED BY RUNTIME |
| Accessibility | 18/18 automated a11y-tree checks (landmark, labelled panels, live region, keyboard select/clear on map, reduced motion, every Tier A view labelled) | VERIFIED BY RUNTIME |

## 2. Navigation hierarchy (as shipped)

```
CONSOLE   overview · routing · latency
OBSERVE   errors · tokens
TIER A    chains · traces · spend · cooldowns · protocol · webhooks · keys ·
          endpoints · compare · radar · providers · flags · tools ·
          playground · seats* · plugins
* seats appears only while seat_dashboard_enabled is true (DSH-05 gating)
```

- **21 views declared in `VIEWS`**, 20 reachable with default flags (`seats` gated off), 21 rows in the rail with `seats` on.
- Group labels `CONSOLE`, `OBSERVE`, `TIER A` are **build-phase names, not operator concepts**. "Tier A" is a single group of 16 entries.
- Rail has a route search box. `rails` foot hidden below 900 px.

## 3. Existing implementation inventory

Legend for "Reads": key in the `ENDPOINTS` map. All reads are GET, admin-authenticated.

| # | View (`#id`) | Purpose (subtitle) | Reads | Live behaviour (seeded harness) | Limitations |
|---|---|---|---|---|---|
| 1 | `overview` | Verdict and totals | health, metrics, usage, recent, usage/daily, errors, tokens, routes | 8 panels: Status, Provider topology, Recent requests, Requests per day, Quick start, Routes, Errors, Tokens; 3 tables, 14 rows; verdict sentence + topology hero (ellipse) + map filter (all/serving/attention) + detail strip | Dense: 8 panels above the fold; "— need attention" count blanked when any poll fails (see §6); no time annotation on daily strip beyond as-of |
| 2 | `routing` | Deployment table | health / routing/health | Deployment table: Route, State, OK, Fail, Rel, Avg, Last, Hold | Duplicates the deployment set already in radar/cooldowns/providers; no column sort affordance beyond default; avg only (no p95) |
| 3 | `latency` | Sorted by average | latency | Sorted latency table | No time window, no trend, no percentiles |
| 4 | `errors` | Classified failures | errors | Failure-class table | No link from an error class to the traces that produced it |
| 5 | `tokens` | Usage by model | usage?window=, usage/daily | Daily bar chart + totals + table; window **All / Last 7 days / Last 30 days**; **Export CSV** | Only view with a time window and export in the whole console |
| 6 | `chains` | Combo cascade | combos | Combo-cascade table with skip reasons | Read-only by design (config-declared); no link to the traces it governs |
| 7 | `traces` | Per-request routing | requests?limit=50 | Filters level / since / find; pause watermark; auto-scroll toggle; `before` cursor paging | **No request detail** — the row itself is the whole surface; fields (`candidates`, `attempts`, `capability_excluded`, `level`) are dense columns; no export; no shareable per-request URL |
| 8 | `spend` | Price and cost | pricing, costs | Price table (14 priced) + cost totals by deployment | Cost window is "most recent 500 settled requests" (payload `window.basis`), not the same window as `tokens` |
| 9 | `cooldowns` | Exclusion reasons | routing/health | Held/cooldown table | Overlaps `routing` and `radar` |
| 10 | `protocol` | Translation score | translate/scenarios | Scenario pass table | A build/test tool in the operator nav |
| 11 | `webhooks` | Event delivery | webhooks | Delivery table | No delivery-detail view; empty in default config |
| 12 | `keys` | Model allowlists | api-keys | Key inventory; empty state states no client can authenticate; commands are printed, never fired | No per-key usage/budget/rate-limit read shown (endpoints exist: `GET /admin/api-keys/{id}/usage`, `/budget`, `/rate-limit`); no key created by the harness so the populated state was not observed |
| 13 | `endpoints` | Per-protocol aliases | api-endpoints | Alias table per protocol | Config-declared; read-only |
| 14 | `compare` | Parallel branches | on-demand `POST /admin/chaos` (A7) | Prints the curl command; console never fires it | No UI path to run a comparison; only a copy-out |
| 15 | `radar` | Every route, one read | radar | 14 deployments: status `unobserved`, `observed:false`, `healthy:null`, concurrency gates (`store` 32 in use 0; 2nd gate) | The richest read in the console; overlaps `routing`; raw fields (no grouping) |
| 16 | `providers` | Grouped by provider | composed from radar | Provider grouping of the same rows; cost per provider | No credential/configuration status (variable set/empty, validation), no config view |
| 17 | `flags` | Restart-scoped switches | feature-flags | Register grouped; "Requires Restart" per switch | Read-only by design (TBR-18 slice 3) |
| 18 | `tools` | What each route can do | tool-catalog | Capability × deployment table: Available vs Unknown; "capability left unknown is listed as unknown, never as available" | Overlaps radar; capability names are wire names (`chat`, `tool_use`, …) |
| 19 | `playground` | One metered test call | playground (flag) | Off by default; page explains it is off | Off by default (owner decision); when off the nav row still exists |
| 20 | `seats` | Local seat state | /dashboard/seats | Hidden when `seat_dashboard_enabled=false`; `#seats` falls back to Overview | Correct gating precedent (DSH-05) — **the pattern the plugins view failed to follow** |
| 21 | `plugins` | Installed and available | /dashboard/plugins | **HTTP 404 with default flags → "plugins HTTP 404 — need attention", "1 of 22 admin reads failed", "Poll failing" on every view** | **DEFECT (see §6)** |

## 4. Data / API dependency summary

- Console reads: `/admin/health`, `/admin/metrics`, `/admin/latency`, `/admin/errors`, `/admin/usage`, `/admin/usage/daily`, `/admin/webhooks`, `/admin/api-keys`, `/admin/console`, `/admin/api-endpoints`, `/admin/requests/recent?limit=10`, `/admin/requests?limit=50`, `/admin/combos`, `/admin/pricing`, `/admin/costs`, `/admin/routing/health`, `/admin/translate/scenarios`, `/admin/transform/policy`, `/admin/radar`, `/admin/tool-catalog`, `/admin/feature-flags`, `/dashboard/seats`, `/dashboard/plugins`.
- Backend has further admin reads **the console does not use**: `/admin/gateway/capabilities` (lifecycle), `/admin/audit`, `/admin/cache`, `/admin/decisions`, `/admin/jobs`, `/admin/memory/*`, `/admin/conversations`, `/admin/agent-protocols`, `/admin/api-keys/{id}/usage|budget|rate-limit`, `/admin/usage/savings`, `/admin/insights`.
- Backend write endpoints (all gated by `console.writes_enabled`, default off): key create/rotate/revoke/budget/rate-limit (TBR-14), playground (TBR-17), chaos compare (TBR-18 A7).
- Request-log definitions present in `/admin/requests` payload: `level` (info = 2xx, warn = 4xx, error = 5xx or transport/timeout), `attempts`, `candidates`, `capability_excluded`, `content` (none stored), `pause` (watermark). **This is the routing-explanation material and the console does not present it as an explanation.**

## 5. Design system as implemented

| Aspect | Current implementation |
|---|---|
| Theme | Dark-first (`--canvas #0A0A0A`, `--panel #151513`, `--panel-2 #1A1A18`, text `#F2F2F0`), light via `prefers-color-scheme: light` block; `color-scheme` meta |
| Colour tokens | accents lime `#C8FF7A`, cyan `#6FD8E8`, violet `#A98BF5`, amber `#E3A73C`, bad `#FF6B5E`, focus `#8AB4FF`; soft/wash/tint scales for state fills |
| Contrast (computed) | text/panel 16.31 · text-2/panel 6.96 · text-3/panel 4.72 (AA borderline) · text-3/canvas 5.11 · lime/panel 15.71 · bad/panel 6.54 · amber/panel 8.58 — all pass AA for normal text; text-3 has almost no headroom |
| Typography | System UI + monospace numerals for tables; tight scale; small caps section labels |
| Layout | `shell` grid: 232 px rail + stage; topbar with freshness chips, failure badge, poll badge, updated time; width breakpoints 1024 / 900 / 640 / 380 |
| Components | Panels with titles + as-of stamps; dense tables; verdict banner; topology SVG map; sparkline/daily bars (inline SVG, no canvas/chart library); filter pills (segmented buttons); empty-state cards that name the reason; toast + visually-hidden live region |
| Motion | Edge-glow ambient (reduced-motion safe); map node transitions; `prefers-reduced-motion` honoured (A14 pass) |
| States | Loading (per-panel), failed (failure chip names the endpoint), stale (retained value with as-of), empty (explains why it is empty), gated (nav hidden or page explains flag) |

## 6. Defects and weaknesses found

### 6.1 P0 — `plugins` view polls an unmounted route (VERIFIED BY RUNTIME, default config)
- **Evidence:** `GET /dashboard/plugins` → **404** with default flags; `/dashboard/plugins` is mounted only when `_seat_dashboard_enabled()` is true (`harness_plane.enabled` **and** `seat_dashboard.enabled`, `src/sabiroute/main.py:196-200`, `src/sabiroute/api/seat_dashboard.py` `plugins_router`), and the console payload carries only `seat_dashboard_enabled:false`. The console however always polls `plugins` (`web/dashboard/dashboard.js:125`, view declared `:171`, rendered `:932`, gated only for `seats` at `:645` and `:5505`).
- **Effect (live capture, every view):** topbar reads `plugins HTTP 404 — need attention | Poll failed N times | Poll failing`; `1 of 22 admin reads failed`; the overview "— need attention" count is blanked. A fresh default install looks broken before the operator changes anything.
- **Fix shape (not implemented):** apply the DSH-05 gate to `plugins` exactly as to `seats` (skip nav row + poll when `seat_dashboard_enabled` is false), or add a `plugins_enabled` field to `/admin/console`. Static test should pin it.

### 6.2 P1 — Information architecture leaks build phases
Group label "Tier A" covers 16 of 21 views; routing data is shown in five separate views (`routing`, `radar`, `providers`, `cooldowns`, `tools`) and traffic data in three (`overview`, `traces`, `errors`) with no links between them. `protocol` (a build tool) sits in the main operator nav.

### 6.3 P1 — No request detail / explanation surface
`traces` is a flat table of 50 rows. The payload already carries the decision material (`candidates`, `attempts`, `capability_excluded`) and the endpoint supports a `before` cursor, but there is no row → detail drawer, no per-request anchor, no export. "Can SabiRoute show a developer why a request went to a deployment?" — **partially: only as raw table columns** (STATIC-ANALYSIS FINDING; no seeded trace rows existed in the harness to observe rendered rows).

### 6.4 P1 — Responsive: mobile layout stacks the whole rail above the stage
At ≤900 px `.shell` becomes one column and `.rail { position: static; height: auto }` (`dashboard.css:1041-1053`). Verified at 390×844: the 21-item rail fills ~1,560 px before "Overview" begins. No menu toggle, no drawer. The 900 px map swap (ellipse → spine) works, but navigation is unusable on a phone/narrow window.

### 6.5 P2 — Analytics incomplete
- Time window exists only on `tokens` (all/7d/30d); `spend`, `latency`, `errors`, `traces` have fixed implicit windows (spend = last 500 settled requests; traces = last 50).
- Export CSV exists only on `usage`.
- `latency` shows average only; no p50/p95, no per-deployment trend.
- No per-model / per-provider grouping in usage charts (table lists deployments).

### 6.6 P2 — Keys and budgets are read-only and shallow
No per-key usage, budget or rate-limit display despite existing read endpoints; no last-used column observed. Write controls correctly absent (TBR-14 default-off).

### 6.7 P2 — Providers and models management surfaces are missing
There is no "Models" view: logical models (route policies), deployment aliases, capability summaries, pricing and context windows are not assembled anywhere in one place. `providers` has no credential/configuration status (variable name set/empty) and cannot show which providers are configured vs merely present in config.

### 6.8 P3 — Small inconsistencies
"## What SabiRoute already does well" is listed in §7; inconsistent page headers (title + sub only; no standard action slot); no global legend for state vocabulary (up / held / down / unobserved); `compare` only prints a curl command; no breadcrumb from error class → traces → request; `seats` hidden test coverage differs from `plugins`.

## 7. What the current dashboard does well (preserve)

1. **Evidence-honest semantics:** unobserved ≠ healthy; unknown price = em dash, never 0; retained stale values keep their as-of; failures are named per endpoint; "1 of 22 admin reads failed" is a first-class signal.
2. **Verdict-first overview:** one sentence + topology hero answers "is the gateway working?" before any table.
3. **Read-only posture with absent-not-disabled write controls** and printed commands instead of hidden actions.
4. **Accessibility engineering:** labelled landmarks, live region, keyboard selection on the map, reduced-motion compliance, 18/18 automated checks.
5. **No build step, no external assets, no framework** — a 6 KB HTML + 5.6 K-line JS/CSS pair that loads instantly and adds no supply-chain surface.
6. **Freshness discipline:** `As of` stamps on every panel; a poll model that pauses on hidden tabs and never overlaps.

## 8. Evidence index (files kept with this report)

- `shots/view-<id>.png` — 21 live view screenshots (1440×1000), `view-overview-full.png`, `view-overview-light.png`, `view-overview-narrow.png` (390×844)
- `shots/live-report.json` — per-view panels, tables, buttons, text excerpt, console errors (0)
- `a11y-tree-live-run.json` — 18/18 pass evidence
- `live-capture.mjs` — the capture script (read-only, headless CDP)
