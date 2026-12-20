# D2 — Two-Product Business Strategy: SabiRoute Self-Host and SabiRoute Cloud

**Date:** 2026-12-06 · **Author:** Chief Business Strategy Advisor · **Status:** Draft for owner review
**Predecessors:** D1 (assessment), D3 (competitive), D4 (technology), ADR-002 (language/engine boundary)
**Owner inputs on record (2026-12-05):** target = teams needing self-hosted control, with African and global
developers as beachhead; pay for routing/governance, convenience free; one standard currency converted at
checkout with local rails later; adoption first, revenue via managed hosting later.

---

## 1. The decision this document makes

**One product family, two delivery modes, one engine.** SabiRoute is a routing and governance control plane.
Self-Host is that plane running inside the customer's perimeter. Cloud is the same plane run by us. There is no
second codebase and no second router. **Owner decision 2026-12-06 supersedes the BYOK-only wording below:** the
upstream is selectable per deployment — customer's own provider key, one aggregator key, or SabiRoute-purchased
credits passed through at **cost, with no token markup**. We sell governance, not tokens. See §10.

Everything below follows from that. If you reject it, the rest of this document is void — say so plainly rather
than editing around it.

---

## 2. The open-core line (the decision D-09 deferred)

This is the single most consequential thing in this deliverable, because it is hard to unmake once contributors
arrive. MIT stays the licence. The paid line is *operation*, never *capability*.

| Stays MIT forever | Paid (Cloud / Enterprise) | Why the line sits here |
|---|---|---|
| Router, scoring, deterministic-v1 | Hosted control plane (we run it) | Capability must be free to earn trust; operation is what costs money |
| Policy engine, capability eligibility, health filtering | Fleet policy: many projects, many keys, one console | Per-customer operational burden, not IP |
| Auth, API keys, budgets, rate limits | SSO / SAML / SCIM | Enterprise procurement requirement, expensive to maintain |
| Telemetry, route-decision records, cost provenance | Audit export, retention controls, compliance artefacts | Data lifecycle we would have to operate |
| Provider adapters, LiteLLM integration | Managed provider credentials (optional, later) | Only if we accept resale risk deliberately |
| Dashboard, CLI, docs, Docker image | Support tiers, SLA, onboarding assistance | Human labour, not software |
| Free Pool catalogue and discovery | Nothing | It is a trust asset; monetising it destroys its purpose |

**Three rules that make this defensible:**

1. **No feature may be paid that a self-host user could run themselves with effort.** The moment the paid tier
   removes a capability rather than an operational burden, the community reads it as a trap and forks or leaves.
2. **The router is never gated.** Your differentiator is explainable routing. Gating it converts your best asset
   into your biggest objection.
3. **Anything we would have to operate is fair game; anything we merely wrote is not.** Operation is the honest
   reason people pay for managed software.

**Risk accepted:** this line gives up near-term revenue. You are trading margin for trust, which is correct at
zero users and wrong at scale. Revisit when Cloud has paying customers, not before.

---

## 3. Product A — SabiRoute Self-Host

| Question | Answer |
|---|---|
| Goal | Become the default self-hosted AI gateway for teams that must keep control of their traffic |
| Licence | MIT, unchanged |
| Success metric | Weekly active self-host instances completing real requests — **not stars, not forks** |
| Secondary metric | Time-from-arrival to first successful request, target under 5 minutes |
| Monetisation | None directly. It is the acquisition channel and the credibility asset |
| Governance | Single-maintainer now; move to a documented contributor model only when a second regular contributor exists |
| Release cadence | Tagged releases with a changelog; every release notes what is live-verified versus implemented |
| Community growth loop | Honest documentation → self-host success → issue filed → fix → reputation. No bounty programmes yet |
| What must NOT happen | Feature racing OmniRoute; adding memory/MCP breadth to match a larger project |

**The one thing to build first:** a quickstart that works with no Postgres, no Redis, no Docker, and issues a key
automatically. That is the slice already specified for your coding agent. Everything else about adoption waits on it.

---

## 4. Product B — SabiRoute Cloud

### 4.1 Shape

**BYOK-first managed control plane.** The customer keeps their provider accounts and pays their providers directly.
SabiRoute runs the plane: routing, policy, telemetry, budgets, audit. This is the decision that removes your FX
exposure, your upstream ToS exposure, and your margin problem simultaneously.

| Element | Decision | Reason |
|---|---|---|
| Inference | **Selectable per deployment** — customer key, aggregator key, or SabiRoute-purchased credits at cost | See §9 (owner decision 2026-12-06); supersedes BYOK-only |
| Platform-purchased credits | Gated to Phase 20 + fresh owner approval | Distinct risk profile; never launched by assumption |
| Control plane | Hosted, multi-project, one console | This is what people pay for |
| Data | Plane data ours; prompt content opt-in only | Mirrors the trust posture that wins the self-host buyer |
| Deployment region | Start where your payment rails and latency both work; do not promise global | Region promises are operational commitments |

### 4.2 Pricing

| Tier | Price shape | Includes | Target |
|---|---|---|---|
| Free | $0 | Self-host, unlimited, MIT | Everyone |
| Starter — **$5/month** | $5 flat | One project, multiple governed keys, small prepaid token credit at cost, never-expiring top-ups | Solo dev on a minimal budget |
| Team | Flat monthly + per-seat | Multiple projects, fleet policy, audit export, SSO add-on | Engineering team |
| Enterprise | Contract | SLA, private endpoint, compliance pack, dedicated support | Regulated buyer |

**Rules:** price the plane, never the tokens. Do not charge a percentage of inference as profit — that puts you
under OpenRouter's price umbrella. Tokens may be purchased by SabiRoute and passed through at **exact cost**
(§9); processor fees are passed through separately and disclosed. Do not offer expiring credits; BrewKeg's
"never expires" is a genuine advantage and cheap to match.

### 4.3 Currency and rails

| Decision | Detail |
|---|---|
| List price | USD, one table |
| Global cards | Merchant of record (Paddle or Lemon Squeezy class) — they carry VAT/sales-tax liability and payout complexity |
| Nigeria | Paystack, converting at checkout |
| Purchasing-power tiers | At most two at launch. More tiers means arbitrage, VPN signups, and support load you cannot staff |
| Never discount | Inference. Discount the control plane |

### 4.4 Unit economics — what you can and cannot claim

You cannot state gross margin today. What you *can* state, and should:

- Cloud COGS is dominated by compute, storage for telemetry, and support — **not** inference, because inference is
  the customer's. That is a structurally better cost profile than a reseller's.
- The variable cost per customer is roughly flat until telemetry volume forces storage decisions.
- The fixed cost is your time. Until there are paying customers, Cloud costs more than it earns, and pretending
  otherwise is how founders lose a year.

**Do not publish a margin figure.** Publish the cost structure instead; it is more credible and it is true.

---

## 5. How the two products feed each other

```
Open-source gateway  →  trust and evidence  →  self-host adoption
        ↑                                              │
        │                                    "we don't want to run this"
        └──────────────  Cloud converts  ←────────────┘
                          (same plane, hosted)
```

The conversion trigger is operational pain, not features: upgrade fatigue, on-call burden, "who watches the
gateway". Market to that moment, not to the feature list.

**Anti-pattern to avoid:** building Cloud features that self-host users cannot use. Every Cloud capability must be
something a self-host user would recognise and, ideally, run themselves.

---

## 6. Sequencing — what comes before what

| Order | Action | Gate |
|---|---|---|
| 1 | Quickstart slice (no external services) | Done via your coding agent |
| 2 | Load-test run → triggers A/C/D measured | Harness built; run pending |
| 3 | Phase 05 live failure injection | Depends on 2 |
| 4 | Hosted CI run verified | Cheap, high credibility value |
| 5 | Documentation site + one tagged release | Prerequisite for any SEO/AEO work |
| 6 | **D6/D7 org blueprint approved** | Only after 1–5 show whether anyone cares |
| 7 | Cloud MVP behind a flag, invite-only | After ~10 self-host users exist |
| 8 | Payment rails (merchant of record + Paystack) | Only when there is something to buy |

**Rule 6 is deliberate.** Designing a marketing organisation before you know whether strangers install the product
is the expensive mistake this brief invites. Build the friction removal, count the strangers, then build the org.

---

## 7. What this strategy explicitly rejects

| Rejected | Why |
|---|---|
| Token resale **for profit** / naira arbitrage | Marginless, policy-dependent, off-strategy. Pass-through at cost (§9) is allowed; a markup is not |
| Percentage-of-inference pricing | Puts you under a competitor's fee structure |
| Gating the router | Destroys the differentiator |
| Feature racing OmniRoute | You will lose; breadth is not your moat |
| Expiring credits | Matches nobody's interest and loses a real advantage |
| Building Cloud before ~10 self-host users | Converts an unvalidated product into an unfunded service |
| ML routing before the Phase 13 gate | Data does not exist; invented labels are worse than none |

---

## 8. Decisions I need from you

1. **Accept the open-core line in §2?** This is the irreversible one. Once contributors see it, changing it costs
   trust you will not recover.
2. **Accept BYOK-first for Cloud (§4.1)?** It caps upside against a reseller but removes your largest risks.
3. **Accept rule 6 — org blueprint after evidence, not before?** This delays D6–D10, which you asked for. I am
   recommending the delay anyway, and I want it recorded as your choice rather than my assumption.
4. **Approve the sequencing in §6**, or tell me which item you disagree with.

---

## 9. Owner decision 2026-12-06 — managed upstream and the $5 plan (supersedes §4.1/§4.2 where they conflict)

**OLD:** Cloud was BYOK-only; the customer had to hold accounts with every provider.

**PROBLEM:** A developer with no provider accounts cannot start. That is exactly why the owner uses BrewKeg: one
plan, keys for Claude Code, Codex, GLM and others, no separate accounts. BYOK-only would have disqualified most
new users and made the governance product invisible.

**NEW:** SabiRoute Cloud issues **many governed keys** from one account — one per project, harness or agent — with
budgets, rate limits and rotation. Those keys all point at one SabiRoute base URL. What happens behind them is a
per-deployment choice:

| Mode | Who holds the upstream credential | Who pays the provider |
|---|---|---|
| (a) Direct BYOK | Customer | Customer, directly |
| (b) Aggregator | Customer, or SabiRoute if purchased | Whoever holds the aggregator account |
| (c) Managed credits (gated to Phase 20 + fresh owner approval) | SabiRoute | SabiRoute, passed through at cost |

**WHY IT FITS:** the $5 user gets the comfort BrewKeg sells — sign up, generate keys, paste one base URL — without
SabiRoute entering a price war. The gateway earns its money from the plane; tokens are metered at exact upstream
cost with **no markup**. We do not compete with OpenRouter's 5.5% fee or BrewKeg's FX spread.

**The $5 plan, concretely:**

| Component | Rule |
|---|---|
| Subscription | $5/month — control plane, multiple keys, budgets, rate limits, telemetry, one project |
| Token allowance | A small prepaid credit at exact upstream cost. No unlimited frontier tokens at $5 — that would lose money on every user |
| Top-up | Prepaid, at cost, **never expires** (matching BrewKeg's best mechanic) |
| Processor fees | Passed through at actual cost, disclosed. Never hidden in the token price |
| Hard caps | Budgets and rate limits are enforced before routing — this is Phase 10 work, already implemented |

If a $5 plan averaged expensive frontier requests, the cost of tokens would exceed the subscription immediately;
that is why the cap is a product feature, not an accounting detail.

**Aggregator choice:** OpenRouter is **not mandatory**. Any upstream with a broad catalogue, stable API, published
prices, a clear prompt-retention policy and terms permitting aggregation can be a deployment. Candidates include
OpenRouter, Requesty, Portkey-class routes, or direct providers behind a merchant-of-record partner. Never one
vendor as a hard dependency — the engine contract exists precisely so upstreams are swappable.

**Accepted by owner 2026-12-06.** The architectural gate (OLD → PROBLEM → NEW → WHY) was presented and approved.

## 10. What remains unproven

No pricing validated with a buyer. No customer interview. No Cloud instance. No payment rail tested. No evidence
that a self-host user would ever convert. Every number in §4.2 is a proposal, not a measurement.

**Next deliverable: D6 — organisational blueprint** (deferred by recommendation in §8.3, unless you overrule it).
