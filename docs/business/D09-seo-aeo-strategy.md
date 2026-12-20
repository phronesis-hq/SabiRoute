# D9 — SEO and AEO Strategy: Organic Discovery for SabiRoute

**Date:** 2026-12-06 · **Status:** Strategy only. **No execution begins until the documentation site exists.**
**Predecessors:** D1 (gap #3 — no distribution surface), D2 §6 (sequencing), D3 (competitors), D8 (evidence rules).

---

## 1. The blunt starting position

There is no site to optimise. `web/` is a static app served from the gateway, and the documentation lives in a
GitHub repository. Search engines and answer engines cannot reliably cite a README inside a repo, and there is
no public URL that answers "how do I self-host an AI gateway with explainable routing".

**Therefore item zero is not keyword research. It is publishing a documentation site with stable URLs.**
Until that exists, SEO/AEO work is theatre. This is the gate that stops the org from generating articles nobody can find.

---

## 2. Category and search intent

SabiRoute is not competing for "AI model" or "cheap API". It must own a narrower, credible category:

> **self-hosted AI gateway with explainable routing**

| Intent cluster | Example question | Product surface to answer it |
|---|---|---|
| Problem-aware | "how to route requests across multiple LLM providers" | Routing explainer + config guide |
| Solution-aware | "self-hosted LiteLLM alternative" | Comparison page, honest, dated |
| Evaluation | "OpenRouter self-host alternative" | D3-derived comparison with evidence labels |
| Operational | "LiteLLM proxy cooldown fallback" | Docs from Phase 05/06 evidence |
| ML-adjacent | "which model should I use for coding" | Free Pool catalogue — once it exists |
| Trust / AEO | "what does health-aware routing mean" | Definitional page with canonical language |

Do not chase "AI gateway" alone. It is dominated by vendors with more authority and it describes LiteLLM better
than it describes SabiRoute.

---

## 3. Site architecture, in order of build

1. **Docs site** (canonical): one URL per concept, stable slugs, versioned where needed. Fast, static, indexable.
2. **Comparison pages**: OpenRouter alternative, LiteLLM alternative, OmniRoute alternative — each dated, sourced,
   and admitting where the competitor wins. D3 gives the substance; do not publish it as a marketing claim.
3. **Glossary / definitions**: health-aware routing, route-decision record, capability eligibility, fallback
   cooldown. These are the AEO surfaces — short, unambiguous, canonical definitions.
4. **Quickstart**: the one-command page. Highest conversion value; should rank eventually.
5. **Evidence log**: phase status and verified runs, with dates. This is a trust asset and a citation target.

No blog until 1–5 are live and a real user has asked a question that needs an article.

---

## 4. SEO responsibilities (execution, separate seat)

| Sub-function | What it actually does | When it starts |
|---|---|---|
| Technical SEO | Crawlable static site, sitemap, canonical URLs, metadata, no client-only content | With the docs site |
| Keyword / intent research | Maps the clusters in §2 to real query data | After 30 days of site existence |
| Developer-focused SEO | Works on code examples, error-message pages, config reference | From day one |
| Documentation SEO | Keeps one canonical answer per question; prevents README/docs drift | From day one |
| Programmatic SEO | Only for Free Pool catalogue pages, and only with source stamps | Catalogue phase, not now |
| Structured data | SoftwareApplication + FAQ where truthful; never fabricated ratings or review markup | Site build |
| Internal linking | Concept → guide → config → evidence; no orphan pages | Site build |
| Backlinks / digital PR | Contribute to LiteLLM/GitHub discussions; publish evidence others cite | After one tagged release |

---

## 5. AEO: not "add an FAQ block"

Answer engines cite sources that are unambiguous, attributable, and corroborated. The work is:

| Practice | Concrete action |
|---|---|
| Canonical definitions | One sentence per term, repeated verbatim wherever the term appears |
| Attribution | Date + commit + evidence label on every performance or status claim |
| Consistency | README, docs, and site must not disagree — D8 enforces this |
| Corroboration | Publish the evidence artefact (load test, failure drill) behind each claim |
| Direct answers | First paragraph answers the question; context follows |
| Entity clarity | "SabiRoute is a self-hosted AI gateway built around LiteLLM, not a LiteLLM fork" everywhere |
| No invented authority | No "industry-leading", no unranked "best", no unreproducible benchmarks |

AEO is a *byproduct of evidence discipline plus consistent language*. You already have the discipline; the
consistency is the work.

---

## 6. Tools and measurement

| Need | Minimum viable tool | Cost posture |
|---|---|---|
| Indexation | Search Console | Free |
| Analytics | Plausible/Umami or equivalent, first-request events | Low |
| Query data | Search Console; no paid keyword tool before traffic | Free |
| AI visibility | Manual monthly check across major answer engines with a fixed question set | Free, labour only |
| Conversion event | A key issued **and** a first successful request — not a pageview | Instrument the quickstart |

**Primary KPI:** organic visits that reach a working first request. Secondary: number of comparison pages cited by
answer engines. Vanity metrics (impressions, star count) are explicitly not KPIs here.

---

## 7. The four seats, and why they stay separate

| Seat | Job | Boundary |
|---|---|---|
| **SEO Strategist** | Category, intent map, prioritisation, targets | Does not write pages |
| **Technical SEO / Execution** | Implementation: metadata, sitemap, internal links, performance | Does not set strategy |
| **AEO Specialist** | Canonical language, evidence attribution, answer-engine visibility | Does not claim coverage without citation evidence |
| **Independent SEO Reviewer** | Verifies claims against live pages and Search Console | Does not write the pages it reviews |

At one human, these are four *checklists*, not four agents. Create seats only when the execution volume outgrows
your ability to run the checklists (D6 trigger).

---

## 8. What is explicitly deferred

No blog, no paid search, no link-buying, no programmatic catalogue pages, no "AI search optimisation tool",
no keyword volume targets, and no public comparison claim that has not been dated and sourced. No SEO work at all
before the docs site has stable public URLs.

---

## 9. First actions, in order

1. Publish the docs site with the five surfaces in §3.
2. Add a first-request conversion event to the quickstart.
3. Register Search Console; submit sitemap.
4. Publish one comparison page (D3-derived) with dates and "where they win" section.
5. After 30 days, review query data — then, and only then, do keyword research with evidence.

**Next deliverable: D10 — implementation roadmap and honest inventory.**
