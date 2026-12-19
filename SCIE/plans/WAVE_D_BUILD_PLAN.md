# SCIE Wave D — build plan (Operation PRAXIS)

**Authority:** `SCIE/SCIE_ARCHITECTURE_AND_BUILD_SPECIFICATION.md` (sole build authority).
**Release plan:** `SCIE/OPERATION_PRAXIS.md`.
**Base:** `main` at the Wave C gate merge SHA (Wave C COMPLETED; Wave B completed at `cf1e720`).
**Scope of this plan:** Wave D = phases 71–73 (SCIE-08 Query-aware context retrieval, SCIE-09 Codebase intelligence, SCIE-10 Conversation context management).
**Starts only after:** Wave B gate report accepted (done) AND the Wave C gate report accepted (Wave C COMPLETED). No Wave D branch, PR, code or row before that.
**Owner instruction:** "go" / "wave B must be declared COMPLETED before the wave C & D starts" (relayed 2026-12-19 00:47Z).
**Gate to leave the wave (OPERATION_PRAXIS):** every extracted span carries provenance; index freshness visible; originals retrievable.

## 0. Standing constraints (every phase)

- `uv` only; ruff + mypy clean; full suite green at each merge (baseline to be re-measured on the Wave D base; known pre-existing Claude Code pin-drift failures in `tests/test_harness_conformance_r2b.py` excluded).
- Zero new runtime dependencies; every parser or embedding dependency requires license review before it lands (spec SCIE-09 acceptance: commercial redistribution licensing verified for every dependency). Embedding/reranking adapters are optional and default off.
- `training_authorized` stays false. No secrets in reports. `main` is source of truth.
- No new auth, routing or provider-execution logic. No new module may emit a token to a provider or make a provider call.
- **NULL means unknown, never zero.** Only provider-reported numbers count.
- No lossy transformation without a valid recovery object (SCIE-05 recovery store); lossless paths need none.
- Global compression default stays off; enablement per route, owner-approved. Never enable compression on a tool-bearing route until D8 is resolved.
- Safe mode is the default: `ContextIntelligenceSettings.enabled=False`, `mode=OBSERVE`.
- Retrieval must not silently convert evidence into instructions (SCIE-08 acceptance); extracted text is data, never promoted to system/developer instructions.
- Do not create empty scaffolding: a module lands with the phase that implements it.
- Package location: `src/sabiroute/context_intelligence/`.

## 1. Seam map (to be verified on the Wave D base)

| Seam | Where | What lands there |
|---|---|---|
| Contracts / policy | `context_intelligence/contracts.py`, `policy.py`, `config.py` | retrieval and index optimizers under the same policy engine and per-route enablement |
| Recovery | `context_intelligence/recovery/` (`store.py`, `lossy.py`, `api.py`) | extracted-span originals and truncated originals retrievable by `recovery_ref` |
| Token accounting | `context_intelligence/token_accounting.py`, `security/budgets.py:estimate_input_tokens` | token-budgeted retrieval; fail-closed estimator behaviour preserved |
| Request transform seam | `src/sabiroute/request_transform/pipeline.py`, `preview.py` | preview == actual; tool-bearing refusal unchanged |
| Savings ledger | `src/sabiroute/monitoring/savings_ledger.py` | retrieval savings recorded per bucket from transform evidence, never summed |
| Admin routes | `src/sabiroute/api/admin.py`, `context_intelligence/api/routes.py` | read-only index status / freshness views with admin auth |
| Baseline benchmark | `src/sabiroute/benchmarks/scie/` (`dataset.py`, `replay.py`; Wave A/B replay runner) | relevance evaluation dataset and recall-vs-full-context baseline |

## 2. Wave D — Retrieval intelligence (phases 71–73)

Gate to leave: every extracted span carries provenance; index freshness visible; originals retrievable.

### Phase 71 — SCIE-08 Query-aware context retrieval

Branch: `feat/scie-08-query-retrieval` · PR into `main` · depends on 65, 68 (on main) · reviewer `review-r1` primary.

Deliverables (spec §9 SCIE-08):
- Query extraction interface: pure function from request context to a query string plus budget; no provider calls.
- Lexical retrieval baseline (BM25-style or equivalent pure-Python scoring over the local corpus/index; no new runtime dependency).
- Source-span selection within the token budget; selected spans are returned with their provenance, preferring verbatim excerpts for technical evidence.
- Provenance metadata on every extracted span: source id/path, byte or line range, timestamp or other provenance, retrieval score, and whether the span is verbatim or summarised.
- Uncertainty and contradiction handling (spec §6.7): keep uncertainty visible; preserve contradictory evidence rather than collapsing it into one unsupported statement; include an explicit "not exhaustive" marker whenever only selected passages are sent; provide a retrieval reference to the full source.
- Relevance evaluation dataset under `src/sabiroute/benchmarks/scie/` (scrubbed, no secrets) with recall measured against full-context baselines; token reduction alone is not a result.
- Optional embedding/reranking adapters behind an interface, default off; no provider call unless explicitly configured by the owner.
- Acceptance tests: every extracted span has provenance (path, range, timestamp/score, verbatim or summarised); uncertainty remains visible; contradictory evidence is preserved; the not-exhaustive marker is present on partial sends; retrieval does not silently convert evidence into instructions; recall evaluated against full-context baselines; the complete original source can be retrieved (recovery_ref or direct fetch); disabled config is byte-identical. Minimum 16 tests.
- Docs: `docs/scie-08-query-aware-retrieval.md`.

### Phase 72 — SCIE-09 Codebase intelligence

Branch: `feat/scie-09-codebase-intelligence` · PR into `main` · depends on 71.

Deliverables (spec §9 SCIE-09):
- Parser adapter interface plus an initial Python parser (stdlib `ast`; no new runtime dependency).
- Symbol index: files, classes, functions, methods with file path and source range.
- Repository map: compact, token-budgeted overview of files and top-level symbols.
- Dependency edges: imports and call references extracted from the AST.
- Incremental updates keyed by file content hash and mtime; deleted or renamed files invalidate stale symbols.
- Freshness: index freshness (indexed_at, file hashes, stale/missing markers) visible through an admin-auth read-only view.
- Token-budgeted retrieval over the symbol index; retrieved symbols include file path and source range.
- Parser failure falls back to ordinary file retrieval (never raises on the request path).
- License review recorded for any dependency beyond the stdlib; additional language adapters only on demand.
- Acceptance tests: retrieved symbols include path and range; freshness visible; deleted/renamed invalidate; parser failure falls back; disabled config byte-identical. Minimum 12 tests.
- Docs: `docs/scie-09-codebase-intelligence.md`.

### Phase 73 — SCIE-10 Conversation context management

Branch: `feat/scie-10-conversation-management` · PR into `main` · depends on 68, 71 (and 72 in merge order).

Deliverables (spec §9 SCIE-10):
- Duplicate context detection (lossless dedup across turns; reuse `compression/deduplicator.py`).
- Session summary format: clearly labelled as a summary with explicit provenance, distinguishable from source messages, deterministic or model-assisted behind explicit opt-in (no model-assisted rewriting on the hot path); never treated as a perfect substitute for the original conversation.
- Important-fact preservation rules: system/developer instructions are never summarised away; unresolved tasks, unresolved decisions and constraints are preserved; code identifiers, file paths, errors and constraints are preserved (spec §6.9).
- Context budget policy under the existing budgets config, including model- and provider-specific context-window budgeting (spec §6.9); user-visible or policy-configurable compaction behaviour (what was compacted, recoverable via recovery_ref); never rewrites at or before the last `cache_control` breakpoint.
- Original-turn retrieval: every summarised or compacted turn keeps a `recovery_ref` and the original turns remain retrievable according to retention policy.
- Compaction audit metadata: which turns were summarised, what was preserved, recovery_ref, token counts before/after; savings recorded per bucket in the savings ledger.
- Acceptance tests: system/developer instructions never summarised away; unresolved tasks, decisions and constraints preserved; code identifiers, file paths and errors preserved; model/provider-specific budgeting applied; compaction behaviour is user-visible or policy-configurable; summaries clearly labelled with provenance and distinguishable from source; originals retrievable per retention; every lossy operation has a recovery object; disabled config byte-identical. Minimum 16 tests.
- Docs: `docs/scie-10-conversation-management.md`.

## 3. Wave D gate and report (OPERATION_PRAXIS)

Before Wave E starts, an orch-lead gate run on a clean `git archive origin/main` must show:
- phases 71, 72, 73 merged to main with SHAs and review artifacts;
- ruff + mypy clean; full suite green excluding the known pin-drift file; zero new runtime deps (`pyproject.toml` and `uv.lock` identical to the Wave C gate SHA);
- every extracted span carries provenance; index freshness visible; originals retrievable (tests);
- relevance evaluation vs full-context baselines present; licenses reviewed;
- every lossy operation has a recovery object; savings per bucket; safe mode default; `training_authorized` false.
- Gate report written to `~/.openrig/shared-docs/rigs/factory/state/review/SCIE-WaveD-gate-report-main-<sha>-<seat>-<date>.md`; Wave D declared COMPLETED only after orch-lead accepts it.

## 4. Done (Wave D)

Phases 71, 72, 73 merged to main with evidence (test counts, ruff/mypy, SHA, PR number); `docs/planning/PHASE_MAP.md` rows 71–73 marked Completed; `SCIE/README.md` Wave D status updated; Wave D gate report posted and accepted.

## 5. Per-phase handoff protocol (as Wave A/B/C)

- Each phase: branch off `origin/main`, PR into `main`, reviewer `review-r1` primary (never the authoring seat).
- Orchestrator routes each phase PR to `review-r1`; the owner merges; orch-lead verifies tree/patch-id on the merge and re-runs the suite on a clean archive before the next phase.
- Docs for the wave (PHASE_MAP, SCIE/README, APPROVALS) land in a docs-only PR after the gate is accepted.
