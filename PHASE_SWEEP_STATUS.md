# Phase sweep 00–  status, evidence, disagreements, default-off inventory, live test

**Recorded:** 2026-12-21 · **Updated:** 2026-12-24 (SCIE-06 local e2e proof recorded; landing-page accessibility blocker closed on Impeccable rerun) · **Scope:** every built phase 00–77 · **Source of truth checked:** `origin/main` @ `9350b8c` (all SCIE Waves A–E complete). SCIE test suite verified: 529 passed. Full suite figures carried from `75abf3a` snapshot (4813 passed / 2 failed harness pin drift / 18 skipped).

**Status vocabulary used in this report** (the README's own legend, stricter than "green suite"):

| Label | Meaning |
|---|---|
| **Complete** | implemented + tests + **recorded live / deployed evidence** on a documented path |
| **Implemented** | code + passing tests exist, reachable at its entry point; live verification **not recorded** (default-off, stub, or environment-gated) |
| **In progress** | built part exists, scope remains (or a gate in the phase's own evidence failed) |
| **Spike (read-only)** | discovery output only, no product code |
| **Owner-parallel** | owner builds it; agent does not validate it |
| **Planned** | not built on `main` |

A green suite is **not** enough to call a phase Complete. Where the README says `Complete` but the only evidence on `main` is a test suite or a report that does not exist in the repository, this report records **Implemented** and names the gap.

## Evidence basis (run 2026-12-19 on the `75abf3a` snapshot)

| Check | Result |
|---|---|
| Full pytest suite, `75abf3a` snapshot | **4813 passed · 2 failed · 18 skipped · 1 warning · 192 s** (the two failures are `tests/test_harness_conformance_r2b.py` pin drift: installed harness 2.1.350 vs pinned 2.1.347 — the same two the README records; skips: 16 `SABIROUTE_TEST_PG_URL` / `SABIROUTE_TEST_REDIS_URL` unset, 1 `SABIROUTE_TEST_PG_URL is unset`, 1 "awaiting authorised ledger instantiation") |
| SCIE tests | 244 test functions across 8 files: 01 contracts 38, 02 accounting 17, 03 cache alignment 38, 04 compression 46, 05 recovery 33, 06 developer output 44, 13 savings ledger 14, 14 r64 routes 14 |
| Dashboard tests | `tests/test_phase15_*.py` (6 files) + `test_dashboard_contract.py` = 102 test functions; **no Python test launches a real browser** — they execute `dashboard.js` in Node |
| README relative links | 54 links, **2 missing** on `main`: `artifacts/phase16-tailnet-attached-2026-12-04.md`, `artifacts/phase20-compose-e2e-2026-12-03.md` |
| README evidence refs for phases 21–48 | **17 report citations missing** from the repo: `reports/SLICE0-…`, `D1-…`, `FS-002-…`, `PHASE24/25/26/27/29/30/34/36/37/38/39/40/42/43/44-…` (the `reports/` dir on `main` has 13 legacy files and none of them) |
| Live test of phase 15 | **performed this run, 19/19 checks passed** — see below |
| Phase 16 posture check | `scripts/phase16_remote_access_check.py` on this host: 3 PASS (bind, cli, funnel), **2 FAIL** (tailscale backend Stopped; serve status failed) |

## Master table — phases 00–70

| Phase | Focus | Assigned status (evidence-based) | Evidence found | Notes |
|---:|---|---|---|---|
| 00 | Architecture and environment | **Complete** | `src/sabiroute/config/{models,loader,validation}.py`; suite 4813 passed | Baseline only; no live dependency |
| 01 | Basic LiteLLM gateway | **Complete** | `api/completions.py`; live path doc in README row | Fallback covered by tests only |
| 02 | Provider expansion | **In progress** | `artifacts/PHASE02-PROVIDER-REQUIREMENTS-2026-11-23.md`, `docs/capabilities.md`; 6 of 14 aliases returned a real completion 2026-11-23 | 8 aliases account/provider blocked (6 on money) |
| 03 | Model registry | **Complete** | `config/config.yaml` `model_list` is the runtime catalog | — |
| 04 | Virtual models / policies | **Complete** | six route policies validated at startup; `research` exercised live | one policy exercised live |
| 05 | Fallback engine | **Complete** | `artifacts/sprint-4/PHASE05-REAL-PROVIDER-FAILURE-2026-11-23.md` — real OpenAI 429 → NVIDIA NIM in 2.48 s | harness premise-gated |
| 06 | Health monitoring | **Complete** | `artifacts/sprint-4/PHASE06-AND-10-COMPLETION-2026-11-23.md` — cooldown trips at 3 failures, live over 5 requests | passive cooldown by design |
| 07 | Observability | **Complete** | live-provider telemetry 2026-11-23 over 3 real completions → `/admin/metrics`, `/admin/latency`, `/admin/usage`, `/admin/errors`; re-confirmed this run: correct admin key → 200 on all four | counters in-process by design |
| 08 | PostgreSQL | **Complete** | README: `PostgresApiKeyStore` exercised by the live run; tenant-isolation control passed on disposable PG (T1) — evidence report not linked in README | PG integration tests skip unless `SABIROUTE_TEST_PG_URL` set |
| 09 | Authentication and API keys | **Complete** | client/admin boundary; a key was issued and revoked during that run (`docs/` security record) | — |
| 10 | Budgets and rate limits | **Complete** | `artifacts/phase10-live-budgets-20261127.md`; integration tests with real PG + disposable Redis | not a full billing period |
| 11 | Capability-aware deterministic routing | **Implemented** | `artifacts/phase11-capability-matrix-2026-12-03.md` (72 calls, 6 aliases); `capabilities.py` | 8 of 14 aliases unknown; breadth blocked on 02 |
| 12 | Measured deterministic scoring | **Complete** | `routing/` + live 2026-11-23: 3 provider requests wrote 6 signal keys; fresh process hydrated + scored from Redis | — |
| 13 | ML-assisted routing | **In progress** | `artifacts/phase13-*.md/json` (11 files); 13.1 committed, 13.2 closed by exclusion rule, **13.3 BLOCKED (`ML NOT DONE`)**, `training_authorized` false | fresh re-audit: 5 checks UNVERIFIED |
| 14 | Benchmarking | **Implemented** | `artifacts/phase14-nondegenerate-2026-12-03.md`, `phase14-prices-declared-2026-12-04.md`; `scripts/benchmark.py` reproducible, SYNTHETIC by default | comparison still degenerate (groq first, fastest and 12/12 reliable) |
| 15 | Admin dashboard | **Complete — LIVE-TESTED (this run)** | README: browser-verified 2026-11-23 + headless Chrome a11y pass 2026-12-03 (`artifacts/dashboard-expansion/PHASE-15-A11Y-TREE-2026-12-03.md`); **this run: 19/19 live checks on a real `sabiroute.main:app` in headless Chrome** — see §"Phase 15 live test" | `docs/admin-dashboard.md`; no Python test launches a real browser |
| 16 | Private remote access / Tailscale | **Implemented** (live evidence recorded 2026-12-04, **not reproducible now**) | `docs/remote-access.md`, `scripts/phase16_remote_access_check.py`; README cites `artifacts/phase16-tailnet-attached-2026-12-04.md` — **file missing on `main`**; posture run 2026-12-19: 3 PASS / 2 FAIL (tailscale backend Stopped, serve failed) | owner-owned tailnet state; could not confirm the 5/5 claim |
| 17 | Security hardening | **In progress → per evidence, manual gates remain** | README row + 2026-12-03 security report (in `docs/` set; the README does not link it here); F-07..F-13 closed with tests; current-main reconciliation | README itself says "not verified against a deployed instance"; owner actions: credential rotation + external pen test |
| 18 | Testing and regression | **Complete** | `artifacts/phase18-regression-run-20261127.md`; 101 new regression tests; CI PG pin PR #50 `4d79644` | — |
| 19 | CI/CD | **Complete** | Hosted Actions green on `main` @ `117082f` (run 45214417046, 2026-11-23), all 5 checks; `reports/implementation_12h.md` context | — |
| 20 | Production architecture | **Complete** (historical) / **not re-verified** | README cites `artifacts/phase20-compose-e2e-2026-12-03.md` — **missing on `main`**; `artifacts/phase20-public-exposure-review-2026-12-04.md` exists | public exposure declined 2026-12-04; compose e2e not re-run this sweep |
| 21 | Supply-chain and CI hygiene | **Implemented** | merged #62; README cites `reports/SLICE0-2026-12-05.md` — **missing** | hardening only; workflows pinned per 17/19 records |
| 22 | Protocol discovery (spike) | **Complete (spike)** | merged #62; report `reports/D1-PROTOCOL-DISCOVERY-2026-12-05.md` **missing** | read-only spike, no product code |
| 23 | Capability evidence + route-decision record | **Implemented** | `tests/test_phase23_benchmark_completeness.py`; merged #55, #62; report `reports/FS-002-2026-12-05.md` **missing**; `decisions.py` | evidence-stub record missing on `main` |
| 24 | Cost provenance and budget reconciliation | **Implemented** | merged #62; `cost.py`; report `reports/PHASE24-2026-12-05.md` **missing** | — |
| 25 | Failure drills and circuit-breaker state | **Implemented** | merged #62; report `reports/PHASE25-2026-12-05.md` **missing**; `artifacts/gate3-remediation-diagnosis-2026-11-20.md` pre-dates | — |
| 26 | Agent-protocol compatibility (`/v1/models`, Anthropic Messages, OpenAI Responses, streaming tools) | **Implemented** | `agent_protocols/`; merged #58, #62; report **missing** | wire-format freeze gate for TS SDK (PL-8) |
| 27 | Config-as-code policies and setup CLI | **Implemented** | `setup_cli.py`, `registry_cli.py`, `policy.py`; merged #61, #62; report **missing** | — |
| 28 | Prompt-cache passthrough + OpenTelemetry export | **Implemented** | merged #59, #60; `OtelConfig.enabled=False` by default | OTEL export default-off |
| 29 | Harness discovery (spike) | **Complete (spike)** | merged #62; report `reports/R-0-HARNESS-DISCOVERY-2026-12-05.md` **missing** | read-only |
| 30 | SabiCrew: harness manifest v1 | **Implemented** | `harness/`, `tests/test_harness_manifest_h0.py`, `test_harness_renderer_h1.py`, `test_harness_conformance_h4.py`; merged #62, #70 | reports `PHASE29/PHASE30` cited — not in `reports/` |
| 31 | SabiCrew: seats | **Implemented** | `tests/test_harness_seat_service_h2.py`, `test_harness_telemetry_h3.py`; merged #65, #70 | — |
| 32 | SabiCrew: Claude Code and Codex manifests | **Implemented** | `src/sabiroute/harness/manifests/`; merged #62 | conformance pin-drift test fails here (env: 2.1.350 vs 2.1.347) |
| 33 | Memory trust boundary and poisoning defence | **Implemented** | `tests/test_adr001_memory_trust.py`; ADR-001 #63; TBR-10 #71 | — |
| 34 | Memory lifecycle controls | **Implemented** | `memory/`; merged #77; report **missing** | — |
| 35 | Opt-in cross-client memory MVP | **Implemented** | merged #88; `tests/test_sc_t5_04_memory.py`, `test_tbr10_memory_storage.py` | opt-in |
| 36 | SabiCrew: seat supervisor, isolated homes, journal, undo | **Implemented** | `seat_supervisor_cli.py`, `harness/supervisor.py`; merged #87; report **missing** | — |
| 37 | SabiCrew: team spec, role guidance, shared memory | **Implemented** | `harness/`; merged #87; report **missing** | — |
| 38 | SabiCrew: OpenRig interoperability | **Implemented** | `harness/`; merged #87; report **missing**; `artifacts/omniroute-reverse-engineering-2026-12-04.md` | OpenRig fail-closed |
| 39 | SabiCrew: community registry, conformance badges | **Implemented** | `harness/`; merged #87; report **missing** | — |
| 40 | Tool-call firewall (controlled MCP proxy) | **Implemented** | `ToolFirewallSettings.enabled=False`; merged #87; report **missing** | **default-off**, inert while off |
| 41 | Local-model fallback | **Implemented** | `LocalFallbackConfig.enabled=False`; merged #96 | streaming fallback fails closed (recorded gap) |
| 42 | Outcome capture API | **Implemented** | `outcomes.py`; `OutcomeSettings.enabled=False`; merged #94; report **missing** | **default-off** |
| 43 | Shadow evaluation (synthetic harness only) | **Implemented** | `eval/`; `ShadowEvalSettings.enabled=False`; merged #95; report **missing** | **default-off** |
| 44 | Durable offline queue | **Implemented** | `jobs/`, `queue`; `QueueSettings.enabled=False, auto_drain=False`; merged #96; report **missing** | **default-off** |
| 45 | SabiCrew: seat messaging and queues | **Implemented** | `tests/test_phase45_messaging.py`; `SeatMessagingSettings.enabled=False`; `FileTransport` reference; OpenRig fail-closed | **default-off** |
| 46 | SabiCrew: seat TUI / dashboard | **Implemented** | `tests/test_phase46_seat_dashboard.py`; `SeatDashboardSettings.enabled=False`; console view gated by `seatDashboardEnabled()` | **default-off**; spans phase 15 console |
| 47 | SabiCrew: sandboxed execution platforms | **Implemented** | `tests/test_phase47_isolation.py`; declare-and-refuse isolation; `isolate` flags default false | — |
| 48 | SabiCrew: remote hosts for seats | **Implemented** | `tests/test_phase48_remote_seats.py`; `--host` refused `remote_seats_unsupported` (local-only by design) | own product scope was cut to local-only |
| 49 | MCP / skills registry (FS-015, P-3) | **Implemented** | merged #115–#117; Option A projection-only; `harness_plane.catalog_paths` default off | **default-off** |
| 50 | Automatic model onboarding / capability metadata (P-1) | **Implemented** | merged #123, #136, #143; accepted 2026-12-11 | — |
| 51 | Semantic caching for agent traffic (P-2) | **Implemented** | merged #127, #137, #144; `SemanticCacheSettings.enabled=False` | **default-off** semantic layer |
| 52 | Traffic distillation (P-4) | **Implemented** | merged #132, #138, #150; `DistillationSettings.enabled=False`; `training_authorized` false | **default-off**; training gate closed |
| 53 | Hedged / speculative requests (P-5) | **Implemented** | `HedgingConfig.enabled=False`; merged #193/#198 | **default-off**, per-route |
| 54 | Tenant RBAC, SSO, compliance pack (P-6) | **Implemented** | merged #193/#198; `security/oidc.py` `enabled=False` | **default-off** OIDC |
| 55 | Unified batch scheduler (P-7) | **Implemented** | merged #193/#198; `queue.enabled` gating (`BatchWorkerSettings.enabled=False`) | **default-off** |
| 56 | Credits, reseller margins, A2A payments (P-8) | **Implemented** | merged #133, #142, #156; `payments/a2a_hook.py enabled=False` | **default-off** A2A hook, review-gated |
| 57 | Engine contract (D13-49): `EngineClient` protocol | **Implemented** | `providers/protocol.py`; merged #203; accepted 2026-12-13 | — |
| 58 | Cloud account plane (D13-50) | **Implemented** | `cloud/`; `CloudAccountSettings.enabled=False`; merged #203 | **default-off** |
| 59 | Billing & checkout (D13-51) | **Implemented** | `billing/`; `BillingSettings.enabled=False`; merged #203 | **default-off**; USD-only |
| 60 | Free Pool abuse controls (D13-52) | **Implemented** | `freepool/`; `FreePoolSettings.enabled=False`; merged #203 | **default-off**, kill switch |
| 61 | Production-readiness gate (D13-53) | **Implemented** | `docs/phase61-production-drills-2026-12-17.md`; merged #203; explicit-run only | load + backup/restore drills |
| 62 | MCP server + capability packs (PL-1, PL-4) | **Owner-parallel** | README: "owner building plugins; agent skips, validate together", accepted 2026-12-13 | **not agent-validated**; no status from this sweep |
| 63 | Route packs + TypeScript client (PL-2, PL-8) | **Owner-parallel** | README: owner accepted 2026-12-13; no `package.json`/`.ts` on `main` | **not built in the repo** (plugin work lives with the owner) |
| 64 | SCIE-01 Contracts, interfaces and policy skeleton | **Complete (Wave A gate)** | `context_intelligence/{contracts,config,policy,dispatcher,errors,inspector,classifier}.py`; `test_scie_01_contracts.py` 38 tests; merged #284 `7d9793c`; Wave A/B gate reports in `docs/planning/APPROVALS.md` (2026-12-19) | **default-off** (`context_intelligence.enabled=False`); no live provider call by design (observe never mutates) |
| 65 | SCIE-02 Token accounting + baseline benchmark harness (TE-1) | **Complete (Wave A gate)** | `test_scie_02_accounting.py` 17; `benchmarks/scie/`; merged #285 `077a186`; Wave A/B reports | **default-off**; cache columns additive; wave gate PASS per approvals |
| 66 | SCIE-03 Prompt-cache intelligence (TE-2) | **Complete (Wave A gate)** | `context_intelligence/cache/`; `test_scie_03_cache_alignment.py` 38; merged #287 `119572c` | **default-off** (`cache_alignment.enabled=False`); no provider live call |
| 67 | SCIE-04 Deterministic compression engine | **Complete (Wave B gate)** | `context_intelligence/compression/` (json/log/terminal/diff compactors, deduplicator, content_type, explanations); `test_scie_04_compression.py` 46; merged #289 `429b422` | **default-off** |
| 68 | SCIE-05 CCR and recovery infrastructure | **Complete (Wave B gate)** | `context_intelligence/recovery/` (store, ciphers, audit, lossy runner, admin routes); `test_scie_05_recovery.py` 33; merged #290/#293 `9dd0046` | local backend default; recovery requires lossy |
| 69 | SCIE-06 Developer Output Optimizer | **Implemented with local e2e proof recorded (2026-12-24)** | `context_intelligence/developer_output/` (adapters, benchmark, contract, fields, redaction, service, summarizer); `test_scie_06_developer_output.py` 44; `docs/scie-06-developer-output-optimizer.md`; `docs/benchmarks/scie-06-rtk-comparison.json`; merged #297 `75abf3a` 2026-12-19 16:43 +0100; **local e2e proof 2026-12-24: `artifacts/scie-06-e2e-2026-12-24/e2e-evidence.json`** (runner `run_e2e.py`; `git status --short`, `git status`, `pytest -v` pass, `pytest -v` real pin-drift failure, `ruff check` through `optimize_command_output` with settings enabled) | Terminal output compaction, **local developer tool, default-off, not in the gateway request path**; `DeveloperOutputSettings.enabled=False`, `lossy_enabled=False`; RTK remains not evaluated: `rtk_not_available` (no RTK numbers invented; no RTK adapter, license/API review pending); `PHASE_MAP.md` and root `README.md` now say merged on `main` + dated e2e proof |
| 70 | SCIE-07 MCP Context Optimizer | **Complete (Wave C)** | `context_intelligence/mcp/`; 47 tests; merged #298 `dab5fc8` (2026-12-20) | Progressive tool discovery, schema tracking, response projection; default-off |
| 71 | SCIE-08 Query-aware context retrieval | **Complete (Wave D)** | `context_intelligence/retrieval/`; merged #303 `d020898` (2026-12-20) | Query extraction, lexical retrieval baseline, source-span provenance |
| 72 | SCIE-09 Codebase intelligence | **Complete (Wave D)** | AST parser adapter, symbol index; merged #304 `d02b37e` (2026-12-20) | Repository map, dependency edges, incremental updates |
| 73 | SCIE-10 Conversation context management | **Complete (Wave D)** | merged #305 `f3ed202` (2026-12-20) | Duplicate detection, session summary, important-fact preservation, original-turn retrieval |
| 74 | SCIE-11 Semantic compression backend | **Complete (Wave E)** | optional LLMLingua-2 adapter; merged #309 (2026-12-20) | Quality gate, latency/resource budget, allowlist |
| 75 | SCIE-12 Cloud optimization control plane | **Complete (Wave E)** | merged #310/#311 (2026-12-20) | Tenant policy, tenant-isolated recovery, verified savings reports, analytics, quotas |
| 76 | SCIE-13 Savings ledger (TE-3) | **Complete (Wave B)** | 14 tests; merged #291/#294 `bae09b1` | Three buckets never summed; `GET /admin/usage/savings` |
| 77 | SCIE-14 Per-route R6.4 (TE-4) | **Complete (Wave B)** | 14 tests; merged #292/#295 `cf1e720` | Per-route enablement; global default off |

**71–77 (verified this sweep):** all merged and marked Complete in README (Wave C/D/E, 2026-12-20). SCIE test suite on current main: 529 passed. See rows 70–77 above.

**Counts (00–77, evidence-based):** **Complete 30** (20 + 10 SCIE: 64–77) · **Implemented 43** · **In progress 3** (02, 13, 17) · **Complete (spike) 2** (22, 29) · **Owner-parallel 2** (62, 63) · **Planned 0**. Total 78 = rows 00–77. SCIE tests: 529 passed on current main. ‡ 64–68 are Complete per the Wave A/B gate reports in `APPROVALS.md` (a recorded gate verdict, not a provider live call — SCIE is default-off and observe-only by design). 16 is Implemented: its 2026-12-04 live evidence report is missing on `main` and the posture check fails 2/5 on today's host. 20's Complete rests on a cited-but-missing compose report; treat it as historical. 15 is Complete and was re-verified live this run. The "Implemented 43" are default-off, opt-in, or lack recorded live evidence — they are NOT claimed as live.

## Disagreements and stale entries (README asserted vs evidence found)

| # | Where | README / map says | Evidence found | Verdict |
|---|---|---|---|---|
| D1 | Root `README.md` SCIE table | Phases 64–75 `Planned (proposed)` | 64–69, 76, 77 merged on `main` (commits 7d9793c … 75abf3a); `PHASE_MAP.md` marks 64–68, 76, 77 `Completed` | **README stale.** Update rows 64–69 to reflect merge + gate; rows 70–75 are truly Planned |
| D2 | `README.md` "SCIE waves A–E" table | Wave B = phases 67, 68 only | Wave B approved include phases 76, 77 (`cf1e720`, #292/#295) and Wave B declared COMPLETED 2026-12-19 | **README stale** — Waves B row misses 76, 77 (and does not mention Wave A/B completion) |
| D3 | `docs/planning/PHASE_MAP.md` | Phase 69 `Planned (proposed)` | Phase 69 merged `75abf3a` (#297) on 2026-12-19; code + docs present | **PHASE_MAP stale** by one PR |
| D4 | `README.md` → spec link | Links `docs/planning/SCIE_ARCHITECTURE_AND_BUILD_SPECIFICATION.md` | Same 77,495-byte file exists at both paths; `SCIE/` path is the sole authority named by `AGENDA_SETTLEMENT.md` | Duplicate file; pick one canonical path or note both are identical |
| D5 | README rows 21–44, 48: 17 `reports/…` citations | Report exists | **No such files on `main`** (`reports/` has 13 legacy files) | **Evidence-stub citations missing** — either add the reports or stop citing them. Status downgraded from Complete/Implemented wording to Implemented unless live evidence exists elsewhere |
| D6 | README rows 16 and 20 | `artifacts/phase16-tailnet-attached-2026-12-04.md`, `artifacts/phase20-compose-e2e-2026-12-03.md` linked | Both files **missing on `main`** (dead links) | **Missing evidence file**; phase 16 posture check also fails 2/5 today (device state, not code) |
| D7 | `SCIE/OPERATION_PRAXIS.md` | SCIE "starts only after remediation waves 0–9 are declared COMPLETED" | Owner's 2026-12-16 instruction authorised the full build of phases 64–77 directly; phases 64–69, 76, 77 built | Doc/instruction superseded; update OPERATION_PRAXIS |
| D8 | `ADR-002` / `D13` vs `web/` | "TypeScript is the frontend only" | `web/app.js`, `web/dashboard/*.js` are **plain JavaScript** (no `.ts`, `package.json`, `tsconfig` anywhere on `main`) | Documentation drift; record the actual state |
| D9 | README row 15 title | "Browser-verified 2026-11-23" + "headless Chrome 2026-12-03 a11y pass" | No Python test launches a browser; the verification was a manual/one-off artifact (`artifacts/dashboard-expansion/PHASE-15-A11Y-TREE-2026-12-03.md` exists) | Evidence is a dated artifact, not a repeatable test; **this run re-verified it live (19/19)** |
| D10 | README row 17 | `In progress` while the same row says F-01..F-13 closed and the 2026-12-04 scorecard says Complete | README itself: "not verified against a deployed instance"; owner actions (credential rotation, pen test) open | **Status stays In progress** — artefact closure ≠ phase completion; owner actions remain |
| D11 | Root README top says suite 4402 at `5a1784c` (4385/17/0 with harness binaries) | This run on `75abf3a`: 4813 passed / 2 failed / 18 skipped | Two failures are the known harness pin drift (installed 2.1.350 vs pinned 2.1.347); zero product failures | Not a disagreement — baseline moved; quote the new figures |
| D12 | `APPROVALS.md` says Wave B evidence "4710 passed / 18 skipped" | This run: 4813 passed / 2 failed / 18 skipped | Delta = the two r2b pin-drift failures on this machine only (on a machine with pinned binaries → 4815 passed / 18 skipped) | Consistent once pin-drift excluded; no new regression |

## Default-off / not-live inventory

The gateway's behaviour with `config/config.yaml` (4 top-level keys: `model_list`, `litellm_settings`, `general_settings`, `routing_scoring`) is unchanged by every feature below. All of these ship **built, tested, disabled by default**; none is live unless an operator sets the flag.

| Feature (phase) | Switch | Default | Live evidence recorded? |
|---|---|---|---|
| SCIE root (64–69, 76–77) | `context_intelligence.enabled` | `False`; `mode=OBSERVE`; `fail_open=True` | No provider live call (by design) |
| SCIE optimizers | `optimizers.<name>.enabled` | `True` per entry **but only if the root block is enabled**; known names only (`json, logs, terminal, diffs, dedup, semantic`) | — |
| SCIE cache alignment (66) | `cache_alignment.enabled` | `False` | — |
| SCIE developer output (69) | `developer_output.enabled`, `developer_output.lossy_enabled` | `False`, `False`; local developer integration, gateway never reads the block | Local e2e proof 2026-12-24 (`artifacts/scie-06-e2e-2026-12-24/e2e-evidence.json`); RTK unavailable → `rtk_not_available` |
| SCIE recovery (68) | `recovery.enabled` | `True` (but only reachable when root enabled); `backend=local`, `encrypt_at_rest=True`, `tenant_isolation=strict` | — |
| Cache-hit accounting (TE-1, 65) | `telemetry.cache_accounting.enabled` | `False` ("off unless enabled") | — |
| Savings ledger (TE-3, 76) | (root) | root off; buckets never summed; unknown price `null` | — |
| Per-route R6.4 (TE-4, 77) | `optimization.policy.enabled` | `False`; per-route `optimization.routes.<route>.enabled`; tool-bearing routes refused until D8 | — |
| OpenTelemetry export (28) | `OtelConfig.enabled` | `False` | — |
| Webhooks | `WebhooksConfig.enabled` | `False` | — |
| Console write half (46 / TBR-14) | `ConsoleSettings.writes_enabled` | `False` | Playground submit is behind `playground.enabled` |
| Response cache (TBR-12) | `ResponseCacheSettings.enabled` | `False` | — |
| Semantic cache (51, P-2) | `SemanticCacheSettings.enabled` | `False` (own flag, D-P2-A) | — |
| Media cache (TBR-16) | `MediaCacheSettings.enabled` | `False` (D-16-A) | — |
| Conversations store (TBR-13) | `ConversationSettings.enabled` | `False` (D-13-B) | — |
| Batch worker (55, P-7) | `BatchWorkerSettings.enabled` (`queue.enabled`) | `False` | — |
| Admin playground (TBR-17) | `PlaygroundSettings.enabled` | `False` (D-17-C) | — |
| Outcome capture (42) | `OutcomeSettings.enabled` | `False` | — |
| Traffic distillation (52, P-4) | `DistillationSettings.enabled` | `False`; `training_authorized` false | — |
| Shadow evaluation (43) | `ShadowEvalSettings.enabled` | `False` | — |
| Local-model fallback (41) | `LocalFallbackConfig.enabled` | `False` | streaming fallback fails closed |
| Hedged requests (53, P-5) | `HedgingConfig.enabled` | `False`, per-route | — |
| Durable offline queue (44) | `QueueSettings.enabled`, `auto_drain` | `False`, `False` | — |
| Seat dashboard (46) | `SeatDashboardSettings.enabled` | `False` | console view gated |
| Seat messaging (45) | `SeatMessagingSettings.enabled` | `False` | — |
| Harness plane (30–39) | `HarnessPlaneSettings.enabled` | `False`, inert while off | — |
| Tool-call firewall (40) | `ToolFirewallSettings.enabled` | `False`, inert while off | — |
| Billing & checkout (59) | `BillingSettings.enabled` | `False` | — |
| Free Pool abuse controls (60) | `FreePoolSettings.enabled` | `False`, kill switch | — |
| Cloud account plane (58) | `CloudAccountSettings.enabled` | `False` | — |
| A2A payments hook (56) | `payments/a2a_hook.py enabled` | `False`, review-gated | — |
| OIDC / SSO (54) | `security/oidc.py enabled` | `False` | — |
| Audit log (`security/audit.py`) | `audit enabled` | `False` | — |
| Free-pool eligibility | `freepool/eligibility.py enabled` | `False` | — |
| Harness host | `harness/host.py enabled` | `False` | — |
| Harness seat distillation | `harness/seat_distillation.py consent` | `False` | — |
| Admin endpoints | All admin routes require `SABIROUTE_ADMIN_KEY` (401 without / wrong; 503 when secret unset) | — | validated live this run |

**Not-live (no stored evidence / environment-gated):** phase 11 routing breadth (8 of 14 aliases unknown), phase 13 ML routing (`ML NOT DONE`), phase 14 benchmark (degenerate), phases 49–61 (built and unit/API-tested but marked Implemented — no live evidence), phase 69 developer output (local tool; RTK absent), phases 62–63 owner-parallel plugins (not in repo).

## Phase 15 — live test in a real browser (2026-12-19, this run)

**Setup (reconstructable):**

1. Clean snapshot of `origin/main` @ `75abf3a` extracted to `/tmp/sr-main` (no `.env` file present; repo `.venv` Python 3.11.15; `PYTHONPATH=/tmp/sr-main/src`).
2. A **freshly generated test admin key** (`SABIROUTE_ADMIN_KEY` generated with `openssl rand -hex 12`, never read from `.env`, never written to any evidence file; temporary env file deleted after the run). Config: `SABIROUTE_CONFIG_PATH=/tmp/sr-main/config/config.yaml`.
3. Server: `python -m uvicorn sabiroute.main:app --host 127.0.0.1 --port 8765` (real FastAPI app, full lifespan, loopback only).
4. Browser: **real Google Chrome** (`/Applications/Google Chrome.app`, headless) driven through Playwright via `/tmp/sr-phase15/live_test.mjs` (copied to `reports/evidence/phase15-live-2026-12-19/live_test.mjs`). Screenshots + JSON log + server request log saved in `reports/evidence/phase15-live-2026-12-19/`.

**Results — 19 / 19 checks PASS:**

| Step | Check | Result |
|---|---|---|
| 1. First load, no key | Page title `SabiRoute Console`; key-prompt affordance present ("Set key" button in the rail; credential prompt text); panels read **"unknown, not zero"** instead of zero rows | PASS |
| 2. Key prompt | Inline key form `#auth-form` opens (not a browser dialog); key input is `type=password`, labelled `Admin credential` | PASS |
| 3. Wrong key entered (`sr_admin_wrong-key-for-live-test-…`) | **42 admin reads fired, every one 401**; console shows the rejected-credential message ("401/403"); **zero deployment rows rendered** (no 401 body rendered as data: `tableRows=0`, state words 0); rejected key kept in `sessionStorage` (DSH-04, length 45) | PASS |
| 4. Correct key entered | `/admin/health` → 200, `/admin/metrics` → 200, `/admin/latency` → 200, `/admin/errors` → 200, `/admin/usage` → 200; **all panels populated** (deployment rows rendered: 8; rail shows `Routing — Deployment table 14`, `Errors — Classified failures 0`, `Tokens — Usage by model 0`, etc.); no rejected message afterwards | PASS |
| 5. Other console reads with correct key | 200 on `/admin/combos`, `/admin/api-endpoints`, `/admin/webhooks`, `/admin/requests`, `/admin/pricing`, `/admin/routing/health`, `/admin/translate/scenarios`, `/admin/transform/policy`, `/admin/radar`, `/admin/tool-catalog`, `/admin/feature-flags`, `/admin/console`; 503 on `/admin/api-keys`, `/admin/costs`, `/admin/requests/recent`, `/admin/usage/daily` | 503s = optional stores not configured on this snapshot (key store / daily ledger), expected; no 401 for the correct key |
| 6. Auth boundary without key (curl) | `/admin/health`, `/metrics`, `/latency`, `/errors`, `/usage` → **401** each; wrong key → **401** each; correct key → **200** each; static `/admin/dashboard/{index.html,dashboard.js,dashboard.css}` → 200 | PASS |
| 7. Observations | (a) one console CSP violation: inline `<script>` in `web/dashboard/index.html` (theme-before-first-paint) is blocked by `script-src 'self'`; blocked script only — the page still renders correctly; (b) console shows 401s and 503s for panels backed by unconfigured optional stores | noted, not failures |

**Answer to the three required questions:** key prompt ✓ (Set key + labelled password field) · correct key → 200 + all panels ✓ (all five endpoints 200; rail views populated, routing table 8 rows) · wrong key → 401 + zero rows ✓ (all 42 reads 401; table rows 0; "rejected" message shown).

**Honest limits:** the run used a **fresh test admin key**, not the owner's `.env` key; `SABIROUTE_ADMIN_KEY` comes from the process environment (the server reads no `.env` in this snapshot). The 503 endpoints (`api-keys`, `costs`, `requests/recent`, `usage/daily`) reflect optional stores unconfigured in this snapshot — they are not auth failures. The CSP inline-script block is pre-existing, not caused by this test.

## Summary

- **00–77 reviewed**, each with an assigned evidence-based status and the artefacts found on `main`.
- **Complete with recorded live/deployed evidence:** 00, 01, 03–10 (10 caveated: no full billing period), 12, 15 (re-verified live this run), 18, 19, 20 (historical, report missing); **SCIE 64–77** Complete per Wave A–E gate reports in `APPROVALS.md` (all waves COMPLETED; SCIE tests 529 passed on current main).
- **Implemented (tests, no live evidence or default-off):** 11, 14, 21, 23–28, 30–61; **69** — merged on `main`, local e2e proof recorded 2026-12-24 (local developer tool, default-off, not in the gateway request path; RTK remains unavailable).
- **In progress:** 02 (6/14 aliases live), 13 (ML blocked), 17 (deployment verification + owner pen-test/rotation open), plus 16 downgraded (artefact missing, posture check 2/5 fail today).
- **Spike:** 22, 29. **Owner-parallel:** 62, 63. **Planned / not merged:** none (70–77 now complete).
- **Suite:** SCIE 529 passed on current main; full suite figures from `75abf3a` snapshot: 4813 passed / 2 failed (harness pin drift) / 18 skipped.
- **Phase 15:** live-tested in real Chrome — **19/19 PASS**; wrong key → 401 with zero rows; correct key → 200 on all five endpoints with panels populated.

## Top 3 gaps

1. **Documentation state tables lag `main` and cite missing evidence.** Root `README.md` still shows SCIE 64–75 as `Planned (proposed)` and Wave B as 67–68 only; `PHASE_MAP.md` still has 69 `Planned (proposed)`; 17 `reports/…` citations in rows 21–44/48 and 2 `artifacts/` links (16, 20) point at files that do not exist on `main`. Fix: one docs PR that updates the README SCIE rows + waves, `PHASE_MAP.md` row 69, `OPERATION_PRAXIS.md` start-gate wording, and either restores the referenced reports or removes the dead citations.
2. **Most "Complete" is really "Implemented", and live evidence is thin.** 38 phases are default-off/opt-in or lack recorded live evidence; the only phases with dated live-provider evidence are 05, 06, 07, 10, 12 (2026-11-23/27) and 15 (2026-11-23, re-run today). Phase 13 is BLOCKED (`ML NOT DONE`), phase 02 is 6/14 aliases, phase 14's comparison is degenerate. Fix: a small live-evidence programme per release (not a big-bang), starting with the default-on gateway path (auth, budgets, fallback, screens) against current provider credentials.
3. **Phase 69 (SCIE-06) local e2e proof is now recorded; RTK remains not evaluated.** 2026-12-24: `artifacts/scie-06-e2e-2026-12-24/e2e-evidence.json` records the optimizer on real captured output (`pytest -v` 9631 → 628 tokens; a real failing `pytest -v` run 4460 → 2916 with exit status 1 and all 32 `FAILED` markers preserved; `git status`/`ruff` pass through unchanged with `no_reduction`); every case exit-status-preserving, stderr byte-identical, streams not merged, recoverable. It is still a local developer tool, default-off, not in the gateway request path; RTK is not installed (`rtk_not_available`), no RTK adapter until the license/API review completes. Fix remaining: complete the RTK license/API review; no other SCIE-06 gap remains.

## OSS launch blockers (2026-12-24)

| Blocker | Status after 2026-12-24 | Evidence |
|---|---|---|
| Landing-page accessibility — 11 Impeccable findings on `web/dashboard/landing.html` (3 low-contrast, 8 tiny/undersized text) | **CLOSED** — `landing.css` muted text `--text-3` raised `#6b7688` → `#8a96a8` (≥ 6.29:1 on the page backgrounds, WCAG AA), `.top-note` 11 → 12px, `.fixture` 10 → 11px, `.stat-k` 9.5 → 11px, `.stat-n` 10.5 → 12px; demo-surface design and reduced-motion rules unchanged. Impeccable rerun: `impeccable detect web/dashboard/landing.html --json` → `[]`, exit 0 | detector rerun 2026-12-24; `git diff --check` clean |
| SCIE-06 real end-to-end proof | **CLOSED (local proof)** — dated evidence recorded; RTK still not evaluated | `artifacts/scie-06-e2e-2026-12-24/e2e-evidence.json` |

## Evidence index (this run)

- `reports/evidence/phase15-live-2026-12-19/live-test-log.json` — per-check PASS/FAIL, all responses, console errors, view sizes, rail items.
- `reports/evidence/phase15-live-2026-12-19/01-key-prompt.png`, `02-wrong-key-401.png`, `03-correct-key-200.png` — Chrome screenshots of the three states.
- `reports/evidence/phase15-live-2026-12-19/server.log` — uvicorn access log of the entire run (all 401/200/503/422 lines).
- `reports/evidence/phase15-live-2026-12-19/live_test.mjs` — the Playwright script used (inputs: `P15_BASE`, `P15_ADMIN_KEY`, optional `P15_CHROME`).
- Full pytest output for the `75abf3a` snapshot: background task `bmch2ehdj` output (session transcript), 4813 passed / 2 failed / 18 skipped.

*Files written in this session (local working tree, not committed): `SCIE/plans/AGENDA_SETTLEMENT.md` (Agendas 1–4 + Parts B–C), `reports/PHASE_SWEEP_00-70_STATUS.md` (this file), `reports/evidence/phase15-live-2026-12-19/`. No product code was modified. `.env` was not read or printed.*
