# TBR-19 Wave 3 scope spec — restructure around operator questions: navigation regroup + Routes workspace (WP-02) and visual consistency pass (WP-10)

- **Supersedes:** nothing — new file (`docs/planning/TBR-19_WAVE3_SCOPE_SPEC.md` did not exist).
  Companion to the accepted `docs/planning/TBR-19_WAVE1_SCOPE_SPEC.md` and
  `docs/planning/TBR-19_WAVE2_SCOPE_SPEC.md`; builds on
  `docs/planning/OPERATION_LANTERN_ENGINEERING_BLUEPRINT.md` §3 (Wave 3 row, line 116) and
  §4.5–4.6.
- **Linked from:** `docs/planning/OPERATION_LANTERN_ENGINEERING_BLUEPRINT.md` §3 (Wave 3
  prerequisite spec, line 116) and §9 items 8–10 (lines 707–709).
- **Owner instruction (verbatim, draft request):** "draft `docs/planning/TBR-19_WAVE3_SCOPE_SPEC.md`
  for owner acceptance in `docs/planning/APPROVALS.md`, covering Wave 3 only: **WP-02**
  (navigation regroup + Routes workspace) and **WP-10** (visual consistency pass)." Draft only:
  no implementation, no other file edited.
- **Status:** **Accepted (2026-12-22, owner) — Phase 15**. Recorded in
  `docs/planning/APPROVALS.md` (entry "TBR-19 Wave 3 scope (WP-02, WP-10)"). Owner amendment at
  acceptance: the Models deployment-row link retargets to `#routes?tab=deployments` keeping
  `data-deployment`; the optional `focus=<deployment>` highlight is **deferred** (not Wave 3).
  All other §9 choices confirmed as drafted; §9 W3-A…W3-F ticked.
- **Parent slice:** TBR-19 "Phase 15 console upgrade" (accepted 2026-12-21,
  `docs/planning/TBR-19_phase15_console_upgrade.md`); D1–D7 accepted. **Proposed phase: retained at
  Phase 15, no new phase number** (TBR-19 `## Waves` "Not in this slice: … any new phase number"
  at `TBR-19_phase15_console_upgrade.md:70-74`; blueprint §3 line 116 names this spec for Wave 3
  with no phase). `PROPOSED — owner confirmation needed`.
- **Predecessor:** Wave 1 (WP-05, WP-06 part A) and Wave 2 (WP-04, WP-03) are implemented and
  gate-green in the working tree; ledgers `artifacts/phase15-wave1-2026-12-22/LEDGER.md` and
  `artifacts/phase15-wave2-2026-12-22/LEDGER.md`. **Wave 3 must not rebuild or modify Wave 1/2
  code, tests or evidence**, except the single Wave 2 test line that pins the Models view's old
  group name (§6, `tests/test_tbr19_wave2_scope.py:380`).
- **Tree inspected:** branch `feat/operation-compass-c0-source-typing` @ `e3c0730` with the
  uncommitted Wave 1/Wave 2, WP-01, C0/S0/S1 and Compass edits present
  (`git branch --show-current` / `git rev-parse --short HEAD`; no branch switched).
- **Files cited (verified by reading this tree):** `web/dashboard/dashboard.js` (6,518 lines),
  `web/dashboard/dashboard.css` (2,217), `web/dashboard/index.html` (44),
  `scripts/phase15_a11y_tree_verify.mjs` (1,432), `scripts/phase15_browser_verify.py` (190),
  `scripts/phase15_console_table_probe.mjs` (737), `tests/test_phase15_dashboard_static.py`
  (1,830), `tests/test_phase15_console_routing_table.py` (129), `tests/test_tbr19_wave2_scope.py`
  (445), `docs/planning/phase15-console-upgrade/SABIROUTE_PHASE15_DASHBOARD_DESIGN_SPEC.md` (§1,
  §2.2, §3.3), `docs/planning/phase15-console-upgrade/SABIROUTE_PHASE15_DASHBOARD_UPGRADE_ROADMAP.md`
  (Scoring, Phasing, gates).
- **Evidence labels:** VERIFIED BY INSPECTION = read in this tree; STATIC-ANALYSIS FINDING =
  derived by reading code without executing; INFERRED = not verified here; UNVERIFIED = no claim.

## 1. What is true today (verified)

| Area | Current state | Where | Label |
|---|---|---|---|
| Views registry | 21 entries (22 rows incl. `models`): `overview, routing, latency, errors, tokens, chains, traces, spend, cooldowns, protocol, webhooks, keys, endpoints, compare, radar, providers, models, flags, tools, playground, seats, plugins`; each `{ id, group, title, sub, icon }` | `dashboard.js:145-180` | VERIFIED BY INSPECTION |
| Rail groups | Hard-coded `["Console", "Observe", "Tier A"]`; per-group `div.nav-group` + `div.nav-group-label`; links `a.nav-item` with `data-a11y-key="nav:<id>"`, `href="#<id>"`, `aria-current="page"` when active; click writes `window.location.hash`; `renderRail()` wrapped in `captureFocus()` / `restoreFocus()` | `dashboard.js:624-731` (`groups` `:657`, rail group markup `:663-690`, `captureFocus` `:625`, `restoreFocus` `:723`) | VERIFIED BY INSPECTION |
| Rail group CSS | `.nav-group { padding: 14px 12px 2px; }`, `.nav-group-label` label style; no collapse control or `aria-expanded` exists | `dashboard.css:340-347` | VERIFIED BY INSPECTION |
| Traces title | `VIEWS` entry `{ id: "traces", group: "Tier A", title: "Traces", sub: "Per-request routing", … }`; panel heading "Request traces" | `dashboard.js:155`, `:3261` | VERIFIED BY INSPECTION |
| Hash router | `routeFromHash()` strips `#`; handles `#requests`, `#requests/<id>`, `#requests?...`, `#traces/<id>` (Wave 2 WP-04); otherwise exact `VIEWS[i].id` with `!gatedViewOff(id)`; anything else → `overview`. `boot()` binds `hashchange` → `routeFromHash(); renderRail(); renderStage();` | `dashboard.js:6403-6436`, `:6438-6444` | VERIFIED BY INSPECTION |
| Hash-query parsing | `parseTraceQuery(query)` parses `level`, `since`, `q` and ignores unknown keys; `applyTraceQuery` writes `state.trace*` and rebuilds `ENDPOINTS.traces` (precedent for `#routes?tab=…`) | `dashboard.js:2925-2953` | VERIFIED BY INSPECTION |
| Stage dispatch | `renderStage()` clears `#stage`, appends `buildTopbar()`, `buildVerdict()`, one renderer by `state.view` (`renderRoutes` at `:2683` renders the Deployments table; `renderRadar` `:3710`, `renderTools` `:3711`, `renderProviders` `:3712`, `renderCooldowns` `:4416`, `renderChains` `:2820`), then `buildFoot()`, `applyUnreachable()`, `restoreFocus`, `syncDrawer()`; `renderStage()` is wrapped in `captureFocus()` / `restoreFocus()` | `dashboard.js:1007-1048` (capture `:1010`, restore `:1044`) | VERIFIED BY INSPECTION |
| Six folded views today | Separate rail destinations, each its own view/panel: Routing → heading "Deployments" (`:2683-2691`); Chains → "Fallback chains" (`:2825`); Cooldowns → "Health and cooldowns" (`:4421`); Radar → "Radar" (`:3993`); Providers → "Providers" (`:4086`) + "Concurrency gates"; Tools → "Tool catalog" (`:4369`) | `dashboard.js` as listed | VERIFIED BY INSPECTION |
| Tablist precedent | Models view: `role="tablist"` `aria-label="Logical models"` `aria-orientation="vertical"`; tabs `role="tab"`, `aria-selected`, `aria-controls="models-panel"`, roving `tabindex` (`0`/`-1`), Arrow/Home/End; panel `role="tabpanel"` `aria-labelledby`, `tabindex="0"`; `<select>` swap at ≤640 px | `dashboard.js:3821-3890`; `dashboard.css:2146-2190` | VERIFIED BY INSPECTION |
| Gating | `seatDashboardEnabled()` reads `console.seat_dashboard_enabled`; `gatedViewOff(id)` is true for `seats`/`plugins` only; `playgroundEnabled()` reads `console.playground_enabled` and only swaps the Playground panel to an honest "Playground is off" empty state — the nav row stays | `dashboard.js:4161-4171`, `:3622-3641`, `:4190-4194` | VERIFIED BY INSPECTION |
| Rail counts | `countFor(id)` returns a count for `routing` (deployments), `errors`, `tokens`, else `null` — keyed on view id `routing` | `dashboard.js:881-894` | VERIFIED BY INSPECTION |
| Mobile slide-over | WP-05: `#rail-toggle` / `#rail-scrim` static in `index.html`; `.rail` off-canvas at ≤900 px; open state in memory (`is-open` + `aria-expanded`); no storage, no `role="dialog"`, no `aria-modal`; `initMobileNav()` called once from `boot()` | `dashboard.js:733-800`, `:6486`; `dashboard.css:1047-1101` | VERIFIED BY INSPECTION |
| Token layer | `:root` dark (`:8-…`: `--canvas #0A0A0A`, `--canvas-2 #0E0E0D`, `--panel #151513`, `--panel-2 #1A1A18`, `--panel-3 #1F1F1C`, `--row-alt #0E0E0D` `:14`, `--text-2 #A0A09A` `:17`, `--text-3 #82827A` `:18`, `--focus-ring #8AB4FF` `:45`); `:root[data-theme="light"]` (`--panel #FFFFFF`, `--panel-2 #F7F7F5`, `--panel-3 #EFEFEC`, `--row-alt #F4F4F2` `:143`, `--text-2 #55554E` `:146`, `--text-3 #6E6E66` `:147`, `--focus-ring #1C4FD8` `:170`); `@media (prefers-contrast: more)` lifts `--text-3: var(--text-2)` | `dashboard.css:8-45`, `:137-170`, `:1512-1515` | VERIFIED BY INSPECTION |
| `--text-3` contrast today | Computed from the literals above (WCAG 2.x relative luminance, `VERIFIED BY RUNTIME` via a local Python one-liner): dark `#82827A` on `--panel` **4.72**, `--panel-2` **4.50**, `--panel-3` **4.27**, `--canvas-2`/`--row-alt` **4.99**, `--canvas` **5.11**; light `#6E6E66` on `--panel` **5.14**, `--panel-2` **4.79**, `--panel-3` **4.46**, `--canvas-2`/`--row-alt` **4.67**, `--canvas` **4.92**. Dark fails 5.0 on `--panel`/`--panel-2`/`--panel-3`; light `--text-3` is *not* in the blueprint's list of failures, so the blueprint treats the target as dark-only (see §5.1, §9) | computed from `dashboard.css:8-170` | VERIFIED BY RUNTIME |
| Sticky table headers | **Already present**: `table.data thead th { … background: var(--canvas-2); position: sticky; top: 0; }`. Blueprint §4.6 "frontend truth" ("no sticky headers", `:382-386`) is stale on this point | `dashboard.css:750-763` | VERIFIED BY INSPECTION |
| Row focus ring | No `table.data tbody tr:focus-visible` rule; rings exist on `.trace-row:focus-visible` (`:2126`), `.models-tab:focus-visible` (`:2163`) and `:focus-visible { outline: 2px solid var(--focus-ring) }` globally (`:189-190`). Rows are `tabindex="0"` only where a drawer/selection exists (traces rows) | `dashboard.css:189-191`, `:2126`, `:2163`; `dashboard.js` traces rows | VERIFIED BY INSPECTION |
| `aria-sort` | The string `aria-sort` appears nowhere in `dashboard.js` — no table is sortable today | `grep aria-sort web/dashboard/dashboard.js` → 0 hits | VERIFIED BY INSPECTION |
| Colour-literal fence | `test_a_a12_a_t1_no_colour_literals_outside_the_token_scopes` (`_strip_root_scopes` removes `:root` / `:root[data-theme=…]` / `:root:not(…)` blocks; finds **0** stray literals; requires >40 literals inside the token layer; `dashboard.js`/`index.html` carry none) | `tests/test_phase15_dashboard_static.py:496-547` | VERIFIED BY INSPECTION |
| Static tests pinning the rail/views | `test_p1_2_focus_capture_restore_unified` (`data-a11y-key` `nav:` keys, rail capture/restore, `:432-446`); WP-05 rail tests (`:1669-1778`); `test_the_active_nav_row_keeps_its_sub_label_readable` (`:476`); `test_a_a12_a_t1_…` (`:525`) | `tests/test_phase15_dashboard_static.py` | VERIFIED BY INSPECTION |
| Wave 2 test pinning the old group | `test_wave2_markup_contract_static` asserts the literal `'{ id: "models", group: "Tier A", title: "Models", sub: "Logical models and deployments", icon: "hub" }'` in `dashboard.js` | `tests/test_tbr19_wave2_scope.py:380-383` | VERIFIED BY INSPECTION |
| Routing-table probe | Drives the routing table by navigating headless Chrome to `/#routing`, then asserts the table renders in `#stage`; `test_phase15_console_routing_table.py` (14 tests) drives this probe | `scripts/phase15_console_table_probe.mjs:344`, `:412`, `:521`, `:632`; `tests/test_phase15_console_routing_table.py` | VERIFIED BY INSPECTION |
| A11y harness | 21 checks (`EXPECTED_CHECKS = 21`); **A1** named rail landmark + exactly one `aria-current="page"` (`:652-662`); **A16** visits `TIER_A_VIEWS` by hash and requires `[data-a11y-key="nav:<view>"]` with `aria-current="page"` plus each listed panel title in `main section.panel h2.panel-title` (`:913-1000`); **A15** every keyboard-focusable control shows a computed focus ring (`:724-729`) | `scripts/phase15_a11y_tree_verify.mjs:652-662`, `:724-729`, `:913-1000`, `:1368` | VERIFIED BY INSPECTION |
| Design spec §1 nav table | 7 groups: Overview; Traffic (Requests, Errors, Latency); Routes (Routes with `?tab=deployments\|radar\|providers\|cooldowns\|chains\|capabilities`, Models); Usage (Tokens, Spend); Access (Keys, Endpoints); Configuration (Flags, Playground*, Seats*, Plugins*); Developer (Protocol, Webhooks, Compare) | `SABIROUTE_PHASE15_DASHBOARD_DESIGN_SPEC.md:7-31` | VERIFIED BY INSPECTION |
| Design spec §3.3 | Routes workspace: tabs Deployments · Radar · By provider · Cooldowns · Chains · Capabilities; acceptance "all six legacy hashes resolve to the right tab; existing tests for the six views pass with alias mapping; no duplicate polling (one read, many tabs)" | `SABIROUTE_PHASE15_DASHBOARD_DESIGN_SPEC.md:105-118` | VERIFIED BY INSPECTION |
| Roadmap gates | "6. No protected path touched; no write flag flipped; no phase number created."; WP-10 "after WP-02" | `SABIROUTE_PHASE15_DASHBOARD_UPGRADE_ROADMAP.md:18`, `:51-57` | VERIFIED BY INSPECTION |
| Blueprint resolutions already recorded | Nav group count: 7 labels incl. Overview, pin in WP-02 tests (§8.3 item 11, `:637`); Seats/Plugins under Configuration (§8.3 item 12, `:638`); reachable views 19 by default, 21 with flags on (§8.3 item 16, `:642`); `aria-sort` only where a table is actually made sortable (§8.3 item 22, `:648`) | `OPERATION_LANTERN_ENGINEERING_BLUEPRINT.md` | VERIFIED BY INSPECTION |

## 2. Scope — the only two work packages in this spec

| WP | Name | Size | Order | Touches |
|---|---|---|---|---|
| **WP-02** | Navigation regroup + Routes workspace | P1 | first | `web/dashboard/dashboard.js`, `web/dashboard/dashboard.css`, `web/dashboard/index.html` (no new static element expected, so no `?v=` bump; bump only if `index.html` changes), tests, a11y harness, capture script |
| **WP-10** | Visual consistency pass | P2 | **after WP-02** (blueprint §3 line 116, §4.6 `:378`) | `web/dashboard/dashboard.css`, `web/dashboard/dashboard.js` (shared `dataTable` helper, row focus), tests, a11y harness, capture script |

WP-10 depends on WP-02 because the shared table helper and the row-focus rule land on the final
Routes tab markup and the final token block. Both WPs are **pure UI**: no backend route, no flag
change, no migration, no new read.

### 2.1 Permissions and hard constraints

- Frontend only: `web/dashboard/*` plus tests/harness/evidence. **No edit to `src/**`,
  `config/**`, `alembic/**`, `PHASE_MAP.md`, `APPROVALS.md`, `README.md`, accepted specs
  (Wave 1/2 specs, TBR-19, blueprint, design spec, roadmap) or `artifacts/phase15-wave1-*/**`,
  `artifacts/phase15-wave2-*/**`.**
- No new endpoint, no new poll entry, no change to the 15 s poll cycle or to `ENDPOINTS` paths.
- No write route, no mutating verb, no `console.writes_enabled` or `cloud_account.enabled` flip;
  no new browser storage key (`localStorage`/`sessionStorage`).
- No new dependency, no web font, no build step; `dashboard.js` stays ES5-compatible plain JS
  (the file's existing style) and passes `node --check`.
- Stay on `feat/operation-compass-c0-source-typing`; no branch, commit, merge, rebase or push.
- Never read `.env` or `secrets/**`; no key is printed or written to evidence.

## 3. Non-scope (explicitly excluded)

| Excluded | Why |
|---|---|
| Wave 4 (WP-07, WP-08, WP-09) | Blueprint §3 line 116 — separate spec |
| WP-06 part B (Spend window parity, URL persistence, `/admin/costs`/`/admin/latency` window params) | TBR-19 "Not in this slice" (`TBR-19_phase15_console_upgrade.md:70-74`), blueprint §9 item 7 (`:706`); `#tokens`/`#spend` keep no window param in Wave 3 |
| WP-11 | Deferred by D6 (`TBR-19_phase15_console_upgrade.md:46`) |
| Glasshouse (`src/sabiroute/**`), Compass (`web/compass/**`) | Other workstreams; untouched |
| Backend, admin routes, flags, migrations | Wave 3 is pure UI |
| Design-spec redesigns beyond the regroup | Overview redesign (§3.1), Requests redesign columns/drawer changes (§3.4), provider header with env-var name (§3.3 "new header"), Capabilities human labels (§3.3), Errors/Latency/Spend/Keys redesigns (§3.5–3.9), Configuration summary (§3.15) — **only the regroup, tabs, aliases and the WP-10 visual rules are in Wave 3**. The six folded panels render **unchanged** apart from the WP-10 table/focus rules |
| `?window=all\|7d\|30d` on Tokens/Spend | Design spec §1 mentions it; it is WP-06 part B territory and out of Wave 3 |
| `aria-sort` / making columns sortable | Blueprint §8.3 item 22: only where a table is actually made sortable; Wave 3 makes none sortable |
| `#routes?tab=deployments&focus=<deployment>` highlight parameter | Blueprint `:317`, `:319` mention the Models row link `#routes?tab=deployments&focus=<deployment>` "after WP-02". WP-02 retargets the Models link hash to `#routes?tab=deployments`; the `focus=` parameter (scroll/highlight the deployment row) is **PROPOSED** as a WP-02 stretch item — owner decides (§9 item 13). If not confirmed, Wave 2's `data-deployment` anchor stays as a plain deep link to the Deployments tab |

## 4. WP-02 — Navigation regroup + Routes workspace: behaviour

### 4.1 Rail groups and view map (7 group labels incl. Overview)

`VIEWS` stays the single registry; its `group` field changes and `renderRail()`'s hard-coded
`groups` array (`dashboard.js:657`) becomes a `GROUPS` array of `{ id, label }` in rail order.

| # | Group (label) | Members (view ids, in rail order) | Gated |
|---|---|---|---|
| 1 | Overview | `overview` | — |
| 2 | Traffic | `traces` (title **Requests**), `errors`, `latency` | — |
| 3 | Routes | `routes` (tabs, §4.2), `models` | — |
| 4 | Usage | `tokens`, `spend` | — |
| 5 | Access | `keys`, `endpoints` | — |
| 6 | Configuration | `flags`, `playground`, `seats`, `plugins` | `seats` & `plugins` hidden when `!seatDashboardEnabled()` (existing `gatedViewOff`); `playground` — see §4.7 |
| 7 | Developer | `protocol`, `webhooks`, `compare` | — |

- Titles and subs otherwise unchanged, with one rename: `traces` → `title: "Requests"` (blueprint
  §4.5 "rename Traces → Requests"; design spec §1). **The panel heading stays "Request traces"**
  (`dashboard.js:3261`) so the Wave 2 tests and a11y A16 title list do not move; a full Requests
  redesign is out of scope (§3). `PROPOSED — owner confirmation needed` (alternative: rename the
  heading too).
- `VIEWS` loses the six folded ids (`routing`, `radar`, `providers`, `cooldowns`, `chains`, `tools`)
  as **destinations** — they remain known only as *alias hashes* (§4.3) — and gains one
  `{ id: "routes", group: "Routes", title: "Routes", sub: "Deployments, radar, providers, cooldowns, chains, capabilities", icon: "route" }`.
- **Row count:** `VIEWS` today holds 22 rows (`dashboard.js:146-179`; `models` at `:170`). WP-02
  removes 6 (`routing`, `radar`, `providers`, `cooldowns`, `chains`, `tools`) and adds 1
  (`routes`) → **17 destinations**: overview, routes, traces, errors, latency, tokens, spend,
  models, keys, endpoints, flags, playground, seats, plugins, protocol, webhooks, compare.
  **Reachable by default: 15** (17 minus gated `seats`, `plugins`; 14 if `playground` is also
  hidden per the §4.7 alternative); **with flags on: 17**. Every one of the 22 pre-Wave-3 rows
  still **resolves**: 15 as destinations, 6 as alias hashes, and `models` stays a destination.
- `countFor("routing")` (`dashboard.js:881-894`) is re-keyed to `countFor("routes")` so the Routes
  row keeps the deployments count; `errors` and `tokens` keys are unchanged.
- Static tests pin the exact order and the 7 labels (blueprint §8.3 item 11).

### 4.2 Routes workspace — view id, tabs, panels

- View id `routes`; canonical hash `#routes` (= `?tab=deployments`).
- `state.routesTab` holds the active tab id (in-memory mirror only; **the URL is the only
  persistent state** — no storage).
- Tab table (ids are the URL values; labels are the visible tab text):

| Tab id | Tab label | Renders (unchanged builder) | Panel heading (stays) | Data source (already polled) |
|---|---|---|---|---|
| `deployments` | Deployments | `renderRoutes()` body — `routeTable` (`dashboard.js:2683-2741`) | "Deployments" | `health` (+ `metrics`) |
| `radar` | Radar | `buildRadarPanel()` (`:3990`) | "Radar" | `radar` |
| `providers` | By provider | `buildProvidersPanel()` (`:4083`) | "Providers" + "Concurrency gates" | `radar` |
| `cooldowns` | Cooldowns | `buildCooldownsPanel()` (`:4418`) | "Health and cooldowns" | `health` / `radar` (as today) |
| `chains` | Chains | `buildChainsPanel()` (`:2822`) | "Fallback chains" | `combos` (as today) |
| `capabilities` | Capabilities | `buildToolCatalogPanel()` (`:4366`) | "Tool catalog" (stays) | `tool-catalog` (as today) |

- Tab ids follow the design spec §3.3 and blueprint §4.5 (`deployments|radar|providers|cooldowns|chains|capabilities`).
  The label "Capabilities" for the `tools` view while its panel heading stays "Tool catalog" is
  flagged in §9 item 5.
- **One read, many tabs:** only the active tab's panel is built into the DOM; all six builders read
  the same already-polled `readDisplay` payloads. `renderStage()` adds one branch:
  `else if (state.view === "routes") { renderRoutesWorkspace(); }` and the six old `state.view ===`
  branches (`:1020-1036`) are removed. The poll (`load()`, `ENDPOINTS`, `RETAINED`) is untouched.
- **Unavailable tab:** a tab whose source never answered shows the existing honest empty/unreachable
  state from its builder (`tierEmpty` / `—` / `applyUnreachable()`), never "0" and never a poll
  state flip. Existing panel code paths apply; no new try/catch wrapper.
- **Cross-links:** Wave 2's Models deployment-row anchor (`#routing` + `data-deployment`, Wave 2
  W2-B) is retargeted to `#routes?tab=deployments` (keeps `data-deployment`). `focus=<deployment>`
  is owner item 13.

### 4.3 Hash grammar, `?tab=` parsing and alias redirects

`routeFromHash()` (`dashboard.js:6403-6436`) gains a Routes branch **before** the exact-`VIEWS`
loop, mirroring the existing `#requests` branch's style:

1. Strip `#` → `raw`. Split at the first `?` into `path` and `query`.
2. `parseHashQuery(query)` — a pure function in the shape of `parseTraceQuery` (`:2925-2941`):
   split on `&`, `key=value`, `decodeURIComponent`, `+` → space, unknown keys ignored; returns
   `{ tab: <id> }`.
3. Alias table (module constant, `PROPOSED` name `ROUTE_ALIASES`):

| Legacy hash | Resolves to | Tab |
|---|---|---|
| `#routes` | `#routes?tab=deployments` | `deployments` |
| `#routes?tab=<id>` | same, `<id>` ∈ tab table | `<id>` |
| `#routes?tab=<unknown>` | `deployments` (unknown tab ignored, no error) | `deployments` |
| `#routing` | `#routes?tab=deployments` | `deployments` |
| `#radar` | `#routes?tab=radar` | `radar` |
| `#providers` | `#routes?tab=providers` | `providers` |
| `#cooldowns` | `#routes?tab=cooldowns` | `cooldowns` |
| `#chains` | `#routes?tab=chains` | `chains` |
| `#tools` | `#routes?tab=capabilities` | `capabilities` |

4. **Resolution is in place:** an alias sets `state.view = "routes"` and `state.routesTab = <tab>`
   without rewriting `window.location.hash` (no `history.replaceState`, no extra history entry,
   Back stays truthful). `PROPOSED — owner confirmation needed` (§9 item 3; alternative: canonical
   `replaceState` redirect).
5. Canonical navigation writes the canonical hash: clicking a rail link to Routes or a tab sets
   `window.location.hash = "#routes?tab=<id>"`; the bare `#routes` alias omits the tab and lands
   on Deployments. Tabs always write `#routes?tab=<id>`.
6. A hash that matches neither Routes nor `#requests…` nor a `VIEWS` id still falls to `overview`
   (existing behaviour), and `gatedViewOff(id)` still wins for `seats`/`plugins` — so `#seats` and
   `#plugins` with the flag off still open Overview.
7. The Wave 2 `#requests`, `#requests/<id>`, `#requests?...`, `#traces/<id>` branches are
   **unchanged** and run first, in their existing order.

### 4.4 Tab ARIA and keyboard contract (Routes workspace)

Follows the Models precedent (`dashboard.js:3821-3890`) with a horizontal tablist:

- `<div class="routes-tabs" role="tablist" aria-label="Routes sections" aria-orientation="horizontal">`
  — accessible name **"Routes sections"** (blueprint §4.5).
- Each tab: `<button type="button" role="tab" id="routes-tab-<id>" aria-selected="true|false" aria-controls="routes-panel" tabindex="0|-1" data-a11y-key="routes-tab:<id>">` —
  roving `tabindex`, selected tab `0`, others `-1`.
- Panel: `<div id="routes-panel" role="tabpanel" aria-labelledby="routes-tab-<id>" tabindex="0">`
  containing the active tab's existing panel markup. Panels for inactive tabs are not rendered.
- Keyboard on the tablist (automatic activation, same keys as Models):
  `ArrowRight` / `ArrowDown` → next tab (wrap), `ArrowLeft` / `ArrowUp` → previous tab (wrap),
  `Home` → first, `End` → last. Each key `preventDefault()`s, sets the hash, and focuses the newly
  selected tab.
- Tab click → sets `window.location.hash = "#routes?tab=<id>"`.
- No `<select>` swap on mobile: the six tabs are short and fit one scrollable row at 390 px
  (`.routes-tabs { overflow-x: auto }` with token-only styling). `PROPOSED` (§9 item 6).
- `aria-orientation="horizontal"` is the default and is stated for contrast with Models.

### 4.5 Focus behaviour

- The existing unified `captureFocus()` / `restoreFocus()` (`dashboard.js:968-994`) already keys on
  `data-a11y-key` (`:958-959`, `:982`) and wraps `renderRail()` and `renderStage()` (`:625/:723`,
  `:1010/:1044`). Because tabs and rail links carry stable `data-a11y-key`s (`routes-tab:<id>`,
  `nav:<id>`), the 15 s poll and any `hashchange` re-render restore focus to the same control.
- After a tab activation (click or arrow key) the focused control is the newly selected tab
  (`#routes-tab-<id>`), which carries the hash; `restoreFocus` lands there because the key is on
  the control that was focused when the hash changed.
- Entering Routes by rail link focuses nothing new (the rail link keeps focus, existing behaviour).
- Leaving Routes to another view keeps the existing focus behaviour (rail link keeps focus).
- `renderRail()`'s click handler (`:679-686`) treats the Routes link's `href` (`#routes`) as the
  canonical destination; a click when already on Routes re-renders without adding history.
- No focus trap, no `role="dialog"`, no `aria-modal`, no `inert` on the stage (matches WP-05).

### 4.6 Rail groups — collapsible headers, desktop and mobile

- Each group is a `<div class="nav-group" role="group" aria-labelledby="nav-group-<slug>">` whose
  header is `<button type="button" class="nav-group-toggle" id="nav-group-<slug>" aria-expanded="true|false" aria-controls="nav-group-list-<slug>" data-a11y-key="nav-group:<slug>">` with the label text and a disclosure glyph (`aria-hidden`), plus `<div class="nav-group-list" id="nav-group-list-<slug>">`
  holding the group's `a.nav-item` links.
- Collapsed state lives **in memory only** (`state.railCollapsed = { overview: false, … }`), default
  **all expanded**; survives the 15 s `renderRail()` rebuild; no `localStorage`/`sessionStorage`
  (`test_phase15_dashboard_static.py` asserts no new storage). `PROPOSED` (§9 item 7).
- At ≤900 px the same markup sits inside the WP-05 slide-over; the toggle/scrim/`aria-expanded`/
  Escape/`matchMedia` contract of `initMobileNav()` (`dashboard.js:734-800`) is unchanged, and
  `initMobileNav()` still runs exactly once from `boot()` (`:6486`).
- Visible text of active link unchanged; `.nav-item.is-active .nav-item-sub` stays on `--text-2`
  (`dashboard.css:387-392`). Group toggle gets a `:focus-visible` ring (`--focus-ring`) so A15 stays
  green.
- The rail landmark keeps its name "Console navigation" and exactly one `aria-current="page"`.

### 4.7 Gating inside the new group (playground)

- `seats`/`plugins`: unchanged — `gatedViewOff` hides the rail row and the hash falls to Overview
  when `!seatDashboardEnabled()` (`dashboard.js:4169-4171`).
- `playground`: today the rail row shows always and the panel shows "Playground is off"
  (`:3634-3639`). Blueprint §4.5 marks `playground*` as "shown only when the server flag says so
  (existing `gatedViewOff` / `playgroundEnabled`)". **Proposed:** keep today's behaviour (row shown,
  honest off-state panel) — the off-state panel is the operator's only in-console explanation of
  the switch — and **not** add playground to `gatedViewOff`. `PROPOSED — owner confirmation needed`
  (§9 item 8; alternative: hide the row and route `#playground` → Overview like `#seats`).

### 4.8 WP-02 acceptance

1. Rail shows exactly 7 group labels in the order of §4.1; every pre-Wave-3 id resolves to a
   destination or a tab; no view is dropped.
2. `#routes`, `#routes?tab=<each of 6>`, and each legacy hash in §4.3 lands on the right tab with
   the right panel heading; `#routes?tab=bogus` lands on Deployments; `#seats`/`#plugins` with the
   flag off land on Overview.
3. Routes tablist: one named `role=tablist` ("Routes sections"), `aria-selected` exactly one,
   `aria-controls`/`aria-labelledby` resolve (A4), arrow/Home/End move selection and focus.
4. One poll cycle; `ENDPOINTS` paths unchanged; **no** new `getJSON`/`fetch` call in `renderRail`
   or `renderRoutesWorkspace`.
5. `tests/test_phase15_console_routing_table.py` (14 tests) still green: the probe's `/#routing`
   lands on the Deployments tab and the routing table is in `#stage` (the probe is not edited
   unless a selector legitimately moved).
6. `node --check web/dashboard/dashboard.js`; `ruff`/`mypy` clean (no Python changed); static
   tests and a11y harness green with the new checks (§6).
7. No storage write, no mutating verb, no colour literal outside token scopes.

## 5. WP-10 — Visual consistency pass: behaviour

### 5.1 Tokens — exact values (only in the token blocks)

Only two literals change, both inside the existing token scopes (`:root` at `dashboard.css:8` and
`:root[data-theme="light"]` at `:137`):

| Token | Theme | Today | Proposed | Contrast on `--panel` | `--panel-2` | `--panel-3` | `--canvas-2`/`--row-alt` | `--canvas` |
|---|---|---|---|---|---|---|---|---|
| `--text-3` | dark `:root` | `#82827A` (`:18`) | **`#8E8E86`** | 4.72 → **5.54** | 4.50 → **5.28** | 4.27 → **5.01** | 4.99 → **5.85** | 5.11 → **6.00** |
| `--text-3` | light `:root[data-theme="light"]` | `#6E6E66` (`:147`) | **`#66665F`** | 5.14 → **5.78** | 4.79 → **5.39** | 4.46 → **5.02** | 4.67 → **5.25** | 4.92 → **5.54** |

- All ratios computed with the WCAG 2.x relative-luminance formula (`VERIFIED BY RUNTIME` from the
  literals, not quoted from memory). Targets: dark `--text-3` **≥ 5.0:1 on every dark surface**
  (blueprint §4.6 `:378-397`, token table `:515`) — met with margin; light `--text-3` **≥ 4.5:1 on every light
  surface** (WCAG AA normal text) — met. `#8E8E86` is the blueprint's own example (§9 item 9,
  `:708`); `#66665F` is this draft's proposal for light (today's light `--text-3` already fails AA
  on `--panel-3` 4.46 and `--canvas-2` 4.67) — **owner item 2**.
- No other token value changes. `--text`, `--text-2`, `--border*`, `--focus-ring`, status colours,
  `--lime` and every composite stay as they are. `@media (prefers-contrast: more)` (`:1512-1515`)
  keeps lifting `--text-3` to `--text-2`.
- No new colour literal anywhere: the static fence `test_a_a12_a_t1_…` (`:525-547`) must stay green
  with **0** literals outside `:root` scopes and >40 inside.
- Typography: no new font, no new `@font-face`, no size change beyond what the two tokens imply;
  the table header/numeric `tabular-nums` rules stay (`dashboard.css:750-775`).

### 5.2 Sticky table headers — already true, now pinned

`table.data thead th` already carries `position: sticky; top: 0; background: var(--canvas-2)` at
`dashboard.css:750-763`. Blueprint §4.6 (`:378-397`, written before the table refactor) lists
"no sticky headers" as today's truth; that is stale. WP-10 therefore **keeps the existing rule and pins it** with a static
test (`position: sticky` and `top: 0` on `table.data thead th`, and its background is a token, not
a literal) and with a computed-style assertion in the a11y harness (§6, A21), rather than
re-adding a duplicate rule. The sticky background stays `--canvas-2` (blueprint §4.6 names
`--panel`); changing it would change every table's header band for no contrast gain (`--text-3` on
`--canvas-2` is 5.85 dark / 5.25 light after §5.1). `PROPOSED` (§9 item 9).

### 5.3 Row focus ring and interactive rows

- Add one rule in the tables section: `table.data tbody tr:focus-visible { outline: 2px solid var(--focus-ring); outline-offset: -2px; }`
  (negative offset so the ring is not clipped by `.table-wrap { overflow-x: auto }`,
  `dashboard.css:743`; same pattern as `.trace-row:focus-visible` at `:2126`). Token only.
- Rows that are interactive (today: the traces rows carrying `tabindex="0"` + `data-request-id`
  from Wave 2 W2-A; none else) already participate; a row that is not focusable never matches
  `:focus-visible`. WP-10 does **not** add `tabindex` to non-interactive rows (blueprint §8.3
  item 22 honesty: nothing to activate → nothing focusable). `PROPOSED` (§9 item 10).
- A15 ("every keyboard-focusable control shows a computed focus indicator", `:724-729`) must stay
  green: the new rule adds no focusable control, and any new control WP-02 adds (tabs, group
  toggles) carries a `:focus-visible` rule on `--focus-ring`.

### 5.4 `dataTable(cols, rows, opts)` — shared builder, opt-in adoption

- New helper `dataTable(cols, rows, opts)` in `dashboard.js` (placed beside the existing table
  helpers; pure DOM, no state, no network). Returns a `table.data` inside `.table-wrap`, with:
  `cols` = array of `{ key, label, num?, cell?(row) }` (or `{ text }`), `rows` = array of records,
  `opts` = `{ empty?: string|Node, rowKey?, rowAttrs?(row), onRow?(row) }`.
  Numeric cells get `class="num"`; a cell that is `null`/`undefined` renders `—`
  (`DASH`), never `0` (`test_dashboard_never_renders_an_unknown_count_as_zero` stays green);
  strings are inserted with `textContent` (never `innerHTML`) so
  `test_dashboard_renders_without_html_injection` stays green.
- **Adoption (opt-in, four panels — the blueprint's minimum list):** `buildPricingPanel`
  (`:3507`), `buildCostsPanel` (`:3550`), `buildTracesPanel` (`:3258`), `buildKeysPanel` (`:4720`).
  Each is converted so its rendered DOM is equivalent: same `table.data` class, same column
  order/labels, same `num` classes, same rows/attributes (`data-request-id`, `tabindex="0"` on
  trace rows, key rows' controls), same empty state. Their existing static/DOM tests must pass
  **unchanged**; where a test reads a specific builder's code text rather than the DOM it is
  noted in §6. Every other table (`routeTable`, `radarTable`, tokens, endpoints, flags, models
  detail, seats, plugins…) is left as is. `PROPOSED` (§9 item 11).
- No `aria-sort` anywhere: no column is made sortable by WP-10 (§3).

### 5.5 WP-10 acceptance

1. Token table of §5.1 applied; contrast recomputed in a static test and printed in the test
   output (dark `--text-3` on `--panel`, `--panel-2`, `--panel-3`, `--canvas-2`, `--canvas` ≥ 5.0;
   light ≥ 4.5 on all five).
2. `test_a_a12_a_t1_…` still green (0 literals outside `:root` scopes; >40 inside).
3. Sticky `table.data thead th` pinned (static + computed style).
4. `table.data tbody tr:focus-visible` rule present, token-only; A15 green.
5. `dataTable()` adopted by the four panels; their DOM-equivalent assertions green.
6. All views captured dark/light × 1440/390 (matrix in §7) showing the new `--text-3` and the row
   ring; a11y harness green (`EXPECTED_CHECKS` per §6).

## 6. Tests

| Test file | Added / changed assertions |
|---|---|
| `tests/test_phase15_dashboard_static.py` (existing; extend) | **WP-02:** rail `GROUPS` labels/order = the 7 of §4.1; 17-row `VIEWS` with no duplicate ids; `traces` title is "Requests"; `routeFromHash` parses `#routes?tab=<id>` via `parseHashQuery`, ignores unknown keys and unknown tabs → `deployments`; alias table has all six legacy hashes mapping to the tabs of §4.3; `#seats`/`#plugins` gated fallback preserved; Routes tablist markup strings (`role="tablist"`, `aria-label "Routes sections"`, `role="tab"`, `aria-selected`, `aria-controls="routes-panel"`, `role="tabpanel"`, `aria-labelledby`, roving `tabindex`, `ArrowLeft/Right/Home/End`); `routes-tab:<id>` `data-a11y-key`s; `renderStage` has one `state.view === "routes"` branch and none of the six old branches; no `getJSON(`/`fetch(` inside `renderRail` / the Routes workspace builder; group toggle `aria-expanded` + `aria-controls`; no `localStorage`/`sessionStorage` anywhere new; `countFor` keyed on `routes`. **WP-10:** token values `#8E8E86` / `#66665F` inside the right scopes; WCAG contrast recomputation from the literals (dark ≥ 5.0 on all five surfaces, light ≥ 4.5 on all five); `table.data thead th` `position: sticky` + `top: 0` + token background; `table.data tbody tr:focus-visible` outline uses `var(--focus-ring)`; `dataTable(` defined and referenced by the four adopters; `aria-sort` still absent; no `@font-face`/font dependency added |
| `tests/test_tbr19_wave2_scope.py` (**one line**) | `:380-383` — the pinned Models `VIEWS` entry changes `group: "Tier A"` → `group: "Routes"` (the only legitimate Wave 2 test edit; nothing else in the file). `PROPOSED` (§9 item 12) |
| `tests/test_tbr19_wave3_scope.py` (new) | Node-executed against the real `dashboard.js` helpers: `parseHashQuery` over `tab=radar`, `tab=radar&x=1`, `tab=`, `tab=%20radar`, `tab=deployments&tab=chains`; alias resolution for the six hashes (view `routes`, tab as §4.3); `#routes?tab=bogus` → `deployments`; `#requests?level=error` still parses (Wave 2 unchanged); `routeFromHash` never calls `history.replaceState`/`pushState`; `dataTable()` builds `table.data` with `.num` on numeric columns, `—` for null cells, `textContent`-only cells (a `<script>` string arrives as text), `opts.empty` renders when `rows` is empty; contrast function over the four pairs of §5.1 |
| `tests/test_phase15_console_routing_table.py` (existing, 14 tests) | **Unchanged** — the probe's `/#routing` alias must resolve to the Deployments tab and the table must render in `#stage`; expected to stay 14 green with zero edits. If a probe selector legitimately moved it is updated and the test count stays 14 |
| `tests/test_phase15_dashboard_serving.py`, `tests/test_rem_wave1_console_trust.py`, `tests/test_tbr19_wave1_scope.py`, `tests/test_admin_models.py`, `tests/test_phase15_a11y_tree_census.py` | Unchanged; still pass. `index.html` `?v=` query bump only if `index.html` changes (it should not: no new static element — tabs are built in JS) |
| `scripts/phase15_a11y_tree_verify.mjs` | **A16** adapted: `TIER_A_VIEWS` entries for the six folded views become `{ hash: "#routes?tab=<id>", current: "routes", titles: [...] }` (or keep visiting the legacy hash and check `nav:routes` current + the same titles — `PROPOSED`: visit the **legacy hash** so the alias is what A16 proves, expect `nav:routes` current); the titles list is unchanged ("Fallback chains", "Radar", "Health and cooldowns", "Providers" + "Concurrency gates", "Tool catalog"). View count unchanged (13 + seats when enabled). **New A20** (WP-02): routes tablist named "Routes sections", six tabs, exactly one `aria-selected="true"`, `ArrowRight` moves selection + focus + hash (`location.hash` becomes `#routes?tab=radar`) and the tabpanel's accessible name follows; `#routing` lands on tab `deployments` with `nav:routes` current; `#tools` lands on `capabilities`; `#routes?tab=bogus` lands on `deployments`. **New A21** (WP-10): on a data table, `thead th` computed `position` is `sticky`; a focusable data row shows a computed outline colour equal to `--focus-ring` and a width ≥ 2 px. `EXPECTED_CHECKS` 21 → **23** (`PROPOSED`, §9 item 4) |
| `scripts/phase15_console_table_probe.mjs` | Unchanged (it already navigates `/#routing` at `:632`, which now proves the alias) |
| `scripts/phase15_browser_verify.py` | Unchanged (seed only; no view list) |

Commands for the gate run (from the repo root `"/Users/airm2/My ML Hub/SabiRoute"`):

```
./.venv/bin/python -m pytest -q tests/test_tbr19_wave3_scope.py tests/test_phase15_dashboard_static.py tests/test_tbr19_wave2_scope.py tests/test_phase15_console_routing_table.py tests/test_phase15_dashboard_serving.py tests/test_rem_wave1_console_trust.py tests/test_tbr19_wave1_scope.py tests/test_admin_models.py tests/test_phase15_a11y_tree_census.py
./.venv/bin/python -m pytest -q $(grep -rl "dashboard.js" tests/*.py)
./.venv/bin/python -m pytest -q
./.venv/bin/ruff check web tests src
./.venv/bin/mypy src
node --check web/dashboard/dashboard.js
```

## 7. Evidence to produce with the implementation

Path convention (follows Wave 1 and Wave 2): `artifacts/phase15-wave3-<YYYY-MM-DD>/` — proposed
`artifacts/phase15-wave3-2026-12-22/` when built the same day (`PROPOSED`, blueprint §9 item 10).

1. `LEDGER.md` — one row per gate with counts.
2. Pytest output for §6 (touched/new files, the `dashboard.js`-reading set — 198 at Wave 1 close,
   must not drop — and the full-suite baseline; the known pre-existing `test_harness_conformance_r2b.py`
   pin drift is reported, not fixed).
3. `a11y-tree-live-run.json` — A0–A21 + Z0, 23/23, `EXPECTED_CHECKS = 23`.
4. `capture-wave3.mjs` + `shots/` — a live capture in the shape of
   `artifacts/phase15-wave2-2026-12-22/capture-wave2.mjs` (headless Chrome against a test-local
   gateway, stub or live `--wb` run as Wave 2 used; no key printed). **Capture matrix:** the 17
   destinations × 4 combos (dark/light × 1440/390) **plus** the 6 Routes tabs on `#routes?tab=<id>`
   × 4 combos → proposed `(17 + 6) × 4 = 92` images (the blueprint's "21 views" becomes "every
   destination and every tab"); `PROPOSED` (§9 item 14; alternative: 21 legacy hashes × 4 = 84 as
   the blueprint's wording).
5. `live-report.json` — every captured destination/tab rendered, 0 console errors, 0 failed admin
   reads (same counters as Wave 2's capture).
6. Contrast numbers from the static test (dark/light × five surfaces), copied into `LEDGER.md`.
7. A short visual review note against `artifacts/phase15-upgrade-2026-12-21/shots/` (what changed:
   `--text-3` lift, row ring, sticky header confirmation, regroup screenshots).

## 8. Rollback

- Revert `web/dashboard/dashboard.js`, `web/dashboard/dashboard.css` (and `index.html` if touched)
  to the Wave 2 tree state; restore the one `tests/test_tbr19_wave2_scope.py` line; delete
  `tests/test_tbr19_wave3_scope.py`; revert the harness A16/A20/A21 and `EXPECTED_CHECKS` to 21;
  remove `artifacts/phase15-wave3-*/`. No data, schema, flag or backend state exists to undo.
- WP-02 and WP-10 roll back independently (WP-10 is CSS literals + one helper + four adopted panels).

## 9. Owner gate

- [x] **W3-A (WP-02 regroup):** 7 groups as §4.1; `traces` title "Requests" with panel heading
  "Request traces" kept; `models` under Routes; every legacy id still resolves.
- [x] **W3-B (WP-02 Routes workspace):** `routes` view with tabs `deployments|radar|providers|cooldowns|chains|capabilities` (§4.2);
  tablist "Routes sections", roving tabindex, arrow/Home/End, `aria-controls`/`aria-labelledby`,
  tabpanel; state in URL only; alias table and in-place resolution as §4.3; collapsible rail
  groups in memory only (§4.6); playground gating as proposed (§4.7).
- [x] **W3-C (WP-02 settings):** `EXPECTED_CHECKS` 21 → 23 with A20 (Routes tablist + aliases) and
  A21 (sticky header + row ring); A16 adapted to the aliases without losing a view; the one
  `tests/test_tbr19_wave2_scope.py:380` line updated to `group: "Routes"`.
- [x] **W3-D (WP-10 tokens + visual):** dark `--text-3 #8E8E86`, light `--text-3 #66665F` (§5.1);
  sticky header kept and pinned; `tr:focus-visible` ring on `--focus-ring`; `dataTable(cols, rows, opts)`
  adopted by pricing, costs, traces, keys; no new literal, dependency or font.
- [x] **W3-E (fence):** frontend only; no backend, flag, migration, write route, new dependency, new
  storage key or new poll; Wave 1/2 code, tests (but the one line) and evidence untouched; Wave 4,
  WP-06 part B, WP-11, Glasshouse and Compass not started.
- [x] **W3-F:** stay on `feat/operation-compass-c0-source-typing` @ `e3c0730`; no branch, commit,
  merge, rebase or push without a separate owner instruction; evidence under
  `artifacts/phase15-wave3-<date>/`; phase retained at Phase 15 (no new phase number).

### Open items — resolved by this draft vs needing owner confirmation

| # | Item (blueprint §9 / §8.3) | Status in this draft | Owner action |
|---|---|---|---|
| 1 | Spec file name `docs/planning/TBR-19_WAVE3_SCOPE_SPEC.md` and entry title `## TBR-19 Wave 3 scope (WP-02, WP-10): **Accepted (date, owner)**` (blueprint §9 item 1, `:700`) | `PROPOSED` in this file | confirm at acceptance |
| 2 | WP-10 `--text-3` hex: dark `#8E8E86` (blueprint's example) **and** light `#66665F` (blueprint §9 item 9 names dark only, `:708`) | **Resolved as concrete proposal** §5.1 with measured ratios | confirm both hexes |
| 3 | Requests view id (`traces` kept, `#requests`/`#traces` aliases as Wave 2) and alias handling; in-place alias resolution without `replaceState` (blueprint §9 item 8, `:707`) | **Resolved as concrete proposal** §4.1, §4.3 | confirm |
| 4 | a11y numbering A20/A21 and `EXPECTED_CHECKS` 21 → 23; A16 visits legacy hashes | `PROPOSED — owner confirmation needed` §6 | confirm |
| 5 | Tab label "Capabilities" for the `tools` view while the panel heading stays "Tool catalog" | `PROPOSED — owner confirmation needed` §4.2 | confirm or rename the heading |
| 6 | No `<select>` swap for Routes tabs at ≤640 px (horizontal scroll row instead) | `PROPOSED — owner confirmation needed` §4.4 | confirm |
| 7 | Collapsible rail group headers at all widths, all expanded by default, in-memory state only | `PROPOSED — owner confirmation needed` §4.6 | confirm |
| 8 | `playground` rail row stays visible when the flag is off (honest off-state panel) instead of hiding like `seats`/`plugins` | `PROPOSED — owner confirmation needed` §4.7 | confirm |
| 9 | Sticky header: blueprint's `background: var(--panel)` vs the existing `var(--canvas-2)` — keep `--canvas-2` (already sticky at `dashboard.css:759-762`) | `PROPOSED` §5.2 | confirm |
| 10 | `tr:focus-visible` ring only on rows that are already focusable (traces rows); no `tabindex` added to inert rows | `PROPOSED` §5.3 | confirm |
| 11 | `dataTable()` adoption list: pricing, costs, traces, keys (the blueprint minimum); all other tables left as is | `PROPOSED` §5.4 | confirm |
| 12 | The single Wave 2 test edit `tests/test_tbr19_wave2_scope.py:380` (`group: "Tier A"` → `"Routes"`) | `PROPOSED — owner confirmation needed` §6 | confirm |
| 13 | Models deployment-row link retarget `#routing` → `#routes?tab=deployments`; optional `focus=<deployment>` highlight | **owner 2026-12-22:** retarget confirmed (keeps `data-deployment`); `focus=` **DEFERRED** — not in Wave 3 | done (amendment recorded) |
| 14 | Evidence folder `artifacts/phase15-wave3-<date>/` (blueprint §9 item 10, `:709`); capture matrix 17 destinations + 6 tabs × 4 combos (92 images) vs 21 legacy hashes × 4 (84) | `PROPOSED` §7 | confirm matrix |
| 15 | Phase retained at **Phase 15** (no new phase number) | `PROPOSED` — blueprint §3 row and TBR-19 "no new phase number" (`TBR-19_phase15_console_upgrade.md:70-74`) | confirm |
| 16 | Nav group count 7 labels incl. Overview (blueprint §8.3 item 11, `:637`); Seats/Plugins under Configuration (§8.3 item 12, `:638`) | already recorded in blueprint; pinned in WP-02 tests | — |

## 10. `[BE-check]` register

Items carried forward from the blueprint that touch Wave 3, plus the checks the builder must
make before claiming a WP done. None of these is a backend change for Wave 3.

| # | Item | Tag | Who closes it | Wave 3 impact |
|---|---|---|---|---|
| B1 | Blueprint §9 item 8 — Requests view id (`traces` vs `requests`) and alias handling (`:707`) | `PROPOSED — owner confirmation needed` | owner | §4.1/§4.3 proposal; confirm before build |
| B2 | Blueprint §9 item 9 — dark `--text-3` hex (≥ 5:1), and whether light `--text-3` also changes (`:708`) | `PROPOSED — owner confirmation needed` | owner | §5.1 proposal |
| B3 | Blueprint §9 item 10 — evidence folder naming (`:709`) | `PROPOSED — owner confirmation needed` | owner | §7 |
| B4 | `[BE-check]` BP-stale-1 — blueprint §4.6 "no sticky headers" / "`--surface`/`--bg` not token names" is stale against this tree: sticky exists at `dashboard.css:759-762`; tokens are `--canvas/--panel/...` | resolved by inspection | builder records in ledger | §5.2 — keep and pin, do not re-add |
| B5 | `[BE-check]` probe-alias — `scripts/phase15_console_table_probe.mjs:632` navigates `/#routing` and must still find the routing table in `#stage` after the alias | must hold at build | builder verifies with `tests/test_phase15_console_routing_table.py` | §4.3/§6 |
| B6 | `[BE-check]` a16-count — A16 visits all 13 listed views via `[data-a11y-key="nav:<view>"]` (`:966`); after regroup six of them mark `nav:routes`, so the harness must check `current: "routes"` for them and must not drop a view | must hold at build | builder verifies a11y 23/23 | §6 |
| B7 | `[BE-check]` a15-ring — the new tab and group-toggle focusables must carry `:focus-visible` on `--focus-ring`; A15 ringless list stays empty | must hold at build | builder verifies A15 in the a11y JSON | §4.4/§4.6/§5.3 |
| B8 | `[BE-check]` no-poll — Routes workspace adds no `getJSON`/`fetch`; `ENDPOINTS` paths unchanged; one poll cycle | must hold at build | builder greps + static test | §4.2/§4.8 |
| B9 | `[BE-check]` storage — no `localStorage`/`sessionStorage` new anywhere (tab state and collapsed groups are in memory) | must hold at build | builder static test | §4.2/§4.6 |
| B10 | Blueprint §9 item 12 — commit instruction/branch (owner decision, D7, `:711`) | owner decision | owner | not Wave 3; nothing committed |
| B11 | Untouched by design: blueprint §9 items 5 (D4 config summary — Wave 4), 6 (D5 percentiles — Wave 4), 7 (WP-06 part B — unscheduled), 11 (WP-11 deferred) | out of Wave 3 | owner (future scope) | confirmed not started |

## 11. Traceability

| Source | Requirement | Where in this spec |
|---|---|---|
| Blueprint §3 line 116 | Wave 3 = WP-02 then WP-10; this spec file and APPROVALS entry title | Header; §2; §9 item 1 |
| Blueprint §4.5 `:343-374` | Groups, Routes tabs, aliases, tablist ARIA, one poll, mobile slide-over, test plan, evidence, rollback | §4.1–§4.8; §6; §7; §8 |
| Blueprint §4.6 `:378-397` | Token change, sticky header, row ring, `dataTable`, `aria-sort` rule, tests, evidence | §5.1–§5.5; §6; §7 |
| Blueprint §5 `:504`, `:515`, `:522`, `:546-547` | Tabs ARIA contract; `--text-3` lift; no literal outside tokens; Routes tablist named "Routes sections"; row focus ring; A15 stays 0 | §4.4; §5.1; §5.3; §6 |
| Blueprint §8.3 items 11, 12, 16, 22 (`:637`, `:638`, `:642`, `:648`) | 7 group labels; Seats/Plugins under Configuration; reachable counts; `aria-sort` honesty | §4.1; §4.7; §5.4; §9 item 16 |
| Blueprint §9 items 8–10 (`:707-709`) | Requests id/aliases; dark `--text-3`; evidence naming | §9 items 2, 3, 14; §10 B1–B3 |
| Design spec §1 (`:7-31`) | Group/view/hash table; collapsible headers; slide-over ≤900 px; gated destinations | §4.1; §4.3; §4.6; §4.7 |
| Design spec §3.3 (`:105-118`) | Routes workspace tabs, URL state, tablist, acceptance | §4.2; §4.3; §4.4; §4.8 |
| Design spec §2.2 (`:41-43`) | DataTable sticky/sort semantics; row focus model | §5.2–§5.4 |
| Roadmap Phasing / gates (`:35-37`, `:51-57`) | WP-02 then WP-10; no protected path; no phase number | §2; §2.1; §9 item 15 |
| TBR-19 D1–D7 (`TBR-19_phase15_console_upgrade.md:42-48`), "Not in this slice" (`:70-74`) | Wave scope; no new phase number; WP-11 deferred by D6 | Header; §3; §9 item 15; §10 B10–B11 |
| Wave 2 spec W2-A…W2-F (`TBR-19_WAVE2_SCOPE_SPEC.md:495-524`) | Wave 2 code/evidence untouched except one test line | Header; §2.1; §6; §9 item 12 |

### Draft APPROVALS entry (for the owner to accept; **not** written to `APPROVALS.md` by this draft)

```
## TBR-19 Wave 3 scope (WP-02, WP-10): **Accepted (YYYY-MM-DD, owner)**

Basis: the owner's acceptance of YYYY-MM-DD, verbatim:

> <owner message verbatim>

- **Spec:** `docs/planning/TBR-19_WAVE3_SCOPE_SPEC.md` (status line accepted YYYY-MM-DD, §9 boxes W3-A…W3-F ticked).
- **Covers:** Wave 3 only — WP-02 (navigation regroup into 7 operator groups, Routes workspace with six tabs, `#routes?tab=` grammar and six legacy aliases, tablist/keyboard/focus contract) and WP-10 (token-only `--text-3` lift dark/light, sticky header kept and pinned, `tr:focus-visible` ring, shared `dataTable()` in four panels); pure UI, no backend/flag/migration; phase retained at Phase 15.
- **Does not cover:** Wave 4 (WP-07–WP-09), WP-06 part B, WP-11, Glasshouse, Compass, backend/flags/migrations, design-spec redesigns beyond the regroup.
- **Next:** build WP-02 then WP-10 per the accepted spec; gates as §6; evidence under `artifacts/phase15-wave3-<date>/`.

Approved by: ________ (owner) Date: ________ Conditions: Wave 3 only, under TBR-19 and D1–D7
```

Approved by: ________ (owner) Date: ________ Conditions: Wave 3 only, under TBR-19 and D1–D7
