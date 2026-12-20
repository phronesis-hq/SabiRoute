# D4b — Build-order note: where ADR-002 lands in the existing queue

**Date:** 2026-12-05 · **Purpose:** resolve the collision between ADR-002 and the existing planning queue, for
owner decision. This note proposes; it does not change `SCOPE_v1.md`, `BUILD_MAP.md`, or any status line.

## Findings

| # | Finding | Tag |
|---|---|---|
| 1 | `docs/planning/FS-002` (capability evidence and route-decision record) and `FS-003` (cost provenance) already specify the substance of ADR-002.3 — the plane owns its decision/cost record | Verified by inspection (titles + planning README index) |
| 2 | `FS-001` covers Anthropic/Responses protocols, setup CLI, cache passthrough, OpenTelemetry — a large slice with M0–M5 milestones | Verified |
| 3 | `SCOPE_v1.md` D-01 names the target user as "a developer or small team using coding agents, self-hosted"; D-05 says "stay MIT and self-hosted". Your accepted business direction (D3) is Self-Host **and** Cloud, and D3 argues Cloud monetises the governance plane | Verified — **conflict** |
| 4 | `SCOPE_v1.md` D-08 authorises the dashboard now (overriding BUILD_MAP's Phase-15 gate); ADR-002.4 (TypeScript frontend) aligns with it | Verified |

## Proposed sequence (requires your approval, not mine)

1. **ADR-002.3 becomes an acceptance criterion of FS-002** rather than a standalone build — the engine envelope and
   the route-decision record are the same interface. Confirm with whoever owns FS-002's status.
2. **The load-test harness (D4a) is scheduled as a small standalone slice, before Phase 05's live failure
   injection** — it establishes the baseline that Phase 05's failure runs will be compared against.
3. **Performance triggers A–D are recorded in the observability dashboard contract** (D-08's slice), so they are
   visible to you rather than buried in a metric library.
4. **`SCOPE_v1.md` D-01/D-05 need an amendment** to add Cloud as a second product, or the planning docs will keep
   steering every future agent toward self-host-only. This is a governance fix, not a scope creep: nothing is
   built that the self-host product does not also use.

## Decisions required from you

- **O1:** Approve ADR-002.3 being folded into FS-002 as an acceptance criterion (recommended) rather than a new slice.
- **O2:** Approve the load-test harness as the slice immediately preceding Phase 05's failure-injection evidence.
- **O3:** Approve amending SCOPE_v1 D-01/D-05 to name Cloud as a second product, **on the condition** that no Cloud
  feature is built until Phase 20 — i.e. the amendment changes target-user language, not build order.
