# INV-02 / SEC-A2 Blocker-Fix Handoff

Date: 2027-01-01

## Scope

Test-only plus bounded implementation fixes for the two independent-review
blockers: strict SCIE opt-in and tenant migration fixture opt-in. No finding
is closed.

## Initial and final Git state

- Branch: `main`
- HEAD: `c961d9a3a70d5ab82a1c78ced8ed586f010cda33`
- Initial/final upstream state: `ahead 1, behind 2`
- Worktree remained deliberately dirty.
- No Git mutation was performed.

## Files read

- `docs/planning/SABIROUTE_INV02_DEFAULT_MOUNT_INDEPENDENT_REVIEW_2027-01-01.md`
- `docs/planning/SABIROUTE_INV02_DEFAULT_MOUNT_REMEDIATION_HANDOFF_2027-01-01.md`
- `src/sabiroute/main.py`
- `src/sabiroute/config/models.py`
- `config/config.yaml`
- `tests/test_s2_tenant_scoped_keys.py`
- `tests/test_s3_workspace_budgets.py`
- `tests/test_s4a_entitlement_wiring.py`
- `tests/test_u02_auth_route_authorization.py`

## Files changed

### `src/sabiroute/main.py`

- `scie_enabled` now depends only on `deferred_features.scie`.

### `src/sabiroute/config/models.py`

- Added cross-check that `context_intelligence.enabled=true` requires
  `deferred_features.scie=true`.
- Kept contradictory combinations fail-closed.

### Tenant fixtures

- `tests/test_s2_tenant_scoped_keys.py`
- `tests/test_s3_workspace_budgets.py`
- `tests/test_s4a_entitlement_wiring.py`

Each tenant fixture now sets `deferred_features.tenant=true`.
Billing fixture state also sets `billing=true` and shared-inference fixture
state sets the flags required by shared-inference.

### Config documentation

- `config/config.yaml` now documents exact deferred feature migration flags
  and the 404 behavior for omitted flags.

### Handoff/register

- Existing INV-02 handoff and both register entries received the blocker-fix
  evidence.

## Migration behavior

- Existing tenant deployments: set `deferred_features.tenant=true`.
- Existing billing deployments: set both `deferred_features.tenant=true` and
  `deferred_features.billing=true`, plus `billing.enabled=true`.
- SCIE: set `deferred_features.scie=true` and
  `context_intelligence.enabled=true`.
- MCP: set `deferred_features.mcp=true`.
- Admin extensions: set `deferred_features.admin_extensions=true`.
- Shared inference: set both admin extensions and shared-inference flags.
- Legal: set `deferred_features.legal=true`.
- Omitted or false flags leave routes absent and return 404.

## Commands and exit codes

1. Tenant scoped keys:
   `./.venv/bin/pytest -q tests/test_s2_tenant_scoped_keys.py`
   - Exit 0.
   - `26 passed`.
2. Workspace budgets:
   `./.venv/bin/pytest -q tests/test_s3_workspace_budgets.py`
   - Exit 0.
   - `31 passed`.
3. Wallet entitlement:
   `./.venv/bin/pytest -q tests/test_s4a_entitlement_wiring.py`
   - Exit 0.
   - `10 passed`.
4. U-02/INV-02 and deferred suite:
   `./.venv/bin/pytest -q tests/test_u02_auth_route_authorization.py tests/test_scie_01_contracts.py tests/test_scie_05_recovery.py tests/test_scie_07_mcp_optimizer.py tests/test_scie_08_query_retrieval.py tests/test_scie_09_codebase_intelligence.py tests/test_scie_10_conversation_management.py tests/test_scie_11_semantic_backend.py tests/test_tbr08_mcp_server.py tests/test_pl1_sabiroute_mcp.py tests/test_fs006_phase34_lifecycle.py tests/test_fs006_phase35_retrieval.py tests/test_p7_jobs_api.py tests/test_p6_audit.py tests/test_shared_inference.py tests/test_s4b_legal_pages.py tests/test_tbr17_playground.py tests/test_fs001_messages_route.py tests/test_tbr15_agent_protocols.py`
   - Exit 0.
   - `507 passed`.
5. PG-gated S4-D2/S4R-08 selection:
   - Exit 0.
   - `74 passed, 3 skipped`.
6. Ruff:
   - Exit 0.
7. Mypy:
   - Exit 0 for `src/sabiroute/config/models.py src/sabiroute/main.py`.
8. `git --no-pager diff --check`
   - Exit 0.

## Counts

- Tenant suite: 26 passed.
- Workspace suite: 31 passed.
- Wallet suite: 10 passed.
- U-02/deferred suite: 507 passed.
- PG-gated selection: 74 passed, 3 skipped.

## Residual risks

- INV-02 remains OPEN pending independent re-review.
- Top-level `SabiRouteConfig.extra="allow"` remains; nested
  `DeferredFeaturesSettings.extra="forbid"` is strict.
- Existing non-tenant deployments need migration opt-ins for each desired
  deferred surface.
