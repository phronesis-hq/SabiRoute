# U-02 / AUTH-01–04 Tenant Capability Matrix Completion

Date: 2027-01-01

## Scope

Test-only completion of tenant and conditional-route authorization evidence.
U-02 remains OPEN. No finding is closed or redefined.

## Route inventory

Default application route count: **52 HTTP operations**.

Opt-in route-family counts:

| Configuration | HTTP operations |
|---|---:|
| Default | 52 |
| SCIE | 74 |
| MCP | 53 |
| Admin extensions | 82 |
| Shared inference | 84 |
| Tenant | 80 |
| Billing | 90 |
| Legal | 54 |

## Tenant capability matrix

| Route family | Auth | Tenant scope source | Capability/plan gate | Cross-tenant tested |
|---|---|---|---|---|
| `/admin/api-keys*` | Tenant session or admin bearer | Tenant org/workspace/owner fields derived server-side | `key:read/create/rotate/revoke/write` | Yes |
| `/admin/workspaces/{workspace_id}/budgets*` | Tenant session | Organisation and workspace path | `WORKSPACE_READ`, `ORG_EDIT`, `WORKSPACE_BUDGET_ACTIVITY` | Yes |
| `/admin/org/wallet*` | Tenant session | Organisation from caller session | `WALLET_READ/MANAGE` | Yes |
| `/admin/auth/sessions*` | Tenant session | Caller member/session ID | Own-session scope | Existing suite |
| `/admin/org*` | Tenant session | Organisation from caller session | `ORG_*`, member/workspace capabilities | Existing suite |
| `/v1/conversations*` | SabiChat bearer session | Server-derived user ID | Owner-scoped lookup | Existing suite |
| `/v1/outcomes*` | Client API key | Key/project/lineage scope | Client-key identity + owner scope | Existing suite |
| `/api/seats/{seat_id}/memory/propose` | Client API key | Key seat binding + project scope | Seat-key binding/mismatch/closed checks | Existing suite |
| `/a2a/tasks*` | Client API key | API key model allowlist | Model allowlist only; task store has no project/tenant owner | Cross-key read CONFIRMED gap |
| `/admin/playground` | Client API key | Project ID / key identity | Hourly call cap | Existing suite |
| `/v1/messages` | Client key header/bearer | Key identity | Normal API-key auth | Existing suite |
| `/v1/memory/proposals` | Client API key | Key project scope | Lifecycle/proposal policy | Existing suite |

## Default 52-route classification

The default 52 operations include:

- Public: 3 health, 2 auth registration/login, 1 model discovery? The exact
  public set is health plus auth registration/login; model discovery uses client
  authentication.
- Client-key/authenticated: chat completions, SabiChat session, model discovery,
  conversation and key lifecycle routes.
- Admin: core `/admin/health`, routing, metrics, requests, translation,
  transform, chaos, pricing, costs, gateway control and API-key lifecycle.
- No deferred SCIE, MCP, admin extensions, shared inference, tenant, billing
  or legal operations.

The complete exact route inventory remains in
`docs/planning/SABIROUTE_U02_AUTH_ROUTE_BY_ROUTE_AUDIT_2027-01-01.md`.

## State and cross-tenant findings

| State / path | Classification | Evidence |
|---|---|---|
| Disabled tenant member login | Verified | `_resolve_caller` rejects member status != active |
| Expired API key | Verified | existing tenant suite asserts 401 |
| Revoked API key | Verified | existing tenant suite asserts 401 |
| Archived workspace | Verified | existing tenant suite refuses existing key |
| Foreign key ID | Verified | existing tenant suite returns identical 404 |
| Foreign workspace ID | Verified | existing tenant suites return 404 |
| Wrong capability/role | Verified | existing role matrices return 403/404 |
| Wallet cross-org reference | Verified | existing wallet suite returns identical 404 |
| Over-quota tenant | Verified for wallet/budget | existing wallet/budget tests assert 402/403/429 behavior |
| Missing tenant/ownership store | Verified | existing key suite returns 503 for missing ownership store |
| A2A task read by another key | Confirmed gap | two-key mock reproduced 200 cross-key task read |
| Invitation expired/revoked/used | Existing code; gap in focused matrix | `_invitation_state` and accept route are implemented, but no focused cross-matrix was added |
| Archived organisation login | Gap in fixture API | store model supports archived status; no public archive method in the tested fixture |
| Session expired/idle-expired | Gap in focused matrix | `_resolve_caller` implements both checks; no dedicated suite was added |

## New focused tests

- Disabled tenant member login returns 401.
- A2A task submitted by key A can be read by key B, confirming a cross-key
  task-authority gap.

No existing assertion was weakened or removed.

## Commands and exit codes

1. `./.venv/bin/pytest -q tests/test_u02_auth_route_authorization.py`
   - Exit 0.
   - `37 passed`.
2. `./.venv/bin/pytest -q tests/test_s2_tenant_scoped_keys.py tests/test_s3_workspace_budgets.py tests/test_s4a_entitlement_wiring.py`
   - Exit 0.
   - `67 passed, 1 warning`.
3. `./.venv/bin/pytest -q tests/test_s4_d2_04_od3_quarantine_persistence.py tests/test_s4_d2_04_phase1_verifier_wiring.py tests/test_s4_d2_04_phase2_gap_closure.py tests/test_s4_d2_04_phase2_offline_signer_wiring.py tests/test_s4_d2_admin_replay_containment.py tests/test_s4_d2_phase0_provenance.py tests/test_s4_d2_provider_response_loss.py tests/test_s4r08_outcome_persistence_outage_regression.py tests/test_s4r08_two_process_recovery_regression.py`
   - Exit 0.
   - `74 passed, 3 skipped`.
4. `./.venv/bin/ruff check tests/test_u02_auth_route_authorization.py tests/test_s2_tenant_scoped_keys.py tests/test_s3_workspace_budgets.py tests/test_s4a_entitlement_wiring.py`
   - Exit 0.
5. `./.venv/bin/mypy --follow-imports=skip --disable-error-code=untyped-decorator tests/test_u02_auth_route_authorization.py`
   - Exit 0.
6. `git --no-pager diff --check`
   - Exit 0.

## Residual U-02 items

- A2A task ownership is not bound to submitting key/project.
- Invitation expired/revoked/used edge matrix is partly untested.
- Session absolute/idle expiry and archived organisation fixture coverage
  need dedicated mock/store tests.
- Conditional SCIE/MCP/seat/billing route matrices remain state-specific.
- No authorization defect in the tenant/workspace/key/budget suites was found
  beyond the confirmed A2A cross-key read gap.

## Git state and files changed

- HEAD remained `c961d9a3a70d5ab82a1c78ced8ed586f010cda33`.
- No Git mutation was performed.
- Test file changed: `tests/test_u02_auth_route_authorization.py`.
- Register evidence changed:
  - `SabiRoute OSS v1 — Evidence-First Release Inventory Audit/SABIROUTE_MASTER_SECURITY_REGISTER.md`
  - `SabiRoute OSS v1 — Evidence-First Release Inventory Audit/SABIROUTE_WP00_MASTER_DEFECT_REGISTER.md`
- This handoff was added at
  `docs/planning/SABIROUTE_U02_TENANT_CAPABILITY_COMPLETION_HANDOFF_2027-01-01.md`.
