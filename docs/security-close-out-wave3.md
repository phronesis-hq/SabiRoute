# Security close-out, remediation wave 3 (SEC-01..05)

Status: implemented 2026-12-17 on `feat/rem-wave3-security-b`.

## SEC-01 — registry index integrity

`fetch_index` now refuses any scheme other than https, reads at most
`MAX_INDEX_BYTES` (2 MiB) before parsing, and accepts an `expected_sha256`
that is checked against the raw body. `read_index` applies the same digest
check to a local file. `index_digest(data)` produces the value an operator
publishes out of band.

The index already carried `index_sha256` over its entries. That field catches
an edit made after the index was built, but an attacker who rewrites the
entries can recompute it. The out-of-band digest is the check that binds the
document to its publisher, so a rewritten index fails even when it is
internally consistent.

Entry signing stays deferred. `validate_registry_entry` still requires
`signature` to be null, which is the PL-11 §2 contract and is pinned by
`tests/test_pl11_t0_registry.py::test_signature_must_be_null`. The out-of-band
index digest is the compensating control until a signing threat model is
accepted.

## SEC-04 — provider `api_base`

`LiteLLMParams.api_base` is validated at config load. The scheme must be http
or https, the host must be present, and the host must not be a cloud metadata
name or a link-local or metadata address (`169.254.0.0/16`,
`100.100.100.200`, `fd00:ec2::254`, `fe80::/10`). The check is literal and does
no DNS resolution, so validation stays deterministic.

## SEC-02 — exception text in admin responses

Four admin sites and two completion sites returned `str(exc)` to the caller.
Each now returns a fixed message with a typed code, matching the pattern at
`admin.py`'s key-reconciliation handler. The affected types are
`unknown_timezone`, `unknown_protocol`, `invalid_policy_override`,
`invalid_budget`, `budget_request_unsupported` and the quota equivalent.

## SEC-03 — export guard

`export_guard.violations` was a tested API that nothing called: the export
path only dropped credential-shaped values. `otel._attributes` now runs the
full guard, so a forbidden field name is dropped as well.

## SEC-05 — SabiChat rate limiting

`SabiChatService` uses `RedisFixedWindowLimiter` when the gateway has a Redis
client, so the counter is shared by every worker and uses the Redis server
clock. Without Redis it falls back to `FixedWindowLimiter`, whose limit is per
process. Both limiters are async at the call site, so the choice is invisible
to the endpoints.
