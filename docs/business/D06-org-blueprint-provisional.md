# D6 — Organisational Blueprint (PROVISIONAL SKELETON)

**Date:** 2026-12-06 · **Author:** Chief Business Strategy Advisor · **Status:** **Provisional — do not build from this**
**Scope of this draft:** leadership and review structure only. **No specialist seat count. No agent inventory. No MCP/plugin list.**
**Why it is provisional:** D1 gap #1 — there is no external user, no customer interview, and no evidence of what
converts. A growth organisation designed against zero users would be guessing at channel mix, CAC and seat count.
This skeleton exists so the structure is visible and reviewable, not so it can be implemented.

**Trigger to complete it:** approximately 10 self-host users, at least 3 real conversations with buyers, and a
recorded answer to "how did they find you". Until then, every number below would be invented.

---

## 1. What this organisation is for

One sentence: **make SabiRoute's evidence discipline visible to people who need to trust it, and convert that trust
into a managed control plane.** Everything else is decoration.

Three constraints that shape every seat:

1. **One human.** Every seat must be cheap to run or it will not survive contact with a day job.
2. **Evidence over volume.** A seat that produces unverified claims is worse than no seat.
3. **No agent approves its own work.** The review seat is not optional and is not combinable with production.

---

## 2. Seats that exist now (4, not 20)

| Seat | Mission | Owns | Explicitly does NOT do | Reports to | Skills it uses |
|---|---|---|---|---|---|
| **Founder / Owner** (you) | Final authority on strategy, spend, roadmap, architecture, and public claims | All irreversible decisions | — | — | — |
| **Strategy & Architecture Advisor** (this role) | Keep decisions defensible; research competitors; write deliverables; challenge assumptions | D-series, ADRs, competitive position | Commit code, push, change roadmap unilaterally, approve spending | Founder | Research, analysis, writing |
| **Build Agent** (your coding agent) | Execute approved slices to the repo's evidence standard | Code, tests, docs within an approved slice | Change scope, approve its own work, touch protected paths | Founder | Repository protocol |
| **Independent Reviewer** | Challenge the Build Agent and the Advisor; verify evidence claims | Acceptance verdicts on slices | Write the code it reviews | Founder | Test execution, diff review, claim auditing |

**Why only four.** With no users, the marginal value of a marketing, SEO, or community seat is zero and their
running cost is real. The two seats that pay for themselves today are *build* and *review* — one produces the
product, the other prevents you shipping unverified claims, which is your single biggest credibility risk.

---

## 3. Seats that are deferred, and what unlocks them

| Seat | Unlocks when |
|---|---|
| CMO Advisor | A channel exists to market through (docs site + release) and users to measure |
| Developer Relations / Community | A second regular contributor, or ≥10 self-host users |
| SEO / AEO | A documentation site exists — there is currently nothing to rank |
| Content / Technical Writing | More than one person is asking the same onboarding question |
| Pricing / Unit Economics | A paying customer, or a validated willingness to pay |
| Security Review | Phase 17 opens, or Cloud handles customer keys |
| Support / Customer Success | First paying customer |
| Competitive Intelligence | A competitor ships something that changes your position |
| Growth Analytics | Traffic exists to measure |

---

## 4. Governance rules that apply to all future seats

These hold regardless of how many seats you add later, and they are the part worth adopting now.

| Rule | Reason |
|---|---|
| **No agent commits, pushes, or changes production infrastructure** | Your CLAUDE.md §9A already forbids it; extend it to every agent |
| **No agent approves its own work** | Self-verification is the failure mode that produces false confidence |
| **Every claim carries an evidence label** | Your §2 standard; it is the cheapest defence against inflated reporting |
| **Founder authorises spend, roadmap changes, and public commercial claims** | Irreversibility, not bureaucracy |
| **A seat may not create its own scope** | Agents expand scope when unstopped; the FS/APPROVALS gate exists for this |
| **One owner per decision** | Shared ownership of an irreversible decision means no ownership |

---

## 5. The reporting shape, in one diagram

```
Founder (final authority)
  ├── Strategy & Architecture Advisor  ── produces decisions and deliverables
  ├── Build Agent                      ── produces code within an approved slice
  └── Independent Reviewer             ── produces verdicts, challenges both above
```

Deliberately flat. There is no hierarchy to manage because there is one person managing. Adding a middle layer
here would create coordination cost with no coordination need.

---

## 6. What completes this document

1. §7 seat inventory with counts and justification per seat.
2. §8 skill/agent/MCP/plugin distinction and exact numbers.
3. §9 QA/QC framework with named verification procedures.
4. §10 SEO/AEO organisation.
5. §11 implementation roadmap with dependencies and acceptance criteria.

All five require the trigger in the header. Writing them now would produce a document that looks complete and is
not — which is exactly the failure mode your own evidence standard exists to prevent.

**Status: PROVISIONAL. Do not create agents or skills from this file.**
