# D14 — OpenRouter Recon & Gateway Intel (SDKs, OAuth/BYOK, Portkey, Kong)

Status: Proposed (analysis only — no code changes authorized)
Date: 2026-12-07
Sources: 7 uploaded repos (typescript-sdk, python-sdk, go-sdk, ai-sdk-provider, terraform-provider-openrouter, sign-in-with-openrouter, Portkey gateway, Kong) + operator's OpenRouter/LiteLLM summary md.
License note: everything inspected is Apache-2.0 or MIT. We may study patterns and even reuse code with attribution. We should NOT copy code into SabiRoute without an explicit license/attribution decision — patterns and API-shape learnings are clean; verbatim code is a separate decision.

## 0. What "reverse engineering" can and cannot mean here

The OpenRouter backend is closed-source; the SDKs only expose the **public API surface** — no routing internals, scoring, or infra. So the honest framing is:

- **Possible:** learn the API contract shape (what parameters their router accepts), their BYOK credential model, their OAuth flow, their control-plane resource model (Terraform), and study two full open-source gateways (Portkey, Kong) for architecture.
- **Not possible:** recover how their router actually scores/selects providers. Their summary's claim of "Cloudflare edge + TS/React stack" is unverified folklore — treat as hypothesis, not fact.

SabiRoute already has a working deterministic-v1 router; the intel below is about **contract design and product surface**, not copying scoring logic.

## 1. What each repo reveals

### typescript-sdk / python-sdk / go-sdk (same generated API surface)

One OpenAPI-generated client across three languages. The func file listing is effectively a **map of OpenRouter's product surface** (this is the most valuable artifact in the batch):

- **Routing parameters live in the request body**, not a separate service: `provider.only`, `provider.allow_fallbacks`, batch provider preferences, `cost_tier` (0–10, cost-vs-quality balance; deprecated `order`-style knob superseded), plus the auto-router plugin model. Their routing config is *per-request*, stateless — SabiRoute's route-policies-in-config is a legitimate differentiator, not a gap.
- **BYOK is a first-class CRUD resource** (`byokCreate/List/Get/Update/Delete`): raw key is **write-only, encrypted at rest, never returned** after creation; credentials carry `allowed_models` (model coverage), `allowed_api_key_hashes` (restrict which SabiRoute-style API keys may use it), exclusivity mode (credential can be pinned so a model *only* routes through it, 404 if none eligible), and a **self-declared data region** (`global|europe|us`) for regional eligibility. Not verified by the platform — for OpenAI/Fireworks the region is inferred from key material.
- **OAuth is server-side key exchange, not classic user OAuth**: `oAuthCreateAuthorizationUrl` → user approves → `oAuthExchangeAuthCodeForAPIKey` (authorization code + PKCE + SHA-256 code challenge, JWKS listing endpoint). The product primitive is "**exchange a login for an API key**."
- Guardrails/policies are a deep subsystem: budget, capacity, moderation, model-availability, account policies with per-key and per-member assignments, bulk assign/unassign, SCIM group opt-outs. This is the enterprise tier surface (Phase 41-45 territory).
- Other surfaces visible: vault/secrets (intern-scoped, metadata-only responses — names + fingerprints, **never values**), presets (versioned request templates with restore), containers (agent sandbox), batch API, analytics query API, observability endpoints CRUD, private endpoints/providers.
- go-sdk ships a small `retry` package: typed `BackoffStrategy` config — simple and worth mirroring.

### terraform-provider-openrouter

Resource list = their control plane's persisted entities: `openrouter_apikey`, `openrouter_byokkey` (with a dedicated `byokkey_write_only.go` — write-only attribute handling in Terraform!), `credits`, guardrail configs (budget/moderation/model-availability), workspace/federation tokens/transport. Lesson: **anything you want customers to declare in IaC must exist as a stable API resource from day one.** SabiRoute's Phase 51 account plane should be designed API-resource-first so a Terraform provider is a cheap future add-on.

### sign-in-with-openrouter

Zero-backend PKCE: `lib/openrouter-auth.ts` does verifier generation, redirect, code exchange, localStorage key storage, cross-tab sync — pure `fetch`, framework-agnostic. Notably they publish it as an **agent skill** (`OpenRouterTeam/skills` repo, `skills/openrouter-oauth/SKILL.md`, installable via Claude Code plugin marketplace). Two lessons: (1) the OAuth-onboarding UX pattern for SabiRoute Cloud BYOK-connect; (2) they distribute docs-as-skill — exactly the plugin/skill inventory pattern D13 contemplates.

### ai-sdk-provider

Thin facade over Vercel AI SDK (`provider.ts` + per-modality dirs: chat/completion/embedding/image/reranking/evaluation). Lesson for SabiRoute: the integration surface agents actually use is **one provider adapter**, not N SDKs. SabiRoute should be "an OpenAI-compatible endpoint + one ai-sdk provider" — which it already is via LiteLLM. No action needed; validates the decision.

### Portkey gateway (MIT, TypeScript)

Architecture: middleware pipeline (`requestValidator → cache → hooks → log → adminAuth`), per-provider transformer dirs (`src/providers/openai/…` — one dir per provider with per-endpoint files: chatComplete, complete, createBatch, cancelBatch…), `retryHandler.ts` using `async-retry` with per-request timeout + `AbortController`, retry status signaled via response headers, config-driven (`conf.json`: `plugins_enabled`, credentials, cache, integrations). Deployable on Cloudflare Workers (`wrangler.toml`). Lessons:

1. **Provider transformer directory pattern** maps cleanly onto SabiRoute's LiteLLM engine-contract boundary — SabiRoute doesn't need per-provider code (LiteLLM has it), but the *naming/organization discipline* (one adapter per provider, per-endpoint) is worth copying when SabiRoute eventually bypasses LiteLLM.
2. **Retry budget via time, not count** (`MAX_RETRY_LIMIT_MS` — retry until wall-clock budget exhausted, not N attempts). Sharper than fixed-count fallback; candidate for the bounded-fallback logic in `api/completions.py`.
3. Cache middleware as a first-class pipeline stage — matches SabiRoute's phase plan; no new learning beyond confirmation.

### Kong (Apache-2.0, Lua/Nginx)

AI plugin family as **separate composable plugins**: `ai-proxy`, `ai-prompt-guard`, `ai-prompt-decorator`, `ai-prompt-template`, `ai-request-transformer`, `ai-response-transformer`. Route-type-scoped config schema (`llm/v1/chat` gates provider-native options). Lessons:

1. **Plugin-per-concern decomposition**: guard, decorate, template, transform-before, transform-after as five independent stages rather than one monolith. Directly relevant to SabiRoute's guardrail phase and D13 plugin blueprint — SabiRoute's guardrails should follow this seam structure.
2. Enterprise-grade config schema discipline (typed schema.lua with cross-field validation) — model for Pydantic policy models in the control plane.

## 2. Adopt / Avoid / Defer for SabiRoute

| # | Learning | Where it lands | Disposition |
|---|----------|----------------|-------------|
| 1 | Write-only BYOK keys (never returned, fingerprints only) | Cloud plan / Phase 51 account plane, vault design | **Adopt** — table stakes, matches vault metadata-only pattern |
| 2 | BYOK credential fields: `allowed_models`, key-hash restriction, region declaration, exclusivity | Credential schema (D12 BYOK-first) | **Adopt** the schema shape; exclusivity is a differentiator worth copying concept |
| 3 | OAuth = "exchange login for API key" (PKCE, no client secrets for public clients) | Cloud onboarding UX | **Adopt** for SabiRoute Cloud Phase 41+; publish as agent skill later (their skills-repo pattern) |
| 4 | Time-budget retries instead of attempt-count fallback | `api/completions.py` bounded fallback | **Adopt** small change in a later phase (not now — phases 36-40 first) |
| 5 | Terraform-provider-ready API resources (stable CRUD, write-only attrs) | Phase 51 design constraint | **Adopt** as design principle; provider itself **Defer** post-launch |
| 6 | Kong's plugin-per-concern seams (guard/decorate/template/transform) | D13 plugin blueprint + guardrail phase | **Adopt** in blueprint; no code now |
| 7 | Portkey provider-transformer dir discipline | Engine-contract boundary, future non-LiteLLM engine | **Defer** — record for ADR-002 migration trigger |
| 8 | `cost_tier`-style single-knob cost/quality routing dial | Route policy surface | **Consider** — nice product-facing simplification of deterministic-v1 weights; product decision |
| 9 | Presets (versioned request templates) | PL-2 route packs (phase 55) | **Defer — settled 2026-12-08**: folded into the PL-2 backlog as a candidate scope item; no new phase; owner acceptance gates it |
| 10 | Copying any code verbatim (Apache/MIT sources) | Any phase | **Avoid** without explicit owner license/attribution decision; patterns only |

## 3. Answers to the two quoted angles

- **Competitor-set angle:** OpenRouter's public repos confirm their moat is ops (provider liquidity, pricing telemetry, edge infra), not API contract novelty — the contract is a clean OpenAI-compatible surface plus per-request routing prefs. Portkey and Kong confirm SabiRoute's chosen stack (FastAPI control plane, LiteLLM engine) sits in the same design space as their TS/Lua equivalents. Nothing in these repos threatens the D12 "BYOK-first, OpenRouter-as-aggregator" plan; if anything, their BYOK schema *validates* it.
- **BYOK/OAuth angle for Cloud:** adopt their three patterns wholesale at Phase 41+: write-only encrypted credentials with model-scope + key restrictions; PKCE code-exchange login→key; and publish the connect flow as an agent skill. Paystack/NGN stays SabiRoute's own; the credential layer above it is provider-agnostic either way.

## 4. No re-zip needed

LiteLLM is already vendored as a dependency in the SabiRoute repo — nothing further to extract from it for this exercise.

## 5. Supplement (2026-12-08) — deep-dive pass

Companion deep-dive: `COMPETITOR-INTEL-2026-12-OPENROUTER-PUBLIC-SURFACE.md` (same repo
batch, second analysis pass). This section is the canonical record; D14 remains the
governing recon doc. New findings not already in §1–§2, and two corrections.

### 5.1 Full request-level routing vocabulary (from TS SDK `providerpreferences.ts`)

The complete `provider` preference object on chat requests: `allow_fallbacks`, `order[]`,
`only[]`, `ignore[]`, `sort` (price/throughput/latency), `max_price` **per modality**
(prompt/completion/image/audio/request), `quantizations[]`, `require_parameters`,
`preferred_max_latency`, `preferred_min_throughput`, `data_collection`,
`enforce_distillable_text`, `tee`, `zdr`.

Disposition: **adopt the vocabulary shape** when the phase-35 routing schema and phase-50
request contract are finalized, so OpenRouter-shaped configs port to SabiRoute. This is
contract design, not scoring logic — deterministic-v1 remains the engine. (Refines row 8:
`cost_tier`-style single knob stays a "consider"; the multi-knob vocabulary is the adopt.)

### 5.2 Policy-engine invariants worth copying (from Terraform schemas)

1. Budget policies: `limit_usd` + `reset_interval` (daily/weekly/monthly) are **coupled**
   — setting one without the other is rejected. Budgets are assignable policy objects
   (per workspace/member/api-key), not ad-hoc caps.
2. `include_byok_in_budgets` — BYOK spend counts toward budgets even when providers bill
   the customer directly. Budget policies need a BYOK accounting dimension.
3. Default-policy exclusivity: one default per policy type per workspace; setting a
   second unsets the first. Server-enforced invariant.
4. Paired assignments: member and api-key assignment lists are sent **both-or-neither**
   (they had to build Terraform plan-modifiers to work around merge-drift). SabiRoute
   policy assignment should be total-state (send both sides), not PATCH-merge.

Invariants 3–4 are implementable in the self-host policy engine with **no cloud
dependency** — candidate scope for the phase-50/51 design, gated by the wave contract.

### 5.3 API error taxonomy → PL-8 (phase 55) acceptance criteria

Every generated operation returns a union of **status-specific typed errors**
(TooManyRequests/Unauthorized/etc., each with structured error data) plus transport
errors (connection/timeout/abort), and retries live in a dedicated package with a
retryable classification. Make this a PL-8 acceptance criterion: typed per-class errors
(rate-limit, auth, policy denial, budget exhausted) + retry/backoff package, so clients
can react programmatically.

### 5.4 OAuth flow implementation notes (phase 50)

Beyond row 3: their client (a) guards callback hijacking — only consumes `?code=` when a
PKCE verifier is pending in session storage, (b) syncs auth state across tabs, (c) keeps
the code→key exchange server-side. Their user-info endpoint is marked experimental —
their OAuth surface is young; a scoped-key-with-policy-attachment version (expiry,
rotation) is an open differentiator for SabiRoute Cloud.

### 5.5 Correction: response caching is not a gap

§1 (Portkey) and the companion doc initially flagged response caching as a gap. It is
not: **TBR-12 response caching shipped 2026-12-07** (`src/sabiroute/cache/response_cache.py`,
keyed on tenant/project/deployment/model/normalised body, at the API layer — off the
engine boundary per gateway.py). TBR-16 (media caching) is Proposed pending owner
signature. Nothing to adopt; confirmation only.

### 5.6 Presets settled

Row 9 disposition finalized: presets/templates fold into **PL-2 (phase 55 route packs)**
as a backlog candidate. No new phase, no PHASE_MAP change (21–48 remain unsigned and
owner-run). Owner acceptance still gates any build.