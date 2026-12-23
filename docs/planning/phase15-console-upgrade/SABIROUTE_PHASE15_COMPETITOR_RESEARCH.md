# SABIROUTE PHASE 15 — COMPETITOR RESEARCH

- **Date:** 2026-12-21
- **Mission:** Phase 15 admin dashboard upgrade — research phase (read-only, no implementation)
- **Research lanes:** public web + source research (three parallel lanes), reconciled with the owner-captured OmniRoute observation of 2026-12-04 (`artifacts/omniroute-reverse-engineering-2026-12-04.md`)
- **Products covered:** OmniRoute, 9Router, Portkey (primary); LiteLLM Proxy Admin UI, OpenRouter, Helicone, Langfuse, Bifrost, Kong AI Gateway (additional benchmarks)

## 1. Evidence standard

| Label | Meaning in this report |
|---|---|
| OBSERVED | directly inspected in a working interface (only the 2026-12-04 owner browser capture of OmniRoute 3.8.54 qualifies) |
| SOURCE-VERIFIED | confirmed in repository source listings (file/directory listings, raw `page.js`) |
| DOCUMENTED | described in official docs, README or changelog |
| DEMONSTRATED | official page shows a screenshot/video (screenshots were not visually inspected in this lane) |
| INFERRED | reasoned from structure (e.g. route-folder names), not confirmed |
| UNVERIFIED | no evidence |

Rules applied: public documentation was **not** counted as a dashboard observation; no authenticated dashboard was accessed; no login, no account creation, no access-control bypass. Every claim below carries a label and its source.

## 2. Methodology

1. Located each product's official repo/site and version (package.json, GitHub Releases API, changelog, docs).
2. Listed dashboard route directories from the public repository (SOURCE-VERIFIED) — a route directory proves a page exists, not what it renders.
3. Mapped each route or documented feature to the twelve comparison domains (overview, providers, models/deployments, routing/fallback, logs, health, usage, keys, budgets, playground, settings, design).
4. Separated local/self-hosted gateway features from managed/enterprise features.
5. Recorded everything not verifiable.
6. Reconciled OmniRoute with the 2026-12-04 owner capture (authenticated, Chrome over CDP) — the only OBSERVED evidence in the set.

---

## 3. OmniRoute

- **Repo:** https://github.com/cheaper-inference/OmniRoute · **Site:** https://www.omniroute.online/ · MIT
- **Version (2026-12-21):** `package.json` `3.8.56` on branch `release/v3.8.56`; latest published release **v3.8.55 (2026-12-06)**; README lists v3.8.54 (2026-11-17), **v3.8.53 (2026-11-06, "Redesigned dashboard")**. The 2026-12-04 capture was **3.8.54**.
- **Why included:** the closest product category to SabiRoute (local, self-hosted multi-provider AI gateway with a local dashboard).

| Domain | What it offers | Evidence |
|---|---|---|
| Overview / home | Local dashboard at `localhost:20128/dashboard`; site renders example-data view (providers, combos, analytics, health, costs, requests over time, provider share, model/endpoint usage). Owner capture (v3.8.54): **103 dashboard routes in 9 nav groups** — OmniProxy, Analytics, Costs, Monitoring, Dev Tools, Agentic Features, Other Features, Configuration, Help | OBSERVED (owner capture 2026-12-04); DOCUMENTED (site) |
| Providers | Providers page, provider stats, discovery, free-tiers, media providers; OAuth / API-key / multi-account; "541 providers" claimed | DOCUMENTED + SOURCE-VERIFIED (`providers`, `api-manager`, `free-tiers`, `media-providers`) |
| Models / deployments | `models`, `endpoint`, `api-endpoints`, `translator`, `tokens`; 13-engine compression pipeline; semantic cache | SOURCE-VERIFIED |
| Routing / fallback | Combos, auto-combo, orchestration, conductor, resilience; 22 strategies claimed; 3-layer resilience (provider breaker, connection cooldown, model lockout) | DOCUMENTED + SOURCE-VERIFIED |
| Logs / observability | `logs`, `log-export`, `audit`, `activity`, `conversations`; MCP/A2A/ACP observability | SOURCE-VERIFIED; DOCUMENTED (wiki "Usage Logs") |
| Health | `health` page; circuit breakers and cooldowns; site example "198 healthy" | DOCUMENTED + SOURCE-VERIFIED |
| Usage / analytics | `analytics`, `usage`, `costs`, `quota`, `leaderboard`, `radar`, `gamification` (usage goals/savings) | SOURCE-VERIFIED |
| API keys | `api-manager`, `access-tokens`; key templates; per-key rolling 5-hour spend limits (v3.8.54) | DOCUMENTED + SOURCE-VERIFIED |
| Budgets / limits | `limits`, `quota`; per-key 5h spend limits; team cost centers (v3.8.53) | DOCUMENTED + SOURCE-VERIFIED |
| Playground | `playground` route exists | SOURCE-VERIFIED (contents UNVERIFIED) |
| Settings | 14 settings sub-pages: access-tokens, advanced, ai, appearance, cache, feature-flags, general, modality-bridge, pricing, resilience, routing, security, sidebar, components | SOURCE-VERIFIED + DOCUMENTED |
| Design quality | this lane did not inspect pixels | UNVERIFIED (this lane) |

**Limits / unverified:** no live re-observation; star counts are search snapshots; 103 routes (OBSERVED 2026-12-04) vs 57 top-level folders + 14 settings sub-pages (SOURCE 2026-12-21) is a version/counting-method difference.

**Lesson for SabiRoute:** breadth is a liability at 103 routes; a local gateway earns its keep by making the routing decision legible, not by mirroring provider catalogues.

---

## 4. 9Router

- **Repo:** https://github.com/decolua/9router · **Site:** https://9router.com · MIT
- **Version:** package.json and tags at **v0.6.3** (CHANGELOG 2026-12-15; v0.6.1 2026-12-11 "liquid-glass restyle"); latest GitHub **Release** is v0.5.35 (2026-07-16) — 0.6.x has tags only.
- **Why included:** the second local, self-hosted gateway in the same "localhost router" family.

| Domain | What it offers | Evidence |
|---|---|---|
| Overview / home | `dashboard/page.js` renders a client component; content not determined | SOURCE-VERIFIED (page exists); content UNVERIFIED |
| Providers | OAuth, API-key and free providers; multi-account round-robin; provider status filter (v0.6.1) | DOCUMENTED |
| Models / deployments | `endpoint`, `translator`, `media-providers`; OpenAI↔Claude↔Gemini↔Kiro↔Vertex format translation; **no "deployments" concept found** | SOURCE-VERIFIED + DOCUMENTED |
| Routing / fallback | `combos`; Smart 3-tier fallback Subscription → Cheap → Free; custom combos (`combos.md`, `smart-routing.md`) | DOCUMENTED |
| Logs | `console-log` — "Request Logging — debug mode with full request/response logs, API calls, headers, payloads, export logs" | DOCUMENTED + SOURCE-VERIFIED |
| Health | No dedicated health page found; only a provider status filter (v0.6.1) | DOCUMENTED |
| Usage / analytics | `usage`; `quota`: live token count, reset countdown (5h/daily/weekly), cost estimation, monthly reports | DOCUMENTED + SOURCE-VERIFIED |
| API keys | Key copied from dashboard; `endpoint` key editor — pause/resume per key, model scope, usage limits, expiry (v0.6.3); no separate keys page | DOCUMENTED |
| Budgets / limits | Per-key usage limits + expiry; "budget limit" triggers tier fallback; no budgets page | DOCUMENTED |
| Playground | `basic-chat` renders `BasicChatPageClient` | SOURCE-VERIFIED; purpose INFERRED |
| Settings | `settings`, `endpoint`, `token-saver`, `mitm`, `proxy-pools`, `pxpipe`, `cli-tools`, `skills`, `profile`, `translator`; cloud sync | SOURCE-VERIFIED + DOCUMENTED |

**Limits / unverified:** no screenshot inspected; homepage contents unknown.

**Lesson for SabiRoute:** 16 folders shows the "few pages, deep single screens" counterweight to OmniRoute; its inline per-key editor (pause, scope, limits, expiry) is the interaction the SabiRoute Keys page currently only reports.

---

## 5. Portkey (docs now: "Portkey is now PRISMA AIRS AI Gateway")

- **Repo:** https://github.com/Portkey-AI/gateway (MIT, local OSS gateway + console at `:8787/public/`) · **Docs:** https://portkey.ai/docs
- **Why included:** the routing-as-configuration model (Configs) and log-feed status vocabulary; useful to separate local vs enterprise.

| Domain | What it offers | Evidence |
|---|---|---|
| Overview | Observability analytics overview, "21+ metrics", tabs Users/Errors/Cache/Feedback/Summary | DOCUMENTED (screenshots embedded, not inspected) |
| Providers / models | Model Catalog (replaces Virtual Keys): Integrations store provider creds once; model allowlists; `custom_host` | DOCUMENTED |
| Routing / fallback | **Configs** (JSON): `fallback`, `loadbalance` (weights), `conditional`, canary, retries, timeouts, circuit breaker, simple + semantic cache | DOCUMENTED |
| Logs / tracing | Log feed (time, type, model, tokens, cost, images), raw request/response panel, **Status column: Cache Hit / Retry / Fallback Active / Loadbalancer**, Replay, shareable log URL; traces via `traceId`/`spanId`/W3C `traceparent`, retry/fallback attempts grouped as spans | DOCUMENTED |
| Metadata / filters | String metadata ≤128 chars; `_user` drives user analytics; filter logs and group analytics by any metadata key | DOCUMENTED |
| Health / reliability | Circuit breaker per target: `failure_threshold`, failure-rate %, `cooldown_interval` (≥30 s); unhealthy targets skipped; Errors tab: "requests rescued by gateway strategies" | DOCUMENTED; no provider-health dashboard found |
| Usage / analytics | Cost, tokens, latency, volume, users, top models; Summary by service/model/metadata key; cache savings; errors | DOCUMENTED |
| API keys | Per-feature scoped keys (Read/Write/Delete); rotation (Enterprise); Virtual Keys migrated into Model Catalog | DOCUMENTED |
| Budgets / limits / guardrails | Budgets (USD or tokens; none/weekly/monthly reset), rate limits (per min/hour/day); Guardrails (deterministic, LLM, PII, partner, custom) attached via Configs; verdicts in Logs → Feedback & Guardrails | DOCUMENTED |
| Playground | Prompt Playground: side-by-side model compare, tools, Mustache variables, save/auto-version prompts | DOCUMENTED |
| Settings / governance | Orgs, workspaces, roles, filterable audit logs, SSO, SCIM | DOCUMENTED |
| Error analysis | Only the Analytics Errors tab; no dedicated error-triage view found | DOCUMENTED (partial) |

**Local-gateway relevant:** gateway configs, circuit breaker, local console logs, custom metadata, playground.
**Hosted / enterprise only:** dashboard logs/traces history, semantic caching, key budgets/rate limits in UI, SSO/SCIM/RBAC, audit logs, configurable retention, OTel export, VPC tenancy.

**Limits / unverified:** live dashboard unviewed; image embeds not rendered; plan-checkmark table did not render, so tier gating partly inferred; docs contradict on provider counts and retention.

**Lesson for SabiRoute:** a single **Outcome / Status** column on every request row ("Fallback Active", "Cache Hit") and a **request detail view with a shareable URL** are the two highest-leverage conventions in this survey. SabiRoute already records `candidates`, `attempts`, `capability_excluded` — not yet presented as a row-level verdict or a detail surface.

---

## 6. Additional benchmarks (why each was included)

### 6.1 LiteLLM Proxy Admin UI
- **Repo:** github.com/BerriAI/litellm · **Docs:** docs.litellm.ai/docs/proxy/ui · **v1.114.2 (2026-12-19)**
- **Why:** the closest self-hosted analogue — OSS OpenAI-compatible gateway with a built-in admin UI at `/ui` (master key + DB).
- **Covered:** Models + Endpoints, Add Models, Price Data Sync (DOCUMENTED); Logs page (bodies only if `store_prompts_in_spend_logs`) (DOCUMENTED); Usage/spend (DOCUMENTED); Virtual Keys with spend, budget, expiry (DOCUMENTED); Playground + **Model Compare** up to 3 models with **TTFT / tokens / latency / cost per panel** and a "Sync Settings Across Models" toggle (DOCUMENTED).
- **Not verified:** overview/health; any routing/fallback screen.
- **Lesson:** model comparison is an operator need; the per-panel metric quartet (TTFT, tokens, latency, cost) is the right unit for SabiRoute's Compare view (TBR-18 A7).

### 6.2 OpenRouter
- **Site:** openrouter.ai · **Docs:** openrouter.ai/docs/guides/features/activity
- **Why:** the strongest public usage-analytics UI for a shared inference gateway.
- **Covered:** Activity Overview — spend, requests, tokens, blended $/M, cache hit rate, top keys/apps/users (DOCUMENTED); tabs Overview / Trends / **Explore** / Guardrails; **Explore = metric + up to two group-by dimensions + rollup, savable named charts, filters preserved in URL** (DOCUMENTED); CSV/PDF export (DOCUMENTED); cards deep-link to filtered logs (DOCUMENTED); per-key USD limit with daily/weekly/monthly reset (DOCUMENTED); API-level provider routing (`order`, `allow_fallbacks`, `max_price`, `zdr`) (DOCUMENTED); playground at openrouter.ai/chat (DEMONSTRATED).
- **Not verified:** dashboard provider/routing/settings screens; health page.
- **Lesson:** a few composable dimensions (metric × group-by) beat a fixed chart gallery; URL-persisted view state makes a filtered view bookmarkable.

### 6.3 Helicone
- **Repo:** github.com/Helicone/helicone (Apache-2.0)
- **Why:** request-level debugging surface.
- **Covered:** Dashboard + weekly Reports (cost, errors, sessions) (DOCUMENTED); Requests tab with **Request Drawer** for request/response + key metrics (DOCUMENTED); Sessions view with path-based hierarchy (DOCUMENTED); cost tracking; API keys page (DOCUMENTED); custom rate limits; Alerts with cost thresholds, min-requests floor, grouping by user/model/provider/custom property, percentiles (DOCUMENTED); playground (DEMONSTRATED).
- **Not verified:** drawer's cost-breakdown contents; health page.
- **Lesson:** the **drawer** (row → side panel, list context kept) is the right drill-down for SabiRoute Traces.

### 6.4 Langfuse
- **Repo:** github.com/langfuse/langfuse · **v4.101.0 (2026-12-17)**
- **Why:** trace-first observability, self-hostable.
- **Covered:** dashboards (quality, cost, latency) (DEMONSTRATED); trace view — nested observations, timing, I/O, metadata, tree/timeline/graph views (DEMONSTRATED); model management; gateway keys and per-key/user/group/org budgets (DOCUMENTED); playground with side-by-side splits, **"Add to Playground" from a trace** carrying messages and model settings (DEMONSTRATED); usage analytics per user/model/key (DOCUMENTED).
- **Not verified:** fallback routing; health.
- **Lesson:** "trace → run this again" in one click (owner decision for SabiRoute — would be a metered write, needs TBR-17 scope review).

### 6.5 Bifrost (maximhq/bifrost)
- **Repo:** github.com/maximhq/bifrost · **latest release `ent-v2.9.2-base` (2026-12-18)**
- **Why:** OSS gateway shipping its UI in the same binary at `:8080`.
- **Covered:** LLM Logs — live stream, filters, token/cost analytics, request/response inspection (DOCUMENTED); **"Group" button folding related requests into "2 turns", "1 fallback"; Stop Reason column** (DOCUMENTED); workspace route folders: dashboard, providers, model-catalog, model-routers, routing-rules, virtual-keys, governance, guardrails, mcp-*, plugins, rbac, audit-logs, config, circuit-breaker/adaptive-routing (enterprise) (INFERRED from route folders).
- **Not verified:** exact tab names; playground.
- **Lesson:** grouping attempts into one "conversation with N fallbacks" and an explicit Stop Reason column turn a raw log into an operational story.

### 6.6 Kong AI Gateway
- **Docs:** developer.konghq.com/ai-gateway/
- **Why:** the control-plane, config-as-code comparison.
- **Covered:** AI Model entities (providers, routes, access control, policies), load balancing/failover, Observability Explorer (API, LLM usage, token cost), AI Auth Strategies, AI Rate Limiting Advanced, model cost management (DOCUMENTED); **Kong AI Manager is a local file-based UI that edits configuration files — no cluster/internet by default** (DOCUMENTED).
- **Not verified:** in-UI request logs, health, analytics screens.
- **Lesson:** a local UI that shows the configuration that produced the behaviour is legitimate — SabiRoute's console shows *effects*, not the *source config* (`config/config.yaml`), except flags and endpoints.

---

## 7. Cross-cutting synthesis (evidence-weighted)

1. **Routing explanation is the differentiator and is usually left implicit.** Portkey has a Status column; Bifrost has Stop Reason and fallback grouping; none in this set exposes "candidate list → why each was excluded → which won". SabiRoute's request log already records `candidates`, `attempts`, `capability_excluded`, and `content: None` — the data is ahead of the interface.
2. **Request detail is a drawer, not a page** (Helicone, Portkey, Langfuse, Bifrost).
3. **Every mature product offers a time window + export on analytics views** (OpenRouter CSV/PDF, LiteLLM usage).
4. **Health is shown as state + last observation, not uptime graphs.** No product here exposes a dedicated provider uptime page; SabiRoute's "unobserved is not healthy" model is the most rigorous position in the set — keep it.
5. **Breadth is the common failure mode.** OmniRoute 103 routes; 9Router 16 folders; SabiRoute 21 views is already past the point where navigation tells a story.
6. **Managed-enterprise features (SSO, RBAC, orgs, semantic cache, guardrail governance) are out of scope** for a local single-operator console; keep them on the Phase 58+ side with explicit separation.
