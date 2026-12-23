# C-WP-04 — Keys (customer tenant keys) scope spec (draft for owner acceptance)

**Name disambiguation:** this is **Operation Compass `C-WP-04`**, a customer-webapp slice under `web/compass/`. It is not Operation Glasshouse `WP-03/S2` (the tenant-scoped key backend whose accepted routes this draft consumes), not Operation Glasshouse `WP-04/S3` (workspace budgets), not Operation Lantern `L-WP-*`, not a Glasshouse backend slice, not a TBR-14 wave, and not the operator console's `#keys` view. Compass owns `C-WP-01`–`C-WP-10`; Glasshouse owns backend `G-WP-*`; Lantern owns the operator console `L-WP-*` (`docs/planning/OPERATION_COMPASS_ENGINEERING_BLUEPRINT.md:9`, `:93-128`, `:193-236`).

**Status:** Accepted (2026-12-22, owner) — Phase 83. Recorded verbatim in `docs/planning/APPROVALS.md` under "Operation Compass C-WP-04". Owner confirmations at acceptance: P-CWP04-01…P-CWP04-18 confirmed as proposed; `EXPECTED_CHECKS = 24` with C21–C24; evidence `artifacts/operation-compass-cwp04-2026-12-22/`; `cloud_account.enabled`, `console.writes_enabled`, and `source_typing.enabled` remain default-off; TBR-14 and S3/S4 untouched. Phase 83 is assigned under AR-OD-A9; `PHASE_MAP.md` is an owner record and was not edited by the builder.

**Date:** 2026-12-22 · **Owner:** SabiRoute owner
**Base:** `main @ d69e799`; current branch `feat/operation-compass-c0-source-typing` @ `e3c0730`, with uncommitted C0/S0/S1/S2/S3, C-WP-01/C-WP-02/C-WP-03, Lantern Waves 1–4, and other owner work preserved. No branch, commit, merge, rebase, or push by this draft. `main @ d69e799` is the only base (CR-OD-G2).
**Proposed phase (owner assignment at acceptance, AR-OD-A9):** **Phase 83 `PROPOSED — owner confirmation needed`**. `APPROVALS.md` records Phase 78 (C-WP-01, `:1369-1396`), 79 (C-WP-02, `:1426-1448`), 80 (S2/WP-03, `:1398-1422`), 81 (C-WP-03, `:1499-1521`), and 82 (S3/WP-04, `:1523-1545`). No Phase 83 was found in `APPROVALS.md` or `PHASE_MAP.md` at inspection. The phase is not self-assigned here.
**Depends on:** accepted C-WP-01 (Phase 78), C-WP-02 (Phase 79), C-WP-03 (Phase 81); accepted and built Glasshouse S0 (Phase 58, `APPROVALS.md:1326-1343`), S1 (`APPROVALS.md:1344-1363`), and **S2/WP-03 (Phase 80, `APPROVALS.md:1398-1422`; builder ledger `artifacts/operation-glasshouse-wp03-s2-2026-12-22/COMPLETED_LEDGER.md:6`, Gate PASS, Status COMPLETE; owner closure entry not yet recorded)**. S3 (Phase 82) is not needed: C-WP-04 displays no workspace-budget context.
**Decisions applied:** CR-OD-G1/G2, CR-OD-A1, AR-OD-A9, **CR-OD-R1** (six role slugs), CR-OD-R2 (local password sessions; OIDC operator-only), CR-OD-R5 (invite/admin authority — not exercised here), CR-OD-R6/R7 (session/password policy — inherited from S1, unchanged), **CR-OD-W7** (`allowed_providers` semantics as built in S2; `CONSOLIDATED_OWNER_DECISION_REGISTER.md:32`, `:45`), CR-OD-U1 (no console-write expansion: customer key writes are the S2 tenant routes, not TBR-14), CR-OD-M1 (no public management API), and `SABIROUTE_PRODUCT_SYNTHESIS.md:52` (customer pages separate from the operator console).
**Effort — estimate, not a measurement:** 4–6 ideal days including the new tests, the reveal/rotate/revoke dialogs and live-browser work.

---

## 1. Goal

Make the customer **Keys** list (`#/keys`) and **Key detail** (`#/keys/{key_id}`) live under `web/compass/` against the **accepted S2 tenant key routes** only: list, detail, create, rotate, revoke, key rate-limit read/write/clear, key budget read/write/clear (doc 09 §5; S2 route ceiling `S2_TENANT_KEYS_SCOPE_SPEC.md:104-131`), with:

- permission-aware list and detail for the six roles (org roles whole organisation; workspace admin their workspace; workspace member own keys; workspace viewer denied; S2 spec `:163-174`; doc 07 §5 `:97-120`);
- a create flow (doc 08 J1 `:22-28`) with optional `allowed_models`, `allowed_providers` (CR-OD-W7) and `expires_at`, and a **one-time reveal modal** for the 201 secret;
- **rotate** (J2 `:29-33`) with a confirmation and optional `allowed_providers`/`expires_at` overrides, returning a new one-time secret; and **revoke** (J3 `:34-38`) with a typed confirmation; revoked keys remain visible;
- **display and edit** of the key rate limit (`requests_per_minute`, `burst_capacity`) and the key budget (`daily_tokens`, `monthly_tokens`, `daily_cost_usd`, `monthly_cost_usd`) with clear/remove actions;
- the secret shown **once**, then only a masked "shown once" statement: never in browser storage, logs, URLs, or the DOM after the reveal closes; **never** a key digest (`key_hash`) in the DOM — the API never returns it;
- honest disabled / signed-out / forbidden / 404 / empty / loading / error states, with no fabricated values;
- **no backend change**: no new route, no `PATCH /admin/api-keys/{key_id}` (HELD in S2, `S2_TENANT_KEYS_SCOPE_SPEC.md:129`), no operator-console write UI, no TBR-14 route change, no call to `/admin/api-keys/{id}/reconcile-lineage` (operator-only, `api/admin.py:1860`).

Done means: J1–J3 work end to end from the customer console against the real S2 routes; every control is role-gated and explained (disabled with the required role, doc 08 §3.6 `:92-94`); the reveal modal is the only place a secret exists and it is cleared from the DOM on acknowledgement/close; cross-tenant and unknown key ids render the same neutral 404; the tests in §7 pass; and the owner has accepted this spec before any build began.

---

## 2. Verified starting point (current tree)

Labels: **VERIFIED BY INSPECTION** (read at the cited path), **STATIC-ANALYSIS**, **RUNTIME**, **INFERRED**, **UNVERIFIED**.

| Fact | Evidence and label |
|---|---|
| Git state | Branch `feat/operation-compass-c0-source-typing`, HEAD `e3c0730`, base `main @ d69e799`; dirty tree carries concurrent C0/S0/S1/S2/S3, Lantern Wave 1–4, Compass C-WP-01..03. VERIFIED BY INSPECTION. |
| Compass assets | `web/compass/index.html` (110 lines), `compass.js` (1,893 lines), `compass.css` (490 lines), `design-system.html`. VERIFIED BY INSPECTION (`wc -l`). |
| Keys routes today | Registry rows `{"id":"keys","hash":"#/keys","title":"Keys","slice":"C-WP-04","state":"disabled",…}` and `{"id":"key-detail","hash":"#/keys/{key_id}","title":"Key detail",…}` (`web/compass/index.html:84-85`); `resolveRoute` maps `/keys/<id>` to `key-detail` (`compass.js:401-418`); `navKeyFor` maps `key-detail` → `keys` for `aria-current` (`compass.js:435-441`). VERIFIED BY INSPECTION. |
| Signed-in data routes today | C-WP-03 renders Overview and Activity; every other signed-in route (including `keys` and `key-detail`, and `#/keys/<id>`) renders `renderDisabled` — "Customer console is not enabled" (`compass.js:720`, `:1498-1530`). This is the insertion point for C-WP-04. VERIFIED BY INSPECTION. |
| S1 client pattern | `request(method, path, options)` (`compass.js:458-478`): relative same-origin `fetch`, `credentials: "same-origin"`, `X-Sabi-Tenant-Request: 1` on `csrf: true` calls, reads `X-SabiRoute-Request-Id`, parses JSON body; `parseErrorEnvelope` reads `body.detail.error.{type,message}` or `body.error` (`compass.js:478-485`). VERIFIED BY INSPECTION. |
| Scope/workspace data available | `state.roles` (from `/admin/auth/me`), `state.scopes`/`state.scope` chosen by the C-WP-02 switcher, org-role workspace names loaded via `loadScopes` → `GET /admin/org/workspaces?limit=200` (`compass.js:659-695`, `:513-535`). Currently the workspace list itself is not retained in `state` (only labels); C-WP-04 retains it for the create workspace select. VERIFIED BY INSPECTION. |
| Dialog/focus helpers | `trapFocus` (`compass.js:1762-1775`), `openDialog` (`:1777-1783`), `closeDialog` (`:1785-1793`) exist and are used by the session/reveal patterns; `design-system.html` previews a dialog. VERIFIED BY INSPECTION. |
| Static safety markers today | `ALLOWED_S1_PATHS` = 14 entries incl. the four C-WP-03 activity paths (`tests/test_compass_webapp_static.py:19-34`); every `/admin/…` literal must be a subset (`:65`); forbidden markers include **`api_key`**, **`/admin/api-keys`**, `sr_live_`, `sk-`, `Authorization`, `/v1/`, `/app` (`:80-100`); `token=` forbidden in `compass.js` (`:100`). **Conflict with C-WP-04:** the S2 paths are `/admin/api-keys…` and the 201 response field is `api_key`; see P-CWP04-11 and §4. VERIFIED BY INSPECTION. |
| A11y harness today | `scripts/compass_a11y_tree_verify.mjs`: `EXPECTED_CHECKS = 20` (`:760`), checks C01–C20; request allowlist `ALLOWED_ADMIN` has 13 regexes (`:488-502`); signed-in checks C15–C20 run against the seeded S1+S2 app (`tests/test_compass_a11y_tree.py:53-83` seeds `cloud_account.enabled=True`, `SqlTenancyStore`, owner `owner@example.com`, org Acme, workspaces Default + Second). VERIFIED BY INSPECTION. |
| Existing Compass tests | `tests/test_compass_webapp_static.py`, `test_compass_route_registry.py` (17 query keys, 23 routes, states 19/3/1), `test_compass_a11y_contract.py`, `test_compass_auth_contract.py`, `test_compass_activity_contract.py` (463 lines), `test_compass_portal_mount.py`, `test_compass_a11y_tree.py`. VERIFIED BY INSPECTION. |
| S2 tenant key routes (built, in `src/sabiroute/api/admin.py`) | `GET /admin/api-keys` (`:1663`; `limit` 1–200 default 50, `offset` ≥0; returns `{items, count, limit, offset}`), `GET /admin/api-keys/{key_id}` (`:1708`), `POST /admin/api-keys` 201 (`:1729`), `POST /admin/api-keys/{key_id}/rotate` 201 (`:1792`), `POST /admin/api-keys/{key_id}/revoke` 200 (`:1918`), `PUT /admin/api-keys/{key_id}/rate-limit` (`:1956`), `GET …/rate-limit` (`:2007`), `DELETE …/rate-limit` (`:2028`), `GET …/usage` (`:2154`), `PUT …/budget` (`:2226`), `GET …/budget` (`:2269`), `DELETE …/budget` (`:2295`), `POST …/reconcile-lineage` (`:1860`, operator-only — **not callable by the customer UI**). No `PATCH /admin/api-keys/{key_id}` exists. VERIFIED BY INSPECTION. |
| S2 capabilities checked per route | `key:read` (`:1695`, `:1721`, `:2014`, `:2166`, `:2275`), `key:create` (`:1738`), `key:rotate` (`:1803`), `key:revoke` (`:1924`), `key:rate_limit_write` (`:1967`, `:2035`), `key:budget_write` (`:2237`, `:2302`). VERIFIED BY INSPECTION. |
| Issue/rotate response | `_issued_response(record, plaintext)` (`api/admin.py:258-266`) returns exactly `{id, project_id, name, created_at, api_key}` — the plaintext is under the key **`api_key`**, not `secret`; S2 spec `:188` and the S2 test (`tests/test_s2_tenant_scoped_keys.py:355`, `:695`, `:867`) confirm the shape; never returned by any read (`:520`). VERIFIED BY INSPECTION. |
| Inventory item shape | `_key_record_fields` + `_inventory_item` (`api/admin.py:510-575`): `key_id, project_id, name, created_at, revoked_at, lineage_id, allowed_models (list|null), allowed_providers (list|null), expires_at, last_used_at, organisation_id, workspace_id, owner_member_id, rate_limit ({requests_per_minute, burst_capacity}|null), budget ({daily_tokens, monthly_tokens, daily_cost_usd, monthly_cost_usd}|null), budget_usage`. **No `prefix`, no last-4, no masked secret, no `key_hash`.** VERIFIED BY INSPECTION. |
| Write request models | `CreateApiKeyRequest` (`api/admin.py:131-147`): `project_id` (required, 1–128), `name` (required, 1–128), `metadata` (object, default `{}`), `allowed_models?`, `allowed_providers?`, `expires_at?`, `workspace_id?`. `RotateApiKeyRequest` (`:150-154`): only `allowed_providers?`, `expires_at?` overrides. `ApiKeyRateLimitRequest` (`:157-159`): `requests_per_minute`, `burst_capacity` (1–1,000,000). `ApiKeyBudgetRequest` (`:162-166`): `daily_tokens`, `monthly_tokens` (≥1), `daily_cost_usd`, `monthly_cost_usd` (>0), all optional. VERIFIED BY INSPECTION. |
| Tenant workspace rule on create | `_resolve_tenant_workspace` (`api/admin.py:440-470`, P-S2-10): org owner/admin **must** supply `workspace_id`; a workspace-scoped caller may omit it when they have exactly one workspace grant; a workspace id outside the caller's grants is a 422 validation error; unknown workspace is rejected. VERIFIED BY INSPECTION. |
| Revoke / clear responses | Revoke → `{"id": key_id, "status": "revoked"}` (idempotent 200 for a visible already-revoked key, P-S2-13, `api/admin.py:1918-1954`); `DELETE …/rate-limit` → `{"key_id", "status": "rate_limit_removed"}` (`:2028-2049`); `DELETE …/budget` → `{"key_id", "status": "budget_removed"}` (`:2295-2314`); `GET …/budget` → `{"key_id", "budget", "usage": {period: {tokens, cost_usd}}}` (`:2269-2293`). VERIFIED BY INSPECTION. |
| CSRF and error rules | Tenant non-GET calls require `X-Sabi-Tenant-Request: 1` (S2 spec `:155-161`); unknown and cross-tenant key ids answer the same 404 body (S2 spec `:174`; `tests/test_s2_tenant_scoped_keys.py:425`); `allowed_providers` validation failures are 422 `validation_error` listing the available declared tokens (S2 spec `:181`; test `:653`, `:682`). VERIFIED BY INSPECTION. |
| Flags | `cloud_account.enabled=False`, `console.writes_enabled=False`, `source_typing.enabled=False` (`src/sabiroute/config/models.py:681-700`, `:1010-1019`). S2 tenant key path exists only when `cloud_account.enabled` is true (S2 spec `:157-159`; test `:933`). VERIFIED BY INSPECTION. |
| Phase numbering | `APPROVALS.md` ends at line 1547 (S3/WP-04 entry at `:1523`); Phases 78–82 recorded; **no Phase 83** in `APPROVALS.md` or `PHASE_MAP.md`. VERIFIED BY INSPECTION. |

---

## 3. Scope

### 3.1 In scope

1. **Keys list (`#/keys`)** for signed-in members — paginated inventory from `GET /admin/api-keys?limit=&offset=` with name, key id, status (active/revoked/expired), created, last used, expires, allowlist summary, rate-limit/budget summary; "Create key" control; row link to detail; loading/empty/forbidden/error states.
2. **Key detail (`#/keys/{key_id}`)** from `GET /admin/api-keys/{key_id}` — identity, allowlists, expiry, last used, rate limit, budget and budget usage; actions per role.
3. **Create flow** (doc 08 J1) — form (name, workspace for org roles, optional `allowed_models`, optional `allowed_providers`, optional `expires_at`) → `POST /admin/api-keys` 201 → **one-time reveal modal** (secret + Copy + "I have stored this key" acknowledgement that clears the secret from the DOM).
4. **Rotate flow** (J2) — confirmation dialog listing consequences, optional `allowed_providers`/`expires_at` overrides → `POST /admin/api-keys/{key_id}/rotate` 201 → the same one-time reveal modal.
5. **Revoke flow** (J3) — confirmation requiring the exact key name → `POST /admin/api-keys/{key_id}/revoke` 200; revoked key stays visible with a Revoked status; idempotent re-revoke never shown as an error.
6. **Rate-limit display/edit/clear** — `PUT /admin/api-keys/{key_id}/rate-limit` with `{requests_per_minute, burst_capacity}`; `DELETE …/rate-limit` to remove; current state from the detail payload.
7. **Key-budget display/edit/clear** — `PUT /admin/api-keys/{key_id}/budget` with any of `daily_tokens`, `monthly_tokens`, `daily_cost_usd`, `monthly_cost_usd`; `DELETE …/budget` to remove; current budget and `budget_usage` from the detail payload.
8. **Role-gated controls** — enabled/disabled per the §6 matrix with a visible reason (doc 08 §3.6 `:92-94`); server remains the enforcer (403 `forbidden`); cross-tenant/unknown ids render the same neutral 404.
9. **State, secret and hash contract** — §5: no secret after the reveal closes, no `key_hash` in the DOM, no secret in URL/storage/logs, `#/keys` and `#/keys/{key_id}` exact, pagination in the URL.
10. **Route-registry metadata, harness checks and tests** named in §4 and §7.

### 3.2 Out of scope (explicit)

- **Any backend change** — no new or changed route, schema, migration, capability, error type, flag, or `PATCH /admin/api-keys/{key_id}` (HELD in S2); no `reconcile-lineage` call; no operator credential in the customer app.
- **Operator console writes / TBR-14** — `web/dashboard/**`, `console.writes_enabled`, TBR-14 route set and `_key_write_actor` untouched.
- **Key rename or post-create allowlist edit** — would require `PATCH`, which is HELD; the UI states this honestly (P-CWP04-07).
- **Prefix/last-4 masking** — the S2 payloads carry no `prefix`, no last-4, no masked secret (only `key_id`, `name`, `created_at`, …); the UI shows `key_id` as the non-secret identifier and invents no mask (P-CWP04-06; BE-CWP04-02).
- **`allowed_models` catalogue picker** — no model-catalogue call from the customer console (`/v1/models` is not a customer contract and `/v1/` is forbidden by the static marker test); entries are typed as free tokens and validated by the server (P-CWP04-08).
- **Workspace budgets (S3)**, key usage trend charts, spend analytics — not this slice; `GET …/usage` is not called (detail's `budget_usage` is shown).
- **Sign-up, members, wallet, notifications, privacy, audit, settings** — later slices; no link is added that bypasses the role matrix.
- **Fake data, fabricated zeros, client-side secret masking claims, client-side audit claims, secrets/digests in URL, storage, logs, DOM after close, tests or evidence.**
- **Edits to** `APPROVALS.md`, `PHASE_MAP.md`, accepted specs, `web/dashboard/**`, Glasshouse files, or existing tests outside the Compass test changes in §4; branch/commit/merge/rebase/push; secrets.

---

## 4. Exact files and modules

All paths are new/modified only if the owner accepts this spec. Existing paths not listed must remain byte-unchanged.

| Path | Change | Purpose / constraint |
|---|---|---|
| `web/compass/index.html` | modify | Keep 23 routes, `/portal/` base, existing query keys. Add a `keysContract` block to the registry: `nameMax: 128`, `projectIdFrom: "workspace"`, `rateLimitMin: 1`, `rateLimitMax: 1000000`, `budgetFields: ["daily_tokens","monthly_tokens","daily_cost_usd","monthly_cost_usd"]`, `pageSizeDefault: 50`, `pageSizeMax: 200`, `keyIdPattern: "^[A-Za-z0-9_-]{1,64}$"`, `mutatingRoles: {"rotate":["org_owner","org_admin","workspace_admin","workspace_member"], …}`. Extend `queryKeys` with `offset` (P-CWP04-05). Add `contract:"keys-v2"` to the `keys` and `key-detail` rows (state stays `"disabled"`, roles unchanged). Hidden static dialog markup for the reveal/rotate/revoke dialogs (like the C-WP-02 session panel pattern) with `role="dialog" aria-modal="true"` and `hidden`. No inline handlers, no `value=`, no URLs, no secret placeholders. |
| `web/compass/compass.js` | modify | Add the keys client and renderers: `keysRequest` wrappers for the accepted S2 read/write calls (list, detail, create, rotate, revoke, rate-limit PUT/DELETE, budget PUT/DELETE — GETs served by detail); `renderKeysList`, `renderKeyDetail`, create/rotate/revoke dialogs, reveal modal, rate-limit and budget editors; keys state machine; retention of `state.workspaces` from `loadScopes`; per-route query filtering (keys routes keep only `limit`,`offset`); `keysHash`, `parseKeyId`; `oneTimeSecretFrom(body)` reading the single field `api_key` from a 201 body and nothing else; secret cleared on acknowledge/close (`textContent = ""`, no copies in `state`). No `innerHTML`, no storage, no cookie read, no absolute URL, no `/v1/`, no operator path. |
| `web/compass/compass.css` | modify | Styles for the keys list table, status chips (text + symbol, never colour only), detail sections, forms, dialogs, reveal secret field (monospace, wraps), disabled action reasons, empty/error states; tokens, focus-visible, reduced-motion, dark/light, 1440/390 preserved. |
| `web/compass/design-system.html` | modify (optional) | Preview the reveal dialog and status chips only if new primitives are shared; static. |
| `scripts/compass_a11y_tree_verify.mjs` | modify | `EXPECTED_CHECKS` 20 → **24** (P-CWP04-12) adding C21–C24 (§7.5); `ALLOWED_ADMIN` gains the accepted S2 key path regexes (`GET|POST /admin/api-keys`, `GET /admin/api-keys/{id}`, `POST …/rotate`, `POST …/revoke`, `PUT|DELETE …/rate-limit`, `PUT|DELETE …/budget`; **no** `reconcile-lineage`, **no** `/admin/usage`); signed-in keys screenshots; secret redacted in harness output. |
| `tests/test_compass_webapp_static.py` | modify | Extend `ALLOWED_S1_PATHS` with the S2 key path literals; **narrow the `api_key` marker** to `api_key=` and `"api_key":` header-style forms while keeping `sr_live_`, `sk-`, `Authorization`, `/v1/`, `/app` forbidden; assert the literal `api_key` appears only inside `oneTimeSecretFrom` (exactly one response-field read, P-CWP04-11); assert no `/admin/usage`, `reconcile-lineage`, digest field names (`key_hash`, `digest`). |
| `tests/test_compass_route_registry.py` | modify | `QUERY_KEYS` gains `offset`; 23 routes and states 19/3/1 unchanged; `keys`/`key-detail` gain `contract:"keys-v2"`; `keyIdPattern` and contract limits asserted; `#/keys/<id>` normalization cases. |
| `tests/test_compass_a11y_contract.py` | modify | Keys a11y contract: list table caption/headers, status chip text, dialog roles/`aria-modal`/`aria-labelledby`, focus trap usage, reveal secret field labelled, disabled-reason `aria-describedby`, no colour-only status, error live region. `EXPECTED_CHECKS = 24` census. |
| `tests/test_compass_keys_contract.py` | **new** | Node VM contract tests: role×action matrix, request shapes/headers/CSRF, secret lifecycle (one-time, cleared, never in URL/storage/state), 404 neutral, 422 messages, budget/rate-limit validation, hash and pagination, state machine, render snapshots (§7.2–§7.3). |
| `tests/test_compass_a11y_tree.py` | modify | Expect 24/24; the seeded app already has S2 routes, so C21–C24 exercise real create/detail/rotate/revoke against test-local SQLite. |
| `artifacts/operation-compass-cwp04-2026-12-22/` | new evidence directory | **`PROPOSED — owner confirmation needed` (P-CWP04-13).** Contents per §7.8. |

**Not touched:** `src/sabiroute/**` (no backend edit; S2 is complete), `web/dashboard/**`, `scripts/phase15_a11y_tree_verify.mjs`, `config/config.yaml`, `tests/test_s2_tenant_scoped_keys.py`, TBR-14 tests, `docs/planning/APPROVALS.md`, `docs/planning/PHASE_MAP.md`, accepted specs, `S1_*`/`S2_*`/`S3_*` specs, lockfiles, `tests/test_harness_conformance_r2b.py`.

---

## 5. DOM/ARIA, focus, route/hash and state contract

### 5.1 S2 client (the only backend calls)

- Base: existing `request()` (`compass.js:458-478`); relative same-origin only; `csrf: true` (header `X-Sabi-Tenant-Request: 1`) on every non-GET. Server enforces the capability; the client sends no org id and no capability claim.

| UI action | Method + path | Request body | Success | Notes |
|---|---|---|---|---|
| List (`#/keys`) | `GET /admin/api-keys?limit=<1–200>&offset=<≥0>` | — | 200 `{items:[inventory item], count, limit, offset}` | default `limit=50`, `offset=0`; URL keeps explicit values only |
| Detail (`#/keys/{key_id}`) | `GET /admin/api-keys/{key_id}` | — | 200 inventory item | 404 (foreign/unknown, same body) → neutral not-found state |
| Create | `POST /admin/api-keys` | `{project_id, name, workspace_id?, allowed_models?, allowed_providers?, expires_at?, metadata:{}}` | 201 `{id, project_id, name, created_at, api_key}` | `project_id` = chosen workspace id (P-CWP04-04); `workspace_id` sent when known; secret read only via `oneTimeSecretFrom` |
| Rotate | `POST /admin/api-keys/{key_id}/rotate` | `{}` or `{allowed_providers?, expires_at?}` | 201 `{id, project_id, name, created_at, api_key}` | overrides sent only when changed; absent = inherit (S2 `api/admin.py:150-154`) |
| Revoke | `POST /admin/api-keys/{key_id}/revoke` | — | 200 `{id, status:"revoked"}` | idempotent for visible already-revoked key (P-S2-13) |
| Rate limit set | `PUT /admin/api-keys/{key_id}/rate-limit` | `{requests_per_minute, burst_capacity}` (integers 1–1,000,000) | 200 | 422 on out-of-range |
| Rate limit clear | `DELETE /admin/api-keys/{key_id}/rate-limit` | — | 200 `{key_id, status:"rate_limit_removed"}` | confirm before clearing |
| Budget set | `PUT /admin/api-keys/{key_id}/budget` | any of `{daily_tokens, monthly_tokens, daily_cost_usd, monthly_cost_usd}` (empty fields omitted) | 200 | ≥1 field required; 422 on invalid values |
| Budget clear | `DELETE /admin/api-keys/{key_id}/budget` | — | 200 `{key_id, status:"budget_removed"}` | confirm before clearing |

- After every successful write the client **re-reads** `GET /admin/api-keys/{key_id}` (or the list) to render server truth; no client-side optimistic values.
- **Not called:** `POST /admin/api-keys/{key_id}/reconcile-lineage` (`api/admin.py:1860`, operator-only), `PATCH /admin/api-keys/{key_id}` (does not exist), `GET …/usage`, any `/admin/usage*`, `/v1/*`, `/admin/dashboard*`.
- Error mapping: `401 unauthenticated` → signed-out prompt with return hash; `403 forbidden` → forbidden copy; `403 cloud_account_disabled` → disabled state (existing copy); `404` → neutral "Key not found." (never says "belongs to another organisation"); `422` → the envelope message (e.g. the allowed-tokens list) under the field; `429` → rate-limit copy; `5xx`/network → "Something went wrong. Retry." + request id + Retry.
- `X-SabiRoute-Request-Id` shown in error states (never in success UI).

### 5.2 Hash routes and query (P-CWP04-05)

- Exact routes: `#/keys` and `#/keys/{key_id}` (registry hashes `web/compass/index.html:84-85`). `key_id` must match `keysContract.keyIdPattern` (`^[A-Za-z0-9_-]{1,64}$`); anything else resolves to `not-found` (never a request).
- `#/keys` accepts only `limit` (1–200, default 50; out-of-range clamped; non-numeric dropped) and `offset` (≥0 integer; else dropped). C-WP-03 query keys (`from`, `to`, `model`, `tab`, …) are ignored on keys routes and never sent to the API.
- `#/keys/{key_id}` accepts no query parameters; `#/keys/{key_id}?…` drops them via canonical hash.
- Canonical hash: `#/keys` (no params) or `#/keys?limit=…&offset=…` with only explicit non-default values; `#/keys/{key_id}`. Canonicalization uses `history.replaceState(null, "", target)` exactly like `canonicalizeActivityHash` (`compass.js:1489-1496`).
- Links: list row → `#/keys/{key_id}`; detail "Back to keys" → `#/keys` (preserving `limit`/`offset` when they were explicit); no secret, no digest, no email in any hash.
- Pagination: "Previous"/"Next" buttons change `offset` by `limit`; "Next" disabled when `offset + items.length >= count`; page state announced.

### 5.3 Keys list (`#/keys`, signed in)

- `<section class="keys-view" data-state="loading|ready|empty|forbidden|error" data-route-id="keys">`; heading is the page `h1` "Keys".
- Toolbar: `<button type="button" id="keys-create">Create key</button>` — enabled only when the role may create (§6); otherwise disabled with visible reason "Requires Org Owner, Org Admin, Workspace Admin or Workspace Member" (doc 08 §3.6). A summary line "Showing N of M keys" (count from the server).
- Table `<table class="data-table keys-table">` with `<caption>API keys</caption>` and `<th scope="col">`: **Name** (link to detail), **Key ID**, **Status**, **Created**, **Last used**, **Expires**, **Allowlists**, **Rate limit**, **Budget**. Status chip is text + symbol: Active / Revoked / Expired (expired = `expires_at` in the past and not revoked); `last_used_at` null → "Not used yet"; `expires_at` null → "Never"; allowlists null → "Unrestricted", set → "N models" / "N providers" with the list in `title`; rate limit null → "Not set"; budget null → "Not set" (never 0).
- Empty state: "No keys yet." + Create key control when permitted; never a zero-valued row or metric.
- Forbidden (workspace viewer): "You do not have permission to view keys. Ask an org owner, org admin or workspace admin." (server 403 enforced first).
- Loading: `.state-loading` with `aria-busy="true"`, no numeric text.

### 5.4 Key detail (`#/keys/{key_id}`, signed in)

- `<section class="key-detail" data-state="loading|ready|not-found|forbidden|error" data-route-id="key-detail">`.
- Identity `<dl>`: Name, Key ID, Status, Created, Last used, Expires, Revoked, Lineage, Workspace, Owner member, Project. Only fields the server returns; absent → "—".
- Allowlists section: Models — "Unrestricted" or the list; Providers — "Unrestricted" or the list (declared tokens, e.g. `openrouter`, `sabiroute-openrouter`). A static note: "Allowlists and expiry are set when a key is created or rotated. Editing them afterwards is not available yet." (P-CWP04-07; `PATCH` is HELD).
- Rate limit section: request-per-minute and burst values or "Not set"; **Edit rate limit** form (`#rate-requests`, `#rate-burst`, integer inputs `min="1" max="1000000"`) → `PUT`; **Remove rate limit** → `DELETE` after a confirm dialog. Fields labelled; errors inline with `role="alert"`.
- Budget section: four values or "Not set"; `budget_usage` shown read-only as `period: tokens / cost_usd` when present; **Edit budget** form (`#budget-daily-tokens`, `#budget-monthly-tokens`, `#budget-daily-cost`, `#budget-monthly-cost`; integers for tokens, decimal for USD) → `PUT` with only the non-empty fields; **Remove budget** → `DELETE` after confirm. Save disabled when all four are empty, hint "Enter at least one limit, or use Remove budget." Never shows a spend ceiling of 0.
- Actions (all rendered; enabled/disabled per §6 with the required role named in `aria-describedby`):
  - **Rotate key** → rotate dialog (§5.5);
  - **Revoke key** → revoke dialog (§5.6), disabled when already revoked (reason "Key is already revoked");
  - the two editors above.
- Not-found: "Key not found." + "Back to keys" link (same copy for unknown and cross-tenant ids).
- No `key_hash`, no digest, no secret, no `api_key` field is read in detail/list responses (`oneTimeSecretFrom` is only called with the 201 create/rotate body).

### 5.5 Create, rotate and the one-time reveal modal (J1, J2; P-CWP04-03/09)

- **Create form** (`#/keys` → Create key opens `#keys-create-dialog`, `role="dialog" aria-modal="true" aria-labelledby="keys-create-title"`):
  - `#key-name` (required, 1–128, `autocomplete="off"`).
  - `#key-workspace` `<select>` with the org's workspaces (labels from `loadScopes`; workspaces with no loaded list show "Workspace <id>"). Shown for org roles (required); for a workspace-scoped caller it is a read-only text of their workspace and `workspace_id` is omitted when they have exactly one grant (S2 `_resolve_tenant_workspace`, `api/admin.py:440-470`).
  - `#key-models` (optional text; comma/newline separated model names; hint "Leave empty for unrestricted. Enter model names exactly as configured.").
  - `#key-providers` (optional text; comma/newline separated lower-case declared tokens; hint "Leave empty for unrestricted. Entry names a declared provider identity — deployment name, aggregator or source_type — not an upstream behind an aggregator.").
  - `#key-expires` (optional `<input type="datetime-local">`, converted to RFC 3339 UTC seconds; hint "Leave empty for no expiry.").
  - Submit `<button type="submit">Create key</button>`; client checks only presence/format hints; server 422 message is shown verbatim under the form (field-mapped when the message names one).
  - On 201: the form dialog closes and the **reveal modal** opens; on error the form stays open with the error alert focused.
- **Rotate dialog** (`#key-rotate-dialog`): summary list "A new secret is created and shown once. The current secret is revoked immediately."; optional `#rotate-providers` (prefilled from the current allowlist; blank = leave unchanged; the field is sent only if edited) and `#rotate-expires` (prefilled; edited only) — mirroring the S2 override semantics (`api/admin.py:150-154`, `:1803-1812`). Confirm "Rotate key" → 201 → reveal modal; Cancel closes and returns focus.
- **Reveal modal** (`#key-reveal-dialog`; used for create and rotate):
  - `role="dialog" aria-modal="true" aria-labelledby="reveal-title" aria-describedby="reveal-desc" tabindex="-1"`; `<h2 id="reveal-title">Save your new key now</h2>`; `<p id="reveal-desc">This is the only time the secret is shown. Copy it and store it safely; it cannot be shown again.</p>`.
  - `<code id="reveal-secret" aria-label="New API key secret">` the plaintext from `oneTimeSecretFrom(res.body)`; a **Copy** button (`navigator.clipboard.writeText` when available, with an `aria-live="polite"` confirmation "Copied."; no logging; if unavailable the secret text is selectable and the hint says so); the secret is never written to `state`, storage, URL, `console`, or any attribute — only `textContent` of `#reveal-secret`.
  - A checkbox `<input type="checkbox" id="reveal-stored">` labelled "I have stored this key" gates the primary button **Done**; clicking Done (or Escape, or the close button, or any navigation) first sets `#reveal-secret.textContent = ""` and clears the value variable, then closes the dialog, returns focus to the triggering control (Create key / Rotate key) and shows a `role="status"` notice: "The key secret was shown once and is no longer available."
  - The modal cannot be reopened for that key. Existing keys show no reveal control.
  - `sr_live_` never appears in the DOM after Done/Escape: asserted by test and by harness C22.
  - Focus trap via existing `trapFocus`/`openDialog`/`closeDialog` (`compass.js:1762-1793`).

### 5.6 Revoke dialog (J3; P-CWP04-10)

- `#key-revoke-dialog`, `role="dialog" aria-modal="true" aria-labelledby="key-revoke-title"`: text "Revoking this key stops it working on the next request. This cannot be undone. The key stays in your list as revoked." A text input `#key-revoke-confirm` labelled `Type the key name "<name>" to confirm`; the confirm button "Revoke key" is disabled until the typed value equals the key name exactly (trimmed). Confirm → `POST …/revoke` → 200 → dialog closes, detail and list re-read, status becomes Revoked; the success is announced ("Key <name> revoked.").
- A second revoke attempt on an already-revoked key is never offered (button disabled with "Key is already revoked"); if the server answers 200 anyway (idempotent), the UI treats it as success.
- 404 → the neutral "Key not found." state; 403 → forbidden copy.

### 5.7 States and microcopy (proposed exact strings; P-CWP04-14)

| State | Copy (exact) |
|---|---|
| Loading | "Loading…" with `aria-busy="true"`; no numeric text |
| Empty list | "No keys yet." |
| Forbidden | "You do not have permission to view keys. Ask an org owner, org admin or workspace admin." |
| Not found (list row gone / detail unknown / cross-tenant) | "Key not found." + "Back to keys" |
| Create/rotate/update 422 | server `detail.error.message` shown; fallback "Check the fields and try again." |
| Rate limited (429) | "Too many requests. Try again later." |
| Server/network error | "Something went wrong. Retry." + " Request ID: <id>" + Retry |
| Create disabled (workspace viewer) | "Requires Org Owner, Org Admin, Workspace Admin or Workspace Member" |
| Rotate/revoke disabled (org viewer) | "Requires Org Owner, Org Admin or Workspace Admin" |
| Rate-limit/budget edit disabled (member, viewer) | "Requires Org Owner, Org Admin or Workspace Admin" |
| Already revoked | "Key is already revoked" |
| Reveal notice | "The key secret was shown once and is no longer available." |
| Allowlist note | "Allowlists and expiry are set when a key is created or rotated. Editing them afterwards is not available yet." |
| Unset values | "Not set" (rate limit, budget), "Never" (expires_at null), "Not used yet" (last_used_at null), "Unrestricted" (allowlist null), "—" (absent identity field) |
| Status chips | "Active" / "Revoked" / "Expired" (text, not colour alone) |

### 5.8 Focus, announcements and no-fake-zero

- Opening a dialog moves focus to its first focusable field (`openDialog`); Escape closes and returns focus; Tab is trapped (`trapFocus`).
- Route change focuses `#main-content` and announces the route title (`compass.js:1498-1558`); keys data-state suffixes: "Keys — loading", "Keys — no keys yet", "Keys — forbidden", "Keys — error"; detail: "Key detail — not found".
- After a successful write the `#route-announcer` (polite atomic region) says "Key created", "Key rotated", "Key revoked", "Rate limit updated", "Rate limit removed", "Budget updated", "Budget removed"; focus stays on the control that acted (or returns to the detail heading if the control disappeared).
- No fake zero: absent rate limit/budget/usage values render "Not set"/"—"; a measured `0` from the server renders `0` only where the field is numeric (`daily_tokens: 0` is not a valid server value — the server enforces ≥1); unknown scheduling periods in `budget_usage` are not invented; missing periods are omitted.

---

## 6. Roles and permissions

Role slugs are the accepted six (CR-OD-R1); the server enforces and the UI reflects (blueprint §10.3). Matrix source: S2 spec `:163-174`; doc 07 §5 `:109-110`; doc 08 §3.6.

| Capability | org_owner | org_admin | org_viewer | workspace_admin | workspace_member | workspace_viewer | Server check (S2) |
|---|---|---|---|---|---|---|---|
| List keys (`#/keys`) | all org | all org | all org | own workspace | own keys | **403 → forbidden state** | `key:read`, scope per role (`api/admin.py:1695-1706`) |
| Key detail / rate-limit / budget **display** | all org | all org | all org | own workspace | own keys | **403** | `key:read` (`:1721`, `:2014`, `:2166`, `:2275`) |
| Create key | any workspace (workspace_id required) | same | ✗ disabled + reason | own workspace (defaulted if single grant; foreign id 422) | own key in own workspace (defaulted) | ✗ disabled + reason | `key:create` (`:1738`) |
| Rotate key | ✓ | ✓ | ✗ | own workspace | own keys | ✗ | `key:rotate` (`:1803`) |
| Revoke key | ✓ | ✓ | ✗ | own workspace | own keys | ✗ | `key:revoke` (`:1924`) |
| Rate-limit edit/clear | ✓ | ✓ | ✗ | own workspace | ✗ | ✗ | `key:rate_limit_write` (`:1967`, `:2035`) |
| Budget edit/clear | ✓ | ✓ | ✗ | own workspace | ✗ | ✗ | `key:budget_write` (`:2237`, `:2302`) |
| Cross-tenant or unknown key id | 404 same body | 404 | 404 | 404 | 404 | 404 (or 403 first for viewer) | S2 `:174`; test `tests/test_s2_tenant_scoped_keys.py:425` |

- UI gating: a control the role cannot use is **rendered disabled with the required role named** (doc 08 §3.6); if the server still answers 403 the forbidden copy is shown and nothing is written. The workspace viewer reaches the list route and sees the server's 403 as the forbidden state (the role can still open `#/keys`; the page is not hidden).
- The UI never infers scope permissions from the client side alone: it issues the call and renders the server's answer; the workspace select on create only offers workspaces the caller can see via S1 (`/admin/org/workspaces`).
- No admin/operator credential is ever used; operator `#keys` is Lantern-only and untouched.

---

## 7. Tests and acceptance evidence

### 7.1 Static tests (`tests/test_compass_webapp_static.py`, modified)

- Existing tests stay green; allowed paths gain the S2 key path literals; any other `/admin/…` literal fails.
- Forbidden stays: `sr_live_`, `sk-`, `Authorization`, `LITELLM_MASTER_KEY`, `Begin PRIVATE KEY`, `/v1/`, `/app`, operator console markers, innerHTML, storage, cookie read, `http(s)://`; **`api_key`** appears only once, as the response-field read inside `oneTimeSecretFrom`; forbidden additions: `key_hash`, `digest`, `reconcile-lineage`, `/admin/usage`, `PATCH`.
- `index.html`: no `value=`, no inline handlers, hidden dialogs have no secret placeholder.

### 7.2 Route-registry and hash tests (`tests/test_compass_route_registry.py`, `tests/test_compass_keys_contract.py`, modified/new)

- 23 routes, states 19/3/1; `keys`/`key-detail` keep `state:"disabled"` with `contract:"keys-v2"`; `offset` in `queryKeys`; `keyIdPattern` matches valid ids and rejects `../x`, `/`, spaces, >64 chars (→ `not-found`, no request).
- `#/keys?limit=0` → dropped; `limit=9999` → clamped 200; `offset=-1` → dropped; `offset=10` kept; other query keys dropped on keys routes; canonical hash for `#/keys/<id>?x=1` → `#/keys/<id>`.

### 7.3 Keys contract (Node VM; `tests/test_compass_keys_contract.py`, new)

- **Role × action matrix**: for each of the six roles, the rendered enabled/disabled state of Create, Rotate, Revoke, Edit rate limit, Edit budget and their reason strings matches §6 (18+ assertions).
- **Request shapes**: list path/query; detail path; create body `{project_id, name, workspace_id, allowed_models?, allowed_providers?, expires_at?}`; rotate body `{}` or overrides only; revoke; rate-limit PUT/DELETE; budget PUT/DELETE; every non-GET carries `csrf` (header `X-Sabi-Tenant-Request: 1`); every path starts `/admin/api-keys`; no org id in any body; no `/v1`, `/admin/usage`, `reconcile-lineage`.
- **Secret lifecycle**: 201 body secret surfaces only in `#reveal-secret`; the secret string is absent from `state`, from all other element texts, from `window.location.hash`, from headings; after Done/Escape/close the DOM contains no `sr_live_` and no copy in `state`; a second open is impossible; list/detail responses never pass through `oneTimeSecretFrom`; detail render with a response carrying an unexpected `key_hash`/`secret` field ignores it (only known fields mapped) — no digest in DOM.
- **State machine**: 200 list → ready/empty by `items.length`; count < offset → empty notice "No keys on this page."; 401 → signed-out; 403 → forbidden; 403 `cloud_account_disabled` → disabled; 404 → "Key not found."; 422 → message shown; 429; 500 + request id.
- **Budget/rate-limit validation**: rate fields integers 1..1,000,000; budget Save disabled when all empty; only non-empty fields sent; decimals preserved as strings; clear actions call DELETE and re-read.
- **Revoke confirm**: button disabled until exact name typed; mismatch (case/whitespace) stays disabled; already-revoked key disables Rotate/Revoke with "Key is already revoked".

### 7.4 A11y contract (`tests/test_compass_a11y_contract.py`, modified)

Markers: list table caption/scope headers; status chip text; dialog `role="dialog"`, `aria-modal="true"`, `aria-labelledby`, `tabindex="-1"`; `trapFocus`/`openDialog`/`closeDialog` used by keys dialogs; reveal secret labelled `aria-label="New API key secret"`; disabled reasons via `aria-describedby`; error alerts `role="alert"`; no colour-only status; `EXPECTED_CHECKS = 24`.

### 7.5 Live a11y harness (`tests/test_compass_a11y_tree.py` + `scripts/compass_a11y_tree_verify.mjs`, modified; P-CWP04-12)

Seeded app unchanged (owner `owner@example.com`, org Acme, workspaces Default + Second; S2 key routes are live because `cloud_account.enabled=True`); `EXPECTED_CHECKS = 24`:
- **C21** — signed in, `#/keys`: data-state `empty` ("No keys yet."), Create key named and enabled, no fabricated rows, requests only `/admin/api-keys…` (allowlisted).
- **C22** — create J1: open Create key, fill name "A11y key", keep the default workspace, submit → reveal dialog (`role="dialog"`, `aria-modal="true"`), `#reveal-secret` text matches `^sr_live_[0-9a-f]{24}_[A-Za-z0-9_-]{43}$`, secret not in `location.href`, focus inside the dialog; tick "I have stored this key" → Done → dialog hidden, **no `sr_live_` anywhere in the document**, notice "The key secret was shown once and is no longer available.", list shows one row "A11y key" with status Active.
- **C23** — detail: open the row's `#/keys/{id}`; name/status Active/"Unrestricted" rate limit/budget "Not set"; Rotate and Revoke enabled; edit rate-limit form fields named; re-audit: no unnamed controls, no broken IDREFs, no duplicate ids, one `h1`, nav current "Keys", announcer starts "Key detail".
- **C24** — revoke J3: open Revoke key, confirm button disabled until the exact name is typed, confirm → status becomes "Revoked", Revoke disabled with "Key is already revoked"; a cancelled rotate dialog closes on Escape and returns focus; no `sr_live_` anywhere; a signed-out visit to `#/keys` still shows the signed-out prompt.
- `ALLOWED_ADMIN` gains the S2 key path regexes (no `reconcile-lineage`); screenshots: `portal-keys-empty`, `portal-key-reveal`, `portal-key-detail`, `portal-key-revoked` × dark/light × 1440/390; the harness redacts the plaintext secret as `<redacted>` in its JSON output.

### 7.6 Flag-off and secret checks

- With `cloud_account.enabled=False` (default): `/portal/` serves the shell; `#/keys` signed out → signed-out prompt, no key request made; document default `data-cloud-account="disabled"` holds; no flag flipped.
- No secret/digest in DOM after reveal close, URL, storage, logs, test output, or evidence; `no_secret_scan.txt` over `web/compass/**`, harness and evidence; `pre_post_hashes.json` for untouched protected paths.

### 7.7 Not proven by these tests (goes in `not_proven.md`)

- No human screen-reader pass; no visual-regression diff beyond screenshots; no PostgreSQL-specific behaviour (the live harness uses SQLite); no prefix/last-4 masking exists to prove (absent from S2); no post-create allowlist edit exists to prove (`PATCH` HELD); no `/v1` refusal for a revoked or allowlisted key is exercised from the browser (S2 tests cover the backend; `tests/test_s2_tenant_scoped_keys.py`).
- Clipboard copy success depends on browser permission; the fallback (selectable secret) is the proven path when clipboard is unavailable; workspace-role live UI states are covered by the Node VM contract tests, not by a live browser sign-in as a non-owner role.

### 7.8 Commands and evidence pack

```bash
./.venv/bin/python -m pytest -q tests/test_compass_webapp_static.py tests/test_compass_route_registry.py tests/test_compass_a11y_contract.py tests/test_compass_auth_contract.py tests/test_compass_activity_contract.py tests/test_compass_keys_contract.py
./.venv/bin/python -m pytest -q tests/test_compass_a11y_tree.py
./.venv/bin/python -m pytest -q tests/test_compass_portal_mount.py
node --check web/compass/compass.js
node --check scripts/compass_a11y_tree_verify.mjs
./.venv/bin/ruff check .
./.venv/bin/mypy src
./.venv/bin/python -m pytest -q -p no:cacheprovider --ignore=tests/test_harness_conformance_r2b.py
```

Evidence path **`PROPOSED — owner confirmation needed` (P-CWP04-13)**: `artifacts/operation-compass-cwp04-2026-12-22/` containing `COMPLETED_LEDGER.md`, `static_tests.log`, `route_registry_tests.log`, `a11y_contract.log`, `auth_contract.log`, `activity_contract.log`, `keys_contract.log`, `a11y_tree_test.log`, `a11y-tree.json` (secret redacted), `full_suite_excl_pindrift.log`, `ruff.txt`, `mypy.txt`, `node-check.txt`, `no_secret_scan.txt`, `pre_post_hashes.json`, `shots/` (list empty, reveal, detail, revoked × dark/light × 1440/390), `rollback.txt`, `not_proven.md`.

---

## 8. Out of scope (restated)

- Any `src/sabiroute/**` change, new route, schema, migration, capability, error type, flag, or `PATCH /admin/api-keys/{key_id}`; S3 workspace budgets; any S5+ Glasshouse slice.
- Operator console writes, `web/dashboard/**`, TBR-14, `console.writes_enabled`, `reconcile-lineage`, `/admin/usage*`, `/v1/*` (incl. `/v1/models`).
- Key rename, post-create allowlist/expiry editing, prefix/last-4 masking, key usage charts, export, bulk actions.
- Other Compass slices (Budgets, Wallet, Members, Notifications, Privacy, Audit, Settings).
- Fake data, fabricated zeros, client-side masking claims, client-side audit claims, secrets or digests in URL/storage/logs/DOM-after-close/tests/evidence.
- Edits to `APPROVALS.md`, `PHASE_MAP.md`, accepted specs, `web/dashboard/**`, Glasshouse files, or existing tests outside §4; branch/commit/merge/rebase/push; secrets.

---

## 9. Rollback

- Customer UI and tests: revert only the C-WP-04 edits in §4; C-WP-01/C-WP-02/C-WP-03 remain as accepted; `web/compass/index.html` returns to `contract` only on overview/activity, `offset` removed from `queryKeys`.
- Harness: restore `EXPECTED_CHECKS = 20`, the 13-regex `ALLOWED_ADMIN`, remove C21–C24 and the keys screenshots; C-WP-03 evidence (`artifacts/operation-compass-cwp03-2026-12-22/a11y-tree.json`, 20/20) still holds.
- Static test: restore the bare `api_key` marker and the 14-path allowlist.
- No backend, schema, migration, config or flag changed; nothing to roll back there. `/portal/` mount and `cloud_account.enabled=False` default unchanged. No data created outside the test-local SQLite fixtures.
- Evidence: keep `artifacts/operation-compass-cwp04-2026-12-22/` with `rollback.txt`; owner records status in `APPROVALS.md` and `PHASE_MAP.md` (owner act).

---

## 10. Open `[BE-check]` items and owner decisions

### 10.1 Open `[BE-check]` items (implementation-time verification against the built S2 routes)

| ID | Item | Who verifies | Note |
|---|---|---|---|
| BE-CWP04-01 | `project_id` semantics for tenant-created keys (required by `CreateApiKeyRequest`; S2 tests send `"proj"`/`"p"`); the UI proposes `project_id = workspace_id` | implementation + owner (P-CWP04-04) | if S5/S3 later associates projects differently, only this mapping changes |
| BE-CWP04-02 | Absence of `prefix`/last-4 in S2 responses (only `key_id`) — confirm no masking requirement is missed | audit of `api/admin.py:510-575` | P-CWP04-06; adding a prefix would need an S2 change (not in C-WP-04) |
| BE-CWP04-03 | Exact 201 body field name `api_key` (not `secret`) and its single read in `oneTimeSecretFrom` | implementation test + static marker | P-CWP04-11 |
| BE-CWP04-04 | `allowed_models` validation source (`_validated_allowlist` against `resolvable_models`) and the 422 message text the form must display | implementation | no model catalogue call; free-text tokens (P-CWP04-08) |
| BE-CWP04-05 | `allowed_providers` 422 message lists available declared tokens; UI shows it verbatim | implementation | S2 `api/admin.py:416-425`; test `:653` |
| BE-CWP04-06 | `expires_at` accepted format (ISO datetime) and timezone conversion from `datetime-local` to RFC 3339 UTC | implementation | `_validated_expires_at` in `api/admin.py` |
| BE-CWP04-07 | `budget_usage` shape periods/values and whether `GET …/budget` is needed beyond the detail payload | implementation | detail already carries `budget_usage` |
| BE-CWP04-08 | Tenant audit rows for create/rotate/revoke/rate-limit/budget writes exist without secret/hash/prefix | S2 tests (`test_tenant_key_write_writes_one_tenant_audit_row_without_secret`) | UI claims no audit itself |
| BE-CWP04-09 | Seeded S1+S2 test app in `test_compass_a11y_tree.py` can create/rotate/revoke keys against SQLite in-memory (no PG-only constraint) | implementation | harness C22/C24 depend on it |

### 10.2 Owner decisions still required (all **`PROPOSED — owner confirmation needed`**)

P-CWP04-01 scope fence (§3); P-CWP04-02 use only S2 tenant key routes, no `PATCH`, no `reconcile-lineage`, no backend change; P-CWP04-03 one-time reveal modal after create and rotate (checkbox-gated Done, Escape/close clears, never reopenable); P-CWP04-04 `project_id = workspace_id`; P-CWP04-05 hash/query contract (`limit`,`offset` added; keyIdPattern; canonical hash); P-CWP04-06 show `key_id` (no prefix/last-4 masking invented); P-CWP04-07 no post-create allowlist/rename; honest note; P-CWP04-08 allowlists as free-text tokens (no catalogue call); P-CWP04-09 rotate dialog overrides (`allowed_providers`, `expires_at` only); P-CWP04-10 revoke typed-name confirmation; P-CWP04-11 static marker adjustment (`api_key` narrowed to one response-field read); P-CWP04-12 `EXPECTED_CHECKS = 24` (C21–C24) and allowlist; P-CWP04-13 evidence path `artifacts/operation-compass-cwp04-2026-12-22/`; P-CWP04-14 exact microcopy table; P-CWP04-15 role matrix and disabled-with-reason controls; P-CWP04-16 pagination 50/page with Previous/Next in URL; P-CWP04-17 budget editor requires ≥1 field, empty→clear via DELETE; P-CWP04-18 **Phase 83** at acceptance.

---

## 11. Owner gate (checkboxes)

- [x] Owner accepts `docs/planning/C_WP04_KEYS_SCOPE_SPEC.md` in `docs/planning/APPROVALS.md` and assigns the phase number at acceptance (AR-OD-A9): **Phase 83** `PROPOSED — owner confirmation needed` (2026-12-22).
- [x] Owner confirms **P-CWP04-01**: scope fence — customer Keys list/detail + create/rotate/revoke + allowlist entry + rate-limit/budget display/edit only; no backend, operator, TBR-14, S3+ or Lantern changes; no fake data.
- [x] Owner confirms **P-CWP04-02**: only the accepted S2 tenant key routes are called; no `PATCH`, no `reconcile-lineage`, no `/admin/usage`, no `/v1/*`.
- [x] Owner confirms **P-CWP04-03**: one-time reveal modal after create and rotate; Done is gated by "I have stored this key"; Escape/close clears the secret; never reopenable.
- [x] Owner confirms **P-CWP04-04**: `project_id` sent as the chosen workspace id.
- [x] Owner confirms **P-CWP04-05**: `#/keys` and `#/keys/{key_id}` exact; `limit`/`offset` in the URL; `keyIdPattern`; canonical hash.
- [x] Owner confirms **P-CWP04-06**: the UI shows `key_id` as identifier and invents no prefix/last-4 mask (S2 returns none).
- [x] Owner confirms **P-CWP04-07**: no rename or post-create allowlist/expiry edit; the honest note is shown.
- [x] Owner confirms **P-CWP04-08**: `allowed_models`/`allowed_providers` are free-text token fields validated by the server; no model-catalogue call.
- [x] Owner confirms **P-CWP04-09**: rotate dialog offers only `allowed_providers`/`expires_at` overrides; unchanged fields are omitted.
- [x] Owner confirms **P-CWP04-10**: revoke requires typing the exact key name; already-revoked keys cannot be revoked again.
- [x] Owner confirms **P-CWP04-11**: `tests/test_compass_webapp_static.py` narrows the bare `api_key` marker so the single response-field read in `oneTimeSecretFrom` is allowed; all other secret markers stay.
- [x] Owner confirms **P-CWP04-12**: a11y harness `EXPECTED_CHECKS = 24` with C21–C24; `ALLOWED_ADMIN` gains the S2 key regexes; secret redacted in harness output.
- [x] Owner confirms **P-CWP04-13**: evidence path `artifacts/operation-compass-cwp04-2026-12-22/`.
- [x] Owner confirms **P-CWP04-14**: exact microcopy table in §5.7.
- [x] Owner confirms **P-CWP04-15**: §6 role matrix and disabled-with-reason rendering.
- [x] Owner confirms **P-CWP04-16**: pagination 50 per page with Previous/Next reflected in `limit`/`offset`.
- [x] Owner confirms **P-CWP04-17**: budget editor requires at least one field; clearing uses Remove budget (DELETE).
- [x] Owner confirms **P-CWP04-18**: **Phase 83** assigned at acceptance; flags remain default-off.
- [x] Builder confirms: no edits to `APPROVALS.md`/`PHASE_MAP.md`/accepted specs/existing tests outside §4; no branch/commit/merge/rebase/push; no secrets; all unflagged protections remain. (To be confirmed at completion — see COMPLETED ledger.)

---

## 12. Traceability

- Blueprint: `docs/planning/OPERATION_COMPASS_ENGINEERING_BLUEPRINT.md:15-54`, `:73-87`, `:93-128`, `:131-153` (§4.1 page map Keys `:149`, key-detail `:150`), `:154-162` (§4.2), `:176-190` (§4.3–4.4), `:227-235` (C-WP-04 contract), `:365-373` (§7.3), `:380-464` (§8 verification/ledger, §9 errata rows 8, 15), `:466-505` (§10).
- Product synthesis: `SABIROUTE_PRODUCT_SYNTHESIS.md:52`.
- Doc 04: `04_SABIROUTE_ACCOUNT_AND_DASHBOARD_PRODUCT_SPEC.md:148-153` (FR-B1–B5).
- Doc 07: `07_SABIROUTE_DASHBOARD_INFORMATION_ARCHITECTURE.md:80` (Keys page row), `:88-96` (§4 URL/filter state), `:97-120` (§5 role matrix), `:121-133` (§6 states), `:134-145` (§7 operator compatibility).
- Doc 08: `08_SABIROUTE_DASHBOARD_UX_SPEC.md:22-38` (J1–J3), `:68-100` (§3 components; §3.4 `:82-90`; §3.6 role-gated control `:92-94`), `:101-111` (§4 a11y), `:112-131` (§5–6 microcopy/security UX), `:132-139` (§7 disabled states).
- Doc 09: `09_SABIROUTE_ACCOUNT_AND_GOVERNANCE_API_SPEC.md:9-58` (conventions, errors), `:84-104` (§5 API keys incl. "secret appears only in the 201 create and rotate responses"), `:171-179` (§11).
- Decision register: `CONSOLIDATED_OWNER_DECISION_REGISTER.md:32`/`:45` (CR-OD-W7), `:114-120` (R1, R2, R5, R6, R7), `:121` (CR-OD-U1), `:122` (CR-OD-M1).
- FS-003: `docs/planning/FS-003_api_key_lifecycle.md:41-72` (allowed_models contract, `GET /admin/api-keys` shape), `:87-96` (open questions; `None` = every model).
- Accepted specs/records: `APPROVALS.md:1308-1321` (C0), `:1326-1343` (S0), `:1344-1363` (S1), `:1369-1396` (C-WP-01), `:1398-1422` (S2/WP-03 Phase 80), `:1426-1448` (C-WP-02), `:1499-1521` (C-WP-03), `:1523-1545` (S3/WP-04 Phase 82); `S2_TENANT_KEYS_SCOPE_SPEC.md:104-131`, `:155-161`, `:163-174`, `:176-185`, `:188`; `S1_SESSIONS_AUTH_SCOPE_SPEC.md:94-122`; `C_WP01_*`, `C_WP02_*`, `C_WP03_*` specs; S2 ledger `artifacts/operation-glasshouse-wp03-s2-2026-12-22/COMPLETED_LEDGER.md`.
- S2 backend anchors (read-only): `src/sabiroute/api/admin.py:131-166` (request models), `:258-266` (`_issued_response` → `api_key`), `:440-470` (`_resolve_tenant_workspace`), `:510-575` (`_key_record_fields`, `_inventory_item`), `:1663-1706` (list), `:1708-1727` (detail), `:1729-1768` (create), `:1792-1820` (rotate overrides), `:1860` (reconcile-lineage, operator-only), `:1918-1954` (revoke idempotent), `:1956-2065` (rate-limit PUT/GET/DELETE), `:2154` (usage), `:2226-2314` (budget PUT/GET/DELETE); S2 tests `tests/test_s2_tenant_scoped_keys.py:300`, `:338`, `:425`, `:493`, `:581`, `:653`, `:682`, `:855`, `:881`, `:933`, `:958`.
- Current tree: `web/compass/index.html:84-85` (keys rows), `:64-83` (registry), `web/compass/compass.js:401-418`, `:435-441`, `:458-485`, `:513-535`, `:659-695`, `:720`, `:1489-1496`, `:1498-1558`, `:1762-1793`; `scripts/compass_a11y_tree_verify.mjs:488-502`, `:676-759`, `:760`; `tests/test_compass_webapp_static.py:19-34`, `:65`, `:80-100`; `tests/test_compass_route_registry.py`; `tests/test_compass_activity_contract.py`; `tests/test_compass_a11y_tree.py:53-83`; `src/sabiroute/config/models.py:681-700`, `:1010-1019`; `src/sabiroute/api/portal.py:22-40`; `src/sabiroute/main.py:581`.

---

**End of draft. This file is a draft scope spec only: no implementation, code, config, test, `APPROVALS.md`, or `PHASE_MAP.md` edit, and no branch/commit/merge/rebase/push was performed by its author.**
