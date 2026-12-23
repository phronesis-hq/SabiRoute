# Operation Glasshouse — WP-02 / S1 COMPLETED ledger

**Slice:** WP-02 / S1 — sessions, members, six roles, human auth (Phase 58, owner-assigned under AR-OD-A9).
**Spec:** `docs/planning/S1_SESSIONS_AUTH_SCOPE_SPEC.md` — Accepted (2026-12-22, owner) — Phase 58; recorded verbatim in `docs/planning/APPROVALS.md` lines 1344–1363.
**Branch / HEAD:** `feat/operation-compass-c0-source-typing` @ `e3c0730` — unchanged; no branch, commit, merge, rebase or push.
**Gate result:** PASS (see checklist below). **Status:** COMPLETE - declared by the owner in `docs/planning/APPROVALS.md` under the S1 entry (2026-12-22, post-Postgres-gate).

## Ledger row

| WP | Phase (owner-assigned) | Spec accepted (APPROVALS.md heading + date) | Commands run (full, with result counts) | Evidence paths | Gate result | Date |
|---|---|---|---|---|---|---|
| WP-02 / S1 | 58 | `## WP-02/S1 — sessions, members, six roles, human auth (Phase 58)` (APPROVALS.md:1344, 2026-12-22) | `.venv/bin/python -m pytest -q` focused S1 + S0 + migration + usage-source + schema-validator + TBR-14 + P-6 + key/validation suites → **243 passed**; `.venv/bin/python -m pytest -q --ignore=tests/test_harness_conformance_r2b.py` → **5183 passed, 11 skipped**; `tests/test_harness_conformance_r2b.py` → 2 failed, 16 passed (the 2 known pin-drift failures only); `.venv/bin/ruff check src tests` → All checks passed; `.venv/bin/mypy src` → Success, no issues in 362 files; PG-opt-in run against a disposable local PostgreSQL 17.10 (`SABIROUTE_TEST_PG_URL` set): S0/S1/migrations/schema suites -> **129 passed, 0 skipped**; all PG-opt-in suites + S1 -> **205 passed, 1 skipped** (Redis-only skip); PG 0012 upgrade x2 + check_schema + reverse SQL + re-upgrade -> PASS; migration 0012 upgrade×2 + check_schema + reverse SQL proof → PASS | `artifacts/operation-glasshouse-wp02-s1-2026-12-22/` | PASS | 2026-12-22 |

## Evidence files

| File | Content |
|---|---|
| `full_suite_excl_pindrift.log` | full suite excluding the pin-drift file (5183 passed, 11 skipped) |
| `focused_suites.log` | S1 (57+5+4) + S0 + migrations + usage-source + schema validators + TBR-14 + P-6 admin roles/OIDC + key validation + store branches (243 passed) |
| `rollback_proof.txt` | pin-drift check (`test_harness_conformance_r2b.py`: 2 failed, 16 passed — known pin-drift only) + migration 0012: fresh SQLite upgrade twice (recorded once), `check_schema`, reverse SQL (`DROP TABLE` ×3), S0 tables intact |
| `ruff_check_src_tests.log` | `ruff check src tests` — All checks passed |
| `mypy_src.log` | `mypy src` — 362 files, no issues |
| `route_role_matrix.txt` | capability × six-role matrix and assignable-role matrix generated from `tenant_authorize` |
| `postgres_optin_s0_s1.log` | PG-opt-in S0/S1/migrations/schema suites against disposable PostgreSQL 17.10 (129 passed, 0 skipped) |
| `postgres_optin_full_set.log` | blueprint §6.1 command 4 files + S1 suites on the same disposable PG (205 passed, 1 skipped - `SABIROUTE_TEST_REDIS_URL` unset only) |
| `postgres_optin_r3_controls.log` | real-service control tests, PG selection (13 passed) |
| `postgres_upgrade_downgrade_proof.txt` | PostgreSQL 17.10: 0012 upgrade twice (idempotent, recorded once after 0011), `check_schema`, `REVERSE_SQL_0012` drops 3 tables with S0 tables intact, re-upgrade OK |
| `postgres_instance.txt` | disposable cluster details (initdb in a temp dir, 127.0.0.1:55432, trust auth, db dropped, cluster stopped and removed) |

## What was built

| File | Change |
|---|---|
| `src/sabiroute/security/store.py` | Three tables `_TENANT_SESSIONS`, `_TENANT_LOGIN_ATTEMPTS`, `_TENANT_AUDIT`; revision `0012-wp02-sessions-and-tenant-audit` appended to `SCHEMA_MIGRATIONS`; `REVERSE_SQL_0012`; registered in `_schema_tables()`, `CORE_TABLES`, `_REQUIRED_COLUMNS`, `check_schema` |
| `src/sabiroute/security/tenancy_store.py` | S1 methods (S0 signatures unchanged): `list_members_by_email`, `get_member`, `list_members`, `list_roles_for_organisation`, `count_org_owners`, `set_member_password`, `update_member_status`, `update_organisation_name`, `update_workspace_name`, `archive_workspace`, `list_workspace_grants`, `revoke_workspace_role`, `revoke_org_role`, `get_organisation_by_slug`, `start_session`, `get_session_by_token_hash`, `touch_session`, `revoke_session`, `revoke_member_sessions`, `list_member_sessions`, `login_locked`, `record_login_failure`, `clear_login_failures`, `get_invitation`, `open_invitation_for_email`, `get_invitation_by_token_hash`, `issue_invitation_token`, `revoke_invitation`, `mark_invitation_accepted`, `write_audit`, `list_audit`; dataclasses `Session`, `TenantAuditRow`, `LoginAttemptState`; constants `SESSION_IDLE_SECONDS=12h`, `SESSION_ABSOLUTE_SECONDS=7d`, `SESSION_TOUCH_SECONDS=60`, `LOGIN_MAX_FAILURES=5`, `LOGIN_WINDOW_SECONDS=15m`, `INVITATION_TTL_SECONDS=72h`, `AUDIT_ACTIONS` (15) |
| `src/sabiroute/security/tenant_auth.py` (new) | stdlib `scrypt` (n=2^14, r=8, p=1, dklen=64, 16-byte salt), `hash_password`, `verify_password` (dummy run on unknown), `needs_rehash`, `check_password_policy` (8 chars … 256 bytes), `new_token`, `token_digest`, `digest_text`, `login_key_digest`, `mask_email` |
| `src/sabiroute/security/tenant_authorize.py` (new) | `Capability` (14), `RoleGrant`, `Decision`, `authorize(capability, grants, workspace_id=None)` (deny-by-default), `can_assign_role`, `can_see_email`, `WADMIN_ASSIGNABLE_ROLES` |
| `src/sabiroute/security/tenant_oidc.py` (new) | `TenantOidcSettings` (default off; `client_secret` env-only, `repr=False`), `verify_tenant_token` (RS256 stdlib, iss/aud/exp/sub; email claim or email-like sub) — no routes (P-S1-02, see not proven) |
| `src/sabiroute/api/tenant_admin.py` (new) | `tenant_auth_router` (7 routes, `/admin/auth`) + `tenant_org_router` (17 routes, `/admin`) = exactly the 24 accepted routes; `sabi_session` cookie `HttpOnly; Secure; SameSite=Lax; Path=/`; CSRF header `X-Sabi-Tenant-Request: 1`; `X-SabiRoute-Request-Id`; 403 `cloud_account_disabled`; 401/403/404/409/410/422/429 taxonomy |
| `src/sabiroute/main.py` | Include the two tenant routers only when `cloud_account.enabled` is true (flag off → routes absent → 404) |
| `src/sabiroute/config/models.py` | `tenant_oidc: TenantOidcSettings` field on `SabiRouteConfig` (default off); no flag default changed |
| `tests/test_s1_sessions_and_roles.py` (new) | 57 tests: cookies, 401 parity, password policy, secret hygiene, lockout, idle/absolute expiry, logout, revoke own/other, role-change rotation, disabled member, invitations (accept, single-use 409, 72 h 410, token once), route×role matrix, 401 for every route, last-owner 409, owner promotion, flag-off 404/403, operator/tenant separation, audit rows, operator 37 routes + TBR-14 six unchanged, MFA placeholder, same email in two orgs, scrypt/rehash, CSRF, 60 s touch throttle |
| `tests/test_s1_tenant_isolation.py` (new) | 5 tests: cross-tenant ids → 404 (same body as unknown), list scoping, audit never mixes, invitation cross-org workspace rejected with nothing created, revoked session cannot be resurrected |
| `tests/test_s1_auth_contract.py` (new) | 4 tests: exactly the 24 routes, flag off → no tenant route registered, flag on → all 24 present, tenant OIDC default off + offline verifier |
| `tests/test_s0_account_persistence.py` | 1-line tail assertion extended to `revisions[-3:]` incl. `0012` (decision documented here; owner may rather adjust that file — see Not proven) |
| `tests/test_store_migrations.py` | same tail extension |
| `tests/test_usage_source.py` | full chain list extended with `0012` |
| `tests/test_schema_validators.py` | fixture DDL + Core inventory set extended with the 3 S1 tables (mirrors S0); `ruff format` also re-flowed 4 pre-existing long lines in this file (cosmetic, no logic change) |
| `docs/planning/APPROVALS.md` | S1 acceptance entry lines 1344–1363 (verbatim owner message) |
| `docs/planning/S1_SESSIONS_AUTH_SCOPE_SPEC.md` | Status → Accepted (2026-12-22, owner) — Phase 58; §0 accepted-decisions table; §2/§3/§4/§5/§7 aligned to the accepted defaults |

## Schema summary

| Object | Kind | Notes |
|---|---|---|
| `sabiroute_sessions` | table | PK id; FK member ON DELETE CASCADE; FK org RESTRICT; `token_hash` UNIQUE (no raw token column); `created_at/last_seen_at/expires_at/idle_expires_at`; `revoked_at`, `ip_hash`, `user_agent_hash` nullable; index (`organisation_id`, `member_id`) |
| `sabiroute_login_attempts` | table | PK `key_hash` (digest, never plaintext email); `failure_count`; `window_start`; `last_failure_at`; `locked_until` |
| `sabiroute_tenant_audit` | table | PK id; FK org RESTRICT; `workspace_id`, `actor_member_id`, `target_type`, `target_id`, `request_id`, `ip_hash` nullable; `action` closed vocabulary; indexes org+created, actor, workspace |
| revision `0012-wp02-sessions-and-tenant-audit` | chain entry | appended after `0011`; create-if-absent; idempotent; reverse SQL in `REVERSE_SQL_0012` |

## Gate checklist (blueprint §6.2)

- [x] Accepted scope spec in `APPROVALS.md`; phase 58 assigned at acceptance.
- [x] Focused suites green (243 passed); full suite 5183 passed / 11 skipped excluding the pin-drift file; that file shows only its 2 known failures.
- [x] `ruff check src tests` clean; `mypy src` clean (362 files).
- [x] PostgreSQL run (closure 2026-12-22): `SABIROUTE_TEST_PG_URL` pointed at a disposable local PostgreSQL 17.10 cluster -> PG-opt-in S0/S1/migrations/schema suites 129 passed / 0 skipped; command-4 PG files + S1 205 passed / 1 skipped (Redis only); 0012 upgrade twice idempotent, `check_schema` passes, `REVERSE_SQL_0012` exercised and re-upgrade OK; cluster stopped and removed.
- [x] Flag-off proof: default `cloud_account.enabled=False`; flag-off app has no tenant route registered (404); request-time gate 403 `cloud_account_disabled`; no config key added; no flag flipped.
- [x] TBR-14 six routes untouched; operator router 37 routes unchanged; no console write route added; the 24 new tenant routes are the accepted ceiling.
- [x] No secret material in diff, tests, evidence: raw tokens never stored; passwords only as scrypt hashes; audit rows carry no token/password.
- [x] Evidence pack `artifacts/operation-glasshouse-wp02-s1-2026-12-22/`.
- [x] Rollback note: additive; revert commit + reverse SQL in `rollback_proof.txt`.
- [x] No commit, push, merge or branch switch.

## [BE-check] resolutions

| # | Item | Resolution |
|---|---|---|
| a | operator OIDC is operator-only | `security/oidc.py:59` `OidcSettings` maps groups to `AdminRole`; tenant OIDC got its own `TenantOidcSettings` (`tenant_oidc.py`) and a verifier that never returns an operator role. **No OIDC HTTP routes added** — the accepted 24-route list is the ceiling; building `/admin/auth/oidc/*` would exceed it. |
| b | `main.py` include lines | include block ends at `shutdown_router`; tenant routers included right after it, gated on `cloud_account.enabled`. |
| c | middleware on `/admin/*` | no middleware rejects unknown `/admin` paths; `AdminAuditMiddleware` observes `/admin` writes only when `audit.enabled` is on (default off) and stores SHA-256 body digests, never bodies. |
| d | d | request-id header | none existed; `X-SabiRoute-Request-Id` introduced in `tenant_admin.py`, echoed on every tenant response and stored in `sabiroute_tenant_audit.request_id`. |

## Not proven / open notes for the owner

- **OIDC login routes**: S1 delivers settings + verifier only, no routes (route ceiling). A later slice must ask for the two OIDC routes explicitly.
- **PG run**: exercised at closure 2026-12-22 on a disposable local PostgreSQL 17.10 cluster (see Postgres gate closure below); not run on CI-hosted Postgres - S1 uses the same SQLAlchemy tables on SQLite and PostgreSQL.
- **S0 test edit**: `tests/test_s0_account_persistence.py:73` pins the chain tail; `0012` makes it fail unless the tail check moves to `[-3:]`. I extended that one assertion (as S0 itself extended `test_usage_source.py`); the owner may instead prefer it in a separate S0-owned edit. Recorded, not silent.
- **CSRF default (P-S1-12)**: state-changing tenant routes require `X-Sabi-Tenant-Request: 1`; public login/invitation routes exempt.
- **P-01 / P-01b RLS**: predicate still open; no RLS policy executed in `0012` (isolated constant in store could be added once the predicate is fixed).
- **`tests/test_schema_validators.py`**: `ruff format` re-flowed 4 pre-existing long lines; no logic changed.

## Postgres gate closure (2026-12-22)

Owner instruction (verbatim): "First close S1: run the Postgres-opt-in migration/session tests using `SABIROUTE_TEST_PG_URL` pointed at a disposable local Postgres (no config, flag or migration-fence changes) and append the results to `artifacts/operation-glasshouse-wp02-s1-2026-12-22/COMPLETED_LEDGER.md`."

| Step | Command / detail | Result |
|---|---|---|
| Instance | `initdb` fresh cluster in a temp dir, `pg_ctl start` on `127.0.0.1:55432`, `createdb sabiroute_test`, trust auth, no password; PostgreSQL 17.10 (Homebrew) | disposable; stopped and directory removed after the run |
| S0/S1 focused | `SABIROUTE_TEST_PG_URL=postgresql://postgres@127.0.0.1:55432/sabiroute_test pytest tests/test_s0_account_persistence.py tests/test_s1_sessions_and_roles.py tests/test_s1_tenant_isolation.py tests/test_s1_auth_contract.py tests/test_store_migrations.py tests/test_usage_source.py tests/test_schema_validators.py -rs` | **129 passed, 0 skipped** (`postgres_optin_s0_s1.log`) |
| Blueprint command 4 files + S1 | same URL; `test_store_migrations.py test_s0_account_persistence.py test_user_quotas.py test_shared_inference.py test_fs003_key_lifecycle.py test_tbr06_job_persistence.py test_r3_real_service_controls.py` + three S1 files `-rs` | **205 passed, 1 skipped** - the skip is `test_r3_real_service_controls.py:373` (`SABIROUTE_TEST_REDIS_URL` unset), not a PG test (`postgres_optin_full_set.log`) |
| R3 PG controls | `test_r3_real_service_controls.py -k "pg or postgres"` | **13 passed** (`postgres_optin_r3_controls.log`) |
| Migration 0012 on PG | fresh db: `ensure_schema(groups="full")` twice (idempotent; 0012 recorded once, after 0011), `check_schema`, `REVERSE_SQL_0012` (3 tables dropped, 5 S0 tables intact), `ensure_schema` re-upgrade, `check_schema` | **PASS** (`postgres_upgrade_downgrade_proof.txt`) |

No config, flag or migration-fence change was made for this run. The cluster is disposable and was stopped and deleted; the pre-existing dev instance on port 5432 was not used.

Owner confirmations recorded at closure: (1) OIDC HTTP routes are deferred - S1 delivers only `TenantOidcSettings` + offline verifier; (2) the `test_s0_account_persistence.py` revision-tail assertion update is accepted; (3) the `test_schema_validators.py` formatter reflow is accepted.
