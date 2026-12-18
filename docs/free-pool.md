# Free Pool — design, enforcement status and roadmap fit

Last verified: 2026-12-17. Evidence basis: documentary; extracted verbatim from the README
during remediation Wave 8 (owner-approved 2026-12-17). No claim is upgraded by the move.

## 🆓 Free Pool

**Status: runtime enforcement implemented behind a disabled-by-default flag; catalogue, quotas, and shared inference still ahead.** The design below stands; the enforcement subsection after it describes what actually runs today.

### What is Free Pool?

Two goals, in order:

A. **Free Model Discovery** — a trustworthy catalogue where developers discover models, free-tier conditions, capabilities, access requirements, and restrictions, each claim source-linked and verification-stamped.
B. **Shared Free Inference** — a possible future SabiRoute service through which users obtain inference without supplying their own provider API keys.

Discovery comes first; shared inference is a later, separately gated direction. Both remain subordinate to SabiRoute's original purpose: Free Pool expands the gateway's value without becoming a separate platform with its own routing engine.

### One platform, three experiences, one routing foundation

The long-term product is one platform with three top-level experiences over a single shared routing foundation:

1. **SabiRoute Gateway** — the core local-first gateway, policy engine, and routing system (this repository's focus today).
2. **SabiRoute Free Pool** — the evidence-backed model discovery and access-information layer.
3. **SabiRoute Web Platform** — the public website, documentation, catalogue interface, developer onboarding, and eventual playground/chat experiences.

The dashboard, playground, and chat are capabilities *of the Web Platform*, not separate routing backends. All request execution — local or hosted, BYOK or platform-managed — stays governed by the same SabiRoute routing, eligibility, security, and telemetry rules.

### Catalogue, registry, router: three distinct concepts

- **Free Pool catalogue** — discovered models, provider information, published allowances, access arrangements, restrictions, evidence, and verification status. Informational.
- **Runtime deployment registry** — the deployments actually configured for a SabiRoute instance to attempt (`config/config.yaml` today).
- **Routing and policy engine** — decides which configured deployments are eligible for a request and selects among them.

These may share validated data contracts, but they are not one undifferentiated source of truth. **A model listed in Free Pool is not thereby configured, accessible, healthy, or usable** through any particular SabiRoute instance.

### Free access, stated accurately

Free-tier claims differ by access arrangement:

- **BYOK** — the user supplies their own provider credentials; that provider's terms apply to that user.
- **Platform-managed access** — SabiRoute uses credentials it controls (future; requires explicit provider-terms acceptance, server-side credential handling, and quota/budget enforcement).
- **Local inference** — execution depends on the user's own runtime and hardware.
- Anything else only when explicitly identified and supported.

Quotas, restrictions, account eligibility, geography, and terms vary by arrangement — and a provider's free tier must never be assumed to permit shared platform usage. One-time promotional credits are not recurring capacity; request-rate limits do not imply monthly token allowances; identifiers sharing a quota pool are counted once. Only five distinct things may be claimed, each on its own evidence: the **published allowance**, the **access actually configured** under a specific arrangement, the **estimated aggregate capacity** (assumptions explicit), the **observed consumption**, and the **current runtime health**. Provider credentials are never exposed to the browser.

### Current versus future

**Now (discovery track):** source-linked provider/model information, published free-tier conditions, explicit capability evidence, access-mode distinctions, quota/restriction metadata, verification status, and mapping between catalogue entries and configured deployments — all without requiring ML.

**Later (shared inference track, gated):** a hosted inference service with explicit acceptance criteria covering provider terms and permissions, server-side credential handling, authentication, quota and budget enforcement, abuse controls, privacy and data retention, cost exposure, observability, incident handling, and operational capacity. Shared hosted inference is ambition, not an implemented feature.

### Runtime enforcement status

Implemented, unit- and API-tested (stub execution, file-backed database — no live providers yet):

- `src/sabiroute/freepool/` — an explicit allowlist policy (`SABIROUTE_FREEPOOL_ENABLED`, `SABIROUTE_FREEPOOL_DEPLOYMENTS`), **disabled by default**; a disabled gateway fails closed on Free Chat requests rather than pretending to serve them.
- a pre-execution gate in `api/completions.py` that narrows candidates to mapped deployments through the existing `Router` — no parallel ranking, no execution duplication; denial happens before any LiteLLM call with stable reasons (`free_pool_unmapped_deployment`, `free_pool_no_capable_deployment`, `free_pool_no_healthy_deployment`, …).
- durable usage-source attribution (`unknown` / `free_pool` / `byok` / `paid`): admission starts `unknown` and becomes `free_pool` only when the gate allows; denied or spoofed requests stay `unknown`; legacy rows are never backfilled. Only `free_pool` is assigned today.

For this track, runtime quota enforcement is implemented and unit-/API-tested (`tests/test_user_quotas.py`) for the opt-in pilot cohort: 50,000 tokens per UTC calendar day, fail-closed when quota state is unavailable. This is stub-execution evidence, not live-provider evidence. Still unimplemented: catalogue-to-registry mapping data, provider-terms validation, shared inference itself, and provider-side quota discovery.

### Fit with the existing roadmap

Free Pool is a cross-cutting workstream, not a roadmap replacement — phases keep their numbers, names, and gates:

- Phases 09–10 governance (auth, rate limits, budgets) underpins any future shared access.
- Phase 11 capability filtering constrains which catalogue-mapped deployments are ever eligible.
- Phase 12 `deterministic-v1` stays the measured baseline; Phase 14 benchmarks against it unchanged.
- Phase 13 gates stand: discovery needs no training data, and any future ML ranks only already-eligible candidates.
- Phase 15 dashboard work may surface verified catalogue, health, routing, and usage information.
- Phase 20 production architecture carries the operational, financial, and security controls shared inference would require.

