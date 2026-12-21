# SabiRoute — LiteLLM Build Handbook (Markdown Source of Truth)

Converted from `SabiRoute_LiteLLM_Build_Handbook_UPDATED_2026-10-26.pages`. Markdown is the SOT.
Cross-reference: `SabiRoute_Real-Time_Master_Guide.md` (runtime/ops SOT).

> **Reading rule:** Code wins over docs. Mark unverifiable items "UNVERIFIED" with a one-line reason. Never upgrade a status without live evidence.

---

# Section 1 — What is SabiRoute

## 1.1 Summary
SabiRoute is an open-source, self-hosted, local-first AI gateway giving applications one OpenAI-compatible endpoint across multiple model providers. It sits between clients (Chatbox, IDEs, Python apps, CLI tools, ML projects, coding agents) and providers, deciding centrally how each request is routed. SabiRoute owns the decision layer: routing policy, classification, capability/health eligibility, deterministic candidate selection and fallback, auth, budgets, rate limits, telemetry, and (gated) future ML-assisted selection. LiteLLM is the current execution engine. "Sabi" = Nigerian Pidgin for "to know".

## 1.2 Problem solved
Without a gateway, every client must be configured separately per provider: keys, base URLs, model names, retry/fallback, cost tracking. Switching providers means reconfiguring every client. SabiRoute collapses this to one endpoint (`/v1/chat/completions`) and one key per client; the gateway handles provider diversity, health, fallback, observability centrally.

## 1.3 Request flow (10 steps)
1. Ingress — client POSTs `/v1/chat/completions` with SabiRoute client key.
2. Auth/Policy — validate key, apply policy, budgets, rate limits.
3. Classification — classify workload (coding, reasoning, research, chat).
4. Capability filter — drop deployments lacking required capabilities.
5. Health filter — drop unhealthy/cooling-down deployments.
6. Routing decision — deterministic score `0.7*success_rate + 0.3*latency_normalized`.
7. Fallback chain — named combos (`config/combos/`) provide ordered fallback.
8. Execution — LiteLLM calls provider.
9. Normalization — response normalized to OpenAI shape; usage/cost recorded.
10. Telemetry — request ID, provider, deployment, latency, outcome, usage persisted (PostgreSQL + Redis).

## 1.4 What SabiRoute is NOT
- Not a LiteLLM fork. LiteLLM is the execution engine; swappable.
- Not a model provider. Hosts no models.
- Not an ML router (yet). Phase 13 gated. Deterministic first.
- Not a thin wrapper. Differentiator: disciplined policy, eligibility, governance, evidence-gated intelligence.

## 1.5 Product identity
- **SabiRoute decides. LiteLLM executes.** (core invariant)
- Deterministic before ML. Telemetry first, always.
- Health is a hard constraint. ML never routes to unhealthy deployment.
- One platform, three experiences: Gateway, Free Pool, Web Platform — sharing one routing/policy foundation.

---

# Section 2 — Tech Stack (verified from code)

| Layer | Technology | Version | Role | Why |
|---|---|---|---|---|
| Language | Python | 3.11–3.13 (`requires-python = ">=3.11,<3.14"`) | All server code | Ecosystem, LiteLLM compat, async |
| Framework | FastAPI + Uvicorn | `fastapi>=0.115.0`, `uvicorn[standard]>=0.34.0` | HTTP API, OpenAI-compatible, admin | Async, OpenAPI docs, performance |
| Validation | Pydantic v2 + pydantic-settings | `pydantic>=2.10.0`, `pydantic-settings>=2.7.0` | Schemas, typed config | Type safety at boundaries |
| Execution engine | LiteLLM (proxy extras) | `litellm[proxy,extra_proxy]>=1.110.2` | Provider calls, streaming, retries | Common interface across 100+ providers |
| Database | PostgreSQL | `psycopg[binary]>=3.2.0`, `sqlalchemy>=2.0.0` | Durable state: keys, spend, telemetry | ACID, JSON, ecosystem |
| Cache/limits | Redis | `redis>=5.2.0` | Rate limits, scoring signals, caching | Fast, TTL, atomic ops |
| Config | PyYAML | `pyyaml>=6.0.2` | Model registry, routes, policies | Human-readable, diffable |
| HTTP client | httpx | `httpx>=0.28.0` | Outbound calls | Async, HTTP/2 |
| Logging | structlog | `structlog>=25.1.0` | Structured logs | Machine-parseable, context binding |
| Frontend | Vanilla JS/CSS/HTML | no build step | Admin dashboard, console in `web/` | Zero build, fast iteration |
| Container | Docker Compose | docker-compose.yml | litellm + postgres + redis | Reproducible local/prod |
| Tests | pytest + pytest-asyncio + pytest-cov | `pytest>=8.3.0` | Unit/integration/routing | Standard, async |
| Lint/types | ruff + mypy | `ruff>=0.9.0`, `mypy>=1.14.0` | Static checks | Fast, strict |
| Package mgr | uv | uv.lock | Dependency management | Fast, lockfile discipline |
| Env | python-dotenv | `python-dotenv>=1.0.1` | .env loading | Standard |
| Optional | OpenTelemetry SDK | `opentelemetry-*` (otel extra) | OTel export (Phase 28) | Optional, gateway runs without it |

FastAPI confirmed: `src/sabiroute/main.py` imports `from fastapi import FastAPI`; `pyproject.toml` lists `fastapi>=0.115.0`. Entry points: `sabiroute = "sabiroute.main:main"`, `sabicrew = "sabiroute.harness.plugin:sabicrew_main"`.

Other languages: JavaScript (vanilla, no transpile) in `web/`; YAML configs; SQL migrations; shell scripts (`scripts/*.sh`, `install.sh`); Makefile (0 bytes); MJS probes (`scripts/phase15_*.mjs`).

---

# Section 3 — Architecture

## 3.1 Responsibility boundary
| SabiRoute owns | LiteLLM owns |
|---|---|
| Auth, policy, classification, capability filtering, provider/deployment eligibility, health filtering, routing decisions, deterministic fallback, governance, budgets, rate limits, observability, routing telemetry, future scoring | Provider execution, adapters, OpenAI-compatible execution, provider API communication, execution-level retries, streaming mechanics |

Do not duplicate LiteLLM internally without strong architectural reason. LiteLLM is the current execution engine; SabiRoute is the product.

## 3.2 Full request flow
Client → SabiRoute API → Auth/Policy → Classification → Capability Filter → Health Filter → Routing Engine → Fallback → LiteLLM → Provider → Normalization → Telemetry

## 3.3 Design decisions and tradeoffs
- **Passive health only** (ADR 2026-10-11): no active checker. Synchronous checker would block async path, bypass LiteLLMClient/telemetry/budgets, spend real provider budget per probe, need scheduler/persistence/registry bridge that don't exist. `tests/test_health.py:88-89` pins absence.
- **Deterministic before ML**: telemetry first. ML routing requires data. No ML merely because project is AI.
- **Fallback first-class, deterministic, explainable**: retry only retryable failures. Failing deployments get cooldown; cooldown recovery tested.
- **Model diversity ≠ provider diversity**: model unavailable ≠ route unavailable.
- **Health is hard constraint**: ML never routes to unhealthy deployment. Order: capability → health → policy → score → ML.
- **Routing decisions explainable**: if ML fails, deterministic routing still works.

## 3.4 Diagrams (text)
```
┌──────┐   ┌──────────────┐   ┌──────────┐   ┌──────────┐
│Client│→ │SabiRoute API │→ │Auth/Policy│→ │Classify  │
└──────┘   └──────────────┘   └──────────┘   └──────────┘
                                                  ↓
┌──────────┐   ┌──────────┐   ┌──────────┐   ┌──────────┐
│Telemetry │← │Normalize │← │ LiteLLM  │← │ Fallback │
└──────────┘   └──────────┘   └──────────┘   └──────────┘
                                                  ↑
                          ┌──────────┐   ┌──────────┐
                          │ Health   │← │Capability│
                          └──────────┘   └──────────┘
```

---

# Section 4 — Goals and direction

- Self-host + managed Cloud (two-product strategy, D-01 amendment 2026-12-05).
- Alpha status (package 0.1.0). Deterministic routing foundation implemented and progressively verified; ML-assisted routing gated.
- Phase progress: 00–20 foundation; 21–63 built; 64–77 SCIE (64-70, 76-77 completed; 71-75 planned).
- Three experiences: Gateway, Free Pool, Web Platform sharing one routing/policy foundation.

---

# Section 5 — Full phase coverage (00–77)

Status vocabulary: Complete (implemented+tested+live-verified), Implemented (code+tests, verification incomplete), In progress, Blocked, Planned. Source: README.md phase tables + docs/planning/PHASE_MAP.md + artifacts/.

## Phase 00 — Architecture and environment
- **Name/focus:** Typed configuration, validation, app factory.
- **Status:** Complete. Evidence: full suite green (866 passed/10 skipped baseline; 875/1 with disposable services).
- **What was built:** `src/sabiroute/config/loader.py`, `models.py`, `validation.py`, `remote_access.py`; `src/sabiroute/main.py` FastAPI app factory; `src/sabiroute/readiness/gate.py`.
- **How it works:** Config loaded from YAML + .env, validated by Pydantic models before app start; app factory wires routers, middleware, lifespan.
- **Config keys:** `SABIROUTE_BIND_HOST`, validation thresholds in `config/policies/*.yaml`.
- **Tradeoffs:** strict validation over loose config; fail-fast on bad config.
- **Evidence for Complete:** suite green on CI (Phase 19).
- **Gaps:** None recorded.
- **Dependencies:** none (foundation).

## Phase 01 — Basic LiteLLM gateway
- **Name/focus:** Non-streaming + streaming requests through the gateway.
- **Status:** Complete. Evidence: non-streaming and streaming documented on live path.
- **What was built:** `src/sabiroute/api/completions.py`, `src/sabiroute/providers/litellm_client.py`, `src/sabiroute/protocols/streaming.py`.
- **How it works:** Client POST `/v1/chat/completions` → auth → LiteLLM execution → OpenAI-shaped response; SSE streaming supported.
- **Config keys:** model aliases in `config/config.yaml`.
- **Tradeoffs:** OpenAI-compatible surface over custom API.
- **Evidence for Complete:** live path documented.
- **Gaps:** fallback covered by tests only (live-verified later in Phase 05).
- **Dependencies:** Phase 00.

## Phase 02 — Provider expansion
- **Name/focus:** Verify provider aliases end-to-end.
- **Status:** In progress. Evidence: 6 of 14 aliases returned real non-empty completion on 2026-11-23 (`scripts/probe_provider_aliases.py`); others account-state/provider-state blocked (6 on money).
- **What was built:** `config/models/*.yaml` (18 provider files), `src/sabiroute/providers/registry.py`, `adapter_loader.py`, `adapter_manifest.py`, `adapter_pack.py`, `adapter_ecosystem.py`, `conformance.py`, `conformance_runner.py`.
- **How it works:** Each provider has a YAML model file; registry loads deployments; probe script exercises each alias.
- **Config keys:** per-provider base URLs, API key env vars.
- **Tradeoffs:** measured verification over documentation claims.
- **Evidence for Complete:** all 14 aliases returning non-empty completions.
- **Gaps:** 8 aliases blocked; breadth blocks Phase 11.
- **Dependencies:** Phase 01.

## Phase 03 — Model registry
- **Name/focus:** Runtime catalog of models/deployments.
- **Status:** Complete. `config/config.yaml` is the runtime catalog.
- **What was built:** `config/config.yaml`, `src/sabiroute/config/loader.py`, `models.py`.
- **How it works:** YAML catalog parsed into typed deployment objects at startup; validated.
- **Config keys:** models, deployments, aliases, capabilities, pricing.
- **Gaps:** None.
- **Dependencies:** Phase 00.

## Phase 04 — Virtual models / policies
- **Name/focus:** Route policies (virtual models).
- **Status:** Complete. Six route policies loaded and validated at startup; `research` exercised on live path.
- **What was built:** `config/routes/*.yaml` (cheap, coding, fast, reasoning, research, ultimate), `src/sabiroute/routing/policies.py`, `src/sabiroute/routing/combos.py`.
- **How it works:** Virtual model names map to policy-driven candidate sets; resolved at request time.
- **Config keys:** route policy definitions.
- **Gaps:** None.
- **Dependencies:** Phase 03.

## Phase 05 — Fallback engine
- **Name/focus:** Retry/fallback loop.
- **Status:** Complete. Real OpenAI 429 drove deterministic fallback to NVIDIA NIM in 2.48s (2026-11-23).
- **What was built:** fallback logic in `src/sabiroute/api/completions.py` (no `routing/fallback.py` — absence is by design); `config/combos/*.yaml` (reliable.yaml).
- **How it works:** On retryable failure, iterate fallback chain (named combos) until success or exhaustion.
- **Config keys:** combos in `config/combos/`.
- **Tradeoffs:** fallback in API layer over separate module (simplicity).
- **Gaps:** streaming fallback fails closed (recorded gap, Phase 41).
- **Dependencies:** Phase 01.

## Phase 06 — Health monitoring
- **Name/focus:** Passive cooldown as deliberate design.
- **Status:** Complete. Cooldown trips at 3 failures; deployment stops being attempted while traffic flows to secondary; expired deadline re-admits it (2026-11-23).
- **What was built:** `src/sabiroute/routing/health.py`.
- **How it works:** Passive `HealthRegistry` tracks failures; after threshold, cooldown window; recovery tested.
- **Config keys:** cooldown thresholds in `config/policies/health.yaml`.
- **Tradeoffs:** passive over active checker (ADR 2026-10-11). Active checker rejected: blocks async, bypasses telemetry/budgets, spends provider budget, needs scheduler/persistence/bridge.
- **Evidence for Complete:** live verification 2026-11-23.
- **Gaps:** None (by design). Active checker explicitly rejected; `tests/test_health.py:88-89` pins absence.
- **Dependencies:** Phase 05.

## Phase 07 — Observability
- **Name/focus:** Live telemetry.
- **Status:** Complete. Three real completions through real ASGI app to three real providers produced metrics, per-deployment latency, usage read back from `/admin/metrics`, `/admin/latency`, `/admin/usage`, `/admin/errors`.
- **What was built:** `src/sabiroute/monitoring/` (metrics, latency, usage, errors, request_log, signals_store, otel, webhooks, usage_series, decision_replay, export_guard, export_schema, savings_ledger); `src/sabiroute/api/admin.py`.
- **How it works:** In-memory trackers record per-request outcome/latency/usage; admin endpoints expose aggregates.
- **Config keys:** `SABIROUTE_OTEL_ENABLED` (optional OTel export).
- **Gaps:** live failure categorisation never triggered (all 200s); trackers in-memory (no restart persistence).
- **Dependencies:** Phase 01.

## Phase 08 — PostgreSQL
- **Name/focus:** Durable state.
- **Status:** Complete. `PostgresApiKeyStore` exercised by documented live run; real PG tenant-isolation control passed (T1).
- **What was built:** `src/sabiroute/security/store.py`, `store_executor.py`, migrations (0001-0006), `src/sabiroute/migrate.py`.
- **How it works:** SQLAlchemy + psycopg; API keys, spend, telemetry persisted; migrations versioned.
- **Config keys:** `DATABASE_URL`, `SABIROUTE_TEST_PG_URL`.
- **Gaps:** None recorded.
- **Dependencies:** Phase 00.

## Phase 09 — Authentication & API keys
- **Name/focus:** Client/admin boundary.
- **Status:** Complete. Key issued and revoked during live run.
- **What was built:** `src/sabiroute/security/auth.py`, `keys.py`, `audit.py`, `key_audit.py`; `src/sabiroute/api/admin.py`.
- **How it works:** Client keys for `/v1/*`; admin keys for `/admin/*`; digest-only storage; revocation supported.
- **Config keys:** `SABIROUTE_ADMIN_KEY`.
- **Gaps:** None recorded.
- **Dependencies:** Phase 08.

## Phase 10 — Budgets & rate limits
- **Name/focus:** Admission and rejection.
- **Status:** Complete. Admission/rejection covered by unit + API tests; integration tests against real PG + disposable Redis assert `Retry-After` on rate-limit denials and its absence on budget denials (875 passed/1 skipped).
- **What was built:** `src/sabiroute/security/budgets.py`, `rate_limit.py`; `src/sabiroute/quotas.py`, `credits.py`, `margins.py`.
- **How it works:** Budget caps and rate-limit windows enforced before routing; 429 + Retry-After on rate limit; 429 without Retry-After on budget.
- **Config keys:** `config/policies/limits.yaml`, `config/policies/cost.yaml`.
- **Gaps:** not a manual production run across a real billing period.
- **Dependencies:** Phase 08, 09.

## Phase 11 — Capability-aware deterministic routing
- **Name/focus:** Capability evidence.
- **Status:** Implemented. Routing + tests in place; `chat` evidenced for 6 deployments; every other capability UNVERIFIED; breadth blocked on Phase 02.
- **What was built:** `src/sabiroute/capabilities.py`, `src/sabiroute/routing/router.py`, `src/sabiroute/api/capability...` (capabilities endpoint), `docs/capabilities.md`.
- **How it works:** Deployments declare capabilities; router filters by required capability; unknown never satisfies a requirement.
- **Config keys:** capability declarations in `config/models/*.yaml`.
- **Gaps:** streaming/json/tool_use/long_context/vision measured only for 6 aliases (2026-12-03); 8 aliases unknown.
- **Dependencies:** Phase 02.

## Phase 12 — Measured deterministic scoring
- **Name/focus:** deterministic-v1 scoring with persistence.
- **Status:** Complete. `deterministic-v1` arithmetic demonstrated on measured signals; signals persist to Redis with TTL `max_signal_age_seconds`, hydrate on startup, degrade to in-memory if store fails. Live-verified 2026-11-23 (6 signal keys, fresh process hydrated).
- **What was built:** `src/sabiroute/routing/scoring.py`, `src/sabiroute/monitoring/signals_store.py`.
- **How it works:** Success rate + latency normalized; weights 0.7/0.3; `minimum_samples` gate; Redis-backed with TTL.
- **Config keys:** `max_signal_age_seconds`, `minimum_samples`, weights (unchanged).
- **Gaps:** None recorded.
- **Dependencies:** Phase 07, 10.

## Phase 13 — ML-assisted routing (GATED)
- **Name/focus:** ML router.
- **Status:** In progress. 13.1 committed; 13.3 BLOCKED (`ML NOT DONE`); `training_authorized` false.
- **What was built:** `src/sabiroute/intelligence/dataset.py` (Phase 13.1 feature-snapshot + read-only audit); placeholders `classifier.py`, `scorer.py`, `selector.py`, `intelligent.py` raise `NotImplementedError`.
- **How it works:** Dataset integrity gates; no training, no invented labels/timestamps/propensities, no bypass of chronological split.
- **Config keys:** none active.
- **Tradeoffs:** deterministic before ML; gated on data.
- **Evidence for Complete:** fresh read-only audit + human approval; `training_authorized` true.
- **Gaps:** training blocked; aggregate integrity failed on first audit; fresh re-audit found no dataset.
- **Dependencies:** Phase 12 (data).

## Phase 14 — Benchmarking
- **Name/focus:** Reproducible benchmarking.
- **Status:** Implemented. `scripts/benchmark.py` seeded, byte-identical repeats, SYNTHETIC by default, zero spend. 30 real observations (5 per working alias). Comparison degenerate: groq is both first-healthy and highest-scoring.
- **What was built:** `scripts/benchmark.py` (supersedes `scripts/benchmark_routing.py`), `docs/benchmarking.md`.
- **How it works:** Seeded harness compares strategies (priority, measured, latency, cost) over measured observations.
- **Config keys:** strategy selection.
- **Gaps:** non-degenerate comparison needs openai/gemini reachable.
- **Dependencies:** Phase 02, 11.

## Phase 15 — Admin dashboard
- **Name/focus:** Read-only admin UI.
- **Status:** Complete. Browser-verified 2026-11-23 in real Chrome: unauthenticated → key prompt; correct admin key populates all 5 panels; wrong key → "rejected (401)" zero rows. Admin auth unchanged (client keys refused; 503 when secret unconfigured). 53 tests.
- **What was built:** `src/sabiroute/api/dashboard.py`, `web/dashboard/*` (index.html, dashboard.js, dashboard.css, styles.css, landing.*), console v2 (2026-11-28) merges health+latency into routing table with two tbodies; flat ribbon + display-size verdict; dark-only orbit field.
- **How it works:** Static HTML/JS served; JS calls admin endpoints with admin key; panels render health/metrics/latency/errors/usage.
- **Config keys:** `SABIROUTE_ADMIN_KEY`.
- **Evidence for Complete:** browser verification + a11y tree 14/14 (owner-accepted substitute for human screen-reader pass); re-verified live 2026-12-19 (19/19 checks).
- **Gaps:** visual judgement is owner's.
- **Dependencies:** Phase 07, 09.

## Phase 16 — Private remote access / Tailscale
- **Name/focus:** Loopback-only bind + tailnet.
- **Status:** Implemented. Loopback-only bind enforced in `config/remote_access.py` and wired into `sabiroute` CLI entry point; runbook `docs/remote-access.md`; read-only posture check `scripts/phase16_remote_access_check.py`. Node attached 2026-12-04 (5/5); re-check 2026-12-19 returned 3/5 (tailscale backend Stopped).
- **What was built:** `src/sabiroute/config/remote_access.py`, `src/sabiroute/setup_cli.py` (bind gate).
- **How it works:** CLI refuses non-loopback bind unless `non_loopback_allowed`; tailscale serve fronts 127.0.0.1:8000.
- **Config keys:** `SABIROUTE_BIND_HOST`, tailnet ACLs.
- **Gaps:** tailnet attach UNVERIFIED (not reproducible today).
- **Dependencies:** Phase 00.

## Phase 17 — Security hardening
- **Name/focus:** Findings remediation.
- **Status:** In progress. F-07 redaction (hf_, AIza, JWT), F-08 `/health/ready` bare verdict, F-09 readiness cached 5s, F-13 CSP/X-Content-Type-Options/HSTS, F-10 trusted-proxy IP, F-11 SabiChat service-key revocation on shutdown, F-12 bounded store thread pool. 24 tests.
- **What was built:** `src/sabiroute/security/redaction.py`, `src/sabiroute/api/health.py`, `src/sabiroute/api/client_ip.py`, `src/sabiroute/api/shutdown.py`, `src/sabiroute/security/store_executor.py`, `src/sabiroute/security/tool_firewall*.py`, `src/sabiroute/security/oidc.py`.
- **How it works:** Redaction masks secrets before persisting provider errors; readiness returns bare verdict; CSP/HSTS headers on app/UI/assets; trusted-proxy IP resolution disables Uvicorn implicit proxy rewriting.
- **Config keys:** trusted proxies list.
- **Gaps:** F-01 credential rotation open; F-02-06 (.github, protected) open; external pen test pending.
- **Dependencies:** Phase 09, 15.

## Phase 18 — Testing & regression
- **Name/focus:** Regression coverage.
- **Status:** Complete. 101 new regression tests covering `Router.route()`, `HealthRegistry.scoring_observation`, `DeploymentHealth.is_available()`, 14 `api/completions.py` helpers. Suite 967/10 (historical); 1642/1 with PG+Redis (2026-12-03); 4813/2/18 (2026-12-19). 5693 statements at 99% coverage (2026-12-03).
- **What was built:** `tests/test_*` (372 test files), ruff/mypy clean.
- **How it works:** pytest-asyncio auto mode; integration tests gated on `SABIROUTE_TEST_PG_URL`/`SABIROUTE_TEST_REDIS_URL`.
- **Gaps:** None recorded.
- **Dependencies:** all phases.

## Phase 19 — CI/CD
- **Name/focus:** Hosted Actions.
- **Status:** Complete. Hosted Actions green on main at 117082f (run 45214417046, 2026-11-23): all 5 steps (test suite with Redis service container, ruff, mypy, frontend syntax, container build).
- **What was built:** `.github/workflows/*`, `Dockerfile`.
- **How it works:** GitHub Actions runs suite + lint + container build on push/PR.
- **Gaps:** None.
- **Dependencies:** Phase 18.

## Phase 20 — Production architecture
- **Name/focus:** Local Compose stack proven E2E.
- **Status:** Complete. Five services, fresh migrations 0001-0006, ready health, one 200 completion through Groq recorded in usage ledger, then teardown (2026-12-03). Public exposure gated behind owner review.
- **What was built:** `docker-compose.yml` (litellm, sabiroute, sabiroute-migrate, postgres, redis), `Dockerfile`.
- **How it works:** Compose orchestrates all services; migrate service runs migrations; sabiroute serves API.
- **Config keys:** `${SABIROUTE_IMAGE}`, service env.
- **Gaps:** public exposure gated.
- **Dependencies:** Phase 08, 09, 19.



## Phase 21 — Supply-chain and CI hygiene
- **Name/focus:** Hardening; supply-chain and CI hygiene.
- **Status:** Complete (2026-12-05). Evidence: merged #62; report reports/SLICE0-2026-12-05.md.
- **What was built:** Workflow pinning to commit SHAs, credential reference deletion, dependency hygiene. Files: .github/workflows/*.yml, pyproject.toml, uv.lock.
- **How it works:** All GitHub Actions pinned to commit SHAs (not tags); credentials removed from repo; dependency lockfile verified.
- **Config keys:** None new.
- **Tradeoffs:** Security over convenience; reproducible builds over latest versions.
- **Evidence for Complete:** CI green on main (Phase 19).
- **Gaps:** None recorded.
- **Dependencies:** Phase 17, 19.

## Phase 22 — Protocol discovery (read-only spike)
- **Name/focus:** Read-only discovery of agent protocol compatibility.
- **Status:** Complete (2026-12-05). Evidence: merged #62; report reports/D1-PROTOCOL-DISCOVERY-2026-12-05.md.
- **What was built:** Discovery report documenting which protocols (OpenAI Chat Completions, Anthropic Messages, OpenAI Responses) are needed and how they map to SabiRoute. No code changes (read-only spike).
- **How it works:** Spike inspected existing code and identified protocol gaps; findings fed Phase 26 implementation.
- **Config keys:** None.
- **Tradeoffs:** Discovery before implementation to avoid wasted work.
- **Evidence for Complete:** Report published; findings incorporated into Phase 26.
- **Gaps:** None (spike complete).
- **Dependencies:** Phase 01.


## Phase 23 — Capability evidence + explainable route-decision record
- **Name/focus:** Capability evidence and explainable route-decision record.
- **Status:** Implemented. Merged #55, #62; report reports/FS-002-2026-12-05.md.
- **What was built:** src/sabiroute/decisions.py (decision recording), src/sabiroute/api/decisions_admin.py, src/sabiroute/evidence.py, src/sabiroute/monitoring/decision_replay.py. Capability evidence matrix in docs/capabilities.md.
- **How it works:** Each request records a decision record with candidates, exclusions (with reason codes), score components, selected deployment, attempts, outcome. Reason codes: capability_missing, health_cooldown, budget_exhausted, rate_limited, policy_denied, client_override, higher_cost, slower_p95, deprecated.
- **Config keys:** decisions.store, decisions.retention_days, decisions.capture_prompt, decisions.max_page.
- **Tradeoffs:** metadata-only by default (no raw prompt) for privacy.
- **Evidence for Complete:** live multi-provider request showing accurate timeline; replay reproducing decision.
- **Gaps:** Live verification not recorded; prompt capture off by default.
- **Dependencies:** Phase 02, 07, 11, 12, 14, 15.

## Phase 24 — Cost provenance and budget reconciliation
- **Name/focus:** Cost provenance and budget reconciliation.
- **Status:** Implemented. Merged #62; report reports/PHASE24-2026-12-05.md.
- **What was built:** src/sabiroute/cost.py, src/sabiroute/credits.py, src/sabiroute/margins.py, src/sabiroute/quotas.py, src/sabiroute/api/cost_admin.py.
- **How it works:** Every request records cost with provenance (provider, model, tokens, price); budgets reconciled against actual spend; margin calculations for reseller scenarios.
- **Config keys:** config/policies/cost.yaml.
- **Tradeoffs:** At-cost pass-through over markup.
- **Evidence for Complete:** live cost reconciliation verified.
- **Gaps:** Live verification not recorded.
- **Dependencies:** Phase 07, 10, 14, 18.

## Phase 25 — Failure drills and circuit-breaker state
- **Name/focus:** Failure drills and circuit-breaker state.
- **Status:** Implemented. Merged #62; report reports/PHASE25-2026-12-05.md.
- **What was built:** src/sabiroute/routing/hedging.py, src/sabiroute/routing/hedge_race.py, src/sabiroute/routing/hedge_metering.py, src/sabiroute/monitoring/decision_replay.py.
- **How it works:** Circuit-breaker state tracked per deployment; failure drills simulate provider outages to validate fallback behavior.
- **Config keys:** circuit-breaker thresholds in config/policies/health.yaml.
- **Tradeoffs:** Synthetic drills over waiting for real failures.
- **Evidence for Complete:** drill run with injected failures.
- **Gaps:** Live verification not recorded.
- **Dependencies:** Phase 05-07, 14, 18.

## Phase 26 — Agent-protocol compatibility
- **Name/focus:** /v1/models, Anthropic Messages, OpenAI Responses, streaming tool calls.
- **Status:** Implemented. Merged #58, #62; report reports/PHASE26-2026-12-05.md.
- **What was built:** src/sabiroute/protocols/anthropic_messages.py, openai_responses.py, responses_stream.py, responses_projection.py, responses_translator.py, responses_tool_calls.py, streaming.py, translator.py, projection.py; src/sabiroute/api/models.py (/v1/models); src/sabiroute/agent_protocols/a2a.py, acp.py.
- **How it works:** Protocol adapters translate between SabiRoute internal format and Anthropic/OpenAI Responses shapes; streaming tool calls supported.
- **Config keys:** None new.
- **Tradeoffs:** Protocol parity over custom API.
- **Evidence for Complete:** live probe per protocol.
- **Gaps:** Compatibility matrix not user-visible (Phase 79).
- **Dependencies:** Phase 01, 09, 10, 11, 14, 18.

## Phase 27 — Config-as-code policies and setup CLI
- **Name/focus:** Config-as-code policies and setup CLI.
- **Status:** Implemented. Merged #61, #62; report reports/PHASE27-2026-12-05.md.
- **What was built:** src/sabiroute/setup_cli.py, src/sabiroute/config/loader.py, src/sabiroute/config/validation.py, src/sabiroute/commands.py; config/policies/*.yaml.
- **How it works:** Policies defined as YAML; setup CLI writes client configs; validation at startup.
- **Config keys:** config/policies/*.yaml (cost, fallback, health, limits).
- **Tradeoffs:** YAML over database-stored config (diffable, version-controllable).
- **Evidence for Complete:** setup CLI golden tests.
- **Gaps:** None recorded.
- **Dependencies:** Phase 03-04, 15, 18-19.

## Phase 28 — Prompt-cache passthrough + OpenTelemetry export
- **Name/focus:** Prompt-cache passthrough and OpenTelemetry export.
- **Status:** Implemented. Merged #59, #60.
- **What was built:** src/sabiroute/monitoring/otel.py, src/sabiroute/monitoring/webhooks.py, prompt-cache passthrough in request_transform/.
- **How it works:** Provider prompt-cache hints passed through; OTel spans exported when enabled.
- **Config keys:** SABIROUTE_OTEL_ENABLED, prompt-cache settings.
- **Tradeoffs:** Passthrough over SabiRoute-managed cache (provider-specific).
- **Evidence for Complete:** OTel export verified.
- **Gaps:** None recorded.
- **Dependencies:** Phase 01, 07, 15.

## Phase 29 — Harness discovery (read-only spike)
- **Name/focus:** Read-only spike on harness landscape.
- **Status:** Complete (2026-12-05). Merged #62; report reports/R-0-HARNESS-DISCOVERY-2026-12-05.md.
- **What was built:** Discovery report; no code changes.
- **How it works:** Spike inspected harness ecosystem (Claude Code, Codex, OpenCode) to inform SabiCrew manifest design.
- **Config keys:** None.
- **Tradeoffs:** Discovery before building.
- **Evidence for Complete:** Report published.
- **Gaps:** None.
- **Dependencies:** Phase 21, 22.

## Phase 30 — SabiCrew: harness manifest v1
- **Name/focus:** Harness manifest v1 for SabiCrew seats.
- **Status:** Implemented. Merged #62, #70.
- **What was built:** src/sabiroute/harness/manifests/ (manifest definitions), src/sabiroute/harness/manifest_loader.py, src/sabiroute/harness/catalogs/.
- **How it works:** YAML/JSON manifests define harness capabilities; SabiCrew seats load manifests at startup.
- **Config keys:** manifest paths.
- **Tradeoffs:** Manifest-driven over hard-coded harness support.
- **Evidence for Complete:** Manifest loading tests.
- **Gaps:** None recorded.
- **Dependencies:** Phase 26, 29.

## Phase 31 — SabiCrew: seats (keys, budgets, capability gate, telemetry, per-seat ledger)
- **Name/focus:** Seat management for SabiCrew.
- **Status:** Implemented. Merged #65, #70.
- **What was built:** src/sabiroute/harness/seats.py, src/sabiroute/harness/seat_keys.py, src/sabiroute/harness/seat_budgets.py, src/sabiroute/harness/seat_ledger.py, src/sabiroute/harness/seat_telemetry.py.
- **How it works:** Each seat gets its own API key, budget, capability gate, telemetry stream, and ledger entry.
- **Config keys:** seat-level budget/capability settings.
- **Tradeoffs:** Per-seat isolation over shared resources.
- **Evidence for Complete:** Seat CRUD tests.
- **Gaps:** None recorded.
- **Dependencies:** Phase 30, 23, 24.

## Phase 32 — SabiCrew: Claude Code and Codex manifests
- **Name/focus:** Reference harness manifests for Claude Code and Codex.
- **Status:** Implemented. Manifests in src/sabiroute/harness/manifests/; merged #62.
- **What was built:** Manifest files for Claude Code and Codex harnesses.
- **How it works:** Manifests declare supported capabilities, config paths, and setup steps for each harness.
- **Config keys:** None.
- **Tradeoffs:** Declarative manifests over imperative setup.
- **Evidence for Complete:** Manifest validation tests.
- **Gaps:** None recorded.
- **Dependencies:** Phase 31, 26.

## Phase 33 — Memory trust boundary and poisoning defence
- **Name/focus:** Memory trust boundary and poisoning defence.
- **Status:** Implemented. ADR-001 primitives #63; TBR-10 #71; memory/trust.py.
- **What was built:** src/sabiroute/memory/trust.py, src/sabiroute/memory/injection.py, src/sabiroute/memory/store.py, src/sabiroute/memory/retrieval.py, src/sabiroute/memory/lifecycle.py; docs/planning/ADR-001_memory_trust_boundary.md.
- **How it works:** Memory entries tagged with trust levels; untrusted memory quarantined; poisoning detection via pattern matching.
- **Config keys:** trust level settings.
- **Tradeoffs:** Trust boundary over open memory (security).
- **Evidence for Complete:** Poisoning tests pass.
- **Gaps:** None recorded.
- **Dependencies:** Phase 26, 23.

## Phase 34 — Memory lifecycle controls
- **Name/focus:** Memory lifecycle controls.
- **Status:** Implemented. Merged #77; report reports/PHASE34-2026-12-07.md.
- **What was built:** src/sabiroute/memory/lifecycle.py, src/sabiroute/api/memory_lifecycle_admin.py, src/sabiroute/api/memory_admin.py.
- **How it works:** Memory entries have lifecycle states (active, archived, deleted); admin controls for pin/delete/export.
- **Config keys:** memory retention settings.
- **Tradeoffs:** Lifecycle control over permanent storage.
- **Evidence for Complete:** Lifecycle tests.
- **Gaps:** None recorded.
- **Dependencies:** Phase 33.

## Phase 35 — Opt-in cross-client memory MVP
- **Name/focus:** Opt-in cross-client memory.
- **Status:** Implemented. Merged #88.
- **What was built:** src/sabiroute/memory/store.py (cross-client sharing), src/sabiroute/api/memory_admin.py.
- **How it works:** Memory can be shared across clients when explicitly opted in; default off.
- **Config keys:** memory.cross_client.enabled (default off).
- **Tradeoffs:** Opt-in over default sharing (privacy).
- **Evidence for Complete:** Cross-client tests.
- **Gaps:** None recorded.
- **Dependencies:** Phase 34.

## Phase 36 — SabiCrew: seat supervisor, isolated homes, journal and undo
- **Name/focus:** Seat supervisor with isolated homes, journal, and undo.
- **Status:** Implemented. Merged #87; report reports/PHASE36-2026-12-08.md.
- **What was built:** src/sabiroute/harness/supervisor.py, src/sabiroute/seat_supervisor_cli.py, src/sabiroute/seat_host.py, src/sabiroute/harness/journal.py, src/sabiroute/harness/undo.py.
- **How it works:** Supervisor manages seat lifecycle; isolated home directories per seat; journal records all actions; undo reverses actions.
- **Config keys:** seat home paths.
- **Tradeoffs:** Isolation over shared home (security).
- **Evidence for Complete:** Supervisor tests.
- **Gaps:** None recorded.
- **Dependencies:** Phase 32.

## Phase 37 — SabiCrew: team spec, role guidance, shared memory
- **Name/focus:** Team specification, role guidance, shared memory.
- **Status:** Implemented. Merged #87; report reports/PHASE37-2026-12-08.md.
- **What was built:** src/sabiroute/harness/team_spec.py, src/sabiroute/harness/role_guidance.py, src/sabiroute/harness/shared_memory.py.
- **How it works:** Team spec defines roles and responsibilities; role guidance injected into seat prompts; shared memory pool for team coordination.
- **Config keys:** team spec YAML.
- **Tradeoffs:** Shared memory over isolated (coordination).
- **Evidence for Complete:** Team spec tests.
- **Gaps:** None recorded.
- **Dependencies:** Phase 36, 33.

## Phase 38 — SabiCrew: OpenRig interop
- **Name/focus:** OpenRig interoperability.
- **Status:** Implemented. Merged #87; report reports/PHASE38-2026-12-08.md.
- **What was built:** src/sabiroute/harness/openrig_interop.py, src/sabiroute/harness/openrig_adapter.py.
- **How it works:** Seats can communicate with OpenRig team members via terminal; durable queue handoff.
- **Config keys:** OpenRig connection settings.
- **Tradeoffs:** Interop over standalone (ecosystem).
- **Evidence for Complete:** Interop tests.
- **Gaps:** None recorded.
- **Dependencies:** Phase 36.

## Phase 39 — SabiCrew: community registry and conformance badges
- **Name/focus:** Community registry and conformance badges.
- **Status:** Implemented. Merged #87; report reports/PHASE39-2026-12-08.md.
- **What was built:** src/sabiroute/harness/registry.py, src/sabiroute/harness/conformance.py, src/sabiroute/harness/badges.py, registry/ (entries, fixtures, schema, index.json).
- **How it works:** Community-contributed manifests registered; conformance badges awarded based on test results.
- **Config keys:** registry paths.
- **Tradeoffs:** Community over curated (scale).
- **Evidence for Complete:** Registry tests.
- **Gaps:** None recorded.
- **Dependencies:** Phase 30.

## Phase 40 — Tool-call firewall (controlled MCP proxy)
- **Name/focus:** Controlled MCP proxy for tool calls.
- **Status:** Implemented. Merged #87; report reports/PHASE40-2026-12-08.md.
- **What was built:** src/sabiroute/security/tool_firewall.py, tool_firewall_proxy.py, tool_policy.py; src/sabiroute/mcp/server.py.
- **How it works:** MCP tool calls proxied through SabiRoute; policy-based allow/deny; audit logging.
- **Config keys:** tool policy rules.
- **Tradeoffs:** Firewall over direct access (security).
- **Evidence for Complete:** Firewall tests.
- **Gaps:** None recorded.
- **Dependencies:** Phase 35.

## Phase 41 — Local-model fallback
- **Name/focus:** Fallback to local models.
- **Status:** Implemented. Merged #96; streaming fallback fails closed (recorded gap).
- **What was built:** src/sabiroute/routing/local_fallback.py, local_fallback_exec.py.
- **How it works:** When remote providers fail, route to local model (Ollama/LM Studio); streaming fails closed (no partial response).
- **Config keys:** local model endpoints.
- **Tradeoffs:** Local fallback over hard failure (availability).
- **Evidence for Complete:** Fallback tests.
- **Gaps:** Streaming fallback fails closed (recorded gap).
- **Dependencies:** Phase 05-06, 17, 18.

## Phase 42 — Outcome capture API
- **Name/focus:** Outcome capture for routing feedback.
- **Status:** Implemented. Merged #94; report reports/PHASE42-2026-12-09.md.
- **What was built:** src/sabiroute/outcomes.py, src/sabiroute/api/outcomes.py.
- **How it works:** API captures request outcomes (success/failure/quality) for routing feedback loop.
- **Config keys:** outcome capture settings.
- **Tradeoffs:** Outcome data over assumption (evidence).
- **Evidence for Complete:** Outcome API tests.
- **Gaps:** None recorded.
- **Dependencies:** Phase 07, 13, 14, 18.

## Phase 43 — Shadow evaluation (synthetic harness only)
- **Name/focus:** Shadow evaluation in synthetic harness.
- **Status:** Implemented. Merged #95; report reports/PHASE43-2026-12-09.md.
- **What was built:** src/sabiroute/eval/ (corpus.py, executor.py, report.py, runner.py), src/sabiroute/benchmarks/.
- **How it works:** Shadow evaluation runs candidate routing decisions against synthetic traffic without affecting production.
- **Config keys:** shadow eval settings.
- **Tradeoffs:** Synthetic over live (safety).
- **Evidence for Complete:** Shadow eval tests.
- **Gaps:** None recorded.
- **Dependencies:** Phase 14, 17.

## Phase 44 — Durable offline queue
- **Name/focus:** Durable offline queue.
- **Status:** Implemented. Merged #96; report reports/PHASE44-2026-12-09.md.
- **What was built:** src/sabiroute/queue/ (worker, scheduler, durable queue), src/sabiroute/jobs/ (batch, worker, scheduler).
- **How it works:** Requests queued durably when providers unavailable; replayed when connectivity restored.
- **Config keys:** queue settings.
- **Tradeoffs:** Durability over simplicity.
- **Evidence for Complete:** Queue tests.
- **Gaps:** None recorded.
- **Dependencies:** Phase 41.

## Phase 45 — SabiCrew: seat messaging and queues
- **Name/focus:** Seat messaging and queues (or integrate OpenRig).
- **Status:** Implemented. Spans 17, 20.
- **What was built:** src/sabiroute/harness/messaging.py, src/sabiroute/harness/queue_integration.py.
- **How it works:** Seats communicate via file transport (reference); OpenRig integration fail-closed.
- **Config keys:** messaging transport settings.
- **Tradeoffs:** File transport over network (simplicity).
- **Evidence for Complete:** Messaging tests.
- **Gaps:** OpenRig integration fail-closed.
- **Dependencies:** Phase 37.

## Phase 46 — SabiCrew: seat TUI or dashboard
- **Name/focus:** Seat TUI or dashboard.
- **Status:** Implemented. Spans 15.
- **What was built:** src/sabiroute/harness/tui.py, src/sabiroute/api/seat_dashboard.py.
- **How it works:** Read-only web dashboard extension for seat management.
- **Config keys:** None.
- **Tradeoffs:** Read-only over mutable (safety).
- **Evidence for Complete:** Dashboard tests.
- **Gaps:** None recorded.
- **Dependencies:** Phase 15.

## Phase 47 — SabiCrew: sandboxed execution platforms
- **Name/focus:** Sandboxed execution platforms.
- **Status:** Implemented. Spans 17, 20.
- **What was built:** src/sabiroute/harness/sandbox.py, src/sabiroute/harness/sandbox_executor.py.
- **How it works:** Declare-and-refuse isolation; sandboxed execution declared, not enforced by default.
- **Config keys:** sandbox settings.
- **Tradeoffs:** Declare-and-refuse over enforce (safety).
- **Evidence for Complete:** Sandbox tests.
- **Gaps:** None recorded.
- **Dependencies:** Phase 17, 20.

## Phase 48 — SabiCrew: remote hosts for seats
- **Name/focus:** Remote hosts for seats.
- **Status:** Implemented. Spans 17, 20.
- **What was built:** src/sabiroute/harness/remote_host.py, src/sabiroute/seat_host.py.
- **How it works:** Seats are local-only; --host is refused with remote_seats_unsupported; workaround is running SabiRoute on that host as a separate installation.
- **Config keys:** None (refused).
- **Tradeoffs:** Local-only over remote (security).
- **Evidence for Complete:** Refusal tests.
- **Gaps:** None recorded.
- **Dependencies:** Phase 17, 20.


## Phase 49 — MCP/skills registry (P-3)
- **Name/focus:** MCP/skills registry (bounded catalog, FS-015).
- **Status:** Implemented. Option A resolution 2026-12-12; built #115-#117; D-49-D projection-only; harness_plane.catalog_paths default off.
- **What was built:** src/sabiroute/harness/catalog_loader.py, src/sabiroute/harness/registry.py, src/sabiroute/harness/badges.py, registry/ (entries, fixtures, schema, index.json).
- **How it works:** Bounded catalog of MCP servers and skills; projection-only (never derives ADR-003 proxy policy); catalog off by default.
- **Config keys:** harness_plane.catalog_paths (default off).
- **Tradeoffs:** Projection-only over policy derivation (safety).
- **Evidence for Complete:** Registry tests (#115-#117).
- **Gaps:** None recorded.
- **Dependencies:** Phase 30.

## Phase 50 — Automatic model onboarding / capability metadata (P-1)
- **Name/focus:** Automatic model onboarding and capability metadata.
- **Status:** Implemented. Accepted 2026-12-11; slices merged #123, #136, #143.
- **What was built:** src/sabiroute/onboarding/discovery.py, apply.py, live.py.
- **How it works:** Read-only discovery diff, live fetch + capability probe, reviewed apply with CLI polish (--api-key-env).
- **Config keys:** onboarding settings.
- **Tradeoffs:** Reviewed apply over auto-apply (safety).
- **Evidence for Complete:** Onboarding tests.
- **Gaps:** None recorded.
- **Dependencies:** Phase 03.

## Phase 51 — Semantic caching for agent traffic (P-2)
- **Name/focus:** Semantic caching for agent traffic.
- **Status:** Implemented. Accepted 2026-12-11; slices merged #127, #137, #144; semantic layer off by default.
- **What was built:** src/sabiroute/cache/semantic_cache.py, src/sabiroute/cache/response_cache.py, src/sabiroute/cache/cache_metrics.py, src/sabiroute/api/cache_admin.py.
- **How it works:** Exact-cache admin surface + semantic layer (off by default) + per-layer hit rate/saved tokens/saved cost.
- **Config keys:** semantic_cache.enabled (default false), threshold, TTL.
- **Tradeoffs:** Off by default over auto-enable (safety).
- **Evidence for Complete:** Cache tests.
- **Gaps:** Semantic layer off by default.
- **Dependencies:** Phase 28.

## Phase 52 — Traffic distillation (P-4)
- **Name/focus:** Traffic distillation.
- **Status:** Implemented. Accepted 2026-12-11; slices merged #132, #138, #150; training_authorized stays false.
- **What was built:** src/sabiroute/intelligence/distillation.py, distillation_export.py.
- **How it works:** Opt-in capture, chronological read-only export, gate documented in parking-lot/P-4_gate.md.
- **Config keys:** distillation settings.
- **Tradeoffs:** Read-only export over auto-training (safety).
- **Evidence for Complete:** Distillation tests.
- **Gaps:** training_authorized stays false.
- **Dependencies:** Phase 42.

## Phase 53 — Hedged / speculative requests (P-5)
- **Name/focus:** Hedged/speculative requests.
- **Status:** Implemented. #193/#198.
- **What was built:** src/sabiroute/routing/hedging.py, hedge_race.py, hedge_metering.py.
- **How it works:** Hedge trigger, first-wins race with cancellation, metering + per-request/per-window cost caps.
- **Config keys:** hedge settings, cost caps.
- **Tradeoffs:** Tail latency reduction over cost.
- **Evidence for Complete:** Hedge tests.
- **Gaps:** None recorded.
- **Dependencies:** Phase 25.

## Phase 54 — Tenant RBAC, SSO, compliance pack (P-6)
- **Name/focus:** Tenant RBAC, SSO, compliance pack.
- **Status:** Implemented. #193/#198.
- **What was built:** src/sabiroute/security/oidc.py, src/sabiroute/api/audit_admin.py, RBAC middleware, SCIM endpoints.
- **How it works:** Viewer/operator/admin roles, OIDC with local fallback, append-only admin audit trail (opt-in).
- **Config keys:** auth.sso.enabled, auth.scim.enabled, orgs.max_projects, audit.export.
- **Tradeoffs:** Opt-in audit over mandatory (flexibility).
- **Evidence for Complete:** RBAC/SSO tests.
- **Gaps:** None recorded.
- **Dependencies:** Phase 09.

## Phase 55 — Unified batch scheduler (P-7)
- **Name/focus:** Unified batch scheduler.
- **Status:** Implemented. #193/#198; off unless queue.enabled.
- **What was built:** src/sabiroute/jobs/batch.py, worker.py, scheduler.py, src/sabiroute/api/jobs_admin.py.
- **How it works:** Job facade over FS-013, bounded scheduler, submit/poll/cancel/pause HTTP API.
- **Config keys:** queue.enabled, batch.max_file_mb, batch.max_requests, batch.completion_window, batch.retention_hours.
- **Tradeoffs:** Off by default over auto-enable (safety).
- **Evidence for Complete:** Batch tests.
- **Gaps:** Off unless queue.enabled.
- **Dependencies:** Phase 44.

## Phase 56 — Credits, reseller margins, A2A payments (P-8)
- **Name/focus:** Credits, reseller margins, A2A payments.
- **Status:** Implemented. Accepted 2026-12-11; slices merged #133, #142, #156; A2A hook off by default, review-gated.
- **What was built:** src/sabiroute/billing/, src/sabiroute/payments/a2a_hook.py, src/sabiroute/margins.py.
- **How it works:** Append-only credit ledger, margin over cost provenance, A2A hook interface (off by default, review-gated).
- **Config keys:** billing settings, A2A hook settings.
- **Tradeoffs:** Review-gated A2A over auto-pay (safety).
- **Evidence for Complete:** Credits tests.
- **Gaps:** A2A hook off by default.
- **Dependencies:** Phase 24.

## Phase 57 — Engine contract (D13-49)
- **Name/focus:** Engine contract: EngineClient protocol, LiteLLM default.
- **Status:** Implemented (#203). Accepted 2026-12-13.
- **What was built:** src/sabiroute/providers/protocol.py.
- **How it works:** EngineClient protocol defines the interface; LiteLLMClient is the default implementation; allows engine swap.
- **Config keys:** None.
- **Tradeoffs:** Protocol over concrete (swappability).
- **Evidence for Complete:** Protocol tests.
- **Gaps:** None recorded.
- **Dependencies:** Phase 01.

## Phase 58 — Cloud account plane (D13-50)
- **Name/focus:** Cloud account plane: BYOK/aggregator/credits, digest-only keys.
- **Status:** Implemented (#203). Accepted 2026-12-13; off by default (cloud_account.enabled).
- **What was built:** src/sabiroute/cloud/accounts.py.
- **How it works:** Cloud account management with BYOK, aggregator, credits; keys stored digest-only.
- **Config keys:** cloud_account.enabled (default false).
- **Tradeoffs:** Digest-only over plaintext (security).
- **Evidence for Complete:** Account tests.
- **Gaps:** Off by default.
- **Dependencies:** Phase 09, 57.

## Phase 59 — Billing & checkout (D13-51)
- **Name/focus:** Billing & checkout: one USD price, at-cost wallets, injected Paystack.
- **Status:** Implemented (#203). Accepted 2026-12-13; off by default (billing.enabled).
- **What was built:** src/sabiroute/billing/checkout.py, wallets.py, src/sabiroute/payments/.
- **How it works:** USD-only pricing, at-cost wallet, Paystack checkout injected.
- **Config keys:** billing.enabled (default false), billing.providers, billing.wallet_mode, billing.min_topup_usd.
- **Tradeoffs:** USD-only over multi-currency (simplicity).
- **Evidence for Complete:** Billing tests.
- **Gaps:** Off by default; no Stripe yet.
- **Dependencies:** Phase 58.

## Phase 60 — Free Pool abuse controls (D13-52)
- **Name/focus:** Free Pool abuse controls: token buckets, aggregator kill switch.
- **Status:** Implemented (#203). Accepted 2026-12-13; off by default (free_pool.enabled).
- **What was built:** src/sabiroute/freepool/eligibility.py, rankings.py, src/sabiroute/abuse/controls.py.
- **How it works:** Token buckets rate-limit free pool usage; aggregator kill switch disables all free pool routing.
- **Config keys:** free_pool.enabled (default false), free_pool.rotation_min_seconds, free_pool.quota_recheck_seconds.
- **Tradeoffs:** Kill switch over graceful degradation (safety).
- **Evidence for Complete:** Abuse control tests.
- **Gaps:** Off by default.
- **Dependencies:** Phase 20.

## Phase 61 — Production-readiness gate (D13-53)
- **Name/focus:** Production-readiness gate: load drill + backup/restore drill.
- **Status:** Implemented (#203). Accepted 2026-12-13; explicit-run only.
- **What was built:** src/sabiroute/readiness/gate.py, scripts/phase61_* (load drill, backup/restore drill).
- **How it works:** Load drill simulates production traffic; backup/restore drill verifies data recovery. Explicit-run only (not in CI).
- **Config keys:** readiness settings.
- **Tradeoffs:** Explicit-run over CI (cost control).
- **Evidence for Complete:** Drill run records.
- **Gaps:** Not run in CI; requires owner trigger.
- **Dependencies:** Phase 20.

## Phase 62 — MCP packs PL-1/PL-4 (D13-54)
- **Name/focus:** MCP server + capability packs.
- **Status:** Accepted 2026-12-13 — OWNER PARALLEL. Owner building plugins; agent skips, validate together.
- **What was built:** (Owner-parallel; agent does not build.) src/sabiroute/mcp/server.py exists (Phase 40).
- **How it works:** MCP server exposes SabiRoute ops to coding agents; capability packs bundle model/route presets.
- **Config keys:** mcp settings.
- **Tradeoffs:** Owner-parallel over agent-built (ownership).
- **Evidence for Complete:** Owner validation.
- **Gaps:** Not built by agent.
- **Dependencies:** Phase 17, 20.

## Phase 63 — Route packs + TypeScript client (D13-55, PL-2/PL-8)
- **Name/focus:** Route packs + TypeScript client.
- **Status:** Accepted 2026-12-13 — OWNER PARALLEL. Owner building plugins; agent skips, validate together.
- **What was built:** (Owner-parallel; agent does not build.) Route packs (presets) + @sabiroute/sdk TypeScript client.
- **How it works:** Route packs bundle model/route presets (coding-agent, cheap-chat, eu-private); TS client wraps OpenAI SDK.
- **Config keys:** route pack settings.
- **Tradeoffs:** Owner-parallel over agent-built (ownership).
- **Evidence for Complete:** Owner validation.
- **Gaps:** Not built by agent.
- **Dependencies:** Phase 62.


## Phase 64 — SCIE-01: Contracts, interfaces and policy skeleton
- **Name/focus:** SCIE contracts, interfaces, and policy skeleton.
- **Status:** Completed (Wave A, #284, 7d9793c). 38 tests; disabled by default (observe-only).
- **What was built:** src/sabiroute/context_intelligence/ (contracts, policy skeleton, feature flags, optimizer registry). SCIE_ARCHITECTURE_AND_BUILD_SPECIFICATION.md.
- **How it works:** Typed contracts for context optimization; optimizer registry; config schema; feature flags; observe-only mode (never modifies requests).
- **Config keys:** context_intelligence.enabled=False, context_intelligence.mode=OBSERVE.
- **Tradeoffs:** Observe-only first (safety).
- **Evidence for Complete:** 38 tests pass.
- **Gaps:** Disabled by default.
- **Dependencies:** Phase 00.

## Phase 65 — SCIE-02: Token accounting and baseline benchmark harness
- **Name/focus:** Token accounting and baseline benchmark harness.
- **Status:** Completed (Wave A, #285, 077a186). 17 tests; TE-1 (cache-hit accounting).
- **What was built:** src/sabiroute/context_intelligence/telemetry/ (token estimator, provider usage parser, pricing profiles, benchmark dataset).
- **How it works:** Token estimator counts input/output tokens; provider usage parser extracts usage from responses; pricing profiles for cost calculation; benchmark dataset for baseline.
- **Config keys:** pricing profiles.
- **Tradeoffs:** Estimation over exact counting (provider-dependent).
- **Evidence for Complete:** 17 tests pass.
- **Gaps:** None recorded.
- **Dependencies:** Phase 64.

## Phase 66 — SCIE-03: Prompt-cache intelligence
- **Name/focus:** Prompt-cache intelligence.
- **Status:** Completed (Wave A, #287, 119572c). 38 tests; TE-2 (cache alignment).
- **What was built:** src/sabiroute/context_intelligence/cache/ (stable prefix ordering, breakpoint placement, prefix immutability guard, drift detection).
- **How it works:** Reorders prompt content for cache-friendly prefixes; places cache breakpoints; guards prefix immutability; detects drift.
- **Config keys:** cache alignment settings.
- **Tradeoffs:** Alignment over raw ordering (cache efficiency).
- **Evidence for Complete:** 38 tests pass.
- **Gaps:** None recorded.
- **Dependencies:** Phase 65.

## Phase 67 — SCIE-04: Deterministic compression engine
- **Name/focus:** Deterministic compression engine.
- **Status:** Completed (Wave B, #289, 429b422). 46 tests.
- **What was built:** src/sabiroute/context_intelligence/compression/ (JSON lossless, log, terminal, diff compactors; content-type detection; transformation explanations).
- **How it works:** Detects content type (JSON, log, terminal, diff); applies appropriate compactor; lossless for JSON; records transformation explanation.
- **Config keys:** compression settings.
- **Tradeoffs:** Lossless over lossy (safety).
- **Evidence for Complete:** 46 tests pass.
- **Gaps:** None recorded.
- **Dependencies:** Phase 66.

## Phase 68 — SCIE-05: CCR and recovery infrastructure
- **Name/focus:** CCR (Compression Content Recovery) and recovery infrastructure.
- **Status:** Completed (Wave B, #290/#293, 9dd0046). 33 tests.
- **What was built:** src/sabiroute/context_intelligence/recovery/ (recovery store, local/production backends, content hashes, opaque refs, TTL, tenant isolation, encryption).
- **How it works:** Compressed content stored with hash; recovery by opaque ref; TTL-based expiry; tenant-isolated; encrypted at rest.
- **Config keys:** recovery store settings, TTL.
- **Tradeoffs:** Recovery over discard (safety).
- **Evidence for Complete:** 33 tests pass.
- **Gaps:** None recorded.
- **Dependencies:** Phase 67.

## Phase 69 — SCIE-06: Developer Output Optimizer
- **Name/focus:** Developer Output Optimizer (RTK-style CLI/agent output integration).
- **Status:** Completed (#297, 75abf3a). 44 tests; RTK not available.
- **What was built:** src/sabiroute/context_intelligence/developer_output/ (CLI/agent output compaction).
- **How it works:** Compacts developer tool outputs (git status, find, ls, tree, etc.) before sending to LLM; reduces input tokens.
- **Config keys:** developer_output.enabled (default false).
- **Tradeoffs:** Compaction over raw output (cost).
- **Evidence for Complete:** 44 tests pass.
- **Gaps:** RTK not available (RTK is Rust-based; Python fallback used).
- **Dependencies:** Phase 68.

## Phase 70 — SCIE-07: MCP Context Optimizer
- **Name/focus:** MCP Context Optimizer.
- **Status:** Completed (#298, dab5fc8). MCP benchmark.
- **What was built:** src/sabiroute/context_intelligence/mcp/ (progressive tool discovery, schema handling, response projection).
- **How it works:** Progressively discovers MCP tools; handles schemas; projects responses to reduce context size.
- **Config keys:** MCP optimizer settings.
- **Tradeoffs:** Progressive discovery over full load (context efficiency).
- **Evidence for Complete:** MCP benchmark pass.
- **Gaps:** None recorded.
- **Dependencies:** Phase 69.

## Phase 71 — SCIE-08: Query-aware context retrieval
- **Name/focus:** Query-aware context retrieval.
- **Status:** Planned (Wave D).
- **What was built:** Nothing yet (spec only).
- **How it works:** (Planned) Query extraction, lexical retrieval baseline, source-span provenance.
- **Config keys:** None.
- **Tradeoffs:** TBD.
- **Evidence for Complete:** TBD.
- **Gaps:** Not started.
- **Dependencies:** Phase 70.

## Phase 72 — SCIE-09: Codebase intelligence
- **Name/focus:** Codebase intelligence.
- **Status:** Planned (Wave D).
- **What was built:** Nothing yet (spec only).
- **How it works:** (Planned) AST parser adapter, symbol index, repository map, dependency edges, incremental updates.
- **Config keys:** None.
- **Tradeoffs:** TBD.
- **Evidence for Complete:** TBD.
- **Gaps:** Not started.
- **Dependencies:** Phase 71.

## Phase 73 — SCIE-10: Conversation context management
- **Name/focus:** Conversation context management.
- **Status:** Planned (Wave D).
- **What was built:** Nothing yet (spec only).
- **How it works:** (Planned) Duplicate detection, session summary format, important-fact preservation, original-turn retrieval.
- **Config keys:** None.
- **Tradeoffs:** TBD.
- **Evidence for Complete:** TBD.
- **Gaps:** Not started.
- **Dependencies:** Phase 72.

## Phase 74 — SCIE-11: Semantic compression backend
- **Name/focus:** Semantic compression backend.
- **Status:** Planned (Wave E).
- **What was built:** Nothing yet (spec only).
- **How it works:** (Planned) Optional LLMLingua-2 adapter, quality gate, latency/resource budget, allowlist.
- **Config keys:** None.
- **Tradeoffs:** TBD.
- **Evidence for Complete:** TBD.
- **Gaps:** Not started.
- **Dependencies:** Phase 73.

## Phase 75 — SCIE-12: Cloud optimization control plane
- **Name/focus:** Cloud optimization control plane.
- **Status:** Planned (Wave E).
- **What was built:** Nothing yet (spec only).
- **How it works:** (Planned) Tenant policy, tenant-isolated recovery, verified savings reports, analytics, quotas.
- **Config keys:** None.
- **Tradeoffs:** TBD.
- **Evidence for Complete:** TBD.
- **Gaps:** Not started.
- **Dependencies:** Phase 74.

## Phase 76 — SCIE-13: Savings ledger (TE-3)
- **Name/focus:** Savings ledger.
- **Status:** Completed (#291/#294, bae09b1). 14 tests; 3 buckets never summed.
- **What was built:** src/sabiroute/monitoring/savings_ledger.py, src/sabiroute/api/savings_admin.py (GET /admin/usage/savings).
- **How it works:** Three savings buckets (routing, cache, compression) tracked separately; never summed into one number; unknown price → null (never guessed).
- **Config keys:** savings ledger settings.
- **Tradeoffs:** Separate buckets over single sum (accuracy).
- **Evidence for Complete:** 14 tests pass.
- **Gaps:** None recorded.
- **Dependencies:** Phase 65.

## Phase 77 — SCIE-14: Per-route enablement (TE-4)
- **Name/focus:** Per-route enablement.
- **Status:** Completed (#292/#295, cf1e720). Per-route enablement owner-approved; tool-bearing routes refused until D8.
- **What was built:** Per-route SCIE enablement in config; route-level context_intelligence settings.
- **How it works:** Each route can independently enable/disable SCIE features; tool-bearing routes refused until D8 decision.
- **Config keys:** per-route context_intelligence settings.
- **Tradeoffs:** Per-route over global (flexibility).
- **Evidence for Complete:** Per-route tests.
- **Gaps:** Tool-bearing routes refused until D8.
- **Dependencies:** Phase 76.

# Section 6 — Every feature explained

## 6.1 Routing decision engine
- What: deterministic candidate ordering using `score = 0.7*success_rate + 0.3*latency_normalized`.
- Why: explainable, reproducible, no black box.
- How: `routing/router.py`, `routing/scoring.py`; health gating first.
- User-facing: `/v1/chat/completions` with `model` alias.
- Params: `minimum_samples`, weights (0.7/0.3, unchanged), `max_signal_age_seconds`.
- Modules: `routing/router.py`, `routing/scoring.py`, `monitoring/signals_store.py`.
- Status: Complete (Phase 12).
- Gaps: None recorded.

## 6.2 Health monitoring (passive cooldown)
- What: passive cooldown only; no active checker.
- Why: ADR 2026-10-11.
- How: `HealthRegistry` tracks failures; after threshold cooldown window; recovery tested.
- User-facing: none (automatic).
- Params: cooldown thresholds in `config/policies/health.yaml`.
- Modules: `routing/health.py`.
- Status: Complete (Phase 06).
- Gaps: active checker explicitly rejected; `tests/test_health.py:88-89` pins absence.

## 6.3 Fallback engine
- What: retry/fallback loop; named combos provide ordered fallback.
- Why: resilient provider failures.
- How: on retryable failure, iterate fallback chain until success/exhaustion.
- User-facing: automatic; combos in `config/combos/`.
- Modules: `api/completions.py`, `routing/combos.py`, `config/combos/*.yaml`.
- Status: Complete (Phase 05).
- Gaps: streaming fallback fails closed (Phase 41).

## 6.4 Capability filtering
- What: drop deployments lacking required capabilities.
- Why: route only to capable deployments.
- How: deployments declare capabilities; router filters by requirement; unknown never satisfies.
- User-facing: capability declarations per model.
- Params: capability flags in `config/models/*.yaml`.
- Modules: `capabilities.py`, `routing/router.py`.
- Status: Implemented (Phase 11).
- Gaps: only 6 aliases measured.

## 6.5 Authentication & API keys
- What: client/admin key boundary.
- Why: separate consumer vs operator access.
- How: digest-only storage; revocation; audit.
- User-facing: `SABIROUTE_ADMIN_KEY`, client keys.
- Modules: `security/auth.py`, `keys.py`, `store.py`, `audit.py`, `key_audit.py`.
- Status: Complete (Phase 09).
- Gaps: None.

## 6.6 Budgets & rate limits
- What: budget caps + rate-limit windows.
- Why: cost control + abuse prevention.
- How: enforced before routing; 429 + Retry-After on rate limit; 429 no Retry-After on budget.
- User-facing: config policies.
- Modules: `security/budgets.py`, `rate_limit.py`, `quotas.py`, `credits.py`.
- Status: Complete (Phase 10).
- Gaps: not a manual production billing-period run.

## 6.7 Observability
- What: metrics/latency/usage/errors endpoints.
- Why: operational visibility.
- How: in-memory trackers; admin endpoints aggregate.
- User-facing: `/admin/metrics`, `/admin/latency`, `/admin/usage`, `/admin/errors`.
- Modules: `monitoring/*`, `api/admin.py`.
- Status: Complete (Phase 07).
- Gaps: failure categorisation unit-tested only; trackers in-memory.

## 6.8 PostgreSQL persistence
- What: durable state (keys, spend, telemetry).
- Why: survive restarts.
- How: SQLAlchemy + psycopg; versioned migrations.
- Modules: `security/store.py`, `store_executor.py`, `migrate.py`.
- Status: Complete (Phase 08).
- Gaps: None.

## 6.9 Admin dashboard
- What: read-only page over 5 admin endpoints.
- Why: operator UI.
- How: static HTML/JS; admin key gate; console v2.
- User-facing: `/admin/dashboard`.
- Modules: `api/dashboard.py`, `web/dashboard/*`.
- Status: Complete (Phase 15).
- Gaps: visual judgement owner's.

## 6.10 Remote access / Tailscale
- What: loopback bind + tailnet fronting.
- Why: private remote access without public exposure.
- How: CLI refuses non-loopback unless allowed; tailscale serve.
- User-facing: `sabiroute` CLI, runbook.
- Modules: `config/remote_access.py`, `setup_cli.py`.
- Status: Implemented (Phase 16).
- Gaps: tailnet attach UNVERIFIED.

## 6.11 Security hardening
- What: findings remediation (F-07..F-13, F-10..F-12).
- Why: close security gaps.
- How: redaction, bare readiness, cached re-check, CSP/HSTS, trusted proxy, key revocation, bounded pool.
- Modules: `security/redaction.py`, `api/health.py`, `api/client_ip.py`, `api/shutdown.py`, `security/store_executor.py`, `security/tool_firewall*.py`, `security/oidc.py`.
- Status: In progress (Phase 17).
- Gaps: F-01 rotation, F-02-06, external pen test.

## 6.12 ML-assisted routing (GATED)
- What: ML router (not live).
- Why: future optimization.
- How: dataset integrity gates; placeholders raise NotImplementedError.
- Modules: `intelligence/dataset.py`, `classifier.py`, `scorer.py`, `selector.py`, `intelligent.py`, `intelligence/distillation.py`, `distillation_export.py`.
- Status: In progress (Phase 13).
- Gaps: training blocked; training_authorized false.

## 6.13 Benchmarking
- What: reproducible benchmarking.
- Why: measure routing strategies.
- How: seeded harness; SYNTHETIC default; real observations recorded.
- Modules: `scripts/benchmark.py`, `docs/benchmarking.md`.
- Status: Implemented (Phase 14).
- Gaps: non-degenerate comparison needs openai/gemini.

## 6.14 Free Pool
- What: free-pool runtime enforcement + usage attribution.
- Why: shared hosted inference (gated behind Phase 20).
- How: stub execution, file-backed DB.
- Modules: `freepool/eligibility.py`, `rankings.py`.
- Status: Implemented (cross-cutting).
- Gaps: catalogue mapping, quotas, shared inference gated.

## 6.15 SabiChat
- What: backend + zero-build frontend.
- Why: chat experience.
- How: auth, sessions, conversations, gateway chat; `web/` served at `/app/`.
- Modules: `chat/store.py`, `chat/passwords.py`, `api/chat.py`, `conversations/store.py`, `web/*`.
- Status: Implemented (cross-cutting).
- Gaps: Playwright smoke optional.

## 6.16 SabiCrew
- What: harness connector for OpenCode/Claude Code/Codex seats.
- Why: agent fleet management.
- How: manifests, seats, supervisor, isolated homes, journal/undo, team spec, OpenRig interop, registry, tool-call firewall, local-model fallback, outcome capture, shadow eval, durable offline queue, messaging, TUI, sandboxes, remote hosts.
- Modules: `harness/*` (80+ files), `plugins/sabicrew`, `harness/plugin*.py`.
- Status: Implemented (Phases 30-48).
- Gaps: remote seats local-only.

## 6.17 Memory trust boundary
- What: ADR-001 primitives; poisoning defence.
- Why: protect memory from untrusted input.
- How: trust levels, injection controls.
- Modules: `memory/trust.py`, `injection.py`, `lifecycle.py`, `retrieval.py`, `store.py`.
- Status: Implemented (Phase 33-35).
- Gaps: None recorded.

## 6.18 Agent protocols
- What: /v1/models, Anthropic Messages, OpenAI Responses, streaming tool calls.
- Why: multi-protocol client support.
- How: protocol translators + projection.
- Modules: `agent_protocols/a2a.py`, `acp.py`, `protocols/*`.
- Status: Implemented (Phase 26).
- Gaps: None recorded.

## 6.19 Config-as-code + setup CLI
- What: policies as code + CLI.
- Why: reproducible config.
- How: YAML policies; setup CLI applies.
- Modules: `config/*`, `setup_cli.py`.
- Status: Implemented (Phase 27).
- Gaps: None.

## 6.20 Prompt-cache + OTel
- What: prompt-cache passthrough + OTel export.
- Why: cost savings + observability export.
- How: optional OTel extra; cache alignment.
- Modules: `monitoring/otel.py`, `context_intelligence/cache/*`.
- Status: Implemented (Phase 28).
- Gaps: OTel optional.

## 6.21 Context Intelligence Engine (SCIE)
- What: token accounting, compression, recovery, savings ledger, per-route enablement.
- Why: reduce token cost.
- How: disabled by default (observe-only); deterministic compression; CCR recovery; 3 savings buckets never summed.
- Modules: `context_intelligence/*` (api, cache, codebase, compression, developer_output, mcp, recovery, retrieval, telemetry), `monitoring/savings_ledger.py`.
- Status: Phases 64-70,76-77 Complete; 71-75 Planned.
- Gaps: Waves D/E planned; default-off.

## 6.22 MCP server + capability packs
- What: MCP server exposing tools.
- Why: agent tool access.
- How: projection-only (D-49-D); default off.
- Modules: `mcp/server.py`, `context_intelligence/mcp/*`.
- Status: Implemented (Phase 49/62).
- Gaps: owner-parallel (62).

## 6.23 Auto model onboarding
- What: capability metadata discovery.
- Why: reduce manual catalog maintenance.
- How: slices merged.
- Modules: `onboarding/*`, `api/model_discovery.py`.
- Status: Implemented (Phase 50).
- Gaps: None recorded.

## 6.24 Semantic caching
- What: semantic cache layer.
- Why: reduce repeated calls.
- How: off by default.
- Modules: `cache/semantic_cache.py`, `cache/response_cache.py`.
- Status: Implemented (Phase 51).
- Gaps: semantic layer off by default.

## 6.25 Traffic distillation
- What: distill traffic for ML (gated).
- Why: future ML data.
- How: training_authorized stays false.
- Modules: `intelligence/distillation.py`, `distillation_export.py`.
- Status: Implemented (Phase 52).
- Gaps: training blocked.

## 6.26 Hedged/speculative requests
- What: hedged requests for latency.
- Why: tail latency reduction.
- How: hedge race + metering.
- Modules: `routing/hedging.py`, `hedge_race.py`, `hedge_metering.py`.
- Status: Implemented (Phase 53).
- Gaps: None recorded.

## 6.27 Tenant RBAC/SSO/compliance
- What: tenant RBAC, SSO, compliance pack.
- Why: enterprise readiness.
- How: OIDC, audit.
- Modules: `security/oidc.py`, `security/audit.py`, `api/audit_admin.py`.
- Status: Implemented (Phase 54).
- Gaps: None recorded.

## 6.28 Unified batch scheduler
- What: batch job scheduling.
- Why: async workloads.
- How: off unless queue.enabled.
- Modules: `jobs/batch.py`, `store.py`, `worker.py`, `queue/*`.
- Status: Implemented (Phase 55).
- Gaps: default off.

## 6.29 Credits/reseller/A2A
- What: credits, margins, A2A payments.
- Why: monetization.
- How: A2A hook off by default, review-gated.
- Modules: `credits.py`, `margins.py`, `payments/a2a_hook.py`.
- Status: Implemented (Phase 56).
- Gaps: A2A hook off by default.

## 6.30 Engine contract
- What: `EngineClient` protocol; LiteLLM default.
- Why: swappable execution engine.
- How: protocol abstraction.
- Modules: `providers/protocol.py`, `providers/base.py`.
- Status: Implemented (Phase 57).
- Gaps: None.

## 6.31 Cloud account plane
- What: BYOK/aggregator/credits, digest-only keys.
- Why: managed cloud.
- How: off by default.
- Modules: `cloud/accounts.py`.
- Status: Implemented (Phase 58).
- Gaps: default off.

## 6.32 Billing & checkout
- What: one USD price, at-cost wallets, Paystack.
- Why: monetization.
- How: off by default.
- Modules: `billing/checkout.py`, `wallets.py`.
- Status: Implemented (Phase 59).
- Gaps: default off.

## 6.33 Free Pool abuse controls
- What: token buckets, aggregator kill switch.
- Why: protect free pool.
- How: off by default.
- Modules: `abuse/controls.py`.
- Status: Implemented (Phase 60).
- Gaps: default off.

## 6.34 Production-readiness gate
- What: load drill + backup/restore drill.
- Why: production confidence.
- How: explicit-run only.
- Modules: `readiness/gate.py`.
- Status: Implemented (Phase 61).
- Gaps: explicit-run only.

## 6.35 MCP packs / Route packs+TS client
- What: MCP capability packs + TS client.
- Why: ecosystem.
- How: owner-parallel; agent skips.
- Modules: `harness/plugin*.py`, `sdk/*`.
- Status: Accepted (owner-parallel, Phase 62/63).
- Gaps: owner building; validate together.

---

# Section 7 — Plugins

## 7.1 plugins/index.json
Single plugin registered: **sabicrew** v0.1.0.
- api_version: 1
- cli_command: seat
- description: "SabiRoute harness connector: seats for OpenCode, Claude Code, Codex"
- folder: sabicrew
- name: sabicrew
- readme: README.md
- registered: true
- version: 0.1.0
- Generated by: `sabiroute plugins index --write (SC-T7-02)`.
- SHA256: ef4e043b... (plugin_json_sha256).

---

# Section 8 — Skills

Skill packs under `src/sabiroute/harness/skill_packs/`: evidence-first, review-discipline, sabiroute-compression-benchmark, sabiroute-context-optimizer, sabiroute-mcp-optimizer, safe-change. Catalogs: `harness/catalogs/`. Manifests: `harness/manifests/`. UNVERIFIED: individual skill file contents not enumerated (run `find src/sabiroute/harness/skill_packs -type f`).

---

# Section 9 — Dashboards and UI

## 9.1 Admin dashboard (Phase 15)
- Read-only page at `/admin/dashboard` over 5 admin endpoints.
- Auth: admin key required; client keys refused; 503 when secret unconfigured.
- Console v2 merges health+latency; flat ribbon; dark-only orbit field.
- a11y tree 14/14 (owner-accepted substitute).
- 53 tests.

## 9.2 SabiChat frontend
- Zero-build frontend served at `/app/`. `web/` files: app.js, dashboard/*, index.html, styles.css.
- Serving/contract tests + optional Playwright smoke.

## 9.3 Seat dashboard / TUI (Phase 46)
- Read-only web dashboard extension (`harness/seat_dashboard_view.py`, `tui.py`).

---

# Section 10 — Every folder and file in project root

Grouped table (all top-level entries from `ls -la`). 0-byte placeholders noted.

| Name | Type | Purpose | Notes |
|---|---|---|---|
| .claude | dir | Claude Code config | protected path |
| .codex | dir | Codex config | — |
| .coverage | file | Coverage artifact | generated |
| .dockerignore | file | Docker ignore | — |
| .env | file | Secrets (gitignored) | never commit |
| .env.backup | file | Env backup | — |
| .env.example | file | Env template | 5121 bytes |
| .github | dir | CI workflows | protected |
| .gitignore | file | Git ignore | — |
| .mcp.json | file | MCP config | protected |
| .openrig | dir | OpenRig state | — |
| .playwright-cli | dir | Playwright artifacts | protected |
| .pytest_cache | dir | pytest cache | generated |
| .ruff_cache | dir | ruff cache | generated |
| .superpowers | dir | superpowers state | — |
| .venv | dir | Python venv | — |
| .vscode | dir | VS Code config | — |
| AGENTS.md | file | Agent instructions | 296 bytes |
| CHANGELOG.md | file | Changelog | 0 bytes (placeholder, do not fill) |
| CLAUDE.md | file | Repo operating protocol | 19735 bytes |
| CODE_OF_CONDUCT.md | file | Code of conduct | — |
| CONTRIBUTING.md | file | Contributing guide | 2867 bytes |
| CULTURE.md | file | Culture doc | — |
| Dockerfile | file | Container build | 3163 bytes (populated) |
| LICENSE | file | MIT license | — |
| Makefile | file | Make targets | 0 bytes (placeholder) |
| OFFICIAL_SABIROUTE_ENGINEERING_TEAM_MOBILIZATION_ORDER.md | file | Master engineering handoff (arch SOT) | 71041 bytes |
| OPENRIG_CHEF_P_BOOTSTRAP.md | file | OpenRig bootstrap | — |
| OPENRIG_FACTORY_RIG.yaml | file | Rig config | — |
| README.md | file | Project README + phase table | 72937 bytes |
| REPORTS-MANIFEST.sha256 | file | Reports manifest | — |
| REPORTS-PROVENANCE.md | file | Reports provenance | — |
| SCIE | dir | SCIE spec + artifacts | — |
| SECURITY.md | file | Security policy | 1550 bytes |
| SabiRoute-* (many) | files | Historical reports/drafts | various |
| SabiRoute_LiteLLM_Build_Handbook.md | file | This SOT | — |
| SabiRoute_LiteLLM_Build_Handbook_UPDATED_2026-10-26.pages | file | Published render | 1.3MB |
| SabiRoute_Real-Time_Master_Guide.md | file | Ops SOT | — |
| SabiRoute_Real-Time_Master_Guide_UPDATED_2026-10-26.pages | file | Published render | — |
| artifacts | dir | Phase evidence artifacts | — |
| audit | dir | Audit logs | — |
| benchmarks | dir | Benchmark scripts/data | — |
| brag-output | dir | Brag output | protected |
| claude-full-inventory.txt | file | Inventory dump | — |
| config | dir | Model registry, combos, policies, routes | — |
| create_review_bundle.py | file | Review bundle script | — |
| docker-compose.yml | file | Compose stack | 7232 bytes |
| docs | dir | Documentation | — |
| harness | dir | Harness configs | — |
| install.sh | file | Install script | — |
| litellm-test.yaml | file | LiteLLM test config | 195 bytes |
| media-library | dir | Media library | — |
| monitoring | dir | Monitoring configs | — |
| observability | dir | Observability configs | — |
| plugins | dir | Plugin index + sabicrew | — |
| pyproject.toml | file | Project metadata/deps | 2906 bytes |
| registry | dir | Registry data | — |
| reports | dir | Reports | — |
| requirements.txt | file | Requirements | 0 bytes (placeholder) |
| rig-export.yaml | file | Rig export | — |
| rig.yaml | file | Rig config | — |
| scripts | dir | Probes/benchmarks/checks | — |
| security-reports | dir | Security reports | — |
| src | dir | Python source | — |
| tests | dir | Test suite (372 test files) | — |
| tools | dir | Tools | — |
| uv.lock | file | Lockfile (do not hand-edit) | 636420 bytes |
| web | dir | Vanilla JS frontend | — |

UNVERIFIED: exhaustive per-file listing of every nested file; see `find . -type f` for full enumeration. Root has ~100+ entries; this table covers all top-level entries.

---

# Section 11 — Every module in src/sabiroute/

Top-level modules:
- `main.py` — FastAPI app factory + CLI `main()`; entry point `sabiroute.main:main`.
- `gateway.py` — gateway helpers.
- `policy.py` — policy evaluation.
- `capabilities.py` — capability definitions.
- `decisions.py` — decision recording.
- `outcomes.py` — outcome capture.
- `idempotency.py` — idempotency keys.
- `margins.py`, `cost.py`, `credits.py`, `quotas.py` — billing/margins/cost/quotas.
- `evidence.py` — evidence helpers.
- `commands.py` — command handling.
- `migrate.py` — DB migration runner.
- CLI entry points: `seat_cli.py`, `registry_cli.py`, `setup_cli.py`, `seat_host.py`, `seat_supervisor_cli.py`.

Subpackages (336 .py files total under src/sabiroute):

| Subpackage | Purpose | Key files | Status |
|---|---|---|---|
| api/ | HTTP endpoints (completions, admin, health, dashboard, jobs, conversations, playground, freshness, etc.) | completions.py, admin.py, health.py, dashboard.py, jobs_admin.py, conversations_admin.py, playground.py, freshness.py, deadline.py, body_limit.py, client_ip.py, shutdown.py, models.py, outcomes.py, decisions_admin.py, config_admin.py, cost_admin.py, cache_admin.py, memory_admin.py, memory_lifecycle_admin.py, agent_admin.py, audit_admin.py, radar_admin.py, seat_dashboard.py, seat_memory.py, feature_flags.py, model_discovery.py, chat.py | Implemented/Complete (varies) |
| config/ | Config loading/validation/remote access/optimization | loader.py, models.py, validation.py, remote_access.py | Complete |
| routing/ | Router, scoring, health, policies, combos, hedging, local fallback, intelligent (placeholder) | router.py, scoring.py, health.py, policies.py, combos.py, hedging.py, hedge_race.py, hedge_metering.py, local_fallback.py, local_fallback_exec.py, intelligent.py | Complete/Implemented |
| security/ | Auth, keys, store, budgets, rate limits, redaction, audit, tool firewall, OIDC, permissions (0 bytes) | auth.py, keys.py, store.py, store_executor.py, budgets.py, rate_limit.py, redaction.py, audit.py, key_audit.py, tool_firewall.py, tool_firewall_proxy.py, tool_policy.py, oidc.py, permissions.py (0 bytes) | Complete/In progress |
| intelligence/ | ML dataset + placeholders (classifier/scorer/selector/intelligent raise NotImplementedError) + distillation | dataset.py, classifier.py, scorer.py, selector.py, intelligent.py, distillation.py, distillation_export.py | In progress (Phase 13 gated) |
| providers/ | Provider protocol, LiteLLM client, registry, adapters, conformance | protocol.py, base.py, litellm_client.py, registry.py, adapter_*.py, conformance*.py | Complete/Implemented |
| monitoring/ | Metrics, latency, usage, errors, request log, signals store, OTel, webhooks, savings ledger | metrics.py, latency.py, usage.py, errors.py, request_log.py, signals_store.py, otel.py, webhooks.py, usage_series.py, decision_replay.py, export_guard.py, export_schema.py, savings_ledger.py | Complete |
| context_intelligence/ | SCIE: contracts, cache, compression, recovery, mcp, retrieval, codebase, developer_output, telemetry | (see subpackages) | Phases 64-70,76-77 Complete; 71-75 Planned |
| harness/ | SabiCrew: seats, supervisor, manifests, plugins, memory, messaging, etc. | 80+ files (seats.py, supervisor.py, manifests, plugin*.py, memory.py, messaging.py, tui.py, etc.) | Implemented (Phases 30-48) |
| memory/ | Memory trust, injection, lifecycle, retrieval, store | trust.py, injection.py, lifecycle.py, retrieval.py, store.py | Implemented (Phases 33-35) |
| conversations/, chat/ | Conversations + SabiChat | store.py, passwords.py | Implemented |
| cache/ | Media/response/semantic cache + metrics | media_cache.py, response_cache.py, semantic_cache.py, cache_metrics.py | Implemented |
| billing/, payments/ | Checkout, wallets, A2A hook | checkout.py, wallets.py, a2a_hook.py | Implemented (default off) |
| cloud/ | Cloud accounts | accounts.py | Implemented (default off) |
| queue/, jobs/ | Queue, batch, worker, scheduler | queue/*.py, jobs/*.py | Implemented |
| eval/ | Corpus, executor, report, runner | corpus.py, executor.py, report.py, runner.py | Implemented |
| benchmarks/ | Routing packs, chaos, memory poisoning, SCIE benchmarks | routing_packs.py, chaos.py, memory_poisoning.py, scie/* | Implemented |
| freepool/ | Free pool eligibility/rankings | eligibility.py, rankings.py | Implemented |
| onboarding/ | Model discovery/apply/live | discovery.py, apply.py, live.py | Implemented |
| agent_protocols/, protocols/ | A2A/ACP, Anthropic/OpenAI Responses, streaming, projection | a2a.py, acp.py, anthropic_messages.py, openai_responses.py, responses*.py, streaming.py, translator.py, projection.py | Implemented |
| mcp/ | MCP server | server.py | Implemented |
| sdk/ | Client SDK | client.py, errors.py, models.py | Implemented |
| abuse/ | Abuse controls | controls.py | Implemented |
| request_transform/ | Request transform pipeline | pipeline.py, canonical.py, compression.py, capability.py, etc. | Implemented |
| readiness/ | Readiness gate | gate.py | Implemented |
| utils/ | Logging, time | logging.py, time.py | Complete |

UNVERIFIED: exact function/class lists per file; run `grep -rn "def \|class " src/sabiroute` for complete symbol inventory (336 files, too large to inline). Key classes referenced in docs: `PostgresApiKeyStore`, `HealthRegistry`, `LatencyTracker`, `LiteLLMClient`, `EngineClient`, `Router`, `DeploymentHealth`.

---

# Section 12 — Configuration

## 12.1 .env variables
Provider API keys (OPENAI_API_KEY, ANTHROPIC_API_KEY, GROQ_API_KEY, etc.), SABIROUTE_ADMIN_KEY, DATABASE_URL, REDIS_URL, SABIROUTE_TEST_PG_URL, SABIROUTE_TEST_REDIS_URL, SABIROUTE_DOCS_ENABLED, SABIROUTE_MAX_REQUEST_BODY_BYTES, SABIROUTE_BIND_HOST, SABIROUTE_OTEL_ENABLED. UNVERIFIED: full list from `.env.example` (read blocked by deny rule in this session); see file directly.

## 12.2 config/config.yaml
Runtime catalog: models, deployments, aliases, capabilities, pricing, route policies (virtual models), combos (fallback chains), health cooldown settings.

## 12.3 config/combos/
Named fallback combos (ordered deployment lists): `reliable.yaml`.

## 12.4 config/policies/
`cost.yaml`, `fallback.yaml`, `health.yaml`, `limits.yaml`; `policies.example.yaml`.

## 12.5 config/routes/
`cheap.yaml`, `coding.yaml`, `fast.yaml`, `reasoning.yaml`, `research.yaml`, `ultimate.yaml`.

## 12.6 config/models/
18 provider YAML files: anthropic, cerebras, cloudflare, cohere, deepinfra, glm, google, groq, huggingface, kimi, minimax, moonshot, nvidia, openai, openrouter, pollination, qoder, qwen, together.

## 12.7 Feature flags
`context_intelligence.enabled=False` (mode=OBSERVE), `developer_output.enabled=False`, `lossy_enabled=False`, `cloud_account.enabled`, `billing.enabled`, `free_pool.enabled`, `queue.enabled`, semantic layer off by default, A2A hook off by default, `harness_plane.catalog_paths` default off.

---

# Section 13 — Decisions log

| ID | Decision | Why | Rejected | Status |
|---|---|---|---|---|
| D-01 | Two-product strategy (self-host + managed Cloud) | Amendment 2026-12-05 | Single product | Accepted |
| D-02 | Deterministic before ML | Telemetry first; ML needs data | ML-first routing | Accepted |
| D-03 | Passive health only | ADR 2026-10-11 | Active checker | Accepted |
| D-04 | ML gated behind Phase 13 dataset integrity | No invented labels/timestamps | Bypassing gates | Accepted (training_authorized false) |
| D-05 | SCIE owner-authorised full build 2026-12-16 | Additive | — | Accepted |
| D-06 | Three savings buckets never summed | Routing/cache/compression separate | Single summed metric | Accepted |
| D-07 | SabiCrew harness connect before memory | Owner accepted 2026-12-09 | — | Accepted |
| D-08 | Tool-bearing routes refused until D8 | Phase 77 | — | Accepted |
| D-09 | Model diversity ≠ provider diversity | — | — | Accepted |

Phase gate: Phase 13 training blocked until fresh read-only audit + human approval (open). SCIE: disabled by default (observe-only, accepted).

---

# Section 14 — Tradeoffs log

- Passive health: simpler, no scheduler; slower to detect outages (relies on real traffic failures).
- Deterministic scoring: explainable; can't learn from patterns (ML later).
- Vanilla JS frontend: zero build; manual DOM management.
- PostgreSQL+Redis: strong consistency + fast limits; two stores to operate.
- uv lockfile: reproducible; must not hand-edit.
- Default-off feature flags: safe rollout; features appear "incomplete".
- Fallback in API layer: simpler; less modular.
- In-memory trackers: fast; no restart persistence.

---

# Section 15 — Models

## 15.1 Model registry
- `config/config.yaml` is the runtime catalog (Phase 03 Complete).
- 14 provider aliases; 6 verified 2026-11-23.
- 6 route policies (Phase 04): cheap, coding, fast, reasoning, research, ultimate; `research` exercised live.
- Capabilities: chat, streaming, json, tool_use, long_context, vision (measured 2026-12-03 for 6 aliases).
- Pricing: declared per model; cost ranking disabled until prices declared (Phase 14).

## 15.2 Provider/model aliases
See `docs/capabilities.md`, `docs/providers.md`. Probe: `scripts/probe_provider_aliases.py`.

---

# Section 16 — Q&A (200 questions)

**Identity and purpose**
Q1: What is SabiRoute? → Open-source, self-hosted, local-first AI gateway; one OpenAI-compatible endpoint across providers (1.1).
Q2: Who is it for? → Developers using Chatbox, IDEs, Python apps, CLI tools, ML projects, coding agents.
Q3: What problem does it solve? → Collapses per-provider client config into one endpoint + one key (1.2).
Q4: What is it NOT? → Not a LiteLLM fork, not a provider, not an ML router yet, not a thin wrapper (1.4).
Q5: What does "Sabi" mean? → Nigerian Pidgin for "to know"/"to be skilled at".
Q6: Core invariant? → "SabiRoute decides. LiteLLM executes."
Q7: Is it production-ready? → Alpha (0.1.0); phases 00-20 foundation complete-ish; many default-off.
Q8: License? → MIT.
Q9: Author? → Olumide Oladosu.
Q10: Package name? → `sabiroute` (not `chef_gateway`).

**Architecture**
Q11: Responsibility boundary? → Section 3.1.
Q12: Full request flow? → Section 3.2.
Q13: Why LiteLLM? → Common interface across 100+ providers; execution engine, swappable.
Q14: Why FastAPI? → Async, OpenAPI docs, performance (verified in main.py).
Q15: Why PostgreSQL? → ACID, JSON, ecosystem; durable state.
Q16: Why Redis? → Fast, TTL, atomic ops; rate limits + scoring signals.
Q17: Why passive health? → ADR 2026-10-11 (Section 3.3).
Q18: Why deterministic before ML? → Telemetry first; ML needs data.
Q19: Can LiteLLM be swapped? → Yes; SabiRoute is the product, LiteLLM is execution engine.
Q20: Health hard constraint? → ML never routes to unhealthy deployment.

**Routing and fallback**
Q21: How does routing decide? → score = 0.7*success + 0.3*latency (6.1).
Q22: What is a cooldown? → After 3 failures, deployment cooled down; traffic flows to secondary; re-admitted after expiry.
Q23: How does fallback work? → named combos + loop in api/completions.py (6.3).
Q24: What is a capability? → Context window, tools, modalities a deployment supports.
Q25: What is a virtual model? → Route policy name mapping to candidate set (6.4-era; Phase 04).
Q26: Model diversity vs provider diversity? → Model unavailable ≠ route unavailable.
Q27: What is hedging? → Speculative requests for tail latency (Phase 53).
Q28: What is semantic caching? → Cache by semantic similarity (Phase 51, off by default).
Q29: What is traffic distillation? → Distill traffic for ML (Phase 52, training blocked).
Q30: What is SCIE? → Context Intelligence Engine: compression/recovery/savings (Section 6.21).

**Health monitoring**
Q31: Active checker? → No, passive only (6.2).
Q32: Why no active checker? → ADR 2026-10-11.
Q33: Cooldown threshold? → 3 failures.
Q34: Recovery? → Expired deadline re-admits.
Q35: Pinned absence? → tests/test_health.py:88-89.
Q36: Health endpoint? → /health, /health/ready.

**Authentication and keys**
Q37: Client vs admin? → Client keys for /v1/*; admin keys for /admin/*.
Q38: Key storage? → Digest-only.
Q39: Revocation? → Supported (Phase 09).
Q40: Admin key env? → SABIROUTE_ADMIN_KEY.
Q41: What if admin key unset? → 503 fail-closed.
Q42: Client key on admin endpoint? → Refused.
Q43: OIDC/SSO? → Phase 54 (Implemented).

**Budgets and rate limits**
Q44: How budgets work? → Caps enforced before routing (6.6).
Q45: Retry-After on rate limit? → Yes.
Q46: Retry-After on budget? → No.
Q47: Hard vs soft caps? → Budgets hard; rate limits windowed.
Q48: Config? → config/policies/limits.yaml, cost.yaml.

**Observability**
Q49: Metrics endpoints? → /admin/metrics, /admin/latency, /admin/usage, /admin/errors.
Q50: Latency tracking? → Per-deployment, in-memory.
Q51: Usage recording? → Per request, persisted to PG.
Q52: Error categorization? → Unit-tested only (live all 200s).
Q53: Trackers survive restart? → No (in-memory).
Q54: OTel? → Optional extra (Phase 28).

**Database and persistence**
Q55: PG tables? → Keys, spend, telemetry, migrations 0001-0006.
Q56: Migrations? → src/sabiroute/migrate.py.
Q57: Redis keys? → Rate limits, scoring signals (TTL max_signal_age_seconds).
Q58: Survives restart? → PG yes; Redis signals hydrate; in-memory trackers no.
Q59: Test PG URL? → SABIROUTE_TEST_PG_URL.
Q60: Test Redis URL? → SABIROUTE_TEST_REDIS_URL.

**Admin dashboard**
Q61: URL? → /admin/dashboard.
Q62: Auth? → Admin key; client keys refused.
Q63: Panels? → health, metrics, latency, errors, usage.
Q64: Console v2? → Merges health+latency into routing table.
Q65: a11y? → 14/14 tree (owner-accepted).
Q66: Tests? → 53.

**Security**
Q67: Redaction? → F-07 masks hf_, AIza, JWT.
Q68: CSP/HSTS? → F-13.
Q69: Trusted proxy? → F-10.
Q70: Key revocation on shutdown? → F-11 (SabiChat).
Q71: Bounded store pool? → F-12.
Q72: Open items? → F-01 rotation, F-02-06, external pen test.
Q73: Secret handling? → env vars, .env gitignored.
Q74: permissions.py? → 0 bytes (deliberate placeholder).

**SCIE**
Q75: What is SCIE? → Context Intelligence Engine (phases 64-77).
Q76: Default state? → Disabled (observe-only).
Q77: Savings buckets? → Three (routing, cache, compression), never summed.
Q78: Savings endpoint? → GET /admin/usage/savings.
Q79: Unknown price? → null.
Q80: Compression? → Deterministic compactors (JSON/log/terminal/diff).
Q81: CCR recovery? → Recovery store with ciphers/audit.
Q82: Per-route enablement? → Phase 77, owner-approved; tool-bearing routes refused until D8.
Q83: Developer output optimizer? → Phase 69, RTK not available.
Q84: MCP context optimizer? → Phase 70, MCP benchmark.
Q85: Planned waves? → D (71-73), E (74-75).

**SabiCrew**
Q86: What is SabiCrew? → Harness connector for OpenCode/Claude Code/Codex seats.
Q87: Seats? → Keys, budgets, capability gate, telemetry, per-seat ledger.
Q88: Supervisor? → Isolated homes, journal, undo.
Q89: OpenRig interop? → Phase 38.
Q90: Remote seats? → Local-only; --host refused.

**Memory**
Q91: Trust boundary? → ADR-001; poisoning defence.
Q92: Lifecycle? → Phase 34.
Q93: Cross-client? → Phase 35 (opt-in MVP).
Q94: Injection controls? → memory/injection.py.

**Cloud and billing**
Q95: Cloud account? → Phase 58, off by default, digest-only keys.
Q96: Billing? → Phase 59, USD-only, Paystack, off by default.
Q97: Wallets? → At-cost.
Q98: A2A hook? → Phase 56, off by default, review-gated.

**Free Pool**
Q99: What is Free Pool? → Shared hosted inference (gated behind Phase 20).
Q100: Abuse controls? → Token buckets, kill switch (Phase 60, off by default).
Q101: Catalogue? → free-pool-catalogue-v0.1-draft.json.

**Testing and evidence**
Q102: Suite count (2026-12-19)? → 4813 passed/2 failed/18 skipped.
Q103: Evidence vocabulary? → Complete/Implemented/In progress/Blocked/Planned.
Q104: Complete vs Implemented? → Complete needs live verification.
Q105: How to run? → pytest (tests/), pythonpath src.
Q106: Coverage? → 99% (5693 statements, 2026-12-03).
Q107: Lint? → ruff + mypy.
Q108: CI? → Green on main (Phase 19).

**Deployment**
Q109: Docker Compose? → 5 services (litellm, sabiroute, migrate, postgres, redis).
Q110: Proven E2E? → Phase 20 (2026-12-03).
Q111: Tailscale? → Loopback gate; tailnet attach UNVERIFIED.
Q112: Production gate? → Phase 61 (load drill + backup/restore, explicit-run).
Q113: Public exposure? → Gated behind owner review.

**Decisions and tradeoffs**
Q114: D-01? → Two-product strategy.
Q115: D-02? → Deterministic before ML.
Q116: D-03? → Passive health.
Q117: D-04? → ML gated.
Q118: D-06? → Three savings buckets never summed.
Q119: D-07? → SabiCrew before memory.
Q120: D-08? → Tool-bearing routes refused until D8.
Q121: D-09? → Model diversity ≠ provider diversity.

**Roadmap and status**
Q122: Phase count? → 00-77 (78 phases).
Q123: Highest completed? → 77 (SCIE-14) among completed.
Q124: Blocked phases? → 13.3 (ML training).
Q125: Owner-parallel? → 62, 63.
Q126: Planned? → 71-75.
Q127: In progress? → 02, 11, 13, 14, 16, 17, 50-? (varies).
Q128: Default-off features? → Many (SCIE, cloud, billing, free pool, queue, semantic, A2A).

**Miscellaneous**
Q129: Entry point? → `sabiroute` CLI / `sabiroute.main:app`.
Q130: API port? → 8000.
Q131: LiteLLM port? → 4000.
Q132: Dependency tool? → uv (not pip/conda).
Q133: Python version? → 3.11-3.13.
Q134: Git branch (SOT)? → main.
Q135: Dev branch? → feat/sabiroute-routing-foundation.
Q136: Secret handling? → env vars, .env gitignored.
Q137: Zero-byte placeholders? → CHANGELOG.md, Makefile, requirements.txt, security/permissions.py, docs/architecture.md, docs/troubleshooting.md.
Q138: Discrepancies? → Section 17.
Q139: Evidence standard? → implementation+tests+runtime+docs (CLAUDE.md §2).
Q140: Health pinned absence? → tests/test_health.py:88-89.
Q141: Package entry scripts? → sabiroute, sabicrew.
Q142: Build backend? → hatchling.
Q143: Test paths? → tests/, pythonpath src.
Q144: Ruff target? → py311, line-length 100.
Q145: Mypy? → strict, python 3.11.
Q146: Optional OTel extra? → yes.
Q147: Plugin? → sabicrew v0.1.0.
Q148: Web frontend? → vanilla JS, no build, served at /app/.
Q149: Admin dashboard? → /admin/dashboard.
Q150: Handbook SOT? → these two Markdown files.

---

test

SCIE (Context Intelligence Engine)

SabiCrew

Memory

Cloud and billing

Free Pool

Testing and evidence

Deployment

Decisions and tradeoffs
Q151: What is D-01? : Two-product strategy.
Q152: What is D-02? : Deterministic before ML.

Roadmap and status
Q166: How many phases? : 78 (00-77).
Q167: How many are Complete? : ~20.

Miscellaneous
Q176: What is the git branch? : main (SOT).
Q177: Can I merge the dev branch? : No.


**SCIE (Context Intelligence Engine)**

**SabiCrew (continued)**

**Memory (continued)**

**Cloud and billing (continued)**

**Free Pool (continued)**

**Testing and evidence (continued)**

**Deployment (continued)**

**Decisions and tradeoffs (continued)**
Q153: What is D-03? : Passive health only (ADR 2026-10-11); no active checker.
Q154: What is D-04? : ML gated behind Phase 13 dataset integrity; training_authorized false.
Q155: What is D-05? : SCIE owner-authorised full build 2026-12-16; additive to 00-63.
Q156: What is D-06? : Three savings buckets never summed.
Q157: What is D-07? : SabiCrew harness connect before memory (accepted 2026-12-09).
Q158: What is D-08? : Tool-bearing routes refused until D8 decision.
Q159: What is D-09? : Model diversity != provider diversity.
Q160: Why passive health over active? : Active checker would block async, bypass telemetry/budgets, spend provider budget.
Q161: Why deterministic before ML? : Telemetry first; ML needs data; no ML merely because project is AI.
Q162: Why YAML over database config? : Diffable, version-controllable, human-readable.
Q163: Why vanilla JS over SPA? : Zero build step, fast iteration.
Q164: Why PostgreSQL + Redis? : ACID durability + fast limits; two stores to operate.
Q165: Why uv over pip? : Fast, lockfile discipline, reproducible.

**Roadmap and status (continued)**
Q168: How many are Implemented? : ~40 (11, 14, 16, 21, 23-28, 30-61, etc.).
Q169: How many are Planned? : 5 (71-75).
Q170: What is blocked? : Phase 13 (ML training), Phase 02 (provider accounts/money).
Q171: What is owner-gated? : Phase 62-63, D2 strategy, pen test, credential rotation.
Q172: What is next? : P0 (status, compatibility, compliance), P1 (onboarding, keys, console, billing).
Q173: What is the product strategy file? : SabiRoute_Product_Strategy_AND_Build_Spec_2026-12-18.md.
Q174: What are the retention hooks? : 5-min first call, explainability, verified savings, accumulated state.
Q175: What is the SOT? : These two Markdown files (handbook + master guide).

**Miscellaneous (continued)**
Q178: What is the entry point? : sabiroute = sabiroute.main:main; uvicorn sabiroute.main:app.
Q179: What is the package name? : sabiroute (not chef_gateway).
Q180: What is .env handling? : .env is gitignored; secrets in env vars; never commit.
Q181: What is the dependency tool? : uv only (CLAUDE.md section 8).
Q182: What is the lockfile? : uv.lock (do not hand-edit).
Q183: What is the ruff config? : line-length 100, target py311, select E/F/I/B/UP.
Q184: What is the mypy config? : strict, python 3.11, ignore_missing_imports.
Q185: What is the test config? : tests/, pythonpath=[src], asyncio_mode=auto.
Q186: What is the build backend? : hatchling.
Q187: What is the harness plugin? : sabiroute.harness_plugins -> sabicrew.
Q188: What are the CLI entry points? : sabiroute (setup/bind), sabicrew (harness).
Q189: What is the protected paths? : .env, uv.lock, .github/**, .mcp.json, .claude/**, .playwright-cli/**, brag-output/**, reports/provider_verification.json.
Q190: What is the 0-byte placeholders? : CHANGELOG.md, Makefile, requirements.txt, security/permissions.py, docs/architecture.md, docs/troubleshooting.md.
Q191: What is the OFFICIAL mobilization order? : OFFICIAL_SABIROUTE_ENGINEERING_TEAM_MOBILIZATION_ORDER.md (71041 bytes).
Q192: What is the SabiRoute-README-draft.md? : README draft (18480 bytes).
Q193: What is the media library? : SabiRoute-Media-Library-v3.0 (diagrams, animations, frames).
Q194: What is the SCIE folder? : SCIE/ (spec, plans, artifacts, README).
Q195: What is the reports folder? : reports/ (phase evidence, audit logs).
Q196: What is the artifacts folder? : artifacts/ (phase evidence artifacts).
Q197: What is the docs folder? : docs/ (documentation, planning, phase records).
Q198: What is the config folder? : config/ (model registry, combos, policies, routes, models).
Q199: What is the scripts folder? : scripts/ (probes, benchmarks, checks, 42 entries).
Q200: Where are the two SOTs? : Repo root: SabiRoute_LiteLLM_Build_Handbook.md, SabiRoute_Real-Time_Master_Guide.md.
# Section 17 — Discrepancies found (docs vs code; code wins)

1. Package name `chef_gateway` → actual `sabiroute` (pyproject.toml).
2. `routing/fallback.py` and `providers/healthcheck.py` referenced in old docs but don't exist; fallback lives in `api/completions.py`. Absence pinned by `tests/test_health.py:88-89`.
3. ML modules (`classifier.py`, `scorer.py`, `selector.py`, `intelligent.py`) are Phase 13 placeholders (NotImplementedError), not implemented.
4. Old guide said "Docker is not the active service path"; `docker-compose.yml` exists with all services; Phase 20 Complete.
5. Old IDE examples used port 20128; actual API port is 8000.
6. Prisma import failure noted in old guide; no prisma in pyproject.toml (re-verify).
7. `security/permissions.py` is 0 bytes (deliberate placeholder).
8. No `FallbackEngine` class anywhere in tree.
9. Old docs described `security/`, `intelligence/`, `routing/` as empty; they contain substantial code.
10. README phase count vs docs: phase statuses reconciled 2026-12-11; 45-61 capped at Implemented (not Complete) due to default-off/stub/env-gated evidence.
11. SCIE phase numbering: 76/77 appear after 70 in PHASE_MAP (not sequential 71-75 in table order) — cosmetic doc ordering only.
12. Suite count figures vary by date (866/10 → 4813/2/18); quote with date.

---

# Section 18 — Evidence summary (per phase)

For each phase 00-77, evidence types: tests (suite), live runs (artifacts/), CI (hosted Actions), deployed (Phase 17/20). Missing for "Complete": live verification for Implemented phases (02, 11, 13, 14, 16, 17, 21, 23-28, 30-61, 71-75). Default-off/stub/env-gated: 45-61 (per QA-08), SCIE (disabled by default), cloud/billing/free pool/queue/semantic/A2A (default off). UNVERIFIED: many phase records cited as "not present in this repository" (per README notes).
