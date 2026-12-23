# SABIROUTE PHASE 15 — DASHBOARD PRODUCT VISION

- **Date:** 2026-12-21 · Status: **proposed** (owner approval required; no implementation authorised)
- **Tagline:** *SabiRoute decides. LiteLLM executes. Evidence guides the path.*

## 1. The sentence

> **SabiRoute Console is the instrument panel of a local gateway that shows its work: what it can route, what it just routed, why, and what remains unknown — with no invented readings and no writes unless the operator has switched them on.**

The console's job is not to be a provider marketplace, a SaaS analytics suite, or a config editor. Its job is to answer, in order:

1. **Is the gateway healthy right now?** (overview verdict)
2. **What can it route, to whom, at what price, with what capability?** (Models / Routes)
3. **What did it just do, and why?** (Traces + request detail)
4. **What has it consumed?** (Tokens / Spend)
5. **What is configured and what is gated off?** (Keys, Flags, Endpoints, Plugins, Playground)

Every other view is either a tab of one of these or a developer artifact that belongs behind a "Developer" entry (Protocol, Webhooks, Compare, Seats, Plugins).

## 2. What competitors taught us — and what we refuse to copy

| Take | Refuse |
|---|---|
| Request detail as a **drawer** (Helicone, Portkey, Langfuse, Bifrost) | 100-route dashboards (OmniRoute 103) — breadth dilutes the operator story |
| A single **Outcome** column per request ("Served · Fallback ×1 · Failed") (Portkey Status, Bifrost Stop Reason) | Provider OAuth / credential editing in a local UI — secrets stay in env |
| **Time window + CSV export** on every usage view (OpenRouter, LiteLLM) | Semantic-cache and guardrail governance consoles (managed-enterprise) |
| **URL-persisted filters** (OpenRouter) | Uptime/incident pages — state + last observation is the honest local model |
| **Model compare with TTFT / tokens / latency / cost** (LiteLLM) | Trace trees/spans — SabiRoute's record is one request with attempts |
| **Config-as-code visibility** without editing (Kong AI Manager) | Playground-as-default — stays metered and default-off (TBR-17) |
| **Group-by dimensions** (OpenRouter Explore) | Cloud billing/checkout (Phases 58–61) |

## 3. SabiRoute-native principles (non-negotiable)

1. **Evidence first.** Unknown is a display value (em dash, "unobserved", "unknown"), never a fabricated 0 or green dot.
2. **Explain the decision.** Every request row can open a drawer that names the candidates, what excluded each, which deployment served it, and whether a fallback occurred.
3. **Read-only unless switched on.** Write controls are absent until the relevant flag is enabled; commands are shown, never silently executed.
4. **One concept, one place.** Routes data lives in one workspace with tabs; usage data shares one time window.
5. **Local speed, zero dependencies.** Vanilla JS/CSS, inline SVG charts, no build step, no external fonts.
6. **Accessible by construction.** The 18/18 a11y-tree bar is a regression floor, not a target; new surfaces add checks.
7. **Honest navigation.** No build-phase labels ("Tier A") in the UI. Group by what the operator is trying to do.

## 4. Information architecture (recommended)

```
OVERVIEW                  overview (verdict, topology, recent, daily)

TRAFFIC                   requests   (was traces; list + detail drawer)
                          errors     (classified failures → filtered requests)
                          latency    (avg + p50/p95 when available, trend)

ROUTES                    routes     (one workspace, tabs:)
                            · By deployment  (was routing)
                            · Radar          (was radar)
                            · By provider    (was providers)
                            · Cooldowns      (was cooldowns)
                            · Chains         (was chains)
                            · Capabilities   (was tools)
                          models     (NEW — logical model → deployments → provider → capability → price)

USAGE                     tokens     (window + chart + CSV)
                          spend      (same window + CSV)

ACCESS                    keys       (inventory + read-only budget/rate-limit)
                          endpoints  (per-protocol aliases)

CONFIGURATION             flags      (restart-scoped register)
                          playground (flag-gated; TBR-17)
                          seats*     (flag-gated; FS-014)
                          plugins*   (flag-gated — same gate as seats)

DEVELOPER                 protocol   (translation score)
                          webhooks   (event delivery)
                          compare    (parallel branches; curl + owner-approved run)
```

`*` shown only when their server flag is on. All existing hash routes (`#routing`, `#radar`, …) keep working — the old ids redirect to their new tab (`#routes?tab=radar`) so bookmarks and tests do not break.

**Why it improves the product:** 21 flat entries become 6 top-level groups and 12 primary destinations; "Routing", "Radar", "Providers", "Cooldowns", "Capabilities" stop being five separate doors to one dataset; the two genuinely new surfaces (Models, request detail) get room.

## 5. Page hierarchy and home layout

**Overview (home)** — unchanged spirit, tightened:
1. Verdict sentence + as-of (the answer).
2. Topology hero (routes as nodes: serving / held / failing / unobserved) + filter (All · Serving · Needs attention) + detail strip.
3. Recent requests (10) — each row now opens the request drawer inline.
4. Two-column row: Requests per day (chart, window selector) | Quick start.
5. Compact strips: Errors by class · Tokens by model · Active cooldowns (only when non-empty).

**Page hierarchy rule:** Overview → domain list → row → detail. Detail never lives on a new page; it is a drawer or a drawer-like panel (`aria-modal` only for destructive confirmations, which do not exist today).

## 6. Design direction

- **Identity:** keep the dark "instrument panel" (canvas #0A0A0A, panel #151513, lime #C8FF7A accent, mono numerals, as-of stamps, one-sentence verdict). It is visually distinct from the white SaaS dashboards and communicates evidence-honesty.
- **Typography:** system UI for prose; monospace tabular numerals for every metric; no new fonts.
- **Colour:** semantic tokens only (ok, warn, bad, unknown, accent) — never colour alone; every state has a word and a symbol. Lift `--text-3` on dark from `#82827A` (4.72:1) to ≈`#8E8E86` (≥5:1) so secondary text clears AA with headroom.
- **Components:** Panel (title · as-of · body · empty/error slot), DataTable (sticky header, keyboard row focus, sortable numeric columns, row action = open), Drawer (detail), Pill/Filter (segmented), Sparkline/Bars (inline SVG), Stat (label · value · qualifier), Legend (state vocabulary), Banner (verdict / failure), Tag (flag state: On · Off · Requires restructure).
- **Interaction conventions:** click a row → drawer; `Esc` closes drawer; `/` focuses search; state vocabulary is identical across views; every panel has one freshness stamp; every empty state names the reason (unobserved / none yet / gated off / unreachable).
- **Notifications:** topbar failure chip names the endpoint; no toast for poll failures (toast only for operator actions). "Need attention" = routes with `status` failing/held **plus** unreachable reads — never a 404 route that is gated off.
- **Responsive:** one breakpoint system (1024 / 900 / 640). Below 900 px the rail becomes a slide-over menu opened by a top-bar button (with the current view name as the button label) — the stage starts at the top of the screen.
- **Theme:** OS-follow light/dark as today; optional manual toggle later (localStorage), never required.

## 7. What SabiRoute should become (one year view)

An operator opens the console during an incident: the verdict says *Degraded*, the topology shows one held deployment; they click it, see the cooldown reason and last error class; they open Traces filtered to `error`, open the failing request, read "policy chose A, excluded B (capability: no tool_use), A timed out after 30 s, fallback to C served in 2.1 s"; they copy the request id into an issue. No prompt or completion was ever stored. Every number had an as-of stamp. No setting was changed from the browser.

That is the product: **legible routing, honest evidence, calm operations.**
