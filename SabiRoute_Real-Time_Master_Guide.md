# SabiRoute — Real-Time Master Guide (Markdown Source of Truth)

Converted from `SabiRoute_Real-Time_Master_Guide_UPDATED_2026-10-26.pages`. Markdown is the SOT.
Cross-reference: `SabiRoute_LiteLLM_Build_Handbook.md` (build SOT).

> **Reading rule:** Code wins over docs. Mark unverifiable items "UNVERIFIED" with a one-line reason.

---

# Section 1 — Quick start

1. Install uv: `curl -LsSf https://astral.sh/uv/install.sh | sh`
2. Clone repo, `cd` into it.
3. `uv sync` (creates `.venv`).
4. Copy `.env.example` → `.env` (if present), fill provider keys and SABIROUTE_ADMIN_KEY.
5. Ensure PostgreSQL + Redis running (or `docker compose up -d postgres redis`).
6. Run migrations: `./.venv/bin/python -m sabiroute.migrate` (UNVERIFIED exact command; see migrate.py).
7. Start LiteLLM: `litellm --config litellm-test.yaml --port 4000` (or compose).
8. Start SabiRoute: `./.venv/bin/uvicorn sabiroute.main:app --host 127.0.0.1 --port 8000`.
9. Test: `curl -s http://127.0.0.1:8000/v1/chat/completions -H "Authorization: Bearer $CLIENT_KEY" -d '{"model":"auto","messages":[{"role":"user","content":"hi"}]}'`.

---

# Section 2 — Configuration

## 2.1 .env
Provider API keys (OPENAI_API_KEY, ANTHROPIC_API_KEY, GROQ_API_KEY, etc.), SABIROUTE_ADMIN_KEY, DATABASE_URL, REDIS_URL, SABIROUTE_TEST_PG_URL, SABIROUTE_TEST_REDIS_URL, SABIROUTE_DOCS_ENABLED, SABIROUTE_MAX_REQUEST_BODY_BYTES, SABIROUTE_BIND_HOST, SABIROUTE_OTEL_ENABLED. UNVERIFIED: full list (`.env.example` read blocked by deny rule in this session); read file directly.

## 2.2 config/config.yaml
Runtime catalog: models, deployments, aliases, capabilities, pricing, route policies (virtual models), combos (fallback chains), health cooldown settings.

## 2.3 config/combos/
Named fallback combos (ordered deployment lists): `reliable.yaml`.

## 2.4 config/policies/
`cost.yaml`, `fallback.yaml`, `health.yaml`, `limits.yaml`; `policies.example.yaml`.

## 2.5 config/routes/
`cheap.yaml`, `coding.yaml`, `fast.yaml`, `reasoning.yaml`, `research.yaml`, `ultimate.yaml`.

## 2.6 config/models/
18 provider YAML files: anthropic, cerebras, cloudflare, cohere, deepinfra, glm, google, groq, huggingface, kimi, minimax, moonshot, nvidia, openai, openrouter, pollination, qoder, qwen, together.

## 2.7 Feature flags
`context_intelligence.enabled=False` (mode=OBSERVE), `developer_output.enabled=False`, `lossy_enabled=False`, `cloud_account.enabled`, `billing.enabled`, `free_pool.enabled`, `queue.enabled`, semantic layer off by default, A2A hook off by default, `harness_plane.catalog_paths` default off.

## 2.8 Remote access (Phase 16)
Loopback-only bind enforced in `config/remote_access.py` and wired into `sabiroute` CLI entry point. Tailnet attach via `tailscale serve` (runbook `docs/remote-access.md`). Posture check: `scripts/phase16_remote_access_check.py`.

---

# Section 3 — Operations

## 3.1 Health endpoints
- `/health` — liveness.
- `/health/ready` — readiness (bare verdict to anonymous callers; component names not disclosed, F-08). Cached 5s (F-09).

## 3.2 Admin endpoints (require admin key)
- `/admin/health`, `/admin/metrics`, `/admin/latency`, `/admin/errors`, `/admin/usage`, `/admin/dashboard`, `/admin/usage/savings`.

## 3.3 Admin dashboard
- URL: `/admin/dashboard`. Key prompt on load; wrong key → 401 with zero rows; correct key populates all panels.
- Console v2 merges health+latency into routing table; flat ribbon + display-size verdict; dark-only orbit field.

## 3.4 Observability
- Live-provider telemetry verified 2026-11-23: metrics, per-deployment latency, usage read back from admin endpoints.
- Caveat: all three calls returned HTTP 200, so live failure categorisation never triggered (unit-tested only). Trackers in-memory (no restart persistence).

## 3.5 Cooldown behavior
- Passive cooldown trips at 3 failures; deployment stops being attempted while traffic flows to secondary; expired deadline re-admits it.

---

# Section 4 — Routing (runtime view)

## 4.1 Decision order
capability eligibility → health eligibility → policy → routing score → ML optimization (ML gated).

## 4.2 Score formula
`score = 0.7 * success_rate + 0.3 * latency_normalized`.

## 4.3 Fallback
- Retry/fallback loop in `api/completions.py`.
- Named combos in `config/combos/`.
- Real 429 drove real fallback 2026-11-23 (OpenAI → NVIDIA NIM, 2.48s).

## 4.4 Health (hard constraint)
- Passive cooldown only (ADR 2026-10-11). No active checker. `tests/test_health.py:88-89` pins absence.

## 4.5 Capabilities
- chat evidenced for 6 deployments; streaming/json/tool_use/long_context/vision measured 2026-12-03 for 6 aliases.
- Unknown capabilities never treated as verified support.

## 4.6 Model diversity ≠ provider diversity
Model unavailable ≠ route unavailable.

---

# Section 5 — SCIE operations

- Phases 64-77. Owner-authorised full build 2026-12-16. Additive to 00-63.
- Disabled by default (`context_intelligence.enabled=False`, mode=OBSERVE).
- Completed: 64-70, 76-77. Planned: 71-75.
- Modules: `context_intelligence/` (api, cache, codebase, compression, developer_output, mcp, recovery, retrieval, telemetry).
- Savings ledger: three buckets (routing, cache, compression) never summed; `GET /admin/usage/savings`; unknown price → null.
- Per-route enablement (77): owner-approved; tool-bearing routes refused until D8.
- To enable: set `context_intelligence.enabled=True` in config; restart. UNVERIFIED exact config key path.

---

# Section 6 — Phase coverage (runtime/ops perspective)

All 78 phases (00-77) as in Build Handbook Section 5, but from run/configure/verify/troubleshoot angle. Summary table:

| # | Focus | Status | How to verify |
|---:|---|---|---|
| 00 | Config/validation/app factory | Complete | suite green |
| 01 | Gateway non-stream+stream | Complete | curl /v1/chat/completions |
| 02 | Provider expansion | In progress | `scripts/probe_provider_aliases.py` |
| 03 | Model registry | Complete | config/config.yaml loads |
| 04 | Virtual models | Complete | 6 route policies at startup |
| 05 | Fallback | Complete | real 429 → fallback |
| 06 | Health/cooldown | Complete | cooldown at 3 failures |
| 07 | Observability | Complete | /admin/metrics etc. |
| 08 | PostgreSQL | Complete | migrations 0001-0006 |
| 09 | Auth/keys | Complete | issue/revoke key |
| 10 | Budgets/rate limits | Complete | 429 + Retry-After |
| 11 | Capability routing | Implemented | docs/capabilities.md |
| 12 | Scoring | Complete | Redis signal keys |
| 13 | ML (gated) | In progress | training_authorized false |
| 14 | Benchmarking | Implemented | scripts/benchmark.py |
| 15 | Admin dashboard | Complete | /admin/dashboard browser |
| 16 | Remote access | Implemented | posture check script |
| 17 | Security | In progress | scans + tests |
| 18 | Testing | Complete | pytest suite |
| 19 | CI/CD | Complete | Actions green |
| 20 | Production arch | Complete | Compose E2E |
| 21-63 | (see Build Handbook) | Implemented/Accepted | per phase |
| 64-70,76-77 | SCIE waves A/B/C | Complete | tests per phase |
| 71-75 | SCIE waves D/E | Planned | — |

---

# Section 7 — Every folder and file in project root

Same table as Build Handbook Section 10 (all top-level entries). See Build Handbook §10 for the full listing. Key operational notes:
- 0-byte placeholders: CHANGELOG.md, Makefile, requirements.txt, security/permissions.py, docs/architecture.md, docs/troubleshooting.md — do not fill until their phase.
- Protected paths: `.env`, `uv.lock`, `.github/**`, `.mcp.json`, `.claude/**`, `.playwright-cli/**`, `brag-output/**`, `reports/provider_verification.json` — never commit/modify.

---

# Section 8 — Every module in src/sabiroute/

Same inventory as Build Handbook §11. Operational notes:
- Entry point: `sabiroute = "sabiroute.main:main"`; run via `uvicorn sabiroute.main:app`.
- CLI: `sabiroute` (setup/bind), `sabicrew` (harness).
- 336 .py files under src/sabiroute.

---

# Section 9 — Testing and verification

## 9.1 How to run
- `uv sync` then `./.venv/bin/pytest` (tests/, pythonpath src, asyncio auto).
- With PG: set `SABIROUTE_TEST_PG_URL`, re-run (870/6).
- With PG+Redis: also set `SABIROUTE_TEST_REDIS_URL` (875/1).
- Lint: `ruff check .`; types: `mypy src/`.
- Frontend: `node --check web/**/*.js`.

## 9.2 Live-path evidence
- Provider failure/fallback/cooldown/telemetry verified 2026-11-23 (artifacts/sprint-4/).
- Admin dashboard browser-verified 2026-11-23 + a11y 2026-12-03 + live re-verify 2026-12-19 (19/19).
- Compose E2E 2026-12-03.

## 9.3 Suite counts (dated)
- 2026-12-19 (`75abf3a`): 4813 passed / 2 failed / 18 skipped (192s). 2 failures = harness pin drift (2.1.350 vs 2.1.347), not product.
- 2026-12-03: 1642 passed / 1 skipped (PG+Redis live); 99% coverage.

---

# Section 10 — Troubleshooting

- **LiteLLM down** → every route fails as `transport`. Check :4000 reachable.
- **Missing admin key** → endpoints fail closed 503. Set SABIROUTE_ADMIN_KEY.
- **Wrong client key** → 401.
- **Harness pin drift** → test_harness_conformance_r2b.py fails; not product failure.
- **Stale browser cache** → reload with cache bypass; grep disk truth.
- **Provider money-blocked** → alias returns empty; check docs/capabilities.md.
- **Cooldown stuck** → wait for expiry; check health endpoint.
- **Budget exhausted** → 429 without Retry-After.
- **Rate limited** → 429 with Retry-After.
- **DB connection** → check DATABASE_URL, migrations run.
- **Redis connection** → check REDIS_URL; signals degrade to in-memory.
- **Port conflict** → 8000/4000 in use; change bind or kill process.
- **Dashboard 503** → admin secret unconfigured.
- **SCIE disabled** → set context_intelligence.enabled (UNVERIFIED exact path).

---


- **Provider 401** : invalid API key; check env var and restart.
- **Provider 429** : rate limited by upstream; check quota.
- **Provider 500** : upstream error; check provider status page.
- **Provider timeout** : increase timeout in config/models/*.yaml.
- **Model not found** : check model registry and capabilities.md.
- **Combo not found** : check config/combos/*.yaml.
- **Route policy missing** : check config/routes/*.yaml.
- **Fallback loop** : check fallback.yaml policy; ensure chain terminates.
- **Health cooldown** : wait for expiry; check health endpoint.
- **Scoring stale** : check telemetry; recompute scores.
- **Budget not tracking** : check cost.yaml and PostgreSQL connection.
- **Rate limit not tracking** : check Redis connection; degrades to in-memory.
- **Telemetry missing** : check PostgreSQL connection and migrations.
- **Dashboard blank** : check admin key; check browser console.
- **Dashboard 403** : client key used; use admin key.
- **SCIE not compressing** : check enabled flag and mode (observe vs active).
- **SCIE savings null** : unknown price; check pricing profiles.
- **CCR recovery fail** : check recovery store TTL and encryption key.
- **Memory poisoning blocked** : expected; check trust boundary config.
- **Memory not retrieving** : check retrieval config and trust filtering.

- **Seat not starting** : check sabicrew config and harness plugin.
- **Seat remote refused** : --host not supported; run SabiRoute on that host.
- **Tool firewall blocking** : check policy in config/policies/firewall.yaml.
- **Free pool empty** : check registry/free/ catalogue and ToS status.
- **Free pool kill switch** : check free_pool.enabled and kill switch state.
- **Migration failed** : check DATABASE_URL and migration files.
- **Docker build fail** : check Dockerfile and .dockerignore.
- **Docker compose fail** : check docker-compose.yml and env vars.
- **Tailscale posture fail** : run scripts/phase16_remote_access_check.py.
- **CORS error** : check trusted proxy and origin config.
- **CSP violation** : check security headers config (F-13).
- **HSTS missing** : check security headers config.
- **Secret in logs** : check redaction config (F-07).
- **Credential rotation** : use credential-rotation-runbook-2026-12-17.md.
- **Backup failed** : check Phase 61 drill runbook.
- **Restore failed** : check Phase 61 drill runbook.
- **Load test failed** : check D04c runbook.
- **CI failing** : run ruff + mypy + pytest locally.
- **Lint failing** : ruff check . ; fix violations.
- **Type check failing** : mypy src/ ; fix type errors.
- **Frontend lint failing** : node --check web/**/*.js.
- **Test collection error** : check conftest.py and pythonpath.
- **Async test failing** : check asyncio_mode=auto in pytest.ini.
- **DB test skipped** : set SABIROUTE_TEST_PG_URL env var.
- **Redis test skipped** : set SABIROUTE_TEST_REDIS_URL env var.
- **Coverage below 99%** : check test coverage and add tests.
- **Provider alias empty** : check docs/capabilities.md and provider config.
- **Model onboarding failed** : check capability metadata and registry.
- **Semantic cache miss** : check cache config and TTL.
- **Hedged request duplicate** : check hedging config and timeout.
- **Tenant RBAC denied** : check RBAC config and role assignment.
- **SSO login failed** : check SSO config and provider.
- **Billing checkout failed** : check Paystack config and webhook.
- **Wallet balance wrong** : check double-entry ledger and reconciliation.
- **A2A payment failed** : check A2A hook config and review gate.
- **Port conflict** : 8000/4000 in use; change bind or kill process.
- **LiteLLM down** : every route fails as transport. Check :4000 reachable.
- **Missing admin key** : endpoints fail closed 503. Set SABIROUTE_ADMIN_KEY.
- **Wrong client key** : 401.
- **Harness pin drift** : test_harness_conformance_r2b.py fails; not product failure.
- **Stale browser cache** : reload with cache bypass; grep disk truth.
- **Provider money-blocked** : alias returns empty; check docs/capabilities.md.
- **Cooldown stuck** : wait for expiry; check health endpoint.
- **Budget exhausted** : 429 without Retry-After.
- **Rate limited** : 429 with Retry-After.
- **DB connection** : check DATABASE_URL, migrations run.
- **Redis connection** : check REDIS_URL; signals degrade to in-memory.
- **Dashboard 503** : admin secret unconfigured.
- **SCIE disabled** : set context_intelligence.enabled (UNVERIFIED exact path).
# Section 11 — Deployment

## 11.1 Local (Compose)
- `docker compose up` brings litellm + postgres + redis + migrate + sabiroute. Proven E2E 2026-12-03.

## 11.2 Remote (Tailscale)
- Loopback bind gate at CLI (ADR-010). Tailnet attach UNVERIFIED (posture 3/5 on 2026-12-19).

## 11.3 Production
- Phase 20 Complete (local Compose proven). Public exposure gated behind owner review.
- Phase 61 production-readiness gate: load drill + backup/restore drill (explicit-run only).

## 11.4 Security checklist
- Rotate credentials (F-01 open).
- Trusted proxy config.
- CSP/HSTS verified (F-13).
- Redaction verified (F-07).
- External pen test pending.

---

# Section 12 — Q&A (60 questions, ops perspective)

Q1: How do I start SabiRoute? → Section 1.
Q2: What port? → 8000 (SabiRoute), 4000 (LiteLLM).
Q3: Admin dashboard URL? → /admin/dashboard.
Q4: Admin auth? → admin key; client keys refused.
Q5: Health checker active? → No, passive cooldown.
Q6: Is ML live? → No, gated.
Q7: SCIE default? → Disabled, observe-only.
Q8: Savings buckets? → Three, never summed.
Q9: Test count? → 4813/2/18 (2026-12-19).
Q10: Coverage? → 99%.
Q11: CI? → Green.
Q12: Docker proven? → Yes, Phase 20.
Q13: Remote access? → Loopback gate; tailnet UNVERIFIED.
Q14: Dependency tool? → uv.
Q15: Git branch? → main SOT.
Q16: Secret handling? → env vars, .env gitignored.
Q17: Port 20128? → Old doc; actual 8000.
Q18: Package name? → sabiroute.
Q19: Fallback? → named combos + loop in api/completions.py.
Q20: Scoring? → 0.7*success + 0.3*latency.
Q21: How to run tests? → Section 9.1.
Q22: How to enable SCIE? → Section 5.
Q23: How to read telemetry? → /admin/* endpoints.
Q24: How to verify provider? → scripts/probe_provider_aliases.py.
Q25: How to run benchmark? → scripts/benchmark.py.
Q26: Cooldown stuck? → wait expiry; check /health.
Q27: Budget exhausted? → 429 no Retry-After.
Q28: Rate limited? → 429 with Retry-After.
Q29: DB connection issue? → check DATABASE_URL + migrations.
Q30: Redis issue? → check REDIS_URL; degrades to in-memory.
Q31: Dashboard 503? → admin secret unconfigured.
Q32: Port conflict? → change bind or kill process.
Q33: LiteLLM down? → routes fail as transport; check :4000.
Q34: Stale browser cache? → reload with bypass.
Q35: Provider money-blocked? → alias empty; check capabilities.md.
Q36: What is a combo? → named fallback chain in config/combos/.
Q37: What is a virtual model? → route policy name.
Q38: How to add a provider? → config/models/*.yaml + registry.
Q39: How to add a route policy? → config/routes/*.yaml.
Q40: How to configure budgets? → config/policies/cost.yaml, limits.yaml.
Q41: How to configure health? → config/policies/health.yaml.
Q42: How to configure fallback? → config/policies/fallback.yaml.
Q43: How to run migrations? → sabiroute.migrate (UNVERIFIED exact).
Q44: How to run in Docker? → docker compose up.
Q45: How to deploy to Tailscale? → runbook docs/remote-access.md.
Q46: How to check posture? → scripts/phase16_remote_access_check.py.
Q47: How to run CI locally? → ruff + mypy + pytest.
Q48: How to check coverage? → pytest-cov.
Q49: How to lint frontend? → node --check.
Q50: How to verify a11y? → artifacts/dashboard-expansion/.
Q51: How to rotate keys? → UNVERIFIED runbook (credential-rotation-runbook-2026-12-17.md).
Q52: How to back up? → Phase 61 drill (explicit-run).
Q53: How to restore? → Phase 61 drill.
Q54: How to load test? → D04c runbook.
Q55: How to read savings? → GET /admin/usage/savings.
Q56: How to enable a SCIE route? → per-route enablement (Phase 77).
Q57: How to troubleshoot SCIE? → Section 10.
Q58: How to check phase status? → README phase table.
Q59: How to find discrepancies? → Build Handbook §17.
Q60: Where is SOT? → these two Markdown files.

---

# Section 12b — Additional Q&A (Q61–Q150)

Q61: What Python versions? → 3.11–3.13 (`requires-python >=3.11,<3.14`).
Q62: What build backend? → hatchling.
Q63: What entry scripts? → `sabiroute`, `sabicrew`.
Q64: Harness plugin entry point? → `sabiroute.harness_plugins` → sabicrew.
Q65: Test paths? → `tests/`, `pythonpath = ["src"]`, `asyncio_mode = "auto"`.
Q66: Ruff config? → line-length 100, target py311, select E/F/I/B/UP.
Q67: Mypy config? → strict, python 3.11, ignore_missing_imports.
Q68: OTel? → optional extra `otel` + dev group.
Q69: What is a deployment? → A provider/model endpoint entry in config.yaml.
Q70: What is an alias? → Friendly model name mapping to deployments.
Q71: What is a provider? → Upstream API (OpenAI, Groq, Anthropic...).
Q72: How many providers configured? → 18 model YAMLs; 14 aliases; 6 verified.
Q73: What is a route policy? → Virtual model rules (cheap, coding, fast, reasoning, research, ultimate).
Q74: What is a combo? → Named ordered fallback list.
Q75: What is a signal? → Success/latency observation persisted to Redis.
Q76: Signal TTL? → `max_signal_age_seconds`.
Q77: Minimum samples? → `minimum_samples` gate for scoring.
Q78: Score weights? → 0.7 success, 0.3 latency.
Q79: Cooldown threshold? → 3 failures.
Q80: What fails closed? → Streaming fallback (Phase 41).
Q81: What is the Free Pool? → Shared hosted inference, gated behind Phase 20.
Q82: What is SabiChat? → Backend + zero-build frontend at /app/.
Q83: What is SabiCrew? → Harness connector for coding seats.
Q84: What is a seat? → An agent instance with keys, budgets, telemetry, ledger.
Q85: What is the supervisor? → Manages isolated homes, journal, undo.
Q86: What is OpenRig interop? → Phase 38 team orchestration integration.
Q87: Can seats be remote? → No; `--host` refused `remote_seats_unsupported`.
Q88: What is the memory trust boundary? → ADR-001 controls for untrusted memory.
Q89: What is cross-client memory? → Phase 35 opt-in MVP.
Q90: What is the tool-call firewall? → Controlled MCP proxy (Phase 40).
Q91: What is the outcome capture API? → Phase 42 records request outcomes.
Q92: What is shadow evaluation? → Phase 43 synthetic-only eval.
Q93: What is the durable offline queue? → Phase 44 queued requests survive outages.
Q94: What is the engine contract? → EngineClient protocol, LiteLLM default (Phase 57).
Q95: What is the cloud account plane? → BYOK/aggregator/credits, digest-only keys (Phase 58, off).
Q96: What is billing? → USD price, at-cost wallets, Paystack (Phase 59, off).
Q97: What are reseller margins? → Phase 56 margin logic.
Q98: What is the A2A hook? → Agent-to-agent payments (Phase 56, off, review-gated).
Q99: What are hedged requests? → Speculative duplicate requests for tail latency (Phase 53).
Q100: What is the batch scheduler? → Unified job scheduling (Phase 55, off unless queue.enabled).
Q101: What is tenant RBAC/SSO? → Phase 54 enterprise controls.
Q102: What is the compliance pack? → Phase 54 audit/compliance artifacts.
Q103: What is auto model onboarding? → Phase 50 capability metadata discovery.
Q104: What is semantic caching? → Phase 51 similarity cache, off by default.
Q105: What is traffic distillation? → Phase 52 ML data distillation, training blocked.
Q106: What is the production-readiness gate? → Phase 61 load + backup/restore drills.
Q107: What are MCP packs? → Phase 62 capability packs (owner-parallel).
Q108: What is the TS client? → Phase 63 route packs + TypeScript client (owner-parallel).
Q109: What is SCIE? → Context Intelligence Engine (64-77).
Q110: What does SCIE compress? → JSON/log/terminal/diff content deterministically.
Q111: What is CCR? → Compression Content Recovery (recovery store).
Q112: What is the savings ledger? → Three buckets (routing/cache/compression), never summed.
Q113: What is per-route enablement? → Phase 77 owner-approved route gating.
Q114: What is the developer output optimizer? → Phase 69 local dev-command output compaction.
Q115: What is the MCP context optimizer? → Phase 70 MCP tool index/projection.
Q116: What is query-aware retrieval? → Phase 71 (planned).
Q117: What is codebase intelligence? → Phase 72 (planned).
Q118: What is conversation context management? → Phase 73 (planned).
Q119: What is the semantic compression backend? → Phase 74 (planned, LLMLingua-2 optional).
Q120: What is the cloud optimization control plane? → Phase 75 (planned).
Q121: Why is SCIE disabled by default? → Safety; observe-only mode until enabled.
Q122: How to measure savings? → GET /admin/usage/savings.
Q123: Unknown price behavior? → Savings reported as null, not guessed.
Q124: What is the admin key format? → Digest-only stored; set via env `SABIROUTE_ADMIN_KEY`.
Q125: What is a client key? → Consumer key for /v1/* endpoints.
Q126: Can a client key read /admin? → No, refused.
Q127: What happens if admin key unset? → /admin fails closed 503.
Q128: What is F-01? → Credential rotation (open).
Q129: What are F-02..F-06? → .github protected findings (open).
Q130: What is F-07? → Redaction of hf_, AIza, JWT.
Q131: What is F-08? → Bare /health/ready verdict.
Q132: What is F-09? → 5s readiness cache.
Q133: What is F-10? → Trusted-proxy IP resolution.
Q134: What is F-11? → SabiChat service-key revocation on shutdown.
Q135: What is F-12? → Bounded store thread pool.
Q136: What is F-13? → CSP/X-Content-Type-Options/HSTS.
Q137: Is an external pen test done? → No, pending.
Q138: What is the tenant isolation test? → Real PG tenant-isolation control (T1).
Q139: What is a disposable Redis? → Temporary Redis with persistence disabled for tests.
Q140: Why 2 failed tests on 2026-12-19? → Harness pin drift (2.1.350 vs 2.1.347), not product.
Q141: Why 18 skipped? → 17 env-gated PG/Redis + 1 ledger instantiation.
Q142: Baseline suite? → 4402 collected (reconciled 2026-12-16); 4813 passed later (2026-12-19).
Q143: Is 4353 reproducible? → No (audit figure does not reproduce).
Q144: Where is phase evidence? → artifacts/ and docs/phase*.md.
Q145: Where is the master handoff? → OFFICIAL_SABIROUTE_ENGINEERING_TEAM_MOBILIZATION_ORDER.md.
Q146: Is main the SOT? → Yes (stamped 2026-12-13).
Q147: What is the authoritative dev branch? → feat/sabiroute-routing-foundation.
Q148: Is that branch in sync? → No, diverged from origin (re-verified 2026-11-04).
Q149: Can I merge to fix divergence? → No, requires owner authorization.
Q150: Where are the two SOTs? → repo root: SabiRoute_LiteLLM_Build_Handbook.md, SabiRoute_Real-Time_Master_Guide.md.

---

# Section 12c — Per-phase runtime notes (00-77)

Same 78 phases as Build Handbook §5. Runtime view:
- **00-01:** run `uvicorn sabiroute.main:app`; curl `/v1/chat/completions`.
- **02:** probe aliases; a set credential is not a working alias.
- **03-04:** edit `config/config.yaml` / `config/routes/*.yaml`; restart validates.
- **05-06:** observe fallback and cooldown in logs; `/health`.
- **07:** read `/admin/metrics`, `/admin/latency`, `/admin/usage`, `/admin/errors`.
- **08-09:** run migrations; issue/revoke keys.
- **10:** expect 429+Retry-After (rate) vs 429 (budget).
- **11-12:** capability declarations; Redis signal keys with TTL.
- **13:** ML gated; placeholders raise NotImplementedError.
- **14:** `scripts/benchmark.py` (SYNTHETIC default).
- **15:** open `/admin/dashboard` in browser with admin key.
- **16:** bind loopback; tailscale serve; posture check.
- **17:** security headers, redaction, trusted proxy.
- **18-19:** pytest, ruff, mypy; CI.
- **20:** `docker compose up`; verify all five services.
- **21-63:** feature flags default off for most; enable per config.
- **64-70,76-77:** SCIE disabled by default; enable `context_intelligence.enabled`.
- **71-75:** planned; no runtime yet.

---

# Section 13 — Discrepancies found

Same as Build Handbook §17 (12 items). Code wins.

---

# Section 14 — Evidence summary

Evidence exists as: tests (suite counts), live runs (artifacts/), CI (hosted Actions), deployed verification (Phase 17/20 records). Missing for "Complete": live verification for Implemented phases and SCIE Waves D/E (71-75). UNVERIFIED: many phase records cited as "not present in this repository".
