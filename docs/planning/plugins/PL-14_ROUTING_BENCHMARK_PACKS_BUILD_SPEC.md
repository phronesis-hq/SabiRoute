# PL-14 — Routing Benchmark and Regression Packs — Build Specification

**Document type:** Architecture proposal and agent build instruction\
**Status:** Accepted (2026-12-13, owner) — Tier 0; **Accepted (2026-12-14, owner) — all tiers complete (Wave 1)**\
**Canonical candidate source:** `ADDITIONAL_PLUGIN_CANDIDATES.md`\
**Suggested phase:** after Phase 23 capability evidence and route-decision record\
**Kind:** Versioned benchmark pack + runner

## 1. Mission

Make routing behavior independently reproducible. A benchmark pack proves whether a routing
policy, fallback sequence or scorer regresses against a pinned baseline.

## 2. Non-negotiable boundaries

- No live paid provider calls.
- No ML training.
- No invented labels, timestamps, probabilities or selection propensities.
- Synthetic and recorded scenarios must be explicitly distinguished.
- Recorded data must be redacted and anonymized.
- Cost appears only if provider/accounting evidence makes it calculable.
- Chronological split and dataset-integrity gates remain binding.

## 3. Reconnaissance

Read:

- `src/sabiroute/intelligence/dataset.py`
- `src/sabiroute/routing/router.py`
- `src/sabiroute/routing/scoring.py`
- `src/sabiroute/routing/health.py`
- capability and failure-drill specifications
- existing benchmark and replay tooling

## 4. Tier 0 — Contract

| ID | Item | Size | Proof gate |
|---|---|---:|---|
| PL14-T0-01 | Define pack manifest | M | JSON/YAML schema validates |
| PL14-T0-02 | Define scenario fixtures | M | Synthetic/recorded source is explicit |
| PL14-T0-03 | Define baseline and verdict rules | M | Deterministic pass/fail rules are tested |

Pack:

```yaml
name: "routing-regression-v1"
version: "1.0.0"
source: "synthetic"
baselines:
  deterministic-v1: "sha256:..."
scenarios:
  - id: "capability-denial"
    required_capabilities: ["streaming"]
    eligible_deployments: []
    expected_outcome: "model_unavailable"
```

## 5. Tier 1 — Scenario runner

| ID | Item | Size | Proof gate |
|---|---|---:|---|
| PL14-T1-01 | Replay route-decision fixtures | M | Deterministic result is reproduced |
| PL14-T1-02 | Test capability filtering | M | Unknown is not confirmed support |
| PL14-T1-03 | Test health/cooldown filtering | M | Unhealthy route is excluded |
| PL14-T1-04 | Test fallback sequence | M | Retryable and nonretryable outcomes differ |

## 6. Tier 2 — Integrity

| ID | Item | Size | Proof gate |
|---|---|---:|---|
| PL14-T2-01 | Provenance validation | M | Missing source metadata prevents run |
| PL14-T2-02 | Secret/redaction scan | S | Fixtures contain no credentials or prompt data |
| PL14-T2-03 | Baseline checksum validation | S | Tampered baseline is rejected |
| PL14-T2-04 | Dataset chronology | M | Chronological split rule is enforced if used |

## 7. Tier 3 — Reporting

| ID | Item | Size | Proof gate |
|---|---|---:|---|
| PL14-T3-01 | Machine-readable result | S | JSON result is stable |
| PL14-T3-02 | Human route explanation | S | Score and fallback reasons are visible |
| PL14-T3-03 | Artifact naming and retention | S | Runs are reproducibly named |

## 8. Tier 4 — Ecosystem

| ID | Item | Size | Proof gate |
|---|---|---:|---|
| PL14-T4-01 | CI pack execution | M | Regression fail blocks merge |
| PL14-T4-02 | Community pack validator | M | Unknown pack fields fail |
| PL14-T4-03 | Integration with route packs | M | Policy fixture and benchmark baseline coexist |

## 9. Tier 5 — Hardening

| ID | Item | Size | Proof gate |
|---|---|---:|---|
| PL14-T5-01 | Large fixture limits | M | Memory/time bounds are enforced |
| PL14-T5-02 | Parallel run isolation | S | Shared state cannot alter results |
| PL14-T5-03 | Retention and cleanup | S | Temporary data follows policy |

## 10. Acceptance tests

- The same pack and baseline produce the same result.
- Tampered provenance or baseline is rejected.
- No live provider call or training call occurs.
- Capability unknownness remains unknown.
- Fallback and cooldown outcomes match gateway rules.

## 11. Owner decisions

- Initial baseline owner.
- Synthetic versus recorded fixture policy.
- Pack repository/registry.
- CI execution cadence.

## 12. Benchmark lifecycle

`Pack Draft → Provenance Validated → Baseline Pinned → Scenario Run → Verdict`

A run is reproducible only when source, schema, baseline, router version and fixtures are pinned.
Corrections create new records; old evidence is not silently rewritten.

## 13. Parameters and policies

- Data source: synthetic or recorded.
- Chronology: no future leakage or invented timestamps.
- Cost: calculable evidence only.
- Selection propensity: only where actually recorded.
- Baseline: pinned checksum.
- Live provider: prohibited.
- ML training: prohibited.

## 14. Recommended stack

- Existing Python routing/scoring/health modules.
- Existing JSON/YAML fixture conventions.
- pytest property/regression tests.
- CI-only runner.
- Redacted file fixture storage.

## 15. Delivery sequence

1. Recon dataset/routing/replay code.
2. Freeze pack and provenance contract.
3. Implement one synthetic scenario.
4. Add capability/health/fallback matrices.
5. Add baseline checksum and deterministic verdict.
6. Add CI and reporting.

## 16. Definition of Done

Requires provenance validation, deterministic result, tamper tests, no live-provider/no-training
proof, routing explanation, redaction and exact runtime evidence.

## 17. Master implementation prompt

Implement only the assigned `PL14-*` Tier ID. Start read-only and reconcile actual routing,
dataset and replay code. After approval, add only in-process recorded/synthetic scenarios and run
tests. Never invent labels or timestamps and never enable paid provider calls or ML training.

## Approval block

Approved by: SabiRoute owner Date: 2026-12-13 Conditions: Tier 0 only
(PL14-T0-01..03: pack manifest, scenario fixtures, baseline and verdict
rules). No phase number assigned; no scenario runner, integration, or
hardening authorized. Later tiers require their own acceptance entry in
`docs/planning/APPROVALS.md`.

Built 2026-12-13 on the owner's in-session authorization:
`src/sabiroute/benchmarks/routing_packs.py`,
`tests/test_pl14_t0_routing_benchmark_pack.py` — 25 passed.

Approved by: SabiRoute owner / Date: 2026-12-14 / Conditions: PL-14 routing benchmark packs accepted in full: all tiers built and merged (Wave 1, PR #252 closeout); recorded-pack replay pinned by tests; no new benchmark pack authorized by this acceptance alone.
