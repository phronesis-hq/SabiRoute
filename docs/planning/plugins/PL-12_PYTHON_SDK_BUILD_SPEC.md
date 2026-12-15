# PL-12 — Python Client SDK — Build Specification

**Document type:** Architecture proposal and agent build instruction\
**Status:** Accepted (2026-12-14, owner) — Wave 4 hardening and publication preparation\
**Canonical candidate source:** `ADDITIONAL_PLUGIN_CANDIDATES.md`\
**Suggested phase:** after Phase 26 wire-format freeze; package publication separate\
**Kind:** Python SDK

## 1. Mission

Provide a typed Python client for the frozen SabiRoute HTTP wire contract, with parity for
chat/streaming, models, quota and typed status errors.

## 2. Non-negotiable boundaries

- Python `>=3.11,<3.14`; `uv`-managed.
- Package uses `httpx` only unless an Accepted spec proves another dependency.
- Key input by constructor/environment only.
- No key in repr, logging, exceptions or fixtures.
- No direct provider calls.
- No local routing decisions or local fallback bypass.
- Retry behavior must be idempotency-aware and respect `Retry-After`.

## 3. Tier 0 — Contract and recon

| ID | Item | Size | Proof gate |
|---|---|---:|---|
| PL12-T0-01 | Freeze public client contract | M | Types and methods match recorded fixtures |
| PL12-T0-02 | Map gateway statuses | M | Typed per-status union is complete |
| PL12-T0-03 | Confirm streaming behavior | M | Sync/async parity matrix is documented |

## 4. Tier 1 — Core client

| ID | Item | Size | Proof gate |
|---|---|---:|---|
| PL12-T1-01 | Base URL/key configuration | S | Missing key fails clearly; env/base URL precedence tested |
| PL12-T1-02 | Chat/streaming | M | Recorded contract fixtures pass |
| PL12-T1-03 | Models/list | S | Typed model response passes |
| PL12-T1-04 | Quota/usage | S | Typed quota response passes |

Suggested API:

```python
client = SabiRouteClient(
    api_key=os.environ["SABIROUTE_API_KEY"],
    base_url="https://gateway.example",
)

response = await client.chat.completions.create(...)
async for chunk in await client.chat.completions.stream(...):
    ...
```

## 5. Tier 2 — Safety

| ID | Item | Size | Proof gate |
|---|---|---:|---|
| PL12-T2-01 | Redact secrets from errors | S | Key cannot appear in repr/log/output |
| PL12-T2-02 | Bounded retries | M | Retry-After and attempt limits pass |
| PL12-T2-03 | Idempotency awareness | M | Chat POST is not retried without approved support |
| PL12-T2-04 | Typed denial propagation | S | Gateway denial is preserved as typed error |

## 6. Tier 3 — Distribution

| ID | Item | Size | Proof gate |
|---|---|---:|---|
| PL12-T3-01 | uv package metadata | S | Build and import pass |
| PL12-T3-02 | PyPI publication decision | S | Target and signing policy documented |
| PL12-T3-03 | README and examples | S | Fresh environment can run a recorded fixture |

## 7. Tier 4 — Ecosystem

| ID | Item | Size | Proof gate |
|---|---|---:|---|
| PL12-T4-01 | Contract suite shared with PL-8 | M | Fixture set produces equivalent status types |
| PL12-T4-02 | MCP/CLI interoperability | S | Existing tools use the public contract unchanged |

## 8. Tier 5 — Hardening

| ID | Item | Size | Proof gate |
|---|---|---:|---|
| PL12-T5-01 | Timeout and connection behavior | S | Typed transport failures pass |
| PL12-T5-02 | Streaming cancellation | M | Cancellation closes stream cleanly |
| PL12-T5-03 | Packaging audit | S | Dependency and secret scans pass |

## 9. Acceptance tests

- Recorded chat, streaming, models and quota fixtures pass.
- Typed status errors preserve the gateway response category.
- No direct provider fallback exists.
- Retry helper respects retryability and `Retry-After`.
- API key never appears in logs or representations.

## 10. Owner decisions

- Package name and PyPI namespace.
- Sync/async parity scope.
- Minimum supported Python remains repository-standard.

## 10a. PL12-T3 publication decision record (Wave 4)

- **PL12-T3-01 (package metadata):** the SDK ships **inside the `sabiroute`
  wheel** as `sabiroute.sdk` — no separate distribution. The package version
  is the single source of truth for the SDK version (no independent SDK
  versioning). Proof: `pip`-level build/import of `sabiroute` exposes
  `from sabiroute.sdk import SabiRouteClient` (exercised by
  `tests/test_pl12_sdk_client.py`).
- **PL12-T3-02 (PyPI publication):** target is PyPI under the `sabiroute`
  project name; publication uses **trusted publishing (OIDC)** from CI — no
  long-lived API tokens. This decision record is the policy; the actual
  upload is a separate owner action and is **not** performed by this build.
- **PL12-T3-03 (README and examples):** `src/sabiroute/sdk/README.md` carries
  the quick-start; the recorded-fixture proof is
  `tests/test_pl12_sdk_client.py` (no live gateway, no network).

## 8a. PL12-T5-03 packaging audit (Wave 4)

- Dependency scan: SDK modules (`client.py`, `errors.py`, `models.py`,
  `__init__.py`) import only the standard library plus `httpx`, already a
  runtime dependency declared in `pyproject.toml`. No new dependency is
  introduced by the SDK.
- Secret scan: no literal credentials, tokens, or `sk-` patterns in
  `src/sabiroute/sdk/`; the API key is sourced from the constructor or
  `SABIROUTE_API_KEY` only, is redacted from error text (`redact()` in
  `errors.py`), and never appears in `repr()` (pinned by
  `test_pl12_sdk_client.py`).

## 11. Functional state and error contract

```yaml
client_request:
  endpoint: "/v1/chat/completions"
  api_key_source: "environment_or_constructor"
  attempt: 1
  idempotency_key: null

client_error:
  type: "SabiRouteError"
  http_status: 429
  retryable: true
  retry_after_seconds: 1
  gateway_message: "..."
```

## 12. Parameters and policies

- Timeouts: configurable and bounded.
- Retry: exponential backoff with jitter and attempt cap.
- Streaming: cancellation closes transport cleanly.
- Secret: redact keys from repr and logs.
- Wire format: frozen by Phase 26.
- Transport: `httpx` only unless dependency gate approves another client.

## 13. Recommended stack

- Python `>=3.11,<3.14`, uv package layout.
- httpx and Pydantic/dataclasses used consistently with repository.
- pytest async support and recorded gateway fixtures.
- package build and import audit.

## 14. Delivery sequence

1. Recon frozen fixtures and package conventions.
2. Implement configuration and transport.
3. Implement typed chat/models/quota.
4. Implement streaming and cancellation.
5. Add status errors/retries.
6. Package and run fresh-environment import.

## 15. Definition of Done

Recorded fixture contract, typed status tests, retry/idempotency tests, streaming/cancellation,
dependency audit, fresh package import and no secret leak. No direct provider fallback.

## 16. Master implementation prompt

Implement only the assigned `PL12-*` Tier ID. Begin read-only and use the real Phase 26 contract.
After approval, add the smallest complete vertical slice, run pytest/ruff/mypy/package checks and
stop after proof. Never alter routing or provider behavior.

## Approval block (Wave 4)

Approved by: owner Date: 2026-12-14 Conditions: Wave 4 only: PL12-T3 publication preparation and PL12-T5 hardening, including the gateway success-path `Idempotency-Key` dedupe the SDK retry rule depends on (implemented in Wave 4, PL12-T5: `src/sabiroute/idempotency.py` — one provider execution per (tenant, key), TTL/size bounded, replay header `X-SabiRoute-Idempotency: replayed`, payload mismatch → 409 `idempotency_key_conflict`; proof `tests/test_pl12_t5_idempotency.py`). PyPI upload is a separate owner action; no upload is performed by this build.
