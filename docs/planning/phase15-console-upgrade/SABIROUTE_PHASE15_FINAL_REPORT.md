# SABIROUTE PHASE 15 — CONSOLIDATED FINAL REPORT

**Dashboard competitor research → current-dashboard audit → product synthesis → implementation blueprint**
Date: 2026-12-21 · For: CHEF_P · Status: **research complete, implementation NOT authorised, repository unchanged**

---

## 1. Executive summary

- The current Phase 15 console (21 views, read-only, 15 s poll, 18/18 accessibility checks, 75 + 14 tests passing) is **evidence-honest and visually distinctive**, and it is **harder to navigate and less operationally useful than its own data allows**.
- **One live defect:** `plugins` polls an unmounted route, so a default install shows "Poll failing", "1 of 22 admin reads failed" and blanks the overview's "need attention" count.
- **The highest-value gap is a presentation gap:** SabiRoute already records `candidates`, `attempts`, `capability_excluded` and `content: None` in the request log; there is no per-request detail view showing why a deployment was chosen.
- **Competitors** (OmniRoute, 9Router, Portkey; LiteLLM, OpenRouter, Helicone, Langfuse, Bifrost, Kong) confirm the highest-leverage conventions: request-status vocabulary, request drawer, time window + export, URL-persisted filters, model compare with TTFT/tokens/latency/cost. None exposes routing explanation the way SabiRoute can (or provider uptime pages).
- **Recommendation:** fix the P0, add a request-detail drawer and a Models view, regroup navigation by operator question (with a tabbed Routes workspace and alias hashes), fix mobile nav, share the window/export, add read-only key numbers and provider credential status. Refuse credentials/config editing, billing, RBAC, new write surfaces.

## 2. Methodology

| Step | What was done | Evidence label |
|---|---|---|
| Competitor discovery | Official repos/sites/versions via web research (3 parallel lanes); dashboard route directories from public source; docs screenshots noted not inspected; reconciled with owner's 2026-12-04 OmniRoute capture | DOCUMENTED / SOURCE-VERIFIED / OBSERVED (one capture only) |
| Current-dashboard audit | Source inspection of `web/dashboard/*` (5,667-line JS, 2,007-line CSS, 41-line HTML) and backend admin/serving code; live seeded harness on `127.0.0.1:8099` against a throwaway Postgres 17 database migrated with `python -m sabiroute.migrate`; headless Chrome CDP capture of all 21 views + light + 390 px; `phase15_a11y_tree_verify.mjs` 18/18; 89 dashboard tests | VERIFIED BY INSPECTION + VERIFIED BY RUNTIME |
| Comparison | 12 domains × 9 products; positive mark requires D/M/S/O | — |
| Synthesis | SabiRoute-native vision grounded in existing reads; each recommendation has page purpose, data source, states, accessibility, security, acceptance | — |

Restrictions honoured: no dashboard/backend/spec/`PHASE_MAP.md` edit, no flag enabled (`console.writes_enabled` false, `cloud_account.enabled` untouched), no branch/merge/push, no repo files added (capture moved outside the repo), no competitor login or access bypass.

## 3. Competitor findings (condensed; full detail in `COMPETITOR_RESEARCH.md`)

| Product | Version / date | Evidence strength | Standout | Not verified |
|---|---|---|---|---|
| OmniRoute | v3.8.55 pub. 2026-12-06; 2026-12-04 capture = 3.8.54 (103 routes, 9 groups) | OBSERVED (04 capture) + SOURCE | combos, health, costs, radar, 22 strategies, 541 providers claimed | current visuals; 103 (obs) vs 57+14 folders (src) |
| 9Router | v0.6.3 (2026-12-15) | SOURCE + DOCUMENTED | 16 folders; inline per-key editor (pause/scope/limits/expiry); combos 3-tier | no screenshot inspected; homepage unknown |
| Portkey | docs: "now PRISMA AIRS AI Gateway"; MIT OSS gateway | DOCUMENTED | Configs JSON; **Status column (Fallback Active/Retry/Cache Hit)**; shareable log URL; traces; metadata group-by | live dashboard; plan gating partly inferred; provider counts contradictory |
| LiteLLM UI | v1.114.2 (2026-12-19) | DOCUMENTED | Model Compare up to 3 models with **TTFT/tokens/latency/cost** per panel | overview/health; routing screens |
| OpenRouter | no version | DOCUMENTED / DEMONSTRATED | Activity Explore: metric × 2 group-bys, savable; URL-persisted filters; CSV/PDF | most dashboard screens |
| Helicone | Apache-2.0 | DOCUMENTED / DEMONSTRATED | **Request Drawer**; sessions hierarchy; alerts with percentiles | drawer contents; health |
| Langfuse | v4.101.0 (2026-12-17) | DEMONSTRATED / DOCUMENTED | trace view (tree/timeline); "Add to Playground" from trace | fallback routing; health |
| Bifrost | ent-v2.9.2-base (2026-12-18) | DOCUMENTED / INFERRED | LLM logs with **Group ("1 fallback")** and **Stop Reason** column | tab names; playground |
| Kong AI Gateway | AI Gateway 2.x | DOCUMENTED / INFERRED | AI Manager: local file-based config UI, no cluster/internet | in-UI logs/health/analytics |

**Additional products were included because:** LiteLLM = closest self-hosted analogue with an admin UI; OpenRouter = best usage-analytics UI; Helicone = request-level debugging surface; Langfuse = trace-first observability; Bifrost = in-process UI on an OSS gateway; Kong = config-as-code control plane.

## 4. Evidence and confidence assessment

| Claim class | Confidence |
|---|---|
| SabiRoute current UI behaviour (live defect, navigation, responsive, a11y, tests) | **High** — observed on a running harness |
| SabiRoute backend data available for explanation (definitions, fields) | Medium-high — `definitions` read from live payload; row contents to be confirmed with a seeded fixture before the drawer is built |
| Competitor feature existence | Medium-high — official docs plus source listing |
| Competitor UX quality | Low-medium — no live dashboards inspected; only the 2026-12-04 OmniRoute capture is OBSERVED |
| Competitor "absence" (`—`) | Low as proof; used only as "not found in this survey" |

## 5. Current SabiRoute Phase 15 audit (full detail in `CURRENT_DASHBOARD_AUDIT.md`)

| | Count / fact |
|---|---|
| Views declared | 21 (`seats` flag-gated; `plugins` reachable but polling a 404) |
| Navigation | 3 group labels: CONSOLE, OBSERVE, TIER A (16 items) |
| Admin reads polled | 22 (+ daily-usage window read) |
| Writes | none by default (absent, not disabled); `writes_enabled:false`, `playground_enabled:false`, `seat_dashboard_enabled:false` |
| Accessibility | 18/18 automated checks pass |
| Tests | `test_phase15_dashboard_static.py` + `test_phase15_dashboard_serving.py` 75 passed; `test_phase15_console_routing_table.py` 14 passed |
| Live capture | 21 views, 0 console errors, `live-report.json`, 25 screenshots |

**Inventory (one line each):** overview (verdict + 8 panels), routing (deployment table), latency (avg table), errors (class table), tokens (daily chart, window all/7d/30d, CSV), chains (combo cascade), traces (requests 50, level/since/find/pause/cursor, auto-scroll), spend (pricing + cost by deployment), cooldowns (routing/health), protocol (translation scenarios), webhooks (delivery), keys (inventory, allowlists), endpoints (aliases), compare (prints curl), radar (every deployment + concurrency gates), providers (grouped radar), flags (restart-scoped register), tools (capability × deployment, available vs unknown), playground (flag-gated), seats (flag-gated), plugins (404 poll defect).

## 6. Existing dashboard strengths (preserve)

Evidence-honest semantics (unobserved ≠ healthy, unknown price `—`, as-of stamps, `readLive` verdict vs `readDisplay` stale-with-as-of); verdict-first overview with topology hero; read-only posture with printed commands; accessibility engineering; zero external dependencies; pause-on-hidden polling and single-cycle discipline; `content: None` routing-trace privacy statement.

## 7. Existing dashboard weaknesses

| Severity | Weakness | Evidence |
|---|---|---|
| **P0** | `plugins` polls `/dashboard/plugins` though mounted only with seat-dashboard flag; default console reads "Poll failing" and blanks "need attention" | live, every view |
| P1 | Navigation uses build-phase labels; routing data in 5 views; traffic in 3; no cross-links | live nav + views |
| P1 | No request detail / routing explanation surface; traces are a flat table | live + source |
| P1 | ≤900 px rail stacks above content (390 px: ~1,560 px before "Overview") | live 390 px capture |
| P1 | No Models view (logical model → deployment → provider → price → capability) | live + source |
| P2 | Window/export only on `tokens`; latency avg only; spend window basis differs | live + payload |
| P2 | Keys/budgets read-only shallow despite read endpoints | source + live |
| P2 | Providers lack credential/config status | source + live |
| P2 | `--text-3` 4.72:1 on dark (little AA headroom) | computed |
| P2 | Unverified: populated Keys view, seeded trace rows | not seeded in harness |

## 8. Feature comparison matrix

See `SABIROUTE_PHASE15_COMPETITOR_COMPARISON.md` — sections A–L (overview, providers, models/deployments, routing/fallback, logs, health, usage, keys, budgets, playground, settings, design), each row carrying competitor evidence labels plus the SabiRoute state, gap and recommendation.

## 9. Detailed gap analysis

See `SABIROUTE_PHASE15_DASHBOARD_GAP_ANALYSIS.md` — every feature classified 1–9 (existing satisfactory … owner decision), ranked gap list, quick wins, explicit rejections (credentials, config editing, billing, RBAC, active health checker, uptime charts, trace trees, new writes).

## 10. Recommended SabiRoute dashboard vision

See `SABIROUTE_PHASE15_DASHBOARD_PRODUCT_VISION.md`: **the instrument panel of a local gateway that shows its work.** Five questions in order (healthy? what can it route? what did it do and why? what has it consumed? what is configured/gated?). Seven non-negotiable principles. What to take/refuse from competitors.

## 11. Proposed navigation and information architecture

See `SABIROUTE_PHASE15_DASHBOARD_DESIGN_SPEC.md` §1: **Overview · Traffic (Requests, Errors, Latency) · Routes (Routes workspace with 6 tabs, Models) · Usage (Tokens, Spend) · Access (Keys, Endpoints) · Configuration (Flags, Playground*, Seats*, Plugins*) · Developer (Protocol, Webhooks, Compare)** — every legacy hash resolves via alias.

## 12. Page-by-page design specifications

See `DESIGN_SPEC.md` §3.1–3.15: for each page — purpose, tasks, data, API, layout/wireframe, interactions, loading/empty/error/permission states, responsive, accessibility, security, acceptance. New: Models, Requests drawer, Routes workspace, Configuration summary.

## 13. Design system recommendations

See `DESIGN_SPEC.md` §2 and `PRODUCT_VISION.md` §6: keep identity; semantic state tokens with word+symbol; Panel/DataTable/Drawer/Pill/Sparkline-Bars/Stat/Legend/Banner/Tag components; sticky headers, row focus ring, `aria-sort`; lift `--text-3` to ≥5:1; breakpoints 1024/900/640; slide-over rail; reduced-motion; inline SVG only.

## 14. Phase reconciliation

| Recommendation | Maps to | Type |
|---|---|---|
| WP-01 plugins gate | 15 | defect fix |
| WP-02 nav regroup; WP-03 Models (UI); WP-04 drawer; WP-05 mobile; WP-06; WP-10 | 15 | improvement |
| observability extras (window on latency/costs, percentiles) | 07 + 15 | cross-phase |
| key budget/rate-limit read-only, provider credential status | 09/10/17 + 15 | cross-phase |
| Models read model / config summary read / latency percentiles | backend phases 03/11, 17, 07 | backend extension |
| Playground/Compare depth | 15 within TBR-17, TBR-18 A7 | owner-gated |
| Billing/budgets/account plane | 58–61 | out of scope for self-hosted UI |

No new phase numbers; `PHASE_MAP.md` untouched. New slice suggested: **TBR-19**.

## 15. Implementation work packages

See `SABIROUTE_PHASE15_IMPLEMENTATION_BLUEPRINT.md`: WP-01…WP-11 with files, API dependencies, backend changes, flags, tests, phase mapping, complexity and value. Backend summary: optional `/admin/models` read, `/admin/config/summary` allowlist read, `/admin/latency` percentiles, `/admin/costs` window, optional `plugins_enabled` in `/admin/console`. No migrations.

## 16. Security and governance review

| Item | Position |
|---|---|
| `console.writes_enabled` | stays default-off; no route enabled; write controls absent by design (TBR-14) |
| `cloud_account.enabled` | untouched; Cloud-only features (billing, workspace budgets, RBAC) explicitly out of the self-hosted console |
| New reads | admin-authenticated GETs only; `/admin/config/summary` allowlist (env-var **names** + set/empty, never values; CLAUDE.md §9) |
| Secrets | never displayed, logged or put in URLs; key material never re-shown |
| New write routes | none proposed; Playground/Compare runner would need separate owner approval |
| Data exposure | `content: None` preserved and stated in drawer |
| Protected paths | none touched; capture moved out of the repo |
| Register law | append-only; TBR-19 row required before any code |

## 17. QA and acceptance strategy

Per wave (roadmap §"Acceptance gates"): pytest on touched files + 75 baseline dashboard tests; `ruff` and `mypy src`; default-config live harness **0 failed reads**; a11y ≥ 18/18 plus A17–A22 for new surfaces; screenshots 1440 dark/light and 390 px; no protected path or flag changed. Add a seeded request-log fixture to `phase15_browser_verify.py` so Traces and the drawer are observed with data.

## 18. Prioritised upgrade roadmap

See `SABIROUTE_PHASE15_DASHBOARD_UPGRADE_ROADMAP.md`: Wave 1 (P0 fix, mobile, spend label) → Wave 2 (drawer, Models) → Wave 3 (nav regroup, visual consistency) → Wave 4 (keys depth, provider config status, latency percentiles) → owner-gated WP-11.

## 19. Owner decisions required

See `SABIROUTE_PHASE15_DASHBOARD_OWNER_APPROVAL_BRIEF.md` §3: D1 register slice TBR-19; D2 WP-01 as immediate fix; D3 backend Models read vs JS join; D4 config-summary allowlist read; D5 latency percentiles; D6 playground/compare depth; D7 where deliverables are committed after approval.

## 20. What must not be built yet

- Anything in WP-01…WP-11 **before** the owner's approval and a register row.
- Credential or provider management in the UI; any config editing from the browser.
- Any new write route; enabling `console.writes_enabled`, `cloud_account.enabled`, `playground` by default.
- Cloud billing, checkout, workspace budgets, RBAC/SSO, guardrail governance in the self-hosted console.
- Active health checker or health-check configuration (Phase 06 closed).
- Uptime charts, incident pages, trace trees.
- Any change to `PHASE_MAP.md`, accepted specs, protected paths, `uv.lock`.
- Copying competitor assets or UI.

---

**SabiRoute decides. LiteLLM executes. Evidence guides the path.**
