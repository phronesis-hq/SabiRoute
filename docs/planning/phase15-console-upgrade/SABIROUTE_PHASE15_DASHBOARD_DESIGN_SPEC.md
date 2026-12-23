# SABIROUTE PHASE 15 — DASHBOARD DESIGN SPECIFICATION

- **Date:** 2026-12-21 · Status: **proposed** · Companion to `SABIROUTE_PHASE15_DASHBOARD_PRODUCT_VISION.md`
- **Scope:** navigation, page hierarchy, component system, and page-level specs grounded in **existing backend reads** (see audit §4). Anything needing new backend data is flagged **[BE]**; anything needing a write flag is flagged **[OWNER]**.
- All pages inherit the console's existing accessibility bar (18/18 a11y tree checks) and state vocabulary unless stated.

## 1. Navigation and routing

| Group | Destination | Tabs / sub-views | Hash |
|---|---|---|---|
| Overview | Overview | — | `#overview` |
| Traffic | Requests | — | `#requests` (alias `#traces`) |
| | Errors | — | `#errors` |
| | Latency | — | `#latency` |
| Routes | Routes | `?tab=deployments|radar|providers|cooldowns|chains|capabilities` | `#routes` (aliases `#routing`, `#radar`, `#providers`, `#cooldowns`, `#chains`, `#tools`) |
| | Models | — | `#models` |
| Usage | Tokens | window `?window=all|7d|30d` | `#tokens` |
| | Spend | same window param | `#spend` |
| Access | Keys | — | `#keys` |
| | Endpoints | — | `#endpoints` |
| Configuration | Flags | — | `#flags` |
| | Playground* | — | `#playground` |
| | Seats* | — | `#seats` |
| | Plugins* | — | `#plugins` |
| Developer | Protocol | — | `#protocol` |
| | Webhooks | — | `#webhooks` |
| | Compare | — | `#compare` |

- Rail groups are collapsible headers; the active view is marked `aria-current="page"` (keep existing behaviour).
- Below 900 px: rail becomes a slide-over opened by a top-bar button labelled with the current view title.
- Gated destinations render only when the server payload says so. **`plugins` uses the same `seat_dashboard_enabled` gate as `seats`** (P0 fix) unless a distinct `plugins_enabled` field is added to `/admin/console` **[BE, small]**.

## 2. Component patterns

### 2.1 Panel
`<section aria-labelledby>` → header (title, optional qualifier, as-of stamp, optional action) → body → footer slot for empty/error.
- Loading: skeleton rows, `aria-busy="true"`.
- Error: one line naming the endpoint + Retry; retained last-good value shown with `stale` tag and its as-of.
- Empty: reason card ("Nothing observed yet — no request has reached this deployment"). Never a blank table.

### 2.2 DataTable
- Sticky header; numeric columns right-aligned, tabular numerals; column header carries sort (`aria-sort`).
- Row focus: `tabindex=0`, `Enter` opens the drawer, `Esc` closes; focus returns to the row.
- State column uses word + token colour + symbol (never colour alone).
- Capacity footer when the source is a ring ("Showing newest 50 of last 500 kept").

### 2.3 Drawer (request detail)
`role="dialog"` labelled by request id, non-modal (list remains visible and scrollable), `Esc` closes, focus moves to the drawer heading and returns to the originating row. URL `#requests/<id>` makes it shareable. Sections:
1. **Outcome** — Served · Fallback (n hops) · Failed (class) · Capability excluded.
2. **Decision** — routed capability, logical model, candidate list in policy order with per-candidate ruling (eligible / capability-excluded: reason / held: cooldown / failed: error class / not reached), winner highlighted.
3. **Timing** — total latency, per-attempt latency, timestamp, streaming flag if present.
4. **Usage & cost** — tokens in/out, cost, or `—` with "price unknown".
5. **Privacy** — "This is a routing trace, not a transcript. No prompt or completion is stored."
6. **Copy** — request id.

### 2.4 Charts (inline SVG, no library)
- Daily bars (existing token chart pattern), sparkline (existing), horizontal ranked bars for group-by comparisons.
- All charts have an accessible table fallback (the table itself) and an as-of stamp.

### 2.5 Status vocabulary (one legend, reused)
`serving` · `held` (cooldown) · `failing` · `unobserved` · `gated off` · `unreachable` · `unknown` (capability/price). Word + symbol in every usage.

## 3. Page specifications

### 3.1 Overview (redesign of `overview`)
- **Purpose:** answer "is the gateway healthy and what just happened?" in one screen.
- **Tasks:** read verdict; find a route needing attention; open a recent request; change the daily window.
- **Data:** `/admin/health`, `/admin/routing/health`, `/admin/requests/recent?limit=10`, `/admin/usage/daily`, `/admin/errors`, `/admin/usage`, `/admin/metrics`.
- **Layout (wireframe):**

```
┌ verdict sentence ········································· as-of ┐
│ ● gateway operational · no route held · 1 read unreachable (named)│
├───────────────────────────────────────────────────────────────────┤
│ [ topology map: serving / held / failing / unobserved ] [All|Serving|Attention] │
├───────────────────────────────────────────────────────────────────┤
│ selected route detail strip (state · avg · last error · → open) │
├───────────────────────────────┬───────────────────────────────────┤
│ Recent requests (10)          │ Requests per day  [All|7d|30d]    │
│ time · route · outcome · ms   │ ▁▂▃▅▆▇▆▅                          │
│ (row → drawer)                │                                   │
├───────────────────────────────┴───────────────────────────────────┤
│ Errors by class (top 3) │ Tokens by model (top 3) │ Quick start   │
└───────────────────────────────────────────────────────────────────┘
```

- **Rules:** "Need attention" counts only failing/held routes and unreachable reads; a gated-off destination is never counted. A failed read names the endpoint in the topbar chip.
- **States:** first load (skeletons), no telemetry yet (verdict "no telemetry has been observed yet"), partial failure (stale-tagged panels), unreachable gateway (whole-page error with Retry).
- **Accessibility:** verdict is an `aria-live="polite"` region on change; map nodes keep existing keyboard select; drawer handles focus.
- **Security:** reads admin data only; key never re-displayed.
- **Acceptance:** default config shows **zero** failed reads; 18/18 a11y checks still pass; drawer opens on row click/Enter.

### 3.2 Models (NEW)
- **Purpose:** one place to answer "what logical models exist, which deployments serve them, via which provider, at what price, with what capability?"
- **Tasks:** pick a logical model; see its deployments in policy order; read provider, capability matrix, price, observed state; jump to Routes filtered.
- **Data (existing):** `/admin/radar` (deployment, upstream_model, provider, status, observed, healthy, concurrency), `/admin/pricing` (input/output per 1M, priced, currency), `/admin/tool-catalog` (available/unknown per capability), `/admin/combos` (fallback chains), `/admin/api-endpoints` (aliases), `/admin/requests` (definitions only). Logical-model → deployment grouping comes from the gateway's route policy view **[BE: a read model exposing logical model → ordered deployments is preferred; client-side join is acceptable fallback]**.
- **Layout:** master list of logical models (left) with deployment count and worst state; detail pane: deployment rows (deployment · provider · upstream model · state · price in/out · capabilities chips Available/Unknown); price unknown → `—`.
- **Loading/empty/error:** list skeleton; empty state "No logical models are configured" (config fact); unreachable radar degrades to pricing+capabilities with a named failure chip.
- **Permission-denied:** 401 → single "credential required" state (existing).
- **Responsive:** list becomes a select above the detail pane below 640 px.
- **Accessibility:** master-detail as a tablist (`role=tablist`) or `<select>` + table; keyboard navigable.
- **Security:** read-only; no model editing; no secrets; context window shown only if payload carries it (audit §6.7: unverified).
- **Acceptance:** all 14 seeded deployments grouped; unknown price renders `—`; every row links to `#routes?tab=deployments&focus=<deployment>`.

### 3.3 Routes workspace (consolidation of `routing`, `radar`, `providers`, `cooldowns`, `chains`, `tools`)
- **Purpose:** every deployment-centric question in one destination with tabs.
- **Tabs:**
  - *Deployments* — the existing routing table (Route · State · OK · Fail · Rel · Avg · Last · Hold) + outcome legend.
  - *Radar* — existing radar rows + concurrency gates (each gate its own row: limit and in-use; never summed).
  - *By provider* — existing provider grouping + **new header**: provider name · credential variable **name** + set/empty · models count · worst state **[BE: config summary read exposing provider env-var names and set/empty only]**.
  - *Cooldowns* — existing table; adding the last error class per held route if present.
  - *Chains* — combo cascade + link "view requests routed through this combo" → `#requests?combo=<id>`.
  - *Capabilities* — capability × deployment, human labels for wire names, Unknown preserved.
- **Interactions:** tab state in URL; cross-links to Requests filtered by deployment.
- **States:** per-tab empty/error as §2.1; a tab whose backend read is 404/absent shows "not available on this gateway" (never flips the poll state).
- **Accessibility:** `role="tablist"`, arrow-key tabs, each tab panel labelled.
- **Security:** none of these tabs writes; provider credential values are never read or displayed — names only.
- **Acceptance:** all six legacy hashes resolve to the right tab; existing tests for the six views pass with alias mapping; no duplicate polling (one read, many tabs).

### 3.4 Requests (redesign of `traces`) + request detail drawer
- **Purpose:** "what did the gateway just do, and why?"
- **Tasks:** filter (level, since, text), pause/resume, page back (`before` cursor), open a request, copy id, export CSV, share a filtered URL.
- **Data:** `/admin/requests?limit=50&level=&since=&q=&before=` (+ definitions block); row-level Outcome = Served / Fallback (attempts−1) / Failed (level=c error) / Capability-excluded (only when a row marks it).
- **Layout:** toolbar (level segmented · since · find · pause · export CSV) → table (Time · Request id · Capability/Model · Outcome · Deployment · Attempts · Latency · Tokens · Cost) → capacity line ("newest 50 of last 500 kept").
- **Drawer:** §2.3, opened by row click/Enter, deep link `#requests/<id>`; if the id is not in the loaded page, the drawer says "not in the current window" and offers paging back.
- **Loading/empty/error:** empty state "No requests recorded yet" (ring empty) vs "No requests match these filters" (filters narrow it); read failure names endpoint.
- **Responsive:** columns collapse to a two-line row (time · outcome · deployment) below 640 px; drawer becomes full-width sheet.
- **Accessibility:** table keyboard model §2.2; drawer focus §2.3; live region announces filter result count.
- **Security:** content is never stored or displayed (`content: None`); export honours the current filters.
- **Acceptance:** seeded harness can seed ≥2 trace rows in a test fixture and the drawer shows candidates, exclusions, winner, attempts; URL round-trips; CSV column order fixed and tested.

### 3.5 Errors (`errors`)
- **Purpose:** classify failures and get from a class to the requests that produced it.
- **Data:** `/admin/errors`; link target `/admin/requests?level=error&q=<class>` (existing `q` filter).
- **Changes:** add "View matching requests" row action; add count + share; keep class names.
- **Acceptance:** each row links to a filtered Requests view populated by the existing `q` filter.

### 3.6 Latency (`latency`)
- **Purpose:** latency per deployment, with a trend.
- **Data:** `/admin/latency`; window param if the endpoint supports it **[BE: confirm]**.
- **Changes:** add p50/p95 columns if payload provides **[BE]**; sparkline per row from `/admin/usage/daily`-style buckets only if available; otherwise keep avg and label it "avg only".
- **Acceptance:** "avg only" label is present until percentiles exist in payload.

### 3.7 Tokens (`tokens`) — keep, minor
- Existing window + chart + CSV is the template. Add: group-by select (deployment · provider · capability) **[BE optional]**; URL persists window.

### 3.8 Spend (`spend`)
- **Purpose:** price and cost per deployment.
- **Changes:** adopt the Usage window (today "last 500 settled requests"); cost unknown → `—`; add CSV; add per-provider rollup row group.
- **Data:** `/admin/pricing`, `/admin/costs`, `/admin/usage/daily` for the selected window (cost may be window-limited — the window basis label must state what the backend actually computes).
- **Acceptance:** the window label on Spend states its real basis; "unpriced deployments" list visible when non-empty.

### 3.9 Keys (`keys`)
- **Purpose:** key inventory and limits.
- **Data:** `/admin/api-keys`; **read-only** `GET /admin/api-keys/{id}/usage`, `/budget`, `/rate-limit` per row (on row expand, not in the 15 s poll).
- **Changes:** expandable row shows used/limit budget (USD, reset period), rate limit, recent usage count; last-used column if record carries it; write buttons remain absent unless `console.writes_enabled` (TBR-14 — unchanged).
- **Security:** key material is never shown after creation; read-only endpoints only.
- **Acceptance:** with one seeded key the expanded row shows budget and rate limit; with `writes_enabled=false` no write control exists in the DOM.

### 3.10 Flags (`flags`), Endpoints (`endpoints`) — keep
- Flags: unchanged (read-only register, Requires Restart tag).
- Endpoints: unchanged alias table; add protocol filter when > 8 rows.

### 3.11 Playground (`playground`) — gated (TBR-17)
- When off: page explains the flag and the config key; nav row visible but labelled "off".
- When on: one metered call — model select from `/admin/api-endpoints`/Models list, prompt, response, tokens/latency/cost of the call. Any improvement requires TBR-17 scope review **[OWNER]**.

### 3.12 Compare (`compare`) — gated write (TBR-18 A7)
- Default: shows the exact curl command with a Copy button (no execution).
- Running branches from the UI is a metered write: keep behind an explicit owner decision and `console.writes_enabled` **[OWNER]**.
- When run: per-branch cards with deployment, status, TTFT, latency, tokens, cost, output (TBR-18 A7 shape).

### 3.13 Protocol (`protocol`), Webhooks (`webhooks`) — moved to Developer group, unchanged
- Protocol: scenario pass table with pass/fail counts.
- Webhooks: delivery table + empty state explaining the event webhook config key.

### 3.14 Seats (`seats`), Plugins (`plugins`) — flag-gated
- Seats: unchanged (FS-014).
- Plugins: **same gate** as seats; when off the destination is absent from nav and no poll is made. Shareable hash `#plugins` with gate off → Overview, matching `#seats` behaviour.
- On: existing catalogue (installed vs registry, install commands printed).

### 3.15 Configuration summary (NEW, optional; Developer group or a header link)
- **Purpose:** show what the process was configured with (non-secret): bind host, config path, enabled flags, mode (writes off, playground off, seat dashboard off), auth mode present/absent.
- **Data:** `/admin/console` + a new read **[BE]** that returns non-secret config keys and env-var **names** with set/empty.
- **Security:** follows CLAUDE.md §9 — names and set/empty only; never values.
- **Acceptance:** no secret value can appear in the payload by construction (allowlist of keys, not denylist).

## 4. Responsive and theme

| Width | Behaviour |
|---|---|
| ≥ 1025 | 232 px rail + stage; 2-col home rows |
| 901–1024 | rail retained; home row 4 stacks to 1 col (existing) |
| ≤ 900 | rail → slide-over; topbar becomes a single row with menu button + view title + poll badge; map swaps to spine (existing) |
| ≤ 640 | 16 px gutter; tables collapse to 2-line rows; drawer full-width |
| ≤ 380 | existing tweaks retained |

Theme: `prefers-color-scheme` default; optional manual toggle (localStorage `sabiroute.theme`) is P3.

## 5. Accessibility requirements (all new surfaces)
- Keyboard: rail (existing), tabs (arrows), tables (row focus + Enter), drawer (open/Esc/focus return), copy buttons (`aria-label`).
- Screen reader: drawer heading announces request id + outcome; filter changes announce count.
- Colour is never the only carrier of state.
- Motion honours `prefers-reduced-motion` (existing).
- Automated gate: extend `phase15_a11y_tree_verify.mjs` with checks A17+ for Models, Routes tabs, drawer open/close and focus return.
