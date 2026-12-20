# D1 — SabiRoute Business Assessment

**Date:** 2026-12-05 · **Author:** Chief Business Strategy Advisor · **Status:** Draft for owner review
**Predecessors:** D3 (competitive assessment), D4 (technology decision), ADR-002 (language/engine boundary)
**Evidence:** repository at `28348bd`; `README.md` phase table; `SCOPE_v1.md` D-01 to D-08; `.env` structure;
`docs/planning/reference/02_competitor_matrix.md` (2026-11-22). Facts tagged; inference labelled.

---

## 1. Where the business actually is

| Dimension | State | Evidence |
|---|---|---|
| Engineering maturity | **High for an alpha.** 50 source files, ~11,700 lines, 663 passing tests, 9 environment-gated skips, ruff and mypy clean | CLAUDE.md §11 evidence record; repo inspection |
| Product surface | Gateway + admin API + read-only dashboard assets + a SabiChat surface + `web/` static app | Repo tree; D-08 authorises the dashboard now |
| Licence | MIT, copyright Olumide Oladosu | `LICENSE` |
| Version / stage | `0.1.0`, Development Status :: Alpha | `pyproject.toml` |
| Verified phases | 00, 01, 03, 04, 06, 08, 09 complete; 05, 07, 10–12 implemented; 13 gated; 14–20 planned | README phase table |
| Live-path evidence | **Documentary only.** One isolated run; success paths; not re-executed | CLAUDE.md §11 |
| Users / revenue / traffic | **None established.** No pricing, no hosted instance, no customer contact recorded | Repo contains no pricing or customer artefacts |
| Distribution | GitHub only. No hosted site, no docs site, no package release visible | README; repo tree |
| Community | No contributor activity evidence in repo; `CONTRIBUTING.md` exists | Repo tree |
| Competitor scale | OmniRoute ~89,000 GitHub stars at the 2026-11-22 check | `SCOPE_v1.md` goal section |

**The one-sentence position:** a technically credible, heavily tested, evidence-disciplined alpha with no users,
no revenue, no distribution, and no hosted presence — competing against a project with roughly 89,000 stars.

---

## 2. What is genuinely strong

Ranked by whether a buyer could feel it.

| # | Asset | Why it has commercial value | How exposed it is |
|---|---|---|---|
| 1 | **Evidence discipline as a habit** — status vocabulary, VERIFIED BY INSPECTION vs RUNTIME, "configured ≠ working" | Nobody in this market publishes failure-injection evidence or admits unknowns. It is a *procurement* signal, and it is free | Low cost, high differentiation, but invisible until someone is evaluating |
| 2 | **The plane/engine boundary** (now ADR-002.3) | Makes SabiRoute replaceable-by-composition rather than a fork of LiteLLM. This is the difference between "wrapper" and "control plane" | Currently real only as a test; the envelope is not yet built |
| 3 | **Governance on the request path** — auth, budgets, rate limits, capability eligibility | The thing self-hosted buyers actually buy; OpenRouter cannot offer it | Phase 10 rejection paths still not live-verified |
| 4 | **Route-decision explainability** (FS-002, FS-003) | The differentiator D3 identified; nobody else sells an auditable "why this request went here" | Specified, not implemented |
| 5 | **Honest scope control** — the repo refuses to fill placeholders or inflate phase status | Rare. Prevents the credibility collapse that kills most solo projects | Free |

**Not strengths, despite appearances:** feature breadth (OmniRoute wins), provider count (3 of 14 have runtime
evidence), performance (unmeasured until the load test runs), security posture (no audit, no SSO), and documentation
for a stranger (onboarding is a Docker file).

---

## 3. Gaps, ranked by business consequence

| # | Gap | Consequence if unresolved | Cheapest real fix |
|---|---|---|---|
| 1 | **No external user.** Zero evidence of a stranger installing it | Every other investment is unvalidated; the org design has no audience | Ship a hosted demo + ask 10 people to route one request through it |
| 2 | **Onboarding friction.** No one-command path; a stranger needs config + Postgres + Redis | Adoption dies before value is felt | One-command bootstrap with an in-memory default (this is BrewKeg's whole advantage) |
| 3 | **Distribution absence.** No docs site, no hosted presence, no release artefacts | No SEO/AEO surface exists to optimise (D9 has nothing to work with) | A documentation site + one release; the SEO work waits on this |
| 4 | **Failure evidence gap.** Phase 05 has no live failure injection | The core claim (reliable fallback) is unproven | The load-test harness is built; it needs the run |
| 5 | **Provider evidence gap.** 3 of 14 aliases have runtime evidence | Capability routing is partly theoretical | A bounded provider-verification sweep |
| 6 | **No commercial artefact.** No pricing, no licence boundary, no open-core line | D2 has nothing to build on; agents keep steering self-host-only | D2 |
| 7 | **Config/ops hygiene.** `.env` contains **two different values** for `SABIROUTE_ADMIN_KEY` and `LITELLM_MASTER_KEY`; no startup validation | A user hits an opaque auth failure with no diagnostic — observed today while setting up a load test | Duplicate-key warning at startup; cheap and high-value |
| 8 | **No CI proof.** Workflow defined and locally run; no hosted Actions run verified | "Tested" is weaker than it sounds for an OSS buyer | One hosted run |

---

## 4. Risks, concentrated

| Risk | Probability | Impact | Mitigation |
|---|---|---|---|
| **LiteLLM absorbs the differentiator** — ships route-decision explainability and policy records | Medium | Severe — removes the self-host keystone | ADR-002.3 makes SabiRoute engine-independent; watch releases monthly; D3 falsifier 3 |
| **OmniRoute (or another MIT gateway) wins the community** — 89k stars, breadth, memory, MCP | High | Severe for adoption | Do not compete on breadth; compete on evidence and procurement fit |
| **Founder concentration** — one person holds architecture, ops, and all future marketing | Certain | High | The org blueprint (D6/D7) exists partly to break this; until then it is the single largest execution risk |
| **Evidence debt** — many phases "implemented" without live proof | Medium | Medium — credibility erosion if a buyer tests it | Close 05, 07, 10 before claiming reliability |
| **Scope drift toward ML** — Phase 13 is gated but attractive | Medium | High — ML without data is theatre | Keep the gate; it is enforced, which is correct |
| **Security exposure in practice** — secrets in `.env` duplicates, a live key pasted into a chat transcript today | Certain | Medium | Rotate; add startup validation; keep `.env` gitignored (already) |
| **Reseller temptation** — naira token resale is the fastest path to money | Medium | High — marginless, policy-dependent, off-strategy | D3 §5: never monetise token flow |

---

## 5. Maturity scorecard

Ratings are my judgement, not measurements. "0" means no evidence exists.

| Dimension | Score /5 | Note |
|---|---|---|
| Engineering quality | **4** | Tests, linting, typing, evidence culture; docked for live-evidence gaps |
| Product completeness | **2** | Gateway works; onboarding, docs site, release artefacts absent |
| Differentiation | **3** | Real and defensible on paper; not yet demonstrated to anyone |
| Distribution | **0** | GitHub only |
| Community | **0** | No contributor evidence |
| Commercial readiness | **0** | No pricing, no hosted instance, no payment rails |
| Reliability evidence | **1** | Cooldown live-verified; fallback failure injection unproven |
| Competitive position | **1** | Outgunned on breadth; untaken on trust |
| Founder leverage | **2** | Strong discipline; single point of failure |

**Composite: roughly 1.6/5 as a business, roughly 3.5/5 as an engineering artefact.** That gap *is* the diagnosis.

---

## 6. What must be true in 90 days

Proposed, for your approval — not committed here.

1. **One stranger routes one request through SabiRoute.** Any stranger. This single fact changes everything else.
2. **A documented one-command start** that works without Postgres or Redis (in-memory defaults).
3. **Phase 05 live failure-injection evidence**, from the load-test harness plus fault injection.
4. **D2 accepted**, with the open-core line written down, so `SCOPE_v1.md` D-01/D-05 stop conflicting with the
   two-product direction.
5. **A hosted CI run**, so "tested" means something to someone outside your machine.
6. **Duplicate-key startup validation** in config, and a note in onboarding about it.

If none of these are true in 90 days, the honest conclusion is that the bottleneck is not engineering and the
strategy should change to a narrower, more commercial wedge.

---

## 7. Strategic gaps D2 must close

1. **The open-core line.** What stays MIT forever (router, policy engine, telemetry) versus what is paid (hosted
   control plane, fleet policy, SSO/SCIM, audit export, support).
2. **Cloud's first shape.** BYOK-first managed control plane (D3's recommendation) versus token resale (rejected).
3. **Pricing currency and rails.** USD list price, merchant-of-record for global cards, Paystack for NGN, at most
   two purchasing-power tiers.
4. **What "self-host adoption" means as a metric.** Stars are not it; weekly active self-host instances or
   successful first-request completions are.
5. **When Phase 13 opens.** It is gated correctly; D2 should state the data threshold explicitly so the gate
   cannot be argued around.

---

## 8. Explicitly unproven

No external user. No revenue. No hosted run. No load-test result (the harness is written, the run is not).
No performance numbers. No reliability SLA. No community. No pricing. No customer interview of any kind.
Every one of these is a place where this document could be wrong, and none is currently checkable from the repo.

**Next deliverable: D2 — two-product business strategy.**
