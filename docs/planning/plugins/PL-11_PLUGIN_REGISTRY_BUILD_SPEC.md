# PL-11 — Plugin Registry and Discovery — Build Specification

**Document type:** Architecture proposal and agent build instruction\
**Status:** Accepted (2026-12-13, owner) — Tier 0; **Accepted (2026-12-14, owner) — Tiers 0–5 complete (Wave 1 T1–T3 + Wave 3 T4/T5 shipped)**\
**Canonical candidate source:** `ADDITIONAL_PLUGIN_CANDIDATES.md`\
**Suggested phase:** 50, after the registry phase is explicitly Accepted\
**Kind:** Static discovery plus CLI

## 1. Mission

Give all SabiRoute plugins one integrity, discovery and install-metadata format. The registry is
the distribution truth for names, versions, checksums, licenses, verification dates and install
commands. It must not become a hosted marketplace or certificate system without a separate spec.

## 2. Non-negotiable boundaries

- Static GitHub-hosted index in v1.
- No server-side registry service.
- No automatic execution or provider call during discovery.
- Signing slots may be reserved in schemas; cryptographic signing is deferred.
- Registry entries must not contain credentials or secret-bearing install arguments.
- Existing packs and external integrations consume the same schema instead of inventing variants.
- SabiRoute and LiteLLM routing boundaries remain unchanged.

## 3. Repository reconnaissance

Read:

- `docs/planning/plugins/`
- `docs/planning/FS-005_config_as_code_policies_and_setup_cli.md`
- `src/sabiroute/providers/registry.py`
- `src/sabiroute/capabilities.py`
- `pyproject.toml`
- existing CLI entry points

Baseline report must identify a reusable JSON/YAML schema, CLI owner and static publishing path.

## 4. Tier 0 — Contract and recon

| ID | Item | Size | Proof gate |
|---|---|---:|---|
| PL11-T0-01 | Define entry schema | M | JSON Schema or Pydantic contract validates required fields |
| PL11-T0-02 | Define deterministic index format | S | Ordering and duplicate-name rules are tested |
| PL11-T0-03 | Define pinning and verification rules | S | Pinned tags, checksum and stale-entry behavior are documented |

Required entry fields:

```yaml
name: "sabiroute-mcp"
id: "PL-1"
kind: "plugin"
version: "1.0.0"
artifact_uri: "https://..."
checksum_sha256: "..."
license: "MIT"
install_command: "..."
verified_at: "2026-12-13"
category: "agent-client"
signature: null
```

## 5. Tier 1 — Discovery and verification

| ID | Item | Size | Proof gate |
|---|---|---:|---|
| PL11-T1-01 | Fetch or read static index | M | Offline fixture and network-failure behavior pass |
| PL11-T1-02 | Query entries by id/name/category | S | CLI output is stable and machine-readable |
| PL11-T1-03 | Verify pinned checksum | M | Valid and tampered artifacts behave differently |
| PL11-T1-04 | Mark stale entries | S | Expired verification is disclosed, never silently repointed |

CLI shape:

```text
sabiroute registry list [--json]
sabiroute registry get <plugin-id>
sabiroute registry verify <plugin-id> [--artifact-path PATH]
```

## 6. Tier 2 — Security and integrity

| ID | Item | Size | Proof gate |
|---|---|---:|---|
| PL11-T2-01 | Reject secret-like install arguments | S | Secret-pattern tests pass |
| PL11-T2-02 | Reject schema drift and duplicate entries | S | Invalid index is nonzero and itemised |
| PL11-T2-03 | Prevent package substitution | M | Pin mismatch or checksum mismatch is refused |
| PL11-T2-04 | Fail closed on ambiguous registry state | S | Duplicate, missing and stale states are explicit |

## 7. Tier 3 — Distribution

| ID | Item | Size | Proof gate |
|---|---|---:|---|
| PL11-T3-01 | Publish a static schema and index fixture | M | Fresh checkout validates |
| PL11-T3-02 | Add package manifest/release metadata | M | One plugin can be discovered and verified |
| PL11-T3-03 | Document install command safely | S | No live credentials or shell-code injection |

## 8. Tier 4 — Ecosystem

| ID | Item | Size | Proof gate |
|---|---|---:|---|
| PL11-T4-01 | Integrate PL-9 listing | S | Pinned upstream tag and verified date render |
| PL11-T4-02 | Integrate PL-10 curated pack | M | Raw catalog is never published |
| PL11-T4-03 | Integrate PL-2/PL-4 packs | M | Shared schema conventions are proven |

## 9. Tier 5 — Production hardening

| ID | Item | Size | Proof gate |
|---|---|---:|---|
| PL11-T5-01 | Add offline cache and bounded refresh | M | Stale cache never silently replaces verified index |
| PL11-T5-02 | Add CI index validation | S | Invalid index cannot merge |
| PL11-T5-03 | Document revocation/removal | S | Removal process is tested once |

## 10. Acceptance tests

- Valid index resolves every entry deterministically.
- Tampered artifact is rejected.
- Stale entry is disclosed.
- Secret-like install metadata is rejected.
- Network unavailable does not execute an install.
- No entry grants gateway authority or credentials.

## 11. Owner decisions

- Canonical registry repository.
- Whether static JSON, YAML or both are published.
- Verification cadence.
- Future signature implementation owner.

## 12. Functional lifecycle

`Draft → Validated → Published → Verified → Stale/Revoked`

- Draft entries are never installable.
- Publication requires schema, duplicate and checksum validation.
- Verification pins the exact artifact or upstream tag.
- Stale entries are disclosed and excluded from implicit install.
- Revocation requires an explicit removal record and test.

## 13. Parameters and policies

- Identifiers: PL number or stable plugin ID.
- Version: semantic version plus index schema version.
- Checksum: SHA-256 for artifacts.
- Verification date: timezone-aware ISO 8601 date/timestamp.
- Cache: bounded, offline fallback only.
- Network: discovery may fetch metadata; install stays explicit.
- Signing: reserved only until a threat model is Accepted.

## 14. Recommended stack

- Python `>=3.11,<3.14`, existing YAML/JSON/Pydantic conventions.
- Existing setup/route-pack CLI.
- Static index and schema in a versioned repository.
- pytest schema, tamper and offline tests.
- CI validation before merge.

## 15. Delivery sequence

1. Recon CLI and schema ownership.
2. Freeze entry/index contract.
3. Add read-only list/get.
4. Add verify/tamper tests.
5. Integrate PL-9/PL-10 metadata.
6. Add CI, cache and stale/revoke behavior.

## 16. Definition of Done

Requires schema validation, deterministic output, checksum/tamper tests, stale/revoke behavior,
CI validation, documentation and a runtime list/get/verify proof. No server or signing service may
be implied as implemented.

## 17. Master implementation prompt

Implement only the assigned `PL11-*` Tier ID. Recon existing CLI and registry conventions first.
After approval, implement the smallest complete slice, use offline fixtures, verify checksums and
prove no secret-bearing install metadata is accepted. Report exact files, commands and evidence.

## Approval block

Approved by: SabiRoute owner Date: 2026-12-13 Conditions: Tier 0 only
(PL11-T0-01..03: entry schema, deterministic index format, pinning and
verification rules). No phase number assigned; no CLI verb, index fixture,
fetch, signing, or hosted service authorized. Later tiers require their own
acceptance entry in `docs/planning/APPROVALS.md`.

Built 2026-12-13 on the owner's in-session authorization ("Authorize T0"):
`src/sabiroute/harness/plugin_registry.py`,
`tests/test_pl11_t0_registry.py` — 61 passed, ruff/mypy clean.

## 18. Close-out — Definition of Done

Built 2026-12-14 under the owner's Wave 3 instruction ("handle wave 3 …
don't stop until you can declare it COMPLETED"). Tiers 1–3 landed earlier
(PR #259); this close-out records Tiers 4–5.

| Item | Proof gate | Evidence |
|---|---|---|
| PL11-T4-01 | Pinned upstream tag and verified date render | `Listing`/`validate_listing`/`apply_listing`/`render_listing_row`; `registry/listing.json`; `test_pl11_t4_ecosystem.py::test_listing_renders_pinned_tag_and_verified_date`, `test_committed_listing_loads_and_cli_renders` |
| PL11-T4-02 | Raw catalog is never published | `curate_catalog` projects to `ENTRY_FIELDS`; `test_raw_catalog_fields_are_never_published` |
| PL11-T4-03 | Shared schema conventions are proven | `route-pack`/`capability-pack` in `KINDS`; `validate_pack_entry`; `test_pack_entries_share_the_registry_conventions` |
| PL11-T5-01 | Stale cache never silently replaces verified index | `read_index_cached` raises `reason="stale_cache"`; `refresh_due`; `test_stale_cache_is_refused_not_served`, `test_bounded_refresh_respects_the_interval` |
| PL11-T5-02 | Invalid index cannot merge | `sabiroute registry verify-index`; CI step "Validate plugin registry index (PL-11)"; `test_verify_index_rejects_a_tampered_index`, `test_ci_workflow_validates_the_index` |
| PL11-T5-03 | Removal process is tested once | `Revocation`/`apply_revocations`/`load_revocations`; `registry/revocations.json`; `test_revocation_removes_the_entry`, `test_revocation_of_unknown_id_is_refused` |

Definition of Done: schema validation, deterministic output, checksum/tamper
tests, stale/revoke behavior, CI validation, documentation and a runtime
list/get/verify proof are all present. No server, signing service or
automatic install is implied.

Approved by: SabiRoute owner / Date: 2026-12-14 / Conditions: PL-11 plugin registry accepted in full: Tiers 0–5 built and merged (PRs #259/#260); registry/listing.json + revocations.json + verify-index shipped; Wave 4 hardening of the registry gated behind separate acceptance.
