---
name: sabiroute-context-optimizer
description: Configure and troubleshoot SabiRoute SCIE context optimization (gateway optimizers, recovery, developer output) safely and reversibly.
---

# SabiRoute context optimizer

Use this skill when configuring or diagnosing SabiRoute's SCIE context
optimization. It only describes what the SabiRoute gateway/API already
exposes; it never claims the gateway can change a provider's behaviour.

## Ground rules

- SCIE is off by default: `context_intelligence.enabled: false`,
  `mode: observe`. Observe only reports; it never transforms a request.
- Every lossy transform needs a recovery object. `recovery.enabled: true`
  with `recovery.require_recovery_for_lossy: true` is required before any
  lossy optimizer is accepted at config load.
- `fail_open: true` means the original request passes through; it never
  bypasses auth, tenant authorization, rate limits or provider controls.
- Enable optimizers per route, owner-approved: `sabiroute optimization policy set
  <route> --mode safe|balanced --optimizer <name>`. Start with lossless
  (`safe`); only add reversible-lossy in `balanced`; never `aggressive`
  without an explicit owner decision.
- Savings are reported as three separate buckets (`routing`, `cache`,
  `compression`) via `GET /admin/usage/savings`; never sum them into one
  number and never present an estimate as provider-reported.

## Configure

1. Set the `context_intelligence` block in the SabiRoute config (see
   `docs/scie-14-per-route-r64-enablement.md` and
   `SCIE/SCIE_ARCHITECTURE_AND_BUILD_SPECIFICATION.md` §4.2).
2. Preview a route's transform without calling a provider:
   `POST /admin/transform/preview` (the preview uses the same transform as
   the live path).
3. Retrieve any omitted original by its `rec_…` recovery reference:
   `POST /internal/context/recovery/retrieve` with the same tenant and the
   admin key. Recovery objects are tenant-scoped and TTL-bound.

## Developer output (local, opt-in)

- `context_intelligence.developer_output.enabled` defaults to `false`.
- Wrap one command's captured output with
  `sabiroute.context_intelligence.developer_output.optimize_command_output`;
  it returns `(exit_status, stdout, stderr, transform_record)` with exit
  status and stderr untouched.
- `lossy_enabled: true` opts in to the reversible-lossy test summary; it
  needs a recovery store and a `tenant_id`, otherwise the lossless result is
  returned.

## Troubleshoot

- Config rejected: check `recovery.enabled` + `require_recovery_for_lossy`
  (lossy), or `mode: observe` (lossy forbidden in observe).
- `recovery_ref` absent on a lossy result: look at
  `transform_record.lossy_attempt.recovery_failure`
  (`disabled`, `tenant_required`, `storage`, …) — the original was returned.
- A route is not optimizing: confirm the route's optimization policy and
  that the request content type is in `allowed_content_types`.
