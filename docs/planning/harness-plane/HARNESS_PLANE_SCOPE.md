> **QUARANTINED (D3, 2026-12-17).** Historical planning record from the Copilot-assisted period.
> Retained for provenance. The Copilot mention below is a competitor's integration list, not a
> SabiRoute capability. Re-verify before acting on anything here.

# SabiRoute Harness Plane: scope, decisions and sequencing

Prepared 27 November 2026. Product name: **SabiCrew** (owner's choice, see D-10). Companion documents: `ADR-002_harness_plane_architecture.md`, `FS-007_harness_connect.md`, `FS-008_seat_supervisor_and_team_spec.md`, `HARNESS_MANIFEST_SPEC_v1.md`, `reference/OPENRIG_TEARDOWN.md`, `reference/HARNESS_COMPAT_MATRIX.md`.
**SabiRoute base commit:** last verified `9f162dede9f1320ec52f6cc654e1269b2e1e7e10` on 2026-11-22; the repository history was rewritten since, so re-verify in R-0. Effort figures are my estimates in ideal builder-days, not measurements.

## Goal
Let a user run **any coding harness with any model**, not only Claude Code and Codex, through one control plane: SabiRoute supplies the models, the keys, the budgets, the telemetry and the memory; a declarative **harness manifest** teaches SabiRoute how to connect each harness. The goal is to beat the alternatives for the target user (D-01). That is a goal to prove with measurements, not a claim.

## Why this is worth building (evidence, see the teardown)
- **[Verified]** OpenRig orchestrates teams of harnesses, but it has no model plane: each harness uses its own login and model configuration, and community harnesses do not get the model, guidance or skills placed for them. Its roadmap lists a general way to plug in any CLI as an open design question. It is large (200 migrations, 104 CLI command files, 2,268 test files), active and Apache-2.0.
- **[Verified]** Claude Code documents gateway connection by environment variables; Codex custom providers need the OpenAI Responses protocol (per three third-party guides); OpenCode accepts an OpenAI-compatible custom provider. SabiRoute currently exposes only `/v1/chat/completions`, so FS-001 (Anthropic Messages, Responses, `/v1/models`) is a prerequisite for Claude Code and Codex.
- **[Per earlier planning files, not re-verified]** OmniRoute documents setup helpers for Claude Code, Codex, Cursor, OpenCode, Cline and Copilot. Setup helpers are the part to match; per-seat identity, budgets and telemetry are the part to beat.

## Competitive thesis (to be proven)
| Where others lead | Where SabiRoute can win |
|---|---|
| OpenRig: team orchestration, messaging and queues, TUI, mature tests | **One model plane for any harness**: any provider's model inside any harness, with per-seat keys, budgets, route decisions and cost provenance |
| OmniRoute: breadth of agent setup helpers | **Wire-level seat telemetry** that needs no harness cooperation; **safe configuration** (isolated homes, journal, undo); an open, testable manifest with a public compatibility matrix |
| OpenRouter: hosted catalog and billing | **Self-hosted control** with evidence: capability gating where unknown stays unknown |

## Proposed decisions (owner accepts in `APPROVALS_ADDENDUM.md`)
| ID | Decision | Recommended |
|---|---|---|
| D-07 | Build order: Harness Connect (R-0 to R-2b) **before** memory Slice B | Yes. It is visible, builds on the Kit, and ADR-001 design work can continue in parallel |
| D-08 | Architecture: phased native Harness Plane plus OpenRig interop (ADR-002 option C), not a rewrite and not a hard dependency | Yes |
| D-09 | Licensing posture: independent Python implementation; no OpenRig code or text copied; Apache-2.0 obligations honored if anything is reused; no OpenRig branding | Yes |
| D-10 | The capability is named **SabiCrew** (owner's choice, 28 Nov 2026; replaces the earlier placeholder). Run a name-conflict and trademark check before public release | Decided by owner; check pending |
| D-11 | Least-privilege default for every seat; full access only by explicit per-seat flag with a recorded reason | Yes (consistent with D-04) |
| D-12 | Seat keys are ephemeral per launch, hashed at rest, revoked on stop; proposed default lifetime 12 hours (owner can change) | Yes |

D-01 to D-06 from `SCOPE_v1.md` still apply.

## Queue items (extends the status board)
| ID | Item | Document | Depends on | Ideal days (est.) |
|---|---|---|---|---|
| R-0 | Harness discovery and verification (read-only): verify the compatibility matrix on this machine, inspect SabiRoute key, budget and telemetry code | `prompts/21_harness_discovery_for_claude_code.md` | S0, D1 | 2-3 |
| R-1 | Manifest v1: spec, parser and validator, renderer, registry loader, conformance runner, reference manifest for OpenCode (works with today's chat route) | FS-007 (H0, H1, H4) | R-0, K-1 | 8-12 |
| R-2 | Seats: ephemeral seat keys, virtual-model binding, budgets and limits, capability gating, wire telemetry, per-seat cost ledger, `sabiroute seat connect` | FS-007 (H2, H3, H5) | R-1, A-1, A-2 | 10-15 |
| R-2b | Claude Code and Codex manifests | FS-007 (H6) | R-2, K-2, K-3 | 3-5 |
| R-3 | Seat supervisor: up, down, ps, logs, attach; isolated homes; change journal and undo; permission profiles | FS-008 | R-2b | 12-18 |
| R-4 | Team spec (`sabicrew.yaml`), role guidance, shared memory across seats | FS-008, ADR-001 | R-3, B-1 | 6-10 |
| R-5 | OpenRig interop: export community-harness presets; import a subset of rig specs | FS-008 | R-3 | 4-6 |
| R-6 | Community registry: signed or checksummed manifests, conformance badges | later FS | R-1 | 4-6 |
| L-6 | Seat messaging and queues (or integrate OpenRig for this) | later ADR | R-4 | not estimated |
| L-7 | TUI or dashboard | later | R-3 | not estimated |
| L-8 | Sandboxed execution platforms | later ADR | R-3 | not estimated |
| L-9 | Remote hosts for seats | later ADR | R-3 | not estimated |
Totals: R-0 to R-2b = **23 to 35** days (Harness Connect). R-3 to R-6 = **26 to 40** days.

## Sequencing
Existing plan (from `SCOPE_v1.md`): Phase 0 hygiene 1-2, Slice A 19, Kit 19-25, Slice B 33.
Recommended with D-07: **Demo 1** after Phase 0 + A + Kit = 39 to 46 days; **Demo 3 (Harness Connect)** after R-0 to R-2b = 62 to 81 days; **memory demo** after Slice B = 95 to 114 days. At about two working days a week that is roughly 31 to 41 weeks to Demo 3 and 48 to 57 weeks to the memory demo (assumption; replace with your availability).
R-1 with OpenCode can start as soon as S0 and `GET /v1/models` (K-1) are done, because OpenCode works over the chat route SabiRoute already has.

## Demo 3 script (after R-2b)
From one terminal, three seats: `sabiroute seat connect opencode --model <virtual-model-A>`, then `claude-code` with model B and `codex` with model C. Show: three harnesses, three different models, one endpoint; per-seat keys that cannot reach admin or other seats; a per-seat ledger with token and cost provenance (estimate, reported, unknown kept unknown); one seat hitting its budget and what its harness shows; the route-decision record for a request; the public compatibility matrix with tested and untested rows. No "better than OpenRig" claim.

## Proof gates
1. **Compatibility matrix** published by harness and version, with tested and untested clearly marked.
2. **Config isolation:** hashes of the user's global harness configs are identical before and after a connect/disconnect cycle.
3. **Telemetry accuracy:** state inference (working, idle, blocked, degraded, unknown) scored against scripted ground truth; report the unknown rate.
4. **Cost reconciliation** against upstream-reported usage on synthetic runs.
5. **Time to first prompt** via `seat connect` versus manual configuration on a clean machine, N runs per harness.
6. **Security tests** from ADR-002 (key scope, manifest abuse, path traversal, secret redaction).
7. **Conformance suite** pass for every manifest marked tested.

## Non-goals
Rebuilding OpenRig's messaging, queue, workflow or TUI features; supporting every harness; a hosted multi-user service; any claim of superiority without a published measurement.

## Risks and mitigations
| Risk | Mitigation |
|---|---|
| Harness CLIs change flags often | Version-pinned manifests, `verified_against`, a CI job that runs conformance against pinned versions, untested rows shown as untested |
| Protocol fidelity (streaming, tool calls) is the main technical risk | FS-001 conformance first; stub-upstream tests before real harness tests |
| Vendor terms may restrict some harness and gateway combinations | Read terms before documenting a harness as supported [Unverified today] |
| Solo capacity | One item per call, hard sequencing, interop instead of rebuilding OpenRig features |
| OpenRig is large and moving fast | Be its model plane (export presets) rather than its competitor on orchestration |
| Scope creep into a full agent-team product | Non-goals above; L-6 to L-9 stay deferred until Harness Connect is proven |

## Rules carried over
No ML-router claims; no "nobody has this" claim without a recorded search; unknown stays unknown; secrets never printed, logged or stored; all work inside authorized scope and the accepted documents.

## Gateway boundary

Fleet work stays in this plane, outside the gateway. [TBR-11 fleet boundary confirmation](../TBR-11_fleet_boundary_confirmation.md) records the owner-accepted boundary and the tests that keep it true.
