# C-WP-05 — Budgets (customer workspace budgets) scope spec (Accepted)

**Name disambiguation:** this is **Operation Compass `C-WP-05`**, a customer-webapp slice under `web/compass/`. It is not Operation Glasshouse `WP-04/S3` (the workspace-budget backend whose accepted routes this draft consumes), not Operation Glasshouse `WP-05/S4a` (wallet/ledger/checkout), not Operation Lantern `L-WP-*`, not a Glasshouse backend slice, not a TBR-14 wave, and not the operator console's views. Compass owns `C-WP-01`–`C-WP-10`; Glasshouse owns backend `G-WP-*`; Lantern owns the operator console `L-WP-*` (`docs/planning/OPERATION_COMPASS_ENGINEERING_BLUEPRINT.md:9`, `:93-128`, `:193-245`).

**Status:** **Accepted (2026-12-22, owner) — Phase 86** (drafted 2026-12-23; accepted in `docs/planning/APPROVALS.md` as Phase 86 under AR-OD-A9 with P-CWP05-01…P-CWP05-21 confirmed as proposed).
**Date:** 2026-12-23 · **Owner:** SabiRoute owner
**Base:** `main @ d69e799` (only base branch, CR-OD-G2); working branch `feat/operation-compass-c0-source-typing` @ `e3c0730`, with uncommitted C0/S0/S1/S2/S3, C-WP-01..C-WP-04, Lantern Waves 1–4 and other owner work preserved. No branch, commit, merge, rebase, or push by this draft. Line numbers are at that working tree (2026-12-23) and must be re-read before editing.
**Proposed phase (owner assignment at acceptance, AR-OD-A9):** **Phase 85 `PROPOSED — owner confirmation needed`**. `docs/planning/APPROVALS.md` records Phase 78 (C-WP-01, `:1369`), 79 (C-WP-02, `:1426`), 80 (S2/WP-03, `:1398`), 81 (C-WP-03, `:1499`), 82 (S3/WP-04, `:1523`), 83 (C-WP-04, `:1549`), 84 (S4a/WP-05, `:1575`). A grep of `APPROVALS.md` and `PHASE_MAP.md` on 2026-12-23 found no Phase 85. This draft claims no phase.
**Depends on:** accepted C-WP-01 (Phase 78), C-WP-02 (Phase 79); accepted and built Glasshouse S0 (Phase 58, `APPROVALS.md:1326`), S1 (`APPROVALS.md:1344`), S2 (Phase 80, `APPROVALS.md:1398`) and **S3/WP-04 (Phase 82, `APPROVALS.md:1523`; builder ledger `artifacts/operation-glasshouse-wp04-s3-2026-12-23/COMPLETED_LEDGER.md:3`, status DONE_WITH_CONCERNS per its closure pass)**. S4a is **not** needed: C-WP-05 shows no wallet balance or ledger.
**Decisions applied:** CR-OD-G1/G2, AR-OD-A9, **CR-OD-C1** (intervals + non-decreasing limits), **CR-OD-C2** (Org Owner/Admin edit only), **CR-OD-C3** (BYOK: N/A, exclude), **CR-OD-C4** (403 names the broadest exceeded interval), **CR-OD-P1 = AR-OD-A7** (BYOK out of v1), CR-OD-R1 (six role slugs), CR-OD-U1 (no console-write expansion), AR-OD-A2/I-04 (integer micro-USD), I-03 (flags default-off), `SABIROUTE_PRODUCT_SYNTHESIS.md:52` (customer pages separate from the operator console).
**Effort — estimate, not a measurement:** 2–4 ideal days including the new tests, the edit/remove dialogs and live-browser work.

---

## 0. Open choices — all `PROPOSED — owner confirmation needed`

| Id | Open choice | Proposed default | Section |
|---|---|---|---|
| P-CWP05-01 | **Scope fence** | Customer Budgets page only: per-workspace budget list with accessible progress bars, reset time, exceeded flag, add/edit/remove for org_owner/org_admin, read-only for all other roles, honest empty/disabled/403/404/401/error states. No backend, operator, S4+ or other Compass slice work. | §3 |
| P-CWP05-02 | **Routes used** | Only **two** of the four accepted S3 tenant routes: `GET /admin/workspaces/{ws_id}/budgets` and `PUT /admin/workspaces/{ws_id}/budgets`. No `PATCH …/settings` (BYOK inert, P-CWP05-10), no `GET …/budgets/activity` (P-CWP05-11), no operator `/admin/api-keys/*`, `/admin/usage*`, `/v1/*`. No backend change. | §5.1 |
| P-CWP05-03 | **Page route and query state** | `#/budgets` with optional `workspace=<ws_id>`; the `workspace` query key already exists in the registry (`web/compass/index.html:69`), so `queryKeys` is unchanged. Canonical hash drops other keys and default workspace. Malformed workspace id (not `^[A-Za-z0-9_-]{1,64}$`) is dropped; syntactically valid unknown/foreign id is sent and the server 404 renders the neutral not-found state. | §5.2 |
| P-CWP05-04 | **Which workspace** | The page shows one workspace at a time. Default = the shell scope when it is `workspace:<id>`; else the workspace with `is_default` in `state.workspaces`; else the first visible workspace. A labelled `<select id="budgets-workspace">` lists only workspaces visible from `loadScopes` (`state.workspaces`, `compass.js:732`; workspace-scoped callers see their granted workspaces only, `compass.js:557-577`). Changing it updates `?workspace=<id>`. | §5.3 |
| P-CWP05-05 | **Money display** | Integer micro-USD from the server only; no floating-point arithmetic. A shared `formatMicroUsd(int)` uses string/integer math: `$` + thousands separators + 2 decimals when the value is a whole number of cents, up to 6 decimals with trailing zeros trimmed otherwise (e.g. `5000000` -> `$5.00`, `1250000` -> `$1.25`, `1` -> `$0.000001`). Rounding never occurs on display; the server value is shown exactly. | §5.4 |
| P-CWP05-06 | **Budget row / progress bar** | One row per configured interval in server order (longest first: `lifetime`, `monthly`, `weekly`, `daily`, `tenant_budgets.py:43`, `:71`): interval label, limit, spent, reset time, accessible progress bar: an element with `role="progressbar"` (`aria-valuemin="0"`, `aria-valuemax="<limit_micro_usd>"`, `aria-valuenow="<min(spent, limit)>"`, `aria-valuetext="<spent> of <limit>"`), a visible percentage label (`>=100%` when exceeded), and an "Exceeded" chip with text + symbol (never colour alone). Exceeded uses the server's `exceeded` boolean, never a client-only guess. | §5.4 |
| P-CWP05-07 | **Reset time** | `period_end` rendered in the viewer's timezone as `<time datetime="<UTC ISO>">` with the UTC value in `title`; `period_end: null` (the `lifetime` interval) renders "No reset". `period_start` is **not** shown: for `lifetime` the built server returns the epoch (`1970-01-01T00:00:00+00:00`, `workspace_budgets.py:129-149`), which would mislead. | §5.4 |
| P-CWP05-08 | **Edit model (add/edit)** | One full-set form (`#budget-edit-dialog`, `role="dialog" aria-modal="true"`): four optional USD amount inputs for Daily, Weekly, Monthly, Lifetime (empty = not configured = unlimited at that interval; prefilled from the current set). On Save the client checks the ordering rule (`lifetime >= monthly >= weekly >= daily` among configured intervals, equal allowed, each > 0) live and shows an inline explanation; Save is disabled while invalid. The request is a full-set `PUT {budgets:[{interval, limit_micro_usd}, ...]}` with only configured intervals, converted from decimal USD text to integer micro-USD by exact string scaling (no floats). The server 422 message is shown verbatim. A successful PUT re-reads `GET …/budgets` (server truth). | §5.5 |
| P-CWP05-09 | **Remove model** | There is no DELETE route (S3 PUT is a declarative full-set replace). Each row has a "Remove" button (org_owner/org_admin only) that opens a confirmation dialog (`#budget-remove-dialog`) naming the interval and limit; confirm sends `PUT` with the remaining set (an empty list when the last interval is removed). Cancel closes and returns focus. No typed-name confirmation (doc 08 principle 4 asks for confirmation, not typing, for delete budget). | §5.6 |
| P-CWP05-10 | **`include_byok_spend`** | Shown read-only as one line: "Include BYOK spend: Off" (or the server's boolean) plus the static note "BYOK credentials are not available in this version; this setting has no effect." **No `PATCH …/settings` call.** Alternative (owner): render an editable checkbox calling `PATCH …/settings`; rejected by default because the value is inert in v1 (`S3_WORKSPACE_BUDGETS_SCOPE_SPEC.md:178-180`) and BYOK is out (CR-OD-P1). | §5.3 |
| P-CWP05-11 | **Refusal activity route** | `GET …/budgets/activity` is **not** called. The page shows the static refusal explanation (§5.7) and no per-refusal list; the built route returns only `{at, request_id, key_id}` (`tenant_budgets.py:209-217`) and guardrails/refusal analytics stay deferred (S7) or in C-WP-03/S5. | §3.2 |
| P-CWP05-12 | **Role gating** | View: all six roles (`WORKSPACE_READ`, `tenant_authorize.py:26`, `:95`, `:111`, `:122`). Edit/remove: **org_owner, org_admin only** (`ORG_EDIT`, `tenant_authorize.py:20`, `:50`; S3 P-S3-14). Any other role sees Edit/Remove/Add disabled with the visible reason "Requires Org Owner or Org Admin" (doc 08 §3.6 `:90-92`); the server remains the enforcer (403 -> forbidden copy). | §6 |
| P-CWP05-13 | **Exact microcopy** | Table in §5.7. | §5.7 |
| P-CWP05-14 | **Registry metadata** | Add a `budgetsContract` block to the registry (`web/compass/index.html:67-107`) with `intervals: ["daily","weekly","monthly","lifetime"]`, `intervalOrder: ["lifetime","monthly","weekly","daily"]`, `workspaceIdPattern: "^[A-Za-z0-9_-]{1,64}$"`, `editRoles: ["org_owner","org_admin"]`, `microUsdScale: 1000000`, `contract: "budgets-v1"`; add `"contract":"budgets-v1"` to the `budgets` route row (`index.html:108`; `state` stays `"disabled"`, roles unchanged, 23 routes and state counts 19/3/1 unchanged). | §4 |
| P-CWP05-15 | **A11y harness** | `EXPECTED_CHECKS` 24 -> **28** (`scripts/compass_a11y_tree_verify.mjs:1053`), adding C25–C28 (§7.5). `ALLOWED_ADMIN` (`:520-540`) gains exactly `GET|PUT /admin/workspaces/{id}/budgets`; **no** regex for `PATCH …/settings` or `GET …/budgets/activity`. No new secret markers. | §7.5 |
| P-CWP05-16 | **Tests** | Static, route-registry, new Node VM contract `tests/test_compass_budgets_contract.py`, a11y-contract additions, live harness, no-secret scan (§7). The test-double change in `tests/conftest.py` (P-CWP05-19) is included. | §7 |
| P-CWP05-17 | **Evidence path** | `artifacts/operation-compass-cwp05-2026-12-23/` with the files listed in §7.8 and 16 screenshots. | §7.8 |
| P-CWP05-18 | **Rollback** | Revert only the C-WP-05 edits in §4; C-WP-01..04 remain as accepted; harness returns to `EXPECTED_CHECKS = 24`, C25–C28 and the budgets screenshots removed; `budgetsContract` and `budgets-v1` removed. No backend/schema/config/flag changed. | §9 |
| P-CWP05-19 | **Test-double extension** | `InMemoryApiKeyStore` (`tests/conftest.py:91-380`) has no workspace-budget methods, while `_budget_store` (`tenant_budgets.py:46-50`) calls `state.key_store.get_workspace_budgets/set_workspace_budgets/get_workspace_settings/get_workspace_budget_spend`, which exist only on the SQL store (`security/store.py:2288-2380`, `:2457-2473`). Add those four methods to the test double (test-only) mirroring the SQL store's shapes; alternative: seed the live-harness app with `SqlApiKeyStore` on its SQLite engine (heavier, changes C-WP-04 harness behaviour). | §7.5 |
| P-CWP05-20 | **Phase number** | None claimed; owner assigns at acceptance (AR-OD-A9). **Phase 85** is the next unused number (78–84 recorded). | Header |
| P-CWP05-21 | **Flags** | No new flag, no flag flip. `cloud_account.enabled` stays `false` by default (`config/models.py:1011-1019`); the live test app sets it `true` only inside the pytest fixture (`tests/test_compass_a11y_tree.py:69`). | §7.6 |

---

## 1. Goal

Make the customer **Budgets** page (`#/budgets`) live under `web/compass/` against the **accepted S3 tenant workspace-budget routes** only (`GET` and `PUT /admin/workspaces/{ws_id}/budgets`, `src/sabiroute/api/tenant_budgets.py:95-146`), with:

- a workspace selector over the workspaces the caller can see, one workspace shown at a time;
- one **budget row per configured interval** (`daily`, `weekly`, `monthly`, `lifetime`), each with limit, current-period spend, an accessible progress bar, the reset time and the server's `exceeded` flag, with exceeded shown as text + symbol, never colour alone (doc 08 §3.3 `:78-83`);
- **add/edit** through one full-set form with live interval-ordering validation (`lifetime >= monthly >= weekly >= daily`; doc 08 J4 `:38-42`, CR-OD-C1) and **remove** through a confirmation dialog that re-sends the remaining set (S3 has no DELETE route);
- **edit/remove only for Org Owner and Org Admin**; every other role reads the page with those controls disabled and the required role named (CR-OD-C2; doc 07 §5 `:105-106`; doc 08 §3.6 `:90-92`);
- the static refusal explanation naming the workspace layer and the interval, matching the S3 403 `budget_exceeded` copy (doc 08 §5 `:111-115`; doc 09 §2, §6 `:106-115`);
- honest loading / empty / forbidden / not-found / error / disabled / signed-out states, with no fabricated zeros and no display of the lifetime epoch start;
- **no backend change**: no new or changed route, schema, migration, capability, error type or flag; no `PATCH …/settings`, no `GET …/budgets/activity`, no operator route, no `/v1/*`, no wallet/S4a route.

Done means: J4 works end to end from the customer console against the real S3 routes; the interval ordering is explained inline before submit and the server remains the enforcer; a non-org-admin role cannot edit or remove; an unknown or cross-tenant workspace id renders the same neutral not-found state; the page never shows a number the server did not send; the tests in §7 pass; and the owner has accepted this spec before any build began.

---

## 2. Verified starting point (current tree, 2026-12-23)

Labels: **VERIFIED BY INSPECTION** (read at the cited path), **STATIC-ANALYSIS**, **RUNTIME**, **INFERRED**, **UNVERIFIED**.

| Fact | Evidence and label |
|---|---|
| Git state | Branch `feat/operation-compass-c0-source-typing`, HEAD `e3c0730`, base `main @ d69e799`; dirty tree carries concurrent C0/S0/S1/S2/S3/S4a, Lantern and Compass C-WP-01..04 work. VERIFIED BY INSPECTION. |
| Compass assets | `web/compass/index.html` (132 lines), `compass.js` (3,049 lines), `compass.css` (539 lines), `design-system.html`. VERIFIED BY INSPECTION (`wc -l`). |
| Budgets route today | Registry row `{"id":"budgets","hash":"#/budgets","title":"Budgets","slice":"C-WP-05","state":"disabled","roles":[all six]}` (`web/compass/index.html:108`); nav link `data-route="budgets" href="#/budgets"` (`:34`); `queryKeys` already contains `workspace` (`:69`); C-WP-04 added `keysContract` (`:86-105`) and five hidden dialogs (`:52-56`). `#/budgets` signed in currently renders `renderDisabled` (`compass.js:766`, dispatched from `renderRoute` `:1549`). VERIFIED BY INSPECTION. |
| Compass client patterns | `request(method, path, options)` (`compass.js:502`) relative same-origin `fetch`, `credentials: "same-origin"`, `X-Sabi-Tenant-Request: 1` on `csrf: true`, reads `X-SabiRoute-Request-Id`, parses JSON; `parseErrorEnvelope` (`:522`) reads `body.detail.error.{type,message}` or `body.error`; `make`/`setNodeText`/`clear` (`:440-481`); dialogs `trapFocus` (`:1816`), `openDialog` (`:1831`), `closeDialog` (`:1839`); `openConfirmDialog` (`:2980`, currently bound to `#keys-confirm-dialog`); `renderRoute` (`:1549`), `updateChrome` (`:1623`), `filterParams` (`:213`), `resolveRoute` (`:417`), `navKeyFor` (`:483`), `canonicalizeActivityHash` (`:1535`). VERIFIED BY INSPECTION. |
| State and scopes | `state` (`compass.js:80-117`) holds `roles`, `scope`, `scopes`, `workspaces` (set by `loadScopes`, `:704`, `:732`), `keysNotice` etc. `scopeChoicesFrom` (`:557-577`) builds `org:<id>` plus one `workspace:<id>` per visible workspace; for workspace-scoped callers it includes their granted `scope_id`s. `state.scope` is `"org:<id>"` or `"workspace:<id>"`. VERIFIED BY INSPECTION. |
| S3 routes built (accepted Phase 82) | `src/sabiroute/api/tenant_budgets.py` (untracked in working tree, `git status --short`): `router = APIRouter(prefix="/admin")` (`:39`); `GET /admin/workspaces/{workspace_id}/budgets` (`:95`), `PUT …/budgets` (`:107`), `PATCH …/settings` (`:149`), `GET …/budgets/activity` (`:192`). Mounted only under `cloud_account.enabled` (`src/sabiroute/main.py:567`, `:571`). VERIFIED BY INSPECTION. |
| S3 GET response | `_budget_view` (`tenant_budgets.py:64-92`): `{"budgets":[{"id","interval","limit_micro_usd","spent_micro_usd","period_start","period_end","exceeded"}], "include_byok_spend": bool}`; rows emitted in `_LONGEST_FIRST` order (`:43`, `:71`); `exceeded = spent >= limit` (`:86`); `period_start` is `start.isoformat()` (`:84`, always a string; for `lifetime` it is the epoch, `workspace_budgets.py:129-149`), `period_end` is `null` for `lifetime` (`:85`); `include_byok_spend` defaults `false` (`:91`). VERIFIED BY INSPECTION. |
| S3 PUT contract | `tenant_budgets.py:107-146`: body must be exactly `{"budgets":[...]}` (`:118-119`); archived workspace -> 422 `validation_error` "Workspace is archived." (`:116-117`); `validate_budget_set` (`security/workspace_budgets.py:92-126`) enforces closed interval set `{daily,weekly,monthly,lifetime}` (`:22`), integer `limit_micro_usd >= 1` (bools rejected), no duplicates, and non-decreasing limits by interval length; returns the set in `daily, weekly, monthly, lifetime` order; 422 uses `{"detail":{"error":{"type","message"}}}` (`tenant_admin.py:74-80`); success writes one tenant audit row `workspace.budget_updated` (`:133-144`) and re-returns the GET shape (`:146`). VERIFIED BY INSPECTION. |
| S3 auth | `resolve_tenant_caller_read/write` (`api/tenant_admin.py:260-266`): session cookie `sabi_session`, CSRF header on non-GET, tenant from session; `_scoped_workspace` (`tenant_budgets.py:53-61`) loads `get_workspace(caller.organisation.id, ws_id)` first and raises 404 `not_found` "Resource not found." (`tenant_admin.py:94-95`) for unknown and cross-tenant ids alike, then `_require(caller, capability, workspace_id=ws_id)`. GET uses `WORKSPACE_READ`, PUT uses `ORG_EDIT` (`tenant_authorize.py:20`, `:26`). VERIFIED BY INSPECTION. |
| Capability matrix | `_ORG_ROLE_CAPABILITIES` (`tenant_authorize.py:49-90`): `org_owner` = all; `org_admin` includes `ORG_EDIT`, `WORKSPACE_READ`, `WORKSPACE_BUDGET_ACTIVITY`; `org_viewer` includes `WORKSPACE_READ` only of these. `_WORKSPACE_ROLE_CAPABILITIES` (`:92-125`): `workspace_admin`, `workspace_member`, `workspace_viewer` hold `WORKSPACE_READ`; none holds `ORG_EDIT`. `authorize()` (`:148-170`): org-scoped roles cover every workspace; workspace-scoped roles only the named `workspace_id`. VERIFIED BY INSPECTION. |
| 403 refusal body (S3) | Workspace refusal is HTTP 403 `{"detail":{"type":"budget_exceeded","message":"Workspace <interval> budget exceeded","scope":"workspace","interval","limit_micro_usd","spent_micro_usd"}}` (S3 spec `S3_WORKSPACE_BUDGETS_SCOPE_SPEC.md:21`, `:161`, `:171`; `workspace_budgets.py:161-175`). This is a request-path refusal, not a route the page calls. VERIFIED BY INSPECTION. |
| S4a routes present | `WALLET_READ`/`WALLET_MANAGE` exist (`tenant_authorize.py:44-45`); wallet routes are S4a Phase 84, not used here. VERIFIED BY INSPECTION. |
| Flags | `cloud_account.enabled=False`, `console.writes_enabled=False`, `source_typing.enabled=False` (`config/models.py:1011-1019`). VERIFIED BY INSPECTION. |
| Seeded live-harness app | `tests/test_compass_a11y_tree.py:49-83`: SQLite + `SqlTenancyStore`, `cloud_account.enabled=True`, owner `owner@example.com`, org Acme with default workspace + `create_workspace(org.id, "Second", "second", ...)`, key store is `InMemoryApiKeyStore`. VERIFIED BY INSPECTION. |
| Test-double gap | `InMemoryApiKeyStore` (`tests/conftest.py:91-380`) has per-key rate-limit/budget methods but **no** `get_workspace_budgets`, `set_workspace_budgets`, `get_workspace_settings`, `get_workspace_budget_spend`; those exist on the SQL store (`security/store.py:2288`, `:2301`, `:2332`, `:2457`). `_budget_store` requires `state.key_store` (`tenant_budgets.py:46-50`), so the seeded app would answer 500 for `GET …/budgets` until the double is extended or the SQL key store is used (P-CWP05-19). VERIFIED BY INSPECTION. |
| A11y harness today | `scripts/compass_a11y_tree_verify.mjs`: `EXPECTED_CHECKS = 24` (`:1053`), checks C01–C24; `ALLOWED_ADMIN` (`:520-540`) includes `/admin/org/workspaces[/{id}]` and the six `/admin/api-keys…` regexes. VERIFIED BY INSPECTION. |
| Existing Compass tests | `tests/test_compass_webapp_static.py` (10 tests, `ALLOWED_S1_PATHS` at `:19`, forbidden operator paths `:38`), `test_compass_route_registry.py` (6 tests, `QUERY_KEYS` at `:50`), `test_compass_a11y_contract.py` (10 tests, census `:135-137`), `test_compass_auth_contract.py`, `test_compass_activity_contract.py`, `test_compass_keys_contract.py`, `test_compass_a11y_tree.py`. VERIFIED BY INSPECTION. |
| Phase numbering | `APPROVALS.md` ends at line 1616; Phases 78–84 recorded; no Phase 85 in `APPROVALS.md` or `PHASE_MAP.md`. VERIFIED BY INSPECTION. |

---

## 3. Scope (`PROPOSED — owner confirmation needed`, P-CWP05-01)

### 3.1 In scope

1. **Budgets page (`#/budgets`)** for signed-in members, per selected workspace, read from `GET /admin/workspaces/{ws_id}/budgets`.
2. **Workspace selection** over visible workspaces, with `workspace` reflected in the hash query.
3. **Budget rows** (one per configured interval): interval label, limit, spent, progress bar (`role="progressbar"`), reset time, exceeded chip and the refusal explanation.
4. **Add / edit dialog** (full-set form) and **remove confirmation dialog** calling `PUT /admin/workspaces/{ws_id}/budgets`; success re-reads the GET.
5. **Role-gated controls** per §6 with visible reasons; server remains the enforcer.
6. **Hash/query contract, DOM/ARIA/focus contract, honest states and microcopy** per §5.
7. **Registry metadata `budgetsContract`**, harness checks C25–C28 (28 total), tests and evidence per §4 and §7.
8. **Test-double extension** in `tests/conftest.py` for the live harness (P-CWP05-19).

### 3.2 Out of scope (explicit)

- **Any backend change** - no new or changed route, schema, migration, capability, error type, flag, or backend test in `src/sabiroute/**`.
- **`PATCH /admin/workspaces/{ws_id}/settings`** - not called (P-CWP05-10); **`GET …/budgets/activity`** - not called (P-CWP05-11).
- **Operator console / TBR-14** - `web/dashboard/**`, `console.writes_enabled`, TBR-14 routes untouched; no operator credential in the customer app.
- **Key budgets and rate limits** - owned by C-WP-04 (already built); the Budgets page does not call `/admin/api-keys/*` and adds no cross-link that bypasses roles.
- **Wallet, ledger, top-up, invoices, plan / quota UI, guardrail policy container** - C-WP-06 / S4a-S4b, S9 and S7 deferred; no wallet route called.
- **Member-level budgets, spend alerts, budget threshold events, exports, analytics** - out (S3 spec §8).
- **BYOK credential UI or enforcement** - excluded (CR-OD-P1 = AR-OD-A7).
- **Compass C-WP-03 live analytics / refusal trend charts** - unless separately authorized; this spec calls no activity route.
- **Fake data, fabricated zeros, client-side audit claims, epoch dates shown as real periods, any secret in URL/storage/logs/tests/evidence.**
- **Edits to** `APPROVALS.md`, `PHASE_MAP.md`, accepted specs, `web/dashboard/**`, Glasshouse files, or existing tests outside the Compass test changes in §4; branch/commit/merge/rebase/push.

---

## 4. Exact files and modules (`PROPOSED — owner confirmation needed`)

All paths are new/modified only if the owner accepts this spec. Existing paths not listed must remain byte-unchanged.

| Path | Change | Purpose / constraint |
|---|---|---|
| `web/compass/index.html` | modify | Add `budgetsContract` (`intervals`, `intervalOrder`, `workspaceIdPattern`, `editRoles`, `microUsdScale`, `contract: "budgets-v1"`) to the registry; add `"contract":"budgets-v1"` to the `budgets` row (`:108`); add two hidden dialog shells before `</main>`: `#budget-edit-dialog` and `#budget-remove-dialog` with `role="dialog" aria-modal="true" hidden` and **no** static `aria-labelledby`/`aria-describedby` (set by JS when children exist, C-WP-04 pattern). No inline handlers, no `value=`, no URLs. `queryKeys`, route count (23) and state counts (19/3/1) unchanged. |
| `web/compass/compass.js` | modify | Add the budgets client and renderer (§5): `budgetsContract()`, `budgetsPath(wsId)`, `parseWorkspaceId(value)`, `budgetsHash(params)`, `formatMicroUsd(micro)`, `usdInputToMicro(value)`, `microToUsdInput(micro)`, `intervalLabel(interval)`, `validateBudgetDraft(draft)`, `budgetsRoles()`, `canEditBudgets()`, `resetBudgets()`, `ensureBudgets(params)`, `handleBudgetsResponse(res, seq)`, `renderBudgets(route, resolved)`, `openBudgetEditDialog(workspaceId, current, trigger)`, `openBudgetRemoveDialog(workspaceId, row, current, trigger)`, `budgetsWrite(workspaceId, set, ...)`, state slices (`budgetsStatus`, `budgetsWorkspace`, `budgetsParams`, `budgetsData`, `budgetsMessage`, `budgetsRequestId`, `budgetsSeq`, `budgetsNotice`), `resetBudgets()` in `resetSignedIn`, `budgets` branch in `filterParams`/canonical hash/`renderRoute`/`updateChrome`. No `innerHTML`, no storage, no cookie read, no absolute URL, no `/v1/`, no `PATCH`, no operator path, no float money math (`parseFloat`/`toFixed` not used on amounts). |
| `web/compass/compass.css` | modify | Styles for `.budgets-view`, `.budget-row`, `.budget-bar` (track + fill + state), `.budget-exceeded` chip, `.budget-reset`, `.budget-form` fields, disabled-reason text; tokens, focus-visible, reduced-motion, dark/light, 1440/390 preserved; bar fill distinguishable without colour (width) and text always present. |
| `scripts/compass_a11y_tree_verify.mjs` | modify | `EXPECTED_CHECKS` 24 -> **28** (P-CWP05-15); `ALLOWED_ADMIN` gains `GET|PUT /admin/workspaces/{id}/budgets` only; checks C25–C28 (§7.5); budget screenshots (§7.8). |
| `tests/test_compass_webapp_static.py` | modify | `ALLOWED_S1_PATHS` (`:19`) gains the budgets path literal; forbidden additions: `PATCH`, `/budgets/activity`, `parseFloat(`, `toFixed(`; the C-WP-04 `api_key` assertion is unchanged; assert no `/admin/api-keys` literal is added to the budgets code and no float money conversion appears. |
| `tests/test_compass_route_registry.py` | modify | Assert `budgetsContract` values, `contract:"budgets-v1"` on `budgets`, 23 routes, states 19/3/1, `workspace` in `QUERY_KEYS` (already present), `#/budgets?workspace=<id>` normalization and rejection of malformed ids. |
| `tests/test_compass_a11y_contract.py` | modify | Budgets a11y contract: progressbar role and aria attributes, exceeded text + symbol, dialog roles/`aria-modal`/focus trap usage, labelled fields, disabled-reason `aria-describedby`, error `role="alert"`, reset `<time datetime>`, `EXPECTED_CHECKS = 28` census. |
| `tests/test_compass_budgets_contract.py` | **new** | Node VM contract tests (§7.3). |
| `tests/conftest.py` | modify (P-CWP05-19) | Add `get_workspace_budgets`, `set_workspace_budgets`, `get_workspace_settings`, `get_workspace_budget_spend` to `InMemoryApiKeyStore` mirroring `security/store.py:2288-2473` shapes (test-only). |
| `tests/test_compass_a11y_tree.py` | modify | Expect 28/28; the seeded app already enables S3 routes; C25–C28 exercise real GET/PUT against test-local SQLite. |
| `artifacts/operation-compass-cwp05-2026-12-23/` | new evidence directory | **`PROPOSED — owner confirmation needed` (P-CWP05-17).** Contents per §7.8. |

**Not touched:** `src/sabiroute/**` (no backend edit; S3 is built), `web/dashboard/**`, `scripts/phase15_a11y_tree_verify.mjs`, `config/config.yaml`, `tests/test_s2_tenant_scoped_keys.py`, `tests/test_s3_workspace_budgets.py`, TBR-14 tests, `docs/planning/APPROVALS.md`, `docs/planning/PHASE_MAP.md`, accepted specs (`S0_*`/`S1_*`/`S2_*`/`S3_*`/`C_WP01_*`..`C_WP04_*`), lockfiles, `tests/test_harness_conformance_r2b.py`.

---

## 5. DOM/ARIA, focus, route/hash and state contract (`PROPOSED — owner confirmation needed`)

### 5.1 S3 client (the only backend calls; P-CWP05-02)

- Base: existing `request()` (`compass.js:502`); relative same-origin only; `csrf: true` (`X-Sabi-Tenant-Request: 1`) on the PUT; the session cookie is the only identity; the client sends no organisation id and no capability claim.

| UI action | Method + path | Request body | Success | Notes |
|---|---|---|---|---|
| Read (`#/budgets`) | `GET /admin/workspaces/{ws_id}/budgets` | - | 200 `{budgets:[{id, interval, limit_micro_usd, spent_micro_usd, period_start, period_end, exceeded}], include_byok_spend}` | `ws_id` path-encoded; rows rendered in server order |
| Save set (add/edit) | `PUT /admin/workspaces/{ws_id}/budgets` | `{budgets:[{interval, limit_micro_usd}]}` full set | 200 same shape as GET | body keys exactly `budgets`; intervals only `daily|weekly|monthly|lifetime`; limits integer >= 1; client pre-validates the same ordering rule for feedback only |
| Remove one interval | `PUT /admin/workspaces/{ws_id}/budgets` | `{budgets:[remaining...]}` (may be `[]`) | 200 same shape | full-set replace; no DELETE route exists |

- After every successful PUT the client **re-reads** `GET /admin/workspaces/{ws_id}/budgets` to render server truth; no optimistic values.
- **Not called:** `PATCH /admin/workspaces/{ws_id}/settings`, `GET /admin/workspaces/{ws_id}/budgets/activity`, any `/admin/api-keys*`, `/admin/usage*`, `/v1/*`, `/admin/dashboard*`, any wallet route.
- Error mapping: `401 unauthenticated` -> signed-out prompt with return hash; `403 forbidden` -> forbidden copy; `403 cloud_account_disabled` -> existing disabled state (C-WP-04 `applyKeysCommonFailure` pattern, `compass.js:2067`); `404 not_found` -> neutral "Workspace not found." (never says another organisation owns it); `422 validation_error` -> the envelope message shown verbatim under the form; `429` -> "Too many requests. Try again later."; `5xx`/network -> "Something went wrong. Retry." + request id + Retry.
- `X-SabiRoute-Request-Id` shown in error states only (never in success UI).

### 5.2 Hash routes and query (P-CWP05-03)

- Exact route: `#/budgets` (registry `index.html:108`). Query: only `workspace` is meaningful; every other key is dropped on `budgets` (`filterParams` gains a `budgets` branch returning only `workspace` when it matches `budgetsContract.workspaceIdPattern`).
- Canonical hash: `#/budgets` when no workspace id is explicit, `#/budgets?workspace=<id>` when explicit; malformed id dropped; canonicalization via `history.replaceState(null, "", target)` as `canonicalizeActivityHash` (`compass.js:1535`).
- A syntactically valid `workspace` id not in `state.workspaces` is still requested (it may be a foreign or deleted id) and the server's 404 renders the neutral not-found state; the page never decides ownership client-side.
- No secret, email, or spend value in any hash.

### 5.3 Budgets page (`#/budgets`, signed in)

- `<section class="budgets-view" data-state="loading|ready|empty|forbidden|not-found|error" data-route-id="budgets">`; heading is the page `h1` "Budgets".
- Toolbar: `<label for="budgets-workspace">Workspace</label><select id="budgets-workspace">` with one option per visible workspace (`state.workspaces`; label from `workspaceLabel`, `compass.js:552`), or a fixed text label when the caller sees exactly one workspace. Changing it sets `#/budgets?workspace=<id>` and re-reads. A summary line "N budgets configured" when rows exist.
- Actions: `<button type="button" id="budgets-add">Add budget</button>` - enabled only for org_owner/org_admin (§6), otherwise disabled with visible reason "Requires Org Owner or Org Admin" (`aria-describedby`). When all four intervals are already configured the button reads "Edit budgets" (same dialog).
- Settings line: "Include BYOK spend: Off" (from `include_byok_spend`) + static note "BYOK credentials are not available in this version; this setting has no effect." (P-CWP05-10).
- Refusal note (static, shown when at least one interval is configured): "When a limit is reached, requests in this workspace are refused with HTTP 403 naming the exceeded interval." (P-CWP05-11; matches the S3 403 `budget_exceeded` refusal).
- Loading: `.state-loading` with `aria-busy="true"`, no numeric text.
- Empty (no budgets configured): "No workspace budgets set." + "This workspace has no spend ceiling." + the Add budget control (enabled for org_owner/org_admin, disabled with reason otherwise). Never rendered as a zero-valued row or metric.

### 5.4 Budget rows and progress (J4; P-CWP05-05/06/07)

- One `<article class="budget-row">` per row of `budgets`, in server order (`lifetime`, `monthly`, `weekly`, `daily`):
  - Heading: interval label ("Daily", "Weekly", "Monthly", "Lifetime").
  - Limit: "Limit: <formatMicroUsd(limit_micro_usd)>"; spend: "Spent: <formatMicroUsd(spent_micro_usd)>".
  - Progress bar: `<div class="budget-bar" role="progressbar" aria-label="<Interval> budget usage" aria-valuemin="0" aria-valuemax="<limit_micro_usd>" aria-valuenow="<min(spent, limit)>" aria-valuetext="<Spent formatted> of <Limit formatted>">` with an inner fill width equal to `min(100, floor(spent * 100 / limit))` percent (integer arithmetic). Percent label text "N%" ("100%+" when spent >= limit) so the meaning is not carried by colour or width alone.
  - Exceeded: when `exceeded === true`, a chip "Exceeded" with a symbol (`!` or a warning glyph with text) and the sentence "Workspace <interval> budget exceeded. Requests in this workspace are refused with 403 until the limit is raised or the period resets."
  - Reset: `period_end` non-null -> "Resets <time datetime="<UTC ISO>">localized</time>" with the UTC value in `title`; `period_end: null` -> "No reset". `period_start` is not displayed (P-CWP05-07).
  - Actions (org_owner/org_admin only, otherwise rendered disabled with the reason): "Edit" opens the edit dialog prefilled; "Remove" opens the remove dialog.
- Spend of `0` is shown as `$0.00` only because the server sent `0`; a missing `spent_micro_usd` field renders "-" and never 0.

### 5.5 Add/edit dialog (`#budget-edit-dialog`; J4; P-CWP05-08)

- `role="dialog" aria-modal="true"`; title `#budget-edit-title` ("Add workspace budget" or "Edit workspace budgets") and description set by JS when children exist (`aria-labelledby`/`aria-describedby`), `tabindex="-1"`, focus trap via `trapFocus`/`openDialog`/`closeDialog` (`compass.js:1816-1845`).
- Four optional fields, each `<input type="text" inputmode="decimal" autocomplete="off">` labelled: "Daily limit (USD)", "Weekly limit (USD)", "Monthly limit (USD)", "Lifetime limit (USD)" - ids `#budget-daily`, `#budget-weekly`, `#budget-monthly`, `#budget-lifetime`. Hint: "Leave a field empty for no limit at that interval. A longer interval's limit must be greater than or equal to every shorter interval's limit." Prefilled from the current rows (`microToUsdInput`), empty for unset intervals. No `<input type="number">` for money (avoids float step behaviour); no `value=` in HTML.
- Client validation on input (feedback only; server remains the enforcer): each non-empty value must be a positive decimal with at most 6 fractional digits that converts to an integer >= 1 (`usdInputToMicro`, exact string scaling x 1,000,000, no float); ordering among configured intervals `lifetime >= monthly >= weekly >= daily` (equal allowed). While invalid: inline message in `#budget-edit-error` (`role="alert"`, e.g. "Monthly limit must be greater than or equal to the daily limit." or "Enter a positive USD amount with up to 6 decimals.") and Save disabled.
- Save `<button type="submit" id="budget-save">Save budgets</button>` sends `PUT {budgets:[...]}` with only the non-empty intervals, ordered `daily, weekly, monthly, lifetime` (the order `validate_budget_set` returns, `workspace_budgets.py:125`). All four empty is refused on Save (hint "Nothing to save. Use Remove to clear a budget."); Save is also disabled when the set is unchanged.
- On 200: dialog closes, GET re-reads, announcer "Workspace budgets saved."; on 422: `detail.error.message` shown verbatim in `#budget-edit-error`, dialog stays open and focus moves to the alert; on 403/404/401: dialog closes and the page state updates accordingly.
- Cancel closes and returns focus to the triggering control.

### 5.6 Remove confirmation (`#budget-remove-dialog`; P-CWP05-09)

- `role="dialog" aria-modal="true"`; text: "Remove the <interval> workspace budget? Requests will no longer be checked against this limit." (title "Remove workspace budget").
- Confirm `<button type="button" id="budget-remove-confirm" class="button button-danger">Remove budget</button>` sends `PUT` with the remaining intervals (possibly `[]`); Cancel closes and returns focus.
- On 200: dialog closes, GET re-reads; when the set is now empty the page shows the empty state; announcer "Workspace budget removed."; on 422/403/404/401 as §5.5.

### 5.7 States and microcopy (proposed exact strings; P-CWP05-13)

| State | Copy (exact) |
|---|---|
| Loading | "Loading..." with `aria-busy="true"`; no numeric text |
| Empty | "No workspace budgets set." + "This workspace has no spend ceiling." |
| Forbidden (403) | "You do not have permission to view budgets. Ask an org owner or org admin." |
| Not found (unknown or cross-tenant workspace) | "Workspace not found." + link "Back to budgets" (`#/budgets`) |
| Add/Edit/Remove disabled | "Requires Org Owner or Org Admin" |
| Ordering invalid | "Monthly limit must be greater than or equal to the daily limit." (pattern: "<Longer> limit must be greater than or equal to the <shorter> limit.") |
| Invalid amount | "Enter a positive USD amount with up to 6 decimals." |
| Nothing to save | "Nothing to save. Use Remove to clear a budget." |
| Save/remove 422 | server `detail.error.message` shown verbatim; fallback "Check the fields and try again." |
| Rate limited (429) | "Too many requests. Try again later." |
| Server/network error | "Something went wrong. Retry." + " Request ID: <id>" + Retry |
| BYOK note | "BYOK credentials are not available in this version; this setting has no effect." |
| Refusal note | "When a limit is reached, requests in this workspace are refused with HTTP 403 naming the exceeded interval." |
| Exceeded row | "Exceeded" chip + "Workspace <interval> budget exceeded. Requests in this workspace are refused with 403 until the limit is raised or the period resets." |
| Reset time | "Resets <localized time>" (UTC in `title`), "No reset" for `lifetime` |
| Settings line | "Include BYOK spend: Off" / "Include BYOK spend: On" |
| Summary | "N budgets configured" / "1 budget configured" |
| Missing field | "-" (never 0) |

### 5.8 Focus, announcements and no-fake-zero

- Opening a dialog moves focus to its first focusable field (`openDialog`); Escape closes and returns focus; Tab is trapped (`trapFocus`).
- Route change focuses `#main-content` and announces the route title (`compass.js:1549-1622`); budgets data-state suffixes: "Budgets - loading", "Budgets - no workspace budgets set", "Budgets - forbidden", "Budgets - workspace not found", "Budgets - error".
- After a successful write the `#route-announcer` (polite atomic region) says "Workspace budgets saved." or "Workspace budget removed."; focus returns to the triggering control or the page heading if it disappeared.
- No fake zero: absent fields render "-"; spend `0` renders `$0.00` only when sent; the percentage is computed with integers; no rate or projection is invented; the lifetime epoch `period_start` is never displayed.

---

## 6. Roles and permissions (P-CWP05-12)

Role slugs are the accepted six (CR-OD-R1); the server enforces and the UI reflects. Matrix source: `tenant_authorize.py:49-125`, `:148-170`; `tenant_budgets.py:53-61`, `:95-146`; doc 07 §5 `:105-106`; doc 08 §3.6 `:90-92`.

| Capability | org_owner | org_admin | org_viewer | workspace_admin | workspace_member | workspace_viewer | Server check (S3) |
|---|---|---|---|---|---|---|---|
| Open `#/budgets` / view budgets | all workspaces | all workspaces | all workspaces | own workspace | own workspace | own workspace | `WORKSPACE_READ` (`tenant_budgets.py:102`) |
| Add / edit budgets | yes | yes | disabled + reason | disabled + reason | disabled + reason | disabled + reason | `ORG_EDIT` (`tenant_budgets.py:115`) |
| Remove a budget | yes | yes | disabled + reason | disabled + reason | disabled + reason | disabled + reason | `ORG_EDIT` (`tenant_budgets.py:115`) |
| Cross-tenant or unknown workspace id | 404 neutral | 404 | 404 | 404 | 404 | 404 | `_scoped_workspace` (`tenant_budgets.py:56-59`) |
| Archived workspace | reads allowed; save/remove 422 message shown | same | read only | read only | read only | read only | `tenant_budgets.py:116-117` |

- UI gating: a control the role cannot use is **rendered disabled with the required role named** (doc 08 §3.6); never hidden. If the server still answers 403 the forbidden copy is shown and nothing is written. The workspace selector never offers a workspace from outside `state.workspaces`.
- The UI never infers permissions client-side alone: it issues the call and renders the server's answer.
- No admin/operator credential is ever used; operator views are Lantern-only and untouched.

---

## 7. Tests and acceptance evidence (`PROPOSED — owner confirmation needed`)

### 7.1 Static tests (`tests/test_compass_webapp_static.py`, modified)

- Existing tests stay green; allowed paths gain the budgets path literal; any other `/admin/...` literal fails.
- Forbidden stays: `sr_live_`, `sk-`, `Authorization`, `LITELLM_MASTER_KEY`, `Begin PRIVATE KEY`, `/v1/`, `/app`, operator console markers, innerHTML, storage, cookie read, `http(s)://`, `PATCH`, `key_hash`, `digest`, `reconcile-lineage`, `/admin/usage`. New forbidden markers for money: `parseFloat(`, `toFixed(`. The single `api_key` read from C-WP-04 is unchanged.
- `index.html`: no `value=`, no inline handlers; the two new hidden dialogs contain no placeholder amounts.

### 7.2 Route-registry and hash tests (`tests/test_compass_route_registry.py`, modified)

- 23 routes, states 19/3/1; `budgets` keeps `state:"disabled"` with `contract:"budgets-v1"`; `budgetsContract` values asserted; `workspace` already in `QUERY_KEYS`.
- `#/budgets?workspace=default` kept; `workspace=../x`, spaces, >64 chars dropped; `#/budgets?from=1&workspace=second` -> `#/budgets?workspace=second`; `#/budgets?x=1` -> `#/budgets`.

### 7.3 Budgets contract (Node VM; `tests/test_compass_budgets_contract.py`, new)

- **Role x action matrix**: for each of the six roles, rendered enabled/disabled state of Add budget, Edit and Remove and the reason string match §6 (12+ assertions).
- **Money math**: `formatMicroUsd` table (`0` -> `$0.00`, `5000000` -> `$5.00`, `1250000` -> `$1.25`, `1` -> `$0.000001`, `1234567890` -> `$1,234.56789`); `usdInputToMicro` table (`5` -> `5000000`, `5.000001` -> `5000001`, `0`/`-1`/`1.1234567`/`abc`/`1e3` rejected, whitespace trimmed); no float rounding artefacts (`0.1` + `0.2` style cases exact).
- **Ordering validation**: `{daily:5, monthly:4}` invalid with monthly/daily message; `{daily:5, monthly:5}` valid; `{weekly:10, lifetime:9}` invalid; `{monthly:100}` valid; `{daily:1, weekly:2, monthly:3, lifetime:4}` valid; only configured intervals compared.
- **Request shapes**: GET path `/admin/workspaces/{ws}/budgets`; PUT body exactly `{"budgets":[...]}` ordered daily->lifetime, integer micro-USD; every PUT carries `csrf` (`X-Sabi-Tenant-Request: 1`); no org id in body; no `PATCH`, no `/settings`, no `/budgets/activity`, no `/admin/api-keys`, no wallet path.
- **Full-set replace and remove**: save with two intervals sends both; remove one sends the remaining one; remove last sends `[]`; unchanged save disabled; all-empty save disabled.
- **State machine**: 200 with rows -> ready; 200 with `budgets: []` -> empty; 401 -> signed-out; 403 -> forbidden; 403 `cloud_account_disabled` -> disabled; 404 -> "Workspace not found."; 422 -> message shown; 429; 500 + request id.
- **Rendering**: rows in server order; lifetime `period_end: null` -> "No reset" and epoch `period_start` never rendered as a date; `exceeded:true` chip text + sentence; `aria-valuenow` capped at limit while `aria-valuetext` keeps actual spend; missing field -> "-"; unknown extra fields ignored.
- **Workspace selection**: default from `state.scope` workspace; else `is_default`; else first; selector change updates hash and re-reads.

### 7.4 A11y contract (`tests/test_compass_a11y_contract.py`, modified)

Markers: `role="progressbar"` with `aria-valuemin`/`aria-valuemax`/`aria-valuenow`/`aria-valuetext`/`aria-label`; exceeded chip text; dialog `role="dialog"`, `aria-modal="true"`, `tabindex="-1"`, `trapFocus`/`openDialog`/`closeDialog` usage; labelled amount inputs; disabled reasons via `aria-describedby`; `#budget-edit-error` `role="alert"`; `<time datetime=` for reset; no colour-only state; `EXPECTED_CHECKS = 28` census.

### 7.5 Live a11y harness (`tests/test_compass_a11y_tree.py` + `scripts/compass_a11y_tree_verify.mjs`, modified; P-CWP05-15/19)

Seeded app (owner `owner@example.com`, org Acme, workspaces Default (default) + Second; `cloud_account.enabled=True`; S3 routes mounted because `main.py:567-571`; `InMemoryApiKeyStore` extended per P-CWP05-19); `EXPECTED_CHECKS = 28`:
- **C25** - signed in, `#/budgets`: page `h1` "Budgets", workspace select named and showing Default, `data-state="empty"` ("No workspace budgets set."), Add budget named and enabled, no fabricated rows, requests only `GET /admin/workspaces/<default-id>/budgets` (allowlisted), nav current "Budgets", announcer starts "Budgets".
- **C26** - add (J4): open Add budget, enter Daily 5 and Monthly 4 -> inline ordering message shown and Save disabled; correct to Daily 5, Weekly 10, Monthly 20 -> Save; exactly one `PUT /admin/workspaces/<default-id>/budgets` whose body is `{"budgets":[{"interval":"daily","limit_micro_usd":5000000},{"interval":"weekly","limit_micro_usd":10000000},{"interval":"monthly","limit_micro_usd":20000000}]}`; rows Daily/Weekly/Monthly in server order with `role="progressbar"` (`aria-valuenow="0"`, `aria-valuemax` = limit, `aria-valuetext` "$0.00 of $5.00"), "Resets" text; `data-state="ready"`; no PATCH/settings/activity/keys requests.
- **C27** - edit and remove: Edit -> change Daily to 8 -> Save (PUT with three intervals); Remove -> confirm dialog (`role="dialog"`, `aria-modal="true"`), confirm -> PUT with Weekly and Monthly only, Daily row gone; re-audit: no unnamed controls, no broken IDREFs, no duplicate ids, one `h1`.
- **C28** - workspace switch, neutral not-found and signed-out: select "Second" -> hash `#/budgets?workspace=<second-id>`, GET second budgets, empty state; `#/budgets?workspace=missing_ws_cwp05` -> GET 404 -> "Workspace not found." + "Back to budgets"; signed-out `#/budgets` shows the signed-out prompt and makes no request; no `PATCH`, `/settings` or `/budgets/activity` request anywhere in the run.
- `ALLOWED_ADMIN` gains only the `GET|PUT /admin/workspaces/{id}/budgets` path; screenshots: `portal-budgets-empty`, `portal-budgets-edit-dialog`, `portal-budgets-configured`, `portal-budgets-remove-confirm` x dark/light x 1440/390 (16 shots).

### 7.6 Flag-off and secret checks

- With `cloud_account.enabled=False` (default): `/portal/` serves the shell; `#/budgets` signed out -> signed-out prompt, no request; document default `data-cloud-account="disabled"` holds; no flag flipped.
- No secret or credential is read, written, stored or logged by the budgets code; `no_secret_scan.txt` over `web/compass/**`, harness and evidence; `pre_post_hashes.json` for untouched protected paths.

### 7.7 Not proven by these tests (goes in `not_proven.md`)

- No human screen-reader pass; no visual-regression diff beyond screenshots.
- The **exceeded** state is not reached live in the harness (spend comes from reservation rows; seeding spend would require driving `/v1` requests through the fixture); it is covered by Node VM render tests only. The 403 request-path refusal text is S3 backend behaviour (`tests/test_s3_workspace_budgets.py`), not exercised from the browser.
- Non-owner roles (viewer, workspace admin/member) are covered by Node VM tests, not by a live browser sign-in as those roles.
- No PostgreSQL-specific behaviour in the live harness (SQLite only).
- `PATCH …/settings` and `GET …/budgets/activity` are not called and therefore not proven from the UI.
- The archived-workspace 422 path is covered by VM contract tests (response mapping), not by a live archived workspace.

### 7.8 Commands and evidence pack (P-CWP05-17)

```bash
./.venv/bin/python -m pytest -q tests/test_compass_webapp_static.py tests/test_compass_route_registry.py tests/test_compass_a11y_contract.py tests/test_compass_auth_contract.py tests/test_compass_activity_contract.py tests/test_compass_keys_contract.py tests/test_compass_budgets_contract.py
./.venv/bin/python -m pytest -q tests/test_compass_a11y_tree.py
./.venv/bin/python -m pytest -q tests/test_compass_portal_mount.py
node --check web/compass/compass.js
node --check scripts/compass_a11y_tree_verify.mjs
./.venv/bin/ruff check .
./.venv/bin/mypy src
./.venv/bin/python -m pytest -q -p no:cacheprovider --ignore=tests/test_harness_conformance_r2b.py
```

Evidence path **`PROPOSED — owner confirmation needed` (P-CWP05-17)**: `artifacts/operation-compass-cwp05-2026-12-23/` containing `COMPLETED_LEDGER.md`, `static_tests.log`, `route_registry_tests.log`, `a11y_contract.log`, `auth_contract.log`, `activity_contract.log`, `keys_contract.log`, `budgets_contract.log`, `a11y_tree_test.log`, `a11y-tree.json`, `full_suite_excl_pindrift.log`, `ruff.txt`, `mypy.txt`, `node-check.txt`, `no_secret_scan.txt`, `pre_post_hashes.json`, `shots/` (empty, edit dialog, configured, remove confirm x dark/light x 1440/390), `rollback.txt`, `not_proven.md`.

---

## 8. Out of scope (restated)

- Any `src/sabiroute/**` change, new route, schema, migration, capability, error type, flag; `PATCH …/settings`; `GET …/budgets/activity`; S4a/b wallet, ledger, checkout; any S5+ Glasshouse slice.
- Operator console writes, `web/dashboard/**`, TBR-14, `console.writes_enabled`, `/admin/usage*`, `/admin/api-keys*`, `/v1/*`.
- Key budgets / rate limits (C-WP-04), member-level budgets, spend alerts, notifications, exports, analytics charts, guardrails, plans/quotas, BYOK UI.
- Other Compass slices (Wallet, Members, Notifications, Privacy, Audit, Settings).
- Fake data, fabricated zeros, epoch dates shown as periods, client-side enforcement claims, secrets in URL/storage/logs/DOM/tests/evidence.
- Edits to `APPROVALS.md`, `PHASE_MAP.md`, accepted specs, `web/dashboard/**`, Glasshouse files, or existing tests outside §4; branch/commit/merge/rebase/push; secrets.

---

## 9. Rollback (P-CWP05-18)

- Customer UI and tests: revert only the C-WP-05 edits in §4; C-WP-01..04 remain as accepted; `web/compass/index.html` returns to no `budgetsContract`, no `budgets-v1` contract, two hidden dialogs removed; `queryKeys` unchanged either way.
- Harness: restore `EXPECTED_CHECKS = 24`, remove C25–C28 and the budgets screenshots; the C-WP-04 result (`EXPECTED_CHECKS = 24`, 24/24) still holds.
- `tests/conftest.py`: remove the four workspace-budget methods from `InMemoryApiKeyStore` (no other test used them).
- No backend, schema, migration, config or flag changed; nothing to roll back there. `/portal/` mount and `cloud_account.enabled=False` default unchanged. No data created outside the test-local SQLite fixtures.
- Evidence: keep `artifacts/operation-compass-cwp05-2026-12-23/` with `rollback.txt`; owner records status in `APPROVALS.md` and `PHASE_MAP.md` (owner act).

---

## 10. Open `[BE-check]` items and owner decisions

### 10.1 Open `[BE-check]` items (implementation-time verification against the built S3 routes)

| ID | Item | Who verifies | Note |
|---|---|---|---|
| BE-CWP05-01 | Exact GET shape from `_budget_view` (`tenant_budgets.py:64-92`): `budgets[]` row keys, order, `exceeded = spent >= limit`, `include_byok_spend` default `false` | implementation test against seeded app | P-CWP05-06/10 |
| BE-CWP05-02 | `lifetime` `period_start` is the epoch ISO string and `period_end` is `null` (`workspace_budgets.py:129-149`; `tenant_budgets.py:84-85`); UI must not display `period_start` | implementation | P-CWP05-07 |
| BE-CWP05-03 | PUT body must be exactly `{"budgets":[...]}` and returns the GET shape; `validate_budget_set` returns intervals in `daily..lifetime` order (`workspace_budgets.py:92-126`) | implementation | P-CWP05-08 |
| BE-CWP05-04 | 422 archive message "Workspace is archived." (`tenant_budgets.py:116-117`) and other validation messages are shown verbatim | implementation | §5.5 |
| BE-CWP05-05 | 404 body for unknown and cross-tenant workspace is identical (`tenant_admin.py:94-95`) | implementation + S3 tests (`tests/test_s3_workspace_budgets.py`) | §5.1 |
| BE-CWP05-06 | `ORG_EDIT` allows only org_owner/org_admin; every workspace role is refused (`tenant_authorize.py:49-125`, `:148-170`) | implementation role-matrix test | §6 |
| BE-CWP05-07 | `InMemoryApiKeyStore` lacks the four workspace-budget methods and `_budget_store` uses `state.key_store` (`tenant_budgets.py:46-50`) - test double extension or SQL key store for the live harness | implementation | P-CWP05-19 |
| BE-CWP05-08 | Seeded app workspace ids for Default and Second (`tests/test_compass_a11y_tree.py:76-83`) and their `is_default` flag, for the workspace selector and C25-C28 | implementation | §7.5 |
| BE-CWP05-09 | No S3 DELETE route exists; removing the last interval = PUT `{"budgets":[]}` and the server accepts it | implementation test against seeded app | P-CWP05-09 |
| BE-CWP05-10 | `PATCH …/settings` requires `include_byok_spend` (bool) and returns `{include_byok_spend}` (`tenant_budgets.py:160-189`); not called by default | implementation | P-CWP05-10 |

### 10.2 Owner decisions still required (all **`PROPOSED — owner confirmation needed`**)

P-CWP05-01 scope fence (§3); P-CWP05-02 only GET/PUT budgets, no PATCH/activity/backend change; P-CWP05-03 `#/budgets` + optional `?workspace=`, no new query key; P-CWP05-04 workspace default and selector rule; P-CWP05-05 exact integer micro-USD display format, no float math; P-CWP05-06 budget row and `role="progressbar"` attributes, exceeded = server flag; P-CWP05-07 reset time from `period_end`, lifetime "No reset", no `period_start` display; P-CWP05-08 full-set edit dialog with live ordering validation; P-CWP05-09 remove via confirm dialog + PUT remaining set (no DELETE); P-CWP05-10 `include_byok_spend` read-only, no PATCH; P-CWP05-11 no activity route call; P-CWP05-12 role matrix (all view, org owner/admin edit); P-CWP05-13 exact microcopy §5.7; P-CWP05-14 `budgetsContract` + `budgets-v1`, state stays disabled; P-CWP05-15 `EXPECTED_CHECKS = 28` (C25–C28) and allowlist regex; P-CWP05-16 tests; P-CWP05-17 evidence path `artifacts/operation-compass-cwp05-2026-12-23/` and 16 screenshots; P-CWP05-18 rollback; P-CWP05-19 test-double extension in `tests/conftest.py`; P-CWP05-20 Phase 85 at acceptance; P-CWP05-21 flags stay default-off.

---

## 11. Owner gate (checkboxes)

- [x] Owner accepts `docs/planning/C_WP05_WORKSPACE_BUDGETS_SCOPE_SPEC.md` in `docs/planning/APPROVALS.md` and assigns the phase number at acceptance (AR-OD-A9): **Phase 85** `PROPOSED — owner confirmation needed` (2026-12-23).
- [x] Owner confirms **P-CWP05-01**: scope fence - customer Budgets page only; no backend, operator, TBR-14, S4+ or other Compass slice changes; no fake data.
- [x] Owner confirms **P-CWP05-02**: only `GET` and `PUT /admin/workspaces/{ws_id}/budgets` are called; no `PATCH …/settings`; no `GET …/budgets/activity`; no `/admin/api-keys`, `/admin/usage`, `/v1/*`, wallet routes.
- [x] Owner confirms **P-CWP05-03**: `#/budgets` with optional `?workspace=<ws_id>`; no new query key; malformed id dropped; valid unknown/foreign id gets the neutral server 404.
- [x] Owner confirms **P-CWP05-04**: workspace default from shell scope, else `is_default`, else first; selector over visible workspaces only.
- [x] Owner confirms **P-CWP05-05**: integer micro-USD display via exact string math, no floating-point conversion or rounding on display.
- [x] Owner confirms **P-CWP05-06**: budget rows in server order, `role="progressbar"` with min/max/now/valuetext, exceeded from the server boolean with text + symbol.
- [x] Owner confirms **P-CWP05-07**: reset time from `period_end` in viewer timezone with UTC tooltip; "No reset" for lifetime; `period_start` not displayed.
- [x] Owner confirms **P-CWP05-08**: one full-set edit dialog; live ordering validation for feedback; server 422 shown verbatim; only configured intervals sent.
- [x] Owner confirms **P-CWP05-09**: Remove via confirmation dialog sending PUT with the remaining set (possibly empty); no typed confirmation.
- [x] Owner confirms **P-CWP05-10**: `include_byok_spend` read-only with the v1 note; no `PATCH` call.
- [x] Owner confirms **P-CWP05-11**: refusal activity route not called; static refusal note only.
- [x] Owner confirms **P-CWP05-12**: §6 role matrix; edit/remove disabled with "Requires Org Owner or Org Admin" for all other roles.
- [x] Owner confirms **P-CWP05-13**: exact microcopy table in §5.7.
- [x] Owner confirms **P-CWP05-14**: `budgetsContract` and `contract:"budgets-v1"` in the registry; `budgets` row stays `state:"disabled"`.
- [x] Owner confirms **P-CWP05-15**: a11y harness `EXPECTED_CHECKS = 28` with C25–C28; `ALLOWED_ADMIN` gains only the budgets GET/PUT path.
- [x] Owner confirms **P-CWP05-16**: tests in §7 including the new `tests/test_compass_budgets_contract.py`.
- [x] Owner confirms **P-CWP05-17**: evidence path `artifacts/operation-compass-cwp05-2026-12-23/` and 16 screenshots.
- [x] Owner confirms **P-CWP05-18**: rollback per §9.
- [x] Owner confirms **P-CWP05-19**: test-double extension in `tests/conftest.py` for the live harness.
- [x] Owner confirms **P-CWP05-20**: **Phase 85** assigned at acceptance.
- [x] Owner confirms **P-CWP05-21**: flags remain default-off; `cloud_account.enabled` enabled only inside the pytest fixture.
- [x] Builder confirms: no edits to `APPROVALS.md`/`PHASE_MAP.md`/accepted specs/existing tests outside §4; no branch/commit/merge/rebase/push; no secrets; all unflagged protections remain. (To be confirmed at completion - see COMPLETED ledger.)

---

## 12. Traceability

- Blueprint: `docs/planning/OPERATION_COMPASS_ENGINEERING_BLUEPRINT.md:15-54`, `:73-87`, `:93-128`, `:141` (Budgets page inventory row), `:156-163` (§4.2 Budgets view/edit), `:176-190` (§4.3-4.4), `:237-245` (C-WP-05 contract), `:318` (§6.2 budgets buildability), `:341`/`:371` (§7.1/§7.3), `:380-464` (§8 verification/ledger, §9 errata), `:466-505` (§10).
- Product synthesis: `SABIROUTE_PRODUCT_SYNTHESIS.md:52`.
- Doc 04: `docs/research/dashboard-synthesis-2026-12-21/04_SABIROUTE_ACCOUNT_AND_DASHBOARD_PRODUCT_SPEC.md:155-160` (FR-C1–C5). Docs 07/08/09, the synthesis and the decision register are in the same `docs/research/dashboard-synthesis-2026-12-21/` directory.
- Doc 07: `07_SABIROUTE_DASHBOARD_INFORMATION_ARCHITECTURE.md:32-33` (`/spend/budgets` target path), `:78` (Spend -> Budgets row), `:105-106` (§5 Budgets view/edit), `:88-96` (§4 URL/filter state), `:121-133` (§6 states).
- Doc 08: `08_SABIROUTE_DASHBOARD_UX_SPEC.md:38-42` (J4), `:78-83` (§3.3 budget row), `:90-92` (§3.6 role-gated control), `:101-108` (§4 a11y), `:111-115` (§5 refusal copy, vocabulary), `:132-139` (§7 disabled/empty/error states).
- Doc 09: `09_SABIROUTE_ACCOUNT_AND_GOVERNANCE_API_SPEC.md:24-44` (§2 error taxonomy, golden refusal body), `:106-115` (§6 budgets routes and response shape, `:108-113` table).
- Decision register: `CONSOLIDATED_OWNER_DECISION_REGISTER.md` CR-OD-C1–C4 (`:131-134`), CR-OD-R1 (`:114-120`), CR-OD-U1 (`:121`), CR-OD-P1/AR-OD-A7, AR-OD-A2/I-04, I-03, AR-OD-A9.
- Accepted specs/records: `APPROVALS.md:1326-1343` (S0), `:1344-1363` (S1), `:1369-1396` (C-WP-01), `:1398-1422` (S2/WP-03 Phase 80), `:1426-1448` (C-WP-02), `:1499-1521` (C-WP-03), `:1523-1545` (S3/WP-04 Phase 82), `:1549-1571` (C-WP-04 Phase 83), `:1575-1597` (S4a Phase 84); `S1_SESSIONS_AUTH_SCOPE_SPEC.md:173`; `S3_WORKSPACE_BUDGETS_SCOPE_SPEC.md:17` (P-S3-02), `:20-21` (P-S3-05/06), `:29` (P-S3-14), `:125-132` (§4 routes), `:137-149` (§5.1-5.3), `:157-180` (§5.5-5.7), `:227-231` (§8-9); `C_WP04_KEYS_SCOPE_SPEC.md` (precedent for structure and harness rules); S3 ledger `artifacts/operation-glasshouse-wp04-s3-2026-12-23/COMPLETED_LEDGER.md`.
- S3 backend anchors (read-only): `src/sabiroute/api/tenant_budgets.py:39`, `:43`, `:46-50`, `:53-61`, `:64-92`, `:95-104`, `:107-146`, `:149-189`, `:192-217`; `src/sabiroute/security/workspace_budgets.py:22`, `:25`, `:43`, `:92-126`, `:129-149`, `:152`, `:161-175`; `src/sabiroute/security/tenant_authorize.py:20`, `:26`, `:42`, `:49-90`, `:92-125`, `:148-170`; `src/sabiroute/api/tenant_admin.py:74-80`, `:94-95`, `:179-215`, `:260-266`; `src/sabiroute/main.py:567`, `:571`; `src/sabiroute/security/store.py:2288`, `:2301`, `:2332`, `:2350`, `:2457`; `src/sabiroute/config/models.py:1010-1019`.
- Current tree: `web/compass/index.html:34`, `:52-56`, `:69`, `:86-105`, `:108`; `web/compass/compass.js:80-117`, `:213`, `:417`, `:440-481`, `:483`, `:502`, `:522`, `:552`, `:557-577`, `:704-742`, `:766`, `:1535`, `:1549`, `:1623`, `:1816-1845`, `:1923-3048`, `:2067`, `:2658`, `:2980`; `scripts/compass_a11y_tree_verify.mjs:520-540`, `:1053`; `tests/test_compass_webapp_static.py:19`, `:38`; `tests/test_compass_route_registry.py:50`; `tests/test_compass_a11y_contract.py:135-137`; `tests/test_compass_a11y_tree.py:49-83`; `tests/conftest.py:91-380`.

---

**Accepted 2026-12-22 by the owner as Phase 86 (recorded in `docs/planning/APPROVALS.md`); implementation proceeds under a separate build instruction on the current branch with no commit/merge/rebase/push.**
