# TBR-19 Wave 4 scope spec — depth where the data already exists: Keys read-only depth (WP-07), provider credential / config status read (WP-08), latency percentiles (WP-09, conditional D5)

- **Supersedes:** nothing — new file (`docs/planning/TBR-19_WAVE4_SCOPE_SPEC.md` did not exist).
Companion to the accepted `docs/planning/TBR-19_WAVE1_SCOPE_SPEC.md`,
`docs/planning/TBR-19_WAVE2_SCOPE_SPEC.md` and `docs/planning/TBR-19_WAVE3_SCOPE_SPEC.md`; builds on
`docs/planning/OPERATION_LANTERN_ENGINEERING_BLUEPRINT.md` §3 (Wave 4 row, line 117) and
§4.7–§4.9 (lines 401–477).
- **Linked from:** `docs/planning/OPERATION_LANTERN_ENGINEERING_BLUEPRINT.md` §3 (Wave 4
prerequisite spec, line 117) and §9 items 5–6 and 10 (lines 704, 705, 709).
- **Owner instruction (verbatim, draft request):** "Draft `docs/planning/TBR-19_WAVE4_SCOPE_SPEC.md`
for owner acceptance in `APPROVALS.md`, Wave 4 only, retaining Phase 15: WP-07 (Keys read-only
depth), WP-08 `GET /admin/config/summary` (never read/store/echo env values; names/status only),
and WP-09 latency percentiles only if D5 holds at spec time — otherwise record the deferral."
Draft only: no implementation, no code/config/APPROVALS/PHASE_MAP/tests edits, no git action.
- **Status:** **Accepted (2026-12-22, owner) — Phase 15.** Accepted as drafted with the owner's
amendments recorded verbatim in `docs/planning/APPROVALS.md:1475`: WP-09 in scope because D5
holds with the raw latency sample buffer bounded to **10,000 most recent samples per tracker**
before percentiles ship; WP-08's fixed allowlist is the D4 security sign-off (never read, store
or echo env values; planted-value test); A22–A24 / `EXPECTED_CHECKS = 26`, the 104-image capture
matrix, `artifacts/phase15-wave4-<date>/` and the single Wave 3 count-pin update confirmed.
§9 boxes W4-A…W4-G ticked at acceptance.
- **Parent slice:** TBR-19 "Phase 15 console upgrade" (accepted 2026-12-21,
`docs/planning/TBR-19_phase15_console_upgrade.md`); D1–D7 accepted, D4 = yes (allowlist read,
subject to security review), D5 = "only if the existing tracker stores samples", D6 = WP-11
deferred (`TBR-19_phase15_console_upgrade.md:44-47`). **Proposed phase: retained at Phase 15, no
new phase number** (TBR-19 "Not in this slice: … any new phase number",
`TBR-19_phase15_console_upgrade.md:69-74`; blueprint §3 line 117 names this spec for Wave 4 with
no phase). `PROPOSED — owner confirmation needed`.
- **Predecessors:** Waves 1–3 are implemented and gate-green in the working tree; ledgers
`artifacts/phase15-wave1-2026-12-22/LEDGER.md`, `artifacts/phase15-wave2-2026-12-22/LEDGER.md`,
`artifacts/phase15-wave3-2026-12-22/LEDGER.md` (Wave 3 ledger status COMPLETED; APPROVALS entry
`docs/planning/APPROVALS.md:1450`). **Wave 4 must not rebuild or modify Wave 1–3 code, tests or
evidence**, except the two harness-contract assertions in `tests/test_tbr19_wave3_scope.py:612-613`
(§6.6) that pin `EXPECTED_CHECKS = 23`.
- **Tree inspected:** branch `feat/operation-compass-c0-source-typing` @ `e3c0730` with the
uncommitted Wave 1–3, WP-01, C0/S0/S1, Compass and Operation Lantern A18 harness edits present
(`git branch --show-current` / `git rev-parse --short HEAD`; no branch switched).
- **Files cited (verified by reading this tree):** `web/dashboard/dashboard.js` (6,811 lines),
`web/dashboard/dashboard.css` (2,276), `web/dashboard/index.html` (44),
`src/sabiroute/api/admin.py` (2,328), `src/sabiroute/api/config_admin.py` (49),
`src/sabiroute/api/agent_admin.py` (57), `src/sabiroute/api/models_admin.py`,
`src/sabiroute/monitoring/latency.py` (74), `src/sabiroute/config/loader.py`,
`src/sabiroute/config/models.py`, `src/sabiroute/config/remote_access.py`,
`src/sabiroute/security/store.py`, `src/sabiroute/security/keys.py`,
`src/sabiroute/security/auth.py`, `src/sabiroute/gateway.py`, `src/sabiroute/main.py`,
`scripts/phase15_a11y_tree_verify.mjs` (1,626), `scripts/phase15_browser_verify.py` (190),
`tests/test_phase15_dashboard_static.py` (2,026), `tests/test_tbr19_wave3_scope.py` (622),
`tests/test_latency_tracker.py`, `tests/test_admin_models.py`,
`docs/planning/phase15-console-upgrade/SABIROUTE_PHASE15_DASHBOARD_DESIGN_SPEC.md` (§2.2, §3.6,
§3.9, §3.15, §5).
- **Evidence labels:** VERIFIED BY INSPECTION = read in this tree; VERIFIED BY RUNTIME = produced
by a command here; STATIC-ANALYSIS FINDING = derived by reading code without executing; INFERRED
= reasoned, not verified; UNVERIFIED = no claim.

## 1. What is true today (verified)

| Area | Current state | Where | Label |
|---|---|---|---|
| Keys view | `buildKeysPanel()` renders a count strip and one `dataTable()` of 8 columns (Key, Project, Name, Models, Rate limit, Budget, State, Created) from the polled `GET /admin/api-keys`; rate limit reads `row.rate_limit.requests_per_minute` + `"/min"` and budget reads `budgetSummary(row.budget)` from the list payload; **no expand control, no on-demand read, no usage count** | `dashboard.js:4972-5044` (table `:5010-5039`), `budgetSummary` `:4959-4970` | VERIFIED BY INSPECTION |
| Keys write control | `appendKeyWriteForm(panel, rows)` appends `buildKeyWriteForm()` only when `consoleWritesEnabled()` is true; flag off → no write control in DOM | `dashboard.js:5047-5053`, `:5055+`, `consoleWritesEnabled` `:4881`; `ConsoleSettings.writes_enabled = False` `config/models.py:692-700` | VERIFIED BY INSPECTION |
| Keys poll | `ENDPOINTS.keys = "/admin/api-keys"` is in the 15 s poll map; `load()` fetches every `ENDPOINTS` entry | `dashboard.js:93` (in `ENDPOINTS` `:83+`), `load()` `:6552+` | VERIFIED BY INSPECTION |
| Keys API — list | `GET /admin/api-keys` (`limit` 1–200 default 50, `offset` ≥ 0 default 0; 422 otherwise); returns `{items, count, limit, offset}`; each item via `_inventory_item()` carries the record fields plus `rate_limit` (`{requests_per_minute, burst_capacity}`\|null), `budget` (`{daily_tokens, monthly_tokens, daily_cost_usd, monthly_cost_usd}`\|null, USD as str), `budget_usage` | `admin.py:1663-1703`, `_inventory_item` `:533-573`, `ApiKeyRecord` fields `security/keys.py:20-31` | VERIFIED BY INSPECTION |
| Keys API — detail/usage/budget/rate-limit | `GET /admin/api-keys/{key_id}` (`:1708-1726`, S2 detail); `GET …/usage` (`:2154-2223`; **`limit` default 50, `ge=1, le=100`**, `offset` `ge=0, le=1_000_000`; 404 if missing; returns `key_id, project_id, limit, offset, total, items[]`); `GET …/budget` (`:2269-2293`; 404 if missing; returns `key_id, budget|null, usage: {period: {tokens, cost_usd}}`); `GET …/rate-limit` (`:2007-2026`; 404 if missing; returns `key_id, project_id, requests_per_minute|null, burst_capacity|null`). Blueprint §4.7's "`limit=50`" is right; its line numbers (`:1731-1780`, `:1832-1853`, `:1601-1618`, `:1326-1413`) are stale against this tree | `admin.py` lines as listed; `_budget_payload` `:2320-2327` | VERIFIED BY INSPECTION |
| Keys API — writes | `POST /api-keys` `:1729`, `POST …/rotate` `:1792`, `POST …/reconcile-lineage` `:1860`, `POST …/revoke` `:1918`, `PUT …/rate-limit` `:1956`, `DELETE …/rate-limit` `:2028`, `PUT …/budget` `:2226`, `DELETE …/budget` `:2295` — all mutating verbs, **none called by WP-07** | `admin.py` lines as listed | VERIFIED BY INSPECTION |
| Admin auth | Main admin router is `prefix="/admin"` with `Depends(_require_admin_or_tenant_dep)` (`admin.py:71-83`); read-only admin modules declare `dependencies=[Depends(require_admin_key)]` on the router (`config_admin.py:19-22`, `models_admin.py:30-36`, `agent_admin.py:17`); `require_admin_key` at `security/auth.py:175`; unauth answers 401 (`tests/test_admin_models.py:57-60` precedent) | `admin.py:71-83`, `config_admin.py:19-22`, `models_admin.py:30-36`, `security/auth.py:175` | VERIFIED BY INSPECTION |
| Config read | `GET /admin/config/policy` returns identity only (`policy_name, schema_version, digest, loaded_at`), no route table, no secrets | `config_admin.py:24-49` | VERIFIED BY INSPECTION |
| Console flags read | `GET /admin/console` returns `writes_enabled`, `playground_enabled`, `seat_dashboard_enabled` (booleans only) | `agent_admin.py:30-52` | VERIFIED BY INSPECTION |
| Config summary | **`GET /admin/config/summary` does not exist** — `grep -rn "config/summary" src tests scripts web` → 0 hits | this tree | VERIFIED BY INSPECTION |
| Providers tab | `#routes?tab=providers` renders `buildProvidersPanel()` via `renderRoutesTab("providers")` → `renderProviders(host)`; panel is `tierHead(panel, "Providers", …, "radar")` + `radarTable` of 8 columns (Provider, Deployments, Priced, Observed, Healthy, Unobserved, In/out per 1M, Capabilities) from the **polled** radar read, plus a "Concurrency gates" sub-panel. No credential column, no config-summary fetch | `dashboard.js:162-169` (`ROUTES_TABS`), `:2863-2871` (`renderRoutesTab`), `:3962` (`renderProviders`), `:4335-4392` (`buildProvidersPanel`), `:4201-4278` (`radarRows`/`radarTable`), `:4280+` (`providerGroups`) | VERIFIED BY INSPECTION |
| Env references | Deployments carry `litellm_params.api_key` as the literal reference string `os.environ/<NAME>` (validated as such for SabiRoute-held aggregators, `config/models.py:295-303`; field `:162`); `load_raw_config(resolve_env=False)` preserves the reference as-is by default (`config/loader.py:203-219`); `_resolve_os_environ_value` (`:165-189`) reads `os.getenv(name)` only when `resolve_env=True` / SDK-boundary resolution. Shipped references: `CEREBRAS_API_KEY`, `CLOUDFLARE_API_KEY`, `CLOUDFLARE_ACCOUNT_ID`, `COHERE_API_KEY`, `DEEPINFRA_API_KEY`, `GROQ_API_KEY`, `MOONSHOT_API_KEY`, `NVIDIA_NIM_API_KEY`, `POLLINATION_API_KEY`, `TOGETHERAI_API_KEY` | `config/models/*.yaml:5-6`; `config/loader.py:165-189, 203-219`; `config/models.py:162, 295-303` | VERIFIED BY INSPECTION |
| Bind / opt-in | `DEFAULT_HOST="127.0.0.1"`, `OPT_IN_ENV="SABIROUTE_ALLOW_NON_LOOPBACK_BIND"`, `HOST_ENV="SABIROUTE_HOST"`; `resolve_bind_host()` reads them (`remote_access.py:51-82`) and `main.py:655` binds with it | `config/remote_access.py:23-25, 51-82`, `main.py:655` | VERIFIED BY INSPECTION |
| Flag settings | `ConsoleSettings.writes_enabled = False` (`:692-700`), `PlaygroundSettings` (`:740`), `SeatDashboardSettings` (`:954`), `HarnessPlaneSettings` (`:524`) — all default off | `config/models.py` lines as listed | VERIFIED BY INSPECTION |
| Latency tracker — **D5** | `LatencyTracker.samples: dict[str, list[float]]` (`latency.py:12`) is populated by `record()` (`:45-50`, appends every observation) and hydrated from the backend on restart (`:29-42`); `snapshot()` (`:65-74`) returns per model `{samples: len(values), average_ms, last_ms}` **only**. Raw per-request samples exist in memory; no cap/eviction on `samples`. **D5 HOLDS** (§4.3) | `monitoring/latency.py:11-74` | VERIFIED BY INSPECTION |
| Latency read | `GET /admin/latency` returns `state.latency.snapshot()` with freshness header `AGGREGATE_MAX_AGE_SECONDS`; in `ENDPOINTS.latency` (polled) | `admin.py:677-680`, `dashboard.js:86` | VERIFIED BY INSPECTION |
| Latency view | `renderLatency()` sorts by `average_ms`, computes `p95` **across the deployment averages array** (`vals`, the `average_ms` values) only as the bar-ring threshold for `routeTable(rows, {bars: true, p95})`; that is **not** a request-pass percentile; columns today come from `COLUMNS` via `routeTable` (no p50/p95 column); no "avg only" label exists | `dashboard.js:2872-2906` (`p95` `:2902-2904`), `routeTable` `:2673+`, `latencyBar` `:2738+` | VERIFIED BY INSPECTION |
| Latency tests pinning snapshot | `test_snapshot_reports_count_average_and_last` asserts the exact dict `{"samples": 2, "average_ms": 20.0, "last_ms": 30.0}` — adding fields breaks this test by design (it must be updated with WP-09) | `tests/test_latency_tracker.py:30-36`; `tests/test_admin.py:38-53` asserts only `"primary" in latency` | VERIFIED BY INSPECTION |
| Shared table builder | `dataTable(cols, rows, opts)` (WP-10) supports `cell`, `num`, `rowKey`, `rowAttrs`, `onRow`, `empty`; returns a `table-wrap` | `dashboard.js:3695-3757` | VERIFIED BY INSPECTION |
| On-demand read precedent | Traces fires `getJSON("/admin/requests?" + parts.join("&"))` on operator action, response kept in memory, named inline error on failure | `dashboard.js:3664+`; `getJSON` `:287-330` (GET only, bearer from sessionStorage, `AbortController` timeout) | VERIFIED BY INSPECTION |
| Live harness | `scripts/phase15_browser_verify.py`: `seed()` records metrics/health/latency/usage/errors (`:67-84`), `seed_traces()` records 3 request rows (`:102-163`); `main()` builds `build_gateway_state(config=config)` **without a key store injection** (so a `DATABASE_URL` selects `PostgresApiKeyStore`, else no store) and serves on `SABIROUTE_P15_PORT` (default 8099, loopback via `resolve_bind_host`); **no API key is seeded** | `scripts/phase15_browser_verify.py:67-84, 102-163, 165-190`; `gateway.py:485-489` | VERIFIED BY INSPECTION |
| Key store API for a fixture | `PostgresApiKeyStore` (`security/store.py:1480`) has `create(record)` `:1522`, `get_rate_limit` `:1707`, `set_rate_limit` `:1723`, `get_budget` `:1820`, `set_budget` `:1838`, `get_budget_usage` `:1866`, `list_usage_events` `:2266`; `ApiKeyRecord` fields `security/keys.py:20-31` (`key_id, project_id, name, created_at, revoked_at, lineage_id, allowed_models`) | `security/store.py` lines as listed; `security/keys.py:20-31` — exact `create`/usage-event signature `[BE-check]` B1 | VERIFIED BY INSPECTION |
| A11y harness | **23 checks** (`EXPECTED_CHECKS = 23` at `:1562`); A15 `:725`, A16 `:997`, A20 `:1492-1498` (Routes tablist), A21 `:1555-1560` (sticky header + row ring); complement check Z0 `:1563-1574` | `scripts/phase15_a11y_tree_verify.mjs:1562`, `:1492-1498`, `:1555-1560` | VERIFIED BY INSPECTION |
| Wave 3 test pins the harness count | `assert "const EXPECTED_CHECKS = 23;" in src` and `assert '"A20"' in src and '"A21"' in src` | `tests/test_tbr19_wave3_scope.py:612-613` | VERIFIED BY INSPECTION |
| Wave 3 close baseline | targeted 147 passed; dashboard.js-reading set (16 files) 233 passed + 1 known pre-existing failure `tests/test_api_freshness.py::…[/admin/usage/savings-60]`; full suite excl. `test_harness_conformance_r2b.py` 5233 passed, 11 skipped; a11y 23/23; capture 92 PNG | `artifacts/phase15-wave3-2026-12-22/` (`pytest-targeted.log`, `pytest-dashboard-js-reading.log`, `pytest-full.log`, `a11y-tree-live-run.json`, `shots/`) | VERIFIED BY INSPECTION |
| Blueprint line drift | Blueprint §1.2 / §4.7–§4.9 cite earlier sizes (`dashboard.js` 5,680, `admin.py` 1,872, harness 1,070) and admin line numbers; this spec uses the current tree. Blueprint §4.8 lists `HarnessPlaneSettings.enabled` `:523`, `ConsoleSettings` `:691` — current lines are `:524` and `:692-700` | this tree | VERIFIED BY INSPECTION |

## 2. Scope — the three Wave 4 work packages

| WP | Name | Size | Order | Touches |
|---|---|---|---|---|
| **WP-07** | Keys read-only depth | P2 | independent | `web/dashboard/dashboard.js`, `web/dashboard/dashboard.css` (expanded-row styling only, tokens), `scripts/phase15_browser_verify.py` (seed one key — harness only), tests, a11y harness |
| **WP-08** | `GET /admin/config/summary` + Providers credential column | P2 | independent; **security review must be recorded before code** (D4) | new `src/sabiroute/api/config_summary_admin.py` (proposed name), `src/sabiroute/main.py` (one `include_router`), `web/dashboard/dashboard.js`, `web/dashboard/dashboard.css`, tests (backend + static + a11y + live) |
| **WP-09** | Latency percentiles (D5 holds, §4.3) | P2 | independent | `src/sabiroute/monitoring/latency.py` (`snapshot()`), `web/dashboard/dashboard.js` (`renderLatency` + `routeTable`/`COLUMNS` p50/p95 columns), `tests/test_latency_tracker.py` (one pinned dict), tests, a11y harness |

The three WPs touch disjoint code: WP-07 edits Keys, WP-08 the providers tab + a new read, WP-09
the latency tracker/read/view. They may be built in any order; if the owner defers WP-09 the
wave is WP-07 + WP-08 only (§9 item 4). **WP-11 is deferred (D6) and is not part of this spec.**

### 2.1 Permissions and hard constraints

- **Read-only console.** No new write route; no mutating verb in added frontend code. Write
  controls stay absent, not disabled, while `console.writes_enabled` is false (TBR-14 D-08).
- **Flags stay default-off** (`console.writes_enabled`, `cloud_account.enabled`,
  `seat_dashboard.enabled`, `playground_enabled`, `harness_plane.enabled`): no flip, no default
  change, no new flag.
- **WP-08 security rule (non-negotiable):** env-var **names** and set/empty booleans only; the
  endpoint never reads an env value into the response, never stores it, never logs it, never puts
  it in an error detail. The allowlist is by construction (explicit field keys), not a denylist.
  A test must prove a planted env value cannot appear anywhere in the serialized response.
  **Security review sign-off must be recorded in the APPROVALS entry before WP-08 code starts**;
  if no allowlist is agreed, WP-08 is not built and the providers tab is unchanged (fail closed).
- **Read-route ceiling:** exactly **one** new admin route (`GET /admin/config/summary`). WP-07
  calls three **existing** GETs; WP-09 adds fields to the **existing** `GET /admin/latency`. No
  new `ENDPOINTS` entry enters the 15 s poll: the config summary is fetched on demand when the
  providers tab opens (`PROPOSED`, §9 item 2); WP-07's three reads fire on row expand only.
- **Honest surfaces:** null/empty reads as "No budget set" / "Not configured" / "—", never `0`;
  a 404 means "Key no longer exists", not zero; an absent config summary hides the credential
  column and says so, never a fake "not set" for every provider; an absent `p50_ms`/`p95_ms` shows
  "avg only" and hides the columns; unknown price/cost stays `—`.
- **No new browser storage key**; WP-07's per-key cache and expanded-row state are in memory
  (ephemeral per session). Theme/filter/credential keys unchanged.
- **Vanilla JS, no dependency, no build step, no external asset**; `dashboard.js` stays ES5-style
  plain JS and passes `node --check`; bump `dashboard.js?v=` / `dashboard.css?v=` in
  `index.html` only if that file changes.
- **Fences:** no new phase number; no edit to `PHASE_MAP.md`, `APPROVALS.md`, accepted specs
  (Waves 1–3, TBR-19, blueprint, design spec, roadmap), `artifacts/phase15-wave1-*/**`…`wave3-*/**`,
  `artifacts/phase15-upgrade-2026-12-21/**`, `.env*`, `secrets/**`, `uv.lock`, `.github/**`.
  Glasshouse (`src/sabiroute/**` other than the two WP files above), Compass (`web/compass/**`),
  `.impeccable/config.json` untouched.
- Stay on `feat/operation-compass-c0-source-typing`; no branch, commit, merge, rebase or push.
- Never read `.env` or `secrets/**`; no key material or env value is printed or written to
  evidence; harness admin key is read from `SABIROUTE_ADMIN_KEY` and never printed.

## 3. Non-scope (explicitly excluded)

| Excluded | Why |
|---|---|
| WP-11 (Playground / Compare depth; trace → playground re-run) | Deferred by D6 (`TBR-19_phase15_console_upgrade.md:47`; blueprint §4.10) |
| WP-06 part B (Spend window parity, URL persistence, `/admin/costs`/`/admin/latency` window params) | Out of Wave 1 by W1-C; unscheduled; `/admin/latency` is **not** given window params here |
| Glasshouse, Compass C-WP-01/02 | Other workstreams |
| Any backend **write**, flag flip, migration, schema change | Wave 4 reads only |
| `aria-sort`, sortable columns, new sorting UI | Not in Wave 4; no table is made sortable |
| Config **editing** from the browser | Out by D4/roadmap; read-only summary only |
| Showing any env **value**, key secret, hash, or masked secret | CLAUDE.md §9; D4 allowlist |
| Editing a key's budget/rate limit, revoking, rotating, reconciling | Existing write routes; not called |
| A first-use/last-used column | No such field is returned by `GET /admin/api-keys` today (`security/keys.py:20-31`); do not invent it |
| Capping/evicting `LatencyTracker.samples` | Separate memory-bound decision, not Wave 4; recorded as a risk (§4.3) |
| Recomputing the existing latency bar `p95` ring | It is the across-deployment-averages threshold (`dashboard.js:2902-2904, 2738+`); Wave 4 adds **new** per-deployment request-level columns and leaves the ring as is |
| Design-spec redesigns beyond §3.6/§3.9/§3.15 depth | Not in this wave |
| The two Wave 3 harness-count lines beyond the single test edit in §6.6 | One-file, two-line edit only |

## 4. Build contracts

### 4.1 WP-07 — Keys read-only depth

**Objective.** Per-key expand shows on-demand budget/usage, rate-limit and recent-usage count
from the existing read-only GETs; no write control; no key material.

**Backend truth.** No backend change. Uses the existing admin-auth GETs (§1): `/api-keys/{key_id}/budget`,
`/api-keys/{key_id}/rate-limit`, `/api-keys/{key_id}/usage?limit=50&offset=0` (`limit` max 100).
The list payload already carries `rate_limit`, `budget`, `budget_usage`; the expand adds the
on-demand read so a row can be refreshed without a poll and shows live usage detail.

**Frontend contract (DOM / ARIA / focus).**
- **Expand control:** a `button.ctl-btn`-style control (`btn ghost` family) per **active** row
  (`revoked_at` null) placed in a new first column of the keys `dataTable` (proposed: header
  `""` with `aria-hidden` or label "Details"; `PROPOSED`, §9 item 1). Attributes: `type="button"`,
  `aria-expanded="false"` initially, `aria-controls="key-detail-<key_id>"`,
  `aria-label="Show budget and rate limit for <name>"` (or `key_id` when name blank). Revoked rows
  render `—` in that column and are not focusable.
- **Expanded region:** a `tr.key-detail-row` (no `tabindex`) whose single `td` (`colspan` = all
  columns) contains `<section id="key-detail-<key_id>" role="region" aria-label="Budget and rate
  limit for <name>">` with a small `dl` (or `dataTable` of field/value pairs):
  - **Budget:** from `/budget`: daily/monthly tokens, daily/monthly cost USD (`$x.xx`, reset
    period named "per day"/"per month"), and the current period usage (`usage.period`: tokens,
    cost USD) as "used of limit". `budget: null` → "No budget set" (not `0`).
  - **Rate limit:** from `/rate-limit`: `requests_per_minute` "req/min" + `burst_capacity`
    "burst"; null → "Not configured".
  - **Recent usage:** from `/usage`: `total` ("N recorded requests") and up to the returned
    `limit` rows' `request_id` / `created_at` (no prompt/completion; none of those fields exist).
  - **Loading state:** "Loading budget and rate limit…" text in the region until the three reads
    settle. **Error state:** inline named error per failed read ("Budget read failed (HTTP 404)" /
    "Budget read failed (network)"); a 404 on any → "Key no longer exists" (do not invent 0).
    **Unauth (401/403):** existing AUTH handling; no key cleared here.
- **On-demand only:** the three `getJSON()` calls fire on expand (first time per key per session)
  and are cached in an in-memory map keyed by `key_id` (`state.keyDetail`); collapse/expand again
  reuses the cache until the poll's list changes the row (proposed invalidation: on next expand
  after a `keys` poll change or a "Refresh" text button in the region — `PROPOSED`, §9 item 3).
  **Never** in the 15 s poll; `ENDPOINTS` unchanged.
- **Write controls:** `appendKeyWriteForm()` unchanged; with `writes_enabled=false` a static test
  asserts no `POST`/`PUT`/`DELETE` and no submit control appears in the keys panel markup; added
  code calls `getJSON` only.
- **Security:** renders only fields listed above; never `key_hash`, never a secret, never
  `allowed_models` as anything but the existing list text; no new storage key.

### 4.2 WP-08 — `GET /admin/config/summary` + Providers credential column

**Objective.** Answer "is this provider configured?" with an allowlist-only admin GET: provider
name, env-var **name**, set/empty boolean, enabled flags, bind posture, config path/loaded,
validation status — never values (D4, security review recorded before build).

**Backend contract (new module `src/sabiroute/api/config_summary_admin.py`, proposed name; router
`prefix="/admin"`, `dependencies=[Depends(require_admin_key)]`, one `app.include_router(...)` in
`main.py` beside `config_admin` at `main.py:470`).** `GET /admin/config/summary`, admin key
required (401 without), no query params, no side effects, no caching of env values, freshness
header optional (`declare_freshness` with the counter max age, `PROPOSED`). Baseline response
shape (field names `PROPOSED — owner confirmation needed`, §9 item 5):

```json
{
  "providers": [
    {"provider": "groq", "env_var": "GROQ_API_KEY", "set": true},
    {"provider": "local", "env_var": null, "set": null}
  ],
  "flags": {
    "writes_enabled": false,
    "playground_enabled": false,
    "seat_dashboard_enabled": false
  },
  "bind": {"host": "127.0.0.1", "non_loopback_opt_in": false},
  "config": {"path": "config/config.yaml", "loaded": true},
  "validation": "ok",
  "definitions": {
    "set": "true when the named environment variable is present and non-empty; the value is never read into this response"
  }
}
```

- **Providers list:** derived from the loaded config's deployments: `provider` from the radar row
  (`provider`), `env_var` from `litellm_params.api_key` **only when** it is the literal string
  `os.environ/<NAME>` (strip the prefix; `config/models.py:162, 295-303`); a deployment with no
  env reference (keyless local) gets `env_var: null, set: null`. Deduplicate per provider; sorted.
  The `NAME` must match `^[A-Z][A-Z0-9_]*$` (proposed) and is echoed only after that check.
- **`set` computation:** `bool(os.environ.get(name, "").strip())` — a boolean only. The value is
  never assigned to a response field, never embedded in a message, never logged. No
  `_resolve_os_environ_value`, no `load_raw_config(resolve_env=True)` in the handler.
- **`flags`:** read the same `gateway.config` objects `agent_admin.py:30-52` reads
  (`console.writes_enabled`, `playground.enabled`, `seat_dashboard` = harness_plane.enabled AND
  seat_dashboard.enabled — same conjunction as `/admin/console`).
- **`bind`:** `host` = `resolve_bind_host()` result (loopback default `127.0.0.1`; reading
  `SABIROUTE_HOST`/`SABIROUTE_ALLOW_NON_LOOPBACK_BIND` per `remote_access.py:51-82`),
  `non_loopback_opt_in` = that helper's truthiness of `OPT_IN_ENV`. Honesty note: this is the
  resolved configuration default, not a probe of the live socket (a server started with an
  explicit uvicorn host is not observed); say so in a static test comment, not in UI copy.
- **`config`:** `path` = `DEFAULT_CONFIG_PATH` rendered repo-relative (`"config/config.yaml"`,
  `loader.py:20`); `loaded` = the gateway has a config object (`bool(getattr(gateway, "config",
  None))`).
- **`validation`:** `"ok"` when the gateway config object is present, `"not_available"` otherwise;
  no config content, no route table (that stays `/admin/models`).
- **Never included:** any env value, API key, `policy.document`, deployment table, DB URL, Redis
  URL, admin key, `os.environ` dump, `SABIROUTE_ADMIN_KEY`, test credential opt-in value.
- **Fail-closed:** if the owner does not confirm the allowlist, the module is not created and the
  endpoint does not exist; the providers tab behaves as today.

**Frontend contract (Providers tab, `#routes?tab=providers`).**
- On first open of the providers tab (on demand via `getJSON("/admin/config/summary")`, **not**
  in the 15 s poll, not added to `ENDPOINTS`), the panel renders a **credentials header** above
  the existing provider table (the existing `radarTable` stays for the counts/prices/capabilities):
  a labelled `table.data` (or `dataTable`) with caption/`aria-label` "Provider credential status",
  columns **Provider · Credential variable · Status** (proposed; §9 item 6): `provider`, the
  env-var **name** in `<code>`-style text (or `—` when null), and **words** `set` / `empty` /
  `—` (never colour alone; `set: null` → `—` with title "no environment variable declared").
  Page copy under the table: "Names and set/empty only. No credential value is read into this
  page." and the server `definitions.set` sentence as a `panel-note` (plain text).
- **Client allowlist mirror:** the client reads only `provider`, `env_var`, `set` from each
  provider object and never prints any other key from the payload (defence in depth even if a
  bug returned more).
- **States:** loading ("Reading credential status…"), error/404 ("credential status not reported
  by this gateway" — **no credential column at all**, never a fake "empty" for every provider),
  and success. Unreachable-flag handling unchanged.
- **No write control**, no link to editing, no storage.

### 4.3 WP-09 — Latency percentiles (D5 re-check: HOLDS)

**D5 ruling at spec time (2026-12-23).** D5 says "only if the existing tracker stores samples".
Verified this tree: `LatencyTracker.samples: dict[str, list[float]]` (`latency.py:12`) is the raw
per-request sample list, appended by `record()` (`:45-50`), hydrated from `signals` on restart
(`:29-42`); `snapshot()` (`:65-74`) simply does not expose a percentile. **D5 holds** →
WP-09 is in scope. No new storage, no migration, no backend write. **Risk noted:** `samples` has
no cap or eviction (memory grows with requests per model); capping is a separate decision and is
out of Wave 4 (§3). If the owner rules D5 does not hold (e.g. rejects percentiles from an
unbounded in-memory list), record the deferral in the ledger and APPROVALS and build WP-07 +
WP-08 only (§9 item 4).

**Backend contract (additive fields on the existing read).**
- `LatencyTracker.snapshot()` gains `p50_ms` and `p95_ms` per model (names `PROPOSED`, §9 item 7),
  plus nothing else; `samples`, `average_ms`, `last_ms` unchanged. Values are floats rounded to
  2 decimals (`PROPOSED`) or `null` when the model has no samples (it is omitted today when
  empty, so in practice present whenever the entry exists; the `null` case is defined for the
  helper so the contract is closed). **Method: nearest-rank** on the sorted sample list:
  `index = ceil(q * n) - 1` clamped to `[0, n-1]`, `q ∈ {0.50, 0.95}`; one sample → `p50 = p95 =
  sample`; deterministic, no interpolation. A small module-level helper
  `_nearest_rank(values, q)` keeps it testable.
- `GET /admin/latency` returns the extended snapshot unchanged in shape otherwise
  (`admin.py:677-680`). No query params, no new route, no write.
- `tests/test_latency_tracker.py:30-36` exact-dict assertion is updated to the new dict (the one
  pre-existing test edit WP-09 needs).

**Frontend contract (`renderLatency()`, `dashboard.js:2872-2906`).**
- When the payload rows carry `p50_ms` and `p95_ms` (present and not undefined), the latency
  table shows two extra numeric columns **p50** and **p95** (header text `p50`, `p95`, with a
  `title`/`abbr` "milliseconds" — `PROPOSED`, §9 item 8) sourced from `pick(row, ["p50_ms"])`,
  `pick(row, ["p95_ms"])`; null → `—`. Progress bars stay on `average_ms` and the existing
  bar-ring `p95` (across deployment averages) is **unchanged** (it is a different statistic; the
  sub-title or a `panel-note` says the new columns are per-deployment request percentiles from
  the tracker's samples, `PROPOSED` wording).
- When the payload lacks both fields (older gateway / D5 deferred): **no** p50/p95 columns, and
  the panel shows the plain-text label **"avg only"** beside the sub-title (audit/design-spec
  acceptance). Never compute a percentile in JS from an average.
- No JS-side sorting change, no `aria-sort`.

### 4.4 Roles and permissions

| Action | Who | Rule |
|---|---|---|
| `GET /admin/config/summary` | admin key holder only | `require_admin_key` on the router; 401 without (same boundary as `/admin/models`, `models_admin.py:30-36`); no tenant path added |
| `GET /admin/api-keys/{id}/usage\|budget\|rate-limit` | admin key (existing) | unchanged routes; WP-07 adds no auth path |
| `GET /admin/latency` | admin key (existing) | unchanged; additive fields |
| Console UI | admin key in sessionStorage (`sabiroute.console.admincredential`) | unchanged |
| Key material | never displayed after issuance | unchanged |

## 5. Shared design, tokens and accessibility

- **Tokens only:** any new CSS uses existing custom properties (`--panel`, `--panel-2`,
  `--border`, `--text-2`, `--text-3`, `--focus-ring`, `--lime`, `--bad`, `--amber`); no colour
  literal outside the token blocks (`tests/test_phase15_dashboard_static.py:496-547` fence stays
  green); dark + light checked; contrast ≥ AA.
- **Focus:** the keys expand button and any refresh control use the global `:focus-visible` ring
  (`dashboard.css:189-190`); expanded `tr.key-detail-row` is not focusable; credentials table is
  not made a row-focus table; A15 ringless list stays empty.
- **Tables:** keys detail and providers credential table reuse `dataTable()` where the column
  model fits (sticky header and row ring come for free; inert rows stay non-focusable, WP-10
  rule).
- **State vocabulary:** words + symbols, never colour alone: `set` / `empty` / `—`, "No budget
  set", "Not configured", "Key no longer exists", "avg only", "credential status not reported by
  this gateway".
- **A11y checks to add (WP-07, WP-08, WP-09):** **A22** Keys — expand button exists on an active
  row with `aria-expanded="false"`, click flips it to `true`, the region `#key-detail-…` is
  present with an accessible name, focus stays on the button, and the region contains a
  budget/rate-limit word; **A23** Providers — the credential table has an accessible name and
  contains the words `set` or `empty` (or the fallback sentence when the summary read is
  unavailable); **A24** Latency — the table header includes `p50` and `p95` when the payload
  carries them, or the plain-text `avg only` label is present when it does not. `EXPECTED_CHECKS`
  23 → **26** (`PROPOSED`, §9 item 9); if WP-09 is deferred by owner ruling → A24 dropped, 25.

## 6. Tests and harness

### 6.1 Backend tests (new `tests/test_tbr19_wave4_scope.py`, plus existing files)

| Area | Tests |
|---|---|
| WP-08 summary | 401 without admin key; 200 with; response keys are exactly the allowlist set; providers derived from config with `os.environ/NAME`; keyless deployment → `env_var: null, set: null`; `set` true with `monkeypatch.setenv("GROQ_API_KEY", "<sentinel>")`, false with `""`; **the sentinel value appears nowhere in the raw response text (`response.text`)**; flags reflect settings (writes off default); `bind.host == "127.0.0.1"`, `non_loopback_opt_in` false by default; `config.path` ends `config/config.yaml`; `validation == "ok"`; no `POST/PUT/DELETE` route declared on the module; `os.getenv` is not called with `resolve_env=True` path (handler never resolves values) |
| WP-09 tracker | nearest-rank `p50_ms`/`p95_ms` on known samples; one sample → equal to it; empty model absent from snapshot; `average_ms`/`last_ms`/`samples` unchanged; rounding 2 dp; `GET /admin/latency` includes `p50_ms`/`p95_ms` and adds no write route |

### 6.2 Static tests (`tests/test_phase15_dashboard_static.py`, append `test_tbr19_wave4_*`)

- WP-07: keys table gains the expand column; expand button has `aria-expanded`, `aria-controls`;
  added code calls `getJSON` with the three `/admin/api-keys/<id>/…` suffixes only; no
  `POST`/`PUT`/`DELETE`/`method: "POST"` in the added keys code; no new `localStorage`/
  `sessionStorage`; "No budget set", "Not configured", "Key no longer exists" literals present.
- WP-08: `/admin/config/summary` is called on demand (not present in the `ENDPOINTS` map / poll);
  the frontend reads only `provider`, `env_var`, `set`; no `os.environ` value string in
  `dashboard.js`; the fallback sentence "credential status not reported by this gateway" present.
- WP-09: `renderLatency` adds p50/p95 columns only when fields are present; "avg only" literal
  present; no client-side percentile-from-average code (no `percentile(` / `Math.ceil(` in
  `renderLatency`); bar-ring `p95` unchanged.

### 6.3 JavaScript probes / node

- `node --check web/dashboard/dashboard.js` and `node --check scripts/phase15_a11y_tree_verify.mjs`.
- node probes in `tests/test_tbr19_wave4_scope.py` (pattern of `tests/test_tbr19_wave3_scope.py`):
  the three keys detail URL builders; the credentials row formatter maps `set` true→"set",
  false→"empty", null→"—" and ignores any other payload key (a probe payload with an extra
  `value:"SENTINEL"` field renders no `SENTINEL`); the latency column builder shows columns only
  when `p50_ms`/`p95_ms` are present and shows "avg only" otherwise.

### 6.4 Live harness and capture

- **`scripts/phase15_browser_verify.py` (harness only):** seed **one active API key** (project
  `harness`, name `Harness key`, with a budget `{daily_tokens, daily_cost_usd}` and a rate limit
  `{requests_per_minute, burst_capacity}`, and one recorded usage event if the store API allows
  `[BE-check]` B1) so the Keys expand has data in the live run; keep the existing trace/latency
  seeds; do not print the admin key; a throwaway Postgres on `127.0.0.1:55433` (migrate first)
  provides the store, or an in-memory store if the harness already builds one (`PROPOSED`, §9
  item 10).
- **A11y harness `scripts/phase15_a11y_tree_verify.mjs`:** add A22, A23, A24 (§5), number them
  after A21, raise `EXPECTED_CHECKS` 23 → 26 (`PROPOSED`). A0–A21 and Z0 unchanged.
- **Capture:** `capture-wave3.mjs` is the template; add the Wave 4 states: keys expanded (one
  active row), providers tab with credential header (`#routes?tab=providers`), latency with
  p50/p95 columns. **Matrix `PROPOSED`:** the 17 destinations + 6 Routes tabs (92) + 3 Wave 4
  states × 4 combos = **104 images** (or 26 cells × 4). `live-report.json` counters: 0 console
  errors, 0 failed admin reads (the new `/admin/config/summary` must answer 200 in the live run).

### 6.5 Gates (commands from repo root)

```
./.venv/bin/python -m pytest -q tests/test_tbr19_wave4_scope.py tests/test_phase15_dashboard_static.py tests/test_tbr19_wave3_scope.py tests/test_tbr19_wave2_scope.py tests/test_tbr19_wave1_scope.py tests/test_phase15_console_routing_table.py tests/test_phase15_dashboard_serving.py tests/test_rem_wave1_console_trust.py tests/test_admin_models.py tests/test_latency_tracker.py tests/test_admin.py tests/test_phase15_a11y_tree_census.py
./.venv/bin/python -m pytest -q $(grep -rl "dashboard.js" tests/*.py)
./.venv/bin/python -m pytest -q --ignore=tests/test_harness_conformance_r2b.py
./.venv/bin/ruff check web tests src
./.venv/bin/mypy src
node --check web/dashboard/dashboard.js
```

Live: a11y tree ≥ 26/26 (`EXPECTED_CHECKS = 26`), 104-image capture (or the confirmed matrix),
`live-report.json` 0 console errors / 0 failed admin reads.

### 6.6 The one Wave 3 test edit

`tests/test_tbr19_wave3_scope.py:612-613` pins `const EXPECTED_CHECKS = 23;` and `"A20"`/`"A21"`;
the Wave 4 harness edit raises the count to 26 and adds `"A22"`–`"A24"`. Update exactly those
lines to the new count and the id list; nothing else in Wave 3 tests changes. If WP-09 is
deferred, the pinned count is 25 and `"A24"` is not required.

## 7. Evidence to produce with the implementation

Path convention (follows Waves 1–3): `artifacts/phase15-wave4-<YYYY-MM-DD>/` — proposed
`artifacts/phase15-wave4-2026-12-23/` when built the same day (`PROPOSED`, blueprint §9 item 10).

1. `LEDGER.md` — one row per gate with counts and the D5 ruling recorded (HOLDS / DEFERRED).
2. Pytest logs for §6.5 (targeted, dashboard.js-reading, full suite excl.
   `test_harness_conformance_r2b.py`; the known pre-existing `test_api_freshness.py` savings-60
   failure is reported, not fixed).
3. `ruff.txt`, `mypy.txt`, `node-check.txt`.
4. `a11y-tree-live-run.json` — 26/26 (`EXPECTED_CHECKS = 26`) or 25/25 if WP-09 deferred.
5. `capture-wave4.mjs` + `shots/` — live capture in the shape of `capture-wave3.mjs`; 104 images
   (or confirmed matrix); `live-report.json` 0 console errors, 0 failed admin reads.
6. **WP-08 security review note** — the allowlist as built, the planted-value test output, the
   reviewer sign-off line; must exist before WP-08 code is merged into the build.
7. WP-09 unit-test output (known samples → p50/p95) and D5 re-check citation (`latency.py:12, 45-50, 65-74`).
8. Visual review note: keys expanded, providers credential header, latency columns (dark/light).

## 8. Rollback

- **WP-07:** revert the keys-panel changes in `web/dashboard/dashboard.js` and any added CSS;
  revert the harness seed; delete the WP-07 tests. No backend/data state to undo (in-memory cache
  only).
- **WP-08:** delete `src/sabiroute/api/config_summary_admin.py`; remove its `include_router` line
  in `main.py`; revert the providers header in `dashboard.js`/CSS; delete the tests. No flag,
  migration or stored state exists.
- **WP-09:** remove `p50_ms`/`p95_ms` from `latency.py` and the helper; revert `renderLatency`
  columns and the "avg only" label; restore `tests/test_latency_tracker.py:30-36`; delete the
  WP-09 tests.
- **Harness:** revert A22–A24, restore `EXPECTED_CHECKS = 23` and the two Wave 3 test lines;
  remove `artifacts/phase15-wave4-*/`. Backend reads carry no state; no migration/flag exists.
- Each WP rolls back independently (disjoint files).

## 9. Owner gate

- [x] **W4-A (WP-07):** expand control on active keys only (`aria-expanded`, `aria-controls`),
  on-demand `getJSON` of the three existing GETs, in-memory cache, honest null/404/error states,
  write control still absent with `writes_enabled=false` (§4.1).
- [x] **W4-B (WP-08 backend, D4):** allowlist field set confirmed by the owner; **security review
  recorded before code**; `GET /admin/config/summary` admin-only, env-var names + set booleans
  only, planted-value test; fail closed if no allowlist (§4.2).
- [x] **W4-C (WP-08 frontend):** providers tab credential header with name + `set`/`empty`/`—`
  words, on-demand read not polling, fallback sentence when absent/404, client reads allowlisted
  keys only (§4.2).
- [x] **W4-D (WP-09, D5):** D5 re-checked **HOLDS** (`latency.py:12, 45-50, 65-74`); additive
  `p50_ms`/`p95_ms` nearest-rank fields on the existing `/admin/latency`; columns only when
  present; "avg only" label otherwise; bar-ring `p95` untouched; or owner rules D5 does not hold
  and records the deferral → WP-09 dropped from Wave 4 (§4.3).
- [x] **W4-E (a11y + harness):** A22/A23/A24, `EXPECTED_CHECKS` 23 → 26 (or 25 if WP-09
  deferred), the two-line Wave 3 test edit (§6.6).
- [x] **W4-F (fence):** one new read only (config summary); no write route, flag, migration,
  dependency or new storage key; WP-06 part B, WP-11, Glasshouse, Compass, `aria-sort` not
  started; Wave 1–3 untouched (except §6.6).
- [x] **W4-G:** stay on `feat/operation-compass-c0-source-typing` @ `e3c0730`; no branch, commit,
  merge, rebase or push without separate owner instruction; evidence under
  `artifacts/phase15-wave4-<date>/`; phase retained at Phase 15.

### Open items — resolved by this draft vs needing owner confirmation

| # | Item (blueprint §8.3 / §9) | Status in this draft | Owner action |
|---|---|---|---|
| 1 | Keys expand column header/label and expand-control wording (`aria-label`) | `PROPOSED` §4.1 | confirm |
| 2 | Config summary read is on-demand when the providers tab opens (not the 15 s poll) | `PROPOSED` §2.1, §4.2 | confirm (alternative: poll entry) |
| 3 | Key detail cache: in-memory per session; refresh on next expand after a `keys` poll change or a Refresh button | `PROPOSED` §4.1 | confirm |
| 4 | D5 ruling: tracker stores samples → **WP-09 buildable**; if the owner rules D5 does not hold, record the deferral and drop WP-09 (a11y count 25) | `PROPOSED — owner confirmation needed` §4.3 | confirm build or rule deferral |
| 5 | `GET /admin/config/summary` exact field names/shape (`providers[].{provider,env_var,set}`, `flags`, `bind`, `config`, `validation`, `definitions`) and the proposed module name `config_summary_admin.py` | `PROPOSED — owner confirmation needed` §4.2 | confirm + **security review sign-off (D4)** |
| 6 | Providers credential header column labels (`Provider · Credential variable · Status`) and its placement above the existing provider table | `PROPOSED` §4.2 | confirm |
| 7 | WP-09 field names `p50_ms`/`p95_ms`, nearest-rank method, 2-dp rounding, null for empty | `PROPOSED — owner confirmation needed` §4.3 | confirm |
| 8 | Latency column headers `p50`/`p95` and the note wording distinguishing the bar-ring `p95` | `PROPOSED` §4.3 | confirm |
| 9 | a11y numbering A22/A23/A24 and `EXPECTED_CHECKS` 23 → 26 (25 if WP-09 deferred); the two Wave 3 test lines updated | `PROPOSED — owner confirmation needed` §5, §6.6 | confirm |
| 10 | Evidence dir `artifacts/phase15-wave4-<date>/`; harness key-seed mechanism (Postgres fixture key vs in-memory) | `PROPOSED` §6.4, §7 | confirm |
| 11 | Capture matrix 104 images (92 + 3 states × 4) vs 92 unchanged | `PROPOSED` §6.4 | confirm matrix |
| 12 | Spec file name `docs/planning/TBR-19_WAVE4_SCOPE_SPEC.md` and entry title `## TBR-19 Wave 4 scope (WP-07, WP-08, WP-09): **Accepted (date, owner)**` (blueprint §9 item 1, `:700`) | `PROPOSED` §11 | confirm at acceptance |
| 13 | Rollback per WP, no migration/flag/stored state | `PROPOSED` §8 | confirm |
| 14 | Phase retained at **Phase 15** (no new phase number) | `PROPOSED` (TBR-19 `:69-74`; blueprint §3 line 117) | confirm |

## 10. `[BE-check]` register

| # | Item | Tag | Who closes it | Wave 4 impact |
|---|---|---|---|---|
| B1 | Key-store fixture API for the live harness: `create(ApiKeyRecord)` + `set_budget`/`set_rate_limit` + a recorded usage event (`list_usage_events` source) — exact call signatures for seeding one active key in `phase15_browser_verify.py` | `[BE-check]` | builder verifies with a unit test before the live run | §6.4 WP-07 live evidence; if seeding is not possible without a schema change, the live evidence uses a test-local seeded state instead and the ledger records it |
| B2 | `GET /admin/config/summary` allowlist + security review (blueprint §9 item 5, `:704`) | `PROPOSED — owner confirmation needed` + `[BE-check]` | owner security review **before code** | §4.2; fail closed |
| B3 | WP-09 percentile method/names and D5 re-confirmation (blueprint §9 item 6, `:705`) | `PROPOSED — owner confirmation needed` | owner + backend | §4.3; D5 holds today |
| B4 | WP-09 D5 confirmed in code: `LatencyTracker.samples` exists and is populated (`latency.py:12, 45-50, 65-74`); `snapshot()` exposes only count/avg/last | resolved by inspection (`VERIFIED BY INSPECTION`) | builder records in ledger | §4.3 buildable; memory-unbounded `samples` noted as risk |
| B5 | `/admin/api-keys/{id}/usage` limit ceiling is **100** (not 200) and default 50 (`admin.py:2157-2161`); list limit ceiling 200 (`:1670-1683`) | resolved by inspection | builder uses 50 | §4.1 |
| B6 | Blueprint §4.7/§4.8/§4.9 admin.py line numbers and sizes are stale against this tree (e.g. list `:1663-1703`, usage `:2154-2223`, budget `:2269-2293`, rate-limit `:2007-2026`, latency `:677-680`) | resolved by inspection | builder cites this spec's lines | §1, §4 |
| B7 | `tests/test_latency_tracker.py:30-36` exact-dict assertion must be updated with WP-09 | must hold at build | builder updates that one test | §4.3, §6.1 |
| B8 | Harness contract: `EXPECTED_CHECKS` 23 → 26 and the two Wave 3 test lines (`tests/test_tbr19_wave3_scope.py:612-613`) must move together or the Wave 3 static test fails | must hold at build | builder updates both in one change | §5, §6.6 |
| B9 | No new poll entry: `/admin/config/summary` and the three key-detail reads are absent from `ENDPOINTS`; one poll cycle unchanged | must hold at build | builder greps + static test | §2.1, §4.1, §4.2 |
| B10 | No write verb in added frontend code; writes stay absent with `writes_enabled=false` | must hold at build | builder static test | §4.1 |
| B11 | `resolve_bind_host()` reports the resolved configuration default, not the live socket host (`remote_access.py:51-82`, `main.py:655`) | STATIC-ANALYSIS FINDING | builder states it in the security note; no UI claim | §4.2 |
| B12 | Blueprint §9 item 12 — commit instruction/branch (owner decision, D7, `:711`) | owner decision | owner | not Wave 4; nothing committed |
| B13 | Untouched by design: blueprint §9 item 7 (WP-06 part B — unscheduled), item 11 (WP-11 deferred by D6) | out of Wave 4 | owner (future scope) | confirmed not started |

## 11. Traceability

| Source | Requirement | Where in this spec |
|---|---|---|
| Blueprint §3 line 117 | Wave 4 = WP-07, WP-08, WP-09 (conditional D5), independent; this spec file and APPROVALS entry title; records the D5 ruling and D4 security review | Header; §2; §4.3; §9 items 4, 5, 12 |
| Blueprint §4.7 `:401-425` | Keys expand only for active keys, three on-demand GETs, cache in memory, honest null/404/error, no write controls, tests, evidence, rollback, DoD | §4.1; §6; §7; §8; §9 W4-A |
| Blueprint §4.8 `:428-456` | `GET /admin/config/summary` allowlist (names + set/empty, never values), security review, fail-closed providers header, tests, rollback, DoD | §2.1; §4.2; §6; §7; §8; §9 W4-B, W4-C |
| Blueprint §4.9 `:460-478` | D5 check, additive p50/p95 from samples, null empty, nearest-rank proposal, frontend columns only when present, "avg only" fallback, tests, rollback | §4.3; §6; §8; §9 W4-D |
| Blueprint §5.1 `:496`, §5.2 `:515-522`, §5.3 `:526-532`, §5.4 `:549-550` | Reuse `dataTable`, token-only colour, words not colour, a11y checks for keys/config/latency | §5 |
| Blueprint §6.1–6.3 (`:556-619`) | Commands, gates, ledger template | §6.5; §7 |
| Blueprint §9 items 5, 6, 10 (`:704-709`) | Config summary allowlist; percentile names/method + D5; evidence naming | §9 items 5, 7, 10; §10 B2, B3 |
| Design spec §3.9 (`:153-159`) | Keys: expandable row shows used/limit budget (USD, reset period), rate limit, recent usage count; write buttons absent unless writes enabled; acceptance | §4.1; §9 W4-A |
| Design spec §3.15 (`:182-187`) | Config summary: bind host, config path, enabled flags, auth mode present/absent; names/set-empty only; allowlist by construction | §4.2 |
| Design spec §3.6 (`:138-143`) | Latency: add p50/p95 if payload provides; "avg only" until percentiles exist | §4.3 |
| Design spec §5 (`:200-206`) | Keyboard/SR/colour/motion for new surfaces; harness A17+ | §5; §6.4 |
| TBR-19 D4/D5/D6 (`TBR-19_phase15_console_upgrade.md:45-47`) | Allowlist read subject to security review; percentiles only if samples exist; WP-11 deferred | Header; §2.1; §4.3; §3 |
| Wave 3 spec §1, §6 (`TBR-19_WAVE3_SCOPE_SPEC.md`) and Wave 3 ledger | 23/23 baseline, capture template, Wave 1–3 untouched except the single harness-count edit | Header; §6.4, §6.6; §9 W4-F |

### Draft APPROVALS entry (for the owner to accept; **not** written to `APPROVALS.md` by this draft)

```
## TBR-19 Wave 4 scope (WP-07, WP-08, WP-09): **Accepted (YYYY-MM-DD, owner)**

Basis: the owner's acceptance of YYYY-MM-DD, verbatim:

> <owner message verbatim>

- **Spec:** `docs/planning/TBR-19_WAVE4_SCOPE_SPEC.md` (status line accepted YYYY-MM-DD, §9 boxes W4-A…W4-G ticked).
- **Covers:** Wave 4 only — WP-07 (Keys read-only expand: on-demand budget/usage, rate-limit, recent-usage count; no write control); WP-08 (`GET /admin/config/summary` allowlist: env-var names + set/empty booleans only, never values; providers credential column with fail-closed fallback; security review recorded); WP-09 (latency p50/p95 percentiles from the existing tracker samples — D5 ruling: HOLDS / DEFERRED, one of the two stated); phase retained at Phase 15.
- **Security review (D4 condition):** <sign-off line: reviewer, date, allowlist confirmed>.
- **D5 ruling:** <HOLDS — WP-09 built | DEFERRED — WP-09 dropped, a11y count 25>.
- **Does not cover:** WP-11 (D6), WP-06 part B, Glasshouse, Compass, backend writes, flags, migrations, `aria-sort`, config editing, any env value.
- **Next:** build per the accepted spec; gates as §6.5; evidence under `artifacts/phase15-wave4-<date>/`.

Approved by: ________ (owner) Date: ________ Conditions: Wave 4 only, under TBR-19 and D1–D7
```
