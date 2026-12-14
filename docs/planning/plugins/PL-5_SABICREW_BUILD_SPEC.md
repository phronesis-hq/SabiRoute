# PL-5 — SabiCrew Harness Plugin Family — Build Specification

**Document type:** Architecture proposal and agent build instruction\
**Status:** Complete (2026-12-14). Recon baseline below; all 67 register items shipped on `main` (see `SABICREW_TIER_REGISTER.md` §5). No additional build authorised by this file
**Canonical sources:**

- `docs/planning/harness-plane/SABICREW_TIER_REGISTER.md`
- `docs/planning/harness-plane/SABICREW_CAPABILITY_EXPANSION_BUILD_SPEC.md`
- `docs/planning/harness-plane/FS-007_harness_connect.md`
- `docs/planning/harness-plane/FS-008_seat_supervisor_and_team_spec.md`

**Phase:** existing implementations plus 29–48; deferred 45–48 until traction\
**Kind:** Harness platform, not ordinary plugin

## 1. Mission

SabiCrew coordinates seats, teams and work. SabiRoute provisions/routes model intelligence.
LiteLLM executes provider requests. SabiCrew must not implement a competing model router.

## 2. Non-negotiable boundaries

- Reuse existing harness manifests, seat host, supervisor and team abstractions.
- No duplicate provider registry or routing formula.
- Per-seat keys, budgets and policy are inherited through SabiRoute.
- Human approval remains a server-side policy boundary.
- External side effects require reconciliation, not blind retry.
- Skill/MCP/context and sandbox work require Accepted specs.
- Do not alter the SabiCrew freeze.

## 3. Repository reconnaissance

Read:

- `pyproject.toml` entry points
- `src/sabiroute/harness/`
- `src/sabiroute/api/seat_dashboard.py`
- `web/dashboard/`
- existing harness tests
- both SabiCrew documents named above

Produce the baseline in a read-only report before implementation.

## 4. Tier 0 — Existing core

| ID | Item | Size | Proof gate |
|---|---|---:|---|
| PL5-T0-01 | Entry-point discovery/fail-closed behavior | S | Discovery tests pass |
| PL5-T0-02 | Plugin host isolation | M | Plugin imports cannot import gateway internals |
| PL5-T0-03 | Seat connect/headless execution | M | Live stub proof and key lifecycle pass |

## 5. Tier 1 — Visibility

| ID | Item | Size | Proof gate |
|---|---|---:|---|
| PL5-T1-01 | Seat terminal/view surface | L | Existing tier proof in SabiCrew register |
| PL5-T1-02 | Dashboard Seats panel parity | M | Count/state matches `sabicrew ps` |
| PL5-T1-03 | `sabicrew ps` state and JSON output | S | Text/JSON use the same live state |

## 6. Tier 2 — Team and recovery

| ID | Item | Size | Proof gate |
|---|---|---:|---|
| PL5-T2-01 | Mission/task factory | L | Lifecycle and evidence acceptance tests pass |
| PL5-T2-02 | Agent recovery/continuity | L | Interrupted work resumes or reconciles |
| PL5-T2-03 | Human approval center | L | Protected action cannot execute without valid approval |

## 7. Tier 3 — Distribution

| ID | Item | Size | Proof gate |
|---|---|---:|---|
| PL5-T3-01 | Per-plugin folder/readme/changelog convention | S | Existing registry convention is documented |
| PL5-T3-02 | Release-note and release factory | M | Draft/write/overwrite behavior passes |
| PL5-T3-03 | Plugin catalogue | M | Discovered/folder-only plugins are distinguished |

## 8. Tier 4 — Ecosystem

| ID | Item | Size | Proof gate |
|---|---|---:|---|
| PL5-T4-01 | Skills/MCP/context projections | L | Seat smoke and MCP policy tests pass |
| PL5-T4-02 | Team bundle import/export | L | Fresh-state round trip preserves team |
| PL5-T4-03 | OpenRig interop subset | M | Conformance fixtures pass |

## 9. Tier 5 — Trust and production

| ID | Item | Size | Proof gate |
|---|---|---:|---|
| PL5-T5-01 | `doctor` and conformance badges | M | Broken state names the fix |
| PL5-T5-02 | Sandbox backend enforcement | L | Declared isolation equals enforced isolation |
| PL5-T5-03 | Community registry/release publication | L | Only conformance-tested submissions list |

## 10. Agent assignment rule

Use the SabiCrew tier ID and proof gate from `SABICREW_TIER_REGISTER.md` plus this file. Do not
create duplicate tier IDs. Assign one existing SC-T item or one accepted capability expansion item
per agent.

## 11. Functional and audit contract

```yaml
assignment:
  assignment_id: "asn_<ulid>"
  mission_id: "mis_<ulid>"
  seat_id: "seat_<id>"
  project_id: "prj_<id>"
  status: "assigned"
  depends_on: []
  acceptance_criteria: []
  verifier_seat_id: "seat_<id>"
```

Every transition requires actor, reason, timestamp, project scope and an audit event. Critical
state persists before acknowledgement. SabiCrew may collect usage and outcome; it must not select
a provider or change SabiRoute routing policy.

## 12. Parameters and policies

- Identifiers: existing ULID/ID convention.
- Time: timezone-aware UTC RFC 3339.
- Ownership: one accountable owner per assignment.
- Dependencies: reject cycles.
- Recovery: reconcile uncertain side effects before retry.
- Approval: exact action/resource/payload and expiry.
- Isolation: deny cross-project access unless explicitly granted.
- Secrets: existing secret mechanism only.
- Observability: correlation/causation across SabiCrew and SabiRoute calls.

## 13. Delivery sequence

1. Recon existing harness and reconcile tier status.
2. Add or complete event/audit foundation.
3. Add mission/assignment ownership.
4. Add recovery and approval controls.
5. Add visibility and messaging.
6. Add skills/MCP/context and sandbox trust.
7. Add distribution/community work only after accepted threats/specs.

## 14. Definition of Done

An SabiCrew capability is complete only with implementation, migration if required,
unit/integration/failure/security tests, end-to-end evidence, documentation, audit evidence and
no known routing duplication or bypass. Never infer completeness from a schema or dashboard.

## 15. Master implementation prompt

Implement only the assigned `SC-T*` or approved capability item. Start read-only and reconcile the
actual SabiCrew baseline. After approval, implement the smallest complete slice, preserve the
SabiRoute/LiteLLM boundary, add security/failure tests, update documentation and stop after the
proof gate. Do not change tier status or push/publish without explicit approval.
