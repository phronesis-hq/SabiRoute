# SABIROUTE PHASE 15 — OWNER APPROVAL BRIEF

- **Date:** 2026-12-21 · **For:** CHEF_P · **Status:** no implementation authorised; nothing in the repository changed
- **Deliverables folder:** `/Users/airm2/My ML Hub/SABIROUTE_PHASE15_UPGRADE_2026-12-21/` (outside the repo; destination on approval)

## 1. What the investigation found (one paragraph each)

**Current console (live, seeded harness, main `d69e799`).** 21 views, 22 admin reads, 15 s poll, read-only by default, 18/18 accessibility-tree checks, 75 + 14 dashboard tests pass. Its evidence discipline is the strongest of any product surveyed: unobserved ≠ healthy, unknown price = `—`, stale values keep their as-of, failure chips name the endpoint, no prompt/completion stored. **One live defect:** the `plugins` view polls `/dashboard/plugins` although that route is mounted only when the seat-dashboard flag is on; with default flags every view shows "Poll failing", "1 of 22 admin reads failed" and the overview's "need attention" count is blanked. Navigation still carries build labels ("Tier A" = 16 entries), routing data is spread over five views, there is no request-detail view, and below 900 px the whole rail stacks above the content.

**Competitors.** OmniRoute (v3.8.55, 103 routes at the 2026-12-04 capture) shows breadth without a legible decision story. 9Router (v0.6.3, 16 folders) is the lean counterweight. Portkey's strongest conventions are a per-request **Status** column (Fallback Active / Retry / Cache Hit) and a **log detail with a shareable URL**; its budgets, governance and semantic cache are managed-enterprise only. LiteLLM (v1.114.2) contributes model compare with TTFT/tokens/latency/cost. OpenRouter contributes the metric × group-by Explore builder and URL-persisted filters. Helicone contributes the request **drawer**. Langfuse and Bifrost contribute trace re-run and fallback grouping / Stop Reason. Kong AI Manager is the config-as-code, file-based local UI. No surveyed product exposes a provider uptime page.

**The gap that matters.** SabiRoute already records everything needed to explain a routing decision (`candidates`, `attempts`, `capability_excluded`, server-stamped definitions, `content: None`) and does not show it per request. That is the product promise ("SabiRoute decides. LiteLLM executes. Evidence guides the path.") and it is a presentation gap, not a data gap.

## 2. Recommended direction

1. **Fix the P0 first** — gate `plugins` like `seats` (WP-01, ~10 lines).
2. **Show the decision** — request-detail drawer + Outcome column + CSV export (WP-04).
3. **One Models view** — logical model → deployments → provider → capability → price (WP-03, with a small backend read).
4. **Regroup navigation around operator questions** — Overview / Traffic / Routes / Usage / Access / Configuration / Developer with a tabbed Routes workspace and alias hashes (WP-02).
5. **Mobile nav, window/export parity, read-only key numbers, provider credential status** (WP-05–08, WP-10).
6. Keep: read-only posture, absent-not-disabled writes, evidence semantics, dark instrument-panel identity, vanilla JS/no build step, accessibility bar.
7. Refuse for the self-hosted console: credential editing, config editing, billing, RBAC, upload/uptime pages, new write routes.

## 3. Decisions required from the owner

| # | Decision | Recommendation | Cost of the alternative |
|---|---|---|---|
| D1 | Approve a new append-only register slice (suggested **TBR-19**, "Phase 15 console upgrade") for Waves 1–4? | Yes — one row, same pattern as TBR-18 | Without a register row the work cannot start under the append-only law |
| D2 | WP-01 as an immediate corrective fix ahead of the slice? | Yes — it is a defect in shipped, accepted Phase 15 UI | Default console stays visually "failing" until Wave 1 |
| D3 | Logical-model grouping: backend read `/admin/models` vs JS join? | Backend read (one authoritative policy order) | JS join duplicates router policy in the client |
| D4 | Provider credential status read `/admin/config/summary` (env-var names + set/empty only)? | Yes, allowlist-only, security review | "Is this provider configured?" stays unanswerable in the console |
| D5 | Latency percentiles backend change? | Only if the tracker already stores samples; otherwise label "avg only" and defer | Extra backend work for a column that is honest today as "avg only" |
| D6 | Playground/Compare UI depth (WP-11) and trace → playground re-run? | Defer; needs separate scope review under TBR-17 / TBR-18 A7 | Metered writes need explicit scope |
| D7 | Where the nine deliverables live after approval? | `docs/planning/` (spec row) + `artifacts/phase15-upgrade-2026-12-21/` (evidence) | Keeping them outside the repo leaves them unversioned |

## 4. What was verified vs not

- **VERIFIED BY RUNTIME:** live harness 21 views rendered, 0 console errors; `plugins` 404 on default flags; a11y 18/18; dashboard tests 75 + 14 pass; `/admin/console` flags all false; 401 unauthenticated.
- **VERIFIED BY INSPECTION:** console architecture, endpoint map, CSS breakpoints, colour token contrast (text-3 4.72:1 on dark), gating code paths in `main.py` / `seat_dashboard.py` / `agent_admin.py`.
- **NOT VERIFIED:** rendered populated Keys view (no key seeded), rendered trace rows / drawer candidates (no telemetry seeded in the harness), light-theme pixel review beyond the captured screenshot, competitor live UIs (public docs/source only; the only OBSERVED competitor is the owner's 2026-12-04 OmniRoute capture).

## 5. Evidence files
`SABIROUTE_PHASE15_COMPETITOR_RESEARCH.md` · `SABIROUTE_PHASE15_CURRENT_DASHBOARD_AUDIT.md` · `SABIROUTE_PHASE15_COMPETITOR_COMPARISON.md` · `SABIROUTE_PHASE15_DASHBOARD_GAP_ANALYSIS.md` · `SABIROUTE_PHASE15_DASHBOARD_PRODUCT_VISION.md` · `SABIROUTE_PHASE15_DASHBOARD_DESIGN_SPEC.md` · `SABIROUTE_PHASE15_IMPLEMENTATION_BLUEPRINT.md` · `SABIROUTE_PHASE15_DASHBOARD_UPGRADE_ROADMAP.md` · `shots/` (25 PNG) · `shots/live-report.json` · `a11y-tree-live-run.json` · `live-capture.mjs`
