# D3 — Competitive Assessment: OpenRouter vs BrewKeg, and What SabiRoute Should Actually Copy

**Date:** 2026-12-05 · **Author:** Chief Business Strategy Advisor · **Status:** Draft for owner review
**Evidence base:** `docs/planning/reference/02_competitor_matrix.md` (retrieved 2026-11-22, cited sources) plus
fresh vendor-page and press retrieval on 2026-12-05. Facts are tagged; anything untagged is inference and must
not be repeated as fact.

> Direct fetch of `openrouter.ai`, `brewkeg.dev` and `docs.litellm.ai` is blocked in this session's egress
> allowlist. All facts below come from the dated matrix, search-result snippets of the vendors' own pages, or
> secondary press. Where a claim matters commercially, it is re-verifiable by opening the page yourself.

---

## 0. The short version

OpenRouter sells **liquidity**. BrewKeg sells **money access**. Neither sells **governance**, which is the only
thing SabiRoute is actually better at. Copying either one's business model destroys SabiRoute's margin; copying
OpenRouter's *product experience* costs nothing and buys a great deal.

**Recommendation: hybrid, split by area — OpenRouter's product design, BrewKeg's payment-rail pragmatism,
neither one's monetisation, and a positioning neither can occupy.**

**Owner update 2026-12-06:** the "neither one's monetisation" line is refined, not reversed. The owner accepted a
managed-upstream option in `D02 §9`: SabiRoute may purchase upstream credits and pass them through at **exact
cost** so a user with no provider accounts can start on a $5 plan. There is still **no token markup** — the money
is made on governance, not resale. This was previously listed as a rejected strategy; the rejection now applies
only to resale *for profit*.

---

## 1. OpenRouter — what it actually is

| Dimension | Finding | Tag |
|---|---|---|
| Core product | Hosted marketplace: one OpenAI-compatible endpoint across many providers, priced at provider list price with **0% token markup** | Verified (vendor pricing page) |
| Revenue | Fee **on credit purchases**: 5.5% Standard, 8% Business, $0.80 minimum; Enterprise is contract-based with prepaid credits and annual commitments | Verified |
| BYOK | Customer keys encrypted; **$25,000/month of BYOK list-price usage free**, then 5% | Verified |
| Free tier | Free models at 20 req/min and 50/day, rising to 1,000/day after $10 of credits ever purchased | Verified |
| Structure | Workspaces: 5 (Free/Standard), 1,000 (Business), custom (Enterprise); SSO/SAML, SCIM, managed policy, private endpoint add-on, contractual SLA, dedicated support at Enterprise | Verified |
| Routing | Provider selection on price, throughput, TTFT, rate-limit behaviour, reliability; user-set provider order, price caps, data-policy filters, ZDR routing, ordered model fallbacks | Verified |
| Self-host | **No self-host option found** in the pages inspected. Absence not proven — do not claim it as fact | Unknown |
| Distribution/scale | Founded 2023 (Alex Atallah, OpenSea co-founder); reported ~29.2T tokens/week platform volume (Aug 2026); Chinese labs ~46.4% of volume; "Stripe acquiring OpenRouter for $10B" circulates on LinkedIn | Secondary / **unverified — do not cite in any public material** |

**The honest read.** OpenRouter's moat is not technology. It is catalogue breadth, price neutrality, developer
habit, and now distribution leverage. A 5.5% take on credit purchases against 0% markup means their revenue is
a **payments float business wearing an infrastructure costume**. Their margins come from the gap between when
credits are bought and when tokens are burned, minus provider settlement.

**What that means for you:** you cannot beat OpenRouter on price for model access. Not at launch, not ever, at
your scale. Every "we'll be cheaper than OpenRouter" slide is a slide about losing money per request. Do not
build one.

**Their real weaknesses, in order of commercial value to you:**

1. **Trust concentrated in the middle.** In November 2026, third-party sellers were caught listing low-price
   endpoints, enabling request logging, and harvesting what flowed through; OpenRouter dropped three providers
   and later pulled 125 endpoints from zero-retention status. *(Secondary press retrieval 2026-12-05 — verify
   before quoting.)* A marketplace's structural weakness is that its sellers are its supply *and* its risk.
2. **No self-host, no data residency you control, no way to prove a routing decision internally.** For a bank,
   a hospital, or an EU team with a procurement questionnaire, "we send your prompts to a marketplace" is a
   dead end.
3. **Opaque per-request governance.** Budgets and key controls exist; *why this request went to that endpoint,
   and can you show me the evidence* is a different question, and it is not their product.
4. **Fee friction at the small end.** 5.5% on top-ups with an $0.80 floor is invisible to a funded startup and
   painful to a developer in Lagos topping up $10.

**What to copy without shame:** the catalogue-first homepage, the model page that answers "what does this cost,
who serves it, how fast, is it up", the request-level activity log, the spend dashboard, the provider-order
controls, the honesty about limits. This is *product craft*, and it is free.

---

## 2. BrewKeg — what it actually is

| Dimension | Finding | Tag |
|---|---|---|
| Positioning | "Inference gateway. Keep the coding harness you already use — we route and bill per token." One command to connect | Verified (own site) |
| Market | Nigerian / naira-denominated. Third-party reseller of frontier models (Claude, GPT, Gemini family) | Verified (own site + press) |
| Pricing | Four subscription tiers plus PAYGo, all **the same per-token rate** regardless of tier; headline "₦233 per million tokens"; top-up from ₦5,000; tiers reported at ₦5,000 / ₦15,000 / ₦45,000; credit **never expires** | Verified (own pages); tier naira figures from their own X posts |
| Interfaces | Anthropic-compatible API, OpenAI-compatible API, Claude Code / Codex CLI / OpenCode setup | Verified |
| Product experience | Deliberately minimal: pay in naira, paste one command, code. No catalogue theatre | Verified |
| Teams, RBAC, SSO, self-host, SLA | **Not published** in pages inspected | Unknown |
| Unit economics | Inference bought in USD, sold in naira; margin = FX spread + convenience premium + volume discount passthrough | **Inference — headline ₦/M-token figure cannot be a literal per-model rate for frontier models and should be read as a blended marketing number** |

**The honest read.** BrewKeg is not a gateway company. It is a **payments company with a base-URL**. Its product
solves the one problem that stops most Nigerian developers from using frontier models at all: a card that a US
provider will accept. That is a real, unglamorous, profitable wedge, and it explains why they lead with "credit
never expires" rather than with routing intelligence.

**Why their model is wrong for SabiRoute even though their wedge is right:**

- **It is pure resale.** No routing IP, no governance, no self-host, no switching costs beyond a balance. Their
  defensibility is regulatory/relationship-based: upstream account standing and local payment rails.
- **Their margin is someone else's policy decision.** One provider tightening regional access, one ToS
  enforcement action on resold accounts, one FX move — and the business reprices overnight. You do not want
  SabiRoute's first revenue line to have that risk profile.
- **The "same price every tier" story is a race to the bottom for anyone who copies it.** It wins customers by
  removing the subscription anxiety; it gives you nothing to upsell into.

**What to copy:** the *friction removal*, brutally. One command. Naira-native top-up. Credit that does not
expire. A "start here" page in plain English. A pricing page a non-accountant can read in 40 seconds. SabiRoute's
current onboarding is a Docker file and a `.env.example` — that is a 40-minute decision for a stranger, and no
amount of architecture quality survives it.

**What not to copy:** the entire revenue model, and the inference that African developers only want cheap tokens.
They want *access*. You can sell access to governance, not access to tokens.

---

## 3. The competitor you are not watching: the self-host market

Your plane is crowded and the matrix already says so. Ranked by threat to SabiRoute Self-Host:

| Competitor | Why it threatens you | Tag |
|---|---|---|
| **LiteLLM proxy** | You are built *on* it. It already ships virtual keys, budgets, routing, caching, callbacks, MCP access control, and an enterprise tier. A developer choosing "gateway" will find it first, and "we wrap LiteLLM" is not an answer to "why not just use LiteLLM" | Verified (matrix) |
| **OmniRoute** (MIT, `cheaper-inference/OmniRoute`) | Self-host **and** cloud, 375 providers / 1,400+ models claimed, memory, semantic cache, MCP/A2A, 35 integrations. Broader feature surface than your inspected commit | Vendor-described |
| **Portkey** | Routing, fallback, semantic cache, MCP, self-host, enterprise plans | Verified (matrix) |
| **Cloudflare AI Gateway** | Free-ish, already inside the stack, logging/caching/rate-limits | Verified (matrix) |
| **Helicone / Kong / Azure AI Gateway** | Observability-native or platform-native entry points | Verified (matrix) |

**Consequence for strategy:** SabiRoute cannot win on breadth, and its README already concedes this honestly.
It can only win on **a narrower promise kept with evidence**: routing decisions you can explain, policies you
can enforce on the request path, and reliability you have actually injected failures into. That is a
*procurement-grade* promise, and it is the only one the market leaders are structurally unable to make because
they are not deployed inside the customer's trust boundary.

---

## 4. Where SabiRoute genuinely can win

Ranked by defensibility, not by enthusiasm:

| # | Opening | Why they cannot take it | Evidence needed before claiming it |
|---|---|---|---|
| 1 | **Explainable routing with a decision record** — every request shows candidate set, why each was excluded, why the winner won | Marketplaces optimise for price/throughput, not auditability; their customers don't ask | A real route-decision artefact from a real request |
| 2 | **Governance inside your own perimeter** — keys, budgets, rate limits, capability policy enforced where the data already lives | Requires self-host, which OpenRouter doesn't offer and BrewKeg doesn't want | Phase 10/17 live rejection evidence |
| 3 | **Health-aware fallback you have probed** — cooldown, half-open recovery, failure injection results published | Nobody publishes failure-injection evidence; it is unglamorous and hard | Phase 05 live failure-injection run (currently the largest gap) |
| 4 | **Dual-rail billing for a non-US developer base** — USD list price, local rails, no expiring credit | OpenRouter won't build Paystack; BrewKeg can't build governance | First 20 paid accounts, one currency reconciled |
| 5 | **Honest cost provenance** — "this request cost X because this price table at this time" | Everyone else guesses or hides | Cost fields populated from a real run |

**The uncomfortable finding:** four of those five openings are *implementation-discipline* advantages, not
category advantages. They are real, but they are only visible to a buyer who is already evaluating. Which means
your go-to-market problem is not "how do we differentiate", it is "how does anyone find out".

---

## 5. Recommendation, split by area

You asked me not to pick OpenRouter because you like its interface. I am not. I am picking it for exactly one
of five areas, and rejecting its business model outright.

| Area | Recommendation | Reason |
|---|---|---|
| **Product design / UX** | **Follow OpenRouter closely.** Catalogue as homepage, model pages with cost/health/capability, request-level activity, spend controls, limits stated plainly | This is craft, it is copyable ethically, and it is where your current repo is weakest relative to your code quality |
| **Business model** | **Neither.** BYOK-first governance platform: customer keeps their provider keys and their provider spend; SabiRoute charges for the control plane | Both competitors monetise token flow. That forces them into resale margin and trust concentration. You monetise the *decision layer* — the one thing your architecture already separates |
| **Technical architecture** | **Neither, and unchanged.** Own the control plane, let LiteLLM execute, stay Python | See D4. Your §1 boundary *is* the commercial differentiator; do not dissolve it to chase a marketplace |
| **Market positioning** | **Neither.** Not "model access" (OpenRouter), not "cheap tokens in naira" (BrewKeg). Position as **the routing and governance layer you can prove** | The two incumbents' positioning is a commodity claim. Yours is a trust claim, and trust claims are defensible at small scale |
| **Monetisation** | **Hybrid of flat + seats + enterprise, with a usage meter only for governance volume.** No % of inference; no expiring credits | Flat pricing is legible to a team buyer. Percentage-of-tokens makes you a reseller by accident and puts you under OpenRouter's price umbrella |

### On your pricing-currency answer

Your instruction was: one standard currency, converted, plus tiers that stay affordable regardless of region.
That is directionally right and operationally dangerous. Concretely:

- **One list price, USD-denominated.** Do not run a naira price list and a dollar price list; you will spend
  your first year reconciling them.
- **Convert at checkout through a merchant of record** (Paddle/Lemon Squeezy class) for global cards, and
  **Paystack for NGN** — you get local rails, they carry VAT/sales-tax liability, you get one payout currency.
  This is the single highest-leverage operational decision on this list.
- **At most two purchasing-power tiers at launch** (e.g. standard, and an emerging-market tier at roughly
  40–60%). More tiers means VPN arbitrage, account resale, and support load you cannot staff. BrewKeg's whole
  business is proof that regional price gaps get arbitraged — including by your own customers.
- **Never discount the *inference*.** Discount the *control plane*. If you discount tokens you are back in the
  resale business, and your competitor is a company with a 5.5% take and zero markup.

---

## 6. What would change my mind

State these falsifiers so this recommendation can be killed by evidence rather than by taste:

1. **If self-host adoption stalls at near-zero after 6 weeks of real launch effort**, the "governance buyer"
   does not exist at your reachable scale, and the BrewKeg wedge (local payments, prosumer coding) becomes the
   rational first business. I would then recommend a reseller phase explicitly as a *funding mechanism*, walled
   off from the product's identity.
2. **If OpenRouter ships a self-hostable control plane**, your differentiation collapses to implementation
   quality and you should narrow to a single vertical (regulated/self-hosted enterprise) rather than stay horizontal.
3. **If LiteLLM ships route-decision explainability and a policy record**, your self-host story loses its
   keel. Watch their release notes monthly. This is the highest-probability threat on the board.
4. **If a Nigerian provider-side access crackdown hits resellers**, BrewKeg's model is impaired — which is
   *supporting* evidence for this recommendation, not against it.

---

## 7. Immediate consequences (no code, no spend)

1. **Fix onboarding before fixing anything else.** A stranger must reach a working request in under 5 minutes
   with one command. This is BrewKeg's entire advantage and it is worth more than your scoring engine today.
2. **Decide the open-core line now, before the first outside contributor.** My recommendation for D2: MIT stays
   the licence; the paid line is *hosted control plane, fleet policy, SSO/SCIM, audit export, support/SLA* — never
   the router, never the policy engine.
3. **Do not launch Cloud as a token reseller.** Launch Cloud as "bring your keys, we run the control plane".
   It removes your FX exposure, your upstream ToS exposure, and your margin problem in one move.
4. **Stop describing SabiRoute as a LiteLLM wrapper in public.** The README already does this well; hold that line
   everywhere.
5. **Instrument the one number that matters for the next 90 days:** time-from-arrival to first successful
   request. Not stars, not signups.

---

## 8. What this deliverable does not yet prove

- No primary-source re-verification of OpenRouter/BrewKeg pages today (egress blocked).
- No pricing or unit-economics model — that is D2, and it needs D4's infrastructure assumptions first.
- No evidence that any of the four openings above are actually wanted by a buyer. That is customer research,
  and it is the cheapest thing on this list that you have not done.

**Next deliverable: D4 — production technology decision.**
