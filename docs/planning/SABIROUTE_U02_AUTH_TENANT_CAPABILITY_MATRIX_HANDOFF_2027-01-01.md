# U-02 / AUTH-01–04 Tenant Capability Matrix Handoff

Date: 2027-01-01

## Scope

Test-only extension of U-02 authorization evidence. No production source,
auth, route, config, dependency or schema change was made.

U-02 remains OPEN.

## Initial and final Git state

- Branch: `main`
- HEAD: `c961d9a3a70d5ab82a1c78ced8ed586f010cda33`
- Initial/final upstream state: `ahead 1, behind 2`
- Worktree remained deliberately dirty.
- No Git mutation was performed.

## Files read

- `docs/planning/SABIROUTE_U02_AUTH_ROUTE_BY_ROUTE_TEST_HANDOFF_2027-01-01.md`
- `docs/planning/SABIROUTE_U02_AUTH_ROUTE_BY_ROUTE_AUDIT_2027-01-01.md`
- `tests/test_u02_auth_route_authorization.py`
- `tests/test_s2_tenant_scoped_keys.py`
- `tests/test_s3_workspace_budgets.py`
- `tests/test_s4a_entitlement_wiring.py`
- Conditional route fixtures named in the audit.
- Both authoritative registers.

## Files changed

- `tests/test_u02_auth_route_authorization.py`
- `SabiRoute OSS v1 — Evidence-First Release Inventory Audit/SABIROUTE_MASTER_SECURITY_REGISTER.md`
- `SabiRoute OSS v1 — Evidence-First Release Inventory Audit/SABIROUTE_WP00_MASTER_DEFECT_REGISTER.md`
- `docs/planning/SABIROUTE_U02_AUTH_ROUTE_BY_ROUTE_TEST_HANDOFF_2027-01-01.md`

## Evidence added

- Wrong-capability key/budget/wallet cases.
- Foreign key, budget and workspace cases.
- Conditional unauthenticated cases for A2A, playground, messages, outcomes
  and seat memory.
- Public and mounted-route inventory assertions remain unchanged.

## Confirmed and unconfirmed gaps

Confirmed:

- Wrong-capability tenant requests are refused for the exercised budget and
  wallet routes.
- Foreign key, budget and workspace requests are refused.
- Conditional A2A, playground, messages, outcomes and seat routes reject
  unauthenticated callers when enabled/mounted.

Unconfirmed:

- Wallet foreign organization scope is organization-derived and has no
  caller-supplied organization path parameter; existing wallet isolation
  tests remain the authority.
- Full tenant capability matrix for every key/budget/wallet/workspace route
  remains outside this module.

## Commands and exit codes

1. `git --no-pager status --short --branch`
   - Exit 0.
2. `git --no-pager rev-parse HEAD`
   - Exit 0.
3. `./.venv/bin/pytest -q tests/test_u02_auth_route_authorization.py`
   - Exit 0.
   - `32 passed`.
4. `./.venv/bin/ruff check tests/test_u02_auth_route_authorization.py`
   - Exit 0.
5. `./.venv/bin/mypy --follow-imports=skip --disable-error-code=untyped-decorator tests/test_u02_auth_route_authorization.py`
   - Exit 0.
6. `git --no-pager diff --check -- tests/test_u02_auth_route_authorization.py`
   - Exit 0.

Full import-following mypy remains blocked by pre-existing
`tests/conftest.py` diagnostics.

## Residual risks

- Conditional route setup remains state-specific.
- Full wallet cross-organization matrix remains covered by existing fixtures.
- U-02 remains OPEN / EVIDENCE GAP.
