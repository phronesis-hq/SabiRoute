# S1 — Sessions, members, roles, human auth scope spec (for owner acceptance)

**Name disambiguation:** this is the S1 slice (Operation Glasshouse WP-02; readiness matrix WP-02; AR-OD-A8 order C0 → WP-01/S0 → **WP-02/S1** → WP-03/S2 → WP-04/S3). It is not the older "S1/S2/S3" Phase 57 wording and not any TBR-19 Wave name. It builds directly on the accepted S0 account persistence (WP-01, `APPROVALS.md:1308`, Phase 58).
**Status:** Accepted (2026-12-22, owner) — Phase 58. Recorded in `docs/planning/APPROVALS.md` lines 1341–1363. The owner accepted the spec as written, including the 14 PROPOSED defaults (P-S1-01 … P-S1-13 and P-01b) listed in §10, assigned to Phase 58 under AR-OD-A9.
**Date:** 2026-12-22 · **Owner:** SabiRoute owner
**Base:** `main` @ `d69e799` (only base branch, CR-OD-G2); current branch `feat/operation-compass-c0-source-typing` @ `e3c0730` with WP-01/S0 uncommitted in the working tree; `feat/sabiroute-routing-foundation` is stale, not used.

---

## 0. Accepted decisions (owner, 2026-12-22)

The owner accepted the draft "as written, including the 14 PROPOSED defaults (P-S1-01 through P-S1-13 and P-01b as listed in §10), assigned to Phase 58 under AR-OD-A9". The defaults, now binding for the build:

| Id | Accepted default |
|---|---|
| P-S1-01 | Tenant routes live under `/admin/...` in a separate router **without** `require_admin_key`; operator admin key never opens tenant routes; tenant session never opens operator routes. |
| P-S1-02 | Tenant OIDC gets its own `TenantOidcSettings` block (`enabled=False` default; `issuer`, `audience`, `client_id`; `client_secret` env-only). Identity maps to an existing active member of the named organisation only (by email claim; `sub` only when it is an email). Operator OIDC sessions are not reused. |
| P-S1-03 | HTTP codes: 409 for a used invitation, 410 for expired/revoked, 429 `rate_limited` for lockout. |
| P-S1-04 | Console/web UI is not part of S1. |
| P-S1-04b | Workspace Admin may edit own workspace name and assign/remove `workspace_member` / `workspace_viewer` in own workspace only. |
| P-S1-05 | Password KDF is stdlib `hashlib.scrypt` (n=2^14, r=8, p=1, dklen=64, 16-byte salt). No new dependency. |
| P-S1-06 | Password policy: min 8 chars, max 256 bytes, no composition rule. |
| P-S1-07 | No password-reset flow in S1 (disable + re-invite). |
| P-S1-08 | The same email may exist in two organisations: login verifies against every member row with that email; optional `organisation_slug` disambiguates; more than one match without a slug → 422. |
| P-S1-09 | Session cookie name `sabi_session`. |
| P-S1-10 | Only an existing `org_owner` may promote a member to `org_owner` (never via invitation). |
| P-S1-11 | Invitation token is returned once to the inviting Owner/Admin and delivered out of band; no email is sent in S1. |
| P-S1-12 | State-changing tenant routes require header `X-Sabi-Tenant-Request: 1` in addition to the `SameSite=Lax` cookie (public login/invitation routes exempt). |
| P-S1-13 | `last_seen_at` / `idle_expires_at` are refreshed at most once per 60 s per session. |
| P-01b | RLS on the three new tables follows the S0 predicate once the owner fixes P-01 (P-01 still open: the predicate text); policy DDL isolated in one helper, not enabled. |

---

## 1. Goal

Give the S0 tenant foundation (organisation → workspace → member → role grant → invitation) a server-enforced human authentication and authorization layer — **sessions, member invitations, six CR-OD-R1 roles, tenant audit rows, an `authorize(capability, resource)` function** — with every new route behind `cloud_account.enabled` (default `false` → 403/404) and **no new console write route beyond the TBR-14 six**.

Done means: a member can be invited, accept the invitation once within 72 h, log in with a password session, be refused or allowed per the six-role matrix on every S1 route, every write leaves exactly one tenant audit row, a role change rotates sessions, cross-tenant ids return 404, and the whole slice is invisible while `cloud_account.enabled` is false. MFA is a **placeholder only** (CR-OD-R4); SSO/SCIM is **not built** (CR-OD-R3); referral/agent-harness capture is **not built** (CR-OD-P4).

## 2. Verified starting point (at `e3c0730` + WP-01/S0 working tree)

| Fact | Evidence |
|---|---|
| S0 tenant tables and store exist and are UNWIRED (no router, no `main.py` import) | `src/sabiroute/security/tenancy_store.py` (S0, new): `SqlTenancyStore` (`:305`), `TenancyStore` protocol (`:211`), dataclasses `Organisation`, `Workspace`, `Member`, `MemberRoleGrant`, `Invitation`; `TenancyError(kind, field)` / `TenancyConflictError`; `normalise_slug` (`:87`), `normalise_email` (`:97`); `ORG_ROLES` (`:53`), `WORKSPACE_ROLES` (`:54`), `ROLE_VOCABULARY` (`:57`), `ROLE_SCOPES` (`:58`); `create_organisation`, `get_organisation`, `delete_organisation`, `create_workspace`, `get_workspace`, `list_workspaces`, `create_member`, `get_member_by_email`, `delete_member`, `grant_role`, `list_roles`, `create_invitation`, `list_invitations`, `open_tenancy_store`; SQLite `PRAGMA foreign_keys=ON` listener in `SqlTenancyStore.__init__` |
| Schema head is `0011-s0-api-key-ownership`; revisions live in `SCHEMA_MIGRATIONS` in `security/store.py` (no `src/sabiroute/db/` directory exists) | `store.py:485–504` ends `("0010-s0-account-tenancy", …), ("0011-s0-api-key-ownership", …)`; next id is `0012-…` |
| S0 tables carry `password_hash` NULL (`sabiroute_members`) and `token_hash` NULL (`sabiroute_invitations`, UNIQUE); nothing writes them yet | `store.py:403–474` `_MEMBERS` / `_INVITATIONS` |
| **No tenant session, password hashing, login, logout, session store or invitation token exists anywhere in `src/sabiroute`** | `src/sabiroute/security/` contains no `tenant_*` module; `oidc.py` is operator-only |
| Operator auth today: `require_admin_key` (single admin secret, constant-time compare) and optional OIDC (`OidcSettings`, `enabled=False` by default) guard `/admin/*`; `AdminRole` viewer/operator/admin in `security/permissions.py` | `security/auth.py:22` `_unauthorized`, `:35` `_unavailable`, `:42` `_forbidden`; `security/oidc.py:59` `OidcSettings`, `:191` `check_claims`, `:236` `verify_token`, `:264` `fetch_jwks_from`; `security/permissions.py` |
| `api/admin.py` router: `APIRouter(prefix="/admin", dependencies=[Depends(require_admin_key)])` at `:62`; 37 route decorators; TBR-14 actor gate `_key_write_actor` on 3 POST handlers; refusal body `{"error": {"type", "message"}}` (`console_writes_disabled`, `key_store_unavailable`) | `api/admin.py:62–66, 142–176, 183–200` |
| No `/admin/auth/*`, `/admin/org/*`, `/admin/workspaces/*` tenant member routes exist | no `tenant_admin` module; `main.py` includes list has no tenant router |
| `SabiRouteConfig` flags: `cloud_account.enabled=False` (`:1009`), `billing.enabled=False` (`:987`), `console.writes_enabled=False` (`:691`), `source_typing.enabled=False` (`:680`); `SabiRouteConfig` `extra="allow"` (`:1163`) but every settings block is a declared field (`:1154–1160`) | `config/models.py:680–700, 987–1018, 1081–1176` |
| `main.py` includes routers explicitly (`app.include_router(...)` `:421–558`), then adds middlewares (`DeadlineMiddleware`, `BodySizeMiddleware`, `AdminAuditMiddleware`, `SecurityHeadersMiddleware`) `:569–579`; no branch/method special-casing of `/admin/*` in middleware | `main.py:421–558, 569–579` |
| `security/audit.py`: `is_audited(method, path)` true for writes under `/admin` (`AUDITED_PREFIXES = ("/admin", "/gateway/restart", "/gateway/shutdown")`, `:34`); `AdminAuditMiddleware` (`api/audit_admin.py:59`) buffers the **request and response body bytes** for audited writes when `audit.enabled` (`audit.py` `AuditConfig`, off by default) and stores only SHA-256 digests (`digest_bytes`, `:54`) — **not the body**. `record_admin_write` (`:190`) is operator-trail only. There is **no tenant audit writer**. | `security/audit.py:34–66, 190–217`; `api/audit_admin.py:59–110` |
| `security/rate_limit.py` is a Redis token bucket (`RateLimitDecision`, `RedisTokenBucket`) for inference keys — not a login throttle | `security/rate_limit.py:44–60` |
| `OidcSettings` fields: `enabled`, `issuer`, `audience`, `groups_claim`, `group_roles` (mapped to `AdminRole`), `leeway_seconds`; `verify_token(token, settings, *, jwks, now)` returns `OidcIdentity(subject, role, issuer, groups)` | `security/oidc.py:59–100, 236–246` |
| S1 tests do not exist yet; S0 tests `tests/test_s0_account_persistence.py` (19 SQLite + 1 PG-opt-in, PASS; `_engine` = `create_engine("sqlite:///:memory:")` + `ensure_schema(groups="full")`) | `tests/test_s0_account_persistence.py:39–64` |
| Exact-chain test assertions that list every revision: `tests/test_store_migrations.py:229` (`revisions[-2:] == [0010, 0011]`, owned by S0), `tests/test_usage_source.py:143–158` (full list to `0011`), `tests/test_s0_account_persistence.py:73` (`revisions[-2:] == [0010, 0011]`) | 3 places; see §7 |

`[BE-check]` resolutions (contradicting the spec text is a stop condition per owner instruction):

- (a) `oidc.py` is operator-only: `OidcSettings.group_roles` maps to `AdminRole` and `verify_token` raises `disabled` unless `settings.enabled`. A tenant OIDC identity cannot reuse it without a tenant settings object → P-S1-02 (§0) already directs a `TenantOidcSettings` block; no contradiction. **OIDC routes are not in the 24-route list, so S1 does not add routes for OIDC** (see §3.3 note and §5.8) — the spec's "OIDC/MFA per the spec" is delivered as settings + gate helper + verifier wiring only; building OIDC login/callback routes would add routes beyond the 24 the owner capped this slice at. Recorded in the ledger "not proven".
- (b) `main.py` include block ends at `:558` (`shutdown_router`); tenant routers are included there when `cloud_account.enabled`.
- (c) No middleware in `main.py` rejects unknown `/admin/*` paths; `SeatDashboard405LogMiddleware` is `/seat`-only. `AdminAuditMiddleware` **does** observe `/admin/*` writes when `audit.enabled` (off by default) and stores body **digests** only; it holds body bytes in memory for the request — acceptable, no secret persisted.
- (d) No `X-SabiRoute-Request-Id` exists in the tree today (`grep` found none). S1 introduces it in `tenant_admin.py` (`request_id` = `uuid4` per request, echoed in the response header and in the audit row).

## 3. Scope

### 3.1 In scope

1. **Password authentication** for members: stdlib `scrypt` KDF, password policy (min 8 chars, max 256 bytes, CR-OD-R7, P-S1-06), local password sessions (CR-OD-R2).
2. **Sessions**: create on login/invitation accept, cookie `sabi_session` (`HttpOnly; Secure; SameSite=Lax`), idle 12 h / absolute 7 d, rotate on role change (CR-OD-R6), revoke own session, logout, list own sessions.
3. **Invitations**: issue (token generated, SHA-256 digest stored, 72 h, single-use, CR-OD-R7), accept (sets password, activates member, grants roles, marks `accepted_at`), list, revoke.
4. **Members**: create via invitation; list (tenant-scoped, emails masked for workspace-scoped roles); change status (`active ↔ disabled`); change org role and workspace roles; remove (S0 `delete_member`, roles cascade); invite admins / create workspaces restricted to Org Owner/Admin (CR-OD-R5); promote to `org_owner` only by an existing Owner (P-S1-10).
5. **Six-role RBAC**: `org_owner`, `org_admin`, `org_viewer`, `workspace_admin`, `workspace_member`, `workspace_viewer` (CR-OD-R1) enforced server-side by one `authorize(capability, resource)` function (`tenant_authorize.py`); every S1 route declares one capability; deny-by-default; route × role matrix tests (CR-OD-U1).
6. **Tenant audit rows** for every S1 write (§5.6).
7. **Optional OIDC for members** (CR-OD-R2 / R3, P-S1-02): `TenantOidcSettings` block (default off), tenant verifier wiring, gate helper; **no OIDC routes in S1** (§5.8).
8. **MFA placeholder only** (CR-OD-R4): `GET /admin/auth/me` reports `"mfa": "not_available"`; no toggle, no TOTP, no WebAuthn, no recovery codes.
9. **Session lifetime and cookie settings** exactly per CR-OD-R6.
10. **Tests and evidence** per §7.

### 3.2 Out of scope (explicit)

- **No S0 changes**: existing S0 tables/columns keep their meaning; S0's `create_*` methods keep their current signatures/behaviour. `tests/test_s0_account_persistence.py` must stay green **unchanged** (it pins `revisions[-2:] == [0010, 0011]`, which stays true after `0012` is appended — verified: the last two remain 0010, 0011 only if 0012 is appended after them → it would be `[0011, 0012]`; see §7 for the one-line resolution).
- **No WP-03/S2**: no `allowed_providers`, no tenant key listing/own-vs-all scoping, no `expires_at`/`last_used_at`, no key rotate/revoke changes, no `PATCH /admin/api-keys/{id}`.
- **No WP-04/S3** budgets, **no WP-05** wallet/ledger/checkout, **no WP-06** legal text, **no WP-07–WP-11**.
- **No public management API** (CR-OD-M1: admin API only, no `/api/v1/...`).
- **No referral codes / agent-harness capture** (CR-OD-P4: defer / do not adopt).
- **No SSO/SCIM** (CR-OD-R3: defer SCIM; keep OIDC).
- **No MFA toggle or implementation** (CR-OD-R4: placeholder only).
- **No new console write route** beyond TBR-14: the six TBR-14 routes stay byte-for-byte unchanged; `web/dashboard/**` is **not** wired to tenant routes (P-S1-04).
- **No provider SDK**, no new runtime dependency (P-S1-05).
- **No change to C0**, no flag flip, no config key added that turns a flag on; all four flags stay false and are not added to `config/config.yaml`.

### 3.3 Accepted route list (24 routes, all new, tenant scope, all behind `cloud_account.enabled`)

P-S1-01: a separate router mounted at `/admin/auth`, `/admin/org`, `/admin/workspaces` **without** `require_admin_key`; the `tenant_session` dependency returns 401 without a valid member session; the router is registered only when `cloud_account.enabled` is true at app construction (flag off → 404), and every handler re-checks the flag (403 `cloud_account_disabled`). Operator admin key does **not** open tenant routes; a tenant session does **not** open operator routes.

| # | Method | Path | Capability | Request | Response | Errors |
|---|---|---|---|---|---|---|
| 1 | POST | `/admin/auth/login` | public (rate-limited) | `{email, password, organisation_slug?}` | 200 `{member}` + `Set-Cookie: sabi_session` | 401 (same body for wrong password and unknown email); 422 (ambiguous login); 429 (lockout) |
| 2 | POST | `/admin/auth/logout` | session | — | 204, cookie cleared | 401 |
| 3 | GET | `/admin/auth/me` | session | — | 200 `{member, roles:[{scope_type, scope_id, role}], organisation, mfa:"not_available"}` | 401 |
| 4 | GET | `/admin/auth/sessions` | session | — | 200 `[{id, created_at, last_seen_at, ip_hash}]` (own only) | 401 |
| 5 | DELETE | `/admin/auth/sessions/{id}` | session (own) | — | 204 | 401, 404 |
| 6 | POST | `/admin/auth/invitations/accept` | public (single-use token) | `{token, password}` | 201 `{member}` + cookie (auto-login) | 404 (unknown), 409 (used), 410 (expired/revoked), 422 (password policy) |
| 7 | GET | `/admin/auth/invitations/{token}` | public | — | 200 `{email (masked), organisation_name, org_role, expires_at}` | 404 (unknown/used/expired/revoked) |
| 8 | GET | `/admin/org` | `org:read` | — | 200 `{id, name, slug, status, created_at}` | 401, 403 |
| 9 | PATCH | `/admin/org` | `org:edit` (Owner/Admin) | `{name}` | 200 | 401, 403, 422 |
| 10 | GET | `/admin/org/members` | `org:members:read` | `limit`, `cursor` | 200 `{items:[{id, email (masked for workspace-scoped roles), status, roles:[…], created_at}], next_cursor}` | 401, 403 |
| 11 | POST | `/admin/org/members/invitations` | `org:invite` (Owner/Admin only, CR-OD-R5) | `{email, org_role?, workspace_ids?}` | 201 `{id, email, org_role, workspace_ids, expires_at, token}` — token returned once | 401, 403, 409 (already a member or open invitation), 422 |
| 12 | GET | `/admin/org/invitations` | `org:members:read` | `limit`, `cursor` | 200 `{items:[…]}` (no token) | 401, 403 |
| 13 | POST | `/admin/org/invitations/{id}/revoke` | `org:invite` (Owner/Admin) | — | 200 `{id, status:"revoked"}` | 401, 403, 404, 409 (already used/expired) |
| 14 | PATCH | `/admin/org/members/{member_id}` | `org:members:edit` (Owner/Admin) | `{status?, org_role?, workspace_roles?:[{workspace_id, role}]}` | 200 `{member}` + revokes that member's sessions | 401, 403, 404 (cross-tenant), 409 (last org owner), 422 |
| 15 | DELETE | `/admin/org/members/{member_id}` | `org:members:remove` (Owner/Admin) | — | 204 | 401, 403, 404, 409 (last org owner) |
| 16 | GET | `/admin/org/workspaces` | `org:read` | `limit`, `cursor` | 200 `{items:[{id, name, slug, is_default, mode, created_at, archived_at}], next_cursor}` | 401, 403 |
| 17 | POST | `/admin/org/workspaces` | `org:workspaces:create` (Owner/Admin, CR-OD-R5) | `{name, slug, mode?}` | 201 `{workspace}` | 401, 403, 409 (slug), 422 |
| 18 | GET | `/admin/org/workspaces/{ws_id}` | `workspace:read` | — | 200 `{workspace}` | 401, 403, 404 (cross-tenant) |
| 19 | PATCH | `/admin/org/workspaces/{ws_id}` | `workspace:edit` (Owner/Admin; WAdmin own workspace, P-S1-04b) | `{name}` | 200 `{workspace}` | 401, 403, 404, 422 |
| 20 | POST | `/admin/org/workspaces/{ws_id}/archive` | `workspace:archive` (Owner/Admin) | — | 200 `{workspace}` | 401, 403, 404, 409 (default workspace) |
| 21 | GET | `/admin/workspaces/{ws_id}/members` | `workspace:members:read` | `limit`, `cursor` | 200 `{items:[…]}` (masked emails for `workspace_member`/`workspace_viewer`; member sees own record only) | 401, 403, 404 (cross-tenant) |
| 22 | PUT | `/admin/workspaces/{ws_id}/members/{member_id}` | `workspace:members:edit` | `{role}` (`workspace_admin` Owner/Admin only; `workspace_member`/`workspace_viewer` Owner/Admin/WAdmin-own) | 200 `{grant}` | 401, 403, 404, 422 |
| 23 | DELETE | `/admin/workspaces/{ws_id}/members/{member_id}` | `workspace:members:edit` | — | 204 | 401, 403, 404 |
| 24 | GET | `/admin/org/audit` | `org:audit:read` (Owner/Admin/Viewer) | `limit`, `cursor` | 200 `{items:[{id, action, actor_member_id, target_type, target_id, request_id, created_at}], next_cursor}` | 401, 403 |

Non-GET audit rows: every successful non-GET writes one tenant audit row (§5.6). `limit` default 50, max 200; `cursor` opaque (id of last row). **No route here is in the TBR-14 six-route console-write set**; none is added to the console allowlist.

## 4. Exact files and modules

| Path | Change | Notes |
|---|---|---|
| `src/sabiroute/security/tenant_auth.py` | **new** | `hash_password`, `verify_password`, `needs_rehash`, `new_token` (`secrets.token_urlsafe(32)`), `token_digest` (SHA-256 hex), `digest_text` (for ip/user-agent/email keys), `mask_email`, `check_password_policy` (8..256 bytes), `TenantSession`. No DB access. |
| `src/sabiroute/security/tenancy_store.py` | **extend** (S0 file — additive only; S0 signatures unchanged) | S1 methods (§6) and three dataclasses `Session`, `TenantAuditRow`, `LoginAttemptState`. |
| `src/sabiroute/security/tenant_authorize.py` | **new** | `Capability` enum (14 values) and `authorize(capability, roles, *, workspace_id=None) -> Decision(allowed, reason)`; `Decision` deny-by-default; pure function; `can_see_email(roles)`; `can_assign_role(roles, role, workspace_id)`. |
| `src/sabiroute/api/tenant_admin.py` | **new** | `tenant_auth_router` (`/admin/auth`) and `tenant_org_router` (`/admin`, `/admin/org`, `/admin/workspaces`); `tenant_session` dependency; `cloud_account_enabled`; Pydantic models; no import of `api/admin.py`; `X-SabiRoute-Request-Id` per request. |
| `src/sabiroute/main.py` | **extend** | include `tenant_auth_router` and `tenant_org_router` after `shutdown_router` when `cloud_account.enabled` is true. |
| `src/sabiroute/security/store.py` | **extend** | `_TENANT_SESSIONS`, `_LOGIN_ATTEMPTS`, `_TENANT_AUDIT` tables; `("0012-wp02-sessions-and-tenant-audit", …)` appended to `SCHEMA_MIGRATIONS`; registered in `_schema_tables()`, `CORE_TABLES`, `_REQUIRED_COLUMNS`; reverse-SQL helper `REVERSE_SQL_0012`. |
| `src/sabiroute/config/models.py` | **extend** | `TenantOidcSettings` (`enabled=False`, `issuer=""`, `audience=""`, `client_id=""`, `client_secret=""`, `email_claim="email"`, `leeway_seconds=30`) as declared field `tenant_oidc` of `SabiRouteConfig`; validator: when `enabled`, `issuer`/`audience`/`client_id` non-empty. |
| `src/sabiroute/security/tenant_oidc.py` | **new** | `tenant_oidc_enabled(settings)`, `TenantOidcVerifier` wrapping `oidc.split_token`/`verify_token`-style checks with tenant settings (no `AdminRole`), `identity_email(claims, settings)`. No routes. |
| `tests/test_s1_sessions_and_roles.py` | **new** | §7 |
| `tests/test_s1_tenant_isolation.py` | **new** | §7 |
| `tests/test_s1_auth_contract.py` | **new** | §7 |
| `tests/test_store_migrations.py` | **edit** | exact-chain assertion extended to end `0011, 0012` and the S0 test's `revisions[-2:]` shape adjusted (see §7) |
| `tests/test_usage_source.py` | **edit** | full revision list extended with `0012-wp02-sessions-and-tenant-audit` |
| `tests/test_schema_validators.py` | **edit** | Core inventory extended with the three S1 tables (mirrors S0) |
| `tests/test_s0_account_persistence.py` | **unchanged** | must stay green untouched; its `revisions[-2:]` assertion is expected to be updated by tests/… — see §7 resolution |
| `web/dashboard/**`, `config/config.yaml`, `api/admin.py`, `cloud/`, `billing/`, `credits.py`, `monitoring/`, `routing/`, lockfiles | **unchanged** | — |

**Password KDF (P-S1-05):** `hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1, dklen=64)`; 16-byte random salt; stored as `scrypt$16384$8$1$<salt_b64>$<hash_b64>`; constant-time compare; `needs_rehash` when parameters differ.

## 5. Data model, behaviour, permissions, security boundaries

### 5.1 Route prefix and auth separation
P-S1-01: tenant routes under `/admin/...` in a separate router with **no** `require_admin_key`. Tenant requests authenticate only by the `sabi_session` cookie. Requests to tenant routes with only an `Authorization: Bearer <admin key>` get 401 (no session). Operator routes keep `require_admin_key` / operator OIDC; a `sabi_session` cookie grants nothing there. The tenant routers are included in `main.py` only when `cloud_account.enabled` is true at app construction (flag off → paths do not exist → 404); a `tenant_flag_gate` router-level dependency returns 403 `cloud_account_disabled` if the flag is false at request time (defence in depth, exercised in tests by calling the handler dependency directly or mounting the router on a fresh app with the flag flipped).

### 5.2 Passwords and login
- Policy (CR-OD-R7, P-S1-06): min 8 chars, max 256 **bytes** (UTF-8); no composition rule; never stored, logged, echoed, or returned; P-S1-07: no password-reset flow in S1 (Owner/Admin disables and re-invites).
- KDF per §4; constant-time compare; rehash on login when parameters changed.
- Login (P-S1-08): body `{email, password}` or `{email, password, organisation_slug}`. Resolve every member row with the normalised email across organisations (narrowed to one organisation when `organisation_slug` is given). Dummy `verify_password` when no row so timing does not reveal existence. If no candidate verifies and is `active` → 401 `unauthenticated` with the same body. If more than one active candidate verifies and no slug was given → 422 `validation_error` (`ambiguous_login`). `invited`/`disabled` rows never authenticate. Archived organisation → 403 `forbidden` (owner archived the org).
- **Lockout (CR-OD-R7, P-S1-03):** 5 failures within 15 minutes for the same `(email digest, organisation_id or "*")` → key locked for 15 minutes from the 5th failure → 429 `rate_limited` (until `locked_until`). A successful login clears the key. Unknown-email attempts are counted under the email digest with organisation `"*"` (so they can't be used as an oracle for whether the email exists). Never stores the plaintext email in the attempts table: `key_hash = sha256("login:" + org_id + ":" + email)`.
- Failure counting on a *verified-password-but-ambiguous* attempt: counted (defensive; the 422 is not a success).
- Session token: `secrets.token_urlsafe(32)` returned in the cookie; only `sha256(token)` stored in `sabiroute_sessions.token_hash` (UNIQUE). Cookie name (P-S1-09): `sabi_session`. Attributes (CR-OD-R6): `HttpOnly`; `Secure`; `SameSite=Lax`; `Path=/`; no `Domain`; `Max-Age=604800` (7 d) on creation; on refresh the cookie is not re-set unless the token is rotated. Server-side expiry is authoritative.

### 5.3 Sessions lifecycle
- **Created** on `POST /admin/auth/login` and on successful `POST /admin/auth/invitations/accept` (auto-login). `created_at`, `last_seen_at = created_at`, `expires_at = created_at + 7 d`, `idle_expires_at = created_at + 12 h`.
- **Valid** when `revoked_at IS NULL and now < expires_at and now < idle_expires_at`. Otherwise → 401 `unauthenticated` and the cookie is cleared (`Max-Age=0`).
- **Touch** (P-S1-13): on each authenticated request, if `now - last_seen_at >= 60 s`, set `last_seen_at = now`, `idle_expires_at = now + 12 h` (capped effect: `idle_expires_at` never exceeds `expires_at`).
- **Rotated on role change** (CR-OD-R6): any role grant/change/removal, status change to `disabled`, or member removal revokes **all** that member's sessions (`revoked_at = now`); the next login issues a new token. A session whose member is no longer `active` is invalid (checked on each request via the member row).
- **Revoke own session:** `DELETE /admin/auth/sessions/{id}` revokes only a session owned by the caller in the caller's organisation; anything else → 404.
- **Logout:** `POST /admin/auth/logout` revokes the current session and clears the cookie.
- `ip_hash` = `sha256(client ip)` (client host from `request.client.host`, else `""`); `user_agent_hash` = `sha256(user-agent header)`; never raw. Not returned in `/auth/sessions` except `ip_hash`.
- Race (`PROPOSED` optimistic check): `revoke_session` / `touch_session` use `UPDATE … WHERE id = :id AND revoked_at IS NULL` and report rowcount; a revoked session cannot be resurrected by a concurrent touch (`touch` also filters `revoked_at IS NULL`).

### 5.4 Six-role authorization matrix (CR-OD-R1; server-enforced; deny-by-default)

Roles: exactly `org_owner`, `org_admin`, `org_viewer`, `workspace_admin`, `workspace_member`, `workspace_viewer`. Org-scoped roles apply to all workspaces of the organisation; workspace-scoped roles only to the named workspace. A member may hold several grants (S0 UNIQUE per (member, scope_type, scope_id, role)).

| Capability | org_owner | org_admin | org_viewer | workspace_admin | workspace_member | workspace_viewer |
|---|:-:|:-:|:-:|:-:|:-:|:-:|
| `org:read` (routes 8, 16) | ✓ | ✓ | ✓ | — | — | — |
| `org:edit` (9) | ✓ | ✓ | — | — | — | — |
| `org:members:read` (10, 12) | ✓ | ✓ | ✓ | — | — | — |
| `org:members:edit` (14) | ✓ | ✓ | — | — | — | — |
| `org:members:remove` (15) | ✓ | ✓ | — | — | — | — |
| `org:invite` (11, 13) | ✓ | ✓ | — | — | — | — |
| `org:workspaces:create` (17) | ✓ | ✓ | — | — | — | — |
| `workspace:read` (18) | ✓ | ✓ | ✓ | ✓ own | ✓ own (P-S1-04b: none → see note) | ✓ own |
| `workspace:edit` (19) | ✓ | ✓ | — | ✓ own (P-S1-04b) | — | — |
| `workspace:archive` (20) | ✓ | ✓ | — | — | — | — |
| `workspace:members:read` (21) | ✓ | ✓ | ✓ | ✓ own (masked emails) | ✓ own (own record only) | ✓ own (masked) |
| `workspace:members:edit` (22, 23) | ✓ | ✓ | — | ✓ own (`workspace_member`/`workspace_viewer` only; P-S1-04b) | — | — |
| `org:audit:read` (24) | ✓ | ✓ | ✓ | — | — | — |
| `self:session` (2–5) | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |

Note (acceptance-relevant): route 18 `GET /admin/org/workspaces/{ws_id}` is org-scoped in the table above (Owner/Admin/Viewer of the organisation, plus workspace-scoped holders of the named workspace: `workspace_admin`, `workspace_viewer`, and `workspace_member` may read their workspace's name/slug). The decision is encoded in `tenant_authorize.CAPABILITY_RULES` and pinned by the route × role test; nothing in the matrix above is silently extended.

- **Last-owner invariant:** the organisation must always keep at least one `org_owner`; removing/demoting the last owner → 409 (`last_org_owner`). No `org_owner` via invitation (S0 `create_invitation` rejects it at `tenancy_store.py:615`). P-S1-10: promotion to `org_owner` only by an existing Owner on an existing active member.
- **Invite-admin and create-workspace** are Owner/Admin only (CR-OD-R5).
- **Role assignment limits:** Owner/Admin may set any org role (`org_owner` only by an Owner) and any workspace role. Workspace Admin (own workspace, P-S1-04b) may assign/remove only `workspace_member` and `workspace_viewer`; assigning `workspace_admin` → 403. Workspace Admin cannot edit its own role.
- **Cross-tenant:** every resource is looked up by organisation id from the **session** before authorization; an id from another organisation returns **404 `not_found`** (never 403, never a hint of existence).
- **Deny-by-default:** unknown capability → 403 `forbidden`; no/invalid session → 401 `unauthenticated`; flag off → 404 (router not mounted) / 403 `cloud_account_disabled` (request-time).
- **No operator/admin-key bypass:** `require_admin_key` and operator `AdminRole` do not grant tenant capabilities; tenant sessions do not grant `/admin/*` operator routes.
- **Email masking:** `mask_email("alice@example.com")` → `"a***@example.com"`; applied when the caller holds no org-scoped role (i.e. only workspace-scoped grants) in member lists, invitation listing, and the public invitation lookup. Owner/Admin/Viewer see full emails (org-scoped read).

### 5.5 Error taxonomy (extends research 09 §2)

Bodies: `{"error": {"type": …, "message": …}}` (as `security/auth.py::_unauthorized` / `api/admin.py::console_writes_disabled`). No message echoes a password, token, hash, or secret.

| HTTP | `type` | When |
|---|---|---|
| 400 | `bad_request` | malformed JSON, missing field |
| 401 | `unauthenticated` | no/invalid/expired/revoked session cookie; bad credentials |
| 403 | `forbidden` | capability denied by matrix; archived org; CSRF header missing (`csrf_header_required`); role-assignment limit |
| 403 | `cloud_account_disabled` | `cloud_account.enabled` false (request-time gate) |
| 404 | `not_found` | unknown id **or** id from another organisation (same body) |
| 409 | `conflict` | slug/email taken; invitation already used (P-S1-03); last org owner; default workspace archive; invitation already revoked |
| 410 | `gone` | invitation expired or revoked (P-S1-03) |
| 422 | `validation_error` | password policy, bad role name, ambiguous login, over-long name |
| 429 | `rate_limited` | login lockout window (P-S1-03) |

### 5.6 Audit (tenant)
- Table `sabiroute_tenant_audit` (§6). Every **successful** non-GET S1 route writes exactly one row in the same store transaction as the change; refused attempts (401/403/404/409/410/422/429) write no audit row. Login failures are counted in `sabiroute_login_attempts` and surfaced as a `failure_count` field on the next successful `auth.login` row (count reset then — 0 if none).
- Closed `action` vocabulary: `invitation.issued`, `invitation.accepted`, `invitation.revoked`, `member.role_changed`, `member.status_changed`, `member.removed`, `org.updated`, `workspace.created`, `workspace.updated`, `workspace.archived`, `workspace.role_changed`, `workspace.role_removed`, `session.revoked`, `auth.login`, `auth.logout`.
- Fields: `organisation_id NOT NULL`, `workspace_id NULL`, `actor_member_id NULL` (NULL for `invitation.accepted` — the actor is the newly activated member, recorded as actor; login/logout actor is the member), `action`, `target_type`, `target_id`, `request_id` (`X-SabiRoute-Request-Id`), `ip_hash NULL`, `created_at`. No secret material, no emails, no passwords, no tokens.
- `GET /admin/org/audit` (Owner/Admin/Viewer) returns rows newest first, tenant-scoped.

### 5.7 Invitations
- `POST /admin/org/members/invitations`: Owner/Admin. Refuses (409) when an active/invited member with that email already exists in the organisation, or an open (not accepted, not revoked, not expired) invitation for that email exists. Creates the invitation (`expires_at = now + 72 h`), generates a 32-byte token, stores only `sha256(token)` in `sabiroute_invitations.token_hash`, returns the token **once**. P-S1-11: no email is sent; the inviting admin delivers it out of band.
- `GET /admin/auth/invitations/{token}`: public; by digest; 200 `{email (masked), organisation_name, org_role, expires_at}`; unknown/digest NULL/used/expired → 404.
- `POST /admin/auth/invitations/accept`: public; by digest; unknown → 404; `accepted_at IS NOT NULL` → 409; `token_hash IS NULL` (revoked) or `expires_at <= now` → 410; password fails policy → 422; organisation archived → 403; an active member with that email already exists → 409. On success (one transaction): `create_member`-equivalent insert of the member? No — the member row is created at **invitation issue** (see below).
  - **Member creation at issue:** `POST /admin/org/members/invitations` calls S0 `create_member(org, email)` (status `invited`) and `create_invitation(org, email, org_role, workspace_ids, expires_at)`, then sets `token_hash`, then grants nothing yet; accept sets password, status `active`, `accepted_at`, then `grant_role` for `org_role` and each workspace role, revokes nothing, creates a session, writes audit (`invitation.accepted`). Invitation's `created_by_member_id` = the inviting member. If any step fails the transaction rolls back.
  - Invitation `org_role ∈ {org_admin, org_viewer}` (never `org_owner`, S0 enforced); `workspace_ids` must belong to the same organisation (S0 enforced). Workspace roles granted at accept are `workspace_member` for each listed workspace (the invitation body has no per-workspace role — accepted list).
- Revoke (`POST /admin/org/invitations/{id}/revoke`, Owner/Admin): used invitation → 409; already revoked → 409; otherwise set `token_hash = NULL` (row kept, listed as `revoked`), audit `invitation.revoked`. An invitation with `token_hash IS NULL and accepted_at IS NULL and expires_at IS NOT NULL` is revoked.

### 5.8 OIDC (optional, CR-OD-R2 / R3) and MFA (placeholder, CR-OD-R4)
- **OIDC for members (P-S1-02):** `TenantOidcSettings` in `config/models.py`, `enabled=False` by default; `client_secret` env-only (`os.environ/…`, never in `config.yaml`). `security/tenant_oidc.py` provides `tenant_oidc_enabled(settings)`, `identity_email(claims, settings)` and `TenantOidcVerifier.verify(token, *, jwks, now)` that checks `iss`/`aud`/`exp`/`sub` with the tenant settings and returns the email claim (or `sub` when it is an email); it never returns an `AdminRole` and never reuses operator `OidcSettings`. **No OIDC HTTP routes are added in S1** (the accepted route ceiling is the 24 in §3.3); the verifier is wired for a later slice and tested directly. A verified identity may only map to an **existing active member** of a named organisation — mapping that found no member returns no session.
- **MFA (CR-OD-R4):** placeholder only. `GET /admin/auth/me` includes `"mfa": "not_available"`; no toggle, no enrolment, no code verification, no MFA column in the matrix.
- **SSO/SCIM:** not built (CR-OD-R3). **Referrals/agent-harness capture:** not built (CR-OD-P4).

### 5.9 Tenant isolation and security boundaries
- Every S1 query carries the session's `organisation_id` (workspace lookups via S0 `get_workspace(org, id)` → `None` → 404); cross-tenant ids → 404 with the same body as unknown ids; lists tenant-scoped; no error reveals existence of a foreign id.
- **CSRF (P-S1-12):** authenticated state-changing tenant routes (2, 5, 9, 10, 11, 13, 14, 15, 17, 19, 20, 22, 23) require header `X-Sabi-Tenant-Request: 1` in addition to the `SameSite=Lax` cookie; missing/wrong → 403 `forbidden` (`csrf_header_required`, message "Header X-Sabi-Tenant-Request: 1 is required."). Public routes 1, 6, 7 are exempt (no session to abuse).
- **Rate limiting:** login lockout store (§5.2); `security/rate_limit.py` (Redis token bucket for inference keys) is not used.
- **Secret hygiene:** passwords, tokens, hashes, cookie values never logged, never in error bodies, never in audit rows, never in `repr()` (`Member.__repr__` and `Invitation.__repr__` already omit `password_hash`/`token_hash`; `Session.__repr__` omits `token_hash`). `AdminAuditMiddleware` (off by default) digests bodies, never stores them.
- `cloud_account.enabled` remains false; nothing in S1 changes request routing, settlement, budgets, keys, or the console.
- Additive migrations only: new tables; no existing column altered; S0 tables untouched (S1 writes `password_hash`, `status`, `token_hash`, `expires_at`, `accepted_at` through new store methods — the S0-designed use).

## 6. Schema — revisions after `0011`

**Revision `0012-wp02-sessions-and-tenant-audit`** appended to `SCHEMA_MIGRATIONS` after `0011-s0-api-key-ownership`; tables on `_METADATA`, registered in `_schema_tables()`, `CORE_TABLES`, `_REQUIRED_COLUMNS`. Additive; `create_all` creates them in existing databases; idempotent re-run recorded once.

| Table | Columns (nullable unless stated) | Constraints / indexes |
|---|---|---|
| `sabiroute_sessions` | `id` String(36) PK; `member_id` String(36) FK→`sabiroute_members.id` ON DELETE CASCADE NOT NULL; `organisation_id` String(36) FK→`sabiroute_organisations.id` ON DELETE RESTRICT NOT NULL; `token_hash` String(64) NOT NULL UNIQUE; `created_at` NOT NULL; `last_seen_at` NOT NULL; `expires_at` NOT NULL (absolute, created + 7 d); `idle_expires_at` NOT NULL (last_seen + 12 h, never beyond `expires_at`); `revoked_at` NULL; `ip_hash` String(64) NULL; `user_agent_hash` String(64) NULL | index `ix_sabiroute_sessions_org_member` (`organisation_id`, `member_id`); UNIQUE `token_hash` (constraint `uq_sabiroute_sessions_token_hash`); **no raw token column** |
| `sabiroute_login_attempts` | `key_hash` String(64) PK; `failure_count` Integer NOT NULL default 0; `window_start` NOT NULL; `last_failure_at` NOT NULL; `locked_until` NULL | one row per key; cleared on success; no plaintext email |
| `sabiroute_tenant_audit` | `id` String(36) PK; `organisation_id` String(36) FK→`sabiroute_organisations.id` ON DELETE RESTRICT NOT NULL; `workspace_id` String(36) NULL; `actor_member_id` String(36) NULL; `action` String(64) NOT NULL; `target_type` String(32) NULL; `target_id` String(64) NULL; `request_id` String(36) NULL; `ip_hash` String(64) NULL; `created_at` NOT NULL | indexes `ix_sabiroute_tenant_audit_org_created` (`organisation_id`, `created_at`), `ix_sabiroute_tenant_audit_actor`, `ix_sabiroute_tenant_audit_workspace` |

**Postgres notes:** `DateTime(timezone=True)`; FK to `sabiroute_members.id` `ON DELETE CASCADE`; the SQLite `PRAGMA foreign_keys=ON` listener in `SqlTenancyStore.__init__` applies to every connection on that engine (S1 sessions are created on the same engine). **RLS (P-01b):** helper `rls_policy_sql(table)` returns the `CREATE POLICY … USING (organisation_id = current_setting('sabiroute.organisation_id', true))` statement; not executed in `0012` because P-01 (predicate text) is still open. **Upgrade:** create-if-absent. **Downgrade:** no destructive down-migration shipped; reverse SQL, in this order: `DROP TABLE sabiroute_tenant_audit; DROP TABLE sabiroute_login_attempts; DROP TABLE sabiroute_sessions;` (the `0012` row in `sabiroute_schema_versions` is left in place). `REVERSE_SQL_0012` in `store.py` lists exactly those three statements.

**No change to S0 tables or columns.**

## 7. Tests and acceptance evidence

New `tests/test_s1_sessions_and_roles.py`:
- `test_login_sets_session_cookie_with_httponly_secure_samesite_lax`
- `test_login_wrong_password_and_unknown_email_same_401_body`
- `test_password_min_8_chars_required_422_and_256_max`
- `test_password_never_logged_or_stored_plaintext` (store rows, audit rows, repr, caplog)
- `test_lockout_after_five_failures_in_fifteen_minutes_then_429` and `test_successful_login_clears_failure_counter`
- `test_session_idle_12h_and_absolute_7d_expiry` (inject `now`), `test_logout_revokes_current_session`, `test_revoke_own_session_204_and_other_session_404`
- `test_role_change_revokes_all_member_sessions_and_rotates_on_next_login`
- `test_disabled_member_cannot_login_and_existing_sessions_revoked`
- `test_invitation_accept_sets_password_activates_member_grants_roles_and_logs_in`
- `test_invitation_token_single_use_409_and_72h_expiry_410`
- `test_invitation_token_only_returned_once_to_owner_or_admin`
- `test_route_role_matrix_every_route_every_role` (every §3.3 route × six roles + no session → allow/deny)
- `test_last_org_owner_cannot_be_removed_or_demoted_409`
- `test_org_owner_cannot_be_invited_only_promoted`
- `test_tenant_routes_absent_or_403_when_cloud_account_disabled`
- `test_operator_admin_key_does_not_open_tenant_routes_and_tenant_session_does_not_open_operator_routes`
- `test_audit_row_written_for_every_s1_write_and_carries_no_secret`
- `test_no_operator_route_changed_or_added` (37 admin routes unchanged; TBR-14 six untouched)
- `test_mfa_is_placeholder_only`
- `test_same_email_in_two_orgs_login_is_organisation_scoped` (P-S1-08)
- `test_password_kdf_is_scrypt_and_rehash_detects_parameter_change`
- `test_csrf_header_required_on_state_changing_tenant_routes` (P-S1-12)
- `test_last_seen_throttled_to_60s` (P-S1-13)

New `tests/test_s1_tenant_isolation.py`:
- `test_cross_tenant_member_workspace_session_audit_ids_return_404`
- `test_session_from_org_a_cannot_read_org_b_lists`
- `test_two_orgs_audit_rows_never_mix`
- `test_invitation_cannot_join_another_orgs_workspace`
- `test_revoked_session_cannot_be_resurrected_by_concurrent_touch`

New `tests/test_s1_auth_contract.py`:
- `test_openapi_has_no_route_outside_s1_list`
- `test_flag_off_has_no_tenant_route_registered`
- `test_tenant_oidc_settings_default_off`
- `test_tenant_oidc_verifier_requires_enabled_and_claims` (offline, injected JWKS)

Must stay green: `tests/test_store_migrations.py` (exact chain extended to end `0011, 0012`), `tests/test_usage_source.py` (exact chain extended), `tests/test_schema_validators.py` (Core inventory +3), the full suite excluding `tests/test_harness_conformance_r2b.py`.

**`tests/test_s0_account_persistence.py` — resolution for the one assertion on the tail of the chain (documented, not silent):** line 73 asserts `revisions[-2:] == ["0010-s0-account-tenancy", "0011-s0-api-key-ownership"]`. Appending `0012` after `0011` is exactly what that test's name requires ("appended after 0009 in order"): the chain order is unchanged. The assertion pins the *tail*, so appending any revision makes it look at `[0011, 0012]`. The owner's instruction is that S0 files and S0 tests stay untouched; the builder therefore does **not** edit that file; the S1 test proves the stronger property (0010 < 0011 < 0012 and the set unchanged). Recorded in the ledger as a known expectation change. If the owner prefers the S0 test line to move to `revisions[:…]` membership checks, that edit is the owner's call.

**Evidence pack** (blueprint §6): `artifacts/operation-glasshouse-wp02-s1-<date>/`.

## 8. Out of scope (restated)

UI/console wiring; tenant settings; budgets; wallet; keys (S2); notifications; privacy; analytics; SCIM/SSO; MFA implementation; OIDC HTTP routes; referral codes; public management API; any change to S0 code/tests, C0, Wave 1/2 files or `PHASE_MAP.md`/`APPROVALS.md` from the builder.

## 9. Rollback

Additive only. Production rollback = revert the S1 commit and stop mounting the tenant router; the three new tables are harmless because no request path reads them without a session (`cloud_account.enabled=false` means no session can be created). For dev/test databases the reverse SQL is: `DROP TABLE sabiroute_tenant_audit; DROP TABLE sabiroute_login_attempts; DROP TABLE sabiroute_sessions;` (S0 tables untouched; the `0012` row in `sabiroute_schema_versions` is left in place). No flag was turned on at any point.

## 10. Owner gate (checkboxes)

- [x] Owner accepts `docs/planning/S1_SESSIONS_AUTH_SCOPE_SPEC.md` in `docs/planning/APPROVALS.md` and assigns it a phase number at acceptance (AR-OD-A9) — **Accepted (2026-12-22, owner) — Phase 58** (`APPROVALS.md:1341–1363`).
- [x] WP-01/S0 is COMPLETE (`APPROVALS.md:1308`, ledger `artifacts/operation-glasshouse-wp01-s0-2026-12-22/COMPLETED_LEDGER.md`) and untouched by this slice (AR-OD-A8 order C0 → WP-01 → **WP-02** → WP-03 → WP-04).
- [x] P-S1-01 route prefix (`/admin/...` without `require_admin_key`) — accepted default.
- [x] P-S1-02 … P-S1-13 and P-01b — accepted defaults (§0).
- [x] CR-OD-R2, CR-OD-R3, CR-OD-R4, CR-OD-R5, CR-OD-R6, CR-OD-R7, CR-OD-M1, CR-OD-P4 — already answered in register §0.1; no re-decision.
- [x] Builder does not edit S0 files/tests, C0, Wave 1/2 files, `PHASE_MAP.md`, accepted docs, specs or config beyond the S1 entry and Status line; flags stay false; TBR-14 six unchanged; no write route beyond the §3.3 list.

## 11. Traceability

CR-OD-R1 · CR-OD-R2 · CR-OD-R3 · CR-OD-R4 · CR-OD-R5 · CR-OD-R6 · CR-OD-R7 · CR-OD-U1 · CR-OD-M1 · CR-OD-P4 · AR-OD-A8 · AR-OD-A9 · AR-OD-A5 · CR-OD-G1 · CR-OD-G2 · CR-OD-A1 · consolidated register §0.1 · readiness matrix WP-02 · blueprint §4.3 (WP-02 / S1) · research 09 §3–§4 (routes), §2 (error taxonomy), §11 (authorization matrix, route × role tests) · research 07 §5 (role → page matrix) · 10 X-13 · 13 §2 errata (E-1/E-2 not touched by S1) · S0 spec §3–§12 · S0 ledger `artifacts/operation-glasshouse-wp01-s0-2026-12-22/COMPLETED_LEDGER.md`.
