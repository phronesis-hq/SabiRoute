# SABIROUTE PHASE 15 — COMPETITOR COMPARISON MATRIX

- **Date:** 2026-12-21 · Evidence labels as in `SABIROUTE_PHASE15_COMPETITOR_RESEARCH.md` (O = OBSERVED, S = SOURCE-VERIFIED, D = DOCUMENTED, M = DEMONSTRATED, I = INFERRED, U = UNVERIFIED)
- **SabiRoute current state:** from `SABIROUTE_PHASE15_CURRENT_DASHBOARD_AUDIT.md` (main `d69e799`, live harness 2026-12-21)

## Reading the competitor columns

A feature is marked **yes** only when the evidence label is D/M/S/O. `?` = advertised or route exists but content UNVERIFIED. `—` = not found in this survey (absence of evidence, not proof of absence). Competitors are **not** rated positively merely for documenting a feature — every `yes` carries its label.

## A. Overview / home

| Feature | OmniRoute | 9Router | Portkey | Other references | SabiRoute now | Gap | Recommendation |
|---|---|---|---|---|---|---|---|
| Status/health-first landing | yes O | `dashboard` page exists U | Analytics overview D | LiteLLM overview U; Langfuse dashboards M | **Verdict line + topology hero** (live, best-in-set honesty) | none | **Preserve** |
| Requests/tokens/cost totals on home | yes O | U | D | OpenRouter Overview: spend, requests, tokens, $/M, cache hit D | 8 panels incl. totals, recent 10, daily strip | cramped, "need attention" blanked on poll failure | Keep content; fix failure badge semantics (P0) |
| Recent activity list | yes O | U | D (log feed) | Bifrost live log stream D | Recent requests (10) w/ status | no row detail | Add row → drawer (see D) |
| Alerts / incidents | `health` page D | — | "Alerts (Pro)" U | Helicone Alerts w/ thresholds & percentiles D | failure chip + "need attention" | threshold definition unclear | Define what "attention" means in one legend; keep |
| Onboarding / quick actions | site copy D | — | D (3-line setup) | Kong local manager D | Quick start panel | none | Preserve |

## B. Providers

| Feature | OmniRoute | 9Router | Portkey | Other references | SabiRoute now | Gap | Recommendation |
|---|---|---|---|---|---|---|---|
| Provider catalogue | yes S (541 claimed) | yes D (40+/60+) | yes D (Model Catalog integrations) | Bifrost providers I | `providers` view (grouped from radar) | no credential/config status; no model catalogue per provider | Enrich: variable **name** + set/empty, validation result, model count |
| Provider connection status | yes O/D | status filter D | D | Kong AI Model entities D | radar `status`/`observed`/`healthy` per deployment | none | Preserve; roll up per provider |
| Credential editing in UI | OAuth/API-key multi-account D | yes D | yes D | LiteLLM UI key add D | **none by design** | n/a | **Reject** (secrets stay in env/config) |
| Provider health | `health` page D | filter only D | no health page found | no product has uptime page | `routing`, `radar`, `cooldowns` | fragments | Fold into one Routes workspace |
| Provider testing | D (discovery/free tiers) | D | D | LiteLLM test U | none | missing | **Defer** — would be a write/metered call; owner decision |
| Enable/disable providers | D | D | D | — | config-declared, read-only | n/a | **Future** (config-as-code diff view, Kong lesson) |

## C. Models & deployments

| Feature | OmniRoute | 9Router | Portkey | Other references | SabiRoute now | Gap | Recommendation |
|---|---|---|---|---|---|---|---|
| Model catalogue | `models` S | `endpoint` S | Model Catalog D | LiteLLM Models+Endpoints D; Bifrost model-catalog I | split across `radar`, `tools`, `endpoints`, `routing` | **no single Models view** | **Add Models view** (logical model → deployments → provider → capability → price) |
| Logical model vs deployment | — | no deployment concept | D (virtual keys→catalog) | LiteLLM models vs deployments D | deployment table + combo chains | concept exists in data, not labelled | Label the two levels explicitly |
| Capabilities | — | `translator` D | — | — | `tools` view: Available vs Unknown | good; wire names only | Human-readable capability labels + keep unknown |
| Context window | — | `quota` D (tokens) | — | — | none shown | missing if not in radar | Show if payload exposes it; else backend extension |
| Pricing | `costs`/`pricing` S | `quota` cost estimation D | D | LiteLLM Price Data Sync D | `spend` view | window mismatch | Unify window with usage |
| Deployment health | `health` S | — | circuit breaker D | Bifrost circuit breaker (enterprise) I | `routing`/`radar` | duplicate views | One table, tabs |
| Configuration & testing | D | D | Configs JSON D | Kong file-based manager D | read-only | n/a | **Reject** UI editing |

## D. Routing & fallback

| Feature | OmniRoute | 9Router | Portkey | Other references | SabiRoute now | Gap | Recommendation |
|---|---|---|---|---|---|---|---|
| Named fallback chains | Combos O/S | Combos D | Configs `fallback` D | LiteLLM router settings U | `chains` (combo cascade) | read-only by design; no link to traces | Add link chains → filtered traces |
| Routing strategies | 22 claimed D | 3-tier smart D | fallback/loadbalance/conditional/canary D | — | deterministic policies (config) | no overview of active policy | Show active policy per logical model (Models view) |
| Why this route? | — | — | Status column (Fallback Active/Retry) D | Bifrost Stop Reason + fallback grouping D | raw `traces` columns (`candidates`, `attempts`, `capability_excluded`) | **not presented as explanation** | **Add request detail drawer + outcome column** (P1) |
| Cooldown visibility | cooldowns D | — | breaker D | — | `cooldowns` view | overlaps routing | tab in Routes workspace |
| Routing simulation / test | `chaos` O | — | D (Configs test?) | — | `compare` prints curl only | no UI run | **Owner decision** (metered write) |
| Routing explanation before sending | — | — | — | — | none | missing | P2 backend extension ("candidate pre-check") |

## E. Request logs / observability

| Feature | OmniRoute | 9Router | Portkey | Other references | SabiRoute now | Gap | Recommendation |
|---|---|---|---|---|---|---|---|
| Request list | `logs` S | `console-log` D | log feed D | Helicone Requests D; Bifrost DLL logs D | `traces` (50) | no export | Add CSV export (reuse tokens pattern) |
| Filters/search | `logs` S | debug mode D | metadata filters D | Helicone filters D; OpenRouter URL filters D | level/since/find + pause + cursor | good; state not in URL | Persist filters in URL (hash query) |
| Request detail view | — | full req/resp log D | raw req/resp panel D | Helicone Request Drawer D; Langfuse trace tree D | **none** | **missing** | **Drawer** (P1) |
| Fallback/retry visibility per row | — | — | Status column D | Bifrost group "1 fallback" D | columns only | missing | Outcome column: Served / Fallback (n hops) / Failed / Excluded |
| Trace/correlation IDs | S (MCP/A2A obs) | — | traceId/spanId D | Langfuse trace tree D | request id (implicit) | no copy/link | Copyable request id + deep link `#traces/<id>` |
| Streaming info | — | — | D | — | not shown | missing | Show if payload has it |
| Retention/export | `log-export` S | export D | plan-based D | D | ring buffer | n/a | State capacity (payload `capacity: 500`) visibly |
| Content privacy | — | stores payloads D | raw panel D | D | "content: None" — routes only | **strength** | Preserve and state on the drawer |

## F. Health & reliability

| Feature | OmniRoute | 9Router | Portkey | Other references | SabiRoute now | Gap | Recommendation |
|---|---|---|---|---|---|---|---|
| Health summary | `health` S | filter D | circuit breaker D | no product has uptime page | `routing`/`radar` | overlap | Consolidate |
| Failure rates | D | — | Errors tab D | Langfuse dashboards M | `errors`, `routing` Fail counts | no trend | Add per-deployment fail trend (P2) |
| Cooldown / breaker state | breaker D | — | breaker config D | Bifrost breaker (ent.) I | `cooldowns` | good | Preserve; move under Routes |
| Recovery visibility | D | — | D | — | cooldown "Hold" column | no explicit history | P2 if backend records recovery |
| Incident visibility | — | — | Alerts U | Helicone Alerts D | none | missing | P3 (local: no notification channel) |
| Health-check configuration | `settings/resilience` S | — | breaker D | — | ADR: passive cooldown only | n/a | **Reject** (Phase 06 closed) |

## G. Usage & analytics

| Feature | OmniRoute | 9Router | Portkey | Other references | SabiRoute now | Gap | Recommendation |
|---|---|---|---|---|---|---|---|
| Request volume over time | `analytics` S | `usage` S | D | OpenRouter Trends D | `tokens` daily chart | only on tokens | Share chart component across lat/err |
| Tokens in/out breakdown | D | `quota` token count D | D | OpenRouter D | `tokens` table | in/out split U in payload | Show if present |
| Cost analytics | `costs` S | cost estimation D | D | OpenRouter spend/cache D | `spend` | window differs | unify window; export |
| Latency trends | — | — | D | LiteLLM TTFT D | `latency` avg table | no p50/p95, no trend | P2 |
| Success/failure rates | D | — | Errors tab D | — | `overview`, `errors` | no rate over time | P2 |
| Time range | — | quota reset windows D | plan retention D | OpenRouter filters D | only `tokens` | missing elsewhere | **Global window** (7d/30d/all + from/to) on usage-family views |
| Group-by / dimensions | — | — | metadata group D | OpenRouter Explore D | none | missing | P2: group tokens/cost by model or provider |
| Saved views / URL state | — | — | shareable log URL D | OpenRouter | hash only | missing | P3 |
| Export | `log-export` S | export D | D (plan-based) | OpenRouter CSV/PDF D | CSV on `tokens` only | expand | Add CSV to spend/traces |

## H. API keys & access

| Feature | OmniRoute | 9Router | Portkey | Other references | SabiRoute now | Gap | Recommendation |
|---|---|---|---|---|---|---|---|
| Key inventory | `api-manager` S | editor D | D | LiteLLM Virtual Keys D | `keys` | good | Preserve |
| Create / rotate / revoke | D | pause/resume D | D | LiteLLM D | backend exists, UI absent (TBR-14 default-off) | scoped | **Do not widen** without owner scope review |
| Last used | D | D | D | OpenRouter D | none U | missing | Show if record has it |
| Allowed models | D | model scope D | allowlist D | — | `keys` "Model allowlists" | good | Preserve |
| Per-key usage | D | D | D | LiteLLM spend D | none | read endpoint exists | **P2 read-only display** |
| Audit visibility | `audit` S | — | D | Langfuse D | `/admin/audit` exists, not shown | missing | P3 |

## I. Budgets & limits

| Feature | OmniRoute | 9Router | Portkey | Other references | SabiRoute now | Gap | Recommendation |
|---|---|---|---|---|---|---|---|
| Budget display | `limits`/`quota` S | per-key limits D | budgets D | LiteLLM budgets D; OpenRouter per-key limit D | none | read endpoints exist | **P2 read-only budget column** |
| Remaining budget / thresholds | D | "budget limit" triggers tier fallback D | D | Helicone alerts D | none | missing | read-only; writes stay TBR-14 |
| Rate-limit display | — | — | D | — | none | read endpoint exists | P2 |
| Workspace/account budget | team cost centers D | — | D | — | Phase 60 (Cloud) | out of scope | **Reject for self-hosted** |
| Cloud billing/checkout | — | — | D | — | Phase 59 (Cloud) | out of scope | **Reject for self-hosted** |

## J. Playground & developer workflows

| Feature | OmniRoute | 9Router | Portkey | Other references | SabiRoute now | Gap | Recommendation |
|---|---|---|---|---|---|---|---|
| Test call | `playground` S | `basic-chat` S | Prompt Playground D | LiteLLM Playground D; Langfuse M | `playground` — off by default (TBR-17) | gated | Keep default-off; P3 UX only when enabled |
| Model compare | — | — | side-by-side D | LiteLLM Model Compare (TTFT/tok/lat/cost) D | `compare` prints curl | no in-UI run | **Owner decision** |
| Copyable code | — | — | D | LiteLLM D | curl printed in `compare` | partial | P2: copy button |
| Streaming display | — | — | D | — | none | missing | P3 if playground enabled |
| From trace → re-run | — | — | Replay D | Langfuse "Add to Playground" M | none | missing | **Owner decision** (metered write) |

## K. Settings & configuration

| Feature | OmniRoute | 9Router | Portkey | Other references | SabiRoute now | Gap | Recommendation |
|---|---|---|---|---|---|---|---|
| Runtime flags display | `settings/feature-flags` S | D | — | — | `flags` | good | Preserve |
| Config source visibility | `settings/*` 14 pages S | `settings` S | Configs JSON D | Kong file-based manager D | none (except flags/endpoints) | missing | P2 **config-summary read** (non-secret keys, variable names only) |
| Theme | `settings/appearance` S | restyle D | — | — | follows OS only | no manual toggle | P3 toggle (persisted) |
| Auth settings | `settings/security` S | D | SSO/SCIM D | — | env only | n/a | **Reject** |
| Logging/privacy/retention | D | logs D | retention D | — | fixed ring buffer, `content: None` | no display of capacity | Show capacity (trivial) |
| Dangerous settings | — | — | guardrails D | — | none | **strength** | **Reject** any new write surface without scope review |

## L. Design quality

| Aspect | Competitors | SabiRoute now | Verdict |
|---|---|---|---|
| Identity | OmniRoute dense panel; 9Router liquid-glass; Portkey/Helicone SaaS white | Dark instrument panel, lime accent, mono numerals, as-of stamps, verdict sentence | **Distinctive — keep, refine** |
| Information density | High in OmniRoute/Portkey logs | High | Keep density, cut duplication |
| Contrast | n/a | AA everywhere; text-3 at 4.72 has little headroom | Bump `--text-3` on dark to ≥5.0:1 |
| Accessibility | Unknown for competitors | 18/18 tree checks; keyboard map; reduced motion | **Strength — preserve, extend to drawer/table** |
| Motion | 9Router restyle; Langfuse M | restrained; honours reduced-motion | Keep |
| Responsive | SaaS dashboards responsive; OmniRoute mobile U | ≤900 px stacks all 21 nav links above content (390 px: ~1560 px before content) | **Fix (P1)** |
| States | Competitors generally opaque about unknown | Honest: unobserved ≠ healthy, unknown price = —, stale marked | **Signature strength — preserve** |

## Evidence quality summary

| Product | Best evidence | Weakest | Net confidence |
|---|---|---|---|
| OmniRoute | OBSERVED owner capture 2026-12-04 (103 routes, 9 groups) + SOURCE route folders | visual detail and current version not re-observed | High for feature existence, medium for UX |
| 9Router | SOURCE route folders + DOCUMENTED changelog/README | no screenshot inspected; home page content unknown | Medium |
| Portkey | DOCUMENTED docs with embedded screenshots | dashboard requires login; plan gating uncertain | Medium-High for features |
| LiteLLM | DOCUMENTED official UI docs | overview/routing screens unverified | Medium |
| OpenRouter | DOCUMENTED activity docs | most dashboard screens unverified | Medium |
| Helicone | DOCUMENTED docs | drawer contents unverified | Medium |
| Langfuse | DEMONSTRATED trace/playground screenshots | fallback/health not found | Medium-High |
| Bifrost | DOCUMENTED logs + SOURCE route folders | tab names/playground unverified | Medium |
| Kong | DOCUMENTED AI Manager | logs/health in-UI unverified | Medium |
