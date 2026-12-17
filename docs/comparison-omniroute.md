# SabiRoute vs OmniRoute — comparison, method and limits

Last verified: 2026-12-17. Evidence basis: **documentary** — read from the OmniRoute README
(2,271 lines) and the SabiRoute tree at `af6c9f9`. No head-to-head run was executed for this
document.

## Why this comparison exists

Both projects sit in the same category: a local gateway that fronts many model providers and
picks one for each request. They are not the same product, and the differences are structural
rather than cosmetic. Stating them plainly is more useful than a feature-count table.

## What OmniRoute is

A broad AI gateway and routing layer with a large surface: provider adapters, a rules-based
auto-router, a "Smart Router" described as combining semantic analysis, cost optimisation and
health checks, MCP support, a desktop app, a usage dashboard, and a catalogue of free-tier
models. Its README is a product page: 2,271 lines, 40+ badges, installers, marketing voice.

## What SabiRoute is

A routing **control plane** with an explicit boundary: SabiRoute decides, LiteLLM executes.
It owns authentication, policy, classification, capability and health filtering, routing
decisions, deterministic fallback, budgets, rate limits, observability and telemetry. It does
not own provider execution. Its README is 780 lines and is written as an engineering record:
phase statuses, evidence labels, and a known-limitations section.

## Comparison

| Dimension | OmniRoute | SabiRoute | Evidence |
|---|---|---|---|
| Category | AI gateway + routing product | Routing control plane over LiteLLM | READMEs |
| Execution | Own adapters and proxy | LiteLLM execution engine | `src/sabiroute/providers/litellm_client.py` |
| Routing basis | Rules + semantic/cost/health router | Capability → health → policy → score; deterministic before ML | `src/sabiroute/routing/` |
| Explainability | Not documented as a contract | Decisions must be explainable; deterministic path survives ML failure | operating protocol §6 |
| Evidence discipline | Badges and claims | Labelled statuses (VERIFIED BY INSPECTION / RUNTIME / INFERRED / UNVERIFIED) | operating protocol §2 |
| Benchmarks | Claims 3.8× cost reduction, 95% latency improvement, 99.9% uptime | No published comparison; harness exists, comparison degenerate | `docs/benchmarking.md` |
| Distribution | npm, desktop app, installers | Python package, uv, local-first | `pyproject.toml` |
| Maturity signal | Large public surface | 21 phases, most Complete, several Blocked | phase table |

## The benchmark claim, stated honestly

OmniRoute's README states **3.8× cost reduction, 95% latency improvement and 99.9% uptime**
for its Smart Router. This document does not verify those numbers and cannot: no method,
dataset, hardware, model mix, traffic profile or baseline is published with them.

SabiRoute's own harness (`scripts/benchmark_routing.py`, `docs/benchmarking.md`) runs
deterministic synthetic packs and records measured observations, but its current comparison is
**degenerate**: groq is both the first-healthy and the highest-scoring deployment, so the
ranking does not discriminate. A comparison between the two products would therefore set an
unpublished claim against a harness that cannot yet separate its own candidates.

**Conclusion:** no performance comparison between SabiRoute and OmniRoute is made here. If one
is wanted, the prerequisite is a benchmark where at least two deployments genuinely compete,
run twice with the same seed, with the method published.

## What SabiRoute should not copy

- The badge wall and the marketing voice.
- Unverifiable multipliers.
- A desktop-app surface before the gateway foundation is proven.

## What SabiRoute can learn

- **Onboarding speed.** OmniRoute gets a user running in one command; SabiRoute's getting
  started is correct but long.
- **Catalogue breadth as a feature.** The free-tier catalogue is a real differentiator;
  SabiRoute's Free Pool is design prose rather than a shipped catalogue.
- **A visible product surface.** OmniRoute ships a dashboard and a desktop app; SabiRoute's
  console is read-only and Phase 15.

## Limits of this document

- Read from two READMEs and one source tree. No OmniRoute code was inspected.
- No shared workload was run against both.
- OmniRoute's claims are reported as claims, not as findings.
- Related: `docs/planning/reference/02_competitor_matrix.md` holds the older research notes
  and its own snapshot-date caveats.
