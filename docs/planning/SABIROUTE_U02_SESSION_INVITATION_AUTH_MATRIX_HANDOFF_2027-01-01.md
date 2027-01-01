# U-02 Session Expiry and Invitation-State Authorization Matrix

Date: 2027-01-01

**Disposition:** Session-expiry boundaries and invitation terminal states are
covered by local API regressions. Organisation-archive enforcement is
identified in code but remains a fixture gap. U-02 remains **OPEN**; no
authorization defect was reproduced and no finding closure is claimed.

## Scope and changes

No production source, dependency, schema, configuration, secret, or workflow
was changed. The S1 test fixture now sets
`deferred_features.tenant=enabled` alongside `cloud_account.enabled=enabled`,
matching the strict tenant-router opt-in contract. Before this fixture
correction, the selected existing S1 tests failed at `/admin/auth/login` with
404 because the tenant router was not mounted; no assertions were changed or
removed.

Added regressions in `tests/test_s1_sessions_and_roles.py`:

- Idle expiry is accepted one microsecond before the injected-clock deadline,
  refreshes `last_seen_at` and idle expiry, then returns 401 at the refreshed
  exact idle deadline.
- Absolute expiry remains unchanged across 15 periodic successful requests;
  the session works one microsecond before the absolute deadline and returns
  401 exactly at it.
- A parameterized API matrix verifies expired, revoked and accepted invitation
  states, their invitation-list status, token lookup result, and acceptance
  response.

## Evidence matrix

| State | Enforcement point | Runtime evidence | Classification |
|---|---|---|---|
| Session idle expiry | `api/tenant_admin.py::_resolve_caller` rejects when `now >= session.idle_expires_at`; the request clock is supplied by `_now`. `security/tenancy_store.py::touch_session` advances idle expiry after the 60-second touch interval, capped by absolute expiry. | `/admin/auth/me`: 200 immediately before idle expiry, then 401 exactly at the refreshed deadline. Fake app clock and SQLite store. | VERIFIED BY RUNTIME |
| Session absolute expiry | `_resolve_caller` rejects when `now >= session.expires_at`; `create_session` sets the absolute deadline once, while `touch_session` caps idle extension at that deadline. | Repeated 11-hour touches keep the session valid; it returns 200 just before and 401 at the absolute deadline. Stored absolute expiry is unchanged. | VERIFIED BY RUNTIME |
| Invitation expired | `_invitation_state` classifies `expires_at <= now` as expired; lookup and accept routes reject terminal states. | At exact expiry, invitation list says `expired`; lookup returns 404 and accept returns 410. | VERIFIED BY RUNTIME |
| Invitation revoked | `revoke_invitation` clears the token hash; `_invitation_state` reports revoked in the owner’s list. Unknown-token behavior is returned by lookup/accept after revocation. | List says `revoked`; lookup and accept return 404. | VERIFIED BY RUNTIME |
| Invitation accepted/already used | `_invitation_state` checks `accepted_at`; accept returns conflict for accepted state. | List says `accepted`; lookup returns 404 and repeat accept returns 409. | VERIFIED BY RUNTIME |
| Archived organisation | Login and `_resolve_caller` reject archived organisations. `Organisation.status` includes `archived`. | No end-to-end test: `TenancyStore`/`SqlTenancyStore` has no organisation archive/status-update operation, and the tenant API exposes workspace archive only. `create_organisation` creates active organisations. | STATIC-ANALYSIS FINDING; fixture gap, not runtime-verified |

The organisation-archive condition was not simulated by direct SQL, monkeypatch,
or fabricated fixture state. No new auth defect was confirmed.

## Files changed

| File | Change |
|---|---|
| `tests/test_s1_sessions_and_roles.py` | Explicit tenant opt-in in the test fixture; session-boundary and invitation-terminal-state API regressions. |
| `SabiRoute OSS v1 — Evidence-First Release Inventory Audit/SABIROUTE_MASTER_SECURITY_REGISTER.md` | Additive U-02 session/invitation evidence; status remains OPEN. |
| `SabiRoute OSS v1 — Evidence-First Release Inventory Audit/SABIROUTE_WP00_MASTER_DEFECT_REGISTER.md` | Matching additive evidence; status remains OPEN. |
| This handoff | File-by-file evidence and validation record. |

## Commands and results

| Command | Exit | Result |
|---|---:|---|
| `./.venv/bin/pytest -q tests/test_s1_sessions_and_roles.py::test_session_idle_12h_and_absolute_7d_expiry tests/test_s1_sessions_and_roles.py::test_invitation_token_single_use_409_and_72h_expiry_410` (before fixture correction) | 1 | 2 failed; both login requests returned 404 because `deferred_features.tenant` was omitted from the test fixture. |
| `./.venv/bin/pytest -q tests/test_s1_sessions_and_roles.py::test_session_idle_12h_and_absolute_7d_expiry tests/test_s1_sessions_and_roles.py::test_session_idle_expiry_boundary_uses_injected_clock tests/test_s1_sessions_and_roles.py::test_session_absolute_expiry_boundary_does_not_slide tests/test_s1_sessions_and_roles.py::test_invitation_token_single_use_409_and_72h_expiry_410 tests/test_s1_sessions_and_roles.py::test_invitation_terminal_states_are_enforced_through_api` | 0 | 7 passed. |
| `./.venv/bin/pytest -q tests/test_u02_auth_route_authorization.py tests/test_s1_sessions_and_roles.py tests/test_s2_tenant_scoped_keys.py tests/test_s3_workspace_budgets.py tests/test_s4a_entitlement_wiring.py` | 0 | 168 passed, 1 existing Starlette cookie deprecation warning. |
| `env -u SABIROUTE_TEST_PG_URL ./.venv/bin/pytest -q tests/test_s4_d2_04_od3_quarantine_persistence.py tests/test_s4_d2_04_phase1_verifier_wiring.py tests/test_s4_d2_04_phase2_gap_closure.py tests/test_s4_d2_04_phase2_offline_signer_wiring.py tests/test_s4_d2_admin_replay_containment.py tests/test_s4_d2_phase0_provenance.py tests/test_s4_d2_provider_response_loss.py tests/test_s4r08_outcome_persistence_outage_regression.py tests/test_s4r08_two_process_recovery_regression.py` | 0 | 74 passed, 3 skipped: each skip states `SABIROUTE_TEST_PG_URL is not set`. No PostgreSQL URL was configured or database contacted. |
| `./.venv/bin/ruff check tests/test_s1_sessions_and_roles.py` | 0 | All checks passed. |
| `./.venv/bin/mypy --follow-imports=skip --disable-error-code=untyped-decorator tests/test_s1_sessions_and_roles.py` | 1 | One pre-existing unused `type: ignore[attr-defined]` at line 71, on the unchanged `state.tenancy_store` fixture assignment. |
| `./.venv/bin/mypy --follow-imports=skip --disable-error-code=untyped-decorator --disable-error-code=unused-ignore tests/test_s1_sessions_and_roles.py` | 0 | No issues in 1 source file; only the existing unused-ignore diagnostic was disabled. |
| `git --no-pager diff --check` | 0 | No whitespace errors in tracked diff. The new register/handoff files are in the pre-existing untracked register/docs paths, so their added text was also checked directly for trailing whitespace. |

## Git state and residuals

- Branch `main`, HEAD `c961d9a3a70d5ab82a1c78ced8ed586f010cda33`,
  upstream `origin/main`; status `ahead 1, behind 2`.
- Worktree was deliberately dirty before this task; pre-existing changes were
  preserved. No Git mutation was performed.
- PostgreSQL integration remains unverified in this run because the
  authorized test URL was absent; the 3 skips are not passes.
- Organisation-archive behavior has code-level enforcement but no fixture/store
  path to create the archived state without fabricating it.
- Other U-02 route and tenant-capability matrix residuals remain. U-02 remains
  OPEN; production activation and finding closure are not claimed.
