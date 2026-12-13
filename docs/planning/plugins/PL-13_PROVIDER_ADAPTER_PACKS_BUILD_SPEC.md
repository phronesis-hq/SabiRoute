# PL-13 — Provider Adapter Packs — Build Specification

**Document type:** Architecture proposal and agent build instruction\
**Status:** **Complete** (2026-12-13, owner-accepted; close-out audit 2026-12-13) — Tiers 0–5 (PL13-T0-01..03, PL13-T1-01..04, PL13-T2-01..05, PL13-T3-01..03, PL13-T4-01..03, PL13-T5-01..03); all 22 proof gates PASS or GAP-FIXED, per-item evidence in §18; no phase number assigned\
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

## 18. Close-out — Definition of Done

Audited 2026-12-13 item by item against the code and tests that claim each gate, on
`feat/pl13-closeout` (off `wave1-foundation`). Eight gates were thin or skipped and were closed
test-first; the rest already held. Suite: `tests/test_pl13_*.py` — 89 passed, 0 skipped (the
former hatchling-builder skip is gone: the isolated-install proof below covers the build half and
the layout test no longer branches on a builder). Engine boundary:
`tests/test_p57_engine_contract.py` + `tests/test_litellm_client_boundary.py` — 20 passed.
Ruff clean; mypy clean on touched files.

| Item | Proof gate | Evidence | Status |
|---|---|---|---|
| PL13-T0-01 | Schema validates and unknown fields fail | `test_unknown_top_level_field_fails`, `test_unknown_nested_field_fails`, `test_missing_required_field_fails`, `test_wrong_engine_api_fails` | PASS |
| PL13-T0-02 | All required operations and error classes are named | `test_all_required_operations_named`, `test_all_required_error_classes_named`, `test_operations_match_engine_client_protocol`, `test_forbidden_behaviours_cover_the_spec_boundary` | PASS |
| PL13-T0-03 | Import and call-boundary tests pass | `test_t0_modules_import_no_loader_or_network`, `test_gateway_does_not_depend_on_adapter_t0_modules`, `test_no_adapter_discovery_surface_exists_in_providers` | PASS |
| PL13-T1-01 | Valid/invalid adapter behavior passes | `test_valid_adapter_loads`, `test_not_allowlisted_refused_before_import`, `test_unimportable_entrypoint_fails`, `test_sync_adapter_fails_protocol_check` | PASS |
| PL13-T1-02 | Secret is not logged or serialized | `test_credential_never_in_handle_repr_or_manifest`, `test_t1_02_secret_never_appears_in_logs` (caplog at DEBUG) | GAP-FIXED |
| PL13-T1-03 | Recorded fixture passes through engine | `test_nonstreaming_recorded_fixture_execution`, `test_engine_error_propagates_as_engine_error` | PASS |
| PL13-T1-04 | Chunk/error behavior passes | `test_streaming_recorded_fixture_execution` | PASS |
| PL13-T2-01 | Claimed capabilities require evidence | `test_claims_without_evidence_fail_t2_01`, `test_good_adapter_passes_all_checks` | PASS |
| PL13-T2-02 | Unhealthy deployment is never selected | `test_health_availability_unchanged_by_run`, `test_t2_02_cooldown_deployment_stays_unavailable_through_run` | GAP-FIXED |
| PL13-T2-03 | 401/403/rate/timeout/network classes map correctly | `test_error_mapping_and_retry_table`, `test_auth_error_maps_and_is_retryable_per_gateway_policy` | PASS |
| PL13-T2-04 | Adapter cannot bypass budget or policy | `test_policy_surface_adapter_fails_t2_04`, `test_t2_04_bypass_surface_fails_conformance`; surface check is substring over `bypass/override/cooldown/fallback/credential/secret` | GAP-FIXED |
| PL13-T2-05 | Only retryable failures are retried | `test_retry_dispositions_match_gateway_policy`, `test_t2_05_non_retryable_failure_is_not_retried` | GAP-FIXED |
| PL13-T3-01 | Build/install in isolated environment passes | `test_t3_01_isolated_install_and_import` — stdlib wheel installed into a fresh venv and imported there | GAP-FIXED |
| PL13-T3-02 | Pinned adapter metadata renders | `test_registry_entry_pins_digest`, `test_checksum_changes_with_manifest_edit` | PASS |
| PL13-T3-03 | Badge reflects conformance run, not marketing | `test_badge_verified_only_from_passing_run`, `test_badge_failed_run_and_no_inheritance_after_edit` | PASS |
| PL13-T4-01 | Third-party-style fixture passes conformance | `test_reference_adapter_loads_and_passes_conformance`, `test_reference_adapter_streaming_shape` | PASS |
| PL13-T4-02 | Cloud set differs only in verification/hosting, not bypass | `test_curated_set_same_manifest_different_hosting`, `test_t4_02_curated_membership_does_not_bypass_allowlist` | GAP-FIXED |
| PL13-T4-03 | Report cannot upgrade unknown capability evidence | `test_verification_import_names_candidates_but_never_upgrades`; `upgrades_claim` returns `False` on every branch; `reports/provider_verification.json` is never read (parsed data passed in) | PASS |
| PL13-T5-01 | Threat model chooses isolation level | `test_isolation_decision_refuses_above_evidence`, `test_isolation_decision_unknown_level_refused`, `test_t5_01_isolated_run_refuses_before_execution` (`run_conformance_isolated` refuses before the adapter is touched) | GAP-FIXED |
| PL13-T5-02 | Failure activates existing cooldown | `test_adapter_timeout_trips_existing_cooldown`, `test_adapter_success_clears_failure_budget`, `test_adapter_auth_failure_class_recorded` | PASS |
| PL13-T5-03 | Artifact checksum/tag and dependency audit pass | `test_verify_pin_tag_and_checksum`, `test_t5_03_dependency_audit_rejects_undeclared_dependency` (`audit_pack_dependencies`, empty allowlist by default) | GAP-FIXED |

Boundaries re-verified at close-out: adapters execute only behind `EngineClient` → LiteLLM;
loading explicit and fail-closed; credentials `os.environ/`-only and never logged; verification
import can never upgrade evidence; no routing, scoring, health-override or budget surface exists
in the adapter path.
