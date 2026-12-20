# D10 — Implementation Roadmap and Honest Inventory

**Date:** 2026-12-06 · **Status:** Draft for owner review
**Predecessors:** D1–D5, D6 (provisional), D8, D9 · **Purpose:** the final index, explicitly marking incomplete work.

---

## 1. Deliverable status — no inflated claims

| ID | Deliverable | Status | Path |
|---|---|---|---|
| D1 | Business assessment | **Complete** | `docs/business/D01-business-assessment.md` |
| D2 | Two-product strategy | **Complete — managed upstream accepted 2026-12-06; other owner decisions pending** | `docs/business/D02-two-product-strategy.md` |
| D3 | Competitive assessment | **Complete** | `docs/business/D03-competitive-assessment.md` |
| D4 | Production technology decision | **Complete + ADR-002 accepted in substance** | `docs/business/D04-production-technology-decision.md`, `docs/planning/ADR-002_…` |
| D4a–c | Load-test spec / build order / runbook | **Complete** | `docs/business/D04a…D04c` |
| D5 | CMO Advisor spec | **Complete — skill creation deferred** | `docs/business/D05-cmo-advisor-spec.md` |
| D6 | Organisational blueprint | **PROVISIONAL — only 4 leadership seats defined** | `docs/business/D06-org-blueprint-provisional.md` |
| D7 | Agent and skill inventory | **NOT DELIVERED — deliberately** | — |
| D8 | QA/QC framework | **Complete** | `docs/business/D08-qa-qc-review-framework.md` |
| D9 | SEO/AEO strategy | **Complete — execution gated** | `docs/business/D09-seo-aeo-strategy.md` |
| D10 | This roadmap | **Complete** | this file |

Honest statement: 8 of 10 fully delivered, 1 provisional, 1 intentionally not written. D7 cannot be correct without
D6's trigger. Creating a number now would be an invented answer to a question whose inputs do not exist.

---

## 2. The inventory D7 will contain, when it can be correct

| Category | Today | What D7 will decide |
|---|---|---|
| Leadership agents | 0 created; 2 defined (Founder, Strategy Advisor) | Final leadership count |
| Specialist agents | 0 created; 2 defined (Build, Independent Reviewer) | Which specialists earn independent seats |
| Reusable skills | 0 created; 1 specified (CMO Advisor) | Exact reusable workflows with owners |
| MCP servers | 0 added | Only where a tool has a recurring, verified use |
| External plugins | 0 added | Only where a connector pays for its operational cost |
| Independent QA/review | 1 role defined, performed by you | When to create the Reviewer seat |

**Today's correct numbers are small: 0 agents created, 0 skills installed, 0 new MCP servers, 0 new plugins.**
That is not a failure of the brief; it is the only defensible answer at zero users.

---

## 3. Roadmap, in dependency order

| Order | Slice | Depends on | Acceptance criteria | Complexity | Status |
|---|---|---|---|---|---|
| 1 | Quickstart: no Postgres/Redis/Docker, auto key, printed curl | D1 gap #2 | Stranger reaches first request <5 min; tests green | M | **Prompt handed to your agent** |
| 2 | Duplicate-key startup warning | `.env` finding | Warning names key and occurrence, never value; tested | S | **In the same prompt** |
| 3 | Load-test run against mock topology | D04c runbook | `artifacts/loadtest-*.json` with A/C/D measured | S | **Unrun** |
| 4 | Phase 05 live failure injection | 3 | Failure + cooldown + recovery recorded, labelled runtime | M | Blocked by 3 |
| 5 | Hosted CI run verified | 1, 2 | Green Actions run on authoritative branch | S | Unverified |
| 6 | Docs site with stable URLs | D9 §3 | Five surfaces live; sitemap; canonical URLs | M | Not started |
| 7 | First-request conversion event | 1, 6 | Event tied to a real key and successful request | S | Not started |
| 8 | Comparison page from D3 | 6 | Dated, sourced, "where they win" section | S | Not started |
| 9 | D2 §8 owner decisions recorded | — | Four answers written to D-01…/SCOPE | S | **Pending you** |
| 10 | ~10 self-host users + 3 buyer conversations | 1–7 | Recorded, not inferred | L | Not started |
| 11 | D6 completion + D7 inventory | 10 | Seats, counts, reporting, boundaries | M | **Deliberately deferred** |
| 12 | Cloud MVP behind flag, invite-only | 9, 10 | Upstream modes (a) customer key and (b) aggregator key; many governed keys from one account; no token markup. Mode (c) SabiRoute-purchased credits gated to Phase 20 | L | Not started |
| 13 | Payment rails | 12 | Merchant of record + Paystack tested | M | Not started |

Complexity: S ≈ a session or two; M ≈ several sessions; L ≈ weeks. These are estimates, not measurements.

---

## 4. What must not be done early

| Don't | Until | Why |
|---|---|---|
| Create agents/skills | Slice 10 | D6/D7 need evidence; otherwise you build an org for nobody |
| Build Cloud features | Slice 12 | Violates D2 sequencing |
| Gate router/policy features | Never | D2 open-core line |
| Add ML training | Phase 13 gates | Data integrity, not enthusiasm |
| Publish performance claims | Load test + failure drill complete | D8 evidence rule |
| Start SEO execution | Slice 6 | Nothing to rank |
| Commit or push automatically | Owner authorisation, always | CLAUDE.md §9A |

---

## 5. Governance state after this deliverable

| Item | State |
|---|---|
| ADR-002 status line | **Still `Proposed`** — only you may edit it and register it in `APPROVALS.md` |
| Amendment 2026-12-05 status | **Still `Proposed`** — same |
| D-09 (Cloud boundary deferred) | Written in the amendment; not in `SCOPE_v1.md` |
| `D-01 / D-05` conflict | Identified; amendment written; **not applied to SCOPE_v1.md** |
| New files | Untracked; nothing staged or committed |
| Protected paths | Untouched |

This is deliberate. Your protocol puts status lines and approvals in your hands. The strategy is ready; the
governance is not signed.

---

## 6. The single next action

Run the load test per `docs/business/D04c-loadtest-runbook.md`. It is the shortest path from "we built a harness"
to "we measured something", and it unblocks Phase 05 evidence, ADR-002's triggers, and any credible reliability
claim.

After that, hand the quickstart prompt to your coding agent. Those two actions matter more than the remaining
strategic documents combined.

---

## 7. Final advisor position

The company is designed on paper. The product is not yet discoverable, and nobody outside your machine has used it.
The strategy is defensible; the evidence is thin. The correct next move is not more strategy — it is one measured
run and one stranger reaching a first request.

Everything in this D-series is falsifiable. If ten users arrive and none care about governance, revisit D3 and D2
with their data, not with new opinions.
