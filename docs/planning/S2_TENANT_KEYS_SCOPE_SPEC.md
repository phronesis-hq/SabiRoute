# S2 — Tenant-scoped API keys and `allowed_providers` scope spec (DRAFT for owner acceptance)

**Name disambiguation:** this is the S2 slice (Operation Glasshouse WP-03; readiness matrix WP-03; AR-OD-A8 order C0 → WP-01/S0 → WP-02/S1 → **WP-03/S2** → WP-04/S3). It is not the TBR-19 Wave 2 work package also called WP-03 (the console Models view), not the older Phase 57 "S2" wording, and not any TBR-19 Wave name. It builds directly on accepted S0 (WP-01, `APPROVALS.md:1308`) and accepted, owner-completed S1 (WP-02, `APPROVALS.md:1344`, completion note `APPROVALS.md:1365`).

**Status:** Accepted (2026-12-22, owner) — Phase 80. Accepted as drafted in `docs/planning/APPROVALS.md` (Operation Glasshouse WP-03/S2 entry) with P-S2-01…P-S2-20 confirmed as proposed; the choices below are now the accepted design.
**Date:** 2026-12-22 · **Owner:** SabiRoute owner
**Base:** `main` @ `d69e799` (only base branch, CR-OD-G2); working branch `feat/operation-compass-c0-source-typing` @ `e3c0730`, with C0 committed and WP-01/S0 + WP-02/S1 uncommitted in the working tree. `feat/sabiroute-routing-foundation` is stale, not used.

---

## 0. Open choices — all `PROPOSED — owner confirmation needed`

| Id | Open choice | Proposed default | Section |
|---|---|---|---|
| P-S2-01 | **Phase number** | None claimed in the draft; the owner assigns it at acceptance under AR-OD-A9 (as for C0/S0/S1). | §10 |
| P-S2-02 | **Route / method ceiling** | Zero new write routes. The existing TBR-14 mutating routes (create, rotate, revoke, PUT/DELETE budget, PUT/DELETE rate-limit — 7 method-path pairs) and the existing key reads keep their paths, methods and shapes. One **new read** `GET /admin/api-keys/{key_id}` (blueprint §4.4; not a write, not TBR-14). `PATCH /admin/api-keys/{key_id}` stays **HELD** and is not built. | §3.3 |
| P-S2-03 | **Revision id and column set** | `0013-wp03-api-key-tenant-extensions`: ADD nullable `allowed_providers` JSON, `expires_at` DateTime(tz), `last_used_at` DateTime(tz) to `sabiroute_api_keys`. No other table/column. The `workspace_id` / `owner_member_id` indexes the blueprint asks for already exist from S0 `0011`. | §6 |
| P-S2-04 | **Key format** | Unchanged: `sr_live_<24 lower hex>_<43 urlsafe chars>` (`security/keys.py:19`). No tenant prefix, no format break, no re-issue of existing keys. | §5.2 |
| P-S2-05 | **Auth scope on key routes** | Operator admin credential (existing `require_admin_key`, `security/auth.py:174–215`) stays exactly as today on every admin route. In addition, and only when `cloud_account.enabled` is true, the key-lifecycle routes accept a tenant session (`sabi_session` cookie from S1) resolved through the S1 caller function; tenant state-changing calls need `X-Sabi-Tenant-Request: 1` (P-S1-12). A tenant session never opens any other operator route. | §5.1 |
| P-S2-06 | **Tenant role → key capability matrix** | New `Capability` values for keys in `security/tenant_authorize.py`; read scoping = member own (`owner_member_id == caller`), workspace admin = workspace, org roles = organisation; `workspace_viewer` has no key capability (deny-by-default). Write scope mirrors create/rotate/revoke; budget/rate-limit writes follow rotate/revoke scope. | §5.2 |
| P-S2-07 | **`allowed_providers` identifier namespace (blueprint P-03)** | An entry matches a deployment's declared tokens: `name` (alias, e.g. `sabiroute-openrouter`), declared `aggregator` (e.g. `openrouter`) when non-null, and declared `source_type` (`first_party` when absent). Values normalised lower-case; duplicates collapse; empty list refused; validated at issue/rotate against the current config's declared token set; unknown value → 422. Never the real upstream behind an aggregator. | §5.3 |
| P-S2-08 | **Enforcement point and empty result** | Pure predicate `provider_allowed(key, deployment)` evaluated inside `Router.evaluate_candidates` over the candidate list before health/selection, exclusion reason `provider:<declared>`; an all-excluded candidate set yields the existing no-candidate typed error (no fabricated fallback). Alternative for the owner: a dedicated 403 `provider_not_allowed`. | §5.3 |
| P-S2-09 | **Flag independence** | The `allowed_providers` filter reads only the declared labels C0 validates at load; it applies whenever a key has a non-NULL set, independent of `source_typing.enabled` (which stays `False` and is not changed). NULL keys are unrestricted — all legacy keys behave byte-identically. | §5.3 |
| P-S2-10 | **Create / rotate request fields** | `POST /admin/api-keys` gains optional `allowed_providers`, `expires_at`; tenant-session creates take `organisation_id`, `workspace_id`, `owner_member_id` from the session (a workspace id in the body must belong to the caller's org/scope). `POST …/{key_id}/rotate` gains optional `allowed_providers` and `expires_at` overrides; otherwise the replacement inherits tenant columns, `allowed_providers`, `expires_at` and lineage from the old key. Secret appears only in the 201 body, as today. | §5.4 |
| P-S2-11 | **Expiry semantics** | `expires_at` NULL = never expires. Expired key is refused on `/v1/*` with the existing 401 `unauthenticated` (indistinguishable from revoked/unknown), never deleted, still listed with its `expires_at`. `expires_at` must be in the future at issue/rotate (else 422). | §5.5 |
| P-S2-12 | **`last_used_at` write policy** | Updated on successful `/v1/*` authentication, at most once per 60 s per key (mirrors P-S1-13); a store fault on the touch never denies a valid request. Alternative: update on every authenticated request (one extra write per call). | §5.5 |
| P-S2-13 | **Revoke idempotency** | `POST …/{key_id}/revoke` returns 200 for a key the caller can see that is already revoked (blueprint: "200; idempotent"); unknown/cross-tenant id stays 404 with the same body. Note: today a second revoke returns 404 `key_not_found` (`api/admin.py:1542–1558`); this is a behaviour change on an existing TBR-14 route and needs the owner's yes. Alternative: keep today's 404. | §5.5 |
| P-S2-14 | **422 error type for `allowed_providers`** | New validation failures use 422 `validation_error` (blueprint §4.4 wording). Existing `allowed_models` errors keep `invalid_request_error` (`api/admin.py:1286–1324`) — not changed. | §5.7 |
| P-S2-15 | **RLS on `sabiroute_api_keys`** | No RLS policy in `0013`. S0 added none; the P-01 predicate text is still open (S1 P-01b). The predicate stays isolated so a later slice can attach a policy that ignores NULL-tenant rows. | §6 |
| P-S2-16 | **Test and evidence paths** | New `tests/test_s2_tenant_scoped_keys.py`; evidence `artifacts/operation-glasshouse-wp03-s2-<build-date>/` in the blueprint §6.3 ledger format, plus the PostgreSQL-opt-in run. | §7 |
| P-S2-17 | **Rollback** | Additive nullable columns only. Revert the build; reverse SQL `ALTER TABLE sabiroute_api_keys DROP COLUMN …` for the three columns (SQLite 3.53 supports `DROP COLUMN`; PostgreSQL does too); the `0013` row in `sabiroute_schema_versions` is left in place per the WP-01 pattern. Legacy behaviour unchanged. | §9 |
| P-S2-18 | **Audit of tenant key writes** | Tenant-session key writes add one `sabiroute_tenant_audit` row (new actions `key.created`, `key.rotated`, `key.revoked`, `key.budget_updated`, `key.rate_limit_updated`), no secret/hash. Operator/console writes keep today's `KeyAuditLog` rows and `_key_write_actor` gate unchanged; no actor value is invented for tenant sessions in `KeyAuditLog`. | §5.8 |
| P-S2-19 | **Frontend** | No UI change in S2. `web/dashboard/dashboard.js` (the console Keys page) is Lantern-owned and carries uncommitted Lantern work; the blueprint §4.4 frontend bullet is deferred to a Lantern/Compass slice. | §4 |
| P-S2-20 | **S0 test tail assertion** | As accepted for `0012`, the chain-tail assertions in `tests/test_s0_account_persistence.py` and `tests/test_store_migrations.py` must move to include `0013` (and `tests/test_usage_source.py` full list). The owner accepted this pattern at S1 closure; the same edit is proposed again here. | §7 |

---

## 1. Goal

Make the S0 key-ownership columns (`organisation_id`, `workspace_id`, `owner_member_id` on `sabiroute_api_keys`) real: tenant-scoped visibility and administration of API keys on the existing TBR-14 routes, an optional per-key `allowed_providers` allowlist enforced **fail-closed before selection** against C0's declared provider/source identities, optional key expiry refused at `/v1/*`, and `last_used_at`. Legacy NULL-tenant keys behave exactly as today. No new write route, no new flag, no flag flip.

Done means: a tenant session can create/list/rotate/revoke/read only what its role permits in its own organisation/workspace, cross-tenant key ids return 404, a key with `allowed_providers` can only be answered by deployments whose **declared** identity matches, an expired or revoked key gets 401 on `/v1/*`, a rotated key keeps its tenant and allowlist, every legacy key is unchanged, and the whole slice is invisible while the flags are default-off.

## 2. Verified starting point (at `e3c0730` + C0 + S0 + S1 working tree)

| Fact | Evidence |
|---|---|
| `sabiroute_api_keys` exists in `security/store.py` with `key_id`, `key_hash`, `project_id`, `name`, `created_at`, `revoked_at`, `metadata_json`, `lineage_id`, `allowed_models` (JSON NULL), and S0's nullable `organisation_id`, `workspace_id`, `owner_member_id` (all indexed, no FK) | `store.py:49–71`; S0 columns `:64–70` |
| S0 added the ownership columns and their indexes in `0011-s0-api-key-ownership` | `store.py:501–503`; `_migrate_api_key_ownership_columns` `:644–671` (creates `ix_sabiroute_api_keys_organisation_id`, `…_workspace_id`, `…_owner_member_id`) |
| Schema head is now `0012-wp02-sessions-and-tenant-audit`; the next revision id is `0013-…` | `store.py` `SCHEMA_MIGRATIONS` ends at `0012`; S1 ledger `artifacts/operation-glasshouse-wp02-s1-2026-12-22/COMPLETED_LEDGER.md` |
| `_REQUIRED_COLUMNS[_API_KEYS.name]` is currently the six base columns only | `store.py:1268` |
| `ApiKeyRecord` has **no** tenant, `allowed_providers`, `expires_at` or `last_used_at` field; `ApiKeyIdentity` has `key_id`, `project_id`, `lineage_id`, `allowed_models` | `security/keys.py:20–32`, `:35–47` |
| `_record_values` and `_from_row` read/write neither the tenant columns nor any allowlist beyond `allowed_models` | `store.py:2319–2338`, `:2405–2423` |
| Key format is `sr_live_<24 hex>_<43 base64url>`; digest is SHA-256; `issue_api_key` / `rotate_api_key` / `revoke_api_key` / `authenticate_api_key` are the primitives | `security/keys.py:19`, `:421–501` |
| `PostgresApiKeyStore.list_keys` is unscoped (`ORDER BY created_at, key_id LIMIT/OFFSET`); `revoke` only matches `revoked_at IS NULL`; `get` returns the record or `None` | `store.py:1419`, `:1485–1538` |
| Admin router: `APIRouter(prefix="/admin", dependencies=[Depends(require_admin_key)])`, 37 routes; TBR-14 actor gate `_key_write_actor` on the 3 POST handlers only | `api/admin.py:62–66`, `:149–171`, called at `:1422`, `:1446`, `:1547`; `security/key_audit.py:44–61` |
| Existing key routes: `GET /api-keys` `:1326`; `POST /api-keys` `:1416`; `POST /api-keys/{key_id}/rotate` `:1443`; `POST /api-keys/{key_id}/reconcile-lineage` `:1484`; `POST /api-keys/{key_id}/revoke` `:1542`; `PUT /api-keys/{key_id}/rate-limit` `:1568`; `GET …/rate-limit` `:1601`; `DELETE …/rate-limit` `:1620`; `GET …/usage` `:1731`; `PUT …/budget` `:1797`; `GET …/budget` `:1832`; `DELETE …/budget` `:1855` | `api/admin.py` |
| `CreateApiKeyRequest` fields: `project_id`, `name`, `metadata`, `allowed_models?`; `_validated_allowlist` refuses empty/unknown against `resolvable_models(state)` (deployments + combos + policies), 422 type `invalid_request_error`; `_issued_response` returns `id`, `project_id`, `name`, `created_at`, `api_key` only | `api/admin.py:114–123`, `:1286–1324`, `:227–237`; `api/model_discovery.py:18–25` |
| List response items carry `key_id`, `project_id`, `name`, `created_at`, `revoked_at`, `lineage_id`, `allowed_models`, `rate_limit`, `budget`, `budget_usage` — never `key_hash` | `api/admin.py:1357–1414` |
| Revoke: second call returns 404 `key_not_found` today; success returns `{"id", "status": "revoked"}` | `api/admin.py:1542–1567` |
| `require_admin_key` accepts the env admin secret, operator/viewer env keys, or operator OIDC; roles `AdminRole` viewer/operator/admin gate by method+path | `security/auth.py:130–138`, `:174–215`; `security/permissions.py` |
| `require_client_key` builds `ApiKeyIdentity` from the record (`key_id`, `project_id`, `lineage_id`, `allowed_models`); 401 on `None` | `security/auth.py:83–120` |
| `/v1/*` `allowed_models` refusal is 403 `model_not_allowed` before resolution | `api/completions.py:1779–1792` |
| `evaluate_candidates(candidates, *, required_capabilities, attempted, evidence_now, allowed_source_types)` filters capability → health → attempts; C0 source exclusion reason is `source:<declared>` (only when `source_filter.enabled`); `SourceFilter(enabled=config.source_typing.enabled)` is wired at `gateway.py:468` and `:724` | `routing/router.py:44–54`, `:281–365` (source block `:310–316`); `gateway.py:468, 724` |
| `completions.py` calls `evaluate_candidates` twice (free-pool eligibility `:1982`, main `:2105`), passing `**_route_source_filter(policy)` | `api/completions.py:279–287`, `:1982`, `:2105` |
| C0 labels exist on every deployment: `source_type`, `aggregator`, `credential_owner`, `price_source`; `sabiroute-openrouter` is `upstream_aggregator` / `openrouter` / `sabiroute` / `config_declared` | `providers/base.py:32, 64–68`; `config/config.yaml:201–207`; `ProviderRegistry` `providers/registry.py:11, 56, 76, 90` |
| Flags: `source_typing.enabled=False`, `console.writes_enabled=False`, `cloud_account.enabled=False` (declared fields on `SabiRouteConfig`) | `config/models.py:681–690`, `:692–701`, `:1010`, `:1126`, `:1155–1156` |
| S1 delivers 24 tenant routes in `api/tenant_admin.py`, `sabi_session` cookie, `X-Sabi-Tenant-Request` CSRF header, `_resolve_caller` (`:203`), `_tenancy` 503 `tenancy_unavailable` if `state.tenancy_store` is absent (`:133–137`), `Capability` (14) + `authorize` (`tenant_authorize.py:20–35, 114`), tenant audit (`tenancy_store.write_audit` / `list_audit`, `AUDIT_ACTIONS`); routers mounted only when `cloud_account.enabled` (`main.py:560–566`) | `api/tenant_admin.py`; `security/tenant_authorize.py`; `security/tenancy_store.py`; `main.py:560–566` |
| `GatewayState` declares `key_store` (`gateway.py:134`); `tenancy_store` is read via `getattr` and passed in tests, not a declared field | `gateway.py:107–175`; `tenant_admin.py:134` |
| TBR-14 ceiling is pinned by an S1 test: 37 operator routes and 7 method-path pairs for the six mutating routes (`POST /admin/api-keys`, `…/rotate`, `…/revoke`, `PUT|DELETE …/budget`, `PUT|DELETE …/rate-limit`) | `tests/test_s1_sessions_and_roles.py:673–692` |
| Existing defaults `console.writes_enabled=False`; `_key_write_actor` refuses a console header when the flag is off with 403 `console_writes_disabled` | `api/admin.py:149–171`; `security/key_audit.py:44–61` |
| `tests/test_s2_tenant_scoped_keys.py` does not exist; S2 work has not started | `ls tests/` |
| Collected counts today (`.venv/bin/python -m pytest --collect-only -q`): `test_tbr14_console_writes.py` 24, `test_api_key_validation.py` 27, `test_c0_source_typing.py` 15, `test_dashboard_contract.py` 7, `test_phase18_router_selection.py` 11, `test_router.py` 7, `test_r6_settlement_integrity.py` 6, `test_s0_account_persistence.py` 20, `test_s1_sessions_and_roles.py` 57, `test_s1_tenant_isolation.py` 5, `test_s1_auth_contract.py` 5, `test_fs003_key_lifecycle.py` 23 | collected 2026-12-22 |

### 2.1 `[BE-check]` items touched by this slice

| # | Blueprint `[BE-check]` | Resolution (VERIFIED BY INSPECTION) |
|---|---|---|
| BE-06 | `ApiKeyRecord` fields and how `allowed_models` is validated at issue | `ApiKeyRecord` (`security/keys.py:20–32`) has no tenant/allowlist/expiry fields. `allowed_models` is validated by `_validated_allowlist` (`api/admin.py:1286–1324`): `None` = unrestricted, empty/unknown refused 422 `invalid_request_error` against `resolvable_models` (deployments + combos + policies). `allowed_providers` **cannot reuse** that set: combos and policies are not provider identities. It must resolve declared tokens from the deployment registry (P-S2-07). |
| RLS on `sabiroute_api_keys` | "S0 did not add RLS; spec must decide" | Confirmed: no RLS anywhere in S0/S1 (`store.py` has no policy DDL). Decision put to the owner: **P-S2-15** (defer). |
| Identifier namespace P-03 | `allowed_providers` entry namespace | Put to the owner as **P-S2-07**; the resolver is isolated in one function (`declared_provider_identities` / `provider_allowed`) so the slice can build with either answer. |
| `PATCH /admin/api-keys/{key_id}` | New write route outside TBR-14 | Stays **HELD**; excluded from this spec (P-S2-02, I-12). |

### 2.2 Errata found while reading (blueprint vs tree)

| Item | Blueprint text | Tree today |
|---|---|---|
| `allowed_models` validation line | `api/admin.py:1416–1442` | helper `_validated_allowlist` at `api/admin.py:1286–1324`, called at `:1423` |
| completions insertion point | `api/completions.py:2725–2767` | `allowed_models` refusal `:1779–1792`; `evaluate_candidates` calls `:1982` and `:2105`; `_route_source_filter` `:279–287` |
| C0 declared-identity section | "C0 spec §3.3" | fields are C0 spec §3.1 (`docs/planning/C0_SOURCE_TYPING_SCOPE_SPEC.md:28–41`) and the example §3.2 (`:43–56`); §3.3 is the routing filter |
| "indexes on `workspace_id`, `owner_member_id`" in the new migration | listed under 0013 | already created by S0 `0011` (`store.py:664–671`); 0013 adds no index |
| Frontend "Keys page permission-aware" | blueprint §4.4 frontend bullet | `web/dashboard/dashboard.js` is Lantern work with uncommitted Lantern Wave 1/2 edits; S2 proposes no UI (P-S2-19) |
| `test_tbr14_console_writes.py` count | "(18)" | 24 collected items today (the count is not fixed by the spec) |

## 3. Scope

### 3.1 In scope

- Read/write the S0 ownership columns (`organisation_id`, `workspace_id`, `owner_member_id`) on `ApiKeyRecord`, `_record_values`, `_from_row`, and every key store method the routes use.
- Tenant-scoped list/get/usage/budget/rate-limit with cross-tenant id → 404 same body as unknown.
- Tenant-session access to the key routes behind `cloud_account.enabled` (P-S2-05), role matrix (P-S2-06).
- Optional per-key `allowed_providers` (schema, issue/rotate validation, list/detail read-back, fail-closed pre-selection filter over C0 declared identities).
- Optional `expires_at` with 401 refusal at `/v1/*`; `last_used_at` with a bounded touch (P-S2-11, P-S2-12).
- Blueprint's idempotent revoke (P-S2-13) if accepted; otherwise today's behaviour stays.
- Revision `0013-wp03-api-key-tenant-extensions` only; tenant audit rows for tenant-session key writes (P-S2-18).
- Tests, evidence, ledger row.

### 3.2 Out of scope (explicit)

S3+ (workspace budgets, wallet, ledger, checkout, analytics, notifications, privacy/ZDR, exports); `PATCH /admin/api-keys/{key_id}`; new write routes of any kind; Compass UI and any `web/` change (P-S2-19); new flags or any flag default change (`source_typing.enabled`, `cloud_account.enabled`, `console.writes_enabled` stay `false`); migrations beyond `0013`; BYOK credentials; any S1 rewrite (S1 routes, cookie, CSRF, authorize behaviour, tables untouched — only additive `Capability` values and new `AUDIT_ACTIONS`); budgets/rate-limit **shape** changes; changes to `reconcile-lineage`; key format change; `PHASE_MAP.md`; accepted docs/specs beyond the S2 acceptance entry and Status line.

### 3.3 Route ceiling (P-S2-02)

| Route | Today | S2 change | TBR-14 gate |
|---|---|---|---|
| `POST /admin/api-keys` | built (`admin.py:1416`) | optional `allowed_providers`, `expires_at`; tenant session may call when flag on | `_key_write_actor` kept; still one of the six |
| `POST /admin/api-keys/{key_id}/rotate` | built (`:1443`) | optional overrides; inherits tenant + allowlist + expiry; tenant session | kept |
| `POST /admin/api-keys/{key_id}/revoke` | built (`:1542`) | tenant-scoped lookup; idempotent 200 per P-S2-13 | kept |
| `PUT /admin/api-keys/{key_id}/budget` | built (`:1797`) | tenant-scoped 404 for foreign id; shape unchanged | unchanged |
| `DELETE /admin/api-keys/{key_id}/budget` | built (`:1855`) | same | unchanged |
| `PUT /admin/api-keys/{key_id}/rate-limit` | built (`:1568`) | same | unchanged |
| `DELETE /admin/api-keys/{key_id}/rate-limit` | built (`:1620`) | same | unchanged |
| `GET /admin/api-keys` | built (`:1326`) | tenant-scoped; adds `allowed_providers`, `expires_at`, `last_used_at`, `workspace_id`, `owner_member_id`, `organisation_id` | n/a (read) |
| `GET /admin/api-keys/{key_id}` | **does not exist** | **new read** (P-S2-02): detail + budget usage + rate-limit state + `last_used_at` + `allowed_providers`; never `key_hash`/secret | n/a (read) |
| `GET /admin/api-keys/{key_id}/usage` | built (`:1731`) | tenant-scoped | n/a |
| `GET /admin/api-keys/{key_id}/budget` | built (`:1832`) | tenant-scoped | n/a |
| `GET /admin/api-keys/{key_id}/rate-limit` | built (`:1601`) | tenant-scoped | n/a |
| `POST /admin/api-keys/{key_id}/reconcile-lineage` | built (`:1484`) | unchanged, operator-only | unchanged (not one of the six) |
| `PATCH /admin/api-keys/{key_id}` | not built | **HELD — not built** | would need an explicit TBR-14 extension |

New write routes: **0**. New read routes: **1** (`GET /admin/api-keys/{key_id}`, proposed). New routes on the tenant routers: **0**.

## 4. Exact files and modules (PROPOSED — final list confirmed at acceptance)

| File | Change |
|---|---|
| `src/sabiroute/security/store.py` | `_API_KEYS`: `allowed_providers` JSON NULL, `expires_at` DateTime(tz) NULL, `last_used_at` DateTime(tz) NULL; `SCHEMA_MIGRATIONS` append `0013-wp03-api-key-tenant-extensions`; additive column migration helper mirroring `_migrate_api_key_ownership_columns` (`:644–671`); `REVERSE_SQL_0013`; `_REQUIRED_COLUMNS[_API_KEYS.name]` (`:1268`) adds the three names; `_record_values` / `_from_row` carry tenant columns and the three fields; scoped list/get helpers |
| `src/sabiroute/security/keys.py` | `ApiKeyRecord` + tenant columns, `allowed_providers: tuple[str, ...] | None`, `expires_at`, `last_used_at`; `ApiKeyIdentity` + `allowed_providers`; `normalise_allowed_providers`; `declared_provider_identities(registry)`; `provider_allowed(key, deployment)`; `authenticate_api_key` refuses expired keys; issue/rotate accept and inherit the new fields; `_KEY_PATTERN` unchanged (P-S2-04) |
| `src/sabiroute/security/tenant_authorize.py` | additive key `Capability` values and role map entries; the 14 existing capabilities and `authorize` unchanged |
| `src/sabiroute/security/auth.py` | `require_client_key` copies `allowed_providers` into `ApiKeyIdentity` (`:114–119`); `require_admin_key` untouched |
| `src/sabiroute/api/admin.py` | key handlers: operator-or-tenant auth dependency, tenant scoping, `allowed_providers`/`expires_at` validation, idempotent revoke (if P-S2-13), `GET /api-keys/{key_id}`, list fields; `_issued_response`, `_key_write_actor`, `_record_key_write` unchanged in shape |
| `src/sabiroute/api/tenant_admin.py` | reuse S1 caller resolution and `Capability` checks via one additive helper (no S1 route, cookie, CSRF or response change) |
| `src/sabiroute/routing/router.py` | `evaluate_candidates` gains an optional `allowed_providers: Iterable[str] | None = None`; when non-None, exclude a candidate whose declared tokens do not intersect, reason `provider:<declared>` (P-S2-07/08); default `None` leaves every existing decision byte-identical |
| `src/sabiroute/api/completions.py` | pass the identity's `allowed_providers` to both `evaluate_candidates` call sites (`:1982`, `:2105`); empty result → existing no-candidate error (P-S2-08) |
| `src/sabiroute/security/tenancy_store.py` | only `AUDIT_ACTIONS` additions (if P-S2-18); no other change |
| `src/sabiroute/main.py` | none expected (routes stay in `admin.py`; no new include) — verified at build |
| `tests/test_s2_tenant_scoped_keys.py` | new (P-S2-16) |
| `tests/test_schema_validators.py`, `tests/test_store_migrations.py`, `tests/test_usage_source.py`, `tests/test_s0_account_persistence.py` | fixtures / exact-chain tails updated for `0013` (P-S2-20) |
| `docs/planning/S2_TENANT_KEYS_SCOPE_SPEC.md` | this spec (Status line only at acceptance) |

Not touched: `web/**` (P-S2-19), `PHASE_MAP.md`, `config/config.yaml`, flag defaults, S1 tables, S0 tables, C0 code, Lantern Wave 1/2 files, `.impeccable/config.json`.

## 5. Data model, behaviour, permissions, security boundaries

### 5.1 Auth boundary (P-S2-05)

- **Operator credential** (`require_admin_key`): unchanged on all 37 admin routes. It keeps full access to every key including tenant-owned and legacy NULL-tenant keys.
- **Tenant session**: accepted on the key-lifecycle routes **only when `cloud_account.enabled` is true**. Resolved like every S1 tenant route: `sabi_session` cookie → session digest match, not revoked, idle < 12 h, absolute < 7 d, member active, organisation not archived; `state.tenancy_store` absent → 503 `tenancy_unavailable`; non-GET requires `X-Sabi-Tenant-Request: 1`, missing/wrong → 403 `forbidden` (`csrf_header_required`).
- The tenant path never opens another operator route; the operator credential never impersonates a tenant session (P-S1-01 preserved).
- With `cloud_account.enabled=false` the tenant path is absent (same 401/404 as today); only the operator path exists and behaves byte-identically except for explicitly supplied new optional fields.
- Tenant identity for a key write: `organisation_id` = session organisation; `workspace_id` = body value or the caller's only workspace (PROPOSED: body value required for org roles, defaulted to the caller's workspace grant otherwise); `owner_member_id` = caller's member id on create.

### 5.2 Visibility and role matrix (P-S2-06; `PROPOSED — owner confirmation needed`)

Proposed new `Capability` values: `key:create`, `key:read`, `key:rotate`, `key:revoke`, `key:budget_write`, `key:rate_limit_write`. Scoping rule: **member = own (`owner_member_id == caller`), workspace admin = their workspace, org roles = whole organisation**.

| Action | `org_owner` / `org_admin` | `org_viewer` | `workspace_admin` | `workspace_member` | `workspace_viewer` |
|---|---|---|---|---|---|
| list / detail / usage / budget read / rate-limit read | all keys in org | all keys in org | keys in own workspace | own keys only | deny (403) |
| `POST /admin/api-keys` (create) | any workspace in org | deny | own workspace | own key in own workspace | deny |
| rotate / revoke | any key in org | deny | keys in own workspace | own keys only | deny |
| budget / rate-limit write | any key in org | deny | keys in own workspace | deny | deny |

Operator credential: unrestricted (operator plane, not in this matrix). Cross-tenant key id for a tenant caller: 404 with the same body as an unknown id — never 403 (no existence leak). Key format unchanged (P-S2-04).

### 5.3 `allowed_providers` contract (CR-OD-W7; P-S2-07/08/09; `PROPOSED — owner confirmation needed`)

- `None` = unrestricted (every legacy key, no backfill). Set (non-empty tuple) = fail-closed allowlist.
- Declared tokens of a deployment `d`: `normalise(d.name)`, plus `normalise(d.aggregator)` when non-null, plus `normalise(d.source_type or "first_party")`. An entry matches `d` iff it equals one of those tokens. Never the real upstream behind an aggregator; unknown stays unknown.
- Example with today's config: `sabiroute-openrouter` (`config/config.yaml:201–207`) yields `{"sabiroute-openrouter", "openrouter", "upstream_aggregator"}`; `["openrouter"]` and `["sabiroute-openrouter"]` match it; `["google"]` does not (no live lookup of what OpenRouter serves).
- Validation at issue/rotate: entries are lower-cased and de-duplicated; `[]` is refused; each entry must be in the union of declared tokens of the registered deployments at that moment; unknown → 422 (type per P-S2-14) listing the available declared tokens. A later config change that removes a token does not error: requests are simply refused fail-closed.
- Enforcement: `provider_allowed(key, deployment)` evaluated in `Router.evaluate_candidates` over the candidate list **before** health and selection, with the identity's `allowed_providers` passed in (same shape as C0's `allowed_source_types`); excluded reason `provider:<declared>` (P-S2-08). An empty intersection produces the existing no-candidate typed error — no fabricated fallback. Independent of `source_typing.enabled` (P-S2-09); C0 validates the labels at load even while the filter flag is off.
- Rotate inherits `allowed_providers` unless the rotate body overrides it; the secret-bearing 201 response (`_issued_response`, `admin.py:227–237`) stays secret-only and does not echo it; list/detail reads show it.
- `allowed_models` and `allowed_providers` combine: a request must satisfy both; either refusal keeps its own typed error.

### 5.4 Create / rotate / revoke semantics (P-S2-10/13)

- Create (operator or tenant): optional `allowed_providers`, `expires_at`; tenant columns set from session as in §5.1. Response 201 unchanged (`id`, `project_id`, `name`, `created_at`, `api_key`) — secret shown once.
- Rotate: loads the old key, authorizes the caller against the old key's tenant scope (foreign/unknown/revoked → 404 `key_not_found`), issues the replacement with the same tenant columns and lineage, same `allowed_providers`/`expires_at` unless overridden. Old key ends revoked as today.
- Revoke: authorizes against tenant scope; if P-S2-13 is accepted, an already-revoked visible key returns 200 `{"id", "status": "revoked"}`; unknown/cross-tenant stays 404 `key_not_found`.
- Idempotency: create/rotate are non-idempotent writes as today; revoke is idempotent per P-S2-13.

### 5.5 Expiry and `last_used_at` (P-S2-11/12; `PROPOSED — owner confirmation needed`)

- `expires_at` (UTC, nullable): set on create/rotate; must be strictly in the future (else 422); NULL = never expires. An expired key is **inactive**: `authenticate_api_key` returns `None`, `/v1/*` answers 401 `unauthenticated` with the same body as revoked/unknown (no existence leak). The row is kept; list/detail show `expires_at`. Rotate of an expired key → 404 (inactive), as with revoked keys today.
- `last_used_at` (UTC, nullable): set on successful `/v1/*` authentication at most once per 60 s per key (P-S2-12); a failed touch never denies the request; detail shows it.

### 5.6 Budgets, rate limits, usage

Shapes unchanged (the budget and rate-limit tables stay keyed by `key_id`). Tenant sessions see/write them only for keys in their scope; foreign key id → 404.

### 5.7 Error taxonomy

| Status | Type | When |
|---|---|---|
| 401 | `unauthenticated` | `/v1/*` with revoked, expired, unknown or malformed key (unchanged body) |
| 401 | `unauthenticated` | admin route without any accepted credential (unchanged) |
| 403 | `forbidden` | tenant session without the capability; tenant CSRF header missing |
| 403 | `console_writes_disabled` | console header present with `console.writes_enabled=false` on a key write (unchanged) |
| 404 | `key_not_found` / `not_found` | unknown or cross-tenant key id (same body) |
| 422 | `validation_error` (P-S2-14) | unknown `allowed_providers` token, empty list, past `expires_at`, bad workspace id |
| 503 | `key_store_unavailable` / `tenancy_unavailable` | store absent / tenant store absent |

No 409 is proposed for S2 (no unique-constraint conflicts arise on keys).

### 5.8 Audit (P-S2-18; `PROPOSED — owner confirmation needed`)

- Tenant-session key writes: one `sabiroute_tenant_audit` row each (`key.created`, `key.rotated`, `key.revoked`, `key.budget_updated`, `key.rate_limit_updated` appended to `AUDIT_ACTIONS`), carrying `organisation_id`, `workspace_id`, `actor_member_id`, `target_type="api_key"`, `target_id=key_id`, `request_id`; never the secret, the hash or a prefix.
- Operator/console key writes: unchanged `KeyAuditLog` rows through `_record_key_write`; `_key_write_actor` and `console.writes_enabled` gate untouched; no new `KeyAuditLog` actor value invented.

### 5.9 Tenant isolation and security boundaries

- Every tenant-path lookup is scoped by the session's `organisation_id` before authorization; foreign or unknown id → identical 404.
- `key_hash`, plaintext secrets, and secret prefixes never appear in list/detail/usage responses, logs, tenant audit rows or errors; `api_key` appears only in the 201 create/rotate body.
- No upstream/provider lookup of any kind; `allowed_providers` reads declared C0 labels only.
- Legacy NULL-tenant keys are visible only to the operator credential and behave exactly as today (auth, list, rotate, revoke, budgets, rate limits, usage).
- No flag changes; default config has `cloud_account.enabled=false`, `console.writes_enabled=false`, `source_typing.enabled=false`.

## 6. Schema — revision `0013-wp03-api-key-tenant-extensions` (P-S2-03, P-S2-15; `PROPOSED — owner confirmation needed`)

Appended to `SCHEMA_MIGRATIONS` after `0012-wp02-sessions-and-tenant-audit`. Additive columns on the existing `sabiroute_api_keys` only; no new table, no new index (the three ownership indexes exist from `0011`), no backfill.

| Column | Type | Null | Meaning |
|---|---|---|---|
| `allowed_providers` | `JSON` | yes | NULL = unrestricted; a JSON array of lower-case declared tokens |
| `expires_at` | `DateTime(timezone=True)` | yes | NULL = never expires |
| `last_used_at` | `DateTime(timezone=True)` | yes | NULL = never used |

- Applies on both SQLite and PostgreSQL through the WP-01 pattern (`ALTER TABLE … ADD COLUMN [IF NOT EXISTS]`, inspector-guarded), idempotent re-run recorded once.
- `_REQUIRED_COLUMNS[_API_KEYS.name]` gains the three names; `check_schema` passes; `test_schema_validators.py` fixture DDL and Core inventory gain the three columns.
- **RLS:** none in `0013` (P-S2-15).
- **Downgrade:** no destructive down-migration shipped; reverse SQL in `REVERSE_SQL_0013`, in this order: `ALTER TABLE sabiroute_api_keys DROP COLUMN last_used_at; … DROP COLUMN expires_at; … DROP COLUMN allowed_providers;` (the `0013` row in `sabiroute_schema_versions` is left in place per the WP-01 pattern).

## 7. Tests and acceptance evidence (P-S2-16, P-S2-20; `PROPOSED — owner confirmation needed`)

New `tests/test_s2_tenant_scoped_keys.py`:
- `test_own_workspace_all_visibility_by_role` (matrix §5.2: every route × six roles + operator)
- `test_legacy_null_tenant_keys_behave_as_before`
- `test_key_hash_and_secret_never_in_reads_or_dom` (list/detail/usage/audit/logs; single secret at 201)
- `test_expired_key_refused_401_on_v1`
- `test_cross_tenant_key_id_404` (same body as unknown, across reads and writes)
- `test_tbr14_flag_off_behaviour_unchanged` (operator 37 routes intact; six routes/7 pairs intact; `_key_write_actor` still on the 3 POSTs; console header off → 403)
- `test_allowed_providers_none_is_unrestricted`
- `test_allowed_providers_filters_before_selection_fail_closed` (reason `provider:<declared>`; empty intersection → no-candidate error; no health fallback fabricated)
- `test_allowed_providers_validated_against_c0_declared_identities_at_issue_and_rotate` (decision table over `config/config.yaml` declarations)
- `test_allowed_providers_rejects_unknown_value_422` (and empty list; case-folding)
- `test_allowed_providers_never_uses_real_upstream_identity` (`openrouter` matches, `google` does not)
- `test_allowed_providers_survives_rotate_and_not_in_secret_response`
- `test_revoke_is_idempotent_200_for_visible_key` (if P-S2-13 accepted)
- `test_last_used_at_set_on_auth_and_throttled`
- `test_tenant_key_write_writes_one_tenant_audit_row_without_secret` (if P-S2-18 accepted)
- `test_tenant_routes_absent_or_403_when_cloud_account_disabled`
- `test_operator_admin_key_does_not_open_tenant_path_and_vice_versa`

Also: migration `0013` upgrade x2 + `check_schema` + reverse SQL on SQLite and PostgreSQL; `test_router.py` extended only if a new exclusion reason is asserted; `test_schema_validators.py`, `test_store_migrations.py`, `test_usage_source.py`, `test_s0_account_persistence.py` chain tails to `0013` (P-S2-20); PG opt-in run (`SABIROUTE_TEST_PG_URL`) for `test_store_migrations.py`, `test_s0_account_persistence.py`, `test_fs003_key_lifecycle.py`, `test_s2_tenant_scoped_keys.py`.

Must stay green (collected today): `test_tbr14_console_writes.py` (24), `test_api_key_validation.py` (27), `test_c0_source_typing.py` (15), `test_dashboard_contract.py` (7), `test_phase18_router_selection.py` (11), `test_router.py` (7), `test_s0_account_persistence.py` (20), `test_s1_sessions_and_roles.py` (57), `test_s1_tenant_isolation.py` (5), `test_s1_auth_contract.py` (5), `test_r6_settlement_integrity.py` (6), `test_fs003_key_lifecycle.py` (23), full suite excluding the known pin-drift `test_harness_conformance_r2b.py` (2 known failures only).

Evidence pack (P-S2-16): `artifacts/operation-glasshouse-wp03-s2-<build-date>/` with `COMPLETED_LEDGER.md` (blueprint §6.3 row), focused log, full suite excluding pin-drift, pin-drift check, PG-opt-in log, `0013` upgrade/downgrade proof (SQLite + PostgreSQL), role matrix output, `allowed_providers` decision table listing the declared identities used, TBR-14 regression log, `ruff`, `mypy`.

Gates before reporting complete: focused suites, full pytest (pin-drift noted), PG-opt-in run, `0013` upgrade/downgrade proof, isolation/session-boundary tests, `ruff check src tests`, `mypy src`.

## 8. Out of scope (restated)

S3+; Compass UI / any `web/` change; new flags or flag flips; migrations beyond `0013`; any S1 rewrite; `PATCH /admin/api-keys/{key_id}`; new write routes; wallet/ledger/checkout; BYOK; notifications; privacy/ZDR; analytics; exports; `PHASE_MAP.md`/accepted docs.

## 9. Rollback (P-S2-17; `PROPOSED — owner confirmation needed`)

Additive nullable columns only; legacy behaviour unchanged while flags are off. Production rollback = revert the build; the three columns are harmless to existing code. Dev/test database reverse SQL: `ALTER TABLE sabiroute_api_keys DROP COLUMN last_used_at; ALTER TABLE sabiroute_api_keys DROP COLUMN expires_at; ALTER TABLE sabiroute_api_keys DROP COLUMN allowed_providers;` (PostgreSQL and SQLite 3.53; the `0013` row in `sabiroute_schema_versions` is left in place). No flag was turned on at any point.

## 10. Owner gate (checkboxes) and sign-off choices

- [x] Owner accepts `docs/planning/S2_TENANT_KEYS_SCOPE_SPEC.md` in `docs/planning/APPROVALS.md` and assigns a phase number under AR-OD-A9 (**P-S2-01** — no phase is claimed in this draft).
- [x] WP-02/S1 is COMPLETE and untouched (`APPROVALS.md:1365`); AR-OD-A8 order C0 → WP-01/S0 → WP-02/S1 → **WP-03/S2** → WP-04/S3.
- [x] **P-S2-02** route ceiling: zero new write routes; TBR-14 six unchanged; `GET /admin/api-keys/{key_id}` admitted as a new read (yes/no); `PATCH /admin/api-keys/{key_id}` held.
- [x] **P-S2-05** auth scope: operator credential unchanged; tenant session on key routes only behind `cloud_account.enabled` with CSRF.
- [x] **P-S2-06** tenant role matrix for keys as proposed.
- [x] **P-S2-07 / P-S2-08 / P-S2-09** `allowed_providers`: namespace rule (blueprint P-03), enforcement point and empty-result error, flag independence.
- [x] **P-S2-10 … P-S2-14** request fields, expiry, `last_used_at`, revoke idempotency (yes/no; changes today's second-revoke 404), 422 type.
- [x] **P-S2-15** no RLS in `0013`; **P-S2-16/17/18/19/20** evidence path, rollback, tenant audit actions, no UI, S0 test tail edit.
- [x] Builder does not edit S1/S0/C0/C0 tests, `web/**`, `PHASE_MAP.md`, accepted docs/specs or config beyond the S2 entry and Status line; flags stay false; no write route beyond the §3.3 list; no commit/merge/rebase/push.

**Exact sign-off choices for the owner:** (1) accept this spec and assign the phase; (2) P-S2-02 — include the new read `GET /admin/api-keys/{key_id}` (or defer it), `PATCH` held; (3) P-S2-05 — tenant session on key routes (or operator-only S2); (4) P-S2-07 — the lowercase declared-token namespace incl. `source_type`; (5) P-S2-08 — reason `provider:<declared>` and existing no-candidate error (or 403 `provider_not_allowed`); (6) P-S2-13 — idempotent revoke 200 (or keep 404); (7) P-S2-14 — 422 type `validation_error`; (8) P-S2-15 — no RLS in `0013`; (9) P-S2-16/17/18/19/20 — evidence path, rollback, tenant audit actions, no UI, S0 tail edit.

## 11. Traceability

CR-OD-W7 · CR-OD-U1 · CR-OD-R1 · CR-OD-R5 · CR-OD-M1 · AR-OD-A3 · AR-OD-A5 · AR-OD-A8 · AR-OD-A9 · CR-OD-G1 · CR-OD-G2 · consolidated register §0.1 · readiness matrix WP-03 · blueprint §4.4 (WP-03 / S2) · blueprint §1.6 BE-06 · blueprint §5.3 P-03 · I-11 · I-12 · TBR-14 D-14-A (six mutating routes) · C0 spec §3.1–§3.3 (`config/config.yaml:201–207`) · S0 spec §3–§12 (key ownership columns, `0011`) · S1 spec §3.3, §5.4, §5.9, §10 · S0 ledger `artifacts/operation-glasshouse-wp01-s0-2026-12-22/COMPLETED_LEDGER.md` · S1 ledger `artifacts/operation-glasshouse-wp02-s1-2026-12-22/COMPLETED_LEDGER.md`.

## 12. `[BE-check]` register for S2

| # | Claim to verify at build | How |
|---|---|---|
| S2-a | `ApiKeyRecord` reaches every key read/write path with the new fields, including `_record_values`/`_from_row` and `PostgresApiKeyStore` | grep every `ApiKeyRecord(` construction and `_from_row` caller; tests on both stores |
| S2-b | `resolvable_models` cannot serve as the `allowed_providers` universe (it includes combos and policies) | `api/model_discovery.py:18–25`; use `ProviderRegistry` declared tokens only |
| S2-c | Both `evaluate_candidates` call sites in `completions.py` receive `allowed_providers` (free-pool and main) | inspect `:1982`, `:2105`; a test hitting each path with a restricted key |
| S2-d | `chat.py` and `jobs_admin.py` also call `authenticate_api_key` — expiry and `last_used_at` follow automatically there | `api/chat.py:247–271`, `api/jobs_admin.py:153`; verify the service key is not a tenant key |
| S2-e | `tenancy_store` is not a declared `GatewayState` field (S1 reads it via `getattr`) | `gateway.py:107–175`, `tenant_admin.py:134`; tenant key path uses the same 503 `tenancy_unavailable` rule |
| S2-f | No other test pins the `sabiroute_api_keys` column list or `ApiKeyRecord` field set | grep `sabiroute_api_keys` / `ApiKeyRecord` in `tests/` before editing |
| S2-g | `rotate_api_key` (`keys.py:465–484`) is the only rotation path and copies fields explicitly | update it to carry tenant columns, `allowed_providers`, `expires_at` |
| S2-h | `test_console_sends_no_mutating_request` and the dashboard contract stay green with no `web/` change | run `tests/test_dashboard_contract.py` at build |
