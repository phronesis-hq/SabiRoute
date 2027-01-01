# U-07 / SEC-1 / SEC-SSRF-CONNECT / SEC-A10 Remediation Handoff

Date: 2027-01-01

## Scope and status

This handoff records bounded implementation of the confirmed reproductions
in `SABIROUTE_U07_SSRF_INVESTIGATION_2027-01-01.md`. It does not close
U-07 / SEC-1 / SEC-SSRF-CONNECT / SEC-A10. Independent review remains
required. No finding ID was redefined or closed.

No Git mutation was performed: no commit, stage, push, pull, fetch,
checkout, switch, branch, tag, worktree, reset, rebase, stash or clean.

## Initial and final Git state

- Initial branch: `main`
- Initial upstream state: `ahead 1, behind 2`
- Initial HEAD: `c961d9a3a70d5ab82a1c78ced8ed586f010cda33`
- Initial state: deliberately dirty, with extensive pre-existing tracked
  modifications and untracked paths.
- Final branch: `main`
- Final upstream state: `ahead 1, behind 2`
- Final HEAD: `c961d9a3a70d5ab82a1c78ced8ed586f010cda33`
- Final state: same pre-existing dirty state plus the additive files and
  edits listed below. No pre-existing tracked or untracked path was reset,
  removed or overwritten.

## Files read

- `docs/planning/SABIROUTE_U07_SSRF_INVESTIGATION_2027-01-01.md`
- `SabiRoute OSS v1 — Evidence-First Release Inventory Audit/SABIROUTE_MASTER_SECURITY_REGISTER.md`
- `SabiRoute OSS v1 — Evidence-First Release Inventory Audit/SABIROUTE_WP00_MASTER_DEFECT_REGISTER.md`
- `src/sabiroute/config/validation.py`
- `src/sabiroute/config/models.py`
- `src/sabiroute/harness/plugin_registry.py`
- `src/sabiroute/security/oidc.py`
- `src/sabiroute/onboarding/live.py`
- `src/sabiroute/context_intelligence/config.py`
- `src/sabiroute/context_intelligence/semantic/adapter.py`
- `src/sabiroute/monitoring/webhooks.py`
- Existing outbound call sites and URL/network helper candidates located
  by repository search, including `providers/litellm_client.py`,
  `billing/fx.py`, `billing/providers/polar.py`,
  `billing/providers/paystack.py`, `seat_supervisor_cli.py`,
  `agent_protocols/acp.py`, `api/chat.py`, `api/playground.py`, and
  `sdk/client.py`.

## Files changed

### Added

- `src/sabiroute/security/outbound.py`
  - `OutboundUrlError`: lines 22-24.
  - `ValidatedOutboundUrl`: lines 27-40.
  - `validate_outbound_url`: lines 125-180.
  - `validated_urlopen`: lines 183-201.
  - `_ValidatedAsyncNetworkBackend.connect_tcp`: lines 207-230.
  - `pinned_async_httpx_transport`: lines 235-250.
- `tests/test_outbound_url_security.py`
  - literal/private/metadata rejection: lines 35-37.
  - private DNS answer rejection: lines 40-55.
  - public HTTPS acceptance: lines 58-61.
  - httpx connect-time rebind rejection: lines 65-102.
  - urllib redirect rejection: lines 125-135.
- `docs/planning/SABIROUTE_U07_SSRF_REMEDIATION_HANDOFF_2027-01-01.md`

### Modified

- `src/sabiroute/config/validation.py`
  - `_validate_webhooks`: lines 128-158.
- `src/sabiroute/harness/plugin_registry.py`
  - `fetch_index`: lines 588-632.
  - `fetch_index_digest`: lines 639-678.
- `src/sabiroute/security/oidc.py`
  - `fetch_jwks_from`: lines 265-287.
- `src/sabiroute/onboarding/live.py`
  - `_urllib_fetch`: lines 150-167.
  - `_urllib_probe`: lines 169-190.
- `src/sabiroute/context_intelligence/semantic/adapter.py`
  - `LLMLingua2Adapter.compress` remote branch: lines 65-83.
- `src/sabiroute/monitoring/webhooks.py`
  - `WebhookDispatcher._post`: lines 263-283.
- `SabiRoute OSS v1 — Evidence-First Release Inventory Audit/SABIROUTE_MASTER_SECURITY_REGISTER.md`
  - §4.10 remediation implementation note: lines 575-590.
- `SabiRoute OSS v1 — Evidence-First Release Inventory Audit/SABIROUTE_WP00_MASTER_DEFECT_REGISTER.md`
  - U-07 remediation implementation note: lines 778-787.

## Implementation evidence

- One centralized validator resolves A/AAAA answers, rejects forbidden
  ranges, normalizes decimal/octal/hex integer IPv4 literals, and returns
  the validated resolved address.
- The validator rejects loopback, private, link-local, multicast,
  unspecified, reserved and metadata destinations, including IPv4-mapped
  IPv6 forms.
- Confirmed urllib call sites validate before opening and disable redirects.
- Webhook httpx delivery revalidates before creating the client and pins
  the resolved address in the httpx network backend for each TCP connection.
- Existing private HTTP provider behavior is retained only for the
  onboarding provider fetch/probe path, through an explicit
  `allow_private=True` policy. Public and HTTPS behavior remains fail-closed.
- No silent fallback to unvalidated calls was added.

## Commands and exit codes

All commands were run from the repository root.

1. `git --no-pager status --short --branch`
   - Exit 0.
   - Recorded branch/upstream state and the deliberately dirty worktree.
2. `git --no-pager rev-parse HEAD`
   - Exit 0.
   - Returned `c961d9a3a70d5ab82a1c78ced8ed586f010cda33`.
3. `git --no-pager diff --stat`
   - Exit 0.
   - Read-only inspection of the initial worktree diff.
4. `find ...` register discovery command
   - Exit 0.
5. `./.venv/bin/python -m compileall -q ...`
   - Exit 0 on final run.
6. `./.venv/bin/ruff check ...`
   - First run: exit 1 because `_validate_webhooks` needed explicit exception
     chaining.
   - Final run: exit 0.
7. Inline centralized validator probes
   - Exit 0.
   - Confirmed decimal/octal/hex, loopback, private, metadata, IPv6,
     and IPv4-mapped IPv6 rejection; public IPv4 HTTPS acceptance.
8. `./.venv/bin/pytest -q tests/test_outbound_url_security.py`
   - Exit 0.
   - `14 passed`.
9. Existing relevant suites:
   `tests/test_fs002_webhooks.py`,
   `tests/test_fs002_webhook_events.py`,
   `tests/test_p6_oidc.py`,
   `tests/test_sc_t7_02_plugin_index.py`,
   `tests/test_scie_11_semantic_backend.py`,
   `tests/test_rem_wave2_plugin_discovery.py`
   - Exit 0.
   - `136 passed`.
10. S4-D2 queue and queue HTTP suites:
    `tests/test_s4_d2_04_od3_quarantine_persistence.py`,
    `tests/test_s4_d2_04_phase1_verifier_wiring.py`,
    `tests/test_s4_d2_04_phase2_gap_closure.py`,
    `tests/test_s4_d2_04_phase2_offline_signer_wiring.py`,
    `tests/test_s4_d2_admin_replay_containment.py`,
    `tests/test_s4_d2_phase0_provenance.py`,
    `tests/test_s4_d2_provider_response_loss.py`,
    `tests/test_fs013_offline_queue.py`,
    `tests/test_fs013_queue_http.py`
    - Exit 0.
    - `138 passed, 1 skipped`.
11. Final focused ruff check
    - Exit 0.
12. Final compileall check
    - Exit 0.

## Counts

- Focused new regressions: 14 passed.
- Existing relevant security/delivery suites: 136 passed.
- S4-D2 queue and other relevant suites: 138 passed, 1 skipped.
- Final modified source/test ruff: passed.
- Final compileall: passed.

## Residual risks and unverified gaps

These remain unchanged and are explicitly not claimed fixed:

- Proxy/environment rerouting through `HTTP_PROXY`, `HTTPS_PROXY`, or
  `NO_PROXY`.
- IPv6 mixed-answer behavior beyond the literal and focused resolved-address
  cases.
- Internal-address disclosure in errors/logs.
- Unmodified `httpx` call sites:
  `providers/litellm_client.py`, `billing/fx.py`,
  `billing/providers/polar.py`, and `billing/providers/paystack.py`.
- Structurally similar urllib call sites not reproduced in the investigation,
  including `seat_supervisor_cli.py:3941-3955`.
- Tenant OIDC inherits the OIDC fetch behavior; no separate activation or
  behavior change was made.

The existing local/private provider behavior in `onboarding/live.py` remains
explicit and bounded by the existing provider-base URL policy. Independent
review must decide whether that exception is acceptable for release.

## Next step

Independent review should verify the helper's IP policy, httpx pinning
behavior, urllib redirect refusal and the register evidence, then decide
whether U-07 can advance. No activation or further outbound-path expansion
was performed.
