# SabiRoute phase map: Phases 21 to 48 (Accepted)

Prepared 30 November 2026. Existing phases **00 to 20 are unchanged**. This file assigns new phase numbers to everything in the planning pack (`SCOPE_v1.md`) and the SabiCrew pack (`harness-plane/`). Numbers are **provisional until the owner signs below**. Effort figures are builder estimates in ideal days, not measurements; "n/e" means not estimated.

## Counts
- **28 new phases (21 to 48)** = 3 non-feature phases (hardening and two read-only discoveries) + **25 feature phases** that hold **27 features**.
- 27 features = **16 core** + **11 SabiCrew**.
- The 30 queue items (S0, D1, A-1..A-3, K-1..K-5, B-1..B-3, L-1..L-5, R-0..R-6, R-2b, L-6..L-9) map onto these phases. The 8 parked candidates are **not** numbered (see the parking lot).

## Phase table (order assumes decision D-07 is accepted: SabiCrew Harness Connect before memory)
| Phase | Name | Type | Queue ID | Feature(s) | Existing phases touched | Depends on | Spec | Est. days |
|---|---|---|---|---|---|---|---|---|
| 21 | Supply-chain and CI hygiene | Hardening | S0 (A4) | none | 17, 19 | none | `prompts/00_slice0_hygiene.md` | 1-2 |
| 22 | Protocol discovery | Spike (read-only) | D1 | none | 01 | none | `prompts/01_fs001_discovery.md` | n/e |
| 23 | Capability evidence + explainable route-decision record | Feature x2 | A-1 | #1, #4 | 02, 07, 11, 12, 14, 15 | 21 | FS-002 (to write) | 8 |
| 24 | Cost provenance and budget reconciliation | Feature | A-2 | #3 | 07, 10, 14, 18 | 23 | FS-003 (to write) | 5 |
| 25 | Failure drills and circuit-breaker state | Feature | A-3 | #2 | 05-07, 14, 18 | 23 | FS-004 (to write) | 6 |
| 26 | Agent-protocol compatibility (`/v1/models`, Anthropic Messages, OpenAI Responses, streaming tool calls) | Feature | K-1 to K-3 | A1 | 01, 09, 10, 11, 14, 18 | 21, 22 | FS-001 (M0 to M3) | 9-13 |
| 27 | Config-as-code policies and setup CLI | Feature | K-4 | #9 | 03-04, 15, 18-19 | 26 (K-1) | FS-005 (to write) | 8 |
| 28 | Prompt-cache passthrough + OpenTelemetry export | Feature x2 | K-5 | A2, A3 | 01, 07, 15 | 26 | FS-001 (M5) | 2-4 |
| 29 | Harness discovery | Spike (read-only) | R-0 | none | 01, 09, 10, 11, 15 | 21, 22 | `harness-plane/prompts/21_...` | 2-3 |
| 30 | SabiCrew: harness manifest v1 | Feature | R-1 | SabiCrew manifest | 01, 17, 18 | 26 (K-1), 29 | FS-007 (H0, H1, H4) | 8-12 |
| 31 | SabiCrew: seats (keys, budgets, capability gate, wire telemetry, per-seat ledger) | Feature | R-2 | SabiCrew seats | 09, 10, 11, 14, 15, 17 | 30, 23, 24 | FS-007 (H2, H3, H5) | 10-15 |
| 32 | SabiCrew: Claude Code and Codex manifests | Feature | R-2b | SabiCrew reference harnesses | 01, 18 | 31, 26 | FS-007 (H6) | 3-5 |
| 33 | Memory trust boundary and poisoning defense | Feature | B-1 | #5 | 17, 08, 09, 14 | 26, 23 | ADR-001 + FS-006 | 10 |
| 34 | Memory lifecycle controls | Feature | B-2 | #8 | 08, 17, 18, 20 | 33 | FS-006 (to write) | 8 |
| 35 | Opt-in cross-client memory MVP | Feature | B-3 | #6 | 08, 17, 20 | 34 | FS-006 | 15 |
| 36 | SabiCrew: seat supervisor, isolated homes, journal and undo | Feature | R-3 | SabiCrew supervisor | 17, 18, 19, 20 | 32 | FS-008 (outline) | 12-18 |
| 37 | SabiCrew: team spec, role guidance, shared memory | Feature | R-4 | SabiCrew team spec | 08, 17, 20 | 36, 33 | FS-008 (outline) | 6-10 |
| 38 | SabiCrew: OpenRig interop | Feature | R-5 | SabiCrew interop | 18, 20 | 36 | FS-008 (outline) | 4-6 |
| 39 | SabiCrew: community registry and conformance badges | Feature | R-6 | SabiCrew registry | 17, 19 | 30 | later FS | 4-6 |
| 40 | Tool-call firewall (controlled MCP proxy) | Feature | L-1 | #10 | 17, 18, 20 | 35 | later ADR | 15 |
| 41 | Local-model fallback | Feature | L-2 | #12 (part a) | 05-06, 17, 18 | 25 | FS-010 (accepted) | n/e |
| 42 | Outcome capture API | Feature | L-3 | #7 | 07, 13, 14, 18 | 35 | FS-011 (accepted) | 7 |
| 43 | Shadow evaluation (synthetic harness only) | Feature | L-4 | #11 | 14, 17 | 23 | FS-012 (accepted) | 10 |
| 44 | Durable offline queue | Feature | L-5 | #12 (part b) | 17, 18, 20 | 41 | FS-013 (accepted) | 12 |
| 45 | SabiCrew: seat messaging and queues (or integrate OpenRig) | Feature | L-6 | SabiCrew messaging | 17, 20 | 37 | ADR-004 (proposed; build plan) | n/e |
| 46 | SabiCrew: seat TUI or dashboard | Feature | L-7 | SabiCrew dashboard | 15 | 36 | FS-014 (proposed; build plan) | n/e |
| 47 | SabiCrew: sandboxed execution platforms | Feature | L-8 | SabiCrew sandboxes | 17, 20 | 36 | ADR-005 (proposed; build plan) | n/e |
| 48 | SabiCrew: remote hosts for seats | Feature | L-9 | SabiCrew remote | 17, 20 | 36 | ADR-006 (proposed; build plan) | n/e |

Phases 45-48 have a shared build plan: `docs/planning/PHASES-45-48-BUILD-PLAN.md`
(order 47 → 48 → 46 → 45, slices, gates, definition of done).

Feature IDs: `#1` to `#12` are from `SCOPE_v1.md`; `A1` to `A3` are additions there; "SabiCrew" features are the R and L-6 to L-9 items in `harness-plane/HARNESS_PLANE_SCOPE.md`. Feature #12 (offline mode) was split into local-model fallback (41) and durable queue (44).

## If decision D-07 is rejected (memory before SabiCrew)
Phases 29 to 35 are reassigned; all others keep their numbers.
| Phase | Becomes |
|---|---|
| 29, 30, 31 | Memory B-1, B-2, B-3 (old 33, 34, 35) |
| 32 | Harness discovery R-0 (old 29) |
| 33 | Harness manifest v1 R-1 (old 30) |
| 34 | Seats R-2 (old 31) |
| 35 | Claude Code and Codex manifests R-2b (old 32) |

## Parking lot (numbered and accepted 2026-12-11)
The owner approved all seven remaining candidates on 2026-12-11 ("Approve all"); each has a written spec in `docs/planning/parking-lot/` and an Accepted entry in `APPROVALS.md`. Phase numbers 50-56 are assigned below. P-3 was numbered 49 and is built.
| ID | Candidate | Phase | Catalog score | Status |
|---|---|---:|---:|---|
| P-1 | Automatic model onboarding / capability metadata | 50 | 55 | Accepted 2026-12-11 - spec `parking-lot/P-1_automatic_model_onboarding.md` | COMPLETE 2026-12-12 — slices 1-3 merged (#123, #136, #143): read-only discovery diff, live fetch + capability probe + reviewed apply, CLI polish with `--api-key-env` |
| P-2 | Semantic caching for agent traffic | 51 | 50 | Accepted 2026-12-11 - spec `parking-lot/P-2_semantic_caching.md` | COMPLETE 2026-12-12 — slices 1-3 merged (#127, #137, #144): exact-cache admin surface, semantic layer (off by default), per-layer hit rate / saved tokens / saved cost |
| P-3 | MCP / skills registry | 49 | - | Built (#115-#117); acceptance disputed 2026-12-11, under review | COMPLETE 2026-12-10 — FS-015 slices 1-3 merged (#115 loader, #116 derivation+registry section, #117 badges+acceptance); suite 2889 passed |
| P-4 | Traffic distillation | 52 | 47 | Accepted 2026-12-11 - spec `parking-lot/P-4_traffic_distillation.md` | COMPLETE 2026-12-12 — slices 1-3 merged (#132, #138, #150): opt-in capture, chronological read-only export, gate documented in `parking-lot/P-4_gate.md`; `training_authorized` stays false |
| P-5 | Hedged / speculative requests | 53 | 48 | Accepted 2026-12-11 - spec `parking-lot/P-5_hedged_requests.md` | COMPLETE 2026-12-12 — slices 1-3 merged (#129, #139, #145): hedge trigger, first-wins race with cancellation, metering + per-request / per-window cost caps |
| P-6 | Tenant RBAC, SSO, compliance pack | 54 | 44 | Accepted 2026-12-11 - spec `parking-lot/P-6_tenant_rbac_sso.md` | COMPLETE 2026-12-12 — slices 1-3 merged (#131, #140, #148): viewer/operator/admin roles, OIDC with local fallback, append-only admin audit trail (opt-in) |
| P-7 | Unified batch scheduler | 55 | 42 | Accepted 2026-12-11 - spec `parking-lot/P-7_batch_scheduler.md` | COMPLETE 2026-12-12 — slices 1-3 merged (#134, #141, #154): job facade over FS-013, bounded scheduler, submit/poll/cancel/pause HTTP API (off unless `queue.enabled`) |
| P-8 | Credits, reseller margins, A2A payments | 56 | 28 | Accepted 2026-12-11 - spec `parking-lot/P-8_credits_payments.md` | COMPLETE 2026-12-12 — slices 1-3 merged (#133, #142, #156): append-only credit ledger, margin over cost provenance, A2A hook interface (off by default, review-gated) |

## Canonical resolution 2026-12-12
The `main` tree is canonical. FS-015/Phase 49 is resolved by Option A-documentary
(see `APPROVALS.md`, FS-015 resolution entry 2026-12-12; supersedes the
2026-12-11 correction note): acceptance ratified retroactively, D-49-D amended
to **projection-only** (catalog never derives ADR-003 proxy policy; ADR-003
unchanged), catalog off by default. The parking-lot numbering above
(49=P-3, 50=P-1, 51=P-2, 52=P-4, 53=P-5, 54=P-6, 55=P-7, 56=P-8) is the single
register for phases 49-56. D13's phases 49-55 (cloud sequence 20 -> 50 -> 51)
are superseded by this map for numbering purposes; D13 scope remains proposed
strategy until its slices are individually accepted.

## Register correction 2026-12-13 (owner: "Correct register")
The earlier D13 proposal table (image circulated 2026-12-13) listed DIFFERENT
phases 49-55. It is superseded for numbering and must not be read as the build
record. The two registers are:

| No. | D13 proposal 2026-12-07 (superseded numbering; NOT built) | Canonical register (accepted; built) |
|---|---|---|
| 49 | Engine contract (`providers/base.py` protocol) | P-3 MCP/skills registry (FS-015, Option A) — COMPLETE |
| 50 | Cloud account plane | P-1 model onboarding — COMPLETE |
| 51 | Billing & checkout (Paystack) | P-2 semantic caching — COMPLETE |
| 52 | Free Pool abuse controls + aggregator monitor | P-4 traffic distillation — COMPLETE |
| 53 | Production-readiness gate (D04c) | P-5 hedged requests — COMPLETE (+ wiring PR #193, fixes #198) |
| 54 | MCP server + capability packs (PL-1, PL-4) | P-6 tenant RBAC/SSO/audit — COMPLETE (+ PR #193/#198) |
| 55 | Route packs + TypeScript client (PL-2, PL-8) | P-7 unified batch scheduler — COMPLETE (+ PR #193/#198) |
| 56 | (no D13 56) | P-8 credits/A2A payments — COMPLETE |

Declaring the canonical 49-56 DONE does NOT declare any D13 item done.
D13 items remain Proposed/unbuilt strategy; each needs its own acceptance
entry in `APPROVALS.md` before any slice may start, under a NEW phase number
so it cannot collide with 49-56 above.

*Status vocabulary (QA-08, 2026-12-16):* the `COMPLETE` marks in the
canonical 49-56 column above record that the register entry is built and its
tests pass. They do not mean the feature is on by default or has live
evidence. Read them as `Implemented`, matching the README phase table.

## Integration into the main architecture (additive only)
Before any build step, add phases 21 to 48 to the project's roadmap documents. Only append; never edit or renumber phases 00 to 20 or change any existing status.
1. **Root `README.md` phase table:** append rows 21 to 48 with status `Planned (proposed)`.
2. **`docs/architecture-decision-record.md`:** append an addendum "Phases 21 to 48 (Proposed)" that points to this file and to ADR-001 and ADR-002.
3. **`docs/planning/BUILD_MAP.md`:** append a section "Phases 21 to 48" with this table and the dependency order.
4. **`docs/planning/README.md`:** add this file to the index and add a Phase column or note to the status board (rows come from `merge_board.py`, run by the lead).
5. Add a one-line status to each new phase: spec status (Not written / Proposed / Accepted) copied from the approvals files, never invented.
If any target is protected by `CLAUDE.md`, produce a unified diff instead and stop for the owner.

## Approval
Phase numbering accepted by: SabiRoute owner Date: 2026-12-09 D-07 accepted (yes / no): yes

*Recording note 2026-12-09: the owner's verbatim instruction was "append the
signature to PHASE_MAP". D-07 is recorded as **yes** because the table above is
the D-07-accepted ordering and phases 29-40 were built in exactly that order;
the owner signed the table as written. The acceptance is the owner's; the agent
recorded it and did not author it.*

## Official D13 phases 57-63 (accepted 2026-12-13, owner; merged #203; append-only)

| Phase | Focus | Status | Notes |
|---|---|---|---|
| 57 | Engine contract (D13 §49) | Implemented (#203) | `providers/protocol.py`; LiteLLMClient default engine |
| 58 | Cloud account plane (D13 §50) | Implemented (#203) | `cloud_account` off by default; digest-only keys |
| 59 | Billing & checkout (D13 §51) | Implemented (#203) | `billing` off by default; USD-only, Paystack injected |
| 60 | Free Pool abuse controls (D13 §52) | Implemented (#203) | `free_pool` off by default; kill switch |
| 61 | Production-readiness gate (D13 §53) | Implemented (#203) | Load drill + backup/restore drill |
| 62 | MCP packs PL-1/PL-4 (D13 §54) | PL-1 COMPLETE 2026-12-23 (owner-approved); PL-4 owner-held, NOT STARTED | Agent skips PL-4; validate PL-4 with owner |
| 63 | Route packs/TS PL-2/PL-8 (D13 §55) | Accepted 2026-12-13 — OWNER PARALLEL | Agent skips; validate together |

### Owner-held plugin work (R2-P06, 2026-12-16; PL-1 completed 2026-12-23)

The tier register lists PL-1 through PL-16 uniformly. Four tiers are owner-held.
PL-1 was implemented on the owner's direction and approved/closed by the owner
on 2026-12-23; PL-2, PL-4 and PL-8 remain NOT STARTED and are not counted as
delivered:

| Tier | Phase | State | Who builds it |
|---|---|---|---|
| PL-1 | 62 | COMPLETE 2026-12-23 (owner-approved) | Owner + agent |
| PL-2 | 63 | NOT STARTED (owner-held) | Owner |
| PL-4 | 62 | NOT STARTED (owner-held) | Owner |
| PL-8 | 63 | NOT STARTED (owner-held) | Owner |

`APPROVALS.md` records the owner-parallel skips (D13 §54/§55, and the PL-5
exclusion note) and PL-1's acceptance and completion. PL-1 is validated and
closed; PL-2, PL-4 and PL-8 remain owner-held and are validated with the owner
when they land. The remaining PL tiers are ordinary agent work and are tracked
on their own rows.

## SCIE phases 64–77 (accepted 2026-12-16, owner; append-only)

| Phase | Focus | Status | Notes |
|---|---|---|---|
| 64 | SCIE-01 Contracts, interfaces and policy skeleton | Completed (#284, 7d9793c) | SCIE Wave A — observe-only inspector, policy skeleton; disabled by default |
| 65 | SCIE-02 Token accounting and baseline benchmark harness | Completed (#285, 077a186) | SCIE Wave A — TE-1 cache-hit accounting; cached/uncached SQL + daily view; tokenizer only where tiktoken maps the model |
| 66 | SCIE-03 Prompt-cache intelligence | Completed (#287, 119572c) | SCIE Wave A — TE-2 cache alignment (disabled by default), provider profiles, drift registry, prefix guard |
| 67 | SCIE-04 Deterministic compression engine | Completed (#289, 429b422) | SCIE Wave B — deterministic compression optimizers; disabled by default |
| 68 | SCIE-05 CCR and recovery infrastructure | Completed (#290/#293, 9dd0046) | SCIE Wave B — recovery store, ciphers, audit, lossy runner, admin routes |
| 76 | SCIE-13 Savings ledger (TE-3) | Completed (#291/#294, bae09b1) | SCIE Wave B — three separate buckets, never summed; GET /admin/usage/savings |
| 77 | SCIE-14 Per-route R6.4 enablement (TE-4) | Completed (#292/#295, cf1e720) | SCIE Wave B — per-route enablement owner-approved; tool-bearing routes refused until D8 |
| 69 | SCIE-06 Developer Output Optimizer | Completed (#297, 75abf3a, 2026-12-19) | SCIE Wave C — developer-command output compaction as a local developer integration (not the gateway request path); disabled by default; local e2e proof recorded 2026-12-24 (`artifacts/scie-06-e2e-2026-12-24/e2e-evidence.json`); RTK comparison `rtk_not_available` |
| 70 | SCIE-07 MCP Context Optimizer | Completed (#298, dab5fc8, 2026-12-20) | SCIE Wave C — MCP tool index, schema tracking and response projection under `context_intelligence/mcp/`; disabled by default; MCP benchmark `mcp-compressor-approximation` |
| 71 | SCIE-08 Query-aware context retrieval | Completed (#303, d020898, 2026-12-20) | SCIE Wave D — query-aware retrieval under `context_intelligence/retrieval/` with provenance, NOT EXHAUSTIVE marker, recovery refs; disabled by default; benchmark `docs/benchmarks/scie-08-query-retrieval.json` |
| 72 | SCIE-09 Codebase intelligence | Completed (#304, d02b37e, 2026-12-20) | SCIE Wave D — codebase symbols, edges, freshness and recovery refs under `context_intelligence/codebase/`; disabled by default |
| 73 | SCIE-10 Conversation context management | Completed (#305, f3ed202, 2026-12-20) | SCIE Wave D — protected turns, preserved facts, summary provenance, recovery refs and per-bucket savings under `context_intelligence/conversation/`; disabled by default |
| 74 | SCIE-11 Semantic compression backend | Completed (#309, 4e596f2, 2026-12-20) | SCIE Wave E — semantic backend protocol with protected classes, quality gate, budgets and recovery refs; disabled by default |
| 75 | SCIE-12 Self-host control-plane hooks | Completed (#310, 3d928ed, 2026-12-20) | SCIE Wave E — six self-host hook defaults, read-only admin status route; no tenant/quota/org semantics |

## Operation phases 78–87 (owner-assigned under AR-OD-A9; backfilled 2026-12-24 from `APPROVALS.md` and slice ledgers; append-only)

Status vocabulary follows `APPROVALS.md`: an Accepted spec is not a completion; an implementation-closure entry is not enablement. No row below claims an owner completion that is not recorded in `APPROVALS.md`.

| Phase | Slice | Status (as recorded) | Evidence / notes |
|---|---|---|---|
| 78 | Operation Compass C-WP-01 — Customer webapp foundation | Accepted 2026-12-22; BUILT per ledger — owner declaration of overall completion not recorded | `docs/planning/C_WP01_CUSTOMER_WEBAPP_FOUNDATION_SCOPE_SPEC.md`; `artifacts/operation-compass-cwp01-2026-12-22/COMPLETED_LEDGER.md`; `APPROVALS.md` "Operation Compass C-WP-01 — Customer webapp foundation: Accepted (2026-12-22, owner) — Phase 78". Customer-only static foundation under `web/compass/`; no live auth/data |
| 79 | Operation Compass C-WP-02 — Authentication, invitations, session and scope switcher | Accepted 2026-12-22; BUILT per ledger — owner declaration of overall completion not recorded | `docs/planning/C_WP02_AUTH_ACCESS_PORTAL_SCOPE_SPEC.md`; `artifacts/operation-compass-cwp02-2026-12-22/COMPLETED_LEDGER.md`; `APPROVALS.md` "Operation Compass C-WP-02 — Authentication, invitations, session and scope switcher: Accepted (2026-12-22, owner) — Phase 79". `/portal/` mount gated server-side on `cloud_account.enabled` (default off) |
| 80 | Operation Glasshouse WP-03/S2 — tenant-scoped API keys | Accepted 2026-12-22; builder COMPLETE per ledger — owner closure entry not recorded in `APPROVALS.md` | `docs/planning/S2_TENANT_KEYS_SCOPE_SPEC.md`; `artifacts/operation-glasshouse-wp03-s2-2026-12-22/COMPLETED_LEDGER.md`; `APPROVALS.md` "Operation Glasshouse WP-03/S2 — tenant-scoped API keys: Accepted (2026-12-22, owner) — Phase 80". Revision `0013-wp03-api-key-tenant-extensions` |
| 81 | Operation Compass C-WP-03 — Overview and Activity (customer analytics) | Accepted 2026-12-22; builder COMPLETE per ledger — owner closure entry not recorded in `APPROVALS.md` | `docs/planning/C_WP03_OVERVIEW_ACTIVITY_SCOPE_SPEC.md`; `artifacts/operation-compass-cwp03-2026-12-22/COMPLETED_LEDGER.md`; `APPROVALS.md` "Operation Compass C-WP-03 — Overview and Activity (customer analytics): Accepted (2026-12-22, owner) — Phase 81". Live data/export waits for Glasshouse S5 |
| 82 | Operation Glasshouse WP-04/S3 — workspace budgets and single evaluation order | Accepted 2026-12-22; ledger Status **DONE_WITH_CONCERNS** (2026-12-23) — owner closure not recorded | `docs/planning/S3_WORKSPACE_BUDGETS_SCOPE_SPEC.md`; `artifacts/operation-glasshouse-wp04-s3-2026-12-23/COMPLETED_LEDGER.md`; `APPROVALS.md` "Operation Glasshouse WP-04/S3 — workspace budgets and single evaluation order: Accepted (2026-12-22, owner) — Phase 82". Revision `0014-wp04-workspace-budgets` |
| 83 | Operation Compass C-WP-04 — Keys (customer tenant keys) | **COMPLETE — owner closure recorded 2026-12-23 (Phase 83)** | `docs/planning/C_WP04_KEYS_SCOPE_SPEC.md`; `artifacts/operation-compass-cwp04-2026-12-22/COMPLETED_LEDGER.md`; `APPROVALS.md` "Operation Compass C-WP-04 — **COMPLETED (Phase 83, owner closure recorded 2026-12-23)**" |
| 84 | Operation Glasshouse WP-05/S4a — wallet ledger, checkout session and entitlement wiring | Accepted 2026-12-22; ledger Status **DONE** (2026-12-23) — owner closure not recorded | `docs/planning/S4A_WALLET_LEDGER_SCOPE_SPEC.md`; `artifacts/operation-glasshouse-s4a-2026-12-23/COMPLETED_LEDGER.md`; `APPROVALS.md` "Operation Glasshouse WP-05/S4a — wallet ledger, checkout session and entitlement wiring: Accepted (2026-12-22, owner) — Phase 84". Revisions `0015-wp05-wallet-ledger`, `0016-wp05-checkout-payments`; flags default-off |
| 85 | Operation Glasshouse WP-06/S4b — legal, pricing and disclosure pages | Accepted 2026-12-22; ledger Status **DONE — built, publication pending owner text** (2026-12-23) — owner closure not recorded | `docs/planning/S4B_LEGAL_PRICING_DISCLOSURE_SCOPE_SPEC.md`; `artifacts/operation-glasshouse-s4b-2026-12-23/COMPLETED_LEDGER.md`; `APPROVALS.md` "Operation Glasshouse WP-06/S4b — legal, pricing and disclosure pages: Accepted (2026-12-22, owner) — Phase 85". Text approval (R-03) not given: all five pages stay 404/unlinked; no new flag |
| 86 | Operation Compass C-WP-05 — Budgets (customer workspace budgets) | **COMPLETE — owner closure recorded 2026-12-23 (Phase 86)** | `docs/planning/C_WP05_WORKSPACE_BUDGETS_SCOPE_SPEC.md`; `artifacts/operation-compass-cwp05-2026-12-23/COMPLETED_LEDGER.md`; `APPROVALS.md` "Operation Compass C-WP-05 — **COMPLETED (Phase 86, owner closure recorded 2026-12-23)**". Closure gates: 5385 passed, 11 skipped, 0 failed |
| 87 | Operation Glasshouse G-WP-05B — Dual-gateway FX multi-currency checkout | Accepted 2026-12-23; **implementation closure recorded 2026-12-23**; **§11.4 pre-enablement gate OPEN and unused**; S5 not started | `docs/planning/G_WP05B_DUAL_GATEWAY_FX_SCOPE_SPEC.md`; `artifacts/operation-glasshouse-g-wp05b-2026-12-23/LEDGER.md` and `pre-enablement/`; `APPROVALS.md` "Operation Glasshouse G-WP-05B — Dual-gateway FX multi-currency checkout: **Implementation closure recorded (2026-12-23, owner) — Phase 87**; pre-enablement gate (§11.4) **OPEN**". Clean-tree rerun 2026-12-23: 5440 passed, 11 skipped, 0 failed. Flags remain default-off (`cloud_account.enabled=false`, `billing.enabled=false`); unresolved owner gates: Paystack per-merchant currency entitlements incl. RWF, Polar sandbox proof (zero-decimal, partial-refund mapping), production pack/product/currency-route config and credentials, dated S4b text approval |
