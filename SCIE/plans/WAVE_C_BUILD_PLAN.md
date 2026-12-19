# SCIE Wave C — build plan (Operation PRAXIS)

**Authority:** `SCIE/SCIE_ARCHITECTURE_AND_BUILD_SPECIFICATION.md` (sole build authority).
**Release plan:** `SCIE/OPERATION_PRAXIS.md`.
**Base:** `main` at `cf1e720` (Wave B COMPLETED 2026-12-19: phases 67, 68, 76, 77).
**Scope of this plan:** Wave C = phases 69–70 (SCIE-06 Developer Output Optimizer, SCIE-07 MCP Context Optimizer).
**Starts only after:** Wave B gate report accepted (done — `SCIE-WaveB-gate-report-main-cf1e720-orchlead-2026-12-19.md`).
**Owner instruction:** "go" / "wave B must be declared COMPLETED before the wave C & D starts" (relayed 2026-12-19 00:47Z).
**Gate to leave the wave (OPERATION_PRAXIS):** exit codes and stderr preserved; tool contracts unchanged; benchmarked against RTK and MCP alternatives.

## 0. Standing constraints (every phase)

- `uv` only; ruff + mypy clean; full suite green at each merge (baseline `cf1e720`: 4710 passed / 18 skipped excluding the known Claude Code pin-drift failures in `tests/test_harness_conformance_r2b.py`; test counts to be re-measured on the phase base).
- Zero new runtime dependencies; any RTK-compatible adapter or MCP proxy is optional and subject to license/API review before it lands.
- `training_authorized` stays false. No secrets in reports. `main` is source of truth.
- No new auth, routing or provider-execution logic. No new module may emit a token to a provider or make a provider call.
- **NULL means unknown, never zero.** Only provider-reported numbers count.
- No lossy transformation without a valid recovery object (SCIE-05 recovery store); lossless transforms may run without one.
- Global compression default stays off; enablement per route, owner-approved. Never enable compression on a tool-bearing route until D8 is resolved.
- Safe mode is the default: `ContextIntelligenceSettings.enabled=False`, `mode=OBSERVE`.
- Do not create empty scaffolding: a module lands with the phase that implements it.
- Package location: `src/sabiroute/context_intelligence/` (existing packages: `compression/`, `recovery/`, `policy.py`, `dispatcher.py`).

## 1. Seam map (verified against `main@cf1e720`)

| Seam | Where | What lands there |
|---|---|---|
| Deterministic optimizers | `src/sabiroute/context_intelligence/compression/` (`terminal_compactor.py`, `deduplicator.py`, `content_type.py`, `base.py`) | SCIE-06 adapters reuse these; no second compactor |
| Recovery | `src/sabiroute/context_intelligence/recovery/` (`store.py`, `lossy.py`, `factory.py`, `api.py`) | lossy output carries `recovery_ref`; originals retrievable through the admin route |
| Policy / enablement | `context_intelligence/policy.py`, `config.py`, `src/sabiroute/config/validation.py` `OptimizationPolicy` | SCIE-06/07 opt-in under the same per-route, owner-approved enablement |
| Request transform seam | `src/sabiroute/request_transform/pipeline.py` (`run`, `request_is_tool_bearing`), `preview.py`, `bypass.py` | preview == actual transform; tool-bearing refusal unchanged |
| Savings ledger | `src/sabiroute/monitoring/savings_ledger.py` `compression_savings` (per-bucket, never summed) | SCIE-06/07 savings recorded per bucket from transform evidence |
| Admin routes | `src/sabiroute/api/admin.py`, `context_intelligence/api/routes.py`, `context_intelligence/recovery/api.py` | read-only views with admin auth |
| MCP tool surface | existing MCP tool proxy/registry (PL-15), `src/sabiroute/tools*` / `mcp*` modules as found on the phase base | SCIE-07 index and projection plug in there; no parallel registry |
| CLI / developer command seam | none on `main` at `cf1e720` — SCIE-06 defines the integration contract and adapters as new code | new package `context_intelligence/developer_output/` |

## 2. Wave C — Agent and MCP integrations (phases 69–70)

Gate to leave: exit codes and stderr preserved; tool contracts unchanged; benchmarked against RTK and MCP alternatives.

### Phase 69 — SCIE-06 Developer Output Optimizer

Branch: `feat/scie-06-developer-output` · PR into `main` · depends on 67, 68 · reviewer `review-r1` primary.

Deliverables (spec §9 SCIE-06):
- CLI/agent integration contract: a pure wrapper that accepts command output text plus its exit status and returns `(exit_status, stdout_text, stderr_text, transform_record)`. Exit status is passed through unchanged. stderr is never mixed into stdout.
- Adapters: git, test-runner, build and package-manager output. Each adapter reuses `terminal_compactor` / `log_compactor` and preserves the failing test names, identifiers, timestamps and error causes.
- Lossy adapter output (e.g. summarised test output) carries a `recovery_ref` from the SCIE-05 store; when the store is unavailable the pass-through original is returned.
- RTK comparison benchmark: a recorded fixture set (no credentials, scrubbed) comparing token counts, wall-clock and correctness (exit status, stderr byte-equal, failing names present) against the uncompacted baseline and RTK where RTK is available locally; token reduction alone is not a result.
- Optional RTK-compatible adapter only after license/API review; document the review outcome.
- Installer and configuration documentation: `docs/scie-06-developer-output-optimizer.md` covering config keys (default off), permissions and the recovery path.
- Tests: exit codes (0, 1, 2, signal), stderr verbatim and distinguishable, failed tests individually identifiable, recovery object present for every lossy transform, lossless path needs no recovery, disabled config is byte-identical, preview == actual, tool-bearing refusal, secret scrub in fixtures. Minimum 12 tests.

Seam: `context_intelligence/developer_output/` package; no change to provider calls or auth.

### Phase 70 — SCIE-07 MCP Context Optimizer

Branch: `feat/scie-07-mcp-context` · PR into `main` · depends on 64, 67, 68 (all on main); runs after 69 in merge order.

Deliverables (spec §9 SCIE-07):
- MCP tool index: a derived, read-only projection of connected tools (names, parameter schemas, required fields, enum values, versions) from the existing MCP surface. No parallel registry; it is a view.
- Lazy full-schema retrieval: tools listed with names/short descriptions by default; full schema fetched on demand via an admin-auth route.
- Schema integrity/version tracking: hash of each tool schema; a changed or removed tool invalidates the stored index entry (version visible to callers).
- Safe response projection: large tool responses projected (lossless where possible, otherwise with `recovery_ref` from SCIE-05); omission is always flagged with pagination/truncation metadata.
- Pagination and truncation metadata: `omitted`, `next_cursor`, `total`, `truncated` fields on projected responses.
- Optional proxy/plugin integration: documented, opt-in, behind the same per-route owner-approved enablement; default off.
- Tests: tool names and parameter contracts unchanged, required fields and enum values preserved, tool output indicates omission, recovery and authorization tests (admin auth on index routes; tenant boundary on recovery), disabled config is byte-identical. Minimum 12 tests.

Seam: `context_intelligence/mcp/` package (or the phase-base MCP module if one exists); read-only views over the existing MCP surface.

## 3. Wave C gate and report (OPERATION_PRAXIS)

Before Wave D starts, an orch-lead gate run on a clean `git archive origin/main` must show:
- phases 69 and 70 merged to main with SHAs and review artifacts;
- ruff + mypy clean; full suite green excluding the known pin-drift file; zero new runtime deps (`pyproject.toml` and `uv.lock` identical to `cf1e720`);
- exit codes and stderr preserved (tests); tool contracts unchanged (tests); RTK and MCP-alternative benchmarks present in the repo;
- every lossy output has a recovery object; savings per bucket; safe mode default; `training_authorized` false.
- Gate report written to `~/.openrig/shared-docs/rigs/factory/state/review/SCIE-WaveC-gate-report-main-<sha>-<seat>-<date>.md`; Wave C declared COMPLETED only after orch-lead accepts it.

## 4. Done (Wave C)

Phases 69, 70 merged to main with evidence (test counts, ruff/mypy, SHA, PR number); `docs/planning/PHASE_MAP.md` rows 69/70 marked Completed; `SCIE/README.md` Wave C status updated; Wave C gate report posted and accepted. Wave D starts only after that.

## 5. Per-phase handoff protocol (as Wave A/B)

- Each phase: branch off `origin/main`, PR into `main`, reviewer `review-r1` primary (never the authoring seat).
- Orchestrator routes each phase PR to `review-r1`; the owner merges; orch-lead verifies tree/patch-id on the merge and re-runs the suite on a clean archive before the next phase.
- Docs for the wave (PHASE_MAP, SCIE/README, APPROVALS) land in a docs-only PR after the gate is accepted.
