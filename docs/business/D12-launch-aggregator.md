# D12 — Launch aggregator decision

**Date:** 2026-12-06 · **Decision:** OpenRouter is the launch aggregator for SabiRoute Cloud.
**Status:** Accepted by business advisor; reversible without a product rewrite.

---

## Decision

Use OpenRouter as the single launch aggregator for the Cloud "credits at cost" path, while keeping direct BYOK
providers as an equal, first-class path. Do not build an aggregator abstraction that assumes OpenRouter-specific
fields. `research` continues to list a second deployment (`sabiroute-groq`), and a second aggregator should be
added before any single-aggregator share of traffic becomes material.

## Why

| Criterion | Evidence |
|---|---|
| Shipping cost | `config/config.yaml` already defines `sabiroute-openrouter`; no new adapter or config schema work. |
| Catalogue | One API covers a broad multi-provider catalogue, which is what the Cloud promise needs on day one. |
| Fee shape | Published fee is on credit purchase (5.5% Standard, 8% Business), not a per-request token markup; BYOK is charged at 5% of normal cost beyond a plan-dependent free allowance. Pass-through pricing stays truthful if we buy credits at cost and show the fee as a COGS line, not hide it in a "no markup" claim. |
| Reversibility | LiteLLM already speaks the OpenAI-compatible shape; switching aggregator is a config/deployment change, not an engine change. |
| Risk | OpenRouter is also a competitor at the routing layer. Mitigate by never making SabiRoute's value proposition "we resell OpenRouter"; the differentiators remain the engine, policy interface, ownership and open-core. |

Fee figures are from OpenRouter's own [pricing page](https://openrouter.ai/pricing) and
[BYOK fee update](https://openrouter.ai/blog/announcements/1-million-free-byok-requests-per-month/); verify them
again at contract/purchase time, since the fee schedule has changed before.

## What this does not decide

- Not a reseller agreement: no co-marketing, no exclusivity, no committed spend at launch.
- Not the only upstream: direct BYOK (OpenAI, Gemini, Groq, MiniMax, NVIDIA, Pollinations) stays live.
- Not BrewKeg: competitor terms and network access are not verified, so it is not a launch dependency.
- Not a promise of zero cost: "no token markup" means SabiRoute adds nothing to the dollar amount charged; the
  aggregator's own purchase fee is disclosed as cost.

## Kill criteria

Move the launch aggregator if any of these occur before GA: published fee changes materially against us; the
OpenRouter deployment fails the research-route health check for a sustained period; or terms conflict with
customer BYOK or data-handling requirements. Re-run D03 evidence and record the replacement here.
