# SCIE — SabiRoute Context Intelligence Engine

**Release name:** **Operation PRAXIS** (OP PRAXIS) — the full SCIE build and its
first version release.

This folder is the home for every SCIE workflow and build artefact, including
the token-saving mechanisms that predate SCIE.

## Contents

| File | What it is |
|---|---|
| [SCIE_ARCHITECTURE_AND_BUILD_SPECIFICATION.md](SCIE_ARCHITECTURE_AND_BUILD_SPECIFICATION.md) | **The sole source of truth.** Architecture, work packages SCIE-01..SCIE-14, parameters, tech stack, plugin/skill decisions, phase mapping |
| [EXISTING_TOKEN_SAVINGS.md](EXISTING_TOKEN_SAVINGS.md) | Verified state of the four pre-SCIE token-saving mechanisms, and which §6 strategies are actually built (none) |
| [OPERATION_PRAXIS.md](OPERATION_PRAXIS.md) | The release plan: waves, gates, what "done" means |

## Authority

The specification in this folder is the **only** build authority for SCIE.

`docs/business/D15-token-economics-and-compression-strategy.md` is an **idea
source**, not a specification. Four of its items were approved by the owner on
2026-12-17 and are specified in full inside the spec:

| D15 item | Approved as | Phase |
|---|---|---:|
| TE-1 cache-hit accounting | SCIE-02 (added deliverable) | 65 |
| TE-2 cache alignment | SCIE-03 (added deliverable) | 66 |
| TE-3 savings ledger | SCIE-13 (new work package) | 76 |
| TE-4 per-route R6.4 enablement | SCIE-14 (new work package) | 77 |

Nothing else from D15 enters the build without its own owner approval.

## Phase map

SCIE occupies **phases 64–77** and **SCIE Waves A–E**, separate from the
remediation waves 0–9.

| Wave | Phases | Work packages |
|---|---|---|
| A — Observe | 64–66 | SCIE-01, SCIE-02 (+TE-1), SCIE-03 (+TE-2) |
| B — Safe deterministic optimization | 67, 68, 76, 77 | SCIE-04, SCIE-05, SCIE-13, SCIE-14 |
| C — Agent and MCP integrations | 69, 70 | SCIE-06, SCIE-07 |
| D — Retrieval intelligence | 71–73 | SCIE-08, SCIE-09, SCIE-10 |
| E — Advanced and Cloud | 74, 75 | SCIE-11, SCIE-12 |

## Wave A status (phases 64-66)

Wave A is **Complete** on `main` (observe-only; no request-path behaviour
changes while `context_intelligence` and `cache_alignment` are disabled, the
defaults):

| Phase | Work package | PR -> merge SHA | Tests |
|---|---|---|---|
| 64 | SCIE-01 contracts, config, policy skeleton, observe-only inspector | #284 -> `7d9793c` | `tests/test_scie_01_contracts.py` |
| 65 | SCIE-02 token accounting + TE-1 cache-hit accounting | #285 -> `077a186` | `tests/test_scie_02_accounting.py`, `tests/test_te1_cache_accounting.py` |
| 66 | SCIE-03 prompt-cache intelligence + TE-2 cache alignment | #287 -> `119572c` | `tests/test_scie_03_cache_alignment.py` |

Evidence (on `119572c`): ruff clean, mypy `src` clean (283 files), full suite
4587 passed / 18 skipped excluding the pre-existing
`tests/test_harness_conformance_r2b.py` pin-drift; zero new runtime
dependencies (`pyproject.toml` / `uv.lock` unchanged since `773fa73`).

Carry-forwards (non-blocking): `test_observe_inspection_never_mutates_generated_corpora[17]`
in `tests/test_scie_01_contracts.py` is wall-clock sensitive (25 ms inspection
deadline; a 17-message corpus occasionally overruns on a loaded machine - the
file passes alone and the full suite passes). Fix belongs to a phase-64
follow-up, not Wave B scope.

## Wave B status (phases 67, 68, 76, 77)

Wave B is **Complete** on `main` at `cf1e720` (2026-12-19); gate report
`SCIE-WaveB-gate-report-main-cf1e720-orchlead-2026-12-19.md` PASSED.

| Phase | Work package | PR -> merge SHA | Tests |
|---|---|---|---|
| 67 | SCIE-04 deterministic compression engine | #289 -> `429b422` | `tests/test_scie_04_compression.py` |
| 68 | SCIE-05 CCR and recovery infrastructure | #290/#293 -> `9dd0046` | `tests/test_scie_05_recovery.py` |
| 76 | SCIE-13 savings ledger (TE-3) | #291/#294 -> `bae09b1` | `tests/test_scie_13_savings_ledger.py` |
| 77 | SCIE-14 per-route R6.4 enablement (TE-4) | #292/#295 -> `cf1e720` | `tests/test_scie_14_r64_routes.py` |

Evidence (clean archive of `cf1e720`): ruff clean, mypy `src` clean (304 files),
full suite 4710 passed / 18 skipped excluding the pre-existing
`tests/test_harness_conformance_r2b.py` pin-drift, `tests/test_scie_*.py` 223
passed, zero new runtime dependencies (`pyproject.toml` / `uv.lock` unchanged
since `773fa73`).

Gate items: every lossy transform has a recovery object; savings are reported
per bucket and never summed; safe mode is the default (`enabled=False`,
`mode=OBSERVE`; SAFE allows only lossless optimizers; per-route enablement is
owner-approved; tool-bearing routes refused until D8).

Note: #290/#291/#292 were first merged into their stacked bases; the re-open PRs
#293/#294/#295 carried the same reviewed trees onto `main` (tree equality
confirmed by review-r1).

## Wave C status (phases 69, 70)

Wave C is **Complete** on `main` at `7b7e60f` (2026-12-20); gate report
`SCIE-WaveC-gate-report-main-7b7e60f-orchlead-2026-12-20.md` PASSED.

| Phase | Work package | PR -> merge SHA | Tests |
|---|---|---|---|
| 69 | SCIE-06 Developer Output Optimizer | #297 -> `75abf3a` | `tests/test_scie_06_developer_output.py` |
| 70 | SCIE-07 MCP Context Optimizer | #298 -> `dab5fc8` | `tests/test_scie_07_mcp_optimizer.py` |

Evidence (clean archive of `7b7e60f`): ruff clean, mypy `src` clean (320 files),
full suite 4834 passed / 18 skipped excluding the pre-existing
`tests/test_harness_conformance_r2b.py` pin-drift, `tests/test_scie_*.py` 347
passed, zero new runtime dependencies (`pyproject.toml` / `uv.lock` identical
to `cf1e720`).

Gate items: exit codes and stderr preserved; tool contracts unchanged;
benchmarked against RTK (`rtk_not_available`) and MCP alternatives
(`mcp-compressor-approximation`), honestly labelled; portable agent skills
present; every lossy output has a recovery object; savings per bucket visible;
safe mode is the default; `training_authorized` false.

## Wave D status (phases 71, 72, 73)

Wave D is **Complete** on `main` at `f3ed202` (2026-12-20); gate report
`SCIE-WaveD-gate-report-main-f3ed202-orchlead-2026-12-20.md` PASSED.

| Phase | Work package | PR -> merge SHA | Tests |
|---|---|---|---|
| 71 | SCIE-08 Query-aware context retrieval | #303 -> `d020898` | `tests/test_scie_08_query_retrieval.py` (32) |
| 72 | SCIE-09 Codebase intelligence | #304 -> `d02b37e` | `tests/test_scie_09_codebase_intelligence.py` (32) |
| 73 | SCIE-10 Conversation context management | #305 -> `f3ed202` | `tests/test_scie_10_conversation_management.py` (29) |

Evidence (clean archive of `f3ed202`): ruff clean, mypy `src` clean (344 files),
full suite 4927 passed / 18 skipped excluding the pre-existing
`tests/test_harness_conformance_r2b.py` pin-drift, `tests/test_scie_*.py` 440
passed, zero new runtime dependencies (`pyproject.toml` / `uv.lock` identical
to `cf1e720`), `training_authorized` false, safe mode default (`enabled=False`,
`mode=OBSERVE`).

Gate items: every extracted span carries provenance; index freshness visible;
originals retrievable via recovery objects; relevance evaluation vs
full-context baselines present (`docs/benchmarks/scie-08-query-retrieval.json`);
licenses reviewed (stdlib only); every lossy operation has a recovery object;
savings per bucket visible; safe mode default; `training_authorized` false.

## Wave E status (phases 74, 75)

Wave E is **Complete** on `main` at `3d928ed` (2026-12-20); gate report
`SCIE-WaveE-gate-report-main-3d928ed-orchlead-2026-12-20.md` PASSED.

| Phase | Work package | PR -> merge SHA | Tests |
|---|---|---|---|
| 74 | SCIE-11 Semantic compression backend | #309 -> `4e596f2` | `tests/test_scie_11_semantic_backend.py` (56) |
| 75 | SCIE-12 Self-host control-plane hooks | #310 -> `3d928ed` | `tests/test_scie_12_control_plane_hooks.py` (33) |

Evidence (clean archive of `3d928ed`): ruff clean, mypy `src` clean (356 files),
full suite 5016 passed / 18 skipped excluding the pre-existing
`tests/test_harness_conformance_r2b.py` pin-drift, `tests/test_scie_*.py` 529
passed, zero new runtime dependencies (`pyproject.toml` / `uv.lock` identical
to `f3ed202`), `training_authorized` false, safe mode default
(`enabled=False`, `mode=OBSERVE`).

Gate items: semantic backend protocol with optional lazy LLMLingua-2 adapter
off by default; protected classes never sent to a backend; quality gate and
budgets enforced; recovery refs mandatory; net savings with unknown=None and
never summed; self-host control-plane hooks only, no tenant/quota/org
semantics.

## Sequencing

SCIE does **not** start until remediation waves 0–9 are declared COMPLETED.
That is the owner's 2026-12-16 re-sequence and it still holds.
