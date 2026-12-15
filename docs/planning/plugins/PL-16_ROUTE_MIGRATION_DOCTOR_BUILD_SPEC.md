# PL-16 — Route Migration and Compatibility Doctor — Build Specification

**Document type:** Architecture proposal and agent build instruction\
**Status:** Accepted (2026-12-13, owner) — Tier 0 only\
**Canonical candidate source:** `ADDITIONAL_PLUGIN_CANDIDATES.md`\
**Suggested phase:** Phase 23 capability evidence + Phase 27 config-as-code\
**Kind:** Read-only CLI subcommand

## 1. Mission

Help operators migrate existing provider and routing configuration safely. The doctor reports
unknown fields, capability gaps, breaking changes and a deterministic no-write migration plan.

## 2. Non-negotiable boundaries

- Default mode is read-only.
- Never writes config or credentials.
- Never prints or stores secret values.
- Unknown capabilities remain unknown.
- No route can be marked healthy or supported solely because migration succeeds.
- No provider network call is required.
- No new credentials or provider endpoints are created.

## 3. Reconnaissance

Read:

- `docs/planning/FS-005_config_as_code_policies_and_setup_cli.md`
- `src/sabiroute/config/models.py`
- `src/sabiroute/capabilities.py`
- `config/config.yaml`
- route pack format
- setup CLI conventions

## 4. Tier 0 — Contract

| ID | Item | Size | Proof gate |
|---|---|---:|---|
| PL16-T0-01 | Define source formats | M | Supported/unsupported format matrix passes |
| PL16-T0-02 | Define finding severity | S | Error/warning/info classifications are tested |
| PL16-T0-03 | Define report contract | M | JSON and text output are stable |

Suggested CLI:

```text
sabiroute doctor
sabiroute doctor --from config/litellm.yaml --to sabi-route.yaml
sabiroute doctor --json
```

## 5. Tier 1 — Read-only analysis

| ID | Item | Size | Proof gate |
|---|---|---:|---|
| PL16-T1-01 | Parse supported source | M | Valid source produces findings |
| PL16-T1-02 | Detect unsupported fields | M | Unsupported fields are named |
| PL16-T1-03 | Diff provider/model aliases | M | Adds/removes/renames are deterministic |
| PL16-T1-04 | Preserve unknown capability state | S | Unknown does not become confirmed |

## 6. Tier 2 — Safety

| ID | Item | Size | Proof gate |
|---|---|---:|---|
| PL16-T2-01 | Secret-pattern scan | M | API-key-like values are not emitted |
| PL16-T2-02 | Safe path handling | S | Traversal and symlinks are refused |
| PL16-T2-03 | No-write proof | S | Analysis leaves files unchanged |
| PL16-T2-04 | Network isolation | S | Doctor performs zero provider requests |

## 7. Tier 3 — Migration output

| ID | Item | Size | Proof gate |
|---|---|---:|---|
| PL16-T3-01 | Dry-run plan | M | Plan is complete and reversible |
| PL16-T3-02 | Human-readable report | S | Operator can understand blocking findings |
| PL16-T3-03 | JSON report | S | Automated CI can consume result |
| PL16-T3-04 | Exit-code contract | S | Success/warning/error/unsafe states are distinct |

## 8. Tier 4 — Ecosystem

| ID | Item | Size | Proof gate |
|---|---|---:|---|
| PL16-T4-01 | Route-pack integration | M | Pack-compatible output is validated |
| PL16-T4-02 | Setup CLI integration | M | No duplicate command ownership |
| PL16-T4-03 | CI migration check | S | Config drift causes clear failure |

## 9. Tier 5 — Hardening

Shipped state (Wave 4): T5-01 bounded by `MAX_DOCTOR_BYTES` in
`_read_doctor_bytes` (oversize → `limit_exceeded`); T5-02 invalid
UTF-8/YAML → `encoding_error` finding, never a traceback (pinned by
`test_pl16_t5_02_invalid_utf8_is_limit_exceeded_not_crash`); T5-03
repeated runs byte-identical (`test_pl16_t5_03_repeated_runs_are_byte_identical`).

| ID | Item | Size | Proof gate |
|---|---|---:|---|
| PL16-T5-01 | Large-file limits | S | Resource bounds prevent hangs |
| PL16-T5-02 | File/encoding handling | S | Malformed input is explicit |
| PL16-T5-03 | Repeatability test | S | Same input produces byte-stable report |

## 10. Acceptance tests

- Valid input reports a migration plan.
- Unsupported or secret-bearing input is handled without leakage.
- No file or credential is modified.
- Unknown capability remains unknown.
- JSON and text reports agree.
- Exit codes distinguish safe, warning and blocking states.

## 11. Owner decisions

- CLI owner: setup CLI, route-pack CLI or standalone.
- Supported source formats.
- Whether migration export is added only after read-only doctor proves useful.

## 12. Finding lifecycle

`Parsed → Validated → Compared → Findings Produced → Exit Status`

The result is never a migration capability or route health claim. It is a deterministic report
of source compatibility, unsupported fields and safe next steps.

## 13. Parameters and policies

- Finding severity: error, warning, info.
- Exit: success, warning, blocking error or unsafe input.
- Secrets: hard-redact and do not persist.
- Paths: reject traversal/symlinks as policy requires.
- Network: zero provider requests.
- Unknown capability: unknown, never confirmed.
- Writing: no output or config changes in v1.

## 14. Recommended stack

- Existing Python config/YAML/Pydantic models.
- Existing setup/pack CLI.
- Existing capability registry.
- pytest fixture and resource-limit tests.

## 15. Delivery sequence

1. Recon config and CLI ownership.
2. Freeze source/report contract.
3. Implement read-only parse/diff.
4. Add secret/path and unknown-capability tests.
5. Add text/JSON report and exit codes.
6. Integrate setup/route-pack CLI once owner assigns owner.

## 16. Definition of Done

Requires deterministic report, no-write proof, secret/path tests, unknown-capability preservation,
text/JSON parity, resource limits and runtime CLI evidence. No standalone package until the CLI
ownership decision proves a separate distribution need.

## 17. Master implementation prompt

Implement only the assigned `PL16-*` Tier ID. Begin read-only and reconcile existing config,
capability and CLI implementations. After approval, implement a no-write diagnostic and test text,
JSON, exit codes and negative inputs. Never call providers or alter routing/configuration.

## Approval block

Approved by: SabiRoute owner Date: 2026-12-13 Conditions: Tier 0 only
(PL16-T0-01..03: source-format matrix, finding severities, report contract).
No phase number assigned; no doctor engine, `commands.py` wiring, or
standalone package authorized. Later tiers require their own acceptance entry
in `docs/planning/APPROVALS.md`.

Built 2026-12-13 on the owner's in-session authorization:
`src/sabiroute/setup_cli.py` (SOURCE_FORMAT_MATRIX, severity_for,
DoctorFinding, DoctorReport), `tests/test_pl16_t0_doctor_contract.py` —
10 new tests pass, ruff/mypy clean.

## Runtime evidence (2026-12-13, PL-16 fix pass)

Counts are from pytest collection, not prose. At `41f19fa` the PL-16 suites
collect **26** tests (`tests/test_pl16_doctor.py` 16 +
`tests/test_pl16_t0_doctor_contract.py` 10), all passing. The fix commit adds
4 tests (parent-swap refusal, documented real-directory residual, twin-verb
parity, exact JSON shape), so the suites collect **30** and all pass.

Exit codes, measured unpiped through `sabiroute.main.main([...])` with
`PYTHONPATH=src`:

| Input | Exit |
| --- | --- |
| clean policy YAML (`schema_version: 1`, no findings) | 0 |
| repo `config/config.yaml` (3 warnings, 132 infos) | 1 |
| malformed/unsupported source (`schema_version: 99`) | 2 |
| no argument, or `--bogus` | 64 |

The entry point is the installed `sabiroute` console script (or calling
`main()`); `python -m sabiroute.main` has no `__main__` dispatch and always
exits 0, so it is not a valid way to observe these codes.

TOCTOU (T2-02 follow-up): `_doctor_path` resolves the target, then
`_read_doctor_bytes` re-opens every component from the filesystem root with
`O_NOFOLLOW` and reads the leaf through that descriptor, bounded by
`MAX_DOCTOR_BYTES`. A parent swapped for a symlink between resolution and
read is refused (`limit_exceeded`, exit 2) and pinned by
`test_parent_swap_between_resolve_and_read_is_refused`. Residual: a component
replaced by a *real* directory in that window is followed; the window covers
only the open calls and requires write access to the target's ancestors. That
residual is stated in the `_read_doctor_bytes` docstring and pinned by
`test_real_directory_swap_residual_is_documented`.
