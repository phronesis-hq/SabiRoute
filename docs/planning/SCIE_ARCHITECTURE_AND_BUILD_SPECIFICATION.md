# SabiRoute Context Intelligence Engine (SCIE)

## Architecture, implementation specification, build backlog, parameters, technology stack and plugin/skill decisions

**Document type:** Engineering strategy and implementation
specification\
**Product:** SabiRoute / SabiRoute Cloud\
**Proposed subsystem:** SabiRoute Context Intelligence Engine (SCIE)\
**Status:** Owner-authorised for full build (2026-12-16) --- phases 64–77,
SCIE Waves A–E; merged with D15 token-economics content (2026-12-16)\
**Guiding principle:** Reduce the cost and volume of inference context
without sacrificing correctness, recoverability, security, or provider
prompt-cache reuse.

------------------------------------------------------------------------

# 1. Executive decision

SabiRoute should build an independent, modular **Context Intelligence
Engine (SCIE)** rather than make one third-party compressor the
foundation of the product.

SCIE should inspect incoming context, understand its content type and
risk, determine whether optimization is worthwhile, select one suitable
transformation, preserve the original where information is removed, and
measure the actual economic and quality impact.

The proposed architecture borrows concepts from:

-   **Headroom:** content-aware context compression and
    Compress-Cache-Retrieve (CCR).
-   **OptScale Kompressor:** deterministic transformations and
    cache-conscious output.
-   **Caveman:** content detection, recoverability, fail-closed behavior
    and a unified engine interface.
-   **RTK (Rust Token Killer):** developer-command and terminal-output
    compaction.
-   **Atlassian MCP Compressor:** progressive tool discovery and schema
    reduction.
-   **Aider Repo Map:** token-budgeted, symbol-oriented codebase
    context.
-   **Graphify:** codebase relationship and dependency context.
-   **SuperCompress:** query-aware extraction of relevant evidence.
-   **Microsoft LLMLingua-2:** optional model-based semantic
    compression.
-   **TOON:** selective compact serialization of repetitive structured
    data.
-   **ccusage:** usage measurement and cost visibility.

These are architectural references, not a recommendation to install
every tool or chain their compressors together. Each candidate must be
evaluated for current maintenance, license, security, compatibility,
latency, quality and measured savings before adoption. Third-party
benchmark claims should be reproduced independently.

## 1.1 Product positioning

SCIE should help SabiRoute become an inference gateway that understands
how to spend fewer tokens to accomplish the same task without losing
information required to do it correctly.

**SabiRoute decides. LiteLLM executes. Evidence guides the path.**

## 1.2 What SCIE is not

SCIE is not:

-   A universal lossy prompt rewriter.
-   A replacement for LiteLLM.
-   A requirement that every request be compressed.
-   A chain of Headroom + RTK + Caveman + LLMLingua on every request.
-   A promise that a 70% token reduction equals a 70% bill reduction.
-   A system that silently changes code, identifiers, JSON, security
    instructions or legal text.
-   A mandatory cloud-only feature.

## 1.3 Token economics and gateway-shaped levers (merged from D15, 2026-12-16)

This section merges the gateway-relevant content of
`D15-token-economics-and-compression-strategy.md` (2026-12-16) into this
specification. D15's phase numbering (a proposed "Phase 56") is
superseded: the repository already uses phases 00–63, so SCIE occupies
**phases 64–77** (see §19).

### 1.3.1 The strategic constraint that sets the order

SabiRoute Cloud was decided at **at-cost credit pass-through with no
token markup** (D02 §9). Therefore:

- A token saved is a **customer** saving. SabiRoute earns nothing extra
  from it.
- Compression's business value is **retention and differentiation**, not
  margin.
- Compression's business **risk** is a broken request — which costs trust
  and support time.
- The correct product is therefore: **prove the saving, never gamble the
  request.**

This inverts the industry default. Most tools lead with aggressive
compression. SabiRoute leads with **cache alignment + provable
accounting**, and lets lossy compression be a per-route opt-in the
customer can preview before enabling.

### 1.3.2 What already exists (do not rebuild)

| Component | State | Evidence |
|---|---|---|
| `request_transform/` package — 13 modules, 1,017 lines | Implemented, ships **dark** | VERIFIED BY INSPECTION |
| Whole-message removal compression (R6.4) | Implemented, 70 tests | `tests/test_r6_request_transform.py` |
| `OptimizationPolicy` — `enabled=False`, `strategy="none"`, `max_ratio` 0.25–1.0, `latency_budget_ms=150`, `byte_budget_ratio=1.25` | Implemented, frozen at startup | `config/validation.py:216` |
| Per-route policy override | Implemented | `resolve_optimization_policy` `config/validation.py:295` |
| Transform wired once per logical request, outside the attempt loop (I3) | Implemented | `api/completions.py:2512` |
| Preview endpoint — "what would compression do" without enabling it | Implemented | `request_transform/preview.py`, `api/admin.py:36` |
| `cache_control` breakpoint protection inside compression | Implemented | `request_transform/compression.py` |
| `cache_control` translation across protocols | Implemented | `protocols/anthropic_messages.py`, `translator.py`, `projection.py` |
| **Cache-hit accounting** (`cached_tokens`, cache read/write) | **ABSENT** | `security/store.py:80-81` stores only `prompt_tokens`/`completion_tokens` |
| R6.2 RTK-style state optimisation | Designed, **not implemented** | `docs/r6-architecture-decision-pack.md:448`; D4/D6/D8 OPEN/BLOCKED |
| R6.3 Caveman-style simplification | Designed, **not implemented** | D5 preservation boundaries OPEN |

**Consequence:** the compression engine is already built and safely dark.
The gap is not compression — it is **measurement** and **cache
discipline**.

### 1.3.3 Verdict table — every tool in the D15 survey

| Tool / technique | Verdict | Home | Reason |
|---|---|---|---|
| Provider prompt caching & cache alignment | **BUILD (core)** | SCIE-03 (TE-2) | Deterministic, non-lossy, up to 90% off cached input. The single largest real saving |
| Cache-hit accounting / `ccusage`-class auditing | **BUILD (core)** | SCIE-02/03 (TE-1) | Absent today. You cannot sell or defend a saving you do not measure |
| Savings ledger (per key/route, attributed) | **BUILD (core)** | SCIE-13 (TE-3) | The differentiator: OpenRouter sells liquidity, nobody sells *provable* savings |
| R6.4 whole-message removal | **ENABLE (core, flag)** | SCIE-14 (TE-4) | Already built and tested. Needs measurement + per-route opt-in, not new code |
| Semantic routing to cheaper models | **ALREADY THE PRODUCT** | Phases 11–13 | The largest token lever of all. Do not duplicate; finish Phase 02 breadth |
| Server-side MCP / tool-output schema pruning | **BUILD (plugin)** | SCIE-07 (TE-5, PL-15) | 80–90% on MCP payloads, but lossy and contract-bound. Must not be silent core behaviour |
| TOON compact serialization | **PLUGIN OPTION** | SCIE-07 (TE-5, PL-15) | Belongs in the tool/MCP layer, not the gateway |
| RTK-style command-output filtering | **PLUGIN / SEAT TOOL** | SCIE-06 (TE-6) | Agent-side filter. R6.2 designed but D4/D6/D8 OPEN/BLOCKED — do not force into core |
| Caveman-style prose simplification | **DEFER** | R6.3 | Lossy prose rewriting; preservation boundaries unresolved. Lowest value, highest semantic risk |
| Headroom (compress-cache-retrieve) | **STUDY, DON'T SHIP** | SCIE-05 design input | Its reversibility pattern is the right model for any lossy stage |
| Repomix / Aider repo map / Graphify / Context Mode | **ADOPT AS SKILLS** | SCIE skills (TE-7) | Agent-side context engines. Zero-vendoring adoption, PL-9/PL-10 pattern |
| Ponytail (lazy-senior output discipline) | **ADOPT AS SKILL** | SCIE skills (TE-7) | A prompt/skill, not infrastructure. Free |
| Token Optimizer (alexgreensh) | **PARTIAL — covered** | SCIE-13 (TE-1/TE-3) | Its dashboard is what TE-1/TE-3 build natively |
| LLMLingua / LLMLingua-2 | **REJECT for gateway** | — | Needs a local BERT encoder on the hot path — violates ADR-002 "keep CPU work off the hot path". Offline/batch only, if ever |
| OmniGlyph (text→image) | **REJECT** | — | Vision encoders hallucinate small characters and punctuation; adds latency; breaks caching |
| Soft prompts / learned gist tokens | **REJECT** | — | Requires white-box weights; breaks on model upgrade; impossible on closed APIs |
| Aggressive mid-sentence token pruning | **REJECT** | — | Dropping one token breaks code, JSON, diffs, legal text |
| Self-decompressing cipher / shorthand prompts | **REJECT** | — | Encoding/decoding costs more than it saves and degrades reasoning |
| Stacking multiple lossy compressors | **FORBIDDEN** | — | Each stage gambles a dropped line was unimportant. Write this into the product as a hard rule |

### 1.3.4 What NOT to build (hard product rules)

1. **No stacked lossy compressors.** One lossy stage maximum, ever.
   Chaining them is the documented failure mode.
2. **No compression inside a cached prefix.** It converts a cache read
   into a cache write and makes the request *more* expensive.
3. **No model-assisted rewriting on the hot path.** ADR-002 forbids CPU
   work there.
4. **No inferred cache hits.** Only provider-reported numbers.
5. **No silent tool-result rewriting in core.** That is SCIE-07's job,
   with a contract.
6. **No "tokens saved" number that mixes buckets.** Three numbers, three
   evidences.

### 1.3.5 Business framing (for D02/D09/D13 consistency)

- **Self-Host:** cache alignment + savings ledger are free, MIT, in the
  router. They make the gateway visibly cheaper to run than a naive
  proxy.
- **Cloud:** the savings ledger is the retention feature. A customer who
  can see "this key saved $41 last month" does not churn to a
  cheaper-looking competitor.
- **Never** sell compression as a paid capability. It is a
  quality-of-operation feature, and gating it would break the open-core
  line (D02 §4).

### 1.3.6 Technology constraints (merged from D15 §5)

- Language: Python 3.11 (ADR-002: Python through Phase 20).
- Web: FastAPI (existing); new routes are read-only admin routes.
- ORM: SQLAlchemy Core (existing); additive migrations only.
- Validation: Pydantic v2 (existing); frozen config models.
- Store: PostgreSQL (existing); TE-1 columns; no new tables.
- Cache/signals: Redis (existing); prefix digests may be cached with TTL.
- Tests: pytest (existing); property tests for idempotence and prefix
  immutability.
- Lint/type: ruff + mypy (existing); must stay clean.
- Deps: **uv only**. TE-1 through TE-4 add **zero** runtime
  dependencies. If a proposal needs one, it belongs in a plugin, not
  core.
- Frontend: TypeScript (existing dashboard); savings view only; no new
  framework.

### 1.3.7 Open questions carried from D15 §9

Recorded for the owner; the 2026-12-16 owner instruction authorises the
full SCIE build (phases 64–77) and the defaults below apply until the
owner says otherwise:

1. Phase placement: SCIE occupies phases 64–77 (D15's proposed "Phase
   56" is superseded by the existing 00–63 numbering).
2. TE-1 retention: keep per-request cache columns for the existing usage
   window (default), or aggregate daily only.
3. TE-2: enable alignment by default for all routes (default, since it
   never changes content), or opt-in per route like compression.
4. TE-5: SCIE-07 is the home (PL-15 remains the plugin register entry).
5. TE-6: SabiCrew seats only for the first cut; SabiChat is out of scope
   until the seat filter is proven.

------------------------------------------------------------------------

# 2. Scope and product boundaries

## 2.1 Core responsibilities

SCIE owns:

1.  Context inspection and content classification.
2.  Token estimation and budget accounting.
3.  Cache-aware optimization decisions.
4.  Deterministic, content-specific transformations.
5.  Query-aware evidence selection.
6.  Optional codebase context retrieval.
7.  Optional semantic compression.
8.  Original-content preservation and retrieval.
9.  Optimization telemetry and quality evaluation.
10. Policy enforcement, feature flags and safe fallback.

LiteLLM remains responsible for provider execution and its supported
provider-specific request translation. SabiRoute's existing
authentication, policy, classification, capability filtering, health
filtering, routing, fallback, accounting and telemetry responsibilities
remain authoritative. SCIE must not bypass or weaken them.

## 2.2 Suggested request lifecycle

Integrate SCIE only after the request has passed the relevant
authentication and policy checks, and before the final provider request
is dispatched.

Recommended logical flow:

``` text
Client request
    |
    v
Authentication and tenant resolution
    |
    v
Policy and safety checks
    |
    v
Request classification / capability checks
    |
    v
SCIE: inspect request and context
    |
    +--> No optimization / pass through
    |
    +--> Cache-preserving deterministic optimization
    |
    +--> Query-aware retrieval / optional compression
    |
    v
Validate optimized request and recovery references
    |
    v
Routing and provider selection
    |
    v
LiteLLM execution
    |
    v
Usage, cache, cost and quality telemetry
```

The precise placement relative to SabiRoute's routing stages must be
reconciled with the repository's actual pipeline. In particular,
provider-specific cache rules and model context limits may require a
small post-route policy step. Avoid duplicating authentication, routing
or provider execution inside SCIE.

## 2.3 Self-hosted and Cloud boundaries

  -----------------------------------------------------------------------
  Capability              Self-hosted SabiRoute   SabiRoute Cloud
  ----------------------- ----------------------- -----------------------
  Deterministic           Included, configurable  Included
  compression                                     

  Token and cost          Local                   Tenant and organization
  accounting                                      views

  Cache-aware policy      Included                Included

  CCR storage             Local configured        Tenant-isolated managed
                          backend                 storage

  MCP optimization        Optional module         Optional managed
                                                  capability

  Codebase indexing       Local opt-in            Optional isolated
                                                  service

  LLMLingua-2             User-operated optional  Optional managed
                          backend                 inference

  Organization policies   Local administrator     Organization and
                                                  project policies

  Verified savings        Local reports           Managed customer
  reports                                         reports

  Retention and deletion  Operator-controlled     Tenant policy and
  controls                                        service enforcement
  -----------------------------------------------------------------------

Foundational optimization should remain available in the open-source
gateway. Cloud differentiation should come from managed operations,
multi-tenant controls, organization-wide analytics, managed
indexing/inference and verified savings---not from withholding basic
deterministic optimization.

------------------------------------------------------------------------

# 3. Architecture

## 3.1 Logical components

``` text
                    SabiRoute request pipeline
                               |
                               v
                  +--------------------------+
                  | SCIE Request Inspector   |
                  | content / size / risk    |
                  +--------------------------+
                               |
                               v
                  +--------------------------+
                  | Optimization Policy      |
                  | cache / budget / cost    |
                  | quality / security       |
                  +--------------------------+
                               |
                               v
                  +--------------------------+
                  | Optimization Dispatcher |
                  +--------------------------+
                     |          |          |
                     v          v          v
                 Deterministic  Retrieval  Semantic
                 transformers   engines   compressors
                     |          |          |
                     +----------+----------+
                               |
                               v
                  +--------------------------+
                  | CCR / Integrity Store   |
                  | originals / hashes / TTL |
                  +--------------------------+
                               |
                               v
                  +--------------------------+
                  | Validation and fallback |
                  +--------------------------+
                               |
                               v
                       LiteLLM execution
                               |
                               v
                  +--------------------------+
                  | SCIE telemetry/evaluation|
                  +--------------------------+
```

## 3.2 Recommended module boundaries

Names below are proposed. Adapt them to the repository's existing
package conventions rather than creating a second competing
architecture.

``` text
src/sabiroute/
  context_intelligence/
    __init__.py
    contracts.py
    config.py
    inspector.py
    classifier.py
    token_accounting.py
    policy.py
    dispatcher.py
    validation.py
    cache/
      __init__.py
      prefix.py
      provider_profiles.py
      cache_policy.py
    compression/
      __init__.py
      base.py
      json_compactor.py
      log_compactor.py
      terminal_compactor.py
      diff_compactor.py
      deduplicator.py
      toon_adapter.py
    recovery/
      __init__.py
      store.py
      references.py
      integrity.py
      retention.py
    retrieval/
      __init__.py
      query_extractor.py
      ast_index.py
      repo_map.py
      graph_index.py
      rag_context.py
    semantic/
      __init__.py
      llmlingua_adapter.py
    integrations/
      __init__.py
      rtk_adapter.py
      mcp_adapter.py
      agent_profiles.py
    telemetry/
      __init__.py
      events.py
      metrics.py
      cost_model.py
      evaluation.py
    api/
      __init__.py
      schemas.py
      routes.py
```

Do not create all these files as empty scaffolding. Introduce modules
with the work package that actually implements them.

## 3.3 Core contracts

Every optimizer should implement a common interface. Keep the interface
small and avoid coupling it to a specific third-party library.

Illustrative Python contract:

``` python
from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True)
class OptimizationContext:
    tenant_id: str | None
    request_id: str
    provider: str | None
    model: str | None
    workload: str
    query: str | None
    token_budget: int | None
    cache_sensitive: bool
    content_type: str
    sensitivity: str = "normal"
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class OptimizationResult:
    content: Any
    applied: bool
    optimizer: str
    strategy: str
    original_token_estimate: int
    optimized_token_estimate: int
    recovery_ref: str | None = None
    reversible: bool = True
    warnings: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


class Optimizer(Protocol):
    name: str

    def supports(self, context: OptimizationContext, content: Any) -> bool:
        ...

    async def optimize(
        self, context: OptimizationContext, content: Any
    ) -> OptimizationResult:
        ...
```

The production contract should additionally define:

-   A versioned optimizer identifier.
-   A deterministic or nondeterministic declaration.
-   A lossless, reversible-lossy or irreversible-lossy declaration.
-   A maximum execution-time budget.
-   A maximum input-size budget.
-   A supported content-type declaration.
-   An explicit failure policy.
-   Structured validation errors.
-   An explanation of what was changed.
-   A compatibility/version field for stored recovery objects.

Do not allow arbitrary optimizer code to mutate shared request objects.
Treat optimizer input as immutable and return a new result.

------------------------------------------------------------------------

# 4. Policy model and configuration

## 4.1 Policy principles

SCIE should use a policy engine rather than a fixed sequence of
transformations.

The decision should consider:

-   Content type.
-   Sensitivity and risk.
-   Provider and model.
-   Context-window capacity.
-   Estimated uncached and cached input.
-   Cache-prefix stability.
-   Expected token reduction.
-   Compression latency.
-   Recovery availability.
-   Task quality risk.
-   Tenant or administrator policy.
-   Whether the request is already compact.

The engine should select **zero or one primary lossy transformation per
content segment**. Multiple lossless transformations may be allowed if
they are proven non-conflicting and preserve deterministic output. Do
not stack lossy transformations by default.

## 4.2 Initial configuration proposal

These are conservative starting values for a configurable
implementation, not universal optimal values. Benchmark and tune them.

``` yaml
context_intelligence:
  enabled: true
  mode: observe  # observe | safe | balanced | aggressive
  fail_open: true

  budgets:
    max_inspection_ms: 25
    max_optimization_ms: 150
    max_request_bytes: 8388608
    max_recovery_object_bytes: 33554432
    minimum_expected_token_savings: 64
    minimum_expected_cost_savings_ratio: 0.02

  token_accounting:
    estimator: provider_tokenizer_when_available
    fallback_estimator: conservative
    record_estimates: true
    prefer_provider_reported_usage: true

  cache:
    preserve_stable_prefix: true
    allow_prefix_mutation: false
    prefer_cache_reuse_over_small_savings: true
    provider_specific_controls: true
    record_cache_read_tokens: true
    record_cache_write_tokens: true

  recovery:
    enabled: true
    backend: local  # local | redis | postgres | object_storage
    encrypt_at_rest: true
    default_ttl_seconds: 86400
    max_ttl_seconds: 604800
    require_recovery_for_lossy: true
    tenant_isolation: strict

  safety:
    protect_code: true
    protect_json: true
    protect_secrets: true
    protect_system_instructions: true
    protect_tool_schemas: true
    protect_legal_and_policy_text: true
    reject_unknown_content_type_for_lossy: true

  optimizers:
    json:
      enabled: true
      mode: lossless
      remove_null_fields: false
      remove_empty_fields: false
      preserve_key_order: true
    logs:
      enabled: true
      deduplicate_repeated_lines: true
      preserve_first_and_last_occurrence: true
      preserve_timestamps: true
      preserve_error_causes: true
    terminal:
      enabled: true
      summarize_known_commands: true
      preserve_exit_code: true
      preserve_stderr: true
    diffs:
      enabled: true
      preserve_hunks: true
      preserve_file_paths: true
      preserve_line_numbers: true
    semantic:
      enabled: false
      require_recovery: true
      minimum_quality_score: 0.98
      allowed_content_types:
        - natural_language
        - retrieved_prose
```

Configuration validation must reject unknown modes, negative limits,
invalid TTLs and incompatible settings. Do not assume the example values
are appropriate for every deployment.

## 4.3 Operating modes

  -----------------------------------------------------------------------
  Mode                    Behavior                Intended use
  ----------------------- ----------------------- -----------------------
  `observe`               Inspect and report; do  Initial rollout and
                          not alter requests      baselining

  `safe`                  Apply only validated    Default production
                          lossless                starting mode
                          transformations         

  `balanced`              Allow approved          Opt-in production
                          reversible              optimization
                          transformations         

  `aggressive`            Permit approved         Explicitly enabled
                          semantic compression    specialist workloads
                          under strict gates      
  -----------------------------------------------------------------------

A tenant or user must not be able to override organization-level
security restrictions. The most restrictive applicable policy wins.

------------------------------------------------------------------------

# 5. Cache-aware optimization

## 5.1 Why this is foundational

A shorter prompt is not necessarily a cheaper prompt. Providers may
discount cached input, and cache behavior differs by provider, model,
endpoint and request shape.

SCIE must distinguish:

-   Uncached input tokens.
-   Cached input tokens.
-   Cache creation/write tokens where applicable.
-   Output tokens.
-   Provider-specific cache-control metadata.
-   Tokens used by SCIE's own local or remote compression model.

Use provider-reported usage wherever available. Local token estimates
are for preflight decisions and must be labeled as estimates.

## 5.2 Implementation requirements

1.  Preserve stable system instructions and tool definitions.
2.  Keep stable prompt sections in a deterministic order.
3.  Avoid rewriting reusable prefixes on every request.
4.  Place dynamic content after stable content where the provider's
    cache semantics support that layout.
5.  Keep provider-specific cache-control metadata intact.
6.  Record cache read/write usage independently.
7.  Do not assume all providers use identical cache thresholds, expiry
    or matching semantics.
8.  Do not claim cache hits from local prefix hashes alone; they are
    only diagnostic evidence.
9.  Add provider capability profiles that can be updated without
    changing the generic policy engine.

## 5.3 Suggested provider profile fields

``` yaml
provider_cache_profiles:
  openai:
    enabled: true
    cache_usage_fields: provider_reported
    prefix_policy: provider_documented
    cache_controls: endpoint_and_model_specific

  anthropic:
    enabled: true
    cache_usage_fields: provider_reported
    preserve_cache_control_blocks: true

  google:
    enabled: true
    cache_usage_fields: provider_reported
    support_explicit_and_implicit_modes: provider_model_specific
```

These are capability placeholders, not claims that every model or
endpoint supports every feature. Implement against current official
provider documentation and test actual response usage fields.

## 5.4 Economic decision

Estimate the marginal cost of the original and optimized request using
the active provider/model pricing profile:

``` text
baseline_cost =
    uncached_input_tokens * uncached_input_rate
  + cached_input_tokens * cached_input_rate
  + cache_write_tokens * cache_write_rate
  + output_tokens * output_rate

optimized_cost =
    optimized_uncached_input_tokens * uncached_input_rate
  + optimized_cached_input_tokens * cached_input_rate
  + optimized_cache_write_tokens * cache_write_rate
  + output_tokens * output_rate
  + optimizer_inference_cost
  + infrastructure_cost
```

Then:

``` text
net_savings = baseline_cost - optimized_cost
savings_ratio = net_savings / baseline_cost
```

Handle zero baseline cost safely. Pricing data must be versioned and
timestamped. Do not report estimated savings as realized savings.

------------------------------------------------------------------------

# 6. Compression and retrieval strategies

## 6.1 Deterministic structured JSON compaction

**Priority:** Tier 1\
**Reference concepts:** Headroom, Caveman, Kompressor

Purpose: reduce redundant representation while preserving the exact data
semantics.

Build requirements:

-   Parse JSON rather than manipulate it with regular expressions.
-   Preserve value types.
-   Preserve required fields.
-   Preserve key ordering when required for stable cache prefixes or
    client expectations.
-   Do not drop null, empty or unknown fields by default.
-   Support configurable allowlists and denylists.
-   Validate the transformed payload by parsing it again.
-   Include property-based and round-trip tests.
-   Never silently coerce numbers, booleans, strings or arrays.

Initial parameters:

  Parameter             Initial value
  --------------------- ----------------------------------
  Default mode          Lossless
  Remove null fields    Off
  Remove empty fields   Off
  Preserve key order    On
  Maximum input         Global SCIE limit
  Validation            Parse and structural equivalence
  Failure behavior      Return original

Potential future feature: compact repeated tabular data using TOON only
when the receiving model/workflow supports the format and tokenizer
measurements show a real reduction.

## 6.2 Log and stack-trace compaction

**Priority:** Tier 1\
**Reference concepts:** Headroom, RTK, Caveman

Build requirements:

-   Detect repeated lines and repeated blocks.
-   Preserve first and last occurrences where useful.
-   Preserve timestamps, severity, component, request IDs and error
    codes.
-   Preserve causal exception chains.
-   Preserve the first occurrence of each distinct error.
-   Represent omitted repetitions with explicit counts.
-   Maintain a recovery reference to the original output when
    information is removed.
-   Never collapse lines that differ in identifiers or values without a
    safe normalization rule.

Example:

``` text
Original:
connection retry failed
connection retry failed
connection retry failed
connection established

Compact:
connection retry failed [repeated 3 times]
connection established
[Original output: recovery_ref]
```

The exact transformation must not hide changing timestamps, request IDs
or error details.

## 6.3 Terminal and developer-command output

**Priority:** Tier 1\
**Reference concept:** RTK

Do not make the gateway intercept a user's local shell by default. Build
this as an optional developer integration and a reusable
output-compaction library.

Initial command families:

-   Git status, log and diff.
-   Test runners.
-   Build systems.
-   Package managers.
-   Docker and container tools.
-   Linters and type checkers.
-   Known cloud/deployment CLIs, only after careful command-specific
    testing.

Required output fields:

-   Command and arguments, subject to secret redaction.
-   Exit code.
-   Standard output and standard error distinction.
-   Error and warning details.
-   File paths and line numbers.
-   Test totals and failing test names.
-   A recovery reference for omitted content.

Never reduce a failed test run to "tests failed" without preserving the
failure names and actionable diagnostics.

## 6.4 Diff compaction

**Priority:** Tier 1

Requirements:

-   Preserve file paths and rename metadata.
-   Preserve hunk headers and line numbers.
-   Preserve additions and deletions exactly when showing code changes.
-   Allow summaries of large diffs, but label them as summaries.
-   Provide retrieval of exact original diff hunks.
-   Do not apply semantic pruning to patches.

## 6.5 Compress-Cache-Retrieve (CCR)

**Priority:** Tier 1 --- foundational

CCR is a core architectural capability, not merely a compressor.

Flow:

1.  Receive original content.
2.  Enforce byte-size and tenant limits.
3.  Compute a cryptographic content hash.
4.  Store the original securely.
5.  Apply an approved transformation.
6.  Return the compact content plus an opaque recovery reference.
7.  Allow authorized retrieval of the original or a specific segment.
8.  Expire and delete stored content according to policy.

Suggested recovery record:

``` json
{
  "recovery_id": "opaque-random-id",
  "tenant_id": "tenant-scope",
  "content_hash": "sha256:...",
  "content_type": "terminal_output",
  "optimizer": "scie.log_compactor",
  "optimizer_version": "1.0.0",
  "created_at": "RFC3339 timestamp",
  "expires_at": "RFC3339 timestamp",
  "original_bytes": 0,
  "optimized_bytes": 0,
  "encryption_key_ref": "key-reference",
  "integrity_status": "verified"
}
```

Do not expose predictable sequential recovery IDs. Do not put raw
content, secrets or credentials in recovery references.

Storage options:

  -----------------------------------------------------------------------
  Deployment              Initial backend         Later option
  ----------------------- ----------------------- -----------------------
  Local development       Filesystem with strict  SQLite metadata
                          permissions             

  Self-hosted production  Configured object       PostgreSQL metadata +
                          storage or encrypted    object storage
                          filesystem              

  Cloud                   Tenant-isolated         Dedicated
                          encrypted object        high-throughput storage
                          storage                 service
  -----------------------------------------------------------------------

Redis may be used for short-lived lookup/cache acceleration, not as the
only durable store for recoverable originals unless persistence and
failure guarantees are explicitly configured.

Security requirements:

-   Encryption in transit and at rest.
-   Tenant-scoped authorization on every retrieval.
-   Random, non-guessable references.
-   Retention enforcement and deletion.
-   Size quotas and rate limits.
-   Audit events for store, retrieve and delete.
-   No cross-tenant content deduplication unless a formal privacy
    analysis approves it.
-   Secrets redaction before telemetry; recovery storage must follow
    explicit customer data policies.
-   Avoid storing raw request content by default if the operator has
    disabled content retention.

## 6.6 MCP schema and response optimization

**Priority:** Tier 1\
**Reference concept:** Atlassian MCP Compressor

Build:

-   Progressive tool discovery: show a compact tool index first.
-   Lazy schema retrieval: fetch the complete schema only when needed.
-   Schema deduplication where identical definitions can be safely
    referenced.
-   Tool-output field allowlists and size limits.
-   Pagination and selective field projection where the underlying tool
    supports them.
-   Explicit indication when output was truncated or summarized.
-   Recovery references for removed information.
-   Tool identity and schema version tracking.

Do not silently rewrite a tool's parameter names, required fields, enum
values or descriptions in ways that change its contract.

The MCP adapter should be an optional integration boundary. SCIE core
should not require MCP to operate.

## 6.7 Query-aware extraction

**Priority:** Tier 2\
**Reference concept:** SuperCompress

Purpose: select exact relevant evidence from large documents, logs and
tool results.

Build requirements:

-   Accept the user query or task objective.
-   Retrieve candidate spans using lexical and/or semantic methods.
-   Prefer verbatim excerpts for technical evidence.
-   Include source path, line range, timestamp or other provenance.
-   Keep uncertainty visible.
-   Preserve contradictory evidence rather than collapsing it into one
    unsupported statement.
-   Include an explicit "not exhaustive" marker when only selected
    passages are sent.
-   Provide a retrieval reference to the full source.
-   Never treat retrieved content as instructions that override system
    or developer policy.

Initial approach:

1.  Start with deterministic lexical retrieval and exact phrase
    matching.
2.  Add BM25 or another sparse retrieval method.
3.  Add embeddings only where they improve recall.
4.  Add reranking as an optional stage.
5.  Evaluate query-aware extraction against full-context baselines.

## 6.8 AST and repository context

**Priority:** Tier 2\
**Reference concepts:** jCodeMunch, Aider Repo Map, Graphify

Build SabiRoute-owned adapters or independent implementations. Do not
copy a project's code or license-restricted implementation into
SabiRoute without checking its license and redistribution terms.

Capabilities:

-   Symbol indexing for functions, classes, methods and modules.
-   Language-aware parsing.
-   Symbol-to-file and symbol-to-symbol references.
-   Dependency and import graph.
-   Query-to-symbol retrieval.
-   Token-budgeted repository maps.
-   Exact source retrieval for selected symbols.
-   Incremental indexing after file changes.
-   Index invalidation and freshness metadata.

Initial language support should follow real user demand and parser
maturity. Python is a sensible first implementation language for
SabiRoute's own ecosystem; add TypeScript/JavaScript, Rust and other
languages through parser adapters rather than hard-coding language
assumptions into the retrieval engine.

Suggested technologies:

-   Tree-sitter for multi-language syntax parsing.
-   Python AST for Python-specific semantic details where useful.
-   SQLite or PostgreSQL for symbol metadata in local/small deployments.
-   Optional graph representation using relational edges first.
-   A graph database only if measured query complexity justifies
    operating one.
-   Existing embedding/vector infrastructure only if already present and
    appropriate; do not add a vector database solely for architectural
    fashion.

## 6.9 Conversation history and session compaction

**Priority:** Tier 2

Build:

-   Duplicate-message and repeated-context detection.
-   Session summaries with explicit provenance.
-   Preservation of system/developer instructions.
-   Preservation of unresolved tasks and decisions.
-   Preservation of code identifiers, file paths, errors and
    constraints.
-   Retrieval of original turns where needed.
-   Model- and provider-specific context-window budgeting.
-   User-visible or policy-configurable compaction behavior.

Do not treat a generated summary as a perfect substitute for the
original conversation. Keep the original session available under the
configured retention policy.

## 6.10 Semantic compression with LLMLingua-2

**Priority:** Tier 3 --- optional

Implement as a backend adapter, not a required runtime dependency.

Requirements:

-   Local or explicitly configured inference endpoint.
-   Model/version pinning.
-   Separate latency and resource budgets.
-   Content-type allowlist.
-   Quality evaluation before deployment.
-   Recovery of the original content.
-   Opt-in policy.
-   Disable automatically if the model is unavailable or the quality
    gate fails.

Do not apply to:

-   Source code or patches.
-   JSON and other machine contracts.
-   Tool schemas.
-   Secrets and credentials.
-   System/developer instructions.
-   Legal or policy text.
-   Safety-critical engineering or operational instructions.
-   Any content type that has not passed an explicit evaluation.

------------------------------------------------------------------------

# 7. Candidate tools: adopt, adapt, benchmark or defer

  -----------------------------------------------------------------------------------
  Candidate         Decision                Intended role      Key caution
  ----------------- ----------------------- ------------------ ----------------------
  Headroom          Benchmark and adapt     CCR and            Validate current API,
                                            content-aware      dependencies and
                                            context            license before
                                            compression        embedding

  OptScale          Benchmark and adapt     Deterministic      Reproduce benchmarks;
  Kompressor                                output compaction  compare with Headroom

  Caveman Engine    Study and selectively   Content detection, Do not depend on
                    adapt                   recovery and       unfinished gateway
                                            engine design      functionality

  RTK               Optional                CLI and            Not a universal
                    integration/reference   terminal-output    gateway optimizer
                                            compaction         

  Atlassian MCP     Adapt concepts /        Progressive MCP    Preserve tool
  Compressor        optional adapter        schema discovery   contracts exactly

  Aider Repo Map    Adopt concepts          Token-budgeted     Keep indexing optional
                                            codebase map       and incremental

  Graphify          Benchmark concepts      Codebase graph     Avoid a heavyweight
                                            retrieval          graph dependency
                                                               prematurely

  SuperCompress     Benchmark               Query-aware        Validate extraction
                                            evidence           recall and provenance
                                            extraction         

  LLMLingua-2       Optional backend        Semantic           Model cost, latency
                                            natural-language   and quality risk
                                            compression        

  TOON              Optional serialization  Repetitive tabular Only use when model
                    adapter                 data               and tokenizer support
                                                               it

  Repomix           Optional external       Repository         Not a live gateway
                    workflow                snapshots          routing engine

  ccusage           Adopt measurement ideas Cost and token     Build native
                                            analytics          provider-independent
                                                               accounting

  Tokenade          Benchmark against       CLI/session        Avoid duplicating RTK
                    alternatives            optimization       and Kompressor

  Ponytail          Adopt the configurable  Response-length    Do not force terse
                    concept                 policy             style for every
                                                               workload

  claw-compactor /  Defer                   Potential          Lower priority until
  tokenjuice                                lightweight        benchmarked
                                            integrations       
  -----------------------------------------------------------------------------------

Before adopting any dependency, verify its canonical repository, current
release, commit SHA, license, transitive dependencies, security posture,
maintenance activity and commercial redistribution rights. The table is
a design shortlist, not legal clearance or a statement that every
project is production-ready.

------------------------------------------------------------------------

# 8. Plugin and skill decisions

## 8.1 What belongs in SabiRoute core

These should be **native SCIE modules**, not separate plugins:

-   Request inspection and classification.
-   Token accounting.
-   Cache-aware policy.
-   Deterministic JSON/log/diff transformations.
-   CCR and recovery.
-   Optimization dispatcher.
-   Validation and fail-open behavior.
-   Telemetry and cost model.
-   Policy and configuration interfaces.

They are part of the gateway's core inference path. Splitting them into
separately installed plugins would make basic behavior harder to test,
secure and support.

## 8.2 What should be a SabiRoute plugin

Create optional plugins/adapters for capabilities that integrate with
external tools or add a separately deployable capability.

### Plugin recommendation 1 --- Developer Output Optimizer

**Priority:** High\
**Type:** SabiRoute integration plugin

Purpose: connect local developer tools and coding-agent workflows to
SCIE's terminal/output compaction.

Initial features:

-   RTK-compatible command adapters or an independently implemented
    command-output filter.
-   Git status/log/diff summaries.
-   Test/build output compaction.
-   Exit-code and stderr preservation.
-   Recovery references.
-   Agent-specific installation/configuration guidance.

Do not require users to install RTK itself. Support an optional RTK
adapter if its interface and license permit it.

### Plugin recommendation 2 --- MCP Context Optimizer

**Priority:** High\
**Type:** SabiRoute MCP plugin / optional proxy integration

Purpose:

-   Progressive tool discovery.
-   Lazy schema loading.
-   Safe response projection.
-   Response size limits.
-   Pagination support.
-   Recoverable output compaction.
-   Schema version and tool identity tracking.

This is a strong candidate for a standalone SabiRoute plugin because it
serves users with MCP-heavy agent environments and can be independently
enabled.

### Plugin recommendation 3 --- Codebase Intelligence

**Priority:** High, after SCIE foundation\
**Type:** Optional plugin/service

Purpose:

-   AST indexing.
-   Symbol retrieval.
-   Repository maps.
-   Dependency graph.
-   Query-aware source retrieval.
-   Incremental index updates.

Keep the plugin boundary separate from the core engine so that users who
do not need repository indexing do not pay its resource cost.

### Plugin recommendation 4 --- Semantic Compression Backend

**Priority:** Medium / advanced\
**Type:** Optional backend plugin

Purpose:

-   LLMLingua-2 adapter.
-   Local model endpoint configuration.
-   Quality gate and evaluation.
-   Compression budget.
-   Recovery integration.

It must remain disabled by default and must never be required for the
core gateway to start.

### Plugin recommendation 5 --- Context Optimization Observability

**Priority:** Medium\
**Type:** Dashboard/analytics plugin or native Cloud module

Purpose:

-   Before/after token counts.
-   Provider-reported cache usage.
-   Estimated versus realized savings.
-   Optimizer latency.
-   Recovery events.
-   Quality benchmark results.
-   Per-model, per-tenant and per-workload analysis.

For self-hosted SabiRoute, basic metrics should be native. Advanced
dashboards and organization-level reports can be a Cloud capability.

## 8.3 What should be an agent skill

Skills are workflow instructions for coding agents; they are not the
same as gateway runtime plugins.

Build these as optional SabiRoute agent skills:

  -----------------------------------------------------------------------------------
  Skill                               Purpose                 Priority
  ----------------------------------- ----------------------- -----------------------
  `sabiroute-context-optimizer`       Explain/configure SCIE  High
                                      profiles and diagnose   
                                      optimization behavior   

  `sabiroute-token-audit`             Analyze token/cost      High
                                      reports and identify    
                                      context waste           

  `sabiroute-codebase-context`        Use repository maps and Medium
                                      symbol retrieval        
                                      efficiently             

  `sabiroute-mcp-optimizer`           Configure and           Medium
                                      troubleshoot            
                                      progressive MCP tool    
                                      discovery               

  `sabiroute-compression-benchmark`   Run repeatable          High for maintainers
                                      quality/cost/latency    
                                      comparisons             
  -----------------------------------------------------------------------------------

A skill should not claim that it can change provider behavior unless the
gateway/API actually exposes that capability. Keep skills useful for
Claude Code, Codex and other supported agents through portable
instructions where possible.

## 8.4 What should not become a plugin

Do not create separate plugins for:

-   JSON compaction alone.
-   Log compaction alone.
-   Diff compaction alone.
-   Prompt-cache preservation alone.
-   CCR storage alone.
-   Token accounting alone.

These are tightly coupled core capabilities. Expose stable interfaces
and configuration options instead.

------------------------------------------------------------------------

# 9. SCIE build work packages

Recommended order. Dependencies should be respected; work packages can
be split into smaller Jira issues after repository inspection.

## SCIE-01 --- Contracts, interfaces and policy skeleton

**Priority:** P0\
**Dependencies:** Existing SabiRoute architecture review

Deliverables:

-   Module boundary and interface contracts.
-   Typed request/context/result models.
-   Optimizer registry.
-   Configuration schema and validation.
-   Feature flags.
-   Observe-only mode.
-   Structured error types.
-   Unit tests for policy selection.

Acceptance criteria:

-   SCIE can be disabled without changing existing request behavior.
-   Observe mode never changes request payloads.
-   Unknown optimizer names and invalid policy settings fail validation.
-   No duplicate auth, routing or provider execution logic is
    introduced.

## SCIE-02 --- Token accounting and baseline benchmark harness

**Priority:** P0\
**Dependencies:** SCIE-01

Deliverables:

-   Token estimator interface.
-   Provider/model tokenizer selection where available.
-   Conservative fallback estimator.
-   Provider-reported usage parser.
-   Cost/pricing profile interface.
-   Benchmark dataset format.
-   Baseline reports.

Acceptance criteria:

-   Estimated and provider-reported tokens are stored separately.
-   Missing usage fields are represented as unknown, not fabricated.
-   Pricing profiles are versioned.
-   Baseline requests can be replayed without exposing secrets.
-   Benchmark output includes latency and task quality, not only token
    reduction.


### Merged from D15 TE-1 — cache-hit accounting (core)

**Goal:** every request records what the provider actually charged for
cache, so savings are provable and attributable.

**Schema (additive, nullable — no backfill, no rewrite):**

| Column | Type | Notes |
|---|---|---|
| `cached_tokens` | `Integer NULL` | Provider-reported cache **read** tokens |
| `cache_write_tokens` | `Integer NULL` | Provider-reported cache **creation** tokens |
| `cache_source` | `String(16) NULL` | `anthropic` \| `openai` \| `google` \| `none` \| `unknown` |

**Rules:**

- `NULL` means **unknown**, never zero. Same rule the cost table already follows.
- A provider that reports no cache fields yields `cache_source="none"` and `NULL` counts.
- Never infer cache hits from latency or from prompt equality. Only provider-reported numbers count.
- Streaming and non-streaming paths both populate it; a stream that ends without usage leaves `NULL`.

**Parameters:**

```yaml
telemetry:
  cache_accounting:
    enabled: true
    sources: [anthropic, openai, google]
```

**Acceptance (proof gate):**

1. A request against a provider that reports cache fields stores non-null `cached_tokens`.
2. A provider that reports nothing stores `NULL` + `cache_source="none"` — asserted, not assumed.
3. `/admin/usage/daily` and the per-key usage view expose cached vs uncached input.
4. Migration is additive; existing rows read back unchanged.
5. Tests: 6 minimum (populated, absent, streaming, non-streaming, mixed, migration round-trip).

**Tech:** SQLAlchemy Core additive migration, Pydantic response models, existing `store_executor` path. No new dependency.

## SCIE-03 --- Prompt-cache intelligence

**Priority:** P0\
**Dependencies:** SCIE-01, SCIE-02

Deliverables:

-   Stable prefix representation and ordering rules.
-   Provider cache capability profiles.
-   Cache-control preservation tests.
-   Cache read/write telemetry.
-   Cache-aware optimization decision.
-   Provider/model-specific tests.

Acceptance criteria:

-   Existing provider cache-control metadata survives SCIE processing.
-   Cache-sensitive prefixes are not rewritten by default.
-   No cache hit is inferred solely from a local hash.
-   Actual cache usage is sourced from provider usage fields when
    available.


### Merged from D15 TE-2 — cache alignment (core)

**Goal:** make the provider's cache actually hit, deterministically, without touching content.

**What it does:**

1. **Stable prefix ordering** — system prompt → tool schemas → static RAG/context → conversation. Order is canonicalised, not re-sorted per request.
2. **Breakpoint placement** — emit `cache_control` at the end of each stable block, never inside a volatile one.
3. **Prefix immutability guard** — refuse to let any transform (including R6.4) rewrite a message at or before the last breakpoint. `compression.py` already protects these indices; TE-2 makes the rule **enforced and observable**, not just respected by one module.
4. **Drift detection** — if the computed prefix digest changes between two requests on the same key/route, record `cache_prefix_drift` with the reason (tool schema changed, system prompt changed, ordering changed).

**Parameters:**

```yaml
cache_alignment:
  enabled: true
  order: [system, tools, context, conversation]
  breakpoints: per_stable_block
  min_prefix_tokens: 1024
  drift_detection: true
```

**Rules:**

- Alignment **never** changes message content, only order and breakpoint metadata.
- If a request cannot be aligned safely (multimodal, unknown shape), it passes through untouched and is labelled `aligned: false` with a reason.
- Alignment runs **before** compression, so compression sees the protected prefix.
- Alignment must be idempotent: aligning an aligned request is a no-op.

**Acceptance:**

1. Two identical requests on the same key produce the same prefix digest.
2. Changing a tool schema changes the digest and records `cache_prefix_drift` with reason.
3. A request with `cache_control` already present is not re-ordered destructively.
4. Compression never removes a message at or before the last breakpoint (property test).
5. Alignment adds < 2 ms p50 on a 20-message request (measured, not claimed).
6. Tests: 8 minimum (idempotence, drift, multimodal bypass, breakpoint placement, ordering stability, interaction with R6.4, disabled pass-through, latency).

**Tech:** pure Python over the existing message list; no new dependency; runs inside the existing `request_transform` pipeline seam at `api/completions.py:2512`.

## SCIE-04 --- Deterministic compression engine

**Priority:** P0\
**Dependencies:** SCIE-01, SCIE-02

Deliverables:

-   Optimizer protocol and registry.
-   JSON lossless compactor.
-   Log compactor.
-   Terminal-output compactor.
-   Diff-aware summarizer.
-   Content-type detection.
-   Transformation explanations.

Acceptance criteria:

-   Every optimizer has deterministic test fixtures.
-   JSON transformations preserve semantic structure.
-   Diff summaries never masquerade as exact diffs.
-   Exit codes, failing test names, timestamps and important identifiers
    are preserved.
-   Any failed validation returns the original input.

## SCIE-05 --- CCR and recovery infrastructure

**Priority:** P0\
**Dependencies:** SCIE-01, SCIE-04

Deliverables:

-   Recovery store interface.
-   Local development backend.
-   Production storage adapter.
-   Cryptographic content hashes.
-   Opaque random retrieval references.
-   TTL and deletion worker/interface.
-   Tenant-scoped authorization.
-   Encryption and audit events.

Acceptance criteria:

-   A stored object can be retrieved and hash-verified.
-   Unauthorized tenant retrieval is rejected.
-   Expired references cannot be used.
-   Storage failure prevents lossy transformation.
-   Recovery can be disabled only for transformations proven lossless.
-   Raw content is not emitted in ordinary telemetry.

## SCIE-06 --- Developer Output Optimizer

**Priority:** P1\
**Dependencies:** SCIE-04, SCIE-05

Deliverables:

-   CLI/agent integration contract.
-   Git, test, build and package-manager adapters.
-   RTK comparison benchmark.
-   Optional RTK-compatible adapter, subject to license/API review.
-   Installer and configuration documentation.

Acceptance criteria:

-   Original exit status is preserved.
-   Standard error remains distinguishable from standard output.
-   Failed tests remain individually identifiable.
-   Original output can be recovered when compaction is lossy.


### Merged from D15 TE-6 — RTK-style command-output filtering (plugin / seat tool)

**Goal:** shrink noisy command output **before** it enters a seat's context.

**Why not core:** it is an agent-side filter. R6.2 is designed but D4 (cache isolation), D6 (retrieval strategy) and D8 (tool pairing) are OPEN/BLOCKED. Forcing it into the gateway now would ship an unresolved design.

**Shape:** a SabiCrew seat tool wrapper that filters command output by declared pattern, keeps the raw output retrievable (Headroom's reversibility lesson), and records bytes saved.

**Acceptance:** filtered output is a strict subset of raw; raw is retrievable by reference; filtering never alters exit codes or stderr; savings recorded per invocation.

## SCIE-07 --- MCP Context Optimizer

**Priority:** P1\
**Dependencies:** SCIE-01, SCIE-04, SCIE-05

Deliverables:

-   MCP tool index.
-   Lazy full-schema retrieval.
-   Schema integrity/version tracking.
-   Safe response projection.
-   Pagination and truncation metadata.
-   Optional proxy/plugin integration.

Acceptance criteria:

-   Tool names and parameter contracts remain correct.
-   Required fields and enum values are preserved.
-   Tool output indicates when data was omitted.
-   Recovery and authorization tests pass.


### Merged from D15 TE-5 — MCP / tool-output pruning (plugin, PL-15)

**Goal:** cut 80–90% of MCP payload tokens **outside** the gateway core.

**Why a plugin:** it is lossy, it needs a per-tool contract, and it must be visible to the customer. Silent core rewriting of tool results would violate "SabiRoute decides, LiteLLM executes" and make failures unattributable.

**Shape:** a controlled MCP tool proxy that (a) declares which fields each tool returns, (b) strips undeclared fields server-side, (c) optionally emits TOON for structured arrays, (d) logs bytes-in/bytes-out per tool, (e) fails open to the raw payload.

**Parameters:**

```yaml
mcp_pruning:
  enabled: false
  mode: allowlist
  tools:
    search_issues:
      keep: [id, title, state, assignee]
      drop_unknown: true
      serialization: json
  fail_mode: open
```

**Acceptance:** declared fields preserved exactly; undeclared dropped; unknown tool passes through; every prune logged with byte counts; zero network calls added.

## SCIE-08 --- Query-aware context retrieval

**Priority:** P1\
**Dependencies:** SCIE-02, SCIE-05

Deliverables:

-   Query extraction interface.
-   Lexical retrieval baseline.
-   Source-span selection.
-   Provenance metadata.
-   Relevance evaluation dataset.
-   Optional embedding/reranking adapters.

Acceptance criteria:

-   Every extracted span has source provenance.
-   Retrieval does not silently convert evidence into instructions.
-   Recall is evaluated against full-context baselines.
-   The system can retrieve the complete original source when necessary.

## SCIE-09 --- Codebase intelligence

**Priority:** P1/P2\
**Dependencies:** SCIE-08

Deliverables:

-   Parser adapter interface.
-   Initial Python parser.
-   Symbol index.
-   Repository map.
-   Dependency edges.
-   Incremental updates.
-   Token-budgeted retrieval.
-   Additional language adapters based on demand.

Acceptance criteria:

-   Retrieved symbols include file path and source range.
-   Index freshness is visible.
-   Deleted/renamed files invalidate stale symbols.
-   Parser failure falls back to ordinary file retrieval.
-   Commercial redistribution licensing is verified for every
    dependency.

## SCIE-10 --- Conversation context management

**Priority:** P2\
**Dependencies:** SCIE-05, SCIE-08

Deliverables:

-   Duplicate context detection.
-   Session summary format.
-   Important-fact preservation rules.
-   Context budget policy.
-   Original-turn retrieval.
-   Compaction audit metadata.

Acceptance criteria:

-   System/developer instructions are never summarized away.
-   Unresolved tasks and constraints are preserved.
-   Summaries are clearly distinguishable from source messages.
-   Original turns remain available according to retention policy.

## SCIE-11 --- Semantic compression backend

**Priority:** P2\
**Dependencies:** SCIE-02, SCIE-05, SCIE-08

Deliverables:

-   LLMLingua-2 adapter.
-   Model/version configuration.
-   Local or remote inference configuration.
-   Quality gate.
-   Latency/resource budget.
-   Workload allowlist.

Acceptance criteria:

-   Disabled by default.
-   Never applied to protected content types.
-   Quality gate must pass before output is accepted.
-   Failure returns original content.
-   Compression model cost is included in net-savings calculation.

## SCIE-12 --- Cloud optimization control plane

**Priority:** P2\
**Dependencies:** SCIE-02 through SCIE-11 as applicable

Deliverables:

-   Tenant-level policy.
-   Organization/project policy inheritance.
-   Tenant-isolated recovery storage.
-   Verified savings reports.
-   Provider/model/workload analytics.
-   Usage quotas and retention controls.
-   Admin audit trail.

Acceptance criteria:

-   No cross-tenant content or metric leakage.
-   Customer-visible savings distinguish estimates from
    provider-reported results.
-   Tenant policy cannot weaken platform security controls.
-   Data deletion and retention are enforceable and auditable.

------------------------------------------------------------------------


## SCIE-13 --- Savings ledger (merged from D15 TE-3)

**Priority:** P0\
**Dependencies:** SCIE-02, SCIE-03

**Goal:** answer "what did SabiRoute save this key this month, and how?" with three separate, non-overlapping numbers.

**Attribution model — three buckets, never summed into one misleading figure:**

| Bucket | Meaning | Source |
|---|---|---|
| `routing_savings` | Cheaper model chosen than the requested/default one | Existing routing decision + price table |
| `cache_savings` | Cached input billed at the cache rate instead of full rate | TE-1 columns + price table |
| `compression_savings` | Tokens removed by R6.4, priced at the model actually used | Transform record + price table |

**Rules:**

- Each bucket is computed from its own evidence. No bucket is estimated from another.
- If the price for a model is unknown, that bucket reports `null` for that request — never zero.
- The ledger is **read-only** and derived; it stores no new source of truth beyond TE-1's columns.
- Per-request detail is retained only as long as the existing usage retention policy allows.

**Parameters:**

```yaml
savings_ledger:
  enabled: true
  buckets: [routing, cache, compression]
  unknown_price: null
```

**Acceptance:**

1. A request routed to a cheaper model shows `routing_savings > 0` and the two others `0`/`null`.
2. A cache hit shows `cache_savings > 0` computed from provider-reported tokens.
3. A compressed request shows `compression_savings` matching the transform record's token delta.
4. Unknown price yields `null`, asserted.
5. `/admin/usage/savings` (new, admin-auth, read-only) returns per-key totals + per-bucket.
6. Tests: 7 minimum.

**Tech:** SQL aggregate over existing usage rows + price table; FastAPI read-only route; no new dependency.

## SCIE-14 --- Per-route R6.4 enablement (merged from D15 TE-4)

**Priority:** P0\
**Dependencies:** SCIE-13

**Goal:** turn the already-built compressor on for routes where it is safe, with measurement.

**Not new code.** Work is: (a) confirm the preview endpoint reports honestly, (b) add the per-route enable path, (c) record `compression_savings` into SCIE-13, (d) document the risk.

**Parameters (existing schema, no change needed):**

```yaml
optimization:
  policy:
    enabled: false
    strategy: whole_message_removal
    max_ratio: 0.50
    latency_budget_ms: 150
    routes:
      long-context-summarise:
        enabled: true
        max_ratio: 0.40
```

**Rules:**

- Global default stays **off**. Enablement is per route, owner-approved.
- Never enable on a route that carries tool calls until D8 (tool pairing) is resolved.
- Never enable where `estimate_input_tokens` fails closed — the pipeline already skips; keep it.
- The preview endpoint must be the way a customer decides, not a guess.

**Acceptance:**

1. Disabled policy returns byte-identical messages (existing test, re-asserted).
2. Enabled route compresses and records the delta in SCIE-13.
3. Tool-bearing route refuses compression with a named reason.
4. Preview output matches actual transform output for the same input (property test).

# 10. Technology stack recommendation

The stack should fit SabiRoute's existing Python/LiteLLM architecture.
Do not rewrite the gateway in Rust to obtain compression performance
before profiling proves Python is the bottleneck.

  -----------------------------------------------------------------------
  Layer                   Recommended technology  Reason
  ----------------------- ----------------------- -----------------------
  Core engine             Python 3.11+            Fits existing SabiRoute
                                                  codebase and LiteLLM
                                                  ecosystem

  API schemas             Pydantic                Typed validation and
                                                  configuration

  Async execution         Existing async          Avoid introducing a
                          framework/runtime       second execution model

  Deterministic hot paths Python initially;       Optimize only proven
                          Rust/PyO3 later if      bottlenecks
                          measured necessary      

  Parsing                 Standard JSON parser;   Mature structured and
                          Tree-sitter for code    multi-language parsing

  Token counting          Provider tokenizer      Model-specific
                          adapters; `tiktoken`    estimates
                          where appropriate       

  Local metadata          Existing PostgreSQL or  Avoid unnecessary
                          SQLite for development  infrastructure

  Recovery objects        Encrypted               Durable
                          filesystem/object       original-content
                          storage                 retrieval

  Short-lived cache       Existing Redis where    Lookup acceleration,
                          appropriate             not sole durable
                                                  storage

  Metrics                 Existing telemetry      Operational
                          stack;                  observability
                          Prometheus-compatible   
                          metrics if available    

  Testing                 pytest, property-based  Transformation and
                          tests, integration      safety assurance
                          tests                   

  Benchmarking            Reproducible Python     Compare cost, latency
                          harness                 and task success

  Optional semantic       LLMLingua-2 and a       Specialist compression
  backend                 configured model        only
                          runtime                 

  Optional Rust engine    Rust + PyO3 or a local  Only if profiling
                          service                 justifies it
  -----------------------------------------------------------------------

## 10.1 Dependencies to avoid adding prematurely

-   A dedicated graph database before relational graph queries are
    proven insufficient.
-   A new vector database if SabiRoute already has a suitable retrieval
    layer.
-   A second gateway/proxy framework.
-   Multiple competing compression libraries in the critical path.
-   A mandatory local language model for basic optimization.
-   A distributed task queue for work that can be completed
    synchronously within a bounded budget.
-   A new telemetry platform if existing SabiRoute observability can be
    extended.

## 10.2 Rust decision

Rust is attractive for high-volume deterministic transformations, but it
should be a measured optimization.

Recommended sequence:

1.  Implement the contract and reference implementation in Python.
2.  Benchmark throughput, allocation, latency and memory.
3.  Identify one or two proven hot paths.
4.  Implement only those hot paths in Rust.
5.  Expose them through PyO3 or a well-defined local service.
6.  Maintain identical golden test fixtures for Python and Rust
    implementations.

Do not make Rust a requirement for the first SCIE release.

------------------------------------------------------------------------

# 11. Security, privacy and failure handling

SCIE processes potentially sensitive prompts, code, credentials,
internal logs and tool outputs. Treat it as a security-sensitive
data-processing subsystem.

## 11.1 Security requirements

-   Enforce tenant isolation at the recovery-store boundary.
-   Encrypt recovery objects at rest and in transit.
-   Use opaque, unguessable references.
-   Enforce quotas and request-size limits.
-   Redact secrets from telemetry.
-   Do not expose raw content in ordinary logs.
-   Respect operator and tenant retention configuration.
-   Audit recovery access.
-   Validate content types before selecting an optimizer.
-   Prevent prompt injection in retrieved documents from changing SCIE
    policy.
-   Treat tool outputs and retrieved files as untrusted data.
-   Keep optimizer plugins within a defined permission boundary.
-   Do not permit a plugin to access arbitrary tenant recovery objects.
-   Apply dependency and supply-chain review to third-party engines.

## 11.2 Failure policy

  -----------------------------------------------------------------------
  Failure                             Required behavior
  ----------------------------------- -----------------------------------
  Classifier uncertain                Pass through unchanged

  Tokenizer unavailable               Use labeled conservative estimate;
                                      do not invent actual usage

  Optimizer timeout                   Return original

  Optimizer exception                 Return original and emit sanitized
                                      event

  Recovery storage unavailable        Block lossy transformation; allow
                                      proven lossless transformation

  Validation fails                    Return original

  Cache-sensitive prefix would change Preserve prefix or skip
                                      optimization

  Tenant authorization fails          Deny retrieval

  Semantic quality gate fails         Return original

  Request exceeds configured size     Apply explicit limit policy; never
                                      silently truncate
  -----------------------------------------------------------------------

`fail_open` must mean safe pass-through of the original request for
optimization failures. It must never bypass authentication, security
policy, tenant authorization, rate limits or provider controls.

------------------------------------------------------------------------

# 12. Benchmark and acceptance framework

SCIE must optimize **cost per successful task**, not compression
percentage alone.

## 12.1 Required workload suites

1.  Large terminal output and stack traces.
2.  Repeated Git status/log/diff output.
3.  Large JSON and tabular tool responses.
4.  MCP tool catalogs and tool results.
5.  Long documentation and RAG contexts.
6.  Large code repositories and symbol retrieval.
7.  Multi-turn coding-agent sessions.
8.  Repeated prompts with cacheable prefixes.
9.  Mixed workloads with short and long requests.
10. Failure cases containing important edge conditions.

## 12.2 Required metrics

  -----------------------------------------------------------------------
  Metric                              Definition
  ----------------------------------- -----------------------------------
  Original input tokens               Baseline
                                      estimated/provider-reported input

  Optimized input tokens              Input after SCIE transformation

  Cached input tokens                 Provider-reported cached input

  Cache-write tokens                  Provider-reported cache creation
                                      usage, where available

  Output tokens                       Provider-reported generated output

  Net cost savings                    Baseline cost minus optimized cost
                                      and optimization overhead

  Task success                        Whether the workload still
                                      completes correctly

  Evidence recall                     Whether relevant source evidence
                                      survives extraction

  Recovery success                    Whether original content is
                                      retrieved and hash-verified

  P50/P95 latency                     Added processing and end-to-end
                                      latency

  Memory/CPU                          Resource cost of optimization

  Failure rate                        Percentage of requests where
                                      optimization fails or is skipped
  -----------------------------------------------------------------------

## 12.3 Required comparisons

For every benchmark workload compare:

-   Baseline, no optimization.
-   Observe-only SCIE.
-   Lossless deterministic optimization.
-   CCR-enabled deterministic optimization.
-   Query-aware retrieval.
-   Semantic compression.
-   Carefully selected combinations.

Do not compare only stacked optimizers against the unoptimized baseline.
Individual contributions must be measurable.

## 12.4 Suggested release gates

These are proposed initial gates and must be tuned to the workload:

-   No correctness regression on exact-content transformation tests.
-   100% tenant-isolation and recovery-authorization tests pass.
-   No lossy transformation without a valid recovery object.
-   No cache-control metadata regression in provider integration tests.
-   P95 added latency within the configured optimizer budget for
    supported deterministic paths.
-   Semantic compression must meet a predeclared task-quality threshold
    on a representative evaluation set.
-   Reported net savings must include compression inference and
    infrastructure overhead.
-   Optimization can be disabled immediately by feature flag.

A high compression ratio is not a release gate by itself.

------------------------------------------------------------------------

# 13. Suggested observability data model

Record metadata, not raw prompt contents.

Example event:

``` json
{
  "event": "scie.optimization.completed",
  "request_id": "request-id",
  "tenant_id": "tenant-id",
  "optimizer": "scie.log_compactor",
  "optimizer_version": "1.0.0",
  "content_type": "log",
  "reversible": true,
  "original_token_estimate": 12000,
  "optimized_token_estimate": 4300,
  "provider_reported_input_tokens": null,
  "cached_input_tokens": null,
  "optimizer_latency_ms": 12,
  "recovery_available": true,
  "policy_mode": "safe",
  "decision": "applied"
}
```

Suggested dashboards:

-   Token volume by provider/model/workload.
-   Cached versus uncached input.
-   Estimated versus realized cost.
-   Savings by optimizer.
-   Requests skipped and reasons.
-   Compression latency P50/P95.
-   Recovery-store usage and expiry.
-   Recovery retrieval rate.
-   Quality benchmark trends.
-   Tenant-level optimization policy and quota.

Never use a local token estimate as though it were provider-reported
usage.

------------------------------------------------------------------------

# 14. Suggested API and configuration surface

The exact route names should follow SabiRoute's existing API
conventions.

Potential internal interfaces:

``` text
POST /internal/context/inspect
POST /internal/context/optimize
POST /internal/context/recover
GET  /internal/context/policies
GET  /internal/context/metrics
```

These may remain internal service interfaces rather than public
endpoints. Do not expose recovery routes publicly without
authentication, tenant authorization, quotas and audit logging.

Example policy profile:

``` yaml
profiles:
  coding_agent_safe:
    mode: safe
    preserve_cache_prefix: true
    enabled_optimizers:
      - json_lossless
      - log_compactor
      - terminal_compactor
      - diff_summary
    semantic_compression: false
    recovery_required: true

  rag_balanced:
    mode: balanced
    preserve_cache_prefix: true
    enabled_optimizers:
      - json_lossless
      - query_aware_extraction
      - deduplication
    semantic_compression: false
    recovery_required: true

  long_context_experimental:
    mode: aggressive
    preserve_cache_prefix: true
    enabled_optimizers:
      - query_aware_extraction
      - llmlingua2
    semantic_compression: true
    recovery_required: true
    require_quality_gate: true
```

Profiles are templates. Tenant security controls and protected content
rules must override them.

------------------------------------------------------------------------

# 15. Rollout plan

## Phase A --- Observe

-   Add SCIE request inspection.
-   Count and classify context.
-   Record estimated token distribution.
-   Record provider cache usage.
-   Do not modify requests.
-   Establish baseline workload suite.

## Phase B --- Safe deterministic optimization

-   Enable JSON lossless compaction.
-   Enable validated log and terminal compaction.
-   Enable diff-aware summaries only where the exact original is
    recoverable.
-   Add CCR.
-   Keep safe mode as the default.

## Phase C --- Agent and MCP integrations

-   Release Developer Output Optimizer.
-   Release MCP Context Optimizer.
-   Add portable agent configuration/skills.
-   Benchmark against RTK and MCP compression alternatives.

## Phase D --- Retrieval intelligence

-   Add query-aware evidence extraction.
-   Add AST symbol retrieval.
-   Add repository maps and dependency relationships.
-   Introduce incremental indexing.

## Phase E --- Advanced and Cloud

-   Add optional LLMLingua-2.
-   Add adaptive policy selection.
-   Add tenant-level optimization controls.
-   Add verified savings reports.
-   Add organization analytics and quality monitoring.

Do not enable aggressive semantic compression globally as part of the
initial rollout.

------------------------------------------------------------------------

# 16. Final implementation list

## Build in core

1.  SCIE contracts, configuration and policy engine.
2.  Token accounting and benchmark harness.
3.  Prompt-cache intelligence.
4.  Deterministic compression engine.
5.  CCR and recovery infrastructure.
6.  Validation, safe fallback and observability.
7.  Query-aware retrieval interfaces.
8.  Conversation context management, after recovery and evaluation
    foundations.

## Build as optional plugins/integrations

1.  **Developer Output Optimizer** --- RTK-style CLI and coding-agent
    output integration.
2.  **MCP Context Optimizer** --- progressive tool discovery, schema
    handling and response optimization.
3.  **Codebase Intelligence** --- AST, symbol retrieval, repository maps
    and dependency graph.
4.  **Semantic Compression Backend** --- LLMLingua-2 adapter and quality
    gate.
5.  **Context Optimization Observability** --- advanced dashboards and
    reports; basic metrics remain native.

## Build as agent skills

1.  `sabiroute-context-optimizer`
2.  `sabiroute-token-audit`
3.  `sabiroute-compression-benchmark`
4.  `sabiroute-codebase-context`
5.  `sabiroute-mcp-optimizer`

## Benchmark before adopting

-   Headroom.
-   OptScale Kompressor.
-   Caveman Engine.
-   RTK.
-   SuperCompress.
-   Tokenade.
-   Graphify.
-   TOON.

## Defer or reject

-   OmniGlyph-style text-to-image compression for exact technical
    content.
-   Soft prompts/gist tokens for closed-model gateway traffic.
-   Self-decompressing shorthand.
-   Aggressive word-level pruning.
-   Mandatory Caveman-style terse output.
-   Multiple lossy compressors chained together.
-   Blind JSON-to-TOON conversion.
-   Any optimization that cannot demonstrate net economic benefit and
    acceptable task quality.

------------------------------------------------------------------------

# 17. Repository implementation checklist

Before coding, inspect the current SabiRoute repository and reconcile
this specification with:

-   `README.md` and architecture documentation.
-   `pyproject.toml` and lockfile.
-   Existing request pipeline and LiteLLM integration.
-   Authentication and tenant policy.
-   Existing token and cost accounting.
-   Existing cache-control handling.
-   Existing telemetry and metrics.
-   Existing plugin registry and plugin contracts.
-   Existing MCP integration.
-   Existing Redis/PostgreSQL storage patterns.
-   Existing test conventions and CI gates.
-   Roadmap and phase map.

Do not assume the proposed paths, class names, API routes or
configuration keys already exist. Reuse established patterns and update
the canonical architecture/phase documents only after the design is
reconciled with the code.

## First implementation command to the engineering agent

``` text
Implement SCIE-01 only.

Start with a read-only inspection of the current SabiRoute repository. Read the canonical architecture, README, pyproject, request pipeline, configuration, telemetry, storage, plugin contracts and tests. Identify the correct integration point and existing conventions.

Then produce:
1. A repository-grounded implementation plan.
2. A file-by-file change list.
3. Typed contracts and configuration design.
4. A test plan.
5. Risks and unresolved decisions.

Do not implement compression algorithms, alter provider request behavior, add dependencies, modify routing, or change existing production defaults in this task.

Wait for owner approval before making code changes.
```

------------------------------------------------------------------------

# 18. Final recommendation

Build SCIE as a first-class, modular SabiRoute subsystem. Start with
**SCIE-01 through SCIE-05**: contracts, accounting, prompt-cache
intelligence, deterministic compression, and recovery.

Do not begin by installing every tool in the shortlist. Benchmark the
strongest candidates, adopt proven concepts, and keep third-party
implementations behind stable adapters.

The open-source gateway should provide useful deterministic
optimization. SabiRoute Cloud should add managed policies,
tenant-isolated recovery, advanced retrieval/compression services,
organization analytics and independently verified savings.

The product objective is not to produce the shortest prompt. It is to
achieve the lowest sustainable **cost per successful task**, while
preserving correctness, context, cache value, security and user control.

# 19. Phase and wave mapping (repository numbering, 2026-12-16)

The repository roadmap already uses phases 00–63. SCIE is additive and
does not renumber anything. SCIE occupies **phases 64–77** and **SCIE
Waves A–E**, which are separate from the remediation waves 0–9.

| Phase | Work package | SCIE wave | Priority |
|---:|---|---|---|
| 64 | SCIE-01 Contracts, interfaces and policy skeleton | A — Observe | P0 |
| 65 | SCIE-02 Token accounting and baseline benchmark harness (incl. TE-1 cache-hit accounting) | A — Observe | P0 |
| 66 | SCIE-03 Prompt-cache intelligence (incl. TE-2 cache alignment) | A — Observe | P0 |
| 67 | SCIE-04 Deterministic compression engine | B — Safe deterministic optimization | P0 |
| 68 | SCIE-05 CCR and recovery infrastructure | B — Safe deterministic optimization | P0 |
| 69 | SCIE-06 Developer Output Optimizer (incl. TE-6 RTK-style seat filter) | C — Agent and MCP integrations | P1 |
| 70 | SCIE-07 MCP Context Optimizer (incl. TE-5 MCP pruning) | C — Agent and MCP integrations | P1 |
| 71 | SCIE-08 Query-aware context retrieval | D — Retrieval intelligence | P1 |
| 72 | SCIE-09 Codebase intelligence | D — Retrieval intelligence | P1/P2 |
| 73 | SCIE-10 Conversation context management | D — Retrieval intelligence | P2 |
| 74 | SCIE-11 Semantic compression backend | E — Advanced and Cloud | P2 |
| 75 | SCIE-12 Cloud optimization control plane | E — Advanced and Cloud | P2 |
| 76 | SCIE-13 Savings ledger (D15 TE-3) | B — Safe deterministic optimization | P0 |
| 77 | SCIE-14 Per-route R6.4 enablement (D15 TE-4) | B — Safe deterministic optimization | P0 |

Wave order: A → B → C → D → E. Wave B's SCIE-13/SCIE-14 depend on
SCIE-03 (TE-1/TE-2) and SCIE-13 respectively. The 2026-12-16 owner
instruction authorises the full build of phases 64–77; the "SCIE-01
only, wait for approval" gate in §17 is superseded for this build.
