# INV-02 / SEC-A2 Default-Mount Remediation Handoff

Date: 2027-01-01

## Scope

Bounded remediation for INV-02 / SEC-A2: deferred, experimental and
product-specific routers are opt-in and default off. Core gateway routes remain
mounted. INV-02 remains OPEN pending independent review.

No Git mutation, secret/config deployment change, dependency change or
production call was performed.

## Migration from the default-mounted behavior

Existing deployments must explicitly opt into product/deferred routers:

- tenant routes: `deferred_features: {tenant: true}` and
  `cloud_account.enabled: true`;
- billing routes: add `deferred_features: {tenant: true, billing: true}` and
  set `billing.enabled: true`;
- SCIE routes: set `deferred_features: {scie: true}` and enable
  `context_intelligence.enabled: true`; setting only one side is rejected;
- MCP: `deferred_features: {mcp: true}`;
- admin extensions: `deferred_features: {admin_extensions: true}`;
- shared inference: add `deferred_features: {admin_extensions: true,
  shared_inference: true}`;
- legal pages: `deferred_features: {legal: true}`.

When a flag is omitted or false, its routes are absent and return 404. This
is a migration behavior change, not an implicit activation.

## Independent-review blocker fixes

SCIE route mounting is strict: `deferred_features.scie=true` is required.
`context_intelligence.enabled=true` alone does not mount routes. Both settings
must agree: SCIE opt-in without context enablement and context enablement
without SCIE opt-in are rejected as contradictory configuration.

Existing tenant fixtures now opt in explicitly with
`deferred_features.tenant=true`; wallet fixtures opt in to tenant/billing
where applicable. Existing tenant deployments migrate by setting the tenant
flag and billing flag alongside their existing `cloud_account` and
`billing.enabled` settings.

## Initial and final Git state

- Branch: `main`
- HEAD: `c961d9a3a70d5ab82a1c78ced8ed586f010cda33`
- Initial/final upstream state: `ahead 1, behind 2`
- Worktree remained deliberately dirty.
- No Git mutation was performed.

## Files read

- `SabiRoute OSS v1 — Evidence-First Release Inventory Audit/SABIROUTE_MASTER_SECURITY_REGISTER.md`
- `SabiRoute OSS v1 — Evidence-First Release Inventory Audit/SABIROUTE_WP00_MASTER_DEFECT_REGISTER.md`
- `docs/planning/SABIROUTE_U02_AUTH_ROUTE_BY_ROUTE_AUDIT_2027-01-01.md`
- `src/sabiroute/main.py`
- `src/sabiroute/config/models.py`
- All router modules included by `main.py`
- Relevant U-02 and deferred-router tests.

## Files changed

### `src/sabiroute/config/models.py`

- Added `DeferredFeaturesSettings`.
- Added `SabiRouteConfig.deferred_features`.
- Added consistency validation for tenant/billing/shared-inference/SCIE flags.

### `src/sabiroute/main.py`

- Added explicit opt-in checks for:
  - SCIE
  - MCP
  - admin extensions
  - shared inference
  - tenant routes
  - billing routes
  - legal pages
- Existing outcomes, harness-plane, seat-dashboard, messages, A2A and
  playground opt-ins remain in place.
- Core health/completions/model-discovery/admin/chat routes remain mounted.

### Tests

- `tests/test_u02_auth_route_authorization.py`
  - Default inventory changed from 115 to 52 HTTP operations.
  - Added opt-in tests for deferred router groups.
  - Added invalid/contradictory flag tests.
- Existing deferred behavior suites were updated to opt in where they exercise
  deferred routers.
- Updated SCIE, MCP, lifecycle/retrieval, jobs, audit, shared-inference,
  legal, agent-protocol and U-02 tests to set the explicit opt-in required
  by each route group.

### Registers

- Narrow additive INV-02 remediation notes were added to both registers.

## Route inventory

Baseline:

- Default app: **115** HTTP operations.
- Deferred/default-mounted groups included SCIE, MCP, product/admin
  extensions, shared-inference, legal, tenant/billing surfaces.

Core-only default:

- Default app: **52** HTTP operations.
- Core routes retained: health, completions, model discovery,
  core admin, chat/session/conversation, and public auth.
- Deferred routes absent: SCIE, MCP, admin extensions, shared inference,
  legal, tenant and billing.

The exact before/after method/path inventory is asserted in the U-02 test
module and the baseline output was captured during this run.

## Commands and exit codes

1. `git --no-pager status --short --branch`
   - Exit 0.
2. `git --no-pager rev-parse HEAD`
   - Exit 0.
3. Baseline default OpenAPI inventory
   - Exit 0.
   - `115` HTTP operations.
4. Core-only default OpenAPI inventory
   - Exit 0.
   - `52` HTTP operations.
5. `./.venv/bin/pytest -q tests/test_u02_auth_route_authorization.py`
   - Exit 0.
   - `34 passed`.
6. Deferred-router behavior suite
   - Exit 0.
   - `506 passed`.
7. `./.venv/bin/ruff check ...`
   - Exit 0.
8. `./.venv/bin/mypy src/sabiroute/config/models.py src/sabiroute/main.py`
   - Exit 0.
9. `git --no-pager diff --check`
   - Exit 0.

## Counts

- Baseline default HTTP operations: 115.
- Core-only default HTTP operations: 52.
- U-02 route-gating tests: 34 passed.
- Deferred-router behavior suite: 506 passed.
- Ruff: passed.
- Repository mypy for changed source: passed.
- Diff check: passed.

## Residual risks

- INV-02 remains OPEN pending independent review.
- Tenant/billing routes remain gated by both explicit opt-in and existing
  cloud/billing enablement.
- SCIE remains gated by both explicit opt-in and context-intelligence enablement.
- Static UI/dashboard/portal mounts remain outside HTTP OpenAPI route counting.
- No production readiness or closure conclusion is implied.
