<div align="center">

<img src="docs/diagrams/readme-hero.svg" alt="SabiRoute routing control plane: client requests pass through SabiRoute policy and eligibility checks, LiteLLM execution, configured providers, and operational data stores" width="100%" />

<br/>

[![Typing SVG](https://readme-typing-svg.demolab.com/?font=Fira+Code&weight=600&size=20&pause=1200&color=8B5CF6&center=true&vCenter=true&width=900&lines=One+gateway.+Multiple+providers.;Context-aware+%2B+health-aware+routing;Deterministic+fallback+before+ML+intelligence;LiteLLM+execution.+SabiRoute+control.;Self-hosted+%C2%B7+OpenAI-compatible+%C2%B7+MIT)](https://git.io/typing-svg)

[![version](https://img.shields.io/badge/version-0.1.0-blue)](https://github.com/yourfavCHEFP/SabiRoute/blob/feat/sabiroute-routing-foundation/pyproject.toml)
[![made with](https://img.shields.io/badge/made%20with-Python-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![engine](https://img.shields.io/badge/engine-LiteLLM-6C5CE7)](https://github.com/BerriAI/litellm)
[![license](https://img.shields.io/badge/license-MIT-green)](./LICENSE)
![status](https://img.shields.io/badge/status-alpha-orange)

**One gateway. Multiple providers. Deterministic, health-aware routing.**

[Architecture](#️-architecture) · [Routing](#-routing-intelligence) · [Providers](#-provider-strategy) · [Roadmap](#️-engineering-roadmap) · [Getting started](#-getting-started) · [Code of Conduct](#code-of-conduct) · [Contributing](#-contributing) · [Security](#security) · [MIT License](#-license)

</div>

---

# SabiRoute

### The context-aware, health-aware AI gateway for developers

SabiRoute is an open-source, self-hosted, local-first AI gateway that gives applications **one OpenAI-compatible endpoint across multiple model providers**. It sits between clients — Chatbox, IDEs, Python applications, CLI tools, ML projects, and coding agents — and the providers they call, and decides centrally how each request should be routed.

SabiRoute owns the decision layer:

- routing policy and request classification;
- explicit capability and health eligibility;
- deterministic candidate selection and fallback;
- authentication, budgets, and rate limits on the real request path;
- latency, reliability, and usage telemetry;
- measured routing — and, only when justified by evidence, future ML-assisted selection.

> **SabiRoute is not another LiteLLM wrapper.**
>
> LiteLLM is the current provider-execution engine.
> **SabiRoute is the control, routing, intelligence, and governance layer built around it.**

> **"Sabi"** — Nigerian Pidgin for "to know" or "to be skilled at."
>
> A gateway that knows which model should handle a request, so the developer does not have to.

SabiRoute is in active alpha development (package version `0.1.0`). The deterministic routing foundation is implemented and progressively verified; ML-assisted routing is a gated future layer, not a current feature. Status below distinguishes implementation, tests, and documented runtime evidence.

## Contents

- [Why SabiRoute?](#why-sabiroute)
- [Status at a glance](#engineering-roadmap)
- [Operations and plugin work](#operations-and-plugin-work)
- [Proof, not promises](#proof-not-promises)
- [What this is not](#what-this-is-not)
- [Core capabilities and direction](#core-capabilities-and-direction)
- [Architecture](#architecture)
- [Routing intelligence](#routing-intelligence)
- [Provider strategy](#provider-strategy)
- [ML readiness](#ml-readiness)
- [Getting started](#getting-started)
- [Testing](#testing)
- [Benchmark and comparison](#benchmark-and-comparison)
- [Known limitations](#known-limitations)
- [Code of Conduct](#code-of-conduct)
- [Contributing](#contributing)
- [Security](#security)
- [Free Pool](#free-pool)
- [Long-term direction](#long-term-direction)
- [License](#license)
- [Author](#author)

## Status at a glance

> **Code exists ≠ feature works.** A phase is complete only with implementation + tests + integration + real execution + failure validation. A unit-test pass is evidence — but it does not prove live provider behavior or production readiness.

**Legend:** **Complete** — implemented, tested, and exercised on a documented live path · **Implemented** — code and tests exist, required verification incomplete · **In progress** — active work, scope remains · **Blocked** — waiting on a data, evaluation, or dependency gate · **Planned** — not started

These labels are not interchangeable. *Implemented* is not *Complete*, and a green unit-test suite is not integration evidence. Status evidence comes from the linked phase records and capability matrix. The documented live-path evidence is **no longer success-only**: provider failure, deterministic fallback, cooldown recovery and live telemetry were verified on 2026-11-23, while budget and rate-limit rejection were not; none of it was re-run while updating this README, and automated tests do not establish live provider behavior.

**Suite count (reconciled 2026-12-16).** The full suite at `5a1784c` collects **4402 tests**. On a machine with the pinned harness binaries installed it returns **4385 passed / 17 skipped / 0 failed**, which is the operator's figure. On a machine without them it returns **4381 passed / 21 skipped / 0 failed**, because four harness-conformance tests skip instead of running. The audit's "4353 passed" does not reproduce: a clean worktree at `8a1cdc5` collects the same 4402 tests and returns 4383 passed / 2 failed / 17 skipped, the two failures being the Claude Code pin (2.1.347) against a locally installed 2.1.350. Treat 4402 collected as the baseline and quote passed/failed/skipped separately.

**Suite count (2026-12-19, `75abf3a`).** The full suite on `origin/main` at `75abf3a` returns **4813 passed / 2 failed / 18 skipped** (192 s). The two failures are the known `tests/test_harness_conformance_r2b.py` pin drift (installed harness 2.1.350 vs pinned 2.1.347), not product failures; 17 skips are the environment-gated PostgreSQL/Redis integration tests (`SABIROUTE_TEST_PG_URL` / `SABIROUTE_TEST_REDIS_URL` unset) and 1 is awaiting an authorised ledger instantiation. This supersedes the 4402-collected figure as the 2026-12-19 baseline.

**Suite count (2026-12-23, working tree on `feat/operation-compass-c0-source-typing`; historical run figures, not a new baseline).** The recorded runs, each excluding `tests/test_harness_conformance_r2b.py` unless stated: Compass C-WP-04 **5329 passed / 11 skipped / 4 failed** (all four `tests/test_s4a_checkout.py`, a concurrent Glasshouse slice); Compass C-WP-05 **5385 passed / 11 skipped / 0 failed**; Glasshouse G-WP-05B clean-tree implementation-closure rerun **5440 passed / 11 skipped / 0 failed** (256.50 s). Operation Lantern's triage separately carries **four time-of-day billing-test failures** (`tests/test_s4a_checkout.py` ×3, `tests/test_g_wp05b_routes.py` ×1) as environmental and explicitly makes **no zero-failure full-suite claim**. Nothing here was re-run while updating this README; quote each run with its date and scope.

| Phase | Focus | Status | Evidence / notes |
|---:|---|---|---|
| 00 | Architecture and environment | Complete | Typed configuration and validation, app factory; full suite green (866 passed / 10 skipped baseline; 875 passed / 1 skipped with disposable services, T0/T1) |
| 01 | Basic LiteLLM gateway | Complete | Non-streaming and streaming requests documented on the live path; fallback covered by tests only |
| 02 | Provider expansion | In progress | **Six of fourteen** aliases returned a real non-empty completion on 2026-11-23, measured per alias rather than read from documentation ([docs/capabilities.md](docs/capabilities.md)); the other eight are account-state or provider-state blocked, six of them on money alone — see [artifacts/PHASE02-PROVIDER-REQUIREMENTS-2026-11-23.md](artifacts/PHASE02-PROVIDER-REQUIREMENTS-2026-11-23.md). A set credential is not a working alias. |
| 03 | Model registry | Complete | Registry and aliases in place; `config/config.yaml` is the runtime catalog |
| 04 | Virtual models / policies | Complete | Six route policies loaded and validated at startup; `research` exercised on the live path |
| 05 | Fallback engine | Complete | Retry/fallback loop in `api/completions.py`. Live-verified 2026-11-23: a real OpenAI 429 drove a deterministic fallback to NVIDIA NIM in 2.48s with no stub. The harness is premise-gated, so a green run cannot mean nothing was tested ([artifacts/sprint-4/PHASE05-REAL-PROVIDER-FAILURE-2026-11-23.md](artifacts/sprint-4/PHASE05-REAL-PROVIDER-FAILURE-2026-11-23.md)). |
| 06 | Health monitoring | Complete | Passive cooldown is the deliberate design, recorded in the 2026-11-23 amendment to `docs/routing.md`. Live-verified 2026-11-23 across five real requests: cooldown trips at three failures, the deployment stops being attempted while traffic still flows to the secondary, and an expired deadline re-admits it ([artifacts/sprint-4/PHASE06-AND-10-COMPLETION-2026-11-23.md](artifacts/sprint-4/PHASE06-AND-10-COMPLETION-2026-11-23.md)). |
| 07 | Observability | Complete | Live-provider telemetry verified 2026-11-23: three real completions driven through the real ASGI app to three real providers produced metrics, per-deployment latency and usage that read back correctly from `/admin/metrics`, `/admin/latency`, `/admin/usage` and `/admin/errors` ([docs/observability.md](docs/observability.md)). Caveat recorded rather than hidden: all three calls returned HTTP 200, so **live failure categorisation was never triggered** and remains unit-tested only; the trackers are in-memory and do not survive restart. |
| 08 | PostgreSQL | Complete | `PostgresApiKeyStore` exercised by the documented live run; real PostgreSQL tenant-isolation control passed on disposable infrastructure (T1) |
| 09 | Authentication and API keys | Complete | Client/admin boundary; a key was issued and revoked during that run |
| 10 | Budgets and rate limits | Complete | Admission and rejection covered by unit and API tests; integration tests against real PostgreSQL and disposable Redis assert `Retry-After` on rate-limit denials and its **absence** on budget denials (875 passed / 1 skipped). What this is not: a manual production run across a real billing period. |
| 11 | Capability-aware deterministic routing | Implemented | Routing and tests in place. `chat` is evidenced for six deployments; every other capability remains UNVERIFIED, so unknown never satisfies a routing requirement. Breadth is blocked on Phase 02. On 2026-12-03 the six reachable aliases were measured for `streaming`, `json`, `tool_use`, `long_context` and `vision` ([artifacts/phase11-capability-matrix-2026-12-03.md](artifacts/phase11-capability-matrix-2026-12-03.md)); config changed only where measured. Breadth still blocked on Phase 02: eight aliases stay unknown. |
| 12 | Measured deterministic scoring | Complete | `deterministic-v1` arithmetic demonstrated on measured signals, and the signals now **persist**: `HealthRegistry`/`LatencyTracker` write through to Redis with a TTL of `max_signal_age_seconds`, hydrate on startup, and degrade to in-memory if the store fails. Live-verified 2026-11-23: three real provider requests through the real gateway wrote six signal keys, and a fresh process hydrated them and scored from them. `minimum_samples` and both weights are unchanged. |
| 13 | ML-assisted routing | In progress | 13.1 committed; documentary live sub-gate passed and aggregate integrity failed; fresh re-audit found no dataset, its diagnostic invocation failed before querying, and all five fresh checks are UNVERIFIED; 13.3 BLOCKED (`ML NOT DONE`) — see [below](#-ml-readiness-status-phase-13) 13.2 closed by its exclusion rule as of 2026-12-03, with scoped and unscoped audits recorded; 13.3 training stays blocked, `training_authorized` false. |
| 14 | Benchmarking | Implemented | `scripts/benchmark.py` is reproducible and provenance-labelled: seeded, byte-identical repeats, SYNTHETIC by default, zero spend. A measured run over **30 real observations** (5 per working alias) is recorded, with genuine per-alias latency and reliability percentiles rather than one replicated sample ([docs/benchmarking.md](docs/benchmarking.md)). Still not Complete, because the comparison is **degenerate** — `sabiroute-groq` is both the earliest healthy deployment in configured order and the highest scorer (5/5, 630ms mean, score 1.0000), so priority and measured cannot differ. Closing it needs `sabiroute-openai` or `sabiroute-gemini` — both configured ahead of groq, both account-blocked — to become reachable. On 2026-12-03 the harness compared four strategies - priority, measured, latency, cost - over one measured set of 72 calls ([artifacts/phase14-nondegenerate-2026-12-03.md](artifacts/phase14-nondegenerate-2026-12-03.md)). All four still pick `sabiroute-groq` first because it is genuinely first in order, fastest and 12/12 reliable; rankings diverge at 2 of 6 positions and cost cannot rank until prices are declared. |
| 15 | Admin dashboard | Complete | Read-only page at `/admin/dashboard` over the five existing admin endpoints, mounted beside the admin router so it cannot shadow it. **Browser-verified 2026-11-23 in a real Chrome:** unauthenticated shows a key prompt, a correct admin key populates all five panels, and a wrong key returns "rejected (401)" with zero rows. Admin auth unchanged — client keys are refused, and the endpoints fail closed with 503 when the secret is unconfigured. 53 tests ([docs/admin-dashboard.md](docs/admin-dashboard.md)). Console v2 (2026-11-28) merges health and latency into one routing table with two tbodies, replaces the four tiles and every sparkline with a flat ribbon and a display-size verdict, and adds a dark-only orbit field; its DOM behaviour is asserted by executing `dashboard.js` in Node, and it was rendered in headless Chrome on 2026-12-03 for a 14-check accessibility-tree pass ([record](artifacts/dashboard-expansion/PHASE-15-A11Y-TREE-2026-12-03.md)), accepted by the owner as the substitute for a human screen-reader pass — the visual judgement is the owner's. Re-verified live on 2026-12-19 against `75abf3a` on a real `sabiroute.main:app` in headless Chrome: 19/19 checks — key prompt, wrong key → 401 on every admin read with zero deployment rows, correct key → 200 on `/admin/health`, `/admin/metrics`, `/admin/latency`, `/admin/errors`, `/admin/usage` with all panels populated ([artifacts/phase-sweep-00-70-2026-12-19.md](artifacts/phase-sweep-00-70-2026-12-19.md), evidence in `artifacts/phase-sweep-00-70-2026-12-19/`). **Operation Lantern (2026-12-23): owner visual sign-off recorded; Phase 15 COMPLETE** — see [Operations and plugin work](#operations-and-plugin-work). |
| 16 | Private remote access / Tailscale | Implemented | Loopback-only bind enforced in `config/remote_access.py` and wired into the `sabiroute` entry point; tailnet-only `tailscale serve` runbook, ACL guidance and rollback in [docs/remote-access.md](docs/remote-access.md); read-only posture check in `scripts/phase16_remote_access_check.py`. On 2026-12-04 the node macbook-pro-1.tail31754a.ts.net was attached and the posture check passed 5/5: loopback listener, tailnet-only serve of `127.0.0.1:8000`, no Funnel, Let's Encrypt certificate valid to 2027-03-03 (2026-12-04 record; the cited artifact is not present in this repository. A fresh posture check on 2026-12-19 returned 3/5 — bind, cli, funnel PASS; tailscale backend Stopped and serve failed — so the 5/5 live result is not reproducible today). |
| 17 | Security hardening | In progress | Independent scans recorded, and four findings remediated with tests: **F-07** redaction now masks `hf_`, `AIza` and JWT shapes before provider error text is persisted; **F-08** `/health/ready` returns a bare verdict so component names and rate-limit configuration are no longer disclosed to anonymous callers; **F-09** the readiness schema re-check is cached for 5s so probe loops cannot become database-query loops; **F-13** CSP, `X-Content-Type-Options` and HSTS are emitted on the app, both UIs and static assets. The current-main reconciliation also found F-10/F-11/F-12 absent despite their earlier closure report; they are now implemented with focused tests: trusted-proxy-only client IP resolution (including disabling Uvicorn's implicit proxy rewriting), SabiChat service-key revocation on shutdown, and a reusable bounded store thread pool with orderly shutdown. These changes have not been verified against a deployed instance. The 2026-12-03 report records F-01..F-13 closed, with credential refs deleted and workflows pinned to commit SHAs; current owner actions remain credential rotation and an external penetration test. |
| 18 | Testing and regression | Complete | 101 new regression tests, all passing, covering surface that had none: `Router.route()`, `HealthRegistry.scoring_observation`, `DeploymentHealth.is_available()`, and 14 `api/completions.py` helpers. Suite 967 passed / 10 skipped. As of 2026-12-03 the suite runs 1642 passed / 1 skipped with PostgreSQL and Redis live, 5693 statements at 99% coverage, with Ruff, mypy, `git diff --check` and `node --check` clean. |
| 19 | CI/CD | Complete | Hosted Actions verified green on `main` at `117082f` (run 45214417046, 2026-11-23): all five check steps passed on the runner — test suite with the Redis service container, Ruff, mypy, frontend syntax check, and the application container build. Supersedes the earlier note that the local docker build failed for lack of a daemon; the hosted runner builds the container. |
| 20 | Production architecture | Complete | — A local Compose stack was proven end to end on 2026-12-03 - five services, fresh migrations `0001`-`0006`, ready health, one 200 completion through Groq recorded in the usage ledger, then teardown (2026-12-03 record; the cited artifact is not present in this repository). Public exposure remains gated behind the owner's review. |

Phase 11 note: unknown capabilities are never treated as verified support; only the deployment-specific evidence in [docs/capabilities.md](docs/capabilities.md) is enabled. Phase 12 note: `scripts/benchmark.py` is now the benchmarking entry point and supersedes `scripts/benchmark_routing.py`; its default output is SYNTHETIC and is a methodology check, **not** proof of warm live-routing performance against real providers.

Cross-cutting workstreams (not phases — numbers, names, and gates above are unchanged): Free Pool runtime enforcement and usage attribution are implemented and API-tested (stub execution, file-backed database); the SabiChat backend (auth, sessions, conversations, gateway chat) is implemented and API-tested the same way; the SabiChat zero-build frontend (`web/`, served at `/app/`) is implemented with serving/contract tests and an optional Playwright smoke procedure; catalogue mapping, quotas, and shared inference remain gated behind Phase 20. None of this alters the Phase 13 training gates.

### Phases 21–63 (built; statuses reconciled 2026-12-11, D13 57–63 accepted 2026-12-13)

[`docs/planning/PHASE_MAP.md`](docs/planning/PHASE_MAP.md) (prepared 2026-11-30) numbers 28 further phases: supply-chain hardening, two read-only discovery spikes, and 25 feature phases holding 27 features (16 core, 11 SabiCrew). The owner accepted the numbering on 2026-12-09 (D-07 accepted), and every specification these phases depend on is `Accepted` in [`docs/planning/APPROVALS.md`](docs/planning/APPROVALS.md). **Phases 00–20 above keep their numbers, names, and gates unchanged.**

Every phase below is built and merged except the owner-parallel plugin rows 62–63, whose current state is recorded under [Operations and plugin work](#operations-and-plugin-work). The status column records the evidence level, not a proposal: **Complete** means implemented, tested, and live-verified; **Implemented** means code and passing tests, with live verification not recorded. The full suite on `main` after #203 was 3565 passed / 17 skipped (environment-gated Redis and PostgreSQL only) — a 2026-12-13 historical figure, not the current suite count.

| Phase | Focus | Status | Notes |
|---:|---|---|---|
| 21 | Supply-chain and CI hygiene | Implemented (2026-12-05) | Hardening; merged #62; report cited (not present in this repository); no live evidence |
| 22 | Protocol discovery | Complete (2026-12-05) | Read-only spike; merged #62; report cited (not present in this repository) |
| 23 | Capability evidence and an explainable route-decision record | Implemented | Merged #55, #62; report cited (not present in this repository) |
| 24 | Cost provenance and budget reconciliation | Implemented | Merged #62; report cited (not present in this repository) |
| 25 | Failure drills and circuit-breaker state | Implemented | Merged #62; report cited (not present in this repository) |
| 26 | Agent-protocol compatibility (`/v1/models`, Anthropic Messages, OpenAI Responses, streaming tool calls) | Implemented | Merged #58, #62; report cited (not present in this repository) |
| 27 | Config-as-code policies and a setup CLI | Implemented | Merged #61, #62; report cited (not present in this repository) |
| 28 | Prompt-cache passthrough and OpenTelemetry export | Implemented | Merged #59, #60 |
| 29 | Harness discovery | Complete (2026-12-05) | Read-only spike; merged #62; report cited (not present in this repository) |
| 30 | SabiCrew: harness manifest v1 | Implemented | Merged #62, #70; reports PHASE29, PHASE30 cited in the build record (not present in this repository) |
| 31 | SabiCrew: seats (keys, budgets, capability gate, telemetry, per-seat ledger) | Implemented | Merged #65, #70 |
| 32 | SabiCrew: Claude Code and Codex manifests | Implemented | Manifests in `src/sabiroute/harness/manifests/`; merged #62 |
| 33 | Memory trust boundary and poisoning defence | Implemented | ADR-001 primitives #63; TBR-10 #71; `memory/trust.py` |
| 34 | Memory lifecycle controls | Implemented | Merged #77; report cited (not present in this repository) |
| 35 | Opt-in cross-client memory MVP | Implemented | Merged #88 |
| 36 | SabiCrew: seat supervisor, isolated homes, journal and undo | Implemented | Merged #87; report cited (not present in this repository) |
| 37 | SabiCrew: team spec, role guidance, shared memory | Implemented | Merged #87; report cited (not present in this repository) |
| 38 | SabiCrew: OpenRig interoperability | Implemented | Merged #87; report cited (not present in this repository) |
| 39 | SabiCrew: community registry and conformance badges | Implemented | Merged #87; report cited (not present in this repository) |
| 40 | Tool-call firewall (controlled MCP proxy) | Implemented | Merged #87; report cited (not present in this repository) |
| 41 | Local-model fallback | Implemented | Merged #96; streaming fallback fails closed (recorded gap) |
| 42 | Outcome capture API | Implemented | Merged #94; report cited (not present in this repository) |
| 43 | Shadow evaluation, synthetic harness only | Implemented | Merged #95; report cited (not present in this repository) |
| 44 | Durable offline queue | Implemented | Merged #96; report cited (not present in this repository) |
| 45 | SabiCrew: seat messaging and queues, or integrate OpenRig | Implemented | SabiCrew; spans 17, 20. FileTransport reference; OpenRig fail-closed |
| 46 | SabiCrew: seat TUI or dashboard | Implemented | SabiCrew; spans 15. Read-only web dashboard extension |
| 47 | SabiCrew: sandboxed execution platforms | Implemented | SabiCrew; spans 17, 20. Declare-and-refuse isolation |
| 48 | SabiCrew: remote hosts for seats | Implemented | SabiCrew; spans 17, 20. Seats are local-only: `--host` is refused `remote_seats_unsupported`; workaround is running SabiRoute on that host as a separate installation |
| 49 | MCP / skills registry (bounded catalog, FS-015) (P-3) | Implemented | Option A resolution 2026-12-12; built #115-#117; D-49-D projection-only; `harness_plane.catalog_paths` default off |
| 50 | Automatic model onboarding / capability metadata (P-1) | Implemented | Accepted 2026-12-11; slices merged #123, #136, #143 |
| 51 | Semantic caching for agent traffic (P-2) | Implemented | Accepted 2026-12-11; slices merged #127, #137, #144; semantic layer off by default |
| 52 | Traffic distillation (P-4) | Implemented | Accepted 2026-12-11; slices merged #132, #138, #150; `training_authorized` stays false |
| 53 | Hedged / speculative requests (P-5) | Implemented | #193/#198 |
| 54 | Tenant RBAC, SSO, compliance pack (P-6) | Implemented | #193/#198 |
| 55 | Unified batch scheduler (P-7) | Implemented | #193/#198; off unless `queue.enabled` |
| 56 | Credits, reseller margins, A2A payments (P-8) | Implemented | Accepted 2026-12-11; slices merged #133, #142, #156; A2A hook off by default, review-gated |
| 57 | Engine contract (D13-49): `EngineClient` protocol, LiteLLM default | Implemented (#203) | Accepted 2026-12-13; `providers/protocol.py` |
| 58 | Cloud account plane (D13-50): BYOK/aggregator/credits, digest-only keys | Implemented (#203) | Accepted 2026-12-13; off by default (`cloud_account.enabled`) |
| 59 | Billing & checkout (D13-51): one USD price, at-cost wallets, injected Paystack | Implemented (#203) | Accepted 2026-12-13; off by default (`billing.enabled`) |
| 60 | Free Pool abuse controls (D13-52): token buckets, aggregator kill switch | Implemented (#203) | Accepted 2026-12-13; off by default (`free_pool.enabled`) |
| 61 | Production-readiness gate (D13-53): load drill + backup/restore drill | Implemented (#203) | Accepted 2026-12-13; explicit-run only |
| 62 | MCP server + capability packs (D13-54, PL-1/PL-4) | Implemented (PL-1 Complete 2026-12-23; PL-4 not started) | Owner-parallel. PL-1 `plugins/sabiroute-mcp/` owner-accepted and closed 2026-12-23 (live-gateway proof, evidence `artifacts/plugins-pl1-pl16-2026-12-23/pl1-mcp-server/EVIDENCE.md`); PL-4 owner-held, not started. See [Operations and plugin work](#operations-and-plugin-work). |
| 63 | Route packs + TypeScript client (D13-55, PL-2/PL-8) | Planned (not started) | Owner-parallel. PL-2 and PL-8 are owner-held and not started (no build spec; `artifacts/plugins-pl1-pl16-2026-12-23/PL-MATRIX.md`). |

> **Register 2026-12-13 (merged):** canonical 49-56 (49=P-3, 50=P-1, 51=P-2,
> 52=P-4, 53=P-5, 54=P-6, 55=P-7, 56=P-8) remain Implemented and unchanged.
> D13 was accepted 2026-12-13 and remapped append-only to **57-63**
> (57 engine contract, 58 cloud account, 59 billing, 60 free pool,
> 61 readiness gate, 62 MCP packs PL-1/PL-4, 63 route packs/TS PL-2/PL-8);
> 57-61 built in #203, 62-63 owner-parallel. D13's original 49-55 numbers
> are superseded — do not read them as this table. See
> `docs/planning/APPROVALS.md` + `PHASE_MAP.md`.

> **Status vocabulary (QA-08, 2026-12-16).** `Implemented` means the code and
> its tests exist and pass, and the feature is reachable through its normal
> entry point. It does not mean the feature is on by default or has been
> exercised against live traffic. Phases 45-61 were previously labelled
> `Complete`/`COMPLETE`; the audit found their evidence is default-off,
> stub, or environment-gated, so they are capped at `Implemented` until live
> evidence exists. `COMPLETE` is reserved for phases with recorded live or
> deployed evidence.

### Phases 64–77 — SabiRoute Context Intelligence Engine (SCIE)

Owner-authorised for full build 2026-12-16. Additive: phases 00–63 are unchanged. Spec: [SCIE/SCIE_ARCHITECTURE_AND_BUILD_SPECIFICATION.md](SCIE/SCIE_ARCHITECTURE_AND_BUILD_SPECIFICATION.md) (sole build authority; an identical copy sits at docs/planning/).

| Phase | Focus | Status | Evidence / notes |
|---:|---|---|---|
| 64 | SCIE-01 Contracts, interfaces and policy skeleton | Completed (Wave A gate, 2026-12-18; #284, `7d9793c`) | Typed contracts, optimizer registry, config schema, feature flags, observe-only mode; disabled by default (`context_intelligence.enabled=False`, `mode=OBSERVE`); 38 tests in `tests/test_scie_01_contracts.py`; merged #284 |
| 65 | SCIE-02 Token accounting and baseline benchmark harness (TE-1) | Completed (Wave A gate, 2026-12-18; #285, `077a186`) | Token estimator, provider usage parser, cached/uncached SQL columns + daily view, benchmark harness `benchmarks/scie/`; cache accounting off unless enabled; 17 tests |
| 66 | SCIE-03 Prompt-cache intelligence (TE-2) | Completed (Wave A gate, 2026-12-18; #287, `119572c`) | Stable prefix ordering, breakpoint placement, prefix immutability guard, drift detection; cache alignment disabled by default; 38 tests |
| 67 | SCIE-04 Deterministic compression engine | Completed (Wave B gate, 2026-12-19; #289, `429b422`) | JSON lossless, log, terminal, diff compactors; content-type detection; transformation explanations; disabled by default; 46 tests |
| 68 | SCIE-05 CCR and recovery infrastructure | Completed (Wave B gate, 2026-12-19; #290/#293, `9dd0046`) | Recovery store, local backend, ciphers, audit, lossy runner, admin routes; 33 tests |
| 69 | SCIE-06 Developer Output Optimizer | Completed (Wave C, #297, `75abf3a`, 2026-12-19) | Developer-command output compaction as a local developer integration (not the gateway request path): adapters, redaction, summarizer, benchmark; disabled by default (`developer_output.enabled=False`, `lossy_enabled=False`); 44 tests; local end-to-end proof recorded 2026-12-24 on real captured output (`artifacts/scie-06-e2e-2026-12-24/e2e-evidence.json`: `pytest -v` 9631 → 628 tokens, failing run 4460 → 2916 with exit status and `FAILED` names preserved); RTK remains not evaluated (`rtk_not_available`; no RTK numbers invented; adapter pending license/API review) |
| 70 | SCIE-07 MCP Context Optimizer | Completed (Wave C, #298, `dab5fc8`, 2026-12-20) | Progressive tool discovery, schema tracking, response projection under `context_intelligence/mcp/`; disabled by default; MCP benchmark `mcp-compressor-approximation`; 47 tests |
| 71 | SCIE-08 Query-aware context retrieval | Completed (Wave D, #303, `d020898`, 2026-12-20) | Query extraction, lexical retrieval baseline, source-span provenance |
| 72 | SCIE-09 Codebase intelligence | Completed (Wave D, #304, `d02b37e`, 2026-12-20) | AST parser adapter, symbol index, repository map, dependency edges, incremental updates |
| 73 | SCIE-10 Conversation context management | Completed (Wave D, #305, `f3ed202`, 2026-12-20) | Duplicate detection, session summary format, important-fact preservation, original-turn retrieval |
| 74 | SCIE-11 Semantic compression backend | Completed (Wave E, #309, `4e596f2`, 2026-12-20) | Optional LLMLingua-2 adapter, quality gate, latency/resource budget, allowlist |
| 75 | SCIE-12 Self-host control-plane hooks | Completed (Wave E, #310, `3d928ed`, 2026-12-20) | Six self-host hook defaults and a read-only admin status route; no tenant/quota/org semantics; disabled by default; multi-user control plane deferred per AGENDA_SETTLEMENT §6 (`PHASE_MAP.md`, `APPROVALS.md` Wave E) |
| 76 | SCIE-13 Savings ledger (TE-3) | Completed (Wave B gate, 2026-12-19; #291/#294, `bae09b1`) | Three separate buckets (routing, cache, compression) never summed; `GET /admin/usage/savings`; unknown price → `null`; 14 tests |
| 77 | SCIE-14 Per-route R6.4 enablement (TE-4) | Completed (Wave B gate, 2026-12-19; #292/#295, `cf1e720`) | Per-route enablement of the existing R6.4 whole-message removal; global default off; tool-bearing routes refused until D8; 14 tests |

Evidence for the SCIE completions is the Wave A/B gate reports recorded in [docs/planning/APPROVALS.md](docs/planning/APPROVALS.md) (Wave A COMPLETED 2026-12-18; Wave B COMPLETED 2026-12-19 on clean archive of `cf1e720`) and `SCIE/OPERATION_PRAXIS.md`; the independent sweep is [artifacts/phase-sweep-00-70-2026-12-19.md](artifacts/phase-sweep-00-70-2026-12-19.md).

### SCIE waves A–E (separate from remediation waves 0–9)

These are the SCIE build waves. They are **not** part of the remediation waves 0–9 (truth in labels, console trust, plugin discovery, security close-out, evidence integrity, functional gaps, production drills, breadth/ML, docs/identity).

| SCIE wave | Phases | Work packages | Goal |
|---|---|---|---|
| **A — Observe** | 64–66 | SCIE-01, SCIE-02, SCIE-03 | Inspect and classify context, record token distribution and provider cache usage, establish the baseline; never modify requests |
| **B — Safe deterministic optimization** | 67, 68, 76, 77 | SCIE-04, SCIE-05, SCIE-13, SCIE-14 | JSON lossless, log, terminal and diff compaction; CCR recovery; savings ledger (three buckets, never summed); per-route R6.4 enablement; safe mode default |
| **C — Agent and MCP integrations** | 69, 70 | SCIE-06, SCIE-07 | Developer Output Optimizer, MCP Context Optimizer, portable agent skills; benchmark against RTK and MCP alternatives |
| **D — Retrieval intelligence** | 71–73 | SCIE-08, SCIE-09, SCIE-10 | Query-aware evidence extraction, AST symbol retrieval, repository maps, conversation context management |
| **E — Advanced and self-host hooks** | 74, 75 | SCIE-11, SCIE-12 | Optional LLMLingua-2 adapter with quality gate and budgets; self-host control-plane hooks and a read-only admin status route (no tenant/quota/org semantics; multi-user control plane deferred) |

Wave order: A → B → C → D → E.

**Wave status (2026-12-20).** Wave A (64–66) **COMPLETED** 2026-12-18 (#284, #285, #287). Wave B (67, 68, 76, 77) **COMPLETED** 2026-12-19 (#289, #290/#293, #291/#294, #292/#295). Wave C (69, 70) **COMPLETED** 2026-12-19/20 (#297, #298). Wave D (71–73) **COMPLETED** 2026-12-20 (#303, #304, #305). Wave E (74, 75) **COMPLETED** 2026-12-20 (#309, #310; phase 75 rescoped to self-host hooks only). All SCIE phases 64–77 complete. SCIE tests: 411 passed.

The ordering above follows decision **D-07** (accepted 2026-12-09; SabiCrew Harness Connect before memory). The seven former parking-lot candidates were approved by the owner on 2026-12-11 ("Approve all") and numbered 50-56 above; the MCP/skills registry was numbered phase 49 and built. A parked item gets a number only after an owner decision, a written spec, and a threat review.

Phase 13's gates are unaffected by any of this: no phase authorises training.

### Owner-assigned operation phases 78–87

Numbering and status below are taken only from [docs/planning/APPROVALS.md](docs/planning/APPROVALS.md), [docs/planning/PHASE_MAP.md](docs/planning/PHASE_MAP.md) and the slice ledgers under `artifacts/operation-*`. **Complete** means the owner recorded closure; **Implemented** means the builder gate passed and the spec was owner-accepted, with no owner closure entry recorded here; **Blocked** means implemented work is held behind an open gate.

| Phase | Slice | Status (as recorded) | Record |
|---|---|---|---|
| 78 | Compass C-WP-01 — Customer webapp foundation | Implemented — accepted 2026-12-22, BUILT per ledger, owner completion not recorded | `artifacts/operation-compass-cwp01-2026-12-22/COMPLETED_LEDGER.md` |
| 79 | Compass C-WP-02 — Authentication, invitations, session and scope switcher | Implemented — accepted 2026-12-22, BUILT per ledger, owner completion not recorded | `artifacts/operation-compass-cwp02-2026-12-22/COMPLETED_LEDGER.md` |
| 80 | Glasshouse WP-03/S2 — tenant-scoped API keys | Implemented — builder COMPLETE, owner closure not recorded | `artifacts/operation-glasshouse-wp03-s2-2026-12-22/COMPLETED_LEDGER.md` |
| 81 | Compass C-WP-03 — Overview and Activity (customer analytics) | Implemented — builder COMPLETE, owner closure not recorded | `artifacts/operation-compass-cwp03-2026-12-22/COMPLETED_LEDGER.md` |
| 82 | Glasshouse WP-04/S3 — workspace budgets and single evaluation order | Implemented — DONE_WITH_CONCERNS per closure pass | `artifacts/operation-glasshouse-wp04-s3-2026-12-23/COMPLETED_LEDGER.md` |
| 83 | Compass C-WP-04 — Keys (customer tenant keys) | Complete — owner closure recorded 2026-12-23 | `artifacts/operation-compass-cwp04-2026-12-22/COMPLETED_LEDGER.md` |
| 84 | Glasshouse WP-05/S4a — wallet ledger, checkout session and entitlement wiring | Implemented — DONE 2026-12-23 | `artifacts/operation-glasshouse-s4a-2026-12-23/COMPLETED_LEDGER.md` |
| 85 | Glasshouse WP-06/S4b — legal, pricing and disclosure pages | Implemented — DONE; publication held (pages 404/unlinked, text unapproved) | `artifacts/operation-glasshouse-g-wp05b-2026-12-23/LEDGER.md` |
| 86 | Compass C-WP-05 — Budgets (customer workspace budgets) | Complete — owner closure recorded 2026-12-23 | `artifacts/operation-compass-cwp05-2026-12-23/COMPLETED_LEDGER.md` |
| 87 | Glasshouse G-WP-05B — Dual-gateway FX multi-currency checkout | Implemented — implementation closure recorded 2026-12-23; §11.4 pre-enablement gate OPEN | `artifacts/operation-glasshouse-g-wp05b-2026-12-23/LEDGER.md` |

## Operations and plugin work

### Operation Compass (phases 78–83, 86)

- **C-WP-04 (Phase 83) — Complete, owner-closed 2026-12-23.** Ledger: [COMPLETED_LEDGER.md](artifacts/operation-compass-cwp04-2026-12-22/COMPLETED_LEDGER.md).
- **C-WP-05 (Phase 86) — Complete, owner-closed 2026-12-23.** Ledger: [COMPLETED_LEDGER.md](artifacts/operation-compass-cwp05-2026-12-23/COMPLETED_LEDGER.md). Its target-size fix evidence is [a11-target-size-fix/README.md](artifacts/operation-compass-cwp05-2026-12-23/a11-target-size-fix/README.md): the console table probe prints compact JSON and flushes stdout before exit; 4/4 probe checks, 166 targets, 75 nav items min 207×44, 0 undersized; 45 focused tests, live a11y 1 passed (28 checks). Nav height below 1440 px width was not re-measured.
- **C-WP-06 — not started / paused.** No accepted spec, phase assignment or builder ledger exists in `APPROVALS.md`, `PHASE_MAP.md` or `artifacts/`. Its blueprint says the wallet, ledger, top-up, invoices and pricing/legal UI wait on S4a/S4b, an owner approval record and owner-approved legal text; billing/cloud flags default off.

### Operation Lantern (Phase 15)

- **Phase 15 — COMPLETE** by owner visual sign-off recorded 2026-12-23 ([triage and sign-off](artifacts/phase15-lantern-remediation-2026-12-23/FULL-SUITE-FAILURE-TRIAGE-2026-12-23.md), [chrome-check/report.json](artifacts/phase15-lantern-remediation-2026-12-23/chrome-check/report.json)).
- Evidence as recorded: 0 CSP/console events, 0 inline scripts, 211 targeted tests, a11y 26/26, table probe 12/12, reduced-motion 0 animations. Strict `script-src 'self'` CSP unchanged; flags unchanged.
- Full-suite triage: the three PL-1 uncommitted regressions were fixed separately (PL-1 closed); the four time-of-day billing-test failures (`tests/test_s4a_checkout.py` ×3, `tests/test_g_wp05b_routes.py` ×1) are carried separately as environmental. No zero-failure full-suite claim is made.

### Operation Glasshouse (phases 80, 82, 84, 85, 87)

- **G-WP-05B (Phase 87) — implementation complete, recorded 2026-12-23** ([LEDGER.md](artifacts/operation-glasshouse-g-wp05b-2026-12-23/LEDGER.md); pre-enablement evidence under [pre-enablement/](artifacts/operation-glasshouse-g-wp05b-2026-12-23/pre-enablement/)). Clean-tree rerun: 5440 passed, 11 skipped, 0 failed excluding `tests/test_harness_conformance_r2b.py`; 109 focused tests passed; ruff and mypy clean.
- **§11.4 pre-enablement gate is OPEN.** Billing and cloud flags remain default-off; Paystack launch scope is NGN-only; Polar sandbox proof is **Blocked** pending the webhook secret and product IDs; zero-decimal checkout and automatic partial refunds remain disabled; S4b pricing/legal pages remain 404/unlinked with text unapproved.

### Plugin catalogue (owner-held, phases 62–63)

Reflected only as recorded in [PL-MATRIX.md](artifacts/plugins-pl1-pl16-2026-12-23/PL-MATRIX.md) and [pl1-mcp-server/EVIDENCE.md](artifacts/plugins-pl1-pl16-2026-12-23/pl1-mcp-server/EVIDENCE.md):

| Plugin | Status |
|---|---|
| PL-1 (`plugins/sabiroute-mcp/`) | Complete — owner-accepted and closed 2026-12-23 |
| PL-5 (SabiCrew) | Working |
| PL-2, PL-4, PL-8 | Not started (owner-held) |

The matrix also records 2 publishable plugins, 4 blocked and 10 not plugins; no plugin status here is upgraded beyond that record.

## Proof, not promises

Every claim below is exercised on a documented real request path or by a recorded probe.
Statuses use the vocabulary in [CLAUDE.md](CLAUDE.md); nothing here is upgraded without evidence.

| Claim | Proof |
|---|---|
| A real provider 429 drove a real deterministic fallback | `docs/routing.md` (Phase 05, 2026-11-23) |
| 6 of 14 provider aliases verified by probe | `docs/providers.md` (`scripts/probe_provider_aliases.py`, 2026-11-23) |
| Scoring signals persist to Redis, hydrate on restart, degrade to in-memory | `docs/routing-scoring.md` (Phase 12, live-verified 2026-11-23) |
| Console is browser-verified and accessibility-tree verified | `docs/admin-dashboard.md` (Phase 15, 2026-11-23 / 2026-12-03) |
| Hosted CI is green on `main`, including the container build | `.github/workflows/ci.yml` (Phase 19) |
| Security scans and remediations are recorded | `docs/security.md` (Phase 17) |

## What this is not

- **Not a LiteLLM fork or proxy.** LiteLLM is the execution engine; SabiRoute is the control plane above it.
- **Not a provider.** It holds no model weights and serves no inference.
- **Not an ML router yet.** Deterministic routing first; ML routing is gated on data (Phase 13 blocked).
- **Not production-ready.** Alpha, local-first, single-operator.
- **Not an assistant product.** The gateway promises routing, not a chat surface.

## Why SabiRoute?

Modern AI applications depend on multiple model providers. One model is faster, another cheaper, another better at reasoning or coding or long context — and any of them can simply be unavailable.

The problem is not only:

> "How do I call an LLM?"

The more interesting systems problem is:

> **"How do I decide which available deployment should handle this particular request, while remaining reliable when providers fail?"**

SabiRoute is being built around that question. The goal is a system where applications talk to one stable endpoint while measured, explainable routing decisions happen underneath — based on real constraints and evidence, not provider marketing claims.


## Architecture

### Responsibility boundary

```text
                    Clients
        (Chatbox · IDEs · CLIs · apps · agents)
                       │
                       ▼
              ┌─────────────────┐
              │   SabiRoute API │◄──────────── PostgreSQL: keys, usage,
              ├─────────────────┤◄────────────   budgets, routing decisions
              │ Authentication  │
              │ Budgets & rate  │◄──────────── Redis: rate-limit buckets,
              │ Classification  │◄────────────   fast state
              │ Capability and  │
              │   health filters│
              │ Routing score   │
              │ Fallback        │
              └────────┬────────┘
                       ▼
             LiteLLM execution layer
                       │
        ┌──────────────┼──────────────┐
        ▼              ▼              ▼
     Gemini         Groq        OpenRouter · …
```

The boundary is intentional:

- **SabiRoute** owns eligibility, policy, routing, health constraints, governance, and routing telemetry.
- **LiteLLM** owns provider execution, provider adapters, and streaming mechanics.

SabiRoute decides which deployment should be attempted; LiteLLM executes the provider request.

### Request flow

![Request flow: client request, access checks, candidate eligibility, route selection, LiteLLM execution, and observed outcome. Retryable failures return to bounded route selection.](docs/diagrams/readme-request-flow.svg)

![Request routing (illustrative animation loop): a request passes admission, eligibility, selection, execution, and telemetry.](media-library/SabiRoute-Media-Library-v2.3/13-production-assets/08-motion-and-gifs/sabiroute-routing-flow-loop.gif)

*Illustrative animation loop — a conceptual visualization of the stages above, not a recording of live traffic. Static frame: `08-motion-and-gifs/frames/route-flow-frame-01.png`.*

The request path implemented today:

1. Receive the client request.
2. Authenticate and authorize it (client key / admin key boundary).
3. Apply rate-limit and budget admission checks.
4. Classify the request and establish required capabilities.
5. Discover candidate deployments from the route policy.
6. Exclude candidates that fail capability, health, or policy requirements.
7. Select among eligible candidates (configured priority or measured scoring).
8. Execute through LiteLLM.
9. On retryable failure, fall back per the retry and eligibility rules.
10. Normalize the response and persist operational telemetry.

Free Chat requests (the SabiChat mode) pass an additional explicit-allowlist gate between steps 6 and 7: only mapped deployments stay eligible, fallback cannot leave the allowlist, and denials happen before execution with stable reasons. The SabiChat backend traverses this same numbered path in process — it is a client of the gateway, not a parallel router.

The stages above are represented in code and automated tests. The documented live-path evidence covers successful requests plus the 2026-11-23 provider-failure, cooldown and live-telemetry verifications; budget exhaustion and rate-limit rejection have not been live-verified against real services. See the [roadmap](#️-engineering-roadmap) and [known limitations](#️-known-limitations). ML scoring is deliberately absent from this flow — it is a future, gated addition. The authoritative architecture record, roadmap milestones, and production gates live in [docs/architecture-decision-record.md](docs/architecture-decision-record.md).


## Core capabilities and direction

### Context-aware routing

Workload classes narrow the candidate pool before selection:

| Request type | Primary bias |
|---|---|
| `inline_completion` | Latency |
| `chat` | Quality and context |
| `coding_agent` | Reasoning and tool capability |

Classes come from explicit request metadata (`sabi_route_request_type`) and route requirements — prompt wording is never treated as evidence of a coding or reasoning task. Deployment-specific capability metadata drives filtering; see [docs/capabilities.md](docs/capabilities.md) for the classification rules and the current evidence matrix.

### Health-aware fallback

A provider failure becomes a controlled routing event, not an application outage. Unhealthy deployments are excluded from the eligible pool, deterministic fallback tries the next eligible candidate, and cooldown lets failed deployments recover. Retryable failures (eligible 429/5xx responses, timeouts, connection failures) are distinguished from errors that must not be blindly retried. Fallback and cooldown are implemented and unit-tested (Phases 05–06). Both were live-verified against real providers on 2026-11-23: a real OpenAI 429 drove a deterministic fallback, and cooldown recovery was exercised across five real requests (see the Phase 05 and 06 rows below). Budget exhaustion and rate-limit rejection have not been exercised on the live path. The former active `ProviderHealthChecker` was removed after verification that nothing referenced it — it was never wired into the request path. Per-deployment `num_retries: 1` in `config/config.yaml` is a LiteLLM proxy-level knob; SabiRoute's own bounded fallback loop lives in `src/sabiroute/api/completions.py` and routes every attempt through `Router.choose_deployment` (see `docs/proxy-retry-visibility.md`).

![Fallback flow (reference illustration): validate the request, attempt an eligible target, and only step to the next eligible target when the failure is recoverable and policy permits.](media-library/sabiroute-media-library-v2.4-readme-supplement-20261019-091911/03-diagrams/fallback-flow-reference.svg)

*Reference illustration — retry counts and exact fallback semantics are defined by code and `docs/proxy-retry-visibility.md`, not by this diagram.*

![Bounded fallback (illustrative animation loop): the gateway attempts eligible deployments in turn, excluding each failed candidate, until success or exhaustion.](media-library/SabiRoute-Media-Library-v2.3/13-production-assets/08-motion-and-gifs/sabiroute-bounded-fallback-loop.gif)

*Illustrative animation loop — a conceptual visualization, not a recording of live traffic. Static frame: `08-motion-and-gifs/frames/bounded-fallback/bounded-fallback-frame-01.png`.*

### Virtual model policies

Clients request a virtual route instead of hard-coding provider/model pairs — `ultimate`, `coding`, `research`, `reasoning`, `fast`, or `cheap`. (`SabiRoute_Research`-style names resolve to the same policies, case-insensitively.) The underlying deployments can change without touching every client configuration. Route files are validated at startup; unknown aliases or invalid candidates fail loudly instead of silently routing everywhere. See [docs/routing.md](docs/routing.md).

### Governance on the request path

Authentication, budgets, and rate limits run on the real request path, not in side configuration (Phase 09 exercised on the documented live run; Phase 10 unit- and API-tested):

- client API keys with create / rotate / revoke lifecycle, stored as SHA-256 digests only;
- per-key model allowlists enforced at eligibility, before any upstream call, with `GET /v1/models` reporting exactly what a key may call (FS-003);
- a separate admin bootstrap credential for `/admin/*`;
- per-key token-bucket rate limits (atomic in Redis, fail-closed when Redis is unsafe);
- per-key daily and monthly token/cost budgets with transactional reservation.

Details: [docs/security.md](docs/security.md), [docs/limits-and-usage.md](docs/limits-and-usage.md).

### SabiChat

User-facing chat over the same gateway — not a second router. Backend implemented and API-tested (stub execution, file-backed database; no live providers yet), with a zero-build browser UI (`web/`, served at `/app/`) covered by automated serving and contract tests (`tests/test_sabichat_web.py`); interactive browser behavior is exercised through the optional Playwright smoke procedure referenced there, not by assertions in that file:

- `POST /v1/auth/register|login|logout`, `GET /v1/auth/me`, `GET /v1/chat/quota-summary` (session-authenticated; quota owner comes only from the validated session) — PBKDF2-hashed passwords (never plaintext), opaque bearer sessions (digest-only storage, 7-day expiry, logout revocation), generic failures that do not reveal whether an account exists, per-IP sign-in rate limits on register/login (generic `Too many attempts` responses);
- `POST|GET /v1/conversations`, `GET|POST /v1/conversations/{id}[/messages]` — every read and write is owner-scoped (another user's ID looks identical to a nonexistent one), bounded pagination (default page of 20, max 50), message size caps (8,000 chars per message, 120-char titles);
- chat invokes the gateway's own `POST /v1/chat/completions` in process with a server-held service key, forcing Free Chat mode itself — policy, budgets, Free Pool eligibility, and usage accounting apply unchanged, and gateway errors map to fixed public messages. A client-supplied Free Chat marker is ignored; only the server-held marker takes effect.

![SabiChat interface (concept mockup): conversation list beside a chat thread served from the shared gateway.](media-library/sabiroute-media-library-v2.4-readme-supplement-20261019-091911/04-sabichat/sabichat-interface-concept.svg)

*Concept mockup — an illustration of the intended experience, not a screenshot of the running application (the file itself carries this label).*

The UI keeps the session token in memory only (reload signs out), renders model output as text, guards double submits, and maps expiry/rate-limit/eligibility failures to clear states. Interim limits: one service key held only in memory (a restart re-mints it; old rows are retained), rate limits shared through Redis when `REDIS_URL`/`REDIS_HOST` is set and per-process otherwise (the limit is then per worker, and `SabiChatService.limiter_scope` reports which), history window of 20 messages with a fixed response cap (`GATEWAY_MAX_TOKENS = 1024`). No BYOK, no billing — those are later phases.

### Observability

The gateway records latency, success/failure, provider/deployment, token usage, error category, and routing decisions with score breakdowns. Estimated and provider-reported tokens are kept separate; cost is recorded only when calculable from configured pricing — missing cost data is never presented as observed cost.

![Observability pulse (illustrative animation loop): attempts, outcomes, and usage evidence accumulate as requests flow through the gateway.](media-library/SabiRoute-Media-Library-v2.3/13-production-assets/08-motion-and-gifs/sabiroute-observability-pulse-loop.gif)

*Illustrative animation loop — a conceptual visualization, not a live telemetry dashboard. Static frame: `08-motion-and-gifs/frames/observability-pulse/observability-pulse-frame-01.png`.*

![Request lifecycle (reference illustration): ingress, identity and policy, routing, execution, and response.](media-library/sabiroute-media-library-v2.4-readme-supplement-20261019-091911/03-diagrams/request-lifecycle-reference.svg)

*Reference illustration — exact ordering and guarantees are defined by `src/sabiroute/api/completions.py` and the request-path section below.*

### Token-saving strategies

SabiRoute saves tokens in four places today, each with a different guarantee. The planned **SabiRoute Context Intelligence Engine (SCIE)** — phases 64–77, below — adds cache-hit accounting, cache alignment, a three-bucket savings ledger and deterministic compression on top of these:

| Strategy | Where | State | What it saves |
|---|---|---|---|
| **Request-transform compression** | `src/sabiroute/request_transform/` | Built, ships **dark** (`OptimizationPolicy.enabled = False`) | Whole-message removal under a protected set (system, last user, last assistant, every message up to the last `cache_control` breakpoint) and atomic tool-exchange spans. Content is never rewritten, so JSON and tool calls stay intact. |
| **Prompt-cache passthrough** | Phase 28 | Implemented | Preserves `cache_control` breakpoints so provider prompt caching works. The compression pass protects cached prefixes because rewriting one turns a cache *read* into a cache *write*. |
| **Idempotency-Key dedupe** | `src/sabiroute/idempotency.py` | Implemented | A duplicate request with the same key and payload replays the stored response instead of executing again. |
| **SabiChat history cap** | `src/sabiroute/api/chat.py` | Implemented | Fixed 20-message window; no summarisation. |

The compression pass is the R6.4 reimplementation of two ideas from `litellm.compress()` — protected indices and atomic tool spans — not a copy of it. It is **not** the "RTK" or "Caveman" strategies named in the R6 design documents: those names describe design intent, and the R6 scorecard still marks R6.2–R6.5 **NOT AUTHORISED**. The pipeline is wired into `completions.py` but returns the original request untouched until the owner flips `OptimizationPolicy.enabled`.

### SabiRoute Context Intelligence Engine (SCIE)

SCIE is the planned context-optimization subsystem: it inspects incoming context, classifies it, decides whether optimization is worthwhile, applies at most one deterministic or reversible transformation, preserves the original where information is removed, and measures the real economic and quality impact. It is additive to the existing gateway — **SabiRoute decides. LiteLLM executes. Evidence guides the path.**

- **Spec:** [SCIE/SCIE_ARCHITECTURE_AND_BUILD_SPECIFICATION.md](SCIE/SCIE_ARCHITECTURE_AND_BUILD_SPECIFICATION.md) (sole build authority; an identical copy sits at docs/planning/).
- **Phases:** 64–77 (see the roadmap table below).
- **Waves:** SCIE Waves A–E, separate from the remediation waves 0–9.
- **Hard rules:** no stacked lossy compressors; no compression inside a cached prefix; no model-assisted rewriting on the hot path; no inferred cache hits; no silent tool-result rewriting in core; no "tokens saved" number that mixes buckets.
- **What it adds to token saving:** cache-hit accounting (`cached_tokens`, `cache_write_tokens`, `cache_source`), cache alignment (stable prefix ordering, breakpoint placement, prefix immutability, drift detection), a three-bucket savings ledger (`routing_savings`, `cache_savings`, `compression_savings`), per-route R6.4 enablement, deterministic JSON/log/terminal/diff compaction, CCR recovery, MCP/tool-output pruning, query-aware retrieval, codebase intelligence, conversation context management, optional LLMLingua-2, and the Cloud optimization control plane.

### Future ML-assisted routing

Machine learning is a later, gated stage — never a substitute for safe deterministic routing:

```text
Explicit eligibility and deterministic routing
                    ↓
          Measured routing signals
                    ↓
     Trustworthy, time-aware telemetry
                    ↓
       Dataset and evaluation checks
                    ↓
       Training only when justified
                    ↓
     Guarded inference and integration
                    ↓
       Benchmark against the baseline
```

An ML selector may only choose among deployments already deemed eligible. It must never bypass authentication, budgets, capabilities, health exclusions, or policy constraints — and if it fails, the deterministic path remains.


## Routing intelligence

Routing intelligence is built in layers, each resting on a trustworthy one below it.

**Layer 1 — Deterministic routing.** Configured policy and priority, healthy candidates, bounded fallback. Verified and the operational baseline.

**Layer 2 — Capability-aware routing.** Required capabilities are explicit and filter candidates before selection. Unknown capability values never count as confirmed support, and capabilities are never inferred from provider or model names. Implemented with tests; deployment-specific evidence remains incomplete for most deployments (Phase 11).

**Layer 3 — Measured deterministic scoring.** For the current measured-routing baseline, the established formula is:

```text
score = 0.7 * success_rate + 0.3 * latency_normalized
```

The scoring version is `deterministic-v1` (weights and thresholds live in `config/config.yaml`). This formula is a preserved baseline; changing it requires a separately reviewed design and benchmark. Signals are process-local (operational success rate and mean observed latency); on cold start, missing, or stale signals the scorer falls back to configured route order rather than inventing evidence. Full semantics: [docs/routing-scoring.md](docs/routing-scoring.md).

**Layer 4 — ML-assisted routing (future, gated).** The first target is attempt-level operational success. Every executed provider attempt must have its own observed outcome — a logical request that fell back contains several attempts, and they are not all labeled by the final result. Hard constraints on the data:

- HTTP success is an operational outcome, not answer quality.
- An unselected deployment has no observed outcome; no counterfactual labels are invented.
- API-level failures before provider execution are not fabricated into provider-attempt failures.
- Timeout labels are not inferred from generic transport errors.
- Cost values, quality labels, and counterfactual outcomes are never invented.
- Observational data is selection-biased; training requires trustworthy pairing, temporal provenance, outcome variation, coverage, and a defensible chronological evaluation design.

The model must never override capability, health, security, budget, or policy constraints.


## Provider strategy

`config/config.yaml` is the runtime deployment catalog for both SabiRoute and LiteLLM. Fourteen aliases are configured across providers such as OpenAI, Google Gemini, Groq, Together AI, DeepInfra, Moonshot/Kimi, MiniMax, Cloudflare Workers AI, OpenRouter, Hugging Face, Cerebras, NVIDIA NIM, Cohere, and Pollinations AI. The full alias → model → credential table lives in [docs/providers.md](docs/providers.md).

Runtime evidence is deployment-specific and deliberately narrow:

| Deployment | Verified capabilities | Evidence |
|---|---|---|
| `sabiroute-gemini` | `chat` | Non-empty text completion through SabiRoute → LiteLLM |
| `sabiroute-groq` | `chat`, `streaming` | Non-empty completion and incremental SSE chunks end to end |
| `sabiroute-openrouter` | `chat` | Non-empty text completion through the configured OpenRouter deployment |

All other configured deployments remain **configured but unverified** (`sabiroute-openai` has a prior request that returned no credits). Capability matrix: [docs/capabilities.md](docs/capabilities.md).

![Provider network (illustrative animation loop): the gateway fans out across configured provider deployments and selects among the eligible ones.](media-library/SabiRoute-Media-Library-v2.3/13-production-assets/08-motion-and-gifs/sabiroute-provider-network-loop.gif)

*Illustrative animation loop — deployment layout is conceptual, not a live provider-status view. Static frame: `08-motion-and-gifs/frames/provider-network/provider-network-frame-01.png`.*

> **Configured ≠ operational.** A provider appearing in configuration proves only that the alias and credential reference exist. A deployment becomes operational after: configuration → credentials → provider access → health test → real request → streaming test → fallback test.

Planned expansion may include DeepSeek, Mistral, xAI, and Ollama. Note that the fragments under `config/models/` are **not** loaded by the current runtime — `config/config.yaml` is the single catalog. Never put credential values in YAML, reports, or terminal output.


## ML readiness status (Phase 13)

Five status dimensions, kept deliberately separate:

| Dimension | Status |
|---|---|
| ML data-foundation implementation | Implemented — schema `1.1` feature snapshots and a read-only audit tool, committed as `71271fc` (phase-13.1 routing data foundation) |
| Live request-path verification | Passed for two bounded requests — one non-streaming (`research` policy → OpenRouter) and one streaming (Groq, SSE frames terminated with `[DONE]`); schema `1.1` records persisted |
| Aggregate dataset integrity | **Failed** — one feature/outcome count mismatch and one outcome without a feature snapshot remain visible by design |
| Training readiness (13.3) | **Blocked** — no outcome variation and no defensible chronological split |
| Commit isolation (2026-10-10) | Every phase-scoped group is committed on `feat/sabiroute-routing-foundation` — foundation, capabilities, scoring, registry, route-loading, security primitives, request-path wiring, dataset foundation, README, and the provider harness. No source, configuration, or test file is left modified or uncommitted; the only open tracked change in the working tree is this documentation reconciliation. |

The latest read-only database audit **succeeded** and reported:

- 7 logical requests · 6 provider attempts · 5 feature snapshots · 6 labeled outcomes;
- all six provider attempts successful → **no outcome variation**;
- 2 attempts with verified temporal provenance; 4 with unknown or unavailable provenance;
- 1 feature/outcome count mismatch; 1 outcome without a feature snapshot;
- **no usable chronological evaluation split** (at least one attempt lacks a decision timestamp).

An earlier audit attempt was blocked by the execution environment (`Operation not permitted`); that was an environment access limitation, **not** a PostgreSQL outage. The historical unmatched observation has a successful provider outcome but no feature snapshot or attempt timestamps — it is left unrepaired on purpose. Do not fabricate timestamps or reconstructed features for it; a future training export must exclude it unless an authoritative original snapshot is recovered.

Phase status: **13.1** data foundation — implemented · **13.2** target/labels/provenance/audit — in progress (live sub-gate passed, aggregate closure pending) · **13.3** training and evaluation — **blocked** · **13.4** guarded inference — blocked pending a valid trained artifact · **13.5** ML selector integration — blocked pending validated inference. **No model has been trained or deployed.**

Training stays locked until a fresh audit establishes sound feature/outcome pairing and temporal provenance, meaningful outcome variation, adequate coverage, and a leakage-safe chronological evaluation design — and even then, automated checks lead to human review, not automatic authorization to train. Observations should come from normal authorized traffic; never manufacture failures or randomize selection to grow the dataset. Details: [docs/phase13-data-foundation.md](docs/phase13-data-foundation.md).


## Getting started

> **Local development setup.** Use `.env.example` as the environment template and keep `.env` local — never commit API keys, provider credentials, or database secrets.

**Prerequisites:** Python 3.11–3.13, [uv](https://docs.astral.sh/uv/), and Docker (for the Compose stack).

```bash
# 1. Install dependencies into .venv
uv sync

# 2. Configure the environment (fill in values locally)
cp .env.example .env

# 3. Start LiteLLM, PostgreSQL, and Redis
docker compose up -d

# 4. Run the gateway on the host (default 127.0.0.1:8000)
./.venv/bin/sabiroute
```

Key environment variables (names only — see `.env.example` for the full list): `DATABASE_URL`, `SABIROUTE_ADMIN_KEY`, `LITELLM_MASTER_KEY`, `LITELLM_SALT_KEY`, `LITELLM_PORT`, `REDIS_URL`, plus per-provider credentials (`GEMINI_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`, …). The gateway honors `SABIROUTE_HOST` and `SABIROUTE_API_PORT`, and `SABIROUTE_ROUTES_PATH` for a custom route directory.

![Quickstart lifecycle (reference visual): configure routes and providers, authorize the key, select an eligible deployment, execute through LiteLLM, and observe outcome and usage.](media-library/SabiRoute-Media-Library-v2.3/13-production-assets/04-github-readme/sabiroute-quickstart-lifecycle-visual.svg)

*Reference visual — follow the commands above and `.env.example` for the exact setup; stage names are illustrative.*

Two supported topologies: **host-run SabiRoute** beside the Compose stack, or the **SabiRoute container** (`docker build -t sabiroute .`, non-root, health-checked on readiness; SabiChat UI at `/app/`) — including via `docker compose up --build`, which runs the explicit one-shot schema migration (`sabiroute-migrate`) and starts the API service, with loopback-only ports, only after that migration exits 0. When running on the host, point `DATABASE_URL` at `127.0.0.1` with the published port — the Compose service names only resolve inside the Compose network. CI (`.github/workflows/ci.yml`) runs the suite, Ruff, mypy, a JS syntax check, and the container build. Full topology, PostgreSQL TLS, migration, and rollback notes: [docs/deployment.md](docs/deployment.md).

### API usage

| Endpoint | Auth | Purpose |
|---|---|---|
| `POST /v1/chat/completions` | client key | OpenAI-compatible chat completions (streaming supported) |
| `GET /health`, `GET /health/live` | public | Liveness |
| `GET /health/ready` | public | Readiness (startup succeeded, deployments configured, accounting available) |
| `GET /v1/chat/quota-summary` | SabiChat session | Per-user quota summary for the chat experience |
| `POST /admin/api-keys` (+ rotate / revoke) | admin key | Client key lifecycle |
| `PUT/GET/DELETE /admin/api-keys/{id}/rate-limit` | admin key | Per-key request rate and burst |
| `PUT/GET/DELETE /admin/api-keys/{id}/budget` | admin key | Daily/monthly token and cost budgets |
| `GET /admin/api-keys/{id}/usage` | admin key | Per-key usage |
| `GET /admin/metrics`, `/admin/latency`, `/admin/errors`, `/admin/usage` | admin key | Telemetry |
| `GET /admin/usage/daily?from=&to=&tz=` | admin key | Cross-key, date-ranged ledger aggregate, one bucket per calendar day (read-only) |
| `GET /admin/requests/recent?limit=` | admin key | Newest-first cross-key ledger rows, six fields, no request content (read-only) |

```bash
# Create a client key (admin key required; the plaintext key is returned once)
curl -s http://127.0.0.1:8000/admin/api-keys \
  -H "Authorization: Bearer $SABIROUTE_ADMIN_KEY" \
  -H "Content-Type: application/json" \
  -d '{"project_id":"project-a","name":"local-dev"}'
```

```bash
# OpenAI-compatible chat completion through a virtual policy
curl -s http://127.0.0.1:8000/v1/chat/completions \
  -H "Authorization: Bearer $SABIROUTE_CLIENT_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "research",
    "messages": [{"role": "user", "content": "Summarize the trade-offs of HTTP/2 multiplexing."}],
    "max_tokens": 256
  }'
```

`model` accepts a deployment alias (for example `sabiroute-gemini`) or a virtual route name (`ultimate`, `coding`, `research`, `reasoning`, `fast`, `cheap`). Add `"stream": true` for SSE streaming — streaming requires a deployment with verified `streaming` support.


## Testing and validation

```bash
# Unit and API tests (local development)
./.venv/bin/python -m pytest

# Lint and type checks (configured in pyproject.toml)
./.venv/bin/ruff check src tests scripts config
./.venv/bin/mypy src
```

Tiered offline-first guide (fast checks, local regression, opt-in integration, external-service
boundaries), with the exact expected result and skip semantics: [docs/local-validation.md](docs/local-validation.md).

The Ruff command is scoped to the maintained tree on purpose: `pyproject.toml` defines no excludes, so a whole-tree `ruff check .` also scans untracked local tool artifacts (for example vendored skill scripts under `.claude/`), which currently report hundreds of findings unrelated to this project. `ruff check src tests scripts config` is the reliable gate — it passes on the maintained code, and nothing in that scope is suppressed.

Operational and verification tooling:

| Script | Purpose | Notes |
|---|---|---|
| `scripts/audit_routing_dataset.py` | Read-only routing dataset audit; `--export` is readiness-gated candidate JSON, `--diagnostic-export` is diagnostic-only JSON, and `--exclude-pre-instrumentation` scopes the audit to rows satisfying the current feature schema while naming every excluded row | Requires `DATABASE_URL`; never trains or writes to the database |
| `scripts/verify_postgres.py` | Temporary-key PostgreSQL lifecycle check, self-cleaning | Prints database/role names, never passwords |
| `scripts/verify_phase10.py` | Exercises request accounting and rate limits against local services | Local services only |
| `scripts/benchmark_routing.py` | Synthetic `priority` vs `measured` comparison | No provider calls — methodology check, not provider evidence |
| `scripts/test_providers.py` | Live provider verification | Makes **real** provider requests; writes `reports/provider_verification.json` — review and sanitize before sharing |

An HTTP 200 is not acceptance. Validation covers the layers that actually fail:

- **Provider:** credentials, request behavior, streaming, supported capabilities.
- **Gateway:** authentication, policy, eligibility, routing, fallback, response handling, telemetry persistence.
- **Data:** request/attempt/snapshot linkage, temporal provenance, schema compatibility, audit correctness.
- **Failure paths:** 429/5xx, timeouts, connection failures, invalid credentials, ineligible candidates, interrupted streams, persistence failures.
- **Client workflow:** verify the real client path whenever a claim depends on IDE/CLI/client compatibility.

Exercise failure cases with isolated fixtures or controlled test doubles — never deliberately break production providers to manufacture training labels.


## What makes this an ML systems project?

SabiRoute is built so the machine-learning component has a real systems problem to solve. The eventual dataset observes request shape (type, prompt/context size, required capabilities), execution (provider, deployment, latency, TTFT, tokens, cost when calculable), and outcome (success, failure type, retries):

```text
        ROUTING DATA
             │
             ▼
      Feature Engineering
             │
             ▼
       Model Scoring
             │
             ▼
  ML Router Training → Offline Evaluation
             │
             ▼
   Shadow Deployment → Controlled Online Routing
```

That progression — and the honesty about selection bias, missing outcomes, and provenance along the way — is what makes this a genuine ML systems project rather than an API wrapper. The benchmarking objective follows the same spirit: not *"Model X is always best,"* but **"which eligible deployment is best for this request, under these constraints?"** ML-assisted routing must beat the unchanged deterministic baseline on evidence before it earns a place in the request path.


## Benchmark and comparison

SabiRoute's benchmark harness runs deterministic synthetic packs and records measured
observations (`docs/benchmarking.md`). Its current comparison is degenerate — groq is both
first-healthy and highest-scoring — so no ranking is claimed. The comparison against
OmniRoute states method and limits and makes **no** performance claim:
[docs/comparison-omniroute.md](docs/comparison-omniroute.md).

## Known limitations

- **Aggregate dataset integrity is invalid:** one historical feature/outcome count mismatch and one outcome without a feature snapshot remain, deliberately unrepaired.
- **Training is blocked:** no outcome variation (all attempts successful), incomplete temporal provenance, and no usable chronological split.
- **Capability evidence is narrow:** only `sabiroute-gemini`, `sabiroute-groq`, and `sabiroute-openrouter` have runtime evidence; most deployments' capability metadata is `unknown`.
- **Phase 12 evidence is synthetic:** warm live-routing performance under real provider telemetry is not yet established.
- **Scoring telemetry is process-local:** reliability and latency signals reset on restart; the request path does not read history from the database.
- **Token estimation is text-only:** multimodal token estimation stays null; cost appears only when calculable from configured pricing.
- **Lightweight migrations, managed-PostgreSQL validation outstanding:** schema evolves through an ordered additive revision ledger (`sabiroute_schema_versions`, currently `0001-usage-source`, `0002-sabichat-backend`) — no Alembic, no destructive changes — validated against disposable local PostgreSQL 16 (fresh init, upgrade, idempotent re-run, backup/restore), but never against live or managed PostgreSQL.
- **SabiChat is interim-grade:** one memory-held service key (re-minted on restart), rate limits shared through Redis when configured and per-process otherwise, fixed history/response caps, in-memory session token (reload signs out); per-user gateway keys and quotas are explicit future work. The browser UI is minimal and has no automated browser test suite — interactive behavior was exercised in a real browser session during development (see `docs/architecture-decision-record.md`), with the repeatable path documented as the optional Playwright smoke procedure referenced by `tests/test_sabichat_web.py`.
- **Deployment foundation, not production:** the container, CI, and Compose service exist and are smoke-tested without providers; local disposable-PostgreSQL migration and backup/restore are verified, but there has been no managed-database test and no staging deployment — Phase 20 review still gates any public exposure.
- **No separate fallback engine exists:** there is no `FallbackEngine` or `routing/fallback.py` in the tree (verified by search) — the retry/fallback loop lives in `src/sabiroute/api/completions.py` and routes every attempt through `Router.choose_deployment`.
- **Active health checking was removed:** `providers/healthcheck.py` (`ProviderHealthChecker`) was deleted after verification that nothing referenced it (see `docs/routing.md`). Runtime health is the passive success/failure and cooldown registry in `routing/health.py`.
- **Phase 13 live evidence is documentary and success-only:** the isolated run in [docs/phase13-data-foundation.md](docs/phase13-data-foundation.md) is the stored dataset evidence; it did not exercise provider failure, fallback, budget exhaustion, or rate-limit rejection against real services. The gateway does now have live failure evidence from 2026-11-23 (Phase 05 fallback, Phase 06 cooldown), but those runs are not Phase 13 dataset evidence.
- Some root files (`Makefile`, `CHANGELOG.md`) are placeholders awaiting their phases; `Dockerfile` is implemented (Sprint 5).


## Code of Conduct

SabiRoute welcomes respectful, constructive participation. Everyone taking part in project spaces is expected to follow the project's [Code of Conduct](CODE_OF_CONDUCT.md). To report harmful behavior, contact the maintainer privately through the [project owner’s GitHub profile](https://github.com/yourfavCHEFP); do not post personal or sensitive details in a public issue.


## Contributing

Read the project’s [contribution guidelines](CONTRIBUTING.md) before proposing a change. They explain the development setup, review expectations, and the evidence required for routing or security changes.

SabiRoute is currently a solo engineering project in active development. Ideas, issues, architecture discussions, and reproducible bug reports are welcome. As the gateway and intelligence layers mature, the project can grow toward broader community contributions.

The authoritative development branch is `feat/sabiroute-routing-foundation`. The earlier `setup/claude-code-action` branch and its pull request were deleted; do not resurrect or target it.

Engineering work progresses phase by phase:

1. inspect the current implementation and dependencies;
2. implement one coherent phase scope;
3. add or update tests and run the relevant suites;
4. verify integration or live behavior where required;
5. review the exact diff and protect unrelated work;
6. commit only when that phase's acceptance criteria are met — never stage everything indiscriminately or merge unrelated phases into one commit.

Do not commit secrets or local artifacts, mark a phase complete because it compiles, or push without explicit authorization.


## Security

SabiRoute is alpha software. Review the [Security Policy](SECURITY.md) for supported reporting channels and safe disclosure guidance. Do not report vulnerabilities in a public issue.


## Free Pool

Free Pool is the catalogue-and-quotas workstream that discovers free provider capacity and
records it as evidence, without changing routing behaviour. It is a read-only research
workstream; shared hosted inference stays gated behind Phase 20.

Runtime enforcement is implemented behind a disabled-by-default flag; catalogue, quotas and
shared inference are still ahead.

Full design, enforcement status and roadmap fit: [docs/free-pool.md](docs/free-pool.md).

## Long-term direction

The longer-term product may grow toward local-first developer tooling, IDE and coding-agent integrations, automatic client configuration (for example, a future `sabiroute setup --all`), private remote access, team governance, usage analytics, centralized budgets, and a cloud control plane. A self-contained Go core remains a possible future direction, not a current plan of record.

These are roadmap objectives, not claims about the current release. The order matters: a reliable routing foundation first, trustworthy telemetry second, defensible ML only after the data earns it.


## License

SabiRoute is released under the [MIT License](./LICENSE).

Use it, fork it, improve it, route through it.


## Author

**Olumide "CHEF_P" Oladosu** maintains SabiRoute.

SabiRoute is a practical systems project at the intersection of machine learning, AI infrastructure, model routing, reliability, and developer tooling.

- [GitHub — @yourfavCHEFP](https://github.com/yourfavCHEFP)
- [SabiRoute repository](https://github.com/yourfavCHEFP/SabiRoute)

Social profiles live on the GitHub profile, not in the README.


---

*Built because developers shouldn't have to manually babysit every AI provider.*

**One endpoint. Multiple providers. Smarter, evidence-based routing.**

*Built incrementally. Measured carefully. Improved with evidence.*
