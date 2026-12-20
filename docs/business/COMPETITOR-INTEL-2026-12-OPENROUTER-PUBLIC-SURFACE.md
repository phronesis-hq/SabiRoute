# Competitor Intel: OpenRouter Public Surface & Gateway Repos (2026-12-08)

Source material: official OpenRouterTeam public repos (typescript-sdk, python-sdk, go-sdk,
ai-sdk-provider, terraform-provider-openrouter, sign-in-with-openrouter), Portkey gateway
(gateway-main), Kong (trimmed zip), plus the OpenRouter/LiteLLM architecture summary.
The server itself remains closed-source; everything below is reverse-engineered from the
public client surface, which Speakeasy generates directly from OpenRouter's API spec —
so the SDKs are, functionally, a published map of their control plane.

Purpose: input to Phases 50–55 and the routing-policy vocabulary. Nothing here is
authorized to build; this is analysis only (D13 specs remain Proposed).

> **Status 2026-12-08:** absorbed into the canonical recon record — see
> `D14-openrouter-recon-and-gateway-intel.md` §5 (supplement) and the D13 phase-register
> notes on phases 50/51/55. Two corrections applied below: response caching is **not a
> gap** (TBR-12 shipped 2026-12-07; TBR-16 media-cache slice Proposed), and presets are
> settled as a PL-2 (phase 55) backlog candidate, not a new phase.

---

## 1. What the SDKs reveal about OpenRouter's actual control plane

The TypeScript SDK ships **191 operations**. Grouped, they are the full API catalog of
their cloud, i.e. what a competitor actually sells:

| Surface | Operations seen | SabiRoute read-across |
|---|---|---|
| chat/completions/embeddings/responses/batch | core gateway + presets (`createpresetschatcompletions`) | SabiRoute has the core; **presets (saved request templates) is a gap** worth noting for route packs (PL-2) |
| apiKeys, workspaces, members | org → workspace → member hierarchy, bulk add/assign | Phase 50 account plane should mirror this hierarchy, not invent a flat one |
| byok (create/list/get/update/delete) | full BYOK credential CRUD | Phase 51 credential store — see §3 |
| guardrail policies (budget, model_availability, moderation, sci_group) | 10+ TF resources | Budgets/policies as **first-class assignable objects**, see §2 |
| vault (vaultsecret, vaultroutingtable, vaulteffectivesecret) | encrypted secret store + a **routing table** that references secrets | They route server-side with per-customer secrets; validates SabiRoute's control-plane-owns-routing stance |
| analytics, benchmarks, datasets, classifications | queryable telemetry product, app rankings, model benchmarks | Telemetry as a *product surface* (Phase 14/15 relevance), not just ops logs |
| endpoints (private endpoints, ZDR endpoints) | dedicated enterprise ingress | Later-phase concern; note only |
| observability destinations (create/update) | user-configured export sinks | Aligns with PL-3 observability plugin idea |

**Key structural finding:** OpenRouter's tenancy model is org → workspace → api-key →
guardrail policy, with BYOK credentials and budgets attached at workspace level. SabiRoute
Cloud (Phase 50/51) should adopt this hierarchy shape rather than a flatter model; it is
the shape their entire public API is organized around, which means it is the shape
customers' tooling (Terraform, SDKs) already speaks.

## 2. Routing parameters — the vocabulary is declarative, not learned

From `providerpreferences.ts` in the TS SDK, the request-level routing object is:

```
provider: {
  allow_fallbacks, order[], only[], ignore[],
  sort (price | throughput | latency | ...),
  max_price { prompt, completion, image, audio, request },   // per-modality caps
  quantizations[], require_parameters,
  preferred_max_latency, preferred_min_throughput,
  data_collection, enforce_distillable_text, tee, zdr
}
```

Read-across for SabiRoute routing policy (Phases 35–38 territory, and the request schema):

| Parameter | Why it matters |
|---|---|
| `order / only / ignore` | Explicit provider preference — SabiRoute's routing policy should accept the same allow/deny/order primitives so configs are portable from OpenRouter |
| `sort` | Ranking dimension (price/throughput/latency) — matches SabiRoute's health/pricing-aware routing intent; worth exposing as a first-class knob |
| `max_price` per modality | Price gating *per request*, not per account — a policy primitive SabiRoute's budget work (Phase 51) can reuse at request level |
| `data_collection` | Privacy gate on provider choice — directly relevant to the African/privacy-sensitive beachhead positioning |
| `quantizations`, `require_parameters` | Deployment-shape filters; cheap to support, differentiating for self-hosters with local models |

Conclusion: OpenRouter's "smart" routing is a **declarative preference object evaluated
server-side**, not opaque ML. SabiRoute can match this surface fully without any Phase 13
dependency, and should, because it is the vocabulary competitor tooling already emits.

## 3. BYOK — exact API semantics worth copying

From SDK docstrings and the Terraform schemas:

1. **Raw keys are write-only.** BYOK raw keys are encrypted at rest and *never returned
   after creation*. Policy references use `allowed_api_key_hashes` — hash references,
   never raw keys, in policies or responses.
2. **Scope hierarchy on credentials.** Org management keys create workspace-scoped
   credentials; workspace-scoped keys can only touch their own workspace. Enforcement is
   in the credential layer, not just the UI.
3. **`include_byok_in_budgets`** — even when the provider bills the user directly,
   OpenRouter still *counts* BYOK spend against workspace budget limits. Budget policies
   carry `limit_usd` + `reset_interval` (daily/weekly/monthly), and setting a value
   without the other is rejected 400 (coupled-field validation).
4. **One default per policy type per workspace.** `is_workspace_default` is exclusive —
   setting it on a second policy unsets the first. A good invariant for SabiRoute's
   policy engine: defaults are singular and enforced server-side.
5. **Assignments are paired.** Budget policy assignments (members + api_key_hashes) must
   be sent both-or-neither; the provider synthesizes the missing list from state. Lesson:
   keep policy assignment semantics total (send both sides) rather than PATCH-merge, to
   avoid the drift bugs they had to build plan-modifiers around.

SabiRoute mapping: Phase 51 credential store should implement (1)–(3) verbatim as design
rules; the self-host control plane can implement (4)–(5) now as policy-engine invariants
(no cloud dependency).

## 4. OAuth / sign-in-with-openrouter — the Cloud plan's connection flow

The repo is a minimal, readable PKCE reference implementation:

- Client generates a 32-byte verifier → S256 challenge → redirect to consent screen.
- Callback handler **guards against hijacking**: it only consumes `?code=` when a
  `code_verifier` is pending in sessionStorage.
- Code-for-key exchange happens **server-side** (`POST /api/v1/auth/keys`) and returns an
  API key — the app never sees the user's password.
- Auth state syncs across browser tabs via storage events.

For **SabiRoute Cloud (Phase 50)** this is the template for two features:

1. **Sign in with SabiRoute**: third-party apps let users connect their SabiRoute account
   and receive a scoped gateway key via PKCE. Their flow shows the exchange endpoint can
   be as small as code+verifier → scoped key.
2. **BYOK onboarding UX**: the pattern "connect account → app receives key, never secret"
   is exactly how a self-hosted SabiRoute control plane can let a team's dashboard mint
   scoped keys without a human pasting credentials around.

Note: their user-email endpoint is explicitly marked experimental/undocumented — a sign
their OAuth surface is young. There is room for SabiRoute's version to be *more* complete
(scoped keys with policy attachments, expiry, rotation) as a differentiator.

## 5. SDK engineering patterns (for Phase 55 / PL-8)

All three SDKs are Speakeasy-generated from one spec — proof that a single typed
contract per endpoint pays off across languages:

- **Typed error per failure class**: every operation returns a union including
  status-specific error models (`TooManyRequestsResponseErrorData`,
  `UnauthorizedResponseErrorData`, …) plus transport errors (connection, timeout, abort).
  Clients can react programmatically to *which* failure happened. SabiRoute's API errors
  should carry machine-readable error-data types per class (rate-limit, auth, policy
  denial, budget exhausted) rather than one error shape.
- **Retry/backoff as a package**, with retryable classification (net errors, 5xx, 429)
  separated from request encoding. The Go SDK keeps it in a dedicated `retry` package.
- **Sync + async parity** in the Python SDK (every method has an `_async` twin with its
  own pagination closure), hooks system, and a `components/` package of one-type-per-model
  Pydantic classes. Phase 55's TS client should mirror: typed operations module,
  fp-style `Result` returns, per-status error unions.
- **Terraform provider as a product surface**: OpenRouter ships IaC for keys, BYOK,
  workspaces, and guardrails. For SabiRoute's self-hosted beachhead, a declarative
  config-as-code story (they already ship YAML configs; a `sabiroute apply`-style CLI or
  a TF provider later) is a real differentiator — self-hosters manage AI access in git.

## 6. Portkey gateway (open-source TS gateway) — contrast

Portkey is the closest open-source peer to OpenRouter's *gateway* layer (not its cloud):

- Layout: per-endpoint handlers → middleware chain (`adminAuth`, `cache`, `hooks`,
  `log`, `requestValidator`) → provider registry. The **middleware chain is the plugin
  seam** — same idea as SabiRoute's plugin register (PL-3/PL-4), and a cleaner naming
  precedent ("hooks" middleware).
- **Cache middleware exists in the hot path** — confirmed pattern, and already covered:
  SabiRoute's TBR-12 response caching (`src/sabiroute/cache/response_cache.py`, shipped
  2026-12-07, keyed on tenant/project/deployment/model/normalised body at the API layer,
  off the engine boundary). Not a gap; TBR-16 proposes the media-cache extension.
- Single `retryHandler` for fallback — simpler than SabiRoute's decision-engine approach;
  confirms SabiRoute's decisions/audit trail is *more* capable here, which is the pitch
  ("routing you can audit").
- Kong (zip is trimmed, ~5.5 MB — not the full repo): pattern-level takeaway only — Kong
  sells the gateway as a *policy enforcement point* for enterprises (rate limit, prompt
  guard, semantic router as plugins). Validates the governance-pay positioning: SabiRoute
  charging for routing/governance matches where the market already pays (Kong's pricing).

## 7. LiteLLM zip — not needed

No re-zip required. LiteLLM is already a live dependency in the repo (uv-managed,
engine behind `gateway.py`); its source is available via the installed package or a
clone whenever a diff is needed. The uploaded set covered everything the analysis above
depends on.

## 8. Bottom line for SabiRoute

1. **The competitive moat is not routing intelligence** — it's a declarative preference
   vocabulary + auditable decisions + budgets. SabiRoute already exceeds them on audit;
   adopt their request-level vocabulary (§2) for interoperability.
2. **Cloud account shape is settled**: org → workspace → key → policy, BYOK write-only,
   hash-referenced, budget-counted-even-for-BYOK. Copy it (§1, §3) so existing
   OpenRouter-shaped tooling mental models transfer.
3. **OAuth PKCE key-exchange is cheap to implement and unclaimed in the self-hosted
   space** (§4) — a concrete Phase 50 deliverable idea.
4. **Phase 55 client parity target is now concrete**: typed per-status error unions +
   retry package + sync/async parity (§5).
5. Two register items, **settled 2026-12-08**: (a) request presets/templates → folded
   into PL-2 (phase 55 route packs) as a backlog candidate — no new phase, owner
   acceptance still gates it; (b) response caching → **not a gap**: shipped via TBR-12
   (2026-12-07), media-cache extension Proposed as TBR-16.

*Analysis only — no build authorization. Feeds D13/Phase 50–55 discussions when the
owner opens them.*