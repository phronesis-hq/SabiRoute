# SCIE — SabiRoute Context Intelligence Engine

**Release name:** **Operation PRAXIS** (OP PRAXIS) — the full SCIE build and its
first version release.

This folder is the home for every SCIE workflow and build artefact, including
the token-saving mechanisms that predate SCIE.

## Contents

| File | What it is |
|---|---|
| [SCIE_ARCHITECTURE_AND_BUILD_SPECIFICATION.md](SCIE_ARCHITECTURE_AND_BUILD_SPECIFICATION.md) | **The sole source of truth.** Architecture, work packages SCIE-01..SCIE-14, parameters, tech stack, plugin/skill decisions, phase mapping |
| [EXISTING_TOKEN_SAVINGS.md](EXISTING_TOKEN_SAVINGS.md) | Verified state of the four pre-SCIE token-saving mechanisms, and which §6 strategies are actually built (none) |
| [OPERATION_PRAXIS.md](OPERATION_PRAXIS.md) | The release plan: waves, gates, what "done" means |

## Authority

The specification in this folder is the **only** build authority for SCIE.

`docs/business/D15-token-economics-and-compression-strategy.md` is an **idea
source**, not a specification. Four of its items were approved by the owner on
2026-12-17 and are specified in full inside the spec:

| D15 item | Approved as | Phase |
|---|---|---:|
| TE-1 cache-hit accounting | SCIE-02 (added deliverable) | 65 |
| TE-2 cache alignment | SCIE-03 (added deliverable) | 66 |
| TE-3 savings ledger | SCIE-13 (new work package) | 76 |
| TE-4 per-route R6.4 enablement | SCIE-14 (new work package) | 77 |

Nothing else from D15 enters the build without its own owner approval.

## Phase map

SCIE occupies **phases 64–77** and **SCIE Waves A–E**, separate from the
remediation waves 0–9.

| Wave | Phases | Work packages |
|---|---|---|
| A — Observe | 64–66 | SCIE-01, SCIE-02 (+TE-1), SCIE-03 (+TE-2) |
| B — Safe deterministic optimization | 67, 68, 76, 77 | SCIE-04, SCIE-05, SCIE-13, SCIE-14 |
| C — Agent and MCP integrations | 69, 70 | SCIE-06, SCIE-07 |
| D — Retrieval intelligence | 71–73 | SCIE-08, SCIE-09, SCIE-10 |
| E — Advanced and Cloud | 74, 75 | SCIE-11, SCIE-12 |

## Sequencing

SCIE does **not** start until remediation waves 0–9 are declared COMPLETED.
That is the owner's 2026-12-16 re-sequence and it still holds.
