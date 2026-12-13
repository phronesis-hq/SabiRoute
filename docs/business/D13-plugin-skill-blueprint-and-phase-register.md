# D13 — Plugin & Skill Blueprint and Consolidated Phase Register

Status: **Proposed** — owner decisions required before any build. This document does not authorise
slices by itself (per `docs/business/README.md` rules). No status lines were changed; `APPROVALS.md`
was not touched.

Prepared 2026-12-07 by the Strategy Advisor seat. Evidence labels: VERIFIED BY INSPECTION (repo
files read), INFERRED (estimates/judgement), UNVERIFIED (external claims not re-checked here).

---

## 1. Fixed tech-stack standard (applies to every plugin)

| Parameter | Standard | Source |
|---|---|---|
| Backend language | Python `>=3.11,<3.14` only, through Phase 20+ | ADR-002.1 (Proposed) |
| Frontend language | TypeScript only (SabiChat UI, dashboards, registry web) | ADR-002 TS-frontend rule |
| Go/Rust | Never by preference; only on a measured trigger (F > E > B > A > C > D) | ADR-002.2 |
| Package manager | `uv` only; never hand-edit `uv.lock` | repo rule |
| Execution engine | LiteLLM, behind a SabiRoute-owned engine contract (`providers/base.py`); SabiRoute decides, LiteLLM executes | ADR-002.3, README boundary |
| Datastores | PostgreSQL (keys, usage, budgets), Redis (rate buckets, fast state) | README architecture |
| API shape | OpenAI-compatible on the wire; Anthropic Messages / Responses added in Phase 26 | PHASE_MAP phase 26 |
| Tests | pytest + ruff + mypy clean; health endpoint is a hard constraint | repo rule |
| Licensing | Capability = MIT (router, policy, telemetry, Free Pool); paid only for operation (hosted plane, fleet policy, SSO/SCIM, audit export, support) | D02 open-core line |

No plugin may bypass authentication, budgets, capability/health eligibility, or Free Chat
allowlists. Plugins are clients or extensions of the gateway, never parallel routers.

---

## 2. Plugin & skill register

Eight build surfaces. Phase column links each to the register in §3.

### PL-1 — SabiRoute MCP server (IDE/agent plugin) — phases 26 → 54

| Field | Spec |
|---|---|
| What | MCP server exposing the gateway to Claude Code, Codex, Cursor: route-request tool, usage/quota tool, model-list tool |
| Build parameters | Read SabiRoute API key via env; tools: `sabiroute_chat` (proxies `/v1/chat/completions`), `sabiroute_usage` (reads quota-summary), `sabiroute_models` (`/v1/models`); no admin surface; rate limits inherited from gateway |
| Stack | Python (stdlib + `mcp` SDK), no frontend |
| OSS / Cloud | OSS: free, points at any self-hosted gateway. Cloud: points at managed endpoint with governed keys |
| Dependency | Phase 26 (protocol compatibility) for stable wire format |

### PL-2 — Route packs (shareable virtual-model-policy bundles) — phase 27 → 55

| Field | Spec |
|---|---|
| What | Versioned YAML policy bundles (aliases, capability requirements, budgets defaults) that users install, share, and publish |
| Build parameters | Pack = `sabi-route.yaml` + manifest (name, version, checksum, capability assumptions); CLI `sabiroute pack install/validate/publish`; registry = static index first (GitHub), no server |
| Stack | Python CLI (stdlib + PyYAML); TypeScript only if a browsing UI is added later |
| OSS / Cloud | OSS: install/publish free. Cloud: fleet-wide pack enforcement, signed packs, org library |
| Dependency | Phase 27 (config-as-code); Phase 23 for capability names |
| Note | Retention-critical: once team aliases live in this format, switching cost is high (INFERRED) |

### PL-3 — Observability plugins — phases 28, 15 → 53

| Field | Spec |
|---|---|
| What | OTel metric/trace export; Grafana dashboard JSON; packaged `tools/monitor` UI (VERIFIED: `tools/monitor/server.py`, `index.html`, `replay.py` exist) |
| Build parameters | Export: latency, success rate, tokens, cost (only when calculable — never invent cost, per README rule); Grafana dashboards versioned with the repo |
| Stack | Python exporter; static JSON dashboards; monitor UI stays stdlib/TS |
| OSS / Cloud | OSS: export + dashboards. Cloud: managed history, retention, anomaly alerts |
| Dependency | Phase 28 (OTel), Phase 15 dashboard (owner building — see §5) |

### PL-4 — Capability packs (community capability metadata) — phase 23 → 54

| Field | Spec |
|---|---|
| What | Contributor-submitted, evidence-linked capability metadata for provider/model deployments, extending `docs/capabilities.md` |
| Build parameters | Pack = YAML with per-deployment capabilities + evidence links; unknown values never count as confirmed support (README rule preserved); Phase 23 registry validates on load |
| Stack | Python (stdlib + PyYAML), validation script |
| OSS / Cloud | OSS: community packs. Cloud: curated, verified set served to subscribers |
| Dependency | Phase 23 (capability evidence); unlocks parked P-1 |

### PL-5 — SabiCrew harness plugin family — phases 29–39, 45–48

| Field | Spec |
|---|---|
| What | The harness plane: manifest v1, seats (keys/budgets/capability gate/telemetry/ledger), Claude Code + Codex reference manifests, seat supervisor, team spec, OpenRig interop, community registry + conformance badges; later: messaging, seat TUI, sandboxes, remote hosts |
| Build parameters | Specified already: `docs/planning/harness-plane/FS-007_harness_connect.md`, `FS-008_seat_supervisor_and_team_spec.md`, `HARNESS_MANIFEST_SPEC_v1.md`, `HARNESS_PLANE_SCOPE.md` (VERIFIED BY INSPECTION) |
| Stack | Python; manifests are versioned YAML; seats are sandboxed processes |
| OSS / Cloud | OSS: manifest + seats + supervisor. Cloud: team seats with shared ledger, hosted registry |
| Dependency | Phase 26, 30→39 in PHASE_MAP order; 45–48 deferred until seats have traction (INFERRED) |

### PL-6 — SabiChat (consumer app, not a plugin) — existing phases + phase 50

| Field | Spec |
|---|---|
| What | Free consumer hook over the same gateway (VERIFIED: backend + `web/` UI built; no BYOK, no billing yet) |
| Build parameters | Add BYOK + plan gating in the cloud account plane (phase 50); keep Free Pool as the free tier |
| Stack | Existing: Python backend, vanilla TS/JS `web/` (consider TS migration only when billing lands) |
| OSS / Cloud | OSS: self-hosted. Cloud: the $5-plan entry point |

### PL-7 — Console / Phase 15 dashboard — phase 15 (owner building now)

| Field | Spec |
|---|---|
| What | The operator dashboard: requests, routing decisions, budgets, health |
| Verdicts | Review framework in §5; owner will present builds for verdicts |
| Stack | TypeScript frontend against existing observability API; no new backend surface without an FS |

### PL-8 — TypeScript client SDK — phase 55 (small)

| Field | Spec |
|---|---|
| What | Typed OpenAI-compatible client (`sabiroute-ts`): chat, models, quota-summary, streaming |
| Build parameters | Zero-dependency fetch client; mirrors server contract tests |
| Stack | TypeScript, npm; contract-tested against a recorded fixture |
| Note | Frontend-only scope per ADR-002; do not build until Phase 26 freezes the wire format (INFERRED) |

### PL-9 external security skill (chef-p-security-toolkit)

Status: **Proposed (owner acceptance required)**

The v3.1.0 MIT toolkit remains a separate repository with its own `chefp-security`
marketplace: <https://github.com/yourfavCHEFP/chef-p-security-toolkit>. SabiRoute never forks
or vendors it. Phase 50's registry lists it as the recommended security skill; install with:
`/plugin marketplace add yourfavCHEFP/chef-p-security-toolkit`.

Open-core rule: security capability stays free and is never paid. SabiRoute's paid tier never
bundles or gates this skill.

### PL-10 public-apis skill (external)

Status: **Proposed (owner acceptance required)**

- **Source:** Independent MIT repository/skill folder: <https://github.com/yourfavCHEFP/public-apis-skill>.
  It is never forked or vendored into SabiRoute core.
- **Internal use (available now):** Build agents use it to find no-auth HTTPS endpoints for
  QuickStart demo routes, D04c load-test traffic, and Free Pool candidate routes — zero credits,
  zero keys.
- **Phase 50 decision point:** List it in the registry only as a curated "SabiRoute demo route
  pack." Endpoints must be live-verified at pack build time and labeled with the verification
  date. Do not list the raw catalog skill; a plugin registry of weak entries dilutes strong ones.
- **Open-core rule:** This capability stays free; nothing here is gated or paid.

### Skills (agent seats) — gated, do not build

Per D06, skill/agent creation is deferred until ~10 self-host users and 3 buyer conversations.
Candidate skills when unlocked: CMO Advisor (D05 spec exists), QA/QC Reviewer (D08), Release
Notes Writer, Provider Verification Runner (uses `reports/provider_verification.json` pattern).
No skill file is to be created before that trigger.

---

## 3. Consolidated phase register

Rules: phases 00–20 are immutable (never renumber, never edit status). Phases 21–48 are as
recorded in `docs/planning/PHASE_MAP.md` (proposed, unsigned). Phases 49–55 are **new, proposed
here** and need owner acceptance before they receive numbers in planning documents.

### 3.1 Existing (00–20) — unchanged, do not touch

Foundation, capabilities, scoring, registry, route loading, security primitives, SabiChat,
observability, Phase 13 ML data foundation (13.3 training blocked), Phase 15 dashboard
(in progress, owner). No changes proposed.

### 3.2 Proposed 21–48 (from PHASE_MAP.md, unsigned)

21 supply-chain hygiene · 22 protocol discovery · 23 capability evidence + route-decision record ·
24 cost provenance · 25 failure drills · 26 agent-protocol compatibility · 27 config-as-code +
setup CLI · 28 prompt-cache + OTel · 29 harness discovery · 30–32 SabiCrew manifest/seats/
reference harnesses · 33–35 memory trust, lifecycle, cross-client MVP · 36–39 SabiCrew
supervisor/team/interop/registry · 40 tool-call firewall · 41 local-model fallback · 42 outcome
capture · 43 shadow evaluation · 44 durable offline queue · 45–48 SabiCrew messaging/TUI/
sandbox/remote (defer these four until earlier SabiCrew phases show traction).

### 3.3 New proposed phases (49–55) — require owner acceptance

| Phase | Name | Type | Contents | Depends on | Why now |
|---|---|---|---|---|---|
| 49 | Engine contract | Feature | `providers/base.py` Engine protocol; `LiteLLMClient` implements it; `gateway.py` depends on protocol; remove `gateway.py` from `COMPOSITION_FILES` exemption in `tests/test_engine_boundary_imports.py` | ADR-002.3 accepted | Prerequisite for any engine swap and for cloud pass-through modes |
| 50 | Cloud account plane | Feature | Governed multi-key issuance per account (BrewKeg-style); upstream modes: customer BYOK, aggregator key, SabiRoute credits at cost; SabiChat BYOK/plan gating | 49, D02 §9, D12 | Owner rejected BYOK-only 2026-12-06; no phase covers it |
| 51 | Billing & checkout | Feature | One USD list price; Paystack local rails; at-cost credit pass-through, zero token markup | 50 | No revenue machinery exists in 21–48 |
| 52 | Free Pool abuse controls + aggregator monitor | Feature | Per-IP/per-account Free Pool gating; OpenRouter share monitoring against D12 kill criteria | 50, D12 | Kill criteria recorded but unenforced |
| 53 | Production-readiness gate | Hardening | D04c load-test run on owner machine; artifact + `status_counts` recorded; deploy docs; backup/restore drill; README status update only on owner sign-off | 21–27 done | "Production ready" needs evidence, not assertion |
| 54 | MCP server + capability packs (PL-1, PL-4) | Feature | MCP server for Claude Code/Codex/Cursor; capability-pack format + validator; unlocks parked P-1, and P-3 registry needs owner decision + threat review first | 23, 26 | Plugin strategy distribution surface |
| 55 | Route packs + TS client (PL-2, PL-8) | Feature | Pack format + CLI install/validate/publish; static registry; TypeScript client SDK | 23, 26, 27 | Retention mechanics; frozen wire format |

Phase 50 registry specification must decide, for each listed external skill, whether it appears
raw or curated; the curator owns the live-verification evidence.

### 3.4 Parking-lot disposition

P-1 (auto onboarding) and P-3 (MCP/skills registry): unlock candidates via 54, but per PHASE_MAP
rules each still needs owner decision + written spec + threat review. P-2, P-4..P-8 remain parked.
No cuts recommended inside 21–48 except deferring 45–48.

---

## 4. Launch slice (credible-by-end-of-December proposal)

Owner asked for production-ready before the month ends. Sum of builder estimates for 21–48 is
~160–210 ideal days; that is not achievable in 24 calendar days and will not be claimed. The
credible slice:

**21 (hygiene) → 23 → 24 → 27 → 53 (readiness gate)**, with D04c run by the owner in between.
Outcome claim allowed at that point: "0.2 hardening GA — deterministic routing, governance,
cost provenance, config-as-code, load-tested" with documented limitations. Everything else
labels as alpha. This is INFERRED planning, owner must accept scope.

---

## 5. Phase 15 dashboard review protocol (for the owner's upcoming builds)

When the owner brings dashboard work, verdicts will use these criteria:

1. **Truth rule** — every displayed number traceable to stored telemetry; estimated vs
   provider-reported tokens and calculable-only cost preserved (README rule).
2. **Routing evidence** — decision + score breakdown shown per request, not just aggregates.
3. **Health honesty** — cooldown/exclusion states visible; no green where evidence is missing.
4. **No parallel state** — dashboard reads gateway/observability APIs only; no second source of
   usage truth.
5. **Contract tests** — automated tests for every endpoint the UI consumes.

Verdict scale: SHIP / SHIP-WITH-FIXES / BLOCK + correction spec per finding.

---

## 6. What the coding agent must update (owner-run, not this session)

See `docs/business/AGENT-PROMPT-D13-phase-register.md`. Summary: append phase rows to README roadmap
table, `docs/planning/BUILD_MAP.md`, `docs/architecture-decision-record.md` addendum,
`docs/planning/README.md` index — append-only, statuses copied from approvals files, never invented.
No commits, no pushes, no `APPROVALS.md` edits; the owner signs the status lines.

---

## 7. Governance alignment — five facts that gate this blueprint (added 2026-12-07)

These binding facts predate D13 and are not superseded by it. Every agent working from this
document must respect them.

1. **CLAUDE.md §10 engineering order blocks parts of this blueprint.** It says: until the gateway
   foundation is proven, do not build ML routing, reinforcement learning, **dashboards**, the Go
   rewrite, an **enterprise control plane**, **cloud deployment**, **native IDE extensions**, or
   autonomous agents. Conflicts: PL-1 MCP server (IDE-extension territory), phases 50/51 (cloud +
   billing), and the Phase 15 dashboard itself. Resolution requires an owner amendment to §10 that
   reconciles it with D13 (dashboards via Phase 15 slices only; MCP server via phase 54; cloud via
   20 → 50 → 51). Until that amendment exists, agents must refuse those builds and say why.
2. **The development branch is DIVERGED from origin** (CLAUDE.md §9A: 3 origin-only commits,
   6 local-only; merge, rebase, and push are forbidden without an explicit owner decision). Any
   "update GitHub" task is blocked until the owner resolves the divergence. Docs-only commits on
   the local line are fine; pushing is not.
3. **No slice starts without an Accepted spec in `docs/planning/APPROVALS.md`** (precedence in
   `docs/planning/README.md`: owner decisions > accepted ADR/FS > SCOPE_v1 > BUILD_MAP >
   BUILD_GUIDE). The two agent prompts in `docs/business/` (D13 registration, Phase 15 Slice C
   Phase 2) are handoffs, not permissions — the owner must sign the corresponding specs first.
4. **Free Pool and shared hosted inference are gated behind Phase 20 plus its own acceptance
   review** (CLAUDE.md §10). Therefore the cloud sequence is Phase 20 → 50 → 51, never 50 → 51,
   and at-cost credit pass-through cannot precede Phase 20 acceptance.
5. **Zero-byte placeholder files stay empty** (CLAUDE.md §12: `security/permissions.py`,
   `intelligence/classifier.py`, `intelligence/scorer.py`, `intelligence/selector.py`,
   `routing/intelligent.py`, `docs/architecture.md`, `docs/troubleshooting.md`, `CHANGELOG.md`,
   `Makefile`, `requirements.txt`). No plugin or dashboard task may fill them to make the tree
   look complete; the absence is enforced by tests.

Additional standing rules for all D13 work: evidence labels per CLAUDE.md §2 (never report
"file created" as "feature works"); §3 report format after every action; §4 error triage before
any edit; §9 secret handling (no live keys in docs, fixtures, or screenshots — the Phase 15
dashboard's `testkey123` is a local throwaway and must never appear as a real credential).