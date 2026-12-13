# PL-13 — Provider Adapter Packs — Build Specification

**Document type:** Architecture proposal and agent build instruction\
**Status:** Accepted (2026-12-13, owner) — Tiers 0–5 (PL13-T0-01..03, PL13-T1-01..04, PL13-T2-01..05, PL13-T3-01..03, PL13-T4-01..03, PL13-T5-01..03); built 2026-12-13 on feat/sabiroute-routing-foundation; no phase number assigned\
**Approval:** recorded in `docs/planning/APPROVALS.md` ("PL-13 Tier 0"); D13 register inclusion accepted 2026-12-13 does not itself authorize later tiers\
**Canonical candidate source:** `ADDITIONAL_PLUGIN_CANDIDATES.md`\
**Suggested phase:** after Engine Contract 49 and provider conformance definitions\
**Kind:** Community adapter package + conformance suite

## 1. Mission

Extend provider coverage through adapters that implement the SabiRoute-owned engine contract.
Community code must conform to capability, health, error mapping and execution boundaries.

## 2. Non-negotiable boundaries

- Execution remains behind LiteLLM/SabiRoute-owned provider abstractions.
- Adapters never route, score, override health eligibility or bypass budgets.
- Provider credentials are injected and stored only through existing secret/config mechanisms.
- No adapter network call occurs during capability metadata validation.
- Community adapters are not implicitly trusted or executed.
- Provider failure must remain provider failure, LiteLLM execution failure or configuration
  failure according to existing classification.

## 3. Reconnaissance

Read:

- `src/sabiroute/providers/base.py`
- `src/sabiroute/providers/registry.py`
- `src/sabiroute/gateway.py`
- provider and health tests
- `reports/provider_verification.json`
- phase 49 Engine Contract work

Baseline report must identify where an adapter is installed, validated and invoked.

## 4. Tier 0 — Contract and conformance

| ID | Item | Size | Proof gate |
|---|---|---:|---|
| PL13-T0-01 | Freeze adapter package manifest | M | Schema validates and unknown fields fail |
| PL13-T0-02 | Freeze conformance matrix | M | All required operations and error classes are named |
| PL13-T0-03 | Confirm engine/adapter boundary | M | Import and call-boundary tests pass |

Manifest:

```yaml
name: "example-provider"
version: "1.0.0"
engine_api: "sabi-provider-v1"
entrypoint: "example_adapter:ExampleAdapter"
license: "MIT"
supported_models: []
capability_claims: []
evidence:
  - url: "https://..."
    verified_at: "2026-12-13"
```

## 5. Tier 1 — Adapter runtime

| ID | Item | Size | Proof gate |
|---|---|---:|---|
| PL13-T1-01 | Adapter discovery and loading | M | Valid/invalid adapter behavior passes |
| PL13-T1-02 | Auth and credential injection | M | Secret is not logged or serialized |
| PL13-T1-03 | Non-streaming execution | M | Recorded fixture passes through engine |
| PL13-T1-04 | Streaming execution | M | Chunk/error behavior passes |

## 6. Tier 2 — Safety and conformance

| ID | Item | Size | Proof gate |
|---|---|---:|---|
| PL13-T2-01 | Capability conformance | M | Claimed capabilities require evidence |
| PL13-T2-02 | Health state conformance | M | Unhealthy deployment is never selected |
| PL13-T2-03 | Error mapping | M | 401/403/rate/timeout/network classes map correctly |
| PL13-T2-04 | Policy boundary conformance | M | Adapter cannot bypass budget or policy |
| PL13-T2-05 | Retry discipline | M | Only retryable failures are retried |

## 7. Tier 3 — Distribution

| ID | Item | Size | Proof gate |
|---|---|---:|---|
| PL13-T3-01 | Package layout | S | Build/install in isolated environment passes |
| PL13-T3-02 | Registry entry | M | Pinned adapter metadata renders |
| PL13-T3-03 | Verification badge | M | Badge reflects conformance run, not marketing |

## 8. Tier 4 — Ecosystem

| ID | Item | Size | Proof gate |
|---|---|---:|---|
| PL13-T4-01 | One reference community adapter | L | Third-party-style fixture passes conformance |
| PL13-T4-02 | Curated cloud set | M | Cloud set differs only in verification/hosting, not bypass |
| PL13-T4-03 | Provider verification report import | M | Report cannot upgrade unknown capability evidence |

## 9. Tier 5 — Hardening

| ID | Item | Size | Proof gate |
|---|---|---:|---|
| PL13-T5-01 | Sandbox decision | L | Threat model chooses isolation level |
| PL13-T5-02 | Timeout/cooldown integration | M | Failure activates existing cooldown |
| PL13-T5-03 | Supply-chain verification | M | Artifact checksum/tag and dependency audit pass |

## 10. Acceptance tests

- Valid adapter runs through SabiRoute only.
- Invalid adapter cannot be discovered or invoked.
- Adapter cannot bypass capability, health, policy or budget checks.
- Credentials and response bodies do not leak in logs.
- Provider failures retain specific classifications.

## 11. Owner decisions

- Community review/moderation owner.
- Distribution repository.
- Whether adapter code is local, separately packaged or registry-hosted.
- Cloud curation policy.

## 12. Adapter lifecycle

`Manifest Draft → Schema Validated → Conformance Tested → Verified → Published`

An adapter stays untrusted until conformance passes. A published adapter may be revoked or marked
stale. Provider runtime loading must be explicit and fail closed.

## 13. Parameters and policies

- Engine API: exact version.
- Conformance: capability, health, auth, error, timeout and retry cases.
- Credentials: existing secret/config mechanism only.
- Isolation: threat-model dependent.
- Retry: bounded and retryable failures only.
- Cooldown: existing SabiRoute health behavior.

## 14. Recommended stack

- Existing Python provider/engine protocol.
- Existing LiteLLM adapter boundary.
- Existing packaging/test tooling.
- Isolated conformance fixtures.
- Supply-chain checksum/tag verification.

## 15. Delivery sequence

1. Recon engine contract and provider registry.
2. Freeze manifest/conformance contract.
3. Implement discovery/loading.
4. Add one recorded reference adapter.
5. Add policy/health/error conformance.
6. Add package/distribution checks.
7. Add isolation only after threat review.

## 16. Definition of Done

Requires manifest schema, one conformance-tested adapter, secret and policy boundary tests,
recorded runtime evidence, supply-chain metadata and no bypass of SabiRoute or LiteLLM.

## 17. Master implementation prompt

Implement only the assigned `PL13-*` Tier ID. Begin read-only at the engine/provider boundary.
After approval, implement and test the smallest conformance slice. Do not route locally or bypass
health, policy or budgets. Report exact files, commands, provider classifications and evidence.

## Approval block

Approved by: SabiRoute owner Date: 2026-12-13 Conditions: Tier 0 only
(PL13-T0-01..03: manifest schema, conformance matrix, import/call-boundary
tests). No phase number assigned; no discovery/loading, runtime execution,
or distribution authorized. Later tiers require their own acceptance entry
in `docs/planning/APPROVALS.md`.

Built 2026-12-13 on the owner's in-session authorization
("Accept in APPROVALS"): `src/sabiroute/providers/adapter_manifest.py`,
`src/sabiroute/providers/conformance.py`, `tests/test_pl13_adapter_manifest.py`,
`tests/test_pl13_conformance_matrix.py` — 31 passed, ruff/mypy clean.
