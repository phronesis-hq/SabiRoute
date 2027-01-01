# U-07 / SEC-A10 Independent-Review Fix Handoff

Date: 2027-01-01

## Scope

This handoff records fixes to the independent-review blockers for the bounded
U-07 / SEC-1 / SEC-SSRF-CONNECT / SEC-A10 remediation. U-07 remains OPEN.
No finding is closed or redefined.

No Git mutation was performed.

## Owner acceptance

The owner accepts the bounded SSRF remediation fixes and the independent
re-review verdict `ACCEPTED WITH CONDITIONS` for the confirmed reproductions.
U-07 / SEC-1 / SEC-SSRF-CONNECT / SEC-A10 remains OPEN. Proxy rerouting, IPv6
mixed answers, resolved-address logging, and unconfirmed httpx/urllib call sites
remain residual and out of scope pending separate authorization. This acceptance
does not imply production readiness or finding closure.

## Initial and final Git state

- Initial branch: `main`
- Initial upstream state: `ahead 1, behind 2`
- Initial HEAD: `c961d9a3a70d5ab82a1c78ced8ed586f010cda33`
- Initial worktree: deliberately dirty with pre-existing tracked modifications
  and untracked paths.
- Final branch: `main`
- Final upstream state: `ahead 1, behind 2`
- Final HEAD: `c961d9a3a70d5ab82a1c78ced8ed586f010cda33`
- Final worktree: pre-existing state preserved, with only the additive and
  narrowly assigned SSRF files changed.

## Files read

- `docs/planning/SABIROUTE_U07_SSRF_INDEPENDENT_REVIEW_2027-01-01.md`
- `src/sabiroute/security/outbound.py`
- `src/sabiroute/onboarding/live.py`
- `tests/test_outbound_url_security.py`
- `SabiRoute OSS v1 — Evidence-First Release Inventory Audit/SABIROUTE_MASTER_SECURITY_REGISTER.md`
- `SabiRoute OSS v1 — Evidence-First Release Inventory Audit/SABIROUTE_WP00_MASTER_DEFECT_REGISTER.md`

## Files changed

### `src/sabiroute/security/outbound.py`

- `_resolve_host`: removed `allow_private`; DNS answers now always use the
  default forbidden-range check.
- `validate_outbound_url`: removed `allow_private`; literal and resolved
  destinations always use the default forbidden-range policy.
- `validated_urlopen`: removed `allow_private`.
- `_ValidatedAsyncNetworkBackend`: removed `allow_private`; connects only
  using the already validated address.
- `pinned_async_httpx_transport`: removed `allow_private`; removed the
  unnecessary type ignore and corrected the pool backend assignment.
- Tuple return typing is explicit for literal addresses.

### `src/sabiroute/onboarding/live.py`

- `_urllib_fetch`: removed the unsafe `allow_private=True` call.
- `_urllib_probe`: removed the unsafe `allow_private=True` call.

### `tests/test_outbound_url_security.py`

- Added onboarding fetch regressions for metadata IPv4, link-local IPv6,
  and private IPv4 targets.
- Added onboarding probe regressions for metadata IPv4, link-local IPv6,
  and private IPv4 targets.
- Retained public HTTPS literal acceptance.
- Redirect test now uses the safe default policy.

### Register files

- Added narrow additive U-07 OPEN/re-review notes to:
  - `SabiRoute OSS v1 — Evidence-First Release Inventory Audit/SABIROUTE_MASTER_SECURITY_REGISTER.md`
  - `SabiRoute OSS v1 — Evidence-First Release Inventory Audit/SABIROUTE_WP00_MASTER_DEFECT_REGISTER.md`

### Handoff

- Added this file.

## Commands and exit codes

All commands ran from the repository root.

1. `git --no-pager status --short --branch`
   - Exit 0.
2. `git --no-pager rev-parse HEAD`
   - Exit 0.
   - HEAD: `c961d9a3a70d5ab82a1c78ced8ed586f010cda33`.
3. `./.venv/bin/ruff check src/sabiroute/security/outbound.py src/sabiroute/onboarding/live.py tests/test_outbound_url_security.py`
   - Exit 1 initially for test import order.
   - Corrected and reran as part of final ruff command.
4. `./.venv/bin/mypy src/sabiroute/security/outbound.py src/sabiroute/config/validation.py src/sabiroute/harness/plugin_registry.py src/sabiroute/security/oidc.py src/sabiroute/onboarding/live.py src/sabiroute/context_intelligence/semantic/adapter.py src/sabiroute/monitoring/webhooks.py`
   - Exit 0.
   - Success: no issues found in 7 source files.
5. `./.venv/bin/python -m compileall -q src/sabiroute/security/outbound.py src/sabiroute/onboarding/live.py tests/test_outbound_url_security.py`
   - Exit 0.
6. `./.venv/bin/pytest -q tests/test_outbound_url_security.py`
   - Exit 0.
   - `20 passed`.
7. `./.venv/bin/pytest -q tests/test_fs002_webhooks.py tests/test_fs002_webhook_events.py tests/test_p6_oidc.py tests/test_sc_t7_02_plugin_index.py tests/test_scie_11_semantic_backend.py tests/test_rem_wave2_plugin_discovery.py`
   - Exit 0.
   - `136 passed`.
8. `./.venv/bin/pytest -q tests/test_s4_d2_04_od3_quarantine_persistence.py tests/test_s4_d2_04_phase1_verifier_wiring.py tests/test_s4_d2_04_phase2_gap_closure.py tests/test_s4_d2_04_phase2_offline_signer_wiring.py tests/test_s4_d2_admin_replay_containment.py tests/test_s4_d2_phase0_provenance.py tests/test_s4_d2_provider_response_loss.py tests/test_fs013_offline_queue.py tests/test_fs013_queue_http.py`
   - Exit 0.
   - `138 passed, 1 skipped`.
9. `./.venv/bin/ruff check src/sabiroute/security/outbound.py src/sabiroute/config/validation.py src/sabiroute/harness/plugin_registry.py src/sabiroute/security/oidc.py src/sabiroute/onboarding/live.py src/sabiroute/context_intelligence/semantic/adapter.py src/sabiroute/monitoring/webhooks.py tests/test_outbound_url_security.py`
   - Exit 0.
   - All checks passed.
10. `./.venv/bin/mypy src/sabiroute/security/outbound.py src/sabiroute/config/validation.py src/sabiroute/harness/plugin_registry.py src/sabiroute/security/oidc.py src/sabiroute/onboarding/live.py src/sabiroute/context_intelligence/semantic/adapter.py src/sabiroute/monitoring/webhooks.py`
    - Exit 0.
    - Success: no issues found in 7 source files.
11. `./.venv/bin/python -m compileall -q src/sabiroute/security/outbound.py src/sabiroute/config/validation.py src/sabiroute/harness/plugin_registry.py src/sabiroute/security/oidc.py src/sabiroute/onboarding/live.py src/sabiroute/context_intelligence/semantic/adapter.py src/sabiroute/monitoring/webhooks.py tests/test_outbound_url_security.py`
    - Exit 0.
12. Inline public/forbidden policy probe
    - Exit 0.
    - Metadata IPv4, link-local IPv6, and private IPv4: blocked.
    - Public `93.184.216.34`: accepted.

## Counts

- Focused SSRF suite: 20 passed.
- Relevant existing suites: 136 passed.
- S4-D2/queue suites: 138 passed, 1 skipped.
- Ruff: passed.
- Mypy: passed, 7 source files.
- Compileall: passed.

## Residual risks

- Proxy/environment rerouting remains unverified.
- IPv6 mixed-answer behavior remains unverified.
- Internal-address disclosure in errors/logs remains unverified.
- Unconfirmed HTTPX and urllib call sites remain unchanged.
- U-07 remains OPEN pending independent re-review.

## Next step

Independent re-review should verify removal of the blanket private bypass,
onboarding regressions, backend typing, and rerun evidence. No activation or
finding closure is authorized.
