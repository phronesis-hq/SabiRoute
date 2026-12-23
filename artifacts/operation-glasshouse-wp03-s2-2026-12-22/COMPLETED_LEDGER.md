# Operation Glasshouse — WP-03 / S2 COMPLETED ledger

**Slice:** WP-03 / S2 — tenant-scoped API keys and `allowed_providers` scope (Phase 80, owner-assigned under AR-OD-A9).
**Spec:** `docs/planning/S2_TENANT_KEYS_SCOPE_SPEC.md` — Accepted (2026-12-22, owner) — Phase 80; recorded verbatim in `docs/planning/APPROVALS.md` under the WP-03/S2 entry.
**Branch / HEAD:** `feat/operation-compass-c0-source-typing` @ `e3c0730` — unchanged; no branch, commit, merge, rebase or push.
**Gate result:** PASS (see checklist below). **Status:** COMPLETE (builder gate passed; owner closure entry not yet recorded in `APPROVALS.md`).

## Ledger row

| WP | Phase (owner-assigned) | Spec accepted (APPROVALS.md heading + date) | Commands run (full, with result counts) | Evidence paths | Gate result | Date |
|---|---|---|---|---|---|---|
| WP-03 / S2 | 80 | `## Operation Glasshouse WP-03/S2 — tenant-scoped API keys: Accepted (2026-12-22, owner) — Phase 80` (APPROVALS.md:1398, 2026-12-22) | `.venv/bin/python -m pytest -q` focused S2 + S1 + TBR-14 + key/auth/routing + C0 + schema/migration tails + S0 + FS-003 + P-6 → **289 passed**; `.venv/bin/python -m pytest -q --ignore=tests/test_harness_conformance_r2b.py` → **5233 passed, 11 skipped**; `tests/test_harness_conformance_r2b.py` → 2 failed, 16 passed (the 2 known pin-drift failures only); `.venv/bin/ruff check src tests` → All checks passed; `.venv/bin/mypy src` → Success, no issues in 363 files; PG-opt-in run against local PostgreSQL 17.10 (`SABIROUTE_TEST_PG_URL` set) → **138 passed, 1 skipped** (Redis-only skip); PG 0013 upgrade ×2 + `check_schema` + `REVERSE_SQL_0013` + re-upgrade → PASS; SQLite 0013 upgrade ×2 + reverse SQL + re-upgrade proven in `test_s2_tenant_scoped_keys.py` | `artifacts/operation-glasshouse-wp03-s2-2026-12-22/` | PASS | 2026-12-22/23 |

## Evidence files

| File | Content |
|---|---|
| `full_pytest.log` | full suite excluding the pin-drift file (5233 passed, 11 skipped) |
| `focused_suites.log` | S2 (23) + S1 (57+3+4) + TBR-14 + api-key validation + C0 + router/phase18 + dashboard contract + schema validators + store migrations + usage source + S0 + FS-003 + security + P-6 admin roles (289 passed) |
| `pin_drift_check.log` | `test_harness_conformance_r2b.py`: 2 failed (known pinned-version drift), 16 passed |
| `ruff_check_src_tests.log` | `ruff check src tests` — All checks passed |
| `mypy_src.log` | `mypy src` — 363 files, no issues |
| `pg_0013_upgrade_downgrade.log` | PostgreSQL 17.10: 0013 upgrade ×2 (columns nullable, recorded once), `check_schema`, `REVERSE_SQL_0013` drops the three columns (0013 row left), re-upgrade OK |
| `pg_opt_in_tests.log` | PG-opt-in suites (fs003 key lifecycle, r3 real service controls, s0 account persistence, shared inference, tbr06 job persistence, user quotas, store migrations) → 138 passed, 1 skipped (`SABIROUTE_TEST_REDIS_URL` unset only) |
| `route_role_matrix.txt` | S2 role × key capability matrix generated from `tenant_authorize` |
| `allowed_providers_decision_table.txt` | declared tokens per deployment, decision table over `config` labels, never-upstream note, exclusion reason |

## What was built

| File | Change |
|---|---|
| `src/sabiroute/security/keys.py` | `ApiKeyRecord` + `organisation_id`, `workspace_id`, `owner_member_id`, `allowed_providers`, `expires_at`, `last_used_at`; `ApiKeyIdentity.allowed_providers`; `deployment_declared_tokens`, `declared_provider_identities`, `normalise_allowed_providers`, `provider_allowed`; `_as_aware_utc`; `authenticate_api_key(now=...)` expiry refusal + 60 s-throttled `last_used_at` touch (fault never denies); `issue_api_key`/`rotate_api_key` carry the new fields (rotate inherits unless overridden, refuses expired); `ApiKeyStore` protocol gains scoped `list_keys` + `touch_last_used` |
| `src/sabiroute/security/store.py` | `_API_KEYS` adds nullable `allowed_providers` JSON, `expires_at`, `last_used_at`; `SCHEMA_MIGRATIONS` appends `0013-wp03-api-key-tenant-extensions`; `_migrate_api_key_tenant_extension_columns` wired into `ensure_schema`; `REVERSE_SQL_0013`; `_REQUIRED_COLUMNS` extended; `_record_values`/`_from_row` map the fields with UTC normalisation; `PostgresApiKeyStore.list_keys` optional `organisation_id`/`workspace_id`/`workspace_ids`/`owner_member_id`/`include_owned_by` filters; `touch_last_used` |
| `src/sabiroute/security/tenant_authorize.py` | Additive `KEY_CREATE`, `KEY_READ`, `KEY_ROTATE`, `KEY_REVOKE`, `KEY_BUDGET_WRITE`, `KEY_RATE_LIMIT_WRITE`; role maps updated per §5.2 (org_owner/org_admin all; org_viewer read; workspace_admin all; workspace_member create/read/rotate/revoke; workspace_viewer none). 14 existing capabilities and `authorize` unchanged |
| `src/sabiroute/security/auth.py` | `require_client_key` copies `allowed_providers` into `ApiKeyIdentity`; `require_admin_key` untouched |
| `src/sabiroute/api/tenant_admin.py` | Additive `resolve_key_route_caller` reusing S1 `_resolve_caller(enforce_csrf=True)`; no S1 route/cookie/CSRF/response change |
| `src/sabiroute/api/admin.py` | Operator-or-tenant dependency for `^/admin/api-keys` routes only (tenant path needs `cloud_account.enabled`, `sabi_session` cookie, no operator bearer; `reconcile-lineage` excluded); tenant scoping/role matrix on list/detail/usage/budget/rate-limit/create/rotate/revoke; new read `GET /admin/api-keys/{key_id}`; list/detail add `allowed_providers`, `expires_at`, `last_used_at`, `organisation_id`, `workspace_id`, `owner_member_id`; `allowed_providers`/`expires_at` validation (422 `validation_error`); idempotent revoke 200; tenant audit rows `key.created`/`key.rotated`/`key.revoked`/`key.budget_updated`/`key.rate_limit_updated` with no secret; operator TBR-14 gate/`_key_write_actor`/`_record_key_write`/`_issued_response` shapes unchanged |
| `src/sabiroute/routing/router.py` | `evaluate_candidates`/`choose_deployment`/`route` accept `allowed_providers`; fail-closed `provider_allowed` exclusion before capability/health with reason `provider:<declared>`; `None` leaves decisions byte-identical |
| `src/sabiroute/api/completions.py` | `_key_provider_filter(identity)` passed at all three `evaluate_candidates`/`choose_deployment` call sites (free-pool, main, attempt loop); all-excluded answers existing no-candidate typed error (503 `no_capable_deployment`; free pool `free_pool_no_capable_deployment`), never a 502 retry loop or fabricated fallback |
| `tests/test_s2_tenant_scoped_keys.py` | New S2 suite (23 tests): role matrix reads/writes, cross-tenant 404, legacy keys, secret/hash absence, expiry 401, `last_used_at` throttle + fault, revoke idempotency, declared-token decision table, 422 validation, fail-closed routing, free-pool + main path enforcement, rotate inheritance, tenant audit, flag-off, separation, TBR-14, SQLite 0013 + reverse SQL |
| `tests/conftest.py` | `InMemoryApiKeyStore.list_keys` mirrors scope filters; `touch_last_used` |
| `tests/test_store_migrations.py`, `tests/test_usage_source.py`, `tests/test_s0_account_persistence.py`, `tests/test_schema_validators.py` | P-S2-20 tail/DDL updates: chain tails include `0013`; api_keys fixture DDL gains three columns; admin route count 37→38 with the new GET detail and no PATCH |
| `tests/test_security.py` | Auth expectation updated for P-S2-12 (`last_used_at` now stamped; all other fields equal) |
| `tests/test_s1_sessions_and_roles.py` | Two S1 assertions that pinned pre-S2 separation updated per accepted P-S2-05: tenant cookie alone still 401 on non-key operator route (`/admin/health`); key-route POST without CSRF is 403 `csrf_header_required`; operator route count 37→38 with new read asserted |
| `docs/planning/APPROVALS.md`, `docs/planning/S2_TENANT_KEYS_SCOPE_SPEC.md` | S2 acceptance entry verbatim (earlier session); spec Status Accepted Phase 80, gate ticked |

## Schema summary

| Object | Kind | Notes |
|---|---|---|
| `sabiroute_api_keys.allowed_providers` | column | JSON, nullable; NULL = unrestricted; JSON array of lower-case declared tokens |
| `sabiroute_api_keys.expires_at` | column | DateTime(timezone=True), nullable; NULL = never expires |
| `sabiroute_api_keys.last_used_at` | column | DateTime(timezone=True), nullable; NULL = never used |
| revision `0013-wp03-api-key-tenant-extensions` | chain entry | appended after `0012`; additive nullable columns only; no new table/index; **no RLS** (P-S2-15); idempotent re-run recorded once; reverse SQL in `REVERSE_SQL_0013` (drops `last_used_at`, `expires_at`, `allowed_providers`; 0013 row left per WP-01 pattern) |

## Gate checklist (blueprint §6.2)

- [x] Accepted scope spec in `APPROVALS.md`; Phase 80 assigned; spec status Accepted; owner gate ticked.
- [x] Focused suites green (289 passed incl. S2 23, S1 isolation/session-lifecycle, TBR-14, key/auth/routing, dashboard contract); full suite 5233 passed / 11 skipped excluding pin-drift file; pin-drift file shows only its 2 known failures.
- [x] `ruff check src tests` clean; `mypy src` clean (363 files).
- [x] PostgreSQL run: 0013 upgrade ×2 + `check_schema` + reverse SQL + re-upgrade PASS; PG-opt-in suites 138 passed / 1 skipped (Redis only).
- [x] Flag-off proof: default `cloud_account.enabled=False`, `console.writes_enabled=False`, `source_typing.enabled=False`; tenant key path absent when off (login route unregistered 404; cookie on key route 401); console header with writes off → 403 `console_writes_disabled`; operator write unchanged; no flag flipped.
- [x] TBR-14: zero new write routes; 7 method-path pairs intact; operator routes 37 → 38 (one accepted new read, no `PATCH`); `_key_write_actor`/`_record_key_write` still on the 3 POST operator writes; no tenant route added.
- [x] No secret material in diff, tests, evidence: `key_hash`/secret absent from list/detail/usage/budget/rate-limit responses and tenant audit; secret only in 201 create/rotate body; no raw tokens in store.
- [x] Evidence pack `artifacts/operation-glasshouse-wp03-s2-2026-12-22/`.
- [x] Rollback note: additive nullable columns; revert build + `REVERSE_SQL_0013`; legacy NULL-tenant keys unaffected.
- [x] No commit, push, merge, rebase or branch switch; S1 evidence/closure notes, Compass, Lantern, `.impeccable/config.json`, `PHASE_MAP.md` untouched by this build.

## [BE-check] resolutions

| # | Item | Resolution |
|---|---|---|
| S2-a | `ApiKeyRecord` reaches every key read/write path | `_record_values`/`_from_row` map all six fields; `PostgresApiKeyStore` exercised on SQLite (S2 tests) and PostgreSQL (PG-opt-in `test_s0_account_persistence`/store migrations); `InMemoryApiKeyStore` contract mirrored. Verified. |
| S2-b | `resolvable_models` cannot be the `allowed_providers` universe | Validation uses `declared_provider_identities(state.registry)` (ProviderRegistry declared tokens); `api/model_discovery.py` untouched. Verified. |
| S2-c | Both `evaluate_candidates` call sites receive `allowed_providers` | `completions.py`: free-pool site, main eligibility site and attempt-loop `choose_deployment` all pass `**_key_provider_filter(identity)`; tests hit free-pool path (503 `free_pool_no_capable_deployment`) and main `/v1` path (503 `no_capable_deployment`). Verified. |
| S2-d | `chat.py` and `jobs_admin.py` also call `authenticate_api_key` | Confirmed `jobs_admin.py:153`; expiry and `last_used_at` follow automatically from the shared function; no service key is tenant-owned. Code inspection only (no new direct test). |
| S2-e | `tenancy_store` is not a declared `GatewayState` field | Read via `getattr`; missing store answers 503 `tenancy_unavailable` in `_resolve_tenant_workspace`/`_write_tenant_key_audit`, and `tenant_admin._tenancy` raises the same on key-route session resolution. Verified. |
| S2-f | No other test pins `sabiroute_api_keys` / `ApiKeyRecord` field set | Grepped; updated the four P-S2-20 tail/fixture files plus the S0 route-count/openapi assertion and the two S1 separation expectations described above. |
| S2-g | `rotate_api_key` is the only rotation path and copies fields explicitly | Updated to carry `organisation_id`, `workspace_id`, `owner_member_id`, `lineage_id`, `allowed_models`, and inherit/override `allowed_providers` + `expires_at`; S2 tests cover inheritance, override and refused override. Verified. |
| S2-h | `test_console_sends_no_mutating_request` and dashboard contract stay green with no `web/` change | `tests/test_dashboard_contract.py` passed in the focused run; no `web/**` file touched. Verified. |

## Open `[BE-check]` items

- None blocking. S2-d is covered by code inspection, not a new direct test; the PG opt-in run used the local PostgreSQL 17.10 instance `/tmp:5432` database `sabiroute_s2_test_20261223` (left in place; drop with `dropdb -h /tmp sabiroute_s2_test_20261223`). The 2 pin-drift failures in `test_harness_conformance_r2b.py` remain the pre-existing known drift, excluded from the full-suite run.

## Deviations / notes

- `require_admin_or_tenant` is wired through a small async forward shim (`_require_admin_or_tenant_dep`) placed before `router = APIRouter(...)` because the router object is created earlier in the module; behaviour is the operator-only `require_admin_key` for every non-key route.
- The tenant path is entered only when a `sabi_session` cookie is present, no operator bearer credential is supplied, the route matches the key-route allowlist and `cloud_account.enabled` is true. `reconcile-lineage` is excluded and stays operator-only.
- `src/sabiroute/api/admin.py` imports `tenant_authorize` lazily inside the tenant helpers so `sabiroute.main` does not import `tenancy_store` at startup while flags are off (S0 import-boundary test stays green).
- SQLite returns naive timestamps for the new columns; `keys._as_aware_utc` and `store._as_utc_or_none` normalise them to UTC before comparison/serialisation.
- `test_s1_sessions_and_roles.py` and `test_security.py` had two expectations that the accepted spec necessarily changes (P-S2-05 tenant session on key routes; P-S2-12 `last_used_at` on auth). Both were updated minimally; the owner instruction explicitly allowed updating the affected revoke expectation, and these are the same class of affected expectation.
