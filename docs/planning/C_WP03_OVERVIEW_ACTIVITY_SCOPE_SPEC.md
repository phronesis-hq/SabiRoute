# C-WP-03 — Overview and Activity (customer analytics) scope spec (draft for owner acceptance)

**Name disambiguation:** this is **Operation Compass `C-WP-03`**, a customer-webapp slice under `web/compass/`. It is not Operation Glasshouse `WP-07/S5` (the backend tenant activity analytics slice whose contract this draft consumes when accepted), not Operation Lantern `L-WP-*`, not a Glasshouse backend slice, not a TBR-19 wave, and not the operator `/admin/usage` console. Compass owns `C-WP-01`–`C-WP-10`; Glasshouse owns backend `G-WP-*`; Lantern owns the operator console `L-WP-*` (`docs/planning/OPERATION_COMPASS_ENGINEERING_BLUEPRINT.md:9`, `:93-128`, `:193-227`).

**Status:** Accepted (2026-12-22, owner) — Phase 81. Recorded verbatim in `docs/planning/APPROVALS.md` under "Operation Compass C-WP-03". Owner confirmations at acceptance: P-CWP03-01…P-CWP03-14 confirmed as proposed; live analytics/export awaits Glasshouse S5/WP-07 (not accepted/built); `cloud_account.enabled`, `console.writes_enabled`, and `source_typing.enabled` remain default-off. Phase 81 is assigned under AR-OD-A9; `PHASE_MAP.md` is an owner record and was not edited by the builder.

**Date:** 2026-12-22 · **Owner:** SabiRoute owner
**Base:** `main @ d69e799`; current branch `feat/operation-compass-c0-source-typing` @ `e3c0730`, with uncommitted C0/S0/S1/S2, C-WP-01, C-WP-02, Lantern Waves 1–3, and other work preserved. No branch, commit, merge, rebase, or push by this draft. `main @ d69e799` is the only base (CR-OD-G2).
**Proposed phase (owner assignment at acceptance, AR-OD-A9):** **Phase 81 `PROPOSED — owner confirmation needed`**. `APPROVALS.md` records Phase 78 for C-WP-01 (`:1369-1396`), Phase 79 for C-WP-02 (`:1426-1448`), and Phase 80 for Glasshouse WP-03/S2 (`:1398-1422`). No Phase 81 was found in `APPROVALS.md` or `PHASE_MAP.md` at inspection. The phase is not self-assigned here.
**Depends on:** accepted C-WP-01 (Phase 78, `APPROVALS.md:1369-1396`), accepted C-WP-02 (Phase 79, `APPROVALS.md:1426-1448`), accepted and built Glasshouse S1 (Phase 58/59, `APPROVALS.md:1344-1363`; ledger `artifacts/operation-glasshouse-wp02-s1-2026-12-22/COMPLETED_LEDGER.md`), accepted and built Glasshouse S2/WP-03 (Phase 80, `APPROVALS.md:1398-1422`; ledger `artifacts/operation-glasshouse-wp03-s2-2026-12-22/COMPLETED_LEDGER.md:6` — builder Gate PASS, owner closure entry not yet recorded), and **Glasshouse S5/WP-07 for live data and export** (not accepted; blueprint block `OPERATION_GLASSHOUSE_ENGINEERING_BLUEPRINT.md:416-429`; readiness matrix `SABIROUTE_IMPLEMENTATION_READINESS_MATRIX.md:108-117`).
**Decisions applied:** CR-OD-G1 (accepted repo docs govern), CR-OD-G2 (base rule), CR-OD-A1 (per-slice scope spec), AR-OD-A9 (phase assigned at acceptance), CR-OD-R1 (six role slugs), **CR-OD-X1** (export: Org Owner/Admin/Viewer only; audited; `CONSOLIDATED_OWNER_DECISION_REGISTER.md:146`), CR-OD-U1 (filters are reads; no console write scope opened; matrix `:117`), C0 declared source typing as informational metadata (`APPROVALS.md:1308-1321`), and `SABIROUTE_PRODUCT_SYNTHESIS.md:52` (customer pages separate from the operator console).
**Effort — estimate, not a measurement:** 3–5 ideal days for the shell, contract wiring, URL-state model, and tests (live data is S5's effort, not counted here).

---

## 1. Goal

Make the customer **Overview** and **Activity (Overview / Trends / Explore)** routes in `web/compass/` real customer-facing shells wired to the **doc 09 §10 activity contract** (four tenant paths: `/admin/activity/overview`, `/admin/activity/trends`, `/admin/activity/explore`, `/admin/activity/export`), with:

- URL-persisted, shared filter state across the three Activity tabs (`#/activity?tab=…&from=…`), invalid params ignored;
- source/provenance labels on every metric (`provider_reported` / `estimated` and the `cost_source` vocabulary), never a guessed label;
- a read-only trace drill-down opened from a filtered Activity row, returning to the same filters;
- an **org-role-only CSV export control** (Owner / Org Admin / Org Viewer), explained when disabled for workspace roles and server-enforced.

Live analytics and export **wait for Glasshouse S5/WP-07**. Until S5 is accepted and built, the four paths do not exist and return 404; the UI must render an honest **unavailable** state — not zeros, not sample data, not an error that pretends the data is empty. The same client code goes live when S5 lands [**PROPOSED — owner confirmation needed**, P-CWP03-02]. No operator `/admin/usage` or `/admin/requests*` contract is consumed (`api/admin.py:834-927` are operator routes; `OPERATION_GLASSHOUSE_ENGINEERING_BLUEPRINT.md:140` marks tenant `/admin/activity/*` as `[MISSING]`).

Done means: Overview and Activity render their shells for signed-in members within the chosen scope; the three tabs share one filter state in the hash query; every rendered number carries its source label or is not rendered; the trace subview is read-only and returns focus and filters; the export control appears only for org roles, is disabled with a named reason for workspace roles, and is a plain same-origin GET to the contract path; no fake zero, no guardrails tab, no operator routing/health page, no backend change; the tests in §7 pass; and the owner has accepted this spec before any build began.

---

## 2. Verified starting point (current tree)

Labels: **VERIFIED BY INSPECTION** = read directly at the cited path; **STATIC-ANALYSIS** = derived from cited code/spec without running it; **RUNTIME** = observed command result; **INFERRED** = assumption needing confirmation; **UNVERIFIED** = not checked.

| Fact | Evidence and label |
|---|---|
| Git state | Branch `feat/operation-compass-c0-source-typing`, HEAD `e3c0730`, base `main @ d69e799`; dirty tree carries C0/S0/S1/S2, C-WP-01, C-WP-02, Lantern Wave 1–3, and `.impeccable/config.json`. VERIFIED BY INSPECTION (`git status`/`git log` as inspected during drafting). |
| Compass assets | `web/compass/index.html` (95 lines), `compass.js` (1,016 lines), `compass.css` (378 lines), `design-system.html` (139 lines). VERIFIED BY INSPECTION (`wc -l`). |
| 23-route registry | Inline JSON `compass-route-registry` v1, `base: "/portal/"`, default `overview`, `activityTabs: ["overview","trends","explore"]`, query keys `from,to,tz,model,provider,key,member,status,group,metric,rollup,tab` (`web/compass/index.html:58-90`; `web/compass/compass.js:5-11`). VERIFIED BY INSPECTION. |
| Overview / Activity rows today | `{"id":"overview","hash":"#/overview",…,"slice":"C-WP-03","state":"disabled","roles":[six slugs]}` and `{"id":"activity",…,"state":"disabled",…}` (`web/compass/index.html:67-68`). State counts asserted: 19 `disabled`, 3 `auth-shell`, 1 `not-found` (`tests/test_compass_route_registry.py:113-129`). VERIFIED BY INSPECTION. |
| Tab normalization exists | `resolveRoute` → `filterParams` keeps only allowlisted query keys, forces `tab` to one of `activityTabs`, defaults unknown/missing `tab` to `overview` (`web/compass/compass.js:54-98`); asserted by `tests/test_compass_route_registry.py:201-205` (`tab=trends` kept, `bogus` dropped, unknown tab → `overview`). VERIFIED BY INSPECTION. |
| Signed-in data-route renderer today | With `state.status === "signed_in"`, every non-auth data route renders `renderDisabled(route)` — "Customer console is not enabled" (`web/compass/compass.js:691`, `:401-407`). This is the insertion point for C-WP-03. VERIFIED BY INSPECTION. |
| S1 client pattern | `request(method, path, options)` uses `fetch` with `credentials: "same-origin"`, relative same-origin paths only, JSON body, `X-Sabi-Tenant-Request: 1` on state-changing calls, reads `X-SabiRoute-Request-Id` (`web/compass/compass.js:136-160`). No `document.cookie`, `localStorage`, `sessionStorage`, `http://`, `https://`, `innerHTML`, `Authorization` (`tests/test_compass_auth_contract.py:146-155`; `tests/test_compass_route_registry.py:132-152`). VERIFIED BY INSPECTION. |
| Allowed S1 path allowlist | `ALLOWED_S1_PATHS` = 10 entries (`tests/test_compass_webapp_static.py:21-32`); every `/admin/…` literal in `compass.js` must be a subset (`:65`). Adding activity paths requires extending this set (and the harness allowlist, below). VERIFIED BY INSPECTION. |
| Scope model | In-memory scope selection (`state.scope` = `org:<id>` or `workspace:<id>`), derived from `GET /admin/auth/me` roles and `/admin/org/workspaces` (`web/compass/compass.js:171-213`, `:727-760`; `index.html:20-26`). Persistence is in-memory only (C-WP-02 accepted P-CWP02-05). VERIFIED BY INSPECTION. |
| S1 tenant routes exist | Router under `/admin/auth`, `/admin/org`, `/admin/workspaces`, registered only when `cloud_account.enabled` is true; request-time gate 403 `cloud_account_disabled` (`S1_SESSIONS_AUTH_SCOPE_SPEC.md:96`; `:94-122` route table). VERIFIED BY INSPECTION. |
| S2 status | Accepted (2026-12-22, owner) — Phase 80 (`APPROVALS.md:1398-1422`); builder ledger Gate PASS, Status COMPLETE, owner closure entry not yet recorded (`artifacts/operation-glasshouse-wp03-s2-2026-12-22/COMPLETED_LEDGER.md:6`). Supplies tenant-scoped keys/allowed-providers that the Key filter may list once a key-list contract for customers exists (S2 routes are `/admin/api-keys*`, not an activity filter contract). VERIFIED BY INSPECTION. |
| S5/WP-07 does not exist | No `src/sabiroute/api/tenant_activity.py`, no `/admin/activity/*` route in the tree; Glasshouse blueprint `:416-429` defines it as proposed; readiness matrix `:108-117` lists dependencies WP-02, WP-03, WP-04 (S3 not accepted in `APPROVALS.md` at inspection) and approval "Accepted spec; OD-X1, OD-U1". VERIFIED BY INSPECTION. |
| Operator usage routes (not a customer contract) | `GET /admin/usage` and `GET /admin/usage/daily` exist on the operator router (`src/sabiroute/api/admin.py:834-927`); `MAX_USAGE_WINDOW_DAYS = 366` sits at `src/sabiroute/api/admin.py:87` (doc 09 §10 cites it as `:70`; the line moved — cite `:87` in this tree). The console may not consume these. VERIFIED BY INSPECTION. |
| Doc 09 §10 contract | Four paths, query `from,to,tz,model,provider,key,member,status` (+ `metric`, `bucket` for trends; + `metric`, `group`, `subgroup`, `rollup`, `limit` for explore); export "same filters; returns CSV"; "source: `provider_reported`|`estimated` per metric where relevant, and `truncated` flags"; 401/403/404/422/400/429 errors per Glasshouse blueprint `:421` (`09_SABIROUTE_ACCOUNT_AND_GOVERNANCE_API_SPEC.md:156-168`). VERIFIED BY INSPECTION. |
| Source vocabulary in the tree | `COST_SOURCE_ESTIMATED_CONFIG = "estimated_config"`, `COST_SOURCE_ACTUAL_CONFIG_PRICE = "actual_config_price"`, `COST_SOURCE_PROVIDER_REPORTED = "provider_reported"` (defined, **never written** — `src/sabiroute/cost.py:15-36`), `COST_SOURCE_UNKNOWN = "unknown"`, `COST_SOURCE_LOCAL = "local"` (`cost.py:37-45`); `cost_source` column on usage rows (`src/sabiroute/security/store.py:109`, `:112`). VERIFIED BY INSPECTION. |
| C0 declared source typing | `source_type: first_party|upstream_aggregator|local|byok`, `aggregator`, `credential_owner`, `price_source` on deployments; `SourceTypingSettings.enabled = False` default (`src/sabiroute/config/models.py:681-689`; `C0_SOURCE_TYPING_SCOPE_SPEC.md:30-38`); router defaults absent to `first_party` (`src/sabiroute/routing/router.py:326-339`). Informational for Activity source labels (`OPERATION_COMPASS_ENGINEERING_BLUEPRINT.md:107`). VERIFIED BY INSPECTION. |
| Flags | `CloudAccountSettings.enabled = False` (`src/sabiroute/config/models.py:1010-1019`); `ConsoleSettings.writes_enabled = False` (`:692-700`); `SourceTypingSettings.enabled = False` (`:681-689`). VERIFIED BY INSPECTION. |
| `/portal/` mount | `src/sabiroute/api/portal.py:22-40` (`portal_dir`, `mount_portal`), called at `src/sabiroute/main.py:581`; C-WP-03 needs no mount change. VERIFIED BY INSPECTION. |
| A11y harness | `scripts/compass_a11y_tree_verify.mjs`: `EXPECTED_CHECKS = 16` (`:647`), checks C01–C16; request allowlist `ALLOWED_ADMIN` has 9 regexes (`:488-498`) and C12 fails on any other `/admin` path (`:500-511`); C07 checks the Overview honest state and that no metric value is fabricated (`:433-442`). VERIFIED BY INSPECTION. |
| Existing Compass tests | `tests/test_compass_webapp_static.py` (7 tests), `test_compass_route_registry.py` (4), `test_compass_a11y_contract.py` (7), `test_compass_auth_contract.py`, `test_compass_portal_mount.py`, `test_compass_a11y_tree.py` (seeded S1 app with `cloud_account.enabled=True`, owner `owner@example.com`, workspaces Acme/Default + Second; `tests/test_compass_a11y_tree.py:53-83`). VERIFIED BY INSPECTION. |
| Phase numbering | `APPROVALS.md` ends at line 1473 (TBR-19 Wave 3 entry, `:1450+`); Phases 78/79/80 recorded; **no Phase 81** in `APPROVALS.md` or `PHASE_MAP.md`. VERIFIED BY INSPECTION. |

---

## 3. Scope

### 3.1 In scope

1. **Overview (`#/overview`) customer shell** — headline metric cards for the selected scope and range, source/provenance badge on each metric, link to the filtered Activity rows, honest loading / empty / unavailable / forbidden / error states.
2. **Activity (`#/activity`) with three tabs — `overview`, `trends`, `explore`** — tab strip, shared filter bar, results area per tab (tables and an accessible chart or chart-equivalent summary), driven only by the doc 09 §10 query contract.
3. **URL-persisted filter state** in the hash query, shared across tabs, invalid/unknown params ignored, deep links shareable within a tenant, never a secret in the URL.
4. **Source/provenance labels** — text badge per metric (`provider_reported` / `estimated` from the contract's `source`; `cost_source` vocabulary where supplied; declared deployment source label where supplied), unknown displayed as "Source not reported", never assumed.
5. **Read-only trace drill-down** from a filtered row — in-place subview addressed by an opaque row reference in the hash query; no prompt/completion content fields; closes back to the same filters and focus.
6. **Org-role CSV export control** — visible/enabled for `org_owner`, `org_admin`, `org_viewer` only (CR-OD-X1); disabled with named reason for workspace roles (doc 08 §3.6); a same-origin GET to the contract export path with the same filters; no client-side CSV assembly.
7. **Activity contract client** — the four relative same-origin paths from doc 09 §10 only, an explicit state machine, and an honest **unavailable** state when the paths return 404 (S5 not built) or 403 `cloud_account_disabled`.
8. **Route-registry metadata and harness/test updates** named in §4, plus the tests and evidence pack in §7.
9. **Documentation of the S5 contract expectations** this UI depends on (§5.1, §10 `[BE-check]`s) so the S5 spec can be written against them.

### 3.2 Out of scope (explicit)

- **Any backend, route, schema, migration, or flag change.** S5/WP-07 is Glasshouse's; Compass does not add `/admin/activity/*`, does not edit `src/sabiroute/`, and does not flip `cloud_account.enabled`, `console.writes_enabled`, or `source_typing.enabled`.
- **Consuming operator routes** — no `/admin/usage`, `/admin/usage/daily`, `/admin/requests*`, `/admin/metrics`, `/admin/costs`, or any other operator path; no admin key/OIDC in the customer console.
- **Guardrails tab** (S7/G-WP-14 deferred; `OPERATION_COMPASS_ENGINEERING_BLUEPRINT.md:119`, `:217-221`), **operator Routing / Health / Latency / Tokens pages**, **full operator `/traces` workspace** — none exist as customer pages.
- **Budget/refusal context** from S3 (only "where budget context is displayed"; C-WP-03 shows none; S3 not accepted).
- **Keys list, Budgets, Wallet, Members, Notifications, Privacy, Audit, Settings** — later slices; the `key` and `member` filter controls offer a free-text or opaque id input only if S5 defines the value shape, otherwise stay text-free (see P-CWP03-07).
- **Fake data, sample rows, seeded metrics, fabricated zeros, estimated-as-reported mislabels, client-side CSV, client-side export auditing** ("audited" is the server's act; the UI only shows what will be exported and to whom, doc 08 §6).
- **Content/response logging fields** in any row, trace, or export.
- **Edits to** `APPROVALS.md`, `PHASE_MAP.md`, accepted specs, `web/dashboard/**`, Glasshouse files, or existing tests outside the Compass test changes listed in §4; branch/commit/merge/rebase/push; secrets.

---

## 4. Exact files and modules

All paths are new/modified only if the owner accepts this spec. Existing paths not listed must remain byte-unchanged.

| Path | Change | Purpose / constraint |
|---|---|---|
| `web/compass/index.html` | modify | Keep shell, landmarks, 10 nav links, 23-route registry, `/portal/` base. Add an `activityContract` block inside the registry (metrics `spend|requests|tokens`; buckets `hour|day|week`; group/subgroup/rollup lists — empty until S5 fixes them; export roles `["org_owner","org_admin","org_viewer"]`; tab labels). Extend `queryKeys` with `bucket`, `subgroup`, `limit`, and (if P-CWP03-10/P-CWP03-11 confirmed) `workspace`, `trace`. Keep `overview`/`activity` `state:"disabled"` and the six-slug `roles` arrays; add `"contract":"activity-v1"` metadata only. No inline handlers, no `value=`, no network URLs. |
| `web/compass/compass.js` | modify | Add the activity client and renderers: request builders for the four contract paths; activity state machine (`idle/loading/ready/empty/unavailable/forbidden/signed_out/error`); Overview cards; Activity tablist + panel; filter bar; Trends table/chart summary; Explore group-by table; trace subview; export control; source-label mapping. Hash-query sync helpers (read/merge/replace via `location.hash` only). `innerHTML` forbidden; `textContent`/`createElement` only. No storage, no cookie read, no absolute URL, no operator path. |
| `web/compass/compass.css` | modify | Styles for the tab strip, filter bar, metric cards, source badges, data tables, chart summary, trace subview, export button/disabled state, unavailable/empty/error blocks — reusing C-WP-01 tokens/classes, preserving focus-visible, reduced-motion, dark/light, 1440/390. |
| `web/compass/design-system.html` | modify (optional) | Preview the new primitives only if they are reused across slices; static, no network. |
| `scripts/compass_a11y_tree_verify.mjs` | modify | Raise `EXPECTED_CHECKS` from 16 to **20** (P-CWP03-12) adding C17–C20 (§7.6); extend `ALLOWED_ADMIN` with the four activity path regexes (`/^\/admin\/activity\/(overview|trends|explore|export)$/` plus optional query) so C12 permits the contract GETs and still refuses everything else; keep exit 0/1/2 and JSON output; keep C07 honest-overview check. |
| `tests/test_compass_webapp_static.py` | modify | Add the four activity path literals to the allowed set (`ALLOWED_S1_PATHS` extended or a second `ALLOWED_ACTIVITY_PATHS`); keep every existing forbidden-marker assertion (no `innerHTML`, no storage, no cookie, no `http(s)://`, no operator path names, no `/admin/usage`). |
| `tests/test_compass_route_registry.py` | modify | Assert 23 routes unchanged, new allowed query keys (`bucket`, `subgroup`, `limit`, plus `workspace`/`trace` if confirmed), `overview`/`activity` keep `state:"disabled"` + `contract:"activity-v1"`, state counts unchanged (19/3/1), no secret query key. |
| `tests/test_compass_a11y_contract.py` | modify | Add the a11y contract for the activity shell: tablist roles/attributes, named filter controls, source badge text, unavailable state `role="status"`, trace subview dialog/region naming, export disabled-reason text, no colour-only signal. |
| `tests/test_compass_activity_contract.py` | **new** | URL-state, filter normalization, request path/query builders, state-machine mapping (200/401/403/404/422/429/5xx), source-label mapping, trace subview open/close, export role boundary, no-fake-zero, no-secret. Static/Node-executed like `test_compass_auth_contract.py` (§7.2–§7.4). |
| `tests/test_compass_a11y_tree.py` | modify | Keep the seeded S1 app; require the new `EXPECTED_CHECKS = 20`; the harness runs signed-in against the seeded app where `/admin/activity/*` is 404 → C19 observes the honest unavailable state. |
| `artifacts/operation-compass-cwp03-2026-12-22/` | new evidence directory | **`PROPOSED — owner confirmation needed` (P-CWP03-13).** Contents per §7.9. |

**Not touched:** `src/sabiroute/**` (no C-WP-03 backend edit), `web/dashboard/**`, `scripts/phase15_a11y_tree_verify.mjs`, `config/config.yaml`, `docs/planning/APPROVALS.md`, `docs/planning/PHASE_MAP.md`, accepted specs, `S5`/Glasshouse specs, existing Compass tests other than the additive/modified files above, lockfiles, `tests/test_harness_conformance_r2b.py`.

---

## 5. DOM/ARIA, focus, route/hash and state contract

### 5.1 Activity contract client (doc 09 §10, P-CWP03-01/02)

- Base: existing `request()` helper (`compass.js:136-160`); **relative same-origin GET only**, `credentials: "same-origin"`, `Accept: application/json` (export: `text/csv`). No CSRF header on GET (S1 uses it on state-changing calls only); no `Authorization` header.
- Paths (the only new ones the client may name):
  | UI action | Method + path | Query sent |
  |---|---|---|
  | Overview cards | `GET /admin/activity/overview` | `from,to,tz,model,provider,key,member,status` (+ `workspace` if P-CWP03-10) |
  | Trends | `GET /admin/activity/trends` | above + `metric,bucket` |
  | Explore | `GET /admin/activity/explore` | above + `metric,group,subgroup,rollup,limit` |
  | Export | `GET /admin/activity/export` | same as the active tab's filters |
  The server injects the tenant; the client never sends an org id. Scope: the selected in-memory scope is sent as an allowlisted `workspace=<id>` query parameter **only if the accepted S5 spec fixes that name** (**`PROPOSED — owner confirmation needed`**, P-CWP03-10; `[BE-check]` BE-CWP03-02). Until then the client sends no scope parameter and the page states "Showing organisation scope" for org roles / "Showing workspace scope" for workspace-only roles.
- List values (metric, bucket, group, subgroup, rollup) come from the registry `activityContract` block; unknown values are dropped before the request and the control resets to its default. Server validation is authoritative (422 `validation_error` → error state naming the field; the client never retries with a different value).
- **Time range defaults** (P-CWP03-04): `from`/`to` RFC 3339 UTC (last 24 h default); `tz` = browser IANA zone if resolvable, else `UTC`; `from > to` or span > 366 days is clamped client-side to the last 24 h with a visible notice, and the server retains `MAX_USAGE_WINDOW_DAYS = 366` (`api/admin.py:87`).
- **Unavailable detection** (P-CWP03-02): signed in + `GET /admin/activity/overview` (or the active tab's path) returns **404** → `data-state="unavailable"`, copy "Activity analytics are not available yet. This page will show data once the analytics service is enabled for your organisation." A 403 `cloud_account_disabled` → the existing C-WP-02 disabled copy; `401 unauthenticated` → signed-out prompt with return hash; `403 forbidden` → forbidden panel naming the role; `422/400` → validation error; `429` → rate-limit copy; `5xx`/network → error with request id and Retry. **404 is never rendered as "no requests".**

### 5.2 Hash-query contract (P-CWP03-03/04/10/11)

- Routes stay `#/overview` and `#/activity`; Activity query shape:
  `#/activity?tab=overview|trends|explore&from=…&to=…&tz=…&model=…&provider=…&key=…&member=…&status=…&group=…&metric=…&rollup=…&bucket=…&subgroup=…&limit=…[&workspace=…][&trace=…]`.
- **One filter state across tabs.** Switching tabs preserves every other query parameter (the existing `filterParams` already keeps allowlisted keys and forces `tab`, `compass.js:69-83`); switching tabs uses hash assignment (Back returns to the previous tab); the tab's own parameters (`group`,`subgroup`,`rollup`,`bucket`,`metric`,`limit`) are kept in the URL even on a tab that ignores them, so a round trip Explore → Trends → Explore restores them.
- **Invalid/unknown params are ignored, never errors** (doc 07 §4): unknown keys dropped; unknown `tab` → `overview`; non-RFC3339 `from`/`to` dropped to default; unknown `metric|bucket|group|subgroup|rollup` dropped; `limit` clamped to the contract bounds `[1,200]` (default 50); `trace` kept only when it matches the opaque-reference pattern the S5 spec fixes (else dropped, and the row list is shown).
- **No secret in the URL**: no token, session id, email, key secret, or prompt content; `trace` is an opaque row reference supplied by the server, not a secret (**`PROPOSED — owner confirmation needed`**, P-CWP03-11; the S5 spec must define the reference and its cross-tenant 404 behaviour).
- Overview `#/overview` accepts only `from,to,tz` (and `workspace` if confirmed); a link from an Overview card to Activity writes `#/activity?tab=<active>&<same filters>`.
- "Clear all" resets every filter key and `trace` to the defaults and focuses the date-range control; the hash after "Clear all" is `#/activity?tab=<active>`.
- Registry `queryKeys` decision (P-CWP03-05): add `bucket`, `subgroup`, `limit` (doc 09 §10 names them; doc 07 §4's list omits them), plus `workspace`/`trace` only if confirmed.

### 5.3 Overview page (`#/overview`, signed in)

- `<section data-route-id="overview" data-state="loading|unavailable|ready|empty|forbidden|error">`; heading inside is the existing `h1#page-title` ("Overview").
- Filter strip: date-range preset select + custom `from`/`to`, scope label (from the C-WP-02 chip), "View activity" link to `#/activity?tab=overview&…` carrying the filters.
- Metric cards (only what the contract returns): value, label, source badge, comparison delta **only** when the contract supplies a previous-period value; otherwise no delta is shown (no client-computed delta).
- Unavailable (S5 absent): `role="status"` block with the §5.1 copy and **no number anywhere in the block** (C-WP-01/C-WP-02 invariant preserved; harness C07 logic applies).
- Empty (200 with zero rows in range): "No requests in this range" + range control (doc 07 §6); never a zero chart.
- No card is rendered for a metric the contract did not return (doc 08 §3.2: "No card without a definable data source").

### 5.4 Activity tabs (P-CWP03-06)

- Tab strip: `<div role="tablist" aria-label="Activity views">` with three `<button role="tab" id="activity-tab-<name>" aria-controls="activity-panel-<name>" aria-selected="true|false" tabindex="0|-1">` in order Overview, Trends, Explore; labels "Overview", "Trends", "Explore". One `<div role="tabpanel" id="activity-panel-<name>" aria-labelledby="activity-tab-<name>" tabindex="0">`.
- Keyboard: ArrowLeft/ArrowRight/Home/End move focus between tabs and activate on focus (automatic activation); Tab key moves into the panel. Activation writes `tab=` into the hash and keeps all filters.
- No Guardrails tab, no fourth tab, no operator tab.

### 5.5 Filter bar (shared; P-CWP03-07)

- Form-less controls (no `<form>` submit; no inline handlers): date-range presets (`24h`, `7d`, `30d`, custom), `tz` display (read-only text), `model`, `provider`, `key`, `member`, `status`. Each control has a `<label>` / `aria-label`; grouped under `<div role="group" aria-label="Filters">`.
- `member` control is rendered only for org roles (`org_owner`, `org_admin`, `org_viewer`; doc 08 §3.1 "member (org roles only)") and omitted otherwise.
- `model`/`provider` options come from the contract payload when it supplies facet lists; until then (and in the unavailable state) they are disabled text inputs with the hint "Available when analytics are enabled" — no invented catalogue, no `/v1/models` call from this slice.
- `key` and `member` value shape is **`PROPOSED — owner confirmation needed`** (P-CWP03-07): free-text opaque id input, validated client-side as a bounded token (`[A-Za-z0-9_-]{1,64}`) and let the server reject with 422 — no picker until S5 defines a facet endpoint.
- Active filters render as removable chips; "Clear all" per §5.2. Changing any control updates the hash (replace current history entry so the filter bar does not flood Back), then reloads the active tab's data; focus stays on the control that changed.

### 5.6 Results, labels and chart (P-CWP03-08)

- Tables: `<table>` with `<caption>`, `<th scope="col">`, tabular numerals; `truncated: true` from the contract renders a visible "Partial data — results truncated" badge and the limit notice.
- Trends: line/bar chart drawn as **an accessible data table plus a summary**; if a visual chart is drawn it is `role="img"` with an `aria-label` that summarises the series and a data table beneath (doc 08 §4: "charts have data tables or summaries").
- Explore: metric × one group-by (× optional subgroup) table with `rollup` column; no client-side aggregation of raw rows beyond what the contract returns.
- **Source badge** on every metric value, rendered as text (`provider-reported`, `estimated`, `local`, `unknown`, plus `cost_source` tooltip/title where supplied); `provider_reported` never appears unless the contract sends it (`cost.py:15-16` says it is defined but never written today). Missing `source` → badge text "Source not reported" (never blank, never assumed). Declared deployment source (`first_party` / `upstream_aggregator` / `local` / `byok`, C0) is shown only if the row supplies it; aggregator label only if supplied. Colour is never the only signal.
- **No fake zero:** a null/absent value renders "Unknown" or "—", never `0`; a measured zero from the contract renders `0` **with** its source badge; an empty range renders the empty state, not a zero chart.

### 5.7 Trace drill-down (read-only; P-CWP03-11)

- Each Explore/Trends row that carries a row reference gets a "View trace" button. Activating it sets `trace=<ref>` in the hash (keeping filters) and renders an in-place subview below the results: `<section role="region" aria-label="Trace detail" id="activity-trace">` with a "Back to results" button that removes `trace` from the hash and returns focus to the originating row's button.
- The subview shows only fields the contract supplies (request id, timestamp, model, provider, status, latency, tokens, cost, `cost_source`, source label, routing/decision summary). **No prompt or completion content**, no secrets, no raw headers. Read-only: no action buttons other than Back.
- Data source: **`PROPOSED — owner confirmation needed`** (P-CWP03-11; `[BE-check]` BE-CWP03-03). Doc 09 §10 lists no trace-detail path; the S5 spec must either (a) include the trace summary object in the explore row payload (preferred: no extra route) or (b) name one tenant path. Until the S5 spec fixes it, the subview renders from the row's own fields and shows "More trace detail is not available yet." for anything absent — it never calls an operator route.
- `trace` in the URL is an opaque reference; cross-tenant or unknown → neutral "Trace not found", never a leak of another tenant's existence.

### 5.8 Export control (P-CWP03-09)

- One control in the Activity filter bar (and mirrored on Overview when Overview shows rows): a `<button type="button">` labelled "Export CSV" with `aria-describedby` pointing at a hint "Exports the current filters as CSV. Export is recorded in the organisation audit log." (doc 08 §6).
- Role rule (CR-OD-X1; doc 07 §5): enabled for `org_owner`, `org_admin`, `org_viewer`; for `workspace_admin`, `workspace_member`, `workspace_viewer` the control is **rendered disabled** with the visible reason "Requires Org Owner, Org Admin or Org Viewer" (doc 08 §3.6: disabled with tooltip, not hidden). Server remains the enforcer (403 `forbidden` for workspace roles per Glasshouse blueprint `:423`); if a disabled-state bypass still receives 403, the UI shows the forbidden copy and writes nothing.
- Activation: only when the active view is `ready` or `empty` and the filters are valid. It navigates to the **relative same-origin** `GET /admin/activity/export?<same filters>` (a plain navigation so the browser sends the session cookie); no `fetch` blob, no client-side CSV building, no secret in the URL. Audit is the server's row (S5); the UI claims no audit itself.
- Unavailable (S5 absent, 404): the control stays disabled with "Available when analytics are enabled"; it never downloads an empty file.

### 5.9 States and microcopy (proposed exact strings; P-CWP03-14)

| State | `data-state` | Copy (exact) |
|---|---|---|
| Loading | `loading` | skeletons for cards/rows with `aria-busy="true"`; no numeric text |
| Unavailable (S5 absent) | `unavailable` | "Activity analytics are not available yet. This page will show data once the analytics service is enabled for your organisation." |
| Empty (200, no rows) | `empty` | "No requests in this range." + range control |
| Forbidden | `forbidden` | "You do not have permission to view this data. Ask an org owner or admin." |
| Signed out | `signed_out` | existing "Sign in to view this page." + Sign in link (`compass.js:434-443`) |
| Cloud account off | existing disabled copy | "Customer console is not enabled" (unchanged) |
| Validation error (422/400) | `error` | "Check the filters and try again." + request id when present |
| Rate limited (429) | `error` | "Too many requests. Try again later." |
| Server/network error | `error` | "Something went wrong. Retry." + request id when present + Retry button |
| Source badge | — | `provider-reported`, `estimated`, `local`, `unknown`, `Source not reported` |
| Truncated | — | "Partial data — results truncated." |
| Export disabled (workspace role) | — | "Requires Org Owner, Org Admin or Org Viewer" |
| Export unavailable | — | "Available when analytics are enabled" |
| Range clamped | `notice` | "The selected range was shortened to the last 24 hours." |

### 5.10 Focus and announcements

- Route change (hash navigation): existing behaviour — focus moves to `#main-content` (`compass.js:704-708`) and `#route-announcer` announces the route title; the announcer text adds the data state ("Activity — not available yet", "Activity — no requests in this range") in the same polite atomic region.
- Filter change: no focus steal; the changed control keeps focus; the announcer says "Filters updated".
- Tab activation by keyboard: focus stays on the selected tab; `aria-selected` flips; no page scroll jump.
- Trace subview: opening moves focus to the subview heading (`tabindex="-1"`); Back returns focus to the triggering row button. Escape also closes the subview and returns focus.
- Export: after navigation the page is the server's response (CSV download); no dialog.

### 5.11 Unchanged rules

C-WP-01/C-WP-02 invariants stay: 10 nav links, skip link `#main-content`, one `h1`, landmarks, `aria-current="page"` on the active nav item, no inline handlers, no `innerHTML`, no storage/cookie reads, no absolute URLs, no operator markers (`web/dashboard`, `admin key`, `SABIROUTE_ADMIN_KEY`), `data-cloud-account="disabled"` document default, `/portal/` base, 23 registry routes, `#/sign-in`/`#/sign-up`/`#/invitations/accept` auth shells unchanged (`tests/test_compass_*.py` as cited in §2).

---

## 6. Roles and permissions

Role slugs are the accepted six (CR-OD-R1; registry `web/compass/index.html:67-68`). The **server enforces; the UI reflects** (blueprint §10.3). Doc 07 §5 is the matrix source.

| Capability | org_owner | org_admin | org_viewer | workspace_admin | workspace_member | workspace_viewer | Enforcement |
|---|---|---|---|---|---|---|---|
| View Overview (`#/overview`) | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | S5 `ws member read` (doc 09 §10) |
| View Activity tabs (`#/activity?tab=…`) | ✓ | ✓ | ✓ | ✓ (ws) | ✓ (ws) | ✓ (ws) | S5 `ws member read` |
| `member` filter control | ✓ | ✓ | ✓ | — | — | — | UI hides; server ignores/forbids per S5 spec |
| `key` filter control | ✓ | ✓ | ✓ | ✓ | own only (per S5) | ✓ | server-side role filter |
| Trace drill-down (read-only) | ✓ | ✓ | ✓ | ✓ (ws) | own only | ✓ (ws metadata) | server-side 404 cross-tenant |
| Export CSV control enabled | ✓ | ✓ | ✓ | ✗ disabled + reason | ✗ disabled + reason | ✗ disabled + reason | S5 `/admin/activity/export`: 200 for org roles, 403 `forbidden` for workspace roles, audited (CR-OD-X1; Glasshouse blueprint `:421-423`) |
| Operator routes | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ | not touched; customer app names none |

- The UI never decides what data is visible from the client role alone; the server filters rows, and a 403 from any path is rendered as the `forbidden` state (never a blank page, doc 07 §6).
- A workspace-only member (no org role) gets `scope` = their workspace from C-WP-02's scope model; if the scope parameter is not accepted (P-CWP03-10) the page states the fixed scope and the server applies its default for that role.
- Export is the only privileged control in this slice; it never appears as an enabled control for a workspace role and is never hidden silently.

---

## 7. Tests and acceptance evidence

### 7.1 Static tests (`tests/test_compass_webapp_static.py`, modified)

- Existing 7 tests stay green; `ALLOWED_S1_PATHS` (or a second allowlist) gains exactly the four activity path literals; any other `/admin/…` literal fails.
- Add: no `/admin/usage`, `/admin/usage/daily`, `/admin/requests`, `/admin/metrics`, `/admin/costs`; no `innerHTML`, `document.cookie`, `localStorage`, `sessionStorage`, `http(s)://`, `Authorization`; no external `location.href`; no `<form` or `on*=` handlers; no `value=` in HTML.

### 7.2 URL-state tests (`tests/test_compass_activity_contract.py`, new — Node-executed against `Compass` helpers, same pattern as `test_compass_auth_contract.py:110-155`)

- `tab` preserved across tabs; filters survive `overview → trends → explore → overview`; `#/activity?tab=trends&from=…&to=…&model=…` round-trips exactly; unknown keys dropped; unknown `tab` → `overview`; bad `from`/`to` → defaults; range > 366 days clamped; `limit` clamped to `[1,200]`; `trace` dropped when malformed; "Clear all" yields `#/activity?tab=<active>`; no secret-shaped key accepted.
- Request builders: every path is one of the four relative paths; query keys are only the allowlisted per-tab set; no org id is sent by the client; `member` is never sent for a workspace role (client omits).

### 7.3 Source-label and no-fake-zero tests (same new file)

- Mapping table: `provider_reported` → "provider-reported"; `estimated`, `local`, `unknown` → their badges; absent → "Source not reported"; `cost_source` values from `cost.py:33-45` render as supplied; an unrecognised value renders as "Source not reported" (never relabelled).
- Null value renders "Unknown"/"—" and never `0`; measured zero renders `0` only with a badge; an empty payload renders the empty state with no numeric text; an unavailable payload renders the unavailable state with no numeric text; a truncated payload shows the partial badge.

### 7.4 Role / CSV boundary tests (same new file)

- Export control: enabled for each of the three org roles; disabled with the exact reason text for each of the three workspace roles; never rendered enabled when the view is `unavailable`; export URL = `/admin/activity/export?<active filters>`, relative, same-origin, no client CSV assembly, no `fetch` blob path; a 403 response renders the forbidden state and no download.
- Trace subview: opens with `trace=<ref>` and keeps filters; Back removes `trace` and preserves every other key; Escape closes; no prompt/completion fields in the rendered field list; unknown trace → "Trace not found".
- State machine: 200 → ready/empty by row count; 401 → signed-out prompt with return hash; 403 `forbidden`/`cloud_account_disabled` → copies; 404 → unavailable; 422/400 → validation error; 429 → rate-limit copy; 500/network → error + request id + Retry.
- `member` control absent for workspace roles; present for org roles.

### 7.5 Route-registry and a11y-contract tests (modified)

- `tests/test_compass_route_registry.py`: 23 routes; states 19/3/1 unchanged; `overview`/`activity` keep `state:"disabled"`, gain `contract:"activity-v1"`; `queryKeys` includes `bucket`, `subgroup`, `limit` (and `workspace`/`trace` if confirmed) and never `token`; normalization cases extended for the new keys.
- `tests/test_compass_a11y_contract.py`: tablist/tab/tabpanel ids and ARIA wiring; three tabs exactly; labelled filter controls; source badge is text; unavailable `role="status"`; trace region named and focus target; export disabled reason tied via `aria-describedby`; focus-visible and reduced-motion CSS preserved; charts have a data table/summary.

### 7.6 Live accessibility-tree test (`tests/test_compass_a11y_tree.py` + `scripts/compass_a11y_tree_verify.mjs`, modified)

- Seeded app unchanged (S1 tenant routers, `cloud_account.enabled=True`, owner sign-in); `/admin/activity/*` returns 404 in that app, so the harness observes the honest unavailable state. **`EXPECTED_CHECKS = 20`** (**`PROPOSED — owner confirmation needed`**, P-CWP03-12):
  - **C17** — signed in, `#/activity?tab=overview`: tablist exposes exactly three tabs named Overview/Trends/Explore, the active tab has `aria-selected="true"`, ArrowRight moves to Trends, updates `tab=trends` in the hash while keeping seeded `from=`/`model=` filters, and `aria-controls` resolves to the visible panel.
  - **C18** — invalid `tab=bogus`, unknown key `bogus=1`, and bad `from=` are ignored: the page lands on `tab=overview`, the hash keeps only allowlisted keys, and the route-view is not an error state.
  - **C19** — signed-in Overview and Activity render the honest `data-state="unavailable"` (`role="status"`) with the exact copy, **no numeric metric value** in the view (no fake zero), and the export control is disabled with its named reason (unavailable → "Available when analytics are enabled"); C12 still passes with only the allowed `/admin` path shapes requested.
  - **C20** — `#/activity` re-audit: all visible interactive controls have accessible names; no broken IDREFs, duplicate ids, or focusable `aria-hidden` content; one `h1`; announcer reflects the route title.
- `ALLOWED_ADMIN` gains the four activity regexes; everything else remains refused.
- Run command: `node scripts/compass_a11y_tree_verify.mjs --url http://127.0.0.1:<port>/portal/ --out <json>` with `COMPASS_A11Y_LOGIN_EMAIL`/`COMPASS_A11Y_LOGIN_PASSWORD` set by the pytest fixture.

### 7.7 Flag-off and secret checks

- With `cloud_account.enabled=False` (default): `/portal/` still serves the shell; signed-out prompt on `#/overview`; no `/admin/activity/*` request is made while signed out; the document default `data-cloud-account="disabled"` holds; no flag flipped.
- No admin key, session cookie value, secret, or `Authorization` in DOM, URL, logs, or evidence; `no_secret_scan.txt` over `web/compass/**`, the harness, and the evidence directory; `pre_post_hashes.json` proves `web/dashboard/**`, `src/sabiroute/**`, `config/config.yaml`, `APPROVALS.md`, `PHASE_MAP.md`, and accepted specs unchanged.

### 7.8 Not proven by these tests (goes in `not_proven.md`)

- No live analytics/export is exercised: S5 is not built, so every C-WP-03 live check proves the **unavailable** path plus static/unit contracts, not a 200 render or an audit row. A live-data render test and an export-audit assertion belong to the S5 build and its follow-up evidence.
- No automated pass is a human screen-reader pass; no visual-regression diff beyond screenshots; no PostgreSQL-specific behaviour is claimed by C-WP-03; no tenant-isolation test is claimed on the client side (server-owned, S5).

### 7.9 Commands and evidence pack

From repo root, after acceptance only:

```bash
./.venv/bin/python -m pytest -q tests/test_compass_webapp_static.py tests/test_compass_route_registry.py tests/test_compass_a11y_contract.py tests/test_compass_auth_contract.py tests/test_compass_activity_contract.py
./.venv/bin/python -m pytest -q tests/test_compass_a11y_tree.py
./.venv/bin/python -m pytest -q tests/test_compass_portal_mount.py
node --check web/compass/compass.js
node --check scripts/compass_a11y_tree_verify.mjs
./.venv/bin/ruff check .
./.venv/bin/mypy src
./.venv/bin/python -m pytest -q -p no:cacheprovider --ignore=tests/test_harness_conformance_r2b.py
```

Evidence path **`PROPOSED — owner confirmation needed` (P-CWP03-13)**: `artifacts/operation-compass-cwp03-2026-12-22/` containing `COMPLETED_LEDGER.md`, `static_tests.log`, `route_registry_tests.log`, `a11y_contract.log`, `activity_contract.log`, `a11y_tree_test.log`, `a11y-tree.json`, `full_suite_excl_pindrift.log`, `ruff.txt`, `mypy.txt`, `node-check.txt`, `no_secret_scan.txt`, `pre_post_hashes.json`, `shots/` (Overview, Activity Overview/Trends/Explore tabs + unavailable state, trace subview unavailable, export-disabled; dark/light × 1440/390), `rollback.txt`, `not_proven.md`.

---

## 8. Out of scope (restated)

- Any `src/sabiroute/**` change, backend route, schema, migration, flag flip, or S5 implementation; S5 contract changes beyond the `[BE-check]` items recorded here.
- Operator `/admin/usage*`, `/admin/requests*`, `/admin/metrics`, `/admin/costs` consumption; any operator-console or Lantern change; `/admin/dashboard` reuse.
- Guardrails tab (S7), operator Routing/Health/Latency/Tokens pages, full `/traces` workspace, budgets/refusal context (S3), plans/quotas (S9), BYOK (S15).
- Fake data, seeded metrics, fabricated zeros, estimated shown as reported, client-side CSV, client-side audit claims, content/prompt fields in rows/traces/exports.
- Other Compass slices (Keys, Budgets, Wallet, Members, Notifications, Privacy, Audit, Settings) and any change to the 23 registry routes or the auth shells.
- Edits to `APPROVALS.md`, `PHASE_MAP.md`, accepted specs, `web/dashboard/**`, Glasshouse files, or existing tests outside §4; branch/commit/merge/rebase/push; secrets.

---

## 9. Rollback

- Customer UI and tests: revert only the C-WP-03 edits in §4; C-WP-01/C-WP-02 assets and auth remain as accepted.
- Harness: restore `EXPECTED_CHECKS = 16` and the 9-regex `ALLOWED_ADMIN`; the C-WP-02 16/16 run still holds (`artifacts/operation-compass-cwp02-2026-12-22/a11y-tree.json`).
- No backend, schema, migration, config, or flag was changed; nothing to roll back there. `/portal/` mount and `cloud_account.enabled=False` default are unchanged.
- Evidence: keep `artifacts/operation-compass-cwp03-2026-12-22/` with `rollback.txt`; owner records status in `APPROVALS.md` and `PHASE_MAP.md` (owner act, not this draft).
- Client state is in-memory + hash query only; rolling back loses nothing persistent.

---

## 10. Open `[BE-check]` items (implementation- and S5-time verification) and owner decisions

### 10.1 Open `[BE-check]` items

| ID | Item | Who verifies | Note |
|---|---|---|---|
| BE-CWP03-01 | S5 `/admin/activity/overview|trends|explore|export` exist behind `cloud_account.enabled`, return the doc 09 §10 shapes (`source`, `truncated`, `items`/rows), and 404 when absent | S5 build + C-WP-03 follow-up | the C-WP-03 UI assumes 404 = unavailable (P-CWP03-02) |
| BE-CWP03-02 | Scope parameter name (`workspace` vs other) and whether S5 accepts it for org roles; default scope for workspace-only members | S5 spec acceptance | P-CWP03-10; client sends no scope param until fixed |
| BE-CWP03-03 | Trace drill-down data source: trace summary in the explore row payload, or a named tenant trace path; the opaque row reference format; cross-tenant 404 | S5 spec acceptance | P-CWP03-11; doc 09 §10 names no trace path |
| BE-CWP03-04 | `group`/`subgroup`/`rollup` allowlists and `limit` bounds; facet lists for model/provider (if any) | S5 spec acceptance | client options come from the registry block only |
| BE-CWP03-05 | Export response headers (`Content-Disposition: attachment`), audit row per export, 403 for workspace roles, CSV contains no secrets/content | S5 build + follow-up test | CR-OD-X1; UI links to the path only |
| BE-CWP03-06 | `source` values actually emitted per metric (`provider_reported` is defined but never written today, `cost.py:15-16`) and `cost_source` passthrough | S5 build | UI maps whatever the contract sends; never assumes `provider_reported` |
| BE-CWP03-07 | C0 declared source labels (`source_type`, `aggregator`) present in activity rows or omitted | S5 build | informational; UI shows only if supplied |
| BE-CWP03-08 | Seeded S1 test app `/admin/activity/*` returns 404 → harness C19 proves the unavailable path (no fake 200 stub in `web/compass/`) | C-WP-03 build | no test stub added to `src/` |

### 10.2 Owner decisions still required (summary; all **`PROPOSED — owner confirmation needed`**)

P-CWP03-01 scope fence (§3); P-CWP03-02 wire to the doc 09 §10 contract now, 404 → honest unavailable, live when S5 lands, no fake data; P-CWP03-03 hash-query shape and defaults; P-CWP03-04 range defaults/clamp; P-CWP03-05 registry `queryKeys` additions (`bucket`, `subgroup`, `limit`; `workspace`/`trace` if confirmed); P-CWP03-06 three-tab tablist pattern and labels; P-CWP03-07 filter controls, `member` org-only, `key`/`member` text shape; P-CWP03-08 source badges and no-fake-zero rules; P-CWP03-09 export control role rule (enabled org roles, disabled+reason workspace roles, plain same-origin GET); P-CWP03-10 scope parameter; P-CWP03-11 trace subview and reference; P-CWP03-12 `EXPECTED_CHECKS = 20` (C17–C20); P-CWP03-13 evidence path `artifacts/operation-compass-cwp03-2026-12-22/`; P-CWP03-14 exact microcopy table; **Phase 81** at acceptance.

---

## 11. Owner gate (checkboxes)

- [x] Owner accepts `docs/planning/C_WP03_OVERVIEW_ACTIVITY_SCOPE_SPEC.md` in `docs/planning/APPROVALS.md` and assigns the phase number at acceptance (AR-OD-A9): **Phase 81** `PROPOSED — owner confirmation needed` (2026-12-22).
- [x] Owner confirms **P-CWP03-01**: scope fence — customer Overview and Activity shell only, no backend/operator/guardrails/routing/health pages, no fake data.
- [x] Owner confirms **P-CWP03-02**: the client is wired to the doc 09 §10 contract now; 404 while S5 is absent renders the honest unavailable state and the same code goes live when S5 lands.
- [x] Owner confirms **P-CWP03-03**: hash-query shape, shared filter state across tabs, invalid/unknown params ignored, Back returns to the previous tab.
- [x] Owner confirms **P-CWP03-04**: default range last 24 h, `tz` browser/UTC, client-side clamp to 366 days with notice.
- [x] Owner confirms **P-CWP03-05**: registry `queryKeys` adds `bucket`, `subgroup`, `limit` (and `workspace`/`trace` if P-CWP03-10/11 confirmed).
- [x] Owner confirms **P-CWP03-06**: three-tab `tablist` (Overview, Trends, Explore), automatic activation, no Guardrails tab.
- [x] Owner confirms **P-CWP03-07**: filter controls; `member` for org roles only; `key`/`member` opaque text inputs until S5 defines facets.
- [x] Owner confirms **P-CWP03-08**: source badges (`provider-reported`, `estimated`, `local`, `unknown`, `Source not reported`), no fake zero, truncated badge.
- [x] Owner confirms **P-CWP03-09**: export control enabled for org roles (CR-OD-X1), disabled with named reason for workspace roles, plain same-origin GET to `/admin/activity/export`.
- [x] Owner confirms **P-CWP03-10**: scope parameter `workspace=<id>` (or the S5-accepted equivalent); default until S5 fixes it.
- [x] Owner confirms **P-CWP03-11**: read-only trace subview addressed by `trace=<opaque ref>`; data from the S5 explore row or the S5-named path; no operator route; no content fields.
- [x] Owner confirms **P-CWP03-12**: a11y harness `EXPECTED_CHECKS = 20`, checks C17–C20, `ALLOWED_ADMIN` gains the four activity regexes.
- [x] Owner confirms **P-CWP03-13**: evidence path `artifacts/operation-compass-cwp03-2026-12-22/`.
- [x] Owner confirms **P-CWP03-14**: exact microcopy table in §5.9.
- [x] Owner records S5/WP-07 as not yet accepted/built and confirms `cloud_account.enabled`, `console.writes_enabled`, `source_typing.enabled` remain default-off.
- [x] Builder confirms: no edits to `APPROVALS.md`/`PHASE_MAP.md`/accepted specs/existing tests outside §4; no branch/commit/merge/rebase/push; no secrets; all unflagged protections remain. (To be confirmed at completion — see COMPLETED ledger.)

---

## 12. Traceability

- Blueprint: `docs/planning/OPERATION_COMPASS_ENGINEERING_BLUEPRINT.md:15-54` (snapshot, flags), `:73-87` (locked invariants), `:93-128` (operation boundaries, S5 row `:114`, S7 deferral `:119`), `:131-153` (§4.1 page map: Overview `:138`, Activity `:139`), `:154-162` (§4.2 role visibility), `:176-190` (§4.3 shared UX/a11y, §4.4 auth/backend boundary), `:217-226` (C-WP-03 contract), `:369`/`:373` (source authority), `:380-464` (§8 verification/ledger, §9 errata rows 8, 10, 15), `:466-505` (§10 execution protocol).
- Product synthesis: `docs/research/dashboard-synthesis-2026-12-21/SABIROUTE_PRODUCT_SYNTHESIS.md:52` (tenancy pages separate; shared components, not reused pages).
- Doc 04: `04_SABIROUTE_ACCOUNT_AND_DASHBOARD_PRODUCT_SPEC.md:169-174` (FR-E1–FR-E5), `:231-250` (acceptance, traceability FR-E).
- Doc 07: `07_SABIROUTE_DASHBOARD_INFORMATION_ARCHITECTURE.md:9-17` (principles), `:18-84` (§2 nav, §3 page inventory), `:88-96` (§4 URL/filter state), `:97-120` (§5 role matrix), `:121-133` (§6 states), `:134-145` (§7 operator compatibility).
- Doc 08: `08_SABIROUTE_DASHBOARD_UX_SPEC.md:9-17` (principles), `:56-67` (J7 spend spike), `:68-100` (§3 components: filter bar, metric cards, role-gated control, empty/error/loading), `:101-111` (§4 accessibility), `:112-131` (§5–6 microcopy, security UX), `:132-139` (§7 disabled states).
- Doc 09: `09_SABIROUTE_ACCOUNT_AND_GOVERNANCE_API_SPEC.md:9-58` (conventions, error taxonomy), `:156-168` (§10 activity endpoints), `:171-179` (§11 authz matrix), `:181-186` (§12 operator routes unchanged), `:188-196` (§13–14).
- Decision register: `CONSOLIDATED_OWNER_DECISION_REGISTER.md:146` (CR-OD-X1 export policy), `:34`/`:39` (X1/U1 answered as written).
- Glasshouse S5: `OPERATION_GLASSHOUSE_ENGINEERING_BLUEPRINT.md:140` (`/admin/activity/*` `[MISSING]`), `:416-429` (§4.8 WP-07/S5), `:233`; readiness matrix `SABIROUTE_IMPLEMENTATION_READINESS_MATRIX.md:108-117`, `:19`.
- Accepted specs and records: `APPROVALS.md:1308-1321` (C0), `:1344-1363` (S1), `:1369-1396` (C-WP-01 Phase 78), `:1398-1422` (S2 Phase 80), `:1426-1448` (C-WP-02 Phase 79), `:1450+` (Wave 3); `C_WP01_CUSTOMER_WEBAPP_FOUNDATION_SCOPE_SPEC.md`; `C_WP02_AUTH_ACCESS_PORTAL_SCOPE_SPEC.md`; `S1_SESSIONS_AUTH_SCOPE_SPEC.md:94-122`; `S2_TENANT_KEYS_SCOPE_SPEC.md`; `C0_SOURCE_TYPING_SCOPE_SPEC.md:30-45`; S1 ledger `artifacts/operation-glasshouse-wp02-s1-2026-12-22/COMPLETED_LEDGER.md`; S2 ledger `artifacts/operation-glasshouse-wp03-s2-2026-12-22/COMPLETED_LEDGER.md:6`.
- Current tree: `web/compass/index.html:20-26`, `:31-41`, `:58-90`; `web/compass/compass.js:5-11`, `:54-98`, `:136-160`, `:401-407`, `:434-443`, `:670-708`, `:727-760`; `web/compass/compass.css`; `scripts/compass_a11y_tree_verify.mjs:433-442`, `:488-511`, `:647`; `tests/test_compass_webapp_static.py:21-32`, `:65`; `tests/test_compass_route_registry.py:106-155`, `:201-205`; `tests/test_compass_auth_contract.py:124-155`; `tests/test_compass_a11y_tree.py:53-83`.
- Backend anchors (read only, not edited): `src/sabiroute/api/admin.py:87`, `:834-927` (operator usage, `MAX_USAGE_WINDOW_DAYS = 366`); `src/sabiroute/cost.py:15-45`; `src/sabiroute/security/store.py:109-112`; `src/sabiroute/routing/router.py:326-339`; `src/sabiroute/config/models.py:681-700`, `:1010-1019`; `src/sabiroute/api/portal.py:22-40`; `src/sabiroute/main.py:581`.

---

**End of draft. This file is a draft scope spec only: no implementation, code, config, test, `APPROVALS.md`, or `PHASE_MAP.md` edit, and no branch/commit/merge/rebase/push was performed by its author.**
