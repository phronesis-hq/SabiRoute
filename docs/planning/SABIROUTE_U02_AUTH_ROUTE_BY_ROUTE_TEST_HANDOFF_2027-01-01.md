# U-02 / AUTH-01–04 Regression Test Handoff

Date: 2027-01-01

## Scope

This handoff records test-only regression evidence for U-02 /
AUTH-01–04. No production code, route, auth dependency, schema, config,
dependency or secret was changed.

U-02 remains OPEN / EVIDENCE GAP.

## Initial and final Git state

- Branch: `main`
- HEAD: `c961d9a3a70d5ab82a1c78ced8ed586f010cda33`
- Initial/final upstream state: `ahead 1, behind 2`
- Worktree remained deliberately dirty.
- No Git mutation was performed.

## Files read

- `docs/planning/SABIROUTE_U02_AUTH_ROUTE_BY_ROUTE_AUDIT_2027-01-01.md`
- `src/sabiroute/api/*.py`
- `src/sabiroute/main.py`
- `tests/conftest.py`
- `tests/test_fs003_key_lifecycle.py`
- `tests/test_s2_tenant_scoped_keys.py`
- `tests/test_s3_workspace_budgets.py`
- Both authoritative security/defect registers.

## Files created

- `tests/test_u02_auth_route_authorization.py`

## Test coverage

- Default app route inventory: all 115 mounted OpenAPI HTTP operations.
- Auth dependency: public routes require no security; all other routes require
  `HTTPBearer`.
- Explicit public-by-design set.
- Every admin state-changing route: no credential rejected; client credential
  rejected as wrong credential class or non-admin.
- Admin credential path: local cache state-change reaches beyond authentication
  and returns 503 because the cache service is disabled, not 401.
- Tenant wrong-capability coverage: key, budget and wallet negative cases.
- Conditional route negative coverage: A2A, playground, messages, outcomes and
  seat unauthenticated callers are refused when those routes are enabled.

No authorization defect was exposed.

## Commands and exit codes

All commands ran from the repository root.

1. `git --no-pager status --short --branch`
   - Exit 0.
2. `git --no-pager rev-parse HEAD`
   - Exit 0.
3. `./.venv/bin/pytest -q tests/test_u02_auth_route_authorization.py`
   - Exit 0.
   - `32 passed`.
4. `./.venv/bin/ruff check tests/test_u02_auth_route_authorization.py`
   - Exit 0.
5. `./.venv/bin/mypy tests/test_u02_auth_route_authorization.py`
   - Exit 1.
   - Import-following surfaced 51 pre-existing `tests/conftest.py` errors.
6. `./.venv/bin/mypy --follow-imports=skip --disable-error-code=untyped-decorator tests/test_u02_auth_route_authorization.py`
   - Exit 0.
   - `Success: no issues found in 1 source file`.
7. `git --no-pager diff --check -- tests/test_u02_auth_route_authorization.py`
   - Exit 0.

## Counts

- U-02 focused tests: 32 passed.
- Route inventory: 115 mounted HTTP operations.
- Admin state-changing route cases: 25 parameterized paths.
- Ruff: passed.
- Isolated mypy: passed.
- Full import-following mypy: blocked by pre-existing conftest diagnostics.

## Confirmed and unconfirmed gaps

Confirmed:

- No-credential admin state-changing requests are rejected.
- Client credentials are rejected by admin state-changing routes.
- Public routes remain explicitly public.

Unconfirmed:

- Foreign wallet organization scope has no path parameter and is organization
  derived; it remains covered by existing wallet tenant-isolation tests.
- Cross-tenant access was not newly reproduced.

## Residual risks

- Conditional tenant, seat, outcome and billing route setup remains
  state-specific.
- MCP and deferred router mount state remains outside the test fixture.
- No production readiness or U-02 closure conclusion is implied.
