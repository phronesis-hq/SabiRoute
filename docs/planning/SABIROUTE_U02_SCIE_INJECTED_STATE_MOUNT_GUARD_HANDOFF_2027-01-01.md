# U-02 SCIE Injected-State Mount Guard — Handoff

**Date:** 2027-01-01
**Status:** Implemented and locally verified; independent review/owner
acceptance remains required. **U-02 remains OPEN.**

## Change

The SCIE router gate in `src/sabiroute/main.py:427-433,459` now requires both
`deferred_features.scie` and `context_intelligence.enabled`. This adds
defense-in-depth for `create_app(state=...)`, whose injected `GatewayState`
may contain a Pydantic `model_copy(update=...)` that bypassed model validation.
No validator in `config/models.py` was changed. No other router gate was
changed.

Added
`test_scie_mount_fails_closed_for_unvalidated_injected_config`
(`tests/test_u02_auth_route_authorization.py:417-450`). It proves the invalid
injected combination leaves 52 HTTP operations and no SCIE OpenAPI paths; the
valid combination retains 74 operations. Existing
`test_default_app_route_inventory_and_auth_dependency` (lines 301-316) covers
the default 52 routes, and `test_deferred_router_groups_are_opt_in` (lines
323-386) covers conditional mount presence; the exact valid SCIE count is
asserted in the new regression because no existing automated SCIE count test
was present.

SCIE route fixtures were aligned with the stricter umbrella gate:

- `tests/test_scie_01_contracts.py:619-650` explicitly enables context
  intelligence when mounting SCIE. The policy endpoint test now asserts the
  mounted endpoint reports context enabled; default-disabled config behavior
  remains asserted in its config test, while the new regression proves the
  endpoint is absent for disabled context.
- `tests/test_scie_05_recovery.py:450-470,565-570,972-985` keeps the
  context umbrella enabled when exercising recovery routes; the two disabled
  recovery cases now disable the recovery subfeature rather than the umbrella,
  preserving their 503 behavior under the new mount contract.

The canonical WP00 register now contains the previously misplaced conditional
route note, copied verbatim from the 208-line planning copy, at
`SabiRoute OSS v1 — Evidence-First Release Inventory Audit/SABIROUTE_WP00_MASTER_DEFECT_REGISTER.md:690-708`.
The security register already contained that conditional-route note; it
received only the new additive SCIE guard note at
`SabiRoute OSS v1 — Evidence-First Release Inventory Audit/SABIROUTE_MASTER_SECURITY_REGISTER.md:645-655`.
Both additions leave U-02 OPEN and claim no finding closure or activation.

## Route inventory after change

Local `create_app()` / `app.openapi()` probe, counting GET/POST/PUT/PATCH/
DELETE operations:

| Configuration | Operations |
|---|---:|
| Default | 52 |
| SCIE with context enabled | 74 |
| MCP | 53 |
| Admin extensions | 82 |
| Admin extensions + queue | 88 |
| Shared inference | 84 |
| Tenant | 80 |
| Billing | 90 |
| Legal | 54 |
| Harness seats | 53 |
| Seat dashboard | 73 |
| Outcomes | 55 |
| Playground | 53 |

All counts match the pre-change evidence. Schema-hidden aliases/assets remain
outside these OpenAPI counts.

## Validation

All commands ran from the repository root. Tests and route probes were local;
no provider, external network, production resource, or PostgreSQL connection
was used.

| Command | Exit | Result |
|---|---:|---|
| `./.venv/bin/pytest -q tests/test_u02_auth_route_authorization.py::test_scie_mount_fails_closed_for_unvalidated_injected_config` | 0 | 1 passed. |
| `./.venv/bin/pytest -q tests/test_u02_auth_route_authorization.py` | 0 | 40 passed. |
| `./.venv/bin/pytest -q tests/test_scie_01_contracts.py` | 0 | 41 passed. |
| `./.venv/bin/pytest -q tests/test_scie_*.py` | 0 | 529 passed. |
| `./.venv/bin/pytest -q tests/test_u02_auth_route_authorization.py tests/test_s1_sessions_and_roles.py tests/test_s2_tenant_scoped_keys.py tests/test_s3_workspace_budgets.py tests/test_s4a_entitlement_wiring.py tests/test_fs008_sabicrew.py tests/test_phase46_seat_dashboard.py tests/test_fs011_outcomes.py tests/test_tbr17_playground.py tests/test_tbr08_mcp_server.py tests/test_shared_inference.py tests/test_s4b_legal_pages.py tests/test_scie_01_contracts.py tests/test_scie_03_cache_alignment.py tests/test_scie_05_recovery.py tests/test_scie_07_mcp_optimizer.py tests/test_scie_08_query_retrieval.py tests/test_scie_09_codebase_intelligence.py tests/test_scie_10_conversation_management.py tests/test_scie_11_semantic_backend.py tests/test_scie_12_control_plane_hooks.py tests/test_fs006_phase34_lifecycle.py tests/test_p6_audit.py tests/test_p7_jobs_api.py tests/test_tbr15_agent_protocols.py` | 0 | 706 passed; one existing Starlette cookie deprecation warning. |
| `./.venv/bin/ruff check src/sabiroute/main.py tests/test_u02_auth_route_authorization.py tests/test_scie_01_contracts.py tests/test_scie_05_recovery.py` | 0 | All checks passed. |
| `./.venv/bin/mypy --follow-imports=skip --disable-error-code=untyped-decorator src/sabiroute/main.py tests/test_u02_auth_route_authorization.py tests/test_scie_01_contracts.py tests/test_scie_05_recovery.py` | 1 | 75 existing strict-mypy diagnostics across the three checked files: test annotation/typing diagnostics and the pre-existing unused `type: ignore[arg-type]` at `main.py:415`. No diagnostic points to the new gate or regression assertions. |
| `./.venv/bin/mypy --follow-imports=skip --disable-error-code=untyped-decorator --disable-error-code=unused-ignore src/sabiroute/main.py tests/test_u02_auth_route_authorization.py` | 0 | No issues in 2 source files; suppresses only the existing unused-ignore diagnostic for this focused source/regression check. |
| `./.venv/bin/python` local route-inventory probe using `make_config`, `build_gateway_state`, `create_app`, and `app.openapi()` | 0 | Every count in the route table matched. |
| `git --no-pager diff --check` | 0 | No tracked-diff whitespace errors. |
| PG-gated S4-D2/S4R-08 selection | Not run | `SABIROUTE_TEST_PG_URL` was empty; no URL was reconstructed and no DB was contacted. |

Validation iteration: before test-fixture alignment, SCIE-01 returned 2
failures/39 passes; the full SCIE selection returned 6 failures/523 passes;
the combined selection returned 6 failures/700 passes. The failures were
SCIE-01 and SCIE-05 route requests receiving 404 because their fixtures had
SCIE on but context intelligence off. After updating only those SCIE fixtures
to exercise mounted, valid configurations, the runs above passed. The
recovery-disabled tests still exercise disabled recovery and retain their 503
assertions.

The direct mypy command over all four touched Python files remains nonzero on
pre-existing strict annotation/unused-ignore diagnostics. The focused mypy
command above passed without changing or suppressing other diagnostics.

## Git state and residuals

- Initial: branch `main`, HEAD
  `c961d9a3a70d5ab82a1c78ced8ed586f010cda33`, upstream `origin/main`,
  ahead 1 / behind 2, 399 existing short-status paths.
- Final: branch, HEAD, and upstream relation unchanged. The handoff is the
  only newly added path; all pre-existing dirty files were preserved.
- No stage, commit, push, pull, fetch, checkout, branch, reset, rebase, stash,
  clean, or other Git mutation occurred.
- Existing A2A per-key/process-local limitations, organization-archive fixture
  gap, partial route-by-route authorization matrix, absent paid-plan
  enforcement claim, and PG-gated evidence remain as previously recorded.
- U-02 remains OPEN. Independent re-review and owner acceptance are required;
  no finding closure or production-readiness claim is made.
