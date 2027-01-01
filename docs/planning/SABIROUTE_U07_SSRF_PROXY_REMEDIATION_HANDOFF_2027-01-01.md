# U-07 / SEC-A10 Proxy-Environment Remediation Handoff

Date: 2027-01-01

## Scope

This handoff records the bounded fix for the confirmed proxy environment
rerouting residual. U-07 / SEC-1 / SEC-SSRF-CONNECT / SEC-A10 remains OPEN.
No finding is closed.

No Git mutation was performed.

## Owner acceptance

The owner accepts the bounded proxy-environment rerouting fix and the
independent re-review verdict `ACCEPTED WITH CONDITIONS` with no required
changes. U-07 / SEC-1 / SEC-SSRF-CONNECT / SEC-A10 remains OPEN. IPv6
mixed-answer behaviour, resolved-address logging, unconfirmed HTTPX/urllib
call sites and the future proxy re-enablement policy remain out of scope
pending separate owner authorization. This acceptance does not imply production
readiness or finding closure.

## Initial and final Git state

- Branch: `main`
- HEAD:
  `c961d9a3a70d5ab82a1c78ced8ed586f010cda33`
- Initial/final upstream state: `ahead 1, behind 2`
- Worktree remained deliberately dirty with pre-existing changes.
- No source/test/config edits outside the bounded proxy remediation were
  intentionally made.

## Files read

- `docs/planning/SABIROUTE_U07_SSRF_RESIDUAL_REPRODUCTION_2027-01-01.md`
- `docs/planning/SABIROUTE_U07_SSRF_INDEPENDENT_REREVIEW_2027-01-01.md`
- `src/sabiroute/security/outbound.py`
- `src/sabiroute/harness/plugin_registry.py`
- `src/sabiroute/security/oidc.py`
- `src/sabiroute/onboarding/live.py`
- `src/sabiroute/context_intelligence/semantic/adapter.py`
- `src/sabiroute/monitoring/webhooks.py`
- `tests/test_outbound_url_security.py`

## Files changed

### `src/sabiroute/security/outbound.py`

- `validated_urlopen`: builds an opener with `ProxyHandler({})`, preventing
  ambient proxy selection while retaining redirect refusal.
- `pinned_async_httpx_transport`: forces `trust_env=False`, preventing ambient
  HTTPX proxy discovery in the custom transport.

### `src/sabiroute/monitoring/webhooks.py`

- `WebhookDispatcher._post`: sets `trust_env=False` on both the pinned
  transport and its HTTPX client.

### `tests/test_outbound_url_security.py`

- Added loopback proxy-stub tests for urllib and HTTPX.
- Sets `HTTP_PROXY`, `HTTPS_PROXY`, `ALL_PROXY`, and `NO_PROXY`.
- Verifies a public-like validated destination reaches a local test server
  path through the direct validated transport.
- Verifies a blocked target does not reach the proxy stub.

### Registers

- Added narrow §4.10 OPEN proxy-remediation notes to the security and defect
  registers.

## Proxy behavior

Ambient proxy variables are now ignored on the validated urllib path and
the pinned HTTPX webhook path. This prevents `HTTP_PROXY`, `HTTPS_PROXY`,
`ALL_PROXY`, and `NO_PROXY` from silently rerouting validated destinations.

No proxy config knob or default was added. Re-enabling proxy support requires
a separate owner decision and a validated, owner-configured proxy policy.
Until then, deployments requiring a proxy must use an explicitly approved
future proxy mechanism rather than ambient environment variables.

## Commands and exit codes

All commands ran from the repository root.

1. `git --no-pager status --short --branch`
   - Exit 0.
2. `git --no-pager rev-parse HEAD`
   - Exit 0.
3. `./.venv/bin/pytest -q tests/test_outbound_url_security.py`
   - Exit 0.
   - `23 passed`.
4. Relevant existing suites
   - Exit 0.
   - `136 passed`.
5. S4-D2/queue suites
   - Exit 0.
   - `138 passed, 1 skipped`.
6. Scoped ruff check
   - Exit 0.
   - All checks passed.
7. Scoped mypy check
   - Exit 0.
   - Success: no issues found in 7 source files.
8. `git --no-pager diff --check`
   - Exit 0.

## Counts

- Focused SSRF/proxy suite: 23 passed.
- Relevant existing suites: 136 passed.
- S4-D2/queue suites: 138 passed, 1 skipped.
- Ruff: passed.
- Mypy: passed for 7 source files.
- Diff check: passed.

## Residual risks

- IPv6 mixed-answer behavior remains unverified.
- Resolved-address log leakage remains unverified.
- Unconfirmed HTTPX and urllib call sites remain unchanged.
- Proxy support is intentionally disabled until an owner-approved validated
  proxy policy/configuration exists.
- U-07 remains OPEN pending independent re-review.
