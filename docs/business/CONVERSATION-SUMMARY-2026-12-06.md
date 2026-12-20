# Conversation summary — strategic advisory session, 2026-12-05 → 2026-12-06

**Purpose:** a single record of what was decided, built, verified, and left open in this session.
**Companion:** `D11-architecture-and-workflow-explained.md` (plain-language explanation of the architecture and workflow).

---

## 1. How the session began

CHEF_P appointed Claude as SabiRoute Chief Business Strategy Advisor, Future Architecture Director and Growth
Architect, with ten deliverables requested before any agents or skills were created. The first question put to the
owner — "who is the first paying customer" — was answered as:

- Target: teams that need self-hosted control; African and global developers as a beachhead.
- They pay for routing/governance; convenience is free.
- One standard currency converted at checkout, affordable across regions; Paystack realistically available.
- No foreign payment rails assumed yet; adoption first, revenue later from managed hosting.

---

## 2. Research and decisions

**D3 — competitive assessment.** OpenRouter sells liquidity (0% token markup, 5.5%/8% credit fee, 5% BYOK past
$25k/month, Enterprise contracts). BrewKeg sells money access (naira, non-expiring credits, one-command Claude
Code/Codex setup). Neither sells governance. Recommendation: follow OpenRouter's *product design*, BrewKeg's
*payment pragmatism*, neither's business model; monetise the control plane BYOK-first. Real competitors for
Self-Host are LiteLLM proxy and OmniRoute (~89k stars per `SCOPE_v1.md`).

**D4 — production technology.** Python through Phase 20 for both products; TypeScript frontend only; no Go/Rust
absent measured triggers. Seven founder questions answered. Six migration triggers defined and ranked F > E >
B > A > C > D. Premature migration cost: 3–6 months plus loss of live-verified evidence.

**Owner accepted all D4 recommendations**, including the three follow-ups:
- O1: fold the engine envelope into FS-002 as an acceptance criterion, with the import-boundary test now.
- O2: timebox the load test to one day, implement before Phase 05 evidence.
- O3: amend D-01 to name Cloud as a second product, leave D-05 untouched, add D-09 deferring the open-core line.

---

## 3. Work actually landed

| Artefact | Verification |
|---|---|
| `tests/test_engine_boundary_imports.py` | 3 passed by owner with `uv run pytest`; negative control fires |
| `scripts/mock_provider.py` | Verified by runtime here: 5 SSE frames, `[DONE]`, buffered usage |
| `scripts/loadtest_stream.py` | Compiles; later hardened with status histogram and cause map |
| `docs/planning/ADR-002_performance_language_and_engine_boundary.md` | Proposed — owner edits status line |
| `docs/planning/AMENDMENT-2026-12-05_D01_cloud_second_product.md` | Proposed — owner edits status line |
| `docs/business/D01, D02, D03, D04, D04a–c, D05, D06, D08, D09, D10, D11, D12, README, QUICKSTART-PROMPT` | Written; all untracked, uncommitted |
| `config/litellm-mock.yaml`, `config/sabiroute-mock.yaml`, `config/mock-routes/mock.yaml` | Local-only D04c configs; YAML parsed; keep uncommitted |
| `docs/business/CONVERSATION-SUMMARY-2026-12-06.md` | This file |

Nothing committed or pushed. No protected path touched. `APPROVALS.md` and status lines untouched by Claude.
All artefacts sit at their correct project-root-relative paths: business docs in `docs/business/`, local test config in
`config/`, harness scripts in `scripts/`, boundary test in `tests/`.

---

## 4. Live debugging session — load-test setup

A long sequence of environment errors was diagnosed before any code was changed, following CLAUDE.md §4:

| Error | Cause | Outcome |
|---|---|---|
| `Address already in use` on 8081 and 8000 | Stale processes | Killed PID 30470 |
| `zsh: no such file or directory: dev` | `<dev key>` read as input redirection | Quote the key |
| `unrecognized arguments: # tty 1` | zsh `interactive_comments` off | One command per line |
| `lsof status error on tcp:8081` | Wrong `-i` syntax | `-i tcp:8000 -i tcp:8081` |
| All requests failed, `errors: []` | Harness discarded status codes | Added `status_counts` + systemic-failure abort |
| `GET /health/liveliness → 404` | Invented route by Claude | Public route is `/health` (`api/health.py:14`) |
| 401 ×50 with `sk-…` key | Wrong key **type** — requires `^sr_live_…$` | Client key issued via admin API |
| Admin `Invalid bearer credential` | Export from `.env` concatenated two lines (135 chars vs 67) | `grep -m1` |
| Still 401 after 67-char export | python-dotenv keeps **last** duplicate, not first (`main.py:314`) | `grep … | tail -1` — succeeded |
| No traffic to mock | SabiRoute → LiteLLM proxy on **:4000** → provider; mock was at :8081 | D04c runbook written |

Also discovered: `.env` contains two different values for `SABIROUTE_ADMIN_KEY` and `LITELLM_MASTER_KEY`;
`DATABASE_URL` is loaded by `config/loader.py:29`, so a bare `uv run python -c` gives a false negative.

A live key was pasted into this chat and must be rotated; no key value is reproduced here.

---

## 5. Deliverable status

D1–D5, D8–D12 complete. All owner decisions on D2 and D4 accepted 2026-12-06. Launch aggregator chosen as
OpenRouter (D12). D6 provisional (4 leadership seats only). D7 deliberately not written. D6/D7 completion trigger:
~10 self-host users and 3 buyer conversations. D04c configs and runbook prepared; load test itself not executed.

---

## 6. Still open

1. **Load test run** — per the corrected `D04c` runbook, on the owner's machine. Triggers A/C/D remain unmeasured.
2. **ADR-002 and amendment acceptance** — owner's status-line and `APPROVALS.md` edits.
3. **Quickstart slice** — prompt handed in `QUICKSTART-PROMPT.md`; not executed here.
4. **Second aggregator** — add before any single-aggregator share becomes material; re-verify OpenRouter fees at purchase.
5. **One stranger routing one request** — the single metric that changes everything else.
6. **Rotate the exposed key** and clean the duplicate `.env` entries.
7. **D6/D7** — complete only when ~10 self-host users and 3 buyer conversations exist.
8. **D13 acceptance** — owner must accept phases 49–55, the launch-slice scope, and D-07 order; then hand
   `AGENT-PROMPT-D13-phase-register.md` to the coding agent.
9. **Slice C Phase 2 acceptance** — the dashboard build prompt needs an Accepted spec in
   `docs/planning/APPROVALS.md` before any agent starts (planning README precedence rule); owner signs.

---

## 7. Owner decision 2026-12-06 — managed upstream, explained simply

The owner rejected BYOK-only after explaining that BrewKeg is used precisely because one plan provides keys for
Claude Code, Codex, GLM and others. The accepted change:

- SabiRoute Cloud issues **many governed keys** from one account — the key-issuance feature already exists.
- Behind those keys, upstream is selectable: (a) the customer's own provider key, (b) one aggregator key held by
  the customer or purchased by SabiRoute, (c) SabiRoute-purchased credits passed through at cost, gated to Phase 20.
- **OpenRouter is not a mandatory architectural dependency.** Any upstream with broad catalogue, published prices, clear retention terms and
  a stable API can occupy the aggregator slot. It is a swappable deployment, not a dependency.
- Money comes from the $5 plan, Team plans and support — **never from a token markup**.

Plain explanation used with the owner: SabiRoute is the meter and the wiring; the customer can bring a generator,
use one grid, or buy power from us at exactly cost. They always see the same socket and the same safety controls.

**Files updated with this decision:** `D02 §1, §4.1, §4.2, §7, §9 (new)`; `D03` owner-update note; `D10` D2 status
and Cloud slice 12; `D11 §5`; `docs/business/README.md`; this summary.

## 8. The architecture position, finally stated plainly

SabiRoute decides; LiteLLM executes. SabiRoute Cloud is **not** a LiteLLM business and **not** a separate
codebase — it is the same control plane hosted by CHEF_P, with the engine hidden behind an owned interface.
LiteLLM ships in production v1. It is replaceable on measured trigger F, not on preference. One plane, two
delivery modes, one engine today.

---

## 9. Launch aggregator and D04c preparation — 2026-12-06

OpenRouter selected as the launch aggregator in `D12-launch-aggregator.md`: existing `sabiroute-openrouter`
deployment, broad catalogue, published credit-purchase fee (not a token markup), and swappable behind LiteLLM.
Direct BYOK providers remain equal first-class paths; D12 records kill criteria and requires a second aggregator
before any single-aggregator share becomes material. No exclusivity, reseller agreement or committed spend.

`D04c-loadtest-runbook.md` was corrected during file placement: local configs live at `config/litellm-mock.yaml`,
`config/sabiroute-mock.yaml` and `config/mock-routes/mock.yaml`; production `config/config.yaml` is untouched.
The gateway reads `SABIROUTE_CONFIG_PATH`, `SABIROUTE_ROUTES_PATH` and `SABIROUTE_LITELLM_URL` — the last is **not**
`..._BASE_URL`. The mock routes file is required because production routes reference deployments absent from the
mock config and fail `PolicyRegistry.from_directory` at startup. The harness itself still needs the owner's macOS
venv and live processes; it has not been run in this sandbox.

---

## 10. Plugin strategy and phase register — 2026-12-07

**LiteLLM Enterprise question resolved.** The owner showed the Enterprise docs page. Verdict: Enterprise is a
licence key on the same gateway image (SSO/SCIM, audit logs, secret managers, team admins, IP allowlists,
multi-region, SLAs) — governance only, **no model access**. Decision: run the open-source AI Gateway layer with
BYOK providers and OpenRouter for model variety; buy the Enterprise licence only when a paying tenant requires
those controls. LiteLLM virtual keys stay internal; subscribers authenticate with SabiRoute keys so billing and
customer relationships stay ours.

**D13 delivered** — `docs/business/D13-plugin-skill-blueprint-and-phase-register.md` (**Proposed**, owner
decisions required):

- Plugin register PL-1..PL-8 with spec, build parameters and stack each: MCP server (Claude Code/Codex/Cursor),
  route packs (shareable policy bundles), observability plugins (OTel + Grafana + `tools/monitor`), capability
  packs, the full SabiCrew harness family (phases 29–39, 45–48), SabiChat (app, not plugin), Phase 15 console,
  TypeScript client SDK. Skills/agent seats remain D06-gated — nothing created.
- Fixed tech standard restated: Python `>=3.11,<3.14`, TypeScript frontend only, `uv` only, LiteLLM behind the
  ADR-002.3 engine contract, plugins never parallel routers.
- Phase register: 00–20 immutable; 21–48 as per `PHASE_MAP.md` (still unsigned); **49–55 proposed here** —
  49 engine contract, 50 cloud account plane (multi-key issuance + at-cost credits), 51 billing/Paystack,
  52 Free Pool abuse controls + D12 kill-criteria monitor, 53 production-readiness gate (D04c evidence),
  54 MCP server + capability packs (unlocks P-1; P-3 needs owner decision + threat review), 55 route packs +
  TS client. Audit found the old list lacked all of 49–53; no cuts except deferring 45–48 until seats show
  traction. Inconsistency flagged, not resolved: D-07 still unsigned, so 29–35 order is conditional.
- **Launch slice** (owner wants production-ready by end of December): challenged as not credible — 21–48 is
  ~160–210 estimated days. Credible-by-Dec-31 scope: 21 → 23 → 24 → 27 → 53, claim allowed: "0.2 hardening GA"
  with documented limitations. Owner has not yet accepted this scope.
- Phase 15 dashboard review protocol (§5 of D13): truth rule, routing evidence, health honesty, no parallel
  state, contract tests; verdicts SHIP / SHIP-WITH-FIXES / BLOCK. Owner will bring builds for verdicts.

**Agent prompt delivered** — `docs/business/AGENT-PROMPT-D13-phase-register.md`: paste-ready, append-only
registration pass for README roadmap table, `BUILD_MAP.md`, architecture addendum, planning index. Rules:
no status invention, no protected-path edits, no commits/pushes/PRs, unified diffs only. Not yet executed.
`docs/business/README.md` index updated with the D13 row. All three files untracked and uncommitted.

---

## 11. Phase 15 dashboard audit — 2026-12-07

The owner brought the live dashboard (`:8022/admin/dashboard/`, throwaway admin key) plus a `/admin/health`
payload. The advisor could not reach the owner's localhost or drive Chrome from the sandbox (curl →
unreachable), so the audit is STATIC-ANALYSIS of `web/dashboard/` (index.html, dashboard.js 741 lines,
styles.css), not runtime verification of the served page.

**Verdict: SHIP-WITH-FIXES.** Home slice passes four of five D13 §5 checks (no parallel state; memory-only
key with correct 401/403 gating; fresh/stale/unreachable honesty; no cost surface per `APPROVALS.md` Q1–Q5).
The blocking gap: the dashboard consumes only `GET /admin/health` while the backend already exposes
`/admin/requests/recent`, `/admin/usage/daily`, `/admin/metrics`, `/admin/latency`, `/admin/errors` and
`/admin/decisions` — Routes/Requests/Usage/Setup are literal stubs ("Slice C Phase 1 ships the Home
surface only"). Serving path is also non-canonical: README says `/app/dashboard/` via the app static mount;
`:8022/admin/dashboard/` is served by something outside the repo.

**Runtime finding from the owner's payload:** all 14 deployments returned `observed: false`, `healthy: null`,
zero successes/failures — the gateway has seen no live traffic. The empty UI is honest; running D04c against
the mock topology both lights up the dashboard and produces Phase 53 evidence.

**Agent prompt delivered** — `docs/business/AGENT-PROMPT-PHASE15-DASHBOARD.md`: paste-ready Slice C Phase 2
build prompt embedding the full verdict table, the stub-wiring spec (requests/usage/decisions views over
existing endpoints only), the five ranked ideas (why-this-route inspector, cooldown banner, CSV export,
Free Pool share metric deferred-marker, replay drill-down deferred), polling backoff, contract tests
(`tests/test_dashboard_contract.py`), the serving-path fix, and an explicit ban on fabricating telemetry.
Not yet executed.
