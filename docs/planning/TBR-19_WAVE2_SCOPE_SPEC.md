# TBR-19 Wave 2 scope spec — make routing legible: request detail drawer + Models view

- **Supersedes:** nothing — new file (`docs/planning/TBR-19_WAVE2_SCOPE_SPEC.md` did not exist).
  Companion to the accepted `docs/planning/TBR-19_WAVE1_SCOPE_SPEC.md`; builds on
  `docs/planning/OPERATION_LANTERN_ENGINEERING_BLUEPRINT.md` §3 (Wave 2 row, line 115) and
  §4.3–4.4.
- **Linked from:** `docs/planning/OPERATION_LANTERN_ENGINEERING_BLUEPRINT.md` §3 (Wave 2
  prerequisite spec) and §9 items 2–4.
- **Owner instruction (verbatim, draft request):** "Next task: draft the scope spec for Wave 2
  only — WP-04 (request-detail drawer + Outcome column + CSV) and WP-03 (Models view,
  logical-model grouping) — at a new file `docs/planning/TBR-19_WAVE2_SCOPE_SPEC.md`, for my
  owner acceptance in `APPROVALS.md`." Draft only: no implementation.
- **Status:** **Accepted (2026-12-22, owner)** — recorded verbatim in
`docs/planning/APPROVALS.md` under `## TBR-19 Wave 2 scope (WP-04, WP-03): **Accepted (2026-12-22, owner)**`;
build instruction given in the same owner message. W2-A…W2-F and §9 owner confirmations `#1`, `#5`, `#6`,
`#7` and W2-C are owner-confirmed (2026-12-22); the remaining named `PROPOSED` items follow the owner's
"W2-A through W2-F and the §9 owner confirmations" acceptance.
- **Parent slice:** TBR-19 "Phase 15 console upgrade" (accepted 2026-12-21,
  `docs/planning/TBR-19_phase15_console_upgrade.md`); D1–D7 accepted. **D3** = logical-model
  grouping is a backend read `GET /admin/models` (`TBR-19_phase15_console_upgrade.md:44`).
  D5 (latency percentiles) is **Wave 4**, not Wave 2, and is not in this spec.
- **Predecessor:** Wave 1 (WP-05, WP-06 part A) is implemented and gate-green in the working
  tree; ledger `artifacts/phase15-wave1-2026-12-22/LEDGER.md`. **Wave 2 must not rebuild or
  modify any Wave 1 code, test or evidence.**
- **Tree inspected:** branch `feat/operation-compass-c0-source-typing` @ `e3c0730` with the
  uncommitted Wave 1 changes, the WP-01 fix and the C0 edits present. Verified with
  `git branch --show-current` / `git rev-parse --short HEAD`; no branch was switched.
- **Files cited (verified by reading this tree):** `web/dashboard/dashboard.js` (5,839
  lines), `web/dashboard/index.html` (43), `web/dashboard/dashboard.css` (2,055),
  `src/sabiroute/api/admin.py` (1,872), `src/sabiroute/api/radar_admin.py` (294),
  `src/sabiroute/monitoring/request_log.py` (234), `src/sabiroute/routing/policies.py`,
  `src/sabiroute/routing/combos.py` (140), `src/sabiroute/policy.py` (279),
  `src/sabiroute/gateway.py`, `src/sabiroute/main.py`,
  `scripts/phase15_browser_verify.py` (98), `scripts/phase15_a11y_tree_verify.mjs` (1,184),
  `tests/test_phase15_dashboard_static.py` (1,826), `tests/test_tbr19_wave1_scope.py` (216),
  `config/routes/*.yaml`, `config/combos/reliable.yaml`, `config/config.yaml`.
- **Baseline measured at Wave 1 close (2026-12-22, from the Wave 1 ledger):** targeted Wave 1 +
  Phase 15 tests 124 passed; tests reading `dashboard.js` 198 passed; full pytest 5,070 passed,
  2 pre-existing failures (`tests/test_harness_conformance_r2b.py`, environment version drift),
  11 skipped; `ruff check web tests src` clean; `mypy src` 356 files clean; `node --check` ok;
  live harness 21 views × 4 combos, 0 console errors, 0 failed admin reads; a11y 19/19
  (A0–A17 + Z0, `EXPECTED_CHECKS = 19` at `scripts/phase15_a11y_tree_verify.mjs:1120`).

## 1. What is true today (verified)

| Area | Current state | Where |
|---|---|---|
| Traces view | `renderTraces()` appends `buildTracesPanel()`; header "Request traces", sub "Why each request went where it went. No prompt or completion is stored." | `dashboard.js:2851`, `:2889-2895` |
| Traces toolbar | Level (`all`/`info`/`warn`/`error`), Since (`""`/`1h`/`24h`/`7d`), Find `input[type=search]`, Pause/Resume live, Auto-scroll on/off (TBR-18 slice 4) | `dashboard.js:2897-2953` |
| Traces table | **6 columns**: Time, Level, Deployment, Status, Attempts, Latency. Rows are plain `<tr>`: no `tabindex`, no click/key handler | `dashboard.js:2977-2997` |
| Traces paging | `Load more` calls `tracesLoadMore()` with `before=<oldest ts>` + current filters; absent once a page came back empty | `dashboard.js:3002-3013`, `:3040-3073` |
| Traces request | `ENDPOINTS.traces = "/admin/requests?limit=50"` (`ENDPOINTS` map `:82-126`, `traces` at `:111`); `tracePath()` rebuilds `limit`, `level`, `since`, `q`, `pause`; `tracesReload()` rewrites `ENDPOINTS.traces` and calls `load()` | `dashboard.js:2856-2865`, `:3028-3036` |
| Trace state | `state.traceLevel`, `traceSince`, `traceQuery`, `tracePause` (`:425-428`); `traceOlder`, `traceOlderCursor`, `traceOlderDone`, `traceAutoScroll` (`:483-488`) | `dashboard.js` |
| Traces payload (server) | `GET /admin/requests` query `level`, `since` (presets `1h|24h|7d|30d` or ISO), `q`, `pause`, `before`, `limit` (1–200, default 50); response `level`, `since`, `q`, `pause`, `paused`, `before`, `limit`, `capacity`, `count`, `items`, `definitions` | `admin.py:630-635`, `:678-737` |
| Row shape (server) | `request_id`, `ts` (ISO seconds), `level` (`info`/`warn`/`error`), `protocol`, `requested_model`, `deployment` (nullable), `status` (int), `surface`, `failure_category` (nullable), `prompt_tokens`, `completion_tokens`, `total_tokens` (nullable ints), `actual_cost_usd` (decimal string or **null**), `latency_ms`, `attempts` (**int count**, not a list), `policy`, `candidates` (list, policy order), `capability_excluded` (dict deployment → list of reasons), `unhealthy` (list), `selection_reason` (nullable) | `request_log.py:136-156`, `:54-96`, `:219-228` |
| Level rule (server) | `level_for(status, failure_category)`: `>=500` or category in `{server,timeout,transport,provider_unavailable,upstream_error}` → `error`; `>=400` → `warn`; else `info` | `request_log.py:40-51` |
| Not in the payload | per-attempt latency, per-candidate ruling beyond `capability_excluded`/`unhealthy`, streaming flag; no content field exists at all | `request_log.py:112-156`, `:54-96` |
| Trace seed | `seed(state)` seeds metrics/health/latency/usage/errors only — **no request-log rows** | `scripts/phase15_browser_verify.py:66-82` |
| Request log singleton | `REQUEST_LOG = RequestLog()` module-level (`request_log.py:232`); `admin.py` imports it directly (`admin.py:24`) — not an attribute of `GatewayState`. `record()` signature: keyword-only `request_id, protocol, requested_model, deployment, status, failure_category, tokens, actual_cost_usd, latency_ms, attempts, surface=None` | `request_log.py:112-126`, `:232` |
| Hash routing | `routeFromHash()` strips `#` and matches **exact** `VIEWS[i].id` (and `!gatedViewOff(id)`); anything else falls back to `overview` — so `#requests`, `#requests/<id>`, `#traces/<id>` resolve to Overview today. `boot()` listens to `hashchange` → `routeFromHash(); renderRail(); renderStage();` | `dashboard.js:5752-5759`, `:5763-5767` |
| Esc handling today | `boot()` registers one document `keydown` Esc handler that clears `state.sel`/`hover`/`filter` and returns early when all are empty | `dashboard.js:5771-5779` |
| Views | `VIEWS` has 21 ids (`overview … plugins`); no `models` entry; groups `Console`/`Observe`/`Tier A`; `renderStage()` switches on `state.view` | `dashboard.js:140-172`, `:987-1021` |
| Poll | `load()` iterates `Object.keys(ENDPOINTS)`, skips `gatedViewOff(name)`, fetches each with `getJSON`; `RETAINED` keeps the last good payload for stale display | `dashboard.js:5662-5720`, `:130-138` |
| CSV plumbing | `downloadCSV(filename, cols, rows, rowNoun)` (WP-06A), `exportUsageCSV`, `exportCostsCSV`, `exportPricingCSV`; filenames `sabiroute-<kind>-<localDayString(new Date())>.csv`; blank-for-null | `dashboard.js:5142-5210` |
| Copy helper | `copyText` / `copyButton(text, label)` — `aria-label` carries the target | `dashboard.js:4675`, `:4695` |
| No Models read | no `/admin/models` route anywhere in `src/`, no `models` endpoint in `ENDPOINTS`, no `renderModels` | verified by grep |
| Backend sources for grouping | `GatewayState.policies` (`PolicyRegistry`) and `GatewayState.combos` (`ComboRegistry`) are built at startup; routes come from `config/routes/*.yaml` (`RoutingPolicy`: `name`, ordered `deployments`, `strategy`, `max_attempts`, `required_capabilities`), combos from `config/combos/*.yaml` (`Combo`: `name`, ordered `deployments` tuple, `strategy`, `max_attempts`); both validated against the deployment registry at load | `gateway.py:117-120`, `:384-424`, `:643-646`; `routing/policies.py:14-19`, `:83-153`; `routing/combos.py:39-53`, `:82-113`; `policy.py:47-64` |
| Deployment read | `_radar_rows(state)` returns one row per deployment with `deployment`, `upstream_model`, `provider` (`_provider_of`, `:49-59`), `status`, `observed`, `healthy`, `priced`, `input_per_million_tokens`, `output_per_million_tokens` (strings or null), `capabilities` (true/false/"unknown"), `unknown_capabilities` | `radar_admin.py:49-59`, `:61-100`, `:103-138` |
| Admin router pattern | `APIRouter(prefix="/admin", tags=[...], dependencies=[Depends(require_admin_key)])`; radar admin mounted in `main.py` next to the other admin routers | `radar_admin.py:38-42`; `main.py:463`, `:515` |
| Seeded config | 6 route files (`cheap`, `coding`, `fast`, `reasoning`, `research`, `ultimate`), 1 combo (`reliable`), 14 deployments (`model_name` entries in `config/config.yaml`) | `config/routes/`, `config/combos/reliable.yaml`, `config/config.yaml` |
| a11y harness | Headless CDP tree dump against the served app; 19 checks (A0–A17 + Z0), `EXPECTED_CHECKS = 19`; args `--url`, `--out`, env `PHASE15_ADMIN_KEY` | `scripts/phase15_a11y_tree_verify.mjs:22-24`, `:51-52`, `:559-561`, `:1120` |

## 2. Scope — the only two work packages in this spec

| WP | Title | Why it is Wave 2 |
|---|---|---|
| WP-04 | Request detail drawer + Outcome column + CSV (with trace seed fixture) | A trace row today says a request settled but not why, and the list cannot be read as outcomes or exported. Frontend-only plus a test-only harness fixture. |
| WP-03 | Models view + `GET /admin/models` (D3) | "What logical models exist, which deployments serve them, via which provider, at what price, with what capability?" is the product promise of TBR-19 and has no read today; D3 already chose a backend read. |

**Explicitly out of this spec** (later waves or deferred):
- WP-06 part B (window parity, URL persistence, `/admin/costs` or `/admin/latency` window
  parameters) — unscheduled; W1-C still holds.
- WP-02 navigation regroup, Routes workspace tabs, title rename to "Requests", alias map
  `#routing`/`#radar`/… — Wave 3. This spec accepts the `#requests` alias for the view but does
  not regroup the rail or rewrite any other alias.
- WP-10 visual pass, WP-07 keys depth, WP-08 `/admin/config/summary` (D4), WP-09 latency
  percentiles (D5, Wave 4), WP-11 (deferred D6).
- Any access-log/request-log persistence, any new ring, any change to `RequestLog` or
  `/admin/requests` or `/admin/requests/recent` — **none**.
- Any write route, any flag default change, any migration, any new dependency or build step.

## 3. Permissions and hard constraints

- **WP-04 is frontend-only plus a test harness fixture.** Files touched:
  `web/dashboard/dashboard.js`, `web/dashboard/dashboard.css`, `web/dashboard/index.html`
  (one static empty drawer root), `scripts/phase15_browser_verify.py` (seed rows),
  `scripts/phase15_a11y_tree_verify.mjs` (new checks), tests. No `src/` change for WP-04.
- **WP-03's only backend change is the D3 read.** One new admin-authenticated read-only module
  `src/sabiroute/api/models_admin.py` exposing `GET /admin/models` (contract §5.1), one router
  mount line in `src/sabiroute/main.py` beside the radar router (`main.py:463`, `:515`), and one
  new test file `tests/test_admin_models.py`. Nothing else in `src/` changes. **This is the one
  point where the Wave 1 "frontend-only" rule is relaxed, and only because D3 accepted it on
  2026-12-21** (`TBR-19_phase15_console_upgrade.md:44`). It is owner box **W2-C** below.
- **No write route, no flag change.** `GET /admin/models` is a read; all default-off flags stay
  off (`console.writes_enabled`, `console.playground_enabled`, `seat_dashboard.enabled`,
  `harness_plane.enabled`, `cloud_account.enabled`). No migration, no new dependency, no build
  step.
- **D02, TBR-14 and the Phase 20 → 58 → 59 sequence are unchanged.** TBR-14's six
  key-lifecycle write routes are untouched; the read-only console posture is unchanged.
- **No new browser storage.** The open drawer id and the selected Models tab are in memory
  and/or the URL hash only. No new `localStorage`/`sessionStorage` key.
- **Poll:** WP-04 adds **no** endpoint — `/admin/requests` is already the polled read; the
  drawer reads from the payload already held and never fetches. WP-03 adds **one** read to the
  existing poll cycle (`ENDPOINTS.models = "/admin/models"`, `RETAINED.models = 1`) because the
  route is always mounted (admin auth only, no flag) — same as `/admin/radar`. No second poll
  loop, no on-demand fetch from the drawer.
- **Honest surfaces:** unknown cost/price/tokens render `—`, never `0`; an outcome word is
  never derived from a missing field (missing evidence → `—`); no prompt, completion or
  request content is stored, displayed or exported anywhere; the privacy sentence is present
  on the list, in the drawer and in the CSV rule note.
- **Every legacy hash id keeps resolving**; the 21 existing view ids are untouched; `models` is
  additive (22 declared views, 20 reachable at default flags).
- **Never edit** `APPROVALS.md`, `PHASE_MAP.md`, accepted docs, accepted specs, the Phase 15
  docs, `artifacts/phase15-upgrade-2026-12-21/`, or `artifacts/phase15-wave1-2026-12-22/`.
- **Wave 1, WP-01 and C0 stay untouched.** The Wave 1 changes (`initMobileNav`, the Spend
  caption, `downloadCSV` and the two exports, the six Wave 1 tests, the A17 check, the Wave 1
  harness capture) are not edited, reverted or amended; Wave 2 adds adjacent code only. New
  code reuses `downloadCSV` as it is (no change to its signature or bytes).
- **Protected paths untouched** (`.env*`, `uv.lock`, `.github/**`, `.mcp.json`, `.claude/**`,
  `.playwright-cli/**`, `brag-output/**`, `reports/provider_verification.json`).
- **Stay on the current checkout;** no branch, commit, merge, rebase or push without a
  separate owner instruction (D7).

## 4. WP-04 — Request detail drawer + Outcome column + CSV: behaviour

**Files:** `web/dashboard/dashboard.js`, `web/dashboard/dashboard.css`,
`web/dashboard/index.html`, `scripts/phase15_browser_verify.py`,
`scripts/phase15_a11y_tree_verify.mjs`, tests.

### 4.1 Outcome derivation (pure client function)

One pure function `traceOutcome(row)` returns `{ word, detail }` from row fields only. Rule
order (first match wins); never a green word from missing evidence:

| # | Condition (row fields) | Word | Detail (secondary text in the drawer) |
|---|---|---|---|
| 1 | `level === "error"` or `level === "warn"` | `Failed` | `failure_category` if non-empty, else `HTTP <status>` if status present, else `—` |
| 2 | `level === "info"` and `deployment` null/empty and `capability_excluded` non-empty | `Capability-excluded` | count of excluded deployments, e.g. `2 excluded` |
| 3 | `level === "info"` and `deployment` present and `attempts` is a number ≤ 1 | `Served` | `—` |
| 4 | `level === "info"` and `deployment` present and `attempts` is a number > 1 | `Fallback ×<attempts − 1>` | `—` |
| 5 | anything else (no `level`, or `level === "info"` with no `deployment` and no exclusions, or `attempts` missing when needed) | `—` | `unknown` |

- **`PROPOSED — owner confirmation needed`:** the fallback word format is `Fallback ×n`
  (word + multiplication sign + hop count, e.g. `Fallback ×1` for 2 attempts). The alternative
  is `Fallback (n)`. Either way the word and the count are text, never colour alone.
- The word is rendered in the row and restated as the drawer heading's second line. The old
  "Level" column is folded into the word: the Outcome cell carries a symbol + word (e.g.
  `✓ Served`, `↻ Fallback ×1`, `✕ Failed`, `⊘ Capability-excluded`, `— —`), text always
  present, so no information from the Level column is lost.

### 4.2 Table and toolbar (`buildTracesPanel`, `dashboard.js:2889-3026`)

1. **Columns** (replacing the 6-column table at `:2978`): `Time · Request id · Capability/Model ·
   Outcome · Deployment · Attempts · Latency · Tokens · Cost`.
   - Request id: the id text plus the existing `copyButton(id, "Copy request id")`
     (`dashboard.js:4695`).
   - Capability/Model: `requested_model` if present, else `—`.
   - Tokens: `total_tokens` as integer, else `—`.
   - Cost: `actual_cost_usd` as given, else `—` (never `0`).
   - Numeric columns (Attempts, Latency, Tokens, Cost) right-aligned `num`.
2. **Capacity line** from the payload: render `"Showing newest <count> of last <capacity> kept"`
   from `payload.count` and `payload.capacity` (both server values). If `capacity` is absent,
   omit the sentence — never print a guessed number. No hard-coded `500` or `50` in the
   sentence.
3. **Toolbar:** keep Level, Since, Find, Pause/Resume, Auto-scroll, Load more exactly as today.
   Add one `Export CSV` button (class `btn quiet`, created only past the empty/unreachable
   return at `:2957-2974`, in the toolbar row after the auto-scroll button).
4. **Rows:** each `<tr>` gets `tabindex="0"`, `data-request-id="<id>"`, and
   `aria-label="Request <id>, <Outcome word>[ detail]"`. Click on the row, or `Enter`/`Space`
   with the row focused, opens the drawer for that row (§4.3). Pause and auto-scroll behaviour
   (`:2922-2953`, `:3015-3024`) and Load more (`:3002-3013`) are unchanged.
5. **Empty/unreachable states** unchanged: "Traces unavailable", "No traces match these
   filters", "No traces" (`:2957-2974`).

### 4.3 Drawer (`openDrawer(row)`, `closeDrawer()`)

- **Root:** one static empty `<div id="drawer-root"></div>` in `index.html` as a sibling of
  `.shell` (after its closing `</div>`, before `#announcer`, `index.html:37-39`), so
  `renderStage()`'s `clear(stageEl)` (`dashboard.js:991`) never removes it and the 15 s poll
  never closes an open drawer. No inline script, no inline style.
- **Markup (built by `openDrawer`):** `<aside class="drawer" role="dialog"
  aria-labelledby="drawer-title" tabindex="-1">` — **non-modal**: no `aria-modal="true"`, the
  stage is **not** `inert`, the list stays visible and scrollable. Header: `<h2 id="drawer-title"
  tabindex="-1">Request <id></h2>`, a second line carrying the outcome word + detail, and a
  close button (`aria-label="Close request detail"`, class `btn quiet`) in the drawer header.
- **Sections, in order** — each a `<section aria-labelledby>` with a visible heading:
  1. **Outcome** — outcome word, detail, `level`, `protocol`, `surface`, `status`,
     `failure_category` (each `—` when absent), timestamp `when(row.ts)`.
  2. **Decision** — `policy` (routing policy id) or `—`; `selection_reason` or `—`; the
     candidate list in policy order with a per-candidate ruling, computed only from the row:
     - candidate equals `deployment` (the winner): `Served` if `level === "info"` else `Failed`;
     - candidate is in `capability_excluded`: `capability excluded (<reasons joined by ", ">)`;
     - candidate is in `unhealthy`: `unhealthy / held`;
     - otherwise: `not reached / not chosen`.
     If a candidate is both excluded and unhealthy, **capability-excluded wins** (shown first).
     An empty `candidates` list renders `No candidates were recorded on this row.`
  3. **Timing** — `latency_ms` (ms) or `—`. Per-attempt latency is **not** in the payload:
     the row shows one line `Per-attempt timing is not recorded by the server.` — no invented
     per-attempt numbers, no streaming flag.
  4. **Usage & cost** — `prompt_tokens`, `completion_tokens`, `total_tokens` or `—`;
     `actual_cost_usd` or `—` with the note `price unknown`; `attempts` count or `—`.
  5. **Privacy line**, verbatim: `This is a routing trace, not a transcript. No prompt or
     completion is stored.`
- **Not in the loaded page:** if the hash names an id that is not in the loaded rows, the drawer
  shows the heading `Request <id>` and the body `Not in the current window.` plus a control
  that triggers the existing `tracesLoadMore()` (and is hidden once `state.traceOlderDone`).
  Never a fabricated row.
- **Focus:** on open, focus moves to `#drawer-title` (`tabindex="-1"`). While open,
  `Tab` / `Shift+Tab` cycle within the drawer's focusable elements (same pattern as
  `initMobileNav()` at `dashboard.js:714-738`; trap released on close). `Escape` closes the
  drawer and returns focus to the originating row (`tr[data-request-id="<id>"]`) if it is
  still rendered, else to the table. The close button closes it the same way.
- **Esc coexistence:** the drawer's Esc handling lives in the drawer code and runs only while a
  drawer is open; the existing `boot()` Esc handler (`dashboard.js:5771-5779`) still runs
  harmlessly because `state.sel`/`hover`/`filter` are empty on this view. A test pins that both
  handlers coexist.
- **CSS (`dashboard.css`):** `.drawer` is `position: fixed`, right-anchored, width
  `min(480px, 100vw)`, full height, own scroll, tokens only (`--panel-2`, `--border`,
  `--shadow-ambient`, `--text*`); above 900 px a subtle left border; at `≤640 px` it becomes a
  full-width sheet (blueprint breakpoint table; design spec §2.3/§3.4). No palette literal
  outside the token blocks; check dark and light. No scrim (non-modal); no focus ring removal.
- No write control, no fetch, no new storage key.

### 4.4 Hash and deep-link contract (`routeFromHash`, `dashboard.js:5752-5759`)

- View ids unchanged: `traces` stays the canonical id in `VIEWS`; title, group and sub stay as
  today (`Traces`, `Tier A`, `Per-request routing`, `dashboard.js:150`) — the rename to
  "Requests" and the group move are WP-02's (Wave 3).
- `routeFromHash()` parses the hash into `path` and `query` (split at the first `?`):
  - `#traces` or `#requests` → view `traces`, no drawer.
  - `#requests/<id>` or `#traces/<id>` (`id` = `decodeURIComponent` of the segment after the
    first `/`) → view `traces`, `state.traceOpenId = id`; the drawer opens over the rendered
    list. **`PROPOSED — owner confirmation needed`:** both spellings accepted; `#requests/<id>`
    is the form the UI writes.
  - `#requests?level=<level>&since=<since>&q=<q>` or `#traces?...` → view `traces` with
    `state.traceLevel` / `traceSince` / `traceQuery` set from the query (`level` must be one
    of `all|info|warn|error`, otherwise `all`; `since` one of `1h|24h|7d|30d` or an ISO instant,
    otherwise empty; `q` as given) and `ENDPOINTS.traces = tracePath()` so the next poll uses
    the filters. Unknown query keys are ignored. No `pause` or `before` in the URL.
  - `#requests/<id>?level=…` is not supported (the `?` split comes first; the id is the whole
    path tail). **`PROPOSED — owner confirmation needed`** if the owner wants filters combinable
    with an open drawer.
- Opening the drawer writes `window.location.hash = "#requests/" + encodeURIComponent(id)` so
  the hash is shareable; closing sets the hash back to `#traces` (one `location.hash`
  assignment, no page reload). If the hash already equals the target, the click handler
  opens/closes directly without waiting for `hashchange`.
- Every other hash (all 21 existing view ids) behaves exactly as today; any other unknown hash
  still falls back to `overview`.

### 4.5 Export CSV (`exportRequestsCSV(rows)`)

- Button in the traces toolbar, created **only past the empty/unreachable return** (the A8
  rule), calling `downloadCSV(filename, cols, rows, "request rows")` — the Wave 1 helper
  unchanged (`dashboard.js:5142-5162`).
- **Columns (fixed order) `PROPOSED — owner confirmation needed`:**
  `ts,request_id,level,outcome,deployment,attempts,latency_ms,total_tokens,actual_cost_usd,prompt_tokens,completion_tokens`.
  - `outcome` is the derived word from §4.1.
  - Null/undefined cells are blank, never `0` (`actual_cost_usd: null` → blank).
  - No prompt, completion, header or content column exists; no `capability_excluded` / `status`
    / `failure_category` columns in this list (the owner may add them at acceptance).
- **Filename:** `sabiroute-requests-<localDayString(new Date())>.csv` (same pattern as
  `sabiroute-spend-<day>.csv`, `dashboard.js:5196-5201`).
- **Rows:** the rows currently on screen — the filtered `allRows` (`itemsOf(readDisplay("traces"))`
  plus `state.traceOlder`) — so the export honours the current filters and paging exactly as
  displayed. The toast follows `downloadCSV` (`"<n> request rows exported"`).
- No CSV of request content exists anywhere and none is added.

### 4.6 Trace fixture — the harness seed (blueprint §9 item 4 resolved)

`scripts/phase15_browser_verify.py` `seed()` (`:66-82`) gains a `seed_traces()` call that
imports `REQUEST_LOG` from `sabiroute.monitoring.request_log` and calls `REQUEST_LOG.record(...)`
(exact keyword signature `request_log.py:112-126`) with **three** rows, recorded in this order
so the newest-first list reads deterministically (`RequestLog.query` reverses insertion order,
`request_log.py:185`):

| Order recorded | `request_id` | `status` | `failure_category` | `deployment` | `attempts` (list of dicts passed) | `actual_cost_usd` | `tokens` | Expected outcome |
|---|---|---|---|---|---|---|---|---|
| 1 (oldest) | `trc-failed-001` | `502` | `"timeout"` | `"sabiroute-openai"` | one dict: `routing_policy_id: "coding"`, `candidate_deployments: ["sabiroute-openai", "sabiroute-gemini"]`, `capability_excluded_deployments: {}`, `unhealthy_deployments: []`, `selection_reason: "measured"` | `None` | `(None, None, None)` | `Failed` (detail `timeout`) |
| 2 | `trc-fallback-002` | `200` | `None` | `"sabiroute-gemini"` | two dicts: first `routing_policy_id: "coding"`, `candidate_deployments: ["sabiroute-openai", "sabiroute-gemini", "sabiroute-local"]`, `capability_excluded_deployments: {"sabiroute-local": ["tool_use"]}`, `unhealthy_deployments: ["sabiroute-madeup"]`, `selection_reason: "measured"`; second identical | `Decimal("0.0012")` | `(80, 30, 110)` | `Fallback ×1` |
| 3 (newest) | `trc-served-003` | `200` | `None` | `"sabiroute-groq"` | one dict: `routing_policy_id: "cheap"`, `candidate_deployments: ["sabiroute-groq"]`, `capability_excluded_deployments: {}`, `unhealthy_deployments: []`, `selection_reason: "measured"` | `Decimal("0.0004")` | `(40, 12, 52)` | `Served` |

Notes for the builder (verified against `_explanation`, `request_log.py:54-96`, and
`level_for`, `:45-51`):
- `_explanation` takes `routing_policy_id` and `selection_reason` from the **first** attempt
  dict, unions `candidate_deployments` in order across attempts, merges
  `capability_excluded_deployments` reasons per deployment, and unions
  `unhealthy_deployments`. The row's `attempts` field is the **count** of attempt dicts
  (`len`, `:154`), so `attempts: 2` must be passed as two dicts to get the fallback row.
- `sabiroute-madeup` and `sabiroute-local` are trace labels only — `record()` never validates
  deployment names against the registry — so they do not have to be real deployments. Keep them
  so the drawer's "unhealthy / held" and "capability excluded (tool_use)" rulings are visible
  without touching real health state. Fixture-only liberty: never use these names where a real
  deployment lookup happens.
- `latency_ms` values: `2245.0`, `810.0`, `640.0`; `protocol: "chat.completions"`;
  `requested_model: "coding"` for rows 1–2 and `"cheap"` for row 3.
- `REQUEST_LOG` is the module singleton imported by `admin.py:24`; `seed()` runs in the same
  process before `create_app(state=state)` (`scripts/phase15_browser_verify.py:89-92`), so the
  rows are visible to `/admin/requests` with no state change.
- The seed is fixture data for the UI harness only — it makes no claim about providers and
  writes no real telemetry. A fresh harness process starts with an empty ring.
- `tests/test_tbr19_wave2_scope.py` (new) pins that `seed()` records exactly these three ids
  (in-process assertion on `REQUEST_LOG.snapshot()`), and that `_explanation` for row 2 gives
  `candidates == ["sabiroute-openai", "sabiroute-gemini", "sabiroute-local"]`,
  `capability_excluded == {"sabiroute-local": ["tool_use"]}`, `unhealthy == ["sabiroute-madeup"]`,
  `policy == "coding"`, `selection_reason == "measured"`.

### 4.7 Acceptance (WP-04)

- Seeded harness: the Traces view shows ≥3 rows; Outcome column reads `Served`, `Fallback ×1`,
  `Failed`; the failed row's cost cell is `—`.
- Click or Enter on a row opens the non-modal drawer named by the request id + outcome; Decision
  shows candidates in order with rulings (winner, capability excluded with `tool_use`, unhealthy
  held, not reached); Timing shows total latency and the "not recorded" line; Usage shows `—`
  for the null cost with `price unknown`; the privacy sentence is present.
- `#requests/trc-fallback-002` loads the drawer for that row directly; `#requests?level=error`
  filters to the failed row; closing returns to `#traces` and focus returns to the row.
- `#requests/does-not-exist` shows `Not in the current window.` with the Load more control, no
  fabricated row.
- `Export CSV` appears only with rows present; the file honours the filters; a null cost is a
  blank cell; the header order matches §4.5.
- The capacity line uses the payload's `count` and `capacity` (no hard-coded 500).
- a11y: new check A18 passes (§6).

## 5. WP-03 — Models view + `GET /admin/models`: behaviour

**Files:** `src/sabiroute/api/models_admin.py` (new), `src/sabiroute/main.py` (one mount),
`tests/test_admin_models.py` (new), `web/dashboard/dashboard.js`,
`web/dashboard/dashboard.css`, `scripts/phase15_a11y_tree_verify.mjs`, tests.

### 5.1 Backend read contract (D3) — `GET /admin/models`

- **Router:** `APIRouter(prefix="/admin", tags=["admin-models"],
  dependencies=[Depends(require_admin_key)])` — identical pattern to `radar_admin.py:38-42`;
  mounted in `main.py` beside the radar router (`main.py:463`, `:515`). Read-only GET; no
  query parameters; no flag; no migration; no state stored. `declare_freshness(response, 15)`
  (the radar window, `radar_admin.py:46`).
- **Composition (composed, not stored):** read `state = _state(request)`; take
  `state.policies.list()` (routes) and `state.combos.list()` (combos); build the deployment
  index once via `_radar_rows(state)` (`radar_admin.py:103-138`) keyed by `deployment`.
- **Item order:** routes first, sorted by `logical_model` name (case-folded); then combos,
  sorted by name. **De-duplication:** if a route and a combo share a name, the route wins and
  the combo is dropped (proposed default; **`PROPOSED — owner confirmation needed`**). No
  seeded collision exists today (routes `cheap`, `coding`, `fast`, `reasoning`, `research`,
  `ultimate`; combo `reliable`).
- **Deployment order:** each item's `deployments` preserves the policy/combo order exactly
  (`RoutingPolicy.deployments` list, `policies.py:16`; `Combo.deployments` tuple,
  `combos.py:45`); `order` is the 0-based index. Startup validation guarantees every listed
  deployment exists in the registry (`policies.py:114-120`, `combos.py:109-113`); defensively,
  a name with no radar row is still listed with `upstream_model: null`, `provider: null`,
  `priced: false`, prices `null`, `status: "unknown"`, `observed: false`, `healthy: null`,
  `capabilities: {}`, `unknown_capabilities: []` — never dropped silently.
- **Fields per deployment row** (copied from the radar row; nothing invented):
  `order` (int), `deployment` (str), `upstream_model` (str|null), `provider` (str|null, via
  `_provider_of`), `priced` (bool), `input_per_million_tokens` (str|null),
  `output_per_million_tokens` (str|null), `status` (str), `observed` (bool),
  `healthy` (bool|null), `capabilities` (dict name → true|false|"unknown"),
  `unknown_capabilities` (list[str]).
  - Unknown price stays `null` with `priced: false` — never `0`. Capability `"unknown"` is
    preserved and never treated as available.
  - The blueprint's `unknown_price` boolean is redundant with `priced: false`; **proposed: omit
    `unknown_price`** (`PROPOSED — owner confirmation needed`).
  - **No context-window field**: nothing in radar, pricing or config exposes one; the response
    does not carry it and the view does not show it (blueprint §7 #9 resolved: omit).
- **Fields per logical-model item:** `logical_model` (str), `source` (`"routes"` | `"combos"`),
  `strategy` (str|null), `max_attempts` (int|null), `required_capabilities` (list[str]; `[]`
  for combos — **PROPOSED addition** drawn from `RoutingPolicy.required_capabilities`,
  `policies.py:19`, present in `config/routes/coding.yaml`), `deployments` (list as above).
- **Response envelope:**
```json
{"count": 7,
 "items": [{"logical_model": "cheap", "source": "routes", "strategy": "measured",
            "max_attempts": 1, "required_capabilities": [],
            "deployments": [{"order": 0, "deployment": "sabiroute-gemini",
              "upstream_model": "...", "provider": "...", "priced": true,
              "input_per_million_tokens": "...", "output_per_million_tokens": "...",
              "status": "...", "observed": true, "healthy": true,
              "capabilities": {"chat": true}, "unknown_capabilities": ["vision"]}]}],
 "definitions": {
   "ordered": "deployments are listed in policy order",
   "price": "unknown price is null, never 0",
   "capability_unknown": "not declared is not available"}}
```
  (`count`, `items`, `definitions` is also the shape of `/admin/radar` and `/admin/combos`,
  `radar_admin.py:226-235`, `admin.py:303-333`.) **`PROPOSED — owner confirmation needed`** on
  the exact field names above; the defaults are the blueprint's §4.4 proposal with the three
  changes named here (add `required_capabilities`, drop `unknown_price`, drop context window).
- 401 without the admin key (router dependency); `GET` only — the module declares no other
  method.

### 5.2 Frontend contract

| Item | Contract |
|---|---|
| Endpoint | `ENDPOINTS.models = "/admin/models"` (`dashboard.js:82-126`); `RETAINED.models = 1` (`:130-138`) so a failed cycle shows the marked-stale last reading; polled by the existing `load()` loop (`:5662`), which skips nothing for it (no flag) |
| View | new `VIEWS` entry `{ id: "models", group: "Tier A", title: "Models", sub: "Logical models and deployments", icon: "hub" }` inserted after `providers` (`dashboard.js:162`) — group stays `Tier A` until WP-02 places Models under Routes. **Proposed: no rail count badge** for `models` |
| Render | `renderModels()` appends `buildModelsPanel()`; `renderStage()` (`:987-1021`) gains `else if (state.view === "models") { renderModels(); }` next to `renderProviders` |
| Panel head | `tierHead(panel, "Models", "Logical models and the deployments that serve them, in policy order.", "models")` |
| Master list | `role="tablist"` with `aria-label="Logical models"`; one `button role="tab"` per item: `id="models-tab-<n>"`, `aria-selected="true|false"`, `aria-controls="models-panel"`, `tabindex="0"` on the selected tab and `-1` on the rest; label = `logical_model`, second line = deployment count + source word (`route` / `combo`) + worst state word of its deployments (existing state vocabulary word, never colour alone) |
| Keyboard | `ArrowLeft`/`ArrowRight` move focus and selection to the previous/next tab (wrapping); `Home`/`End` first/last; selection re-renders the detail pane and focuses the new tab. State is `state.modelTab` (in-memory; default: first item on first render); not written to the URL or storage |
| ≤640 px | the tablist is hidden with CSS and a labelled `<select aria-label="Logical model">` with the same options is shown above the detail pane; the two stay in sync (design spec §3.2 `PROPOSED` choice — if a `<select>` is unwanted, keep the tablist at all widths and drop this row) |
| Detail pane | `<div id="models-panel" role="tabpanel" aria-labelledby="models-tab-<n>" tabindex="0">`; first a summary line: `strategy` · `max_attempts` · `required_capabilities` (comma list or `none`); then a `<table class="data">` labelled by a caption or `aria-labelledby`: columns `Order · Deployment · Provider · Upstream model · State · Input $/1M · Output $/1M · Capabilities` |
| Cells | Order: `order + 1`; Deployment: name; Provider: `provider` or `—`; Upstream model: `upstream_model` or `—`; State: existing state word + symbol (never colour alone); Input/Output price: the string or `—` with the word `Price unknown` when `priced` is false; Capabilities: chips for `true` → `Available`, `"unknown"` → `Unknown`; `false` capabilities are not listed; if none is true or unknown → `—` |
| Row link | each deployment row ends with an anchor `Open in Routing` with `href="#routing"` and `data-deployment="<name>"` for Wave 2 (WP-02 retargets it to `#routes?tab=deployments&focus=<deployment>`). Until WP-02, `#routing` is the existing routing view |
| States | before the first poll (`!state.polledOnce`) the panel body carries `aria-busy="true"` and the text `Loading logical models…`; empty (`items` empty) → `tierEmpty(panel, "No logical models are configured", "No route or combo is declared in config. This is a configuration fact, not a failure.", "models")`; failed read → `tierEmpty(panel, "Models read unavailable", "The /admin/models read did not answer. This is unknown, not empty.", "models")`; 401 → the existing credential-required state (`state.keyRejected`, `openAuthForm` `dashboard.js:796`) |
| No write | no editing, no secret, no fetch beyond the polled read; no new storage key |

### 5.3 Acceptance (WP-03)

- `GET /admin/models` returns 7 logical models for the seeded config — 6 routes (`cheap`,
  `coding`, `fast`, `reasoning`, `research`, `ultimate`) then 1 combo (`reliable`) — with
  deployments in policy order (`cheap` → `[sabiroute-gemini]`, `coding` → `[sabiroute-openai,
  sabiroute-gemini]`, `reliable` → `[sabiroute-openai, sabiroute-gemini, sabiroute-groq]`).
- A deployment with no configured price returns `priced: false` and both prices `null`, and
  the view renders `—` (never `0`); a capability not declared is `"unknown"` and renders
  `Unknown`.
- The Models nav row appears; the view renders with default flags; every deployment row links
  to `#routing` (`data-deployment` set).
- `/admin/models` without the admin key → 401; no non-GET method declared.
- a11y: new check A19 passes (§6).

## 6. Tests

| Test file | Added / changed assertions |
|---|---|
| `tests/test_phase15_dashboard_static.py` | WP-04: `traceOutcome` rule text/logic (`Served`, `Fallback ×`, `Failed`, `Capability-excluded`, `—`); rows get `tabindex="0"` and `data-request-id`; Enter/Space and click open the drawer; `#requests/<id>` and `#requests` alias handled in `routeFromHash`; drawer markup has `role="dialog"`, `aria-labelledby`, no `aria-modal`, privacy sentence, "not recorded" line; `exportRequestsCSV` column order + blank cost; capacity line built from `payload.count`/`payload.capacity` and no hard-coded `500`; no new storage write or mutating verb. WP-03: `models` in `VIEWS`; `renderStage` routes `models`; `ENDPOINTS.models` and `RETAINED.models`; tablist/tab/tabpanel ARIA; `—` on unknown price, no `0` for a null price; link `href="#routing"` with `data-deployment` |
| New `tests/test_tbr19_wave2_scope.py` | Node-executed: `traceOutcome` over the five rule rows (including the seeded three rows); `exportRequestsCSV` bytes with a null `actual_cost_usd` blank and a comma/quote in an id; `#requests?level=error&q=timeout&since=1h` parses to filters; the drawer renders the candidate rulings (winner, capability excluded, unhealthy, not reached); `seed()` records the three fixture ids (via `REQUEST_LOG.snapshot()` in-process) and `_explanation` folds row 2 as in §4.6 |
| New `tests/test_admin_models.py` | `GET /admin/models`: grouping from `state.policies` + `state.combos`; routes before combos, each sorted; deployment order preserved with 0-based `order`; route wins a name collision; unknown price is `null` not `0` and `priced: false`; capability `"unknown"` preserved; `required_capabilities` carried for routes; 401 without admin key; no POST/PUT/PATCH/DELETE route on `/admin/models`; no context-window field |
| `tests/test_phase15_dashboard_serving.py` | Still passes: assets served with existing headers; no new dashboard route |
| `tests/test_phase15_console_routing_table.py` | Still passes (14) — the routing table view is not changed by Wave 2 |
| `tests/test_rem_wave1_console_trust.py`, `tests/test_tbr19_wave1_scope.py`, `tests/test_pl7_t5_honesty.py` | Unchanged; still pass |
| `scripts/phase15_a11y_tree_verify.mjs` | **A18** (WP-04): on Traces with seeded rows — first row is focusable and named; `Enter` opens the drawer; the drawer has `role=dialog`, accessible name containing the request id, a non-modal shape (no `aria-modal="true"`, stage still in the tree), the privacy sentence exposed; `Escape` closes it and focus returns to the originating row; `#requests/<id>` deep link opens the same drawer. **A19** (WP-03): Models nav row + view; `tablist` named "Logical models"; `ArrowRight` moves selection and the tabpanel's accessible name follows; detail table labelled. `EXPECTED_CHECKS` 19 → **21** (numbering `PROPOSED`) |
| `scripts/phase15_browser_verify.py` | `seed_traces()` as §4.6 (fixture only) |

Commands for the gate run (from the repo root `"/Users/airm2/My ML Hub/SabiRoute"`):

```
./.venv/bin/python -m pytest -q tests/test_admin_models.py tests/test_tbr19_wave2_scope.py tests/test_phase15_dashboard_static.py tests/test_phase15_dashboard_serving.py tests/test_phase15_console_routing_table.py tests/test_rem_wave1_console_trust.py tests/test_tbr19_wave1_scope.py tests/test_pl7_t5_honesty.py
./.venv/bin/python -m pytest -q $(grep -rl "dashboard.js" tests/*.py)
./.venv/bin/python -m pytest -q
./.venv/bin/ruff check web tests src
./.venv/bin/mypy src
node --check web/dashboard/dashboard.js
```

## 7. Evidence to produce with the implementation

Path convention (follows Wave 1): `artifacts/phase15-wave2-<YYYY-MM-DD>/`.

1. Pytest output for §6 — touched/new files, the `dashboard.js`-reading set (198 at Wave 1
   close; must not drop), `tests/test_admin_models.py`, and the full-suite baseline (5,070
   passed / 2 pre-existing harness failures / 11 skipped at Wave 1 close; the 2 failures are
   environment drift in `tests/test_harness_conformance_r2b.py` and are reported, not waived).
2. `ruff check` and `mypy src` clean (the new `models_admin.py` included).
3. Default-flags live harness (`scripts/phase15_browser_verify.py`, throwaway Postgres,
   :8099): **0 failed admin reads** (now 20 reachable views + the new polled `/admin/models`),
   0 console errors; Traces rows ≥3 with the seeded fixture; Models shows 7 logical models.
4. `PHASE15_ADMIN_KEY=… node scripts/phase15_a11y_tree_verify.mjs --url … --out
   artifacts/phase15-wave2-<date>/a11y-tree-live-run.json`: **≥ 21/21** (19 at Wave 1 close +
   A18 + A19).
5. Screenshots of all views (22 declared / 20 reachable at default flags) in **dark, light,
   1440 px and 390 px** under `artifacts/phase15-wave2-<date>/shots/`, plus: Traces list and
   the open drawer at 1440 + 390, both themes; Models view with a tab selected at 1440 + 390,
   both themes.
6. Recorded exported CSV sample `sabiroute-requests-<day>.csv` with its row count, the failed
   row's blank cost cell, and the header line.
7. `GET /admin/models` captured JSON sample (admin key not logged) under
   `artifacts/phase15-wave2-<date>/admin-models.json`.
8. Ledger `artifacts/phase15-wave2-<date>/LEDGER.md` per blueprint §6.3 with WP-04 and WP-03
   rows (gate result, evidence paths, deviations if any).

## 8. Rollback

- **WP-04:** revert the `dashboard.js` additions (outcome function, table columns, drawer,
  hash parsing, `exportRequestsCSV`), the drawer CSS block, the `#drawer-root` line in
  `index.html`, the `seed_traces()` call in `scripts/phase15_browser_verify.py`, the A18 check
  and the WP-04 tests. No server state, no migration, no flag, no stored browser value.
- **WP-03:** remove `src/sabiroute/api/models_admin.py`, its mount line in `main.py`, the
  `models` entry in `VIEWS`/`ENDPOINTS`/`RETAINED`, `renderModels()`/`buildModelsPanel()`, its
  `renderStage` branch, the A19 check and its tests. The read is composed from existing
  registries and stores nothing, so removal leaves no residue.
- The two packages touch disjoint code (Traces/drawer vs Models/read) and can be reverted
  independently; the shared points are `renderStage()` (one new `else if` line each side) and
  `scripts/phase15_a11y_tree_verify.mjs` (`EXPECTED_CHECKS`).

## 9. Owner gate

Ticked only on acceptance in `docs/planning/APPROVALS.md`; no implementation starts until the
owner gives the separate build instruction.

- [x] **Accept Wave 2 scope** `docs/planning/TBR-19_WAVE2_SCOPE_SPEC.md`: WP-04 (request
  detail drawer + Outcome column + CSV + trace seed fixture) and WP-03 (Models view + D3
  `GET /admin/models`) only.
- [x] **W2-A (WP-04 outcome and CSV):** outcome words follow §4.1 — `Served`, `Fallback ×n`
  (or the owner's chosen format), `Failed (<category or status>)`, `Capability-excluded`,
  `—`; CSV columns and order as §4.5; export honours the current filters; blank for null
  cost, never `0`; no request content exported; no new endpoint, no new poll entry.
- [x] **W2-B (WP-04 hash + drawer):** `#requests`, `#requests/<id>`, `#requests?level=&since=&q=`
  and `#traces` alias as §4.4; drawer is non-modal `role="dialog"` named by request id, no
  `aria-modal`, Esc closes and returns focus to the row; no new browser storage.
- [x] **W2-C (WP-03 backend read — D3):** the single backend change is the new read-only
  `src/sabiroute/api/models_admin.py` (`GET /admin/models`, admin-key router dependency,
  no flag, no migration, no write method), mounted in `main.py`, with
  `tests/test_admin_models.py`; response shape as §5.1 (routes + combos union, routes first,
  dedupe route-wins, `required_capabilities` added, `unknown_price` omitted, no context
  window); polled once per 15 s cycle like `/admin/radar`.
- [x] **W2-D (read-only fence):** no write route, no flag change, no migration, no new
  dependency; D02, TBR-14 and Phase 20 → 58 → 59 unchanged; every other file in `src/`
  untouched.
- [x] **W2-E (out of scope / untouched):** WP-06 part B, WP-02 (regroup, "Requests" title,
  other aliases), WP-10, WP-07, WP-08, WP-09/D5, WP-11 not started; Wave 1 code, tests and
  evidence untouched; WP-01 fix and C0 edits untouched.
- [x] **W2-F:** stay on `feat/operation-compass-c0-source-typing` @ `e3c0730`; no branch,
  commit, merge, rebase or push without a separate owner instruction; evidence under
  `artifacts/phase15-wave2-<date>/`.

### Open items — resolved by this draft vs needing owner confirmation

| # | Item (blueprint §9) | Status in this draft | Owner action |
|---|---|---|---|
| 1 | Scope spec file name / entry title (`docs/planning/TBR-19_WAVE2_SCOPE_SPEC.md`; `## TBR-19 Wave 2 scope (WP-04, WP-03): Accepted (date, owner)`) | `PROPOSED` in this file | confirm at acceptance |
| 2 | `GET /admin/models` exact shape, routes+combos union, provider field, context window | **Resolved as concrete proposal** §5.1 (provider via `_provider_of`; context window omitted; `required_capabilities` added; `unknown_price` omitted; dedupe route-wins) | confirm (W2-C) |
| 3 | WP-04 outcome label format, CSV columns, hash grammar | **Resolved as concrete proposal** §4.1, §4.4, §4.5 (`Fallback ×n`; 11 columns; `#requests/<id>` + `#requests?...`; `#traces` alias) | confirm (W2-A, W2-B) |
| 4 | WP-04 fixture rows: `attempts` dict shape accepted by `_explanation`, seeding path | **Resolved** §4.6 — dict keys `routing_policy_id`, `candidate_deployments`, `capability_excluded_deployments`, `unhealthy_deployments`, `selection_reason` (`request_log.py:54-96`); seed via `REQUEST_LOG.record(...)` module singleton (`request_log.py:232`, `admin.py:24`), not `state.request_log` | builder pins with `tests/test_tbr19_wave2_scope.py` |
| 5 | Models selected-tab state (in-memory `state.modelTab`, not URL) and `<select>` swap at ≤640 px | `PROPOSED — owner confirmation needed` §5.2 | confirm or drop the `<select>` |
| 6 | Models deployment-row link target before WP-02 (`#routing` + `data-deployment`, retargeted by WP-02) | `PROPOSED` §5.2 | confirm |
| 7 | a11y numbering (`A18` WP-04 drawer, `A19` WP-03 Models; `EXPECTED_CHECKS` 21) | `PROPOSED` §6 | confirm |
| 8 | Evidence folder `artifacts/phase15-wave2-<date>/` (Wave 1 convention `artifacts/phase15-wave1-2026-12-22/`) | followed | — |
| 9 | `[BE-check]` still open from the blueprint: item 5 (D4 config summary security review — Wave 4), item 6 (D5 percentiles — Wave 4), item 7 (WP-06 part B — unscheduled), item 8 (WP-02 Requests id — Wave 3), item 9 (WP-10 token target — Wave 3), item 11 (WP-11 deferred), item 12 (commit instruction) | unchanged; none blocks Wave 2 except the commit instruction (W2-F) | not Wave 2 |

Approved by: ________ (owner)  Date: ________  Conditions: Wave 2 only, under TBR-19 and D1–D7
