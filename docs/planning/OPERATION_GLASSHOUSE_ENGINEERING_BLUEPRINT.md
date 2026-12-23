# Operation Glasshouse — Engineering Blueprint (DRAFT)

**Operation:** Operation Glasshouse — SabiRoute Multi-Provider Aggregation, Cloud Account Plane & Commercial Architecture.
**Status:** DRAFT engineering blueprint for coding agents. It is **not** an accepted scope spec, assigns **no** phase number, enables **no** flag and authorises **no** implementation. Every slice still needs its own Accepted scope spec in `docs/planning/APPROVALS.md` before code (D13 §7 rule 3; AR-OD-A9).
**Date:** 2026-12-22 (draft date) · **Owner:** SabiRoute owner.
**Repo snapshot taken before writing this file:** branch `feat/operation-compass-c0-source-typing` (the branch was created for C0 under the old "Operation Compass" name; the scope is Glasshouse), HEAD `e3c0730d1440873dcce1018a596359be0a3d52ee` (`feat(c0): source typing metadata and off-by-default source filter`), parent `d69e799` = `main` tip (branch 1 ahead / 0 behind `main`). `git status --porcelain`: **183 untracked (`??`) entries and 3 modified tracked files** (after this file was written the count read 186: this file plus a `.openrig/` entry that appeared at 05:46 and was not created by any command run for this blueprint) — `docs/planning/APPROVALS.md` (+41 appended lines, the uncommitted TBR-19 entry), `tests/test_rem_wave1_console_trust.py`, `web/dashboard/dashboard.js` (the last two predate this blueprint and were not inspected beyond `git diff --stat`). No code, config, schema or test file was changed to produce this blueprint; no commit, push, branch switch, merge or rebase was performed.

**Authority order (highest first):**
1. CHEF_P answers recorded 2026-12-22 in `docs/research/dashboard-synthesis-2026-12-21/CONSOLIDATED_OWNER_DECISION_REGISTER.md` §0.1–§0.5 (48/48 answered; CR-OD-W7 at line 32) and the errata in `artifacts/multi-source-audit-2026-12-21/13_OWNER_ACCEPTANCE_AND_ERRATA_CHECKPOINT.md` §2 (E-1, E-2).
2. Accepted governance: `docs/planning/APPROVALS.md` (incl. the uncommitted TBR-19 entry at working-tree lines 1224–1263), `docs/planning/PHASE_MAP.md`, D02, TBR-14, D13 §7.
3. `docs/planning/OPERATION_GLASSHOUSE_BUILD_BRIEF.md` (DRAFT), `docs/planning/C0_SOURCE_TYPING_SCOPE_SPEC.md` (file header still reads DRAFT; code committed as `e3c0730`), `docs/planning/S0_ACCOUNT_PERSISTENCE_SCOPE_SPEC.md` (DRAFT, not accepted).
4. Verified code at `e3c0730`.
5. Audit pack `artifacts/multi-source-audit-2026-12-21/01–13` (13 §2 errata authoritative over 10/11; 10 and 11 carry an "Errata: see 13 §2" pointer on line 3).
6. Research synthesis `docs/research/dashboard-synthesis-2026-12-21/` docs 04–12 and the C-supplement — **planning input only**.

**Tags used:** `[DONE]` verified built and committed · `[SPEC-DRAFT]` spec drafted, not accepted · `[MISSING]` absent from the tree · `[DOC]` documentation claim only · `[FACT]` verified by file read at `e3c0730` · `[PASS]` a command was run and passed in this session · `[BE-check]` needs builder verification before relying on it · `PROPOSED — owner confirmation needed` marks a draft choice where every source is silent (isolated so it does not block the rest of the slice).

---

## 0. How to read this blueprint

1. Read §2 (invariants) and §3 (schedule) first. Pick the first slice whose gate in §3.2 is open.
2. Open only that slice's contract in §4 plus the files it cites. Do not re-read the 13 audit files.
3. Run the §6.1 commands before and after the change, record the §6.3 ledger row, and stop at any hard stop in §3.2.
4. Everything marked `PROPOSED — owner confirmation needed` is a candidate answer written into this draft. The slice spec must put it to the owner; a builder must not silently adopt it.

**Naming:** slices are cited by work package (`WP-01`) and research slice (`S0`); audit-pack blueprints C0–C7 map onto WPs through 09 §3 / 11 §2 (`C1 → WP-01; C2+C3+C4 → WP-05; C5 → WP-02/WP-03; C6 → WP-04; C7 → WP-07/08/09`; `C0` itself is the AR-OD-A3/A5 slice of the same name). No new phase numbers exist anywhere in this file; "Phase 20" is the accepted gate, not a Glasshouse phase.

---

## 1. Verified-state register

### 1.1 Repository starting state (recorded 2026-12-22, before this file was written)

| Fact | Value | Evidence |
|---|---|---|
| Branch | `feat/operation-compass-c0-source-typing` | `git rev-parse --abbrev-ref HEAD` |
| HEAD | `e3c0730d1440873dcce1018a596359be0a3d52ee` | `git rev-parse HEAD` |
| Parent / `main` tip | `d69e799` ("docs(handbook): add LiteLLM build handbook and real-time master guide"); `main...HEAD` = `0 1` (0 behind, 1 ahead); `d69e799` is an ancestor of HEAD | `git rev-list --left-right --count main...HEAD` |
| Tracked modifications | ` M docs/planning/APPROVALS.md` (+41 lines appended: TBR-19 entry, working-tree lines 1224–1263), ` M tests/test_rem_wave1_console_trust.py`, ` M web/dashboard/dashboard.js` (+19/−3) | `git status --porcelain`, `git diff --stat` |
| Untracked | 183 `??` entries (top groups: `docs/planning/` 24, `artifacts/dashboard-expansion` 3, `docs/review` 2, plus `web/dashboard`, `tests/test_engine_boundary_imports.py`, `scripts/mock_provider.py`, `scripts/loadtest_stream.py`, `rig.yaml`, and the rest) | `git status --porcelain \| awk '$1=="??"'` |
| C0 commit | `e3c0730`, 11 files changed, 578 insertions, 2 deletions; message begins "Operation Compass slice C0 (accepted scope spec in APPROVALS)" | `git show --stat e3c0730` |
| No Glasshouse acceptance in `APPROVALS.md` | `grep -i "glasshouse\|source typing\|source_typing\|C0 \|S0_\|account persistence" docs/planning/APPROVALS.md` → 0 hits. The commit message's "accepted scope spec in APPROVALS" has no matching entry in the file (stale claim, §7 X-14). | grep |
| `PHASE_MAP.md` | 173 lines; no Glasshouse / source-typing / S0 row; phases 57–61 are `Implemented (#203)`; 62–63 owner-parallel; 64–77 SCIE Completed | `docs/planning/PHASE_MAP.md` |
| Sibling blueprints (not superseded) | `docs/planning/OPERATION_COMPASS_ENGINEERING_BLUEPRINT.md` (891 lines, dashboard S0–S10) and `docs/planning/OPERATION_LANTERN_ENGINEERING_BLUEPRINT.md` (715 lines, Phase 15 console) are separate operations | wc |

### 1.2 Deliverables and governance documents

| Source | State verified | Key anchors |
|---|---|---|
| `artifacts/multi-source-audit-2026-12-21/01_ARCHITECTURE_AUDIT.md` | Review baseline (57 lines). F-1…F-7. F-2 "no source-type vocabulary" is now superseded by C0. Deployments row "14 over 13 prefixes" matches E-1. | §1 table, §3 |
| `02_TARGET_ARCHITECTURE.md` | Proposal only (67 lines): org → workspace → member → key; `source:` block; single ledger; proposed tables | §2–§5 |
| `03_PHASE_AND_DEPENDENCY_RECONCILIATION.md` | Review only (41 lines); S0–S10 are proposal, not phases | §2 |
| `04_CLOUD_IMPLEMENTATION_BLUEPRINT.md` | Proposal (56 lines); slices C0–C7; C0 reframed by 10/13 | §4 |
| `05_OWNER_DECISION_REGISTER.md` | Audit IDs OD-A1…OD-A9 → now AR-OD-A1…AR-OD-A9 | §B |
| `06_SECURITY_AND_FINANCIAL_RISK_REGISTER.md` | R-01…R-09, S-01…S-08; R-04 corrected by 13 §2 E-2 | §Financial, §Security |
| `07_QA_AND_ACCEPTANCE_STRATEGY.md` | Proposal gates and test matrix | §2–§3 |
| `08_OWNER_APPROVAL_BRIEF.md` | One-screen brief; "none were answered in this session" is stale (register §0 answers them) | §1–§4 |
| `09_CROSS_WORKSTREAM_DEPENDENCY_MAP.md` | Mapping A↔B↔C; slice↔WP table; edges | §3–§4 |
| `10_CONFLICTS_AND_CORRECTIONS.md` | 46 lines; line 3 = "Errata: see 13 §2"; X-01…X-05, X-10…X-17; X-01 and §4 "12 distinct" withdrawn by 13 §2 E-1 | §1–§4 |
| `11_UNIFIED_IMPLEMENTATION_READINESS_MATRIX.md` | 68 lines; line 3 = "Errata: see 13 §2"; P0–P17; §3 sequencing; §4 errata ("12 distinct" withdrawn by E-1) | §2–§4 |
| `12_UNIFIED_OWNER_APPROVAL_PACKAGE.md` | 57 lines; blocking decisions table; "… 12 distinct" corrected by E-1 | §2–§3 |
| `13_OWNER_ACCEPTANCE_AND_ERRATA_CHECKPOINT.md` | 45 lines; §1 scope-limited acceptance; §2 **E-1** 14 deployments / 13 distinct prefixes (`openai` twice, lines 24 and 318 at `e3c0730`), **E-2** `ROUND_HALF_UP` in `billing/wallets.py` and `margins.py`, negative-cost check before conversion; §3 identifier scheme; §4 count 48; §5 checks; §6 CR-OD-W7 answered, 48/48; §7 residuals R-01…R-05 | §2, §6 |
| `docs/planning/OPERATION_GLASSHOUSE_BUILD_BRIEF.md` | 116 lines; DRAFT; §3 run table; §4 per-run brief; §5 evidence; §6 handoff | §2–§5 |
| `docs/planning/C0_SOURCE_TYPING_SCOPE_SPEC.md` | 130 lines; header "DRAFT — NOT ACCEPTED"; committed inside `e3c0730`; §3.1 fields, §3.2 openrouter label, §3.3 filter, §4 files, §8 tests | §3, §4, §8 |
| `docs/planning/S0_ACCOUNT_PERSISTENCE_SCOPE_SPEC.md` | 127 lines; header "DRAFT — NOT ACCEPTED"; untracked; §3.1 five tables + three key columns; §3.2 `0010`, `0011`; §3.3 `tenancy_store.py`; §8 tests; §11 owner gate | §3, §4, §8 |
| `docs/research/dashboard-synthesis-2026-12-21/CONSOLIDATED_OWNER_DECISION_REGISTER.md` | 305 lines; §0.1 owner answers 2026-12-22 (CR-OD-W7 at line 32); §0.4 residuals R-01…R-05; §0.5 C-01…C-04 resolved; §1 identifier policy; §2 CR rows; §3 AR rows; §7 dependency graph; §11 counts (48 total, unanswered none) | §0, §2, §3 |
| `docs/research/dashboard-synthesis-2026-12-21/SABIROUTE_IMPLEMENTATION_READINESS_MATRIX.md` | 223 lines; WP-00…WP-15 specs; §5 sequencing; §6 ready/done. Still states `ROUND_HALF_EVEN` for WP-05 (line 88) — loses to the owner's `ROUND_HALF_UP` answer | §1–§6 |
| `docs/research/dashboard-synthesis-2026-12-21/09_…API_SPEC.md` | 196 lines; §2 error taxonomy; §5 API-key extensions; §7 wallet/billing routes; §11 authorization matrix | §2, §5, §7 |
| `docs/research/dashboard-synthesis-2026-12-21/07_…IA.md` | 153 lines; §5 role → page matrix (Owner, OAdmin, OViewer, WAdmin, WMember, WViewer) | §5 |
| `docs/research/dashboard-synthesis-2026-12-21/06_…WALLET_AND_BILLING_SPEC.md` | 193 lines; §2.1 units (recommends HALF_EVEN — withdrawn by owner answer), §2.2 invariants, §3.1 entry kinds, §7 error model | §2–§3 |

### 1.3 Code register (line numbers at `e3c0730`)

| Area | Verified state | Evidence |
|---|---|---|
| Engine boundary | `EngineClient` protocol with `chat_completion` / `start_chat_completion_stream`; `build_default_engine`; `GatewayState.client: EngineClient` | `src/sabiroute/providers/protocol.py:45,65,68,81`; `src/sabiroute/gateway.py:127` |
| Config models | `LiteLLMParams` 157–181 (`api_key: str \| None` at 161); `DeploymentConfig` 184–~337; C0 fields at 222–259 (`source_type` 222), validator `validate_source_typing` 261; a second `@model_validator` at 335; `SourceTypingSettings` 680–689 (`enabled=False` 686); `ConsoleSettings` 691–700 (`writes_enabled=False` 699); `BillingSettings` 987–996 (`enabled=False` 995); `CloudAccountSettings` 1009–1018 (`enabled=False` 1016); `SabiRouteConfig` 1081 (`extra="allow"`, frozen); `console` field ≈1125; `source_typing` field 1154; `cloud_account` 1155; `billing` 1156; `free_pool` 1157; the only default-true switch outside Glasshouse is `SavingsLedgerSettings.enabled = True` at 1048/1056 | file read |
| Providers | `ProviderDeployment` frozen dataclass at `base.py:32`, C0 fields `source_type`, `aggregator`, `credential_owner`, `price_source` at 65–69 (`None` defaults); `registry_from_config` 119, copies the four via `getattr` at 190–193 | file read |
| Routing | `SourceFilter` dataclass (`enabled: bool = False`) at `router.py:44`; `Router.__init__` 95 (`source_filter` param); `choose_deployment` 118 (keyword-only `allowed_source_types` added); `evaluate_candidates` 281; exclusion `excluded[name] = (f"source:{declared}",)` at 321; `RoutingPolicy.allowed_source_types: frozenset[str]` at `policies.py:22`; `SOURCE_TYPES` at 24; route-file parse 105–154; `RoutingPolicy` base `max_attempts` at 14 | file read |
| Gateway wiring | `Router(...)` at `gateway.py:448` with `source_filter=SourceFilter(enabled=config.source_typing.enabled)` at 468; second construction at 712 / 724 | file read |
| Request path | `_route_source_filter` at `completions.py:279–286`, applied at 1985, 2108, 2774; `chat_completions` at 940; admission flags 1043; `quota_reserve` 2040; `budget_reserve` 2159; `state.idempotency.claim` 2274; attempt loop `for attempt in range(1, policy.max_attempts + 1)` 2725; `state.router.choose_deployment` 2767; `store.reconcile_budget` 1286; `state.idempotency.complete` 3477. Request path never imports `cloud/`, `billing/`, `credits.py` (grep of `src/sabiroute/api`, `gateway.py`, `main.py`: 0 hits; only `margins.py` and `payments/a2a_hook.py` import `credits`) | file read |
| Admin routes | `api/admin.py` 1872 lines; `APIRouter(prefix="/admin", dependencies=[Depends(require_admin_key)])` at 62–66; 37 route decorators in `admin.py` (137 route decorators across `src/sabiroute` in total); key routes: `GET /api-keys` 1326, `POST /api-keys` 1416, `POST /api-keys/{key_id}/rotate` 1443, `POST /api-keys/{key_id}/reconcile-lineage` 1484, `POST /api-keys/{key_id}/revoke` 1542, `PUT /api-keys/{key_id}/rate-limit` 1568, `GET …/rate-limit` 1601, `DELETE …/rate-limit` 1620, `GET …/usage` 1731, `PUT …/budget` 1797, `GET …/budget` 1832, `DELETE …/budget` 1855; `MAX_USAGE_WINDOW_DAYS = 366` at 70 | file read |
| TBR-14 console write gate | `_console_writes_enabled` 143–146; `_key_write_actor` 149–170 (`403 console_writes_disabled`); `_record_key_write` 174–186; the actor gate is called only at 1422 (`POST /api-keys`), 1446 (`rotate`), 1545 (`revoke`); the budget and rate-limit write handlers (1568, 1620, 1797, 1855) do **not** call it; header `X-Sabiroute-Console: 1` (`security/key_audit.py:21,25`), `resolve_actor` 44 | file read |
| Operator RBAC | `AdminRole` viewer/operator/admin; `required_role(method, path)`; `allows(role, method, path)` — no tenant roles | `security/permissions.py:35–77` |
| Auth | `require_client_key` `security/auth.py:85`; `require_admin_key` 174 | grep |
| Key records | `ApiKeyRecord` 20, `ApiKeyRateLimit` 50, `ApiKeyBudget` 62, `RequestUsageEvent` 112 | `security/keys.py` |
| Persistence | SQLAlchemy `Table` objects on `_METADATA`; `_API_KEYS` 47–63 (`key_id`, `key_hash`, `project_id`, `name`, `created_at`, `revoked_at`, `metadata_json`, `lineage_id`, nullable `allowed_models` JSON at ~61); `SCHEMA_MIGRATIONS` 354–373 ending `0009-fs006-memory-injected` at 371; `_migrate_api_key_columns` 413 (dialect-guarded add-column pattern); `_apply_schema_migrations` 507; `apply_schema_migrations` 524; `resolve_schema_groups` 557; `_schema_tables()` 575–598; `_group_tables` 599; `ensure_schema_in_connection` 610; PG advisory lock helper 684–695; `check_schema` 1014. No `src/sabiroute/db/` directory exists | file read |
| Tenancy / money tables | None. `grep "sabiroute_organisations\|sabiroute_workspaces\|sabiroute_members\|sabiroute_member_roles\|sabiroute_invitations\|organisation_id\|workspace_id\|tenancy_store"` in `src/sabiroute` → 0 hits; `org_allowances`, `workspace_budgets`, `checkout_intents`, `ledger_entries`, `notification_settings`, `workspace_privacy` → 0 hits | grep |
| Phase 58 cloud | `AccountMode` StrEnum (byok/aggregator/credits) at `cloud/accounts.py:20`; `CloudAccount` 26; `cloud_enabled(config)` 46; `CloudAccountStore` (in-memory, `_lock`, digest-only) 54–114 | file read |
| Phase 59 wallet | `CreditWallet` 11 (`balance_micro_usd: int = 0`); `credit` 15; `debit_at_cost` 21 — `micro = int((cost_usd * Decimal(1_000_000)).to_integral_value())` at 23 (implicit ROUND_HALF_EVEN), `if micro < 0` at 24 (after conversion); `WalletStore` 32 (in-memory dict + `threading.Lock`) | file read |
| Phase 59 checkout | `PaystackInitiator = Callable[[int, str, str], str]` 9; `CheckoutIntent` 12; `create_checkout_intent` 30 (`amount_cents < 1` 40, `currency != "USD"` 42, empty reference 44); no persistence, no verify, no webhook | file read |
| Phase 56 ledger | `EntryKind` 34 (GRANT, SPEND, REFUND, ADJUSTMENT); `LedgerError` 48; `LedgerEntry` 58 (entry_id, tenant_id, kind, amount_micro_usd, recorded_at, reference, supersedes, note); `signed_amount` 70; `CreditLedger` 97 (in-memory per tenant); `append` 114; `correct` 171; `entries` 215; `balance_micro_usd` 219; docstring rule "No credit bypasses budgets" lines 17–20 | file read |
| Margins | `ROUND_HALF_UP` imported at `margins.py:27`; `_to_micro` 74, negative refused at 95, `quantize(Decimal("1"), rounding=ROUND_HALF_UP)` at 97; `price_with_margin` 128; `bill_resale` 161 | file read |
| Cost provenance | `COST_SOURCE_ESTIMATED_CONFIG`, `…_ACTUAL_CONFIG_PRICE`, `…_PROVIDER_REPORTED` (defined, never written, line 36), `…_UNKNOWN`, `…_LOCAL` in `cost.py` | file read |
| Idempotency | `payload_fingerprint` 37; `IdempotencyStore` 61; `claim` 84, `complete` 109, `release` 132, `get` 144; `DEFAULT_TTL_SECONDS = 600.0` (30), `DEFAULT_MAX_ENTRIES = 1024` (32) | file read |
| Quotas | `quota_window_start` 47, `QuotaPolicy` 60, `check_quota_admission` 78 (`quotas.py`, 110 lines) | file read |
| Webhooks | `REQUEST_FAILED`/`BUDGET_EXHAUSTED`/`DEPLOYMENT_COOLDOWN` `monitoring/webhooks.py:35–37`; `signature_header` 50 = HMAC-**SHA256** `sha256=` prefix; `WebhookDispatcher` 98; `emit` 143 (append only, no I/O); `start` 170; `snapshot` 275; `disabled_dispatcher` 310 | file read |
| Abuse / Free Pool | `TokenBucket` 11, `RateLimiter` 31, `KillSwitch` 49 (`abuse/controls.py`); `FreePoolPolicy` 46, `FreePoolDecision` 82, `evaluate_free_pool` 90, `shared_inference_denial` 132 (`freepool/eligibility.py`); `freepool/rankings.py` 91 lines | file read |
| Console | `web/dashboard/dashboard.js` 5,680 lines; `index.html` 41; `dashboard.css` 2,007; plus `landing.html/js/css`, `styles.css`; vanilla JS, no framework, no build step | wc |
| Config | `config/config.yaml` 389 lines; 14 `model_list` entries over 13 distinct prefixes (`openai` ×2: lines 24 and 318); `sabiroute-openrouter` at 196, C0 block at 204–207 (`source_type: upstream_aggregator`, `aggregator: openrouter`, `credential_owner: sabiroute`, `price_source: config_declared`), model at 198, costs at 210–211 (0.825 / 4.125); `sabiroute-pollinations` at 316, `model: openai/openai` at 318, `api_base: https://gen.pollinations.ai/v1` at 319; `litellm_settings:` 358; `general_settings:` 375; `routing_scoring:` 384; **no `source_typing:`, `cloud_account:`, `billing:`, `console:`, `free_pool:` section exists in the file** (all such flags are false by model default). All 14 `api_key:` values in `config/config.yaml` and all 14 in `config/litellm-proxy.example.yaml` are `os.environ/…`; openrouter label mirrored at `litellm-proxy.example.yaml:47–55` | grep, file read |
| Routes files | `config/routes/{cheap,coding,fast,reasoning,research,ultimate}.yaml`; none declares `allowed_source_types` | ls |
| Zero-byte files | `src/sabiroute/__init__.py`, `config/policies/{health,fallback,limits,cost}.yaml`, `src/sabiroute/utils/{time,logging}.py` are zero bytes — leave untouched (CLAUDE.md §12) | `find src config -type f -size 0` |

### 1.4 Test anchors (counts are `def test_` functions unless noted)

| Suite | Count | Note |
|---|---:|---|
| `tests/test_c0_source_typing.py` | 11 functions / **15 collected items** (`pytest --collect-only -q` run in this session) | C0 slice |
| `tests/test_p57_engine_contract.py` / `test_p58_cloud_accounts.py` / `test_p59_billing.py` | 3 / 4 / 4 | boundary + slices |
| `tests/test_p8_credit_ledger.py` / `test_p8_margin.py` | 14 / 14 | ledger + margins |
| `tests/test_r6_settlement_integrity.py` | 6 (E01, E02 ×3, E02 mixed, F4) | budget/quota settlement |
| `tests/test_router.py` / `test_phase18_router_selection.py` / `test_providers_deployment_params.py` | 7 / 11 / 4 | routing |
| `tests/test_config_validation_rules.py` / `test_config_credential_policy.py` | 11 / 6 | config |
| `tests/test_tbr14_console_writes.py` | 18 | TBR-14 |
| `tests/test_dashboard_contract.py` | 7 (incl. `test_console_sends_no_mutating_request` at 157) | console |
| `tests/test_store_migrations.py` / `test_api_key_validation.py` / `test_store_method_branches.py` | 11 / 27 / 19 | persistence |
| `tests/test_security_budgets_estimation.py` / `test_pl12_t5_idempotency.py` / `test_user_quotas.py` | 15 / 7 / 29 | budgets/idempotency/quotas |
| `tests/test_p6_admin_roles.py` / `test_p6_oidc.py` | 13 / 23 | operator RBAC + OIDC |
| `tests/test_fs002_webhooks.py` / `test_fs002_webhook_events.py` | 19 / 7 | webhooks |
| `tests/test_phase15_dashboard_static.py` / `test_phase15_console_routing_table.py` | 64 / 14 | Phase 15 console |
| `tests/*.py` total | 378 files | `ls tests/*.py \| wc -l` |
| PostgreSQL integration | Opt-in via `SABIROUTE_TEST_PG_URL`; skips when unset (`tests/test_user_quotas.py:43,584,623,655`; also `test_r3_real_service_controls.py`, `test_fs003_key_lifecycle.py`, `test_tbr06_job_persistence.py`, `test_shared_inference.py`). `test_store_migrations.py` exercises Postgres dialect paths with fake connections/dialect objects | grep |
| Config | `[tool.pytest.ini_options]` testpaths `["tests"]`, pythonpath `["src"]`, asyncio_mode `auto`, addopts `-ra`; `[tool.mypy]` python_version 3.11, `strict = true`, `ignore_missing_imports = true`; `[tool.ruff]` line-length 100, target py311 | `pyproject.toml:85–107` |
| `hypothesis` | Not in `pyproject.toml` or `uv.lock` — property tests must not assume it | grep |
| Command run in this session `[PASS]` | `.venv/bin/python -m pytest -q tests/test_c0_source_typing.py tests/test_p57_engine_contract.py tests/test_p58_cloud_accounts.py tests/test_p59_billing.py tests/test_p8_credit_ledger.py tests/test_p8_margin.py` → **73 passed in 2.00s**. The full suite was **not** re-run for this blueprint | — |

### 1.5 Per-work-package state: exists / drafted / missing

| WP | Built | Drafted | Missing | Tag |
|---|---|---|---|---|
| WP-00 | — | — | Owner acceptance records for C0 (APPROVALS entry + phase number) and S0 (spec + phase number). All decision answers exist (register §0) | answered / record missing |
| C0 | Commit `e3c0730`: fields, validator, registry copy, route `allowed_source_types`, `SourceFilter`, gateway injection, openrouter label in both config files, `test_c0_source_typing.py` | Spec file exists but header says DRAFT | APPROVALS entry | `[DONE]` (code), governance gap |
| WP-01 / S0 | — | `S0_ACCOUNT_PERSISTENCE_SCOPE_SPEC.md` (DRAFT) | Five tables, three columns, revisions `0010`/`0011`, `security/tenancy_store.py`, `tests/test_s0_account_persistence.py` | `[SPEC-DRAFT]` |
| WP-02 / S1 | Operator RBAC + OIDC only (`security/permissions.py`, `security/oidc.py`) | — | Sessions, members, six roles, invitations, tenant audit, all `/admin/auth/*` and `/admin/org/*` routes | `[MISSING]` |
| WP-03 / S2 | Keys with `allowed_models`, rotate/revoke/budget/rate-limit, TBR-14 gate on the 3 POST handlers | — | Key tenant columns (S0 adds them; WP-03 wires them), list scoping, `allowed_providers`, expired-key refusal, `last_used_at`, `GET /admin/api-keys/{key_id}` | `[MISSING]` |
| WP-04 / S3 | Per-key budgets (`api/admin.py:1797–1872`; reserve/reconcile in `completions.py` `2159`, `1286`) | — | Workspace budgets, interval ordering, single evaluation order | `[MISSING]` |
| WP-05 / S4a | In-memory `CreditLedger`, `CreditWallet`, `create_checkout_intent` (unwired) | — | Ledger persistence, rounding fix, durable idempotency, overdraft lock, checkout intent persistence, Paystack verify + webhook, entitlement wiring | `[MISSING]` |
| WP-06 / S4b | `landing.html` exists only | — | Terms/Refunds/Privacy/Pricing pages, copy test, owner-approved text | `[MISSING]` |
| WP-07 / S5 | Usage series + request log helpers (`monitoring/usage_series.py`, `request_log.py`), `GET /admin/usage*`, `/admin/requests*` operator-only | — | Tenant-scoped `/admin/activity/*` | `[MISSING]` |
| WP-08 / S6 | FS-002 signed webhooks (operator-configured, off by default) | — | Email transport, tenant notification settings/subscriptions/deliveries, test-send, new events | `[MISSING]` |
| WP-09 / S8 | — | — | `workspace_privacy`, content logs (opt-in), ZDR routing exclusion, privacy page | `[MISSING]` |
| WP-10 / S10 | — | — | Tenant audit log table (from WP-02), audit query/export routes, org settings page | `[MISSING]` |
| WP-11 | `freepool/eligibility.py`, `abuse/controls.py` (Phase 60) | — | Org allowance table, org-scoped evaluation, new-contract route | `[MISSING]` |
| WP-12 | Phase 15 console 5,680-line `dashboard.js`; 64 static tests; TBR-19 entry (uncommitted in working tree) | Covered by `OPERATION_LANTERN_BUILD_BRIEF.md` | — | overlap; route to Lantern |
| WP-13 / S9 | `quotas.py` is pilot-token metering only | — | Plans/quota buckets | conditional (default defer) |
| WP-14 / S7 | Route policies exist (`routing/policies.py`) | — | Guardrail policy container | conditional (default defer) |
| WP-15 | `AccountMode.BYOK` enum only | — | BYOK credential plane — **out of v1** | excluded |

### 1.6 `[BE-check]` register (claims not proven by a read in this session)

| ID | Claim needing builder verification | Where to verify |
|---|---|---|
| BE-01 | Full-suite pass count and the exact two pin-drift failures in `tests/test_harness_conformance_r2b.py` (the build brief's "5042 passed, 11 skipped" was not re-run here) | run §6.1 commands |
| BE-02 | `DeploymentConfig` end line (~337) and the second `@model_validator` at `config/models.py:335` — read before inserting any new field | `config/models.py:184–340` |
| BE-03 | Exact line of the `console` / `cloud_account` / `billing` fields inside `SabiRouteConfig` (≈1125, 1155, 1156) | `config/models.py:1081–1176` |
| BE-04 | Whether any non-`admin.py` router exposes a key-mutating route (137 decorators total; only `admin.py` read in detail) | `grep '@.*router\.\(post\|put\|patch\|delete\)'` |
| BE-05 | `_API_KEYS.allowed_models` exact column line (~61) and JSON type on PostgreSQL (JSON vs JSONB) | `security/store.py:47–63` |
| BE-06 | `security/keys.py` `ApiKeyRecord` fields and how `allowed_models` is validated at issue (needed by WP-03 to mirror for `allowed_providers`) | `security/keys.py:20–110`, `api/admin.py:1416–1442` |
| BE-07 | Exact adapter signature of `PaystackInitiator` callers and whether `billing/checkout.py` is imported anywhere outside tests (grep says only package exports + tests — reconfirm before WP-05) | `grep -rn "create_checkout_intent\|WalletStore\|CreditWallet" src tests` |
| BE-08 | `main.py` static-file mount used to serve `web/dashboard/landing.html` (WP-06 will reuse it) | `src/sabiroute/main.py` static mounts |
| BE-09 | Whether `CORE_TABLES` (referenced by `_group_tables` at `store.py:599–612`) is a literal list in `store.py` and where new S0 tables must be registered | `security/store.py` around `CORE_TABLES` |
| BE-10 | `GatewayState.idempotency` field type/line (used by WP-05 crash replay) | `gateway.py:100–230` |
| BE-11 | Exact current count of `pytest` skips without `SABIROUTE_TEST_PG_URL` and with it | run §6.1 |
| BE-12 | `mypy src` file count baseline (approvals cite 356 files at an earlier date) | run §6.1 |

---

## 2. Locked invariants (every slice, every agent, no exceptions)

| ID | Invariant | Source |
|---|---|---|
| I-01 | **Delivery order: C0 → WP-01 → WP-02 → WP-03 → WP-04**, with ledger work at or after WP-04. `WP-06` before any live money. `WP-06` before WP-05 enablement. The C-02 conflict is resolved as **AR-OD-A8** (money-chain-before-tenancy rejected). | Register §0.1 AR-OD-A8, §0.5 C-02; build brief §3; 11 §3 superseded by it |
| I-02 | **No new phase number.** The owner assigns a phase number only when each slice's spec is accepted (AR-OD-A9). The blueprint, agents and commits never invent one. | Register §0.1 AR-OD-A9; 13 §3 |
| I-03 | **Flags stay default-off until their own gate:** `cloud_account.enabled=false` (`models.py:1009–1018`), `billing.enabled=false` (`:987–996`), `console.writes_enabled=false` (`:691–700`), plus `source_typing.enabled=false` (`:680–689`). Every cloud route returns 403 when its flag is off; flag-off behaviour is byte-identical. | Register §0.1 "Flags"; build brief §2; 04 global invariants |
| I-04 | **Money is integer micro-USD** (1 USD = 1,000,000 micro-USD); no floats across module boundaries. | Build brief §2; 04; `credits.py` docstring |
| I-05 | **Rounding: one named rule, `ROUND_HALF_UP`**, explicit in `billing/wallets.py` and `margins.py` (`margins.py:97` already complies). ROUND_HALF_EVEN is withdrawn. **The negative-cost check moves before conversion** (refuse `cost_usd < 0` before quantising). | 13 §2 E-2; register §0.1 AR-OD-A2+CR-OD-W2; §0.5 C-01 |
| I-06 | **Durable idempotency with a unique reference** on every money write (DB unique constraint, not the in-memory `IdempotencyStore`, which is 600 s / 1024 entries and process-local, `idempotency.py:30,32`). | 01 F-7; 06 S-07; 04 C2 |
| I-07 | **Overdraft lock and crash replay**: no negative balance; concurrent debits serialised (`SELECT … FOR UPDATE` or conditional `UPDATE … WHERE balance >= :amount`); a crash between write and response replays to the same result. | 06 §2.2; 04 C2; 06 R-05 |
| I-08 | **Balance invariants under property tests**: balance = Σ signed ledger rows (read-time, never stored); insufficient debit refused atomically; replay never double-applies. | 06 §2.2; 07 §3 |
| I-09 | **Tenant isolation and RLS on every new table**: every tenant table carries `organisation_id`; every lookup scopes by it; cross-tenant id → 404; PostgreSQL RLS policy enabled on every new tenant table. | 09 §11; 07 §5; this brief |
| I-10 | **Credentials never in config files**: `os.environ/…` only; a literal is refused at load without echoing the value; no secret in logs, responses, audit rows or fixtures. | AR-OD-A5; `models.py:261–330`; C0 spec §3.1 |
| I-11 | **Keys tenant-scoped and fail-closed**; `allowed_providers` `None` = unrestricted, set = fail-closed at eligibility **before** selection, validated at issue/rotate against C0 declared identities, never the real upstream identity behind an aggregator (unknown stays unknown). | Register line 32 CR-OD-W7; C0 spec §3.3 |
| I-12 | **TBR-14's six key-lifecycle routes are unchanged unless a spec explicitly adds one.** No new console write route. `allowed_providers` rides the existing create/rotate routes only. | Register line 32; build brief §2; `api/admin.py:1422,1446,1545` |
| I-13 | **No write route is added ahead of its gate.** New tenant routes return 403 when `cloud_account.enabled` is false; webhook route authenticates by signature only. | 02 §3; 04 global invariants |
| I-14 | **Phase 20 → 58 → 59 unchanged.** AR-OD-A4: Phase 20 is satisfied per the 2026-12-04 record for **local/self-hosted only**; public exposure remains declined; any change is a new owner decision. Phases 58/59 are "implemented, not production" (AR-OD-A6). | Register §0.1 AR-OD-A4/A6; §0.4 R-05 |
| I-15 | **Legal/disclosure text before any live money**: Terms, Refunds, Privacy, Pricing, subprocessor list published and owner-approved (residual R-03) before WP-05 is enabled. | Register §0.1 L1–L3/W5/X3/N3; 09 edge 7 |
| I-16 | **The builder never edits `PHASE_MAP.md`, `APPROVALS.md` or accepted docs.** Recording acceptance is the owner's act. | Build brief §2; C0 spec §11; S0 spec §9 |
| I-17 | **No provider SDK calls added**; SabiRoute decides, LiteLLM executes; `EngineClient` is the only execution seam. | 02 §1; 04; 11 §5 |
| I-18 | **Additive migrations only**: no existing column altered, renamed or dropped; no backfill unless a spec names one; migration ids continue the `SCHEMA_MIGRATIONS` chain after `0009` (`store.py:354–373`). | 04 global invariants; S0 spec §3.2 |
| I-19 | **No new dependency** without the slice spec; zero-byte placeholder files stay untouched; `uv.lock`, `.github/**`, `.mcp.json`, `.claude/**` are protected paths. | C0 spec §4; S0 spec §4; CLAUDE.md §9A/§12 |
| I-20 | **D02 pricing/payment terms are closed**: USD list price, Paystack at checkout, $5/month plan, never-expiring top-ups, no expiring credits, at-cost pass-through with zero token markup, no percentage-of-inference fee, processor fees disclosed separately. | Register §4 (CL-01); D02 |
| I-21 | **No tenant BYOK in v1** (`CR-OD-P1` = `AR-OD-A7` = No); `AccountMode.BYOK` enum stays inert. "Direct provider deployments (SabiRoute-held)" is not tenant BYOK (X-12 terminology ruling). | Register §0.1; 10 X-12 |
| I-22 | **No Git action without explicit owner instruction**: no branch switch, commit, merge, rebase, push, amend or reset; `main` @ `d69e799` is the only base; the C0 branch is the current working branch; untracked files are treated as protected. | Register §0.1 CR-OD-G2; CLAUDE.md §9A; this brief |
| I-23 | **No write of any kind to the 13 research files, the audit pack, the register or accepted docs** by the builder; a correction goes in the slice's own evidence pack, not in those files. | this brief; 13 §1 |
| I-24 | **Pre-existing dirty files are not ours**: `tests/test_rem_wave1_console_trust.py` and `web/dashboard/dashboard.js` carry uncommitted edits made before this work; do not stash, discard or "fix" them. | `git status --porcelain` |

---

## 3. Dependency and slice schedule

### 3.1 Order (AR-OD-A8 as resolved by the owner; matrix order loses where it differs)

```
WP-00 (owner acts)  ──►  C0 [DONE, e3c0730 — acceptance record still owed]  ──►  WP-01/S0  ──►  WP-02/S1  ──►  WP-03/S2  ──►  WP-04/S3
                                                                                                   │                 │                │
                                                                                                   ├──► WP-08/S6     │                │
                                                                                                   ├──► WP-09/S8     │                │
                                                                                                   ├──► WP-10/S10 ◄──┘                │
                                                                                                   └──► WP-07/S5 ◄─────────────────────┘
WP-06/S4b (legal) ──► must be COMPLETE before WP-05 enablement
WP-04 ──► WP-05/S4a (ledger → checkout → entitlement; AR-OD-A1/A2/W2 resolved; Phase 20 satisfied local/self-hosted only) ──► WP-13/S9 (conditional)
WP-01 ──► WP-11 (Phase 60 addendum)
WP-04 + WP-09 ──► WP-14/S7 (conditional)
WP-12 ──► covered by Operation Lantern (do not build twice)
WP-15 ──► out of v1 unless CR-OD-P1 = AR-OD-A7 is revised
```

Hard rules: nothing starts before WP-00 has a recorded acceptance entry for its own spec; WP-05 is **not** enabled before WP-06 is complete; WP-05 code may not land before WP-04 is COMPLETE (I-01); WP-13/WP-14 are conditional and deferred by default; WP-15 is out of v1.

### 3.2 Gate table (prerequisites · unlocking acceptance · parallel-safe · hard stop)

| Slice | Prerequisites | Exact acceptance that unlocks it | Parallel-safe with | Hard stop |
|---|---|---|---|---|
| WP-00 | none (owner acts) | Owner records in `APPROVALS.md` (owner's own act): a Phase 20/61 confirmation and the C0 acceptance entry (below) | — | Agent does not edit `APPROVALS.md`; owner only |
| C0 | Committed `e3c0730` | Owner appends a C0 acceptance entry to `APPROVALS.md` and assigns the phase number (AR-OD-A9). **Currently missing** — code is done, record is owed | n/a (`[DONE]`) | Do not rebuild; do not edit the C0 spec header (accepted-doc rule) without owner instruction |
| WP-01 / S0 | C0 record; S0 spec accepted | Owner accepts `S0_ACCOUNT_PERSISTENCE_SCOPE_SPEC.md` in `APPROVALS.md` and assigns a phase number | none (first code slice after C0) | Stop if S0 is not accepted; stop at any `PROPOSED` item (only RLS predicate, P-01) |
| WP-02 / S1 | WP-01 COMPLETE | A scope spec for S1 accepted in `APPROVALS.md` + phase number (spec not yet written) | none — I-01 forbids ledger work before WP-04 | Stop if the spec is missing; MFA/OIDC questions are already answered (R2/R3/R4/R6/R7) |
| WP-03 / S2 | WP-02 COMPLETE; C0 declared identities exist (they do) | S2 scope spec accepted + phase number; `PROPOSED` `PATCH /admin/api-keys/{key_id}` held unless the owner extends TBR-14 in that spec | WP-08, WP-09, WP-10 may start after WP-02 (their own specs permitting) — none touches `api/admin.py` key routes | Stop if the spec adds a write route beyond TBR-14 without an explicit owner line; stop if P-03 (identifier namespace) is unresolved |
| WP-04 / S3 | WP-03 COMPLETE | S3 spec accepted + phase number | WP-07 (after WP-03), WP-08, WP-09, WP-10 | Stop before touching `api/completions.py` admission order without the golden order test; stop if `include_byok_spend` default differs from false |
| WP-05 / S4a | WP-04 COMPLETE; WP-06 COMPLETE before enablement | S4a spec accepted + phase number; residuals R-01 (projection vs retire) and R-04 (`billing.enabled` → `BillingSettings.enabled`) resolved inside the spec; Phase 20 recorded (AR-OD-A4) | none inside the cluster — ledger → checkout → entitlement strictly ordered | **Hard stop before enabling `billing.enabled`**; stop if WP-06 is not complete; stop if any money rule differs from I-04…I-08; stop if the Paystack rail is live without verification |
| WP-06 / S4b | none code-wise | S4b spec accepted + phase number; owner text approval (residual R-03) | any non-WP-05 slice | Stop if drafted text is not owner-approved before publication |
| WP-07 / S5 | WP-04 COMPLETE (matrix: WP-02, WP-03, WP-04) | S5 spec accepted + phase number | WP-08, WP-09, WP-10 (separate route files) | Stop if any query accepts a metric/group not in the allowlist |
| WP-08 / S6 | WP-02 COMPLETE | S6 spec accepted + phase number; email subprocessor name approved by owner (R-03) | WP-07, WP-09, WP-10 | Stop if the email transport needs a new dependency not named in the spec |
| WP-09 / S8 | WP-02 COMPLETE | S8 spec accepted + phase number; legal sign-off | WP-07, WP-08, WP-10 | Stop if content storage can be enabled by default |
| WP-10 / S10 | WP-02 COMPLETE | S10 spec accepted + phase number | WP-07, WP-08, WP-09 | Stop if export can run without an audit row |
| WP-11 | WP-01 COMPLETE | Phase 60 addendum spec accepted + phase number | any slice not touching `freepool/` | Stop if an allowance could become an expiring credit (D02) |
| WP-12 | X-15 resolved by TBR-19 (uncommitted) | Covered by Operation Lantern; if Glasshouse builds it, a spec accepted + phase number | — | Do not duplicate Lantern work |
| WP-13 / S9 | WP-05 COMPLETE | **Conditional on CR-OD-W1 favouring plans** — owner answer: "Plan credits never expire"; WP-13 remains conditional on the owner opting into plans. Default: **defer** | — | Stop if no explicit owner opt-in |
| WP-14 / S7 | WP-04 + WP-09 COMPLETE | **Conditional on CR-OD-G3** — owner answer: reuse per-key/workspace fields first, container later. Default: **defer** | — | Stop if no explicit owner opt-in |
| WP-15 | — | **Out of v1** (CR-OD-P1 = AR-OD-A7 = No) | — | Do not build |

### 3.3 Owner acts that unlock engineering (missing today)

| # | Owner act | Unlocks | Status |
|---|---|---|---|
| 1 | Append C0 acceptance entry (Phase 57 boundary) to `APPROVALS.md` and assign its phase number | C0 record-complete; satisfies I-01's "C0 accepted" precondition for WP-01 | **OWED** — no Glasshouse entry exists |
| 2 | Accept `S0_ACCOUNT_PERSISTENCE_SCOPE_SPEC.md` in `APPROVALS.md` + phase number | WP-01 build | OWED (spec is DRAFT) |
| 3 | Author + accept a scope spec for each later slice (one at a time) with a phase number | that slice | OWED |
| 4 | Commit the working-tree `APPROVALS.md` TBR-19 entry (owner's Git act; the builder does not commit) | Phase 15 record becomes durable (AR-OD-X15) | OWED (uncommitted) |
| 5 | Opt into or decline WP-13 (plans) and WP-14 (guardrail container) explicitly | WP-13, WP-14 | default defer |
| 6 | Owner-authored text approvals (Terms, Refunds, Privacy, pricing, receipt, email subprocessor name) | WP-06 publication; WP-08 enablement; WP-05 enablement | OWED (R-03) |

---

## 4. Per-slice build contracts

Every contract follows the same fields. "Insertion points" are in the file cited; line numbers are at `e3c0730` and must be re-checked with a read before editing (`[BE-check]` where marked in §1.6). Migration ids after `0011` are **PROPOSED** — the slice spec fixes the exact id.

### 4.0 WP-00 — Governance preconditions (record, no code)

- **Objective / fence:** record which owner answers exist and what remains; no file is touched by an agent.
- **Owner answers recorded 2026-12-22** (`CONSOLIDATED_OWNER_DECISION_REGISTER.md` §0.1, lines 12–35): CR-OD-G1 (repo docs govern), CR-OD-G2 (`main @ d69e799` only base; no Git action without instruction), CR-OD-A1 (S0–S10 planning track only), AR-OD-A9 (phase number per accepted spec), AR-OD-A8 (C0 → WP-01 → WP-02 → WP-03 → WP-04), AR-OD-A3, AR-OD-A5, AR-OD-A1, AR-OD-A2 + CR-OD-W2 (ROUND_HALF_UP, min top-up $5, included credit deferred), AR-OD-A4 (Phase 20 satisfied, local/self-hosted only), AR-OD-A6, CR-OD-P1 = AR-OD-A7 (BYOK out), CR-OD-P3 (`training_authorized` held), CR-OD-W1 (plan credits never expire), CR-OD-W7 (**line 32**), 25 IDs accepted as written (§0.2), 6 conditional on owner text (§0.1 line 33), flags standing condition (line 35). Counts: 48 total, 0 unanswered (§11 line 297).
- **Still owed:** §3.3 items 1–6.
- **Evidence:** register §0 (lines 10–69), §11 (lines 288–305); 13 §1–§7; APPROVALS.md working-tree TBR-19 (1224–1263).
- **DoD:** owner has recorded the C0 and S0 acceptances; nothing for the agent to do.
- **Effort:** 0.5 ideal day (owner's time; matrix WP-00).

### 4.1 C0 — Source typing (record as `[DONE]`, do not rebuild)

- **Objective:** every deployment's declared origin is machine-readable and validated at load; an off-by-default routing filter reads only the declared identity.
- **Verified implemented in `e3c0730`** (11 files, +578/−2): `DeploymentConfig.source_type` (`first_party|upstream_aggregator|local|byok`, `None`), `aggregator`, `credential_owner` (`sabiroute|upstream|tenant`), `price_source` (`litellm_map|config_declared|provider_reported|none`), validator `validate_source_typing` (`models.py:222–330`); `SourceTypingSettings.enabled=False` (`:680–689`); `SabiRouteConfig.source_typing` (`:1154`); `ProviderDeployment` four fields (`base.py:65–69`); `registry_from_config` copies them (`registry.py:190–193`); `RoutingPolicy.allowed_source_types` + `SOURCE_TYPES` + parser (`policies.py:22–24,105–154`); `SourceFilter` (`router.py:44`), `choose_deployment`/`evaluate_candidates` signature and exclusion `source:<declared>` (`router.py:118,281,321`); gateway injects `SourceFilter(enabled=config.source_typing.enabled)` (`gateway.py:468,724`); completions passes route-level `allowed_source_types` via `_route_source_filter` (`completions.py:279–286,1985,2108,2774`); labels openrouter in `config/config.yaml:204–207` and `config/litellm-proxy.example.yaml:52–55`.
- **Rules honoured by the commit:** `upstream_aggregator` + `sabiroute` requires `os.environ/…`; literal refused without echo; `byok` ⇒ `tenant`; `local` ⇒ `price_source` none/null; absent = `first_party`; no DB/API/flag/wallet/credential change (commit stat).
- **Tests:** `tests/test_c0_source_typing.py` 11 functions / 15 items; regression suites `test_config_validation_rules.py` (11), `test_config_credential_policy.py` (6), `test_phase18_router_selection.py` (11), `test_providers_deployment_params.py` (4), `test_router.py` (7), `test_p57_engine_contract.py` (3). `[PASS]` 73 passed across `test_c0_source_typing.py`, `test_p57_engine_contract.py`, `test_p58_cloud_accounts.py`, `test_p59_billing.py`, `test_p8_credit_ledger.py`, `test_p8_margin.py`.
- **Open governance item:** no `APPROVALS.md` acceptance entry (which the commit message claims exists); the spec file header still reads "DRAFT — NOT ACCEPTED"; branch name says Compass. Owner acts (see §3.3 items 1, 4).
- **Rollback:** `git revert e3c0730` (owner instruction only) and remove the four-line block from `config/config.yaml`; absent block = `first_party`; no DB change.
- **DoD:** `[DONE]` for code and tests; record-complete when the owner appends the acceptance entry.
- **Effort (already spent):** C0 spec estimate 2–3 ideal days; audit estimated ~1–2.

### 4.2 WP-01 / S0 — Account persistence

- **Objective & scope fence:** additive schema for five tenant tables and three nullable ownership columns on `sabiroute_api_keys`, plus a `TenancyStore` module that nothing in the request path uses. **No** sessions, passwords, tokens, routes, RBAC enforcement, wallet/ledger/checkout, console, or console-writes change. No API change; flags stay false. (S0 spec §1, §9.)
- **Files, modules, functions, insertion points:**
  - `src/sabiroute/security/store.py` — add five `Table(...)` definitions on `_METADATA` (near `_API_KEYS` at 47–63); add nullable columns `organisation_id`, `workspace_id`, `owner_member_id` to `_API_KEYS`; add `_migrate_api_key_ownership_columns` (mirror `_migrate_api_key_columns` at 413, PG `IF NOT EXISTS` + inspector path); append `("0010-s0-account-tenancy", …)` and `("0011-s0-api-key-ownership", …)` to `SCHEMA_MIGRATIONS` (354–373, after `0009` at 371); register the five tables in `_schema_tables()` (575–598) / `CORE_TABLES` (see BE-09) and `check_schema` expectations (1014).
  - `src/sabiroute/security/tenancy_store.py` (new) — frozen dataclasses `Organisation`, `Workspace`, `Member`, `MemberRoleGrant`, `Invitation`; `TenancyStore` protocol + SQLAlchemy implementation on a passed engine; methods: `create_organisation(name, slug)` (atomic organisation + default workspace), `get_organisation`, `create_workspace`, `get_workspace`, `list_workspaces`, `create_member(organisation_id, email)`, `get_member_by_email`, `grant_role`, `list_roles(member_id)`, `create_invitation(...)`, `list_invitations`. Not constructed in `main.py`, `gateway.py` or any router.
  - `tests/test_s0_account_persistence.py` (new); `tests/test_store_migrations.py` (extend only).
  - No change to `api/admin.py`, routers, `web/dashboard/`, `config/config.yaml`, `cloud/`, `billing/`, `credits.py`, `quotas.py`, `monitoring/`; no new dependency.
- **Schema (exact, from S0 spec §3.1; all `String` ids, JSON for lists so SQLite tests work, `DateTime(timezone=True)`):**

  | Table | Columns | Constraints / indexes |
  |---|---|---|
  | `sabiroute_organisations` | `id` String(36) PK; `name` String(128) NOT NULL; `slug` String(64) NOT NULL; `status` String(16) NOT NULL default `active`; `created_at` NOT NULL | UNIQUE `slug`; status checked `active`/`archived` in store |
  | `sabiroute_workspaces` | `id` PK; `organisation_id` FK→organisations.id NOT NULL; `name` NOT NULL; `slug` NOT NULL; `is_default` Boolean NOT NULL default false; `mode` String(16) NULL (`byok`/`aggregator`/`credits`, no behaviour); `created_at` NOT NULL; `archived_at` NULL | UNIQUE (`organisation_id`, `slug`); index `organisation_id`; one default per organisation enforced in the creating transaction |
  | `sabiroute_members` | `id` PK; `organisation_id` FK NOT NULL; `email` String(254) NOT NULL (lower-cased); `password_hash` String(255) NULL; `status` String(16) NOT NULL default `invited`; `created_at` NOT NULL | UNIQUE (`organisation_id`, `email`); index `organisation_id` |
  | `sabiroute_member_roles` | `id` PK; `organisation_id` FK NOT NULL; `member_id` FK→members NOT NULL; `scope_type` String(16) NOT NULL (`org`/`workspace`); `scope_id` String(36) NOT NULL; `role` String(32) NOT NULL; `created_at` NOT NULL | UNIQUE (`member_id`, `scope_type`, `scope_id`, `role`); vocabulary `org_owner`, `org_admin`, `org_viewer`, `workspace_admin`, `workspace_member`, `workspace_viewer`; pairing enforced in store |
  | `sabiroute_invitations` | `id` PK; `organisation_id` FK NOT NULL; `email` NOT NULL; `org_role` String(16) NULL; `workspace_ids` JSON NULL; `token_hash` String(64) NULL; `expires_at` NULL; `accepted_at` NULL; `created_by_member_id` NULL; `created_at` NOT NULL | index (`organisation_id`, `email`); UNIQUE `token_hash` where non-null; no token issued in this slice |
  | `sabiroute_api_keys` (existing) | ADD `organisation_id` NULL, `workspace_id` NULL, `owner_member_id` NULL | indexes on each; **no backfill**; no FK so legacy rows stay valid |

- **Schema revisions:** `0010-s0-account-tenancy`, `0011-s0-api-key-ownership`. **Upgrade:** idempotent (create tables if absent; add columns only if absent), inside the existing `pg_advisory_xact_lock` path on PostgreSQL (`store.py:684–695`), `ensure_schema_in_connection`/`apply_schema_migrations` (507–555). **Downgrade:** no destructive down-migration is shipped; reverse SQL is documented in the PR notes (drop five tables in dependency order; drop the three columns where supported). **Postgres notes:** `IF NOT EXISTS` for columns; `JSON` columns for lists; no `text[]`; no `ALTER` of existing columns; RLS policies for the five new tenant tables are **PROPOSED — owner confirmation needed** (I-09 says RLS on every new tenant table; S0 spec does not name a policy shape; propose `organisation_id = current_setting('sabiroute.organisation_id')` per table, created in `0010`, harmless when no GUC is set because nothing in the request path queries these tables yet).
- **Domain model:** Organisation 1—* Workspace (exactly one `is_default`); Organisation 1—* Member; Member 1—* MemberRoleGrant (scope org or workspace); Organisation 1—* Invitation. `Member.status`: `invited → active → disabled` (only `invited` is created here). `Organisation.status`: `active | archived`. Invariants: atomic org+default-workspace; normalised slug (lower-kebab) and email (lower-case); org scope ⇒ `org_*` role, workspace scope ⇒ `workspace_*`; `org_owner` cannot be granted cross-organisation; deleting an org with workspaces/members refused (RESTRICT); deleting a member cascades only its role rows; cross-organisation workspace id returns `None`.
- **Routes / API / authz / errors:** **none added, changed or exposed**. Existing `/admin/api-keys*` (incl. the TBR-14-gated POSTs), `/v1/*`, OIDC and admin-key routes behave identically; an OpenAPI/dashboard contract test asserts no route or response-model change. Error taxonomy: `TenancyStore` raises typed errors (e.g. duplicate slug/email, pairing violation) — no HTTP mapping exists in this slice.
- **Frontend:** none.
- **Permissions / security boundary:** unchanged; no tenant role enforced because no tenant route exists; tables reachable only via the store module in tests/operator migration tooling. Flags unchanged and false.
- **Data migration / backfill:** none; legacy key rows read `NULL` in the three columns before and after; `list_keys`/`get` results unchanged.
- **Invariants & failure modes:** no partial row on failure; a second concurrent default-workspace insert yields a conflict error, not two defaults; `password_hash` stays NULL (no secrets stored); dataclass `repr` carries no secrets.
- **Test matrix:**
  - New `tests/test_s0_account_persistence.py`: `test_revisions_0010_and_0011_recorded_once_and_idempotent`; `test_ddl_runs_on_sqlite_and_postgres_dialects`; `test_check_schema_passes_and_schema_groups_keep_core_and_full_rules`; `test_create_organisation_creates_default_workspace_atomically`; `test_no_partial_rows_on_failed_create_organisation`; `test_unique_org_slug_and_workspace_slug_per_org`; `test_unique_member_email_per_org_and_normalisation`; `test_duplicate_role_rejected_and_scope_role_pairing_enforced`; `test_one_default_workspace_per_org`; `test_org_owner_cannot_be_granted_to_another_org_member`; `test_cross_organisation_workspace_lookup_returns_none`; `test_delete_organisation_with_children_refused_and_member_delete_cascades_roles`; `test_legacy_api_key_rows_have_null_ownership_before_and_after_0011`; `test_no_route_added_or_changed_openapi_contract`; `test_flag_defaults_unchanged`.
  - Extend `tests/test_store_migrations.py` (11 existing must stay green): add `test_s0_revisions_are_appended_after_0009` and `test_migrate_api_key_ownership_columns_idempotent_sqlite_and_postgres`.
  - Must stay green: `test_api_key_validation.py` (27), `test_store_method_branches.py` (19), `test_tbr14_console_writes.py` (18), `test_p57_engine_contract.py` (3), `test_p58_cloud_accounts.py` (4), `test_dashboard_contract.py` (7), `test_c0_source_typing.py` (15 items), full suite.
- **Evidence artifacts:** migration log for SQLite + PostgreSQL (when `SABIROUTE_TEST_PG_URL` is set); `check_schema` output; OpenAPI diff "no changes"; new and regressed test output; explicit list of what is **not** proven (no auth, no routes, no wallet); confirmation no secret appears in diff/logs/tests.
- **Rollback:** revert the commit; tables and NULL columns harmless to prior code; reverse SQL documented, not shipped.
- **DoD:** every §6.2 gate green + owner acceptance entry exists (the slice spec must be accepted first — this block is the contract, not the acceptance).
- **Effort:** 3–4 ideal days (S0 spec; matrix).
- **Decisions / authorising sections:** CR-OD-A1, AR-OD-A9, AR-OD-A8, CR-OD-G1, CR-OD-G2, CR-OD-R1 (role names), AR-OD-A1 (respected by excluding money); S0 spec §3–§8; matrix WP-01 lines 42–51; 04 C1; research doc 10 §S0. `PROPOSED` items inside this slice: RLS policy shape (above).

### 4.3 WP-02 / S1 — Sessions, members, roles, human auth

- **Objective & scope fence:** member invitations with token issue/accept, password sessions login/logout/me, six-role server-enforced matrix, tenant audit rows. Auth per CR-OD-R2 (local password sessions + optional OIDC), MFA deferred placeholder (CR-OD-R4), no SSO/SCIM (CR-OD-R3). Routes behind `cloud_account.enabled` (default off → 403). **No** public management API (CR-OD-M1 = No). No wallet/ledger. No new write route beyond doc 09 §3–§4 (CR-OD-U1 answered: per-slice behind role checks + route×role matrix tests — the spec must state it).
- **Files & insertion points:** extend `src/sabiroute/security/tenancy_store.py` (sessions, `login_attempts`, `audit_log` tenant rows); new `src/sabiroute/security/tenant_auth.py` (KDF, session issue/verify, lockout, invitation token digest) — `[BE-check]` existing `security/auth.py` and `security/oidc.py` for reuse; `authorize(capability, resource)` alongside `security/permissions.py:35–77` (do not change operator roles); new router `src/sabiroute/api/tenant_admin.py` (or similar) included in `main.py` near 441–480; migration `0012-wp02-sessions-and-tenant-audit` (**PROPOSED** id).
- **Schema (additive):** `sabiroute_sessions(id PK, member_id FK, token_hash UNIQUE, created_at, last_seen, ip_hash, revoked_at)`; `sabiroute_login_attempts(key, count, window_start)`; `sabiroute_tenant_audit(id PK, organisation_id FK, workspace_id NULL, actor_member_id NULL, action, target, request_id NULL, ip_hash NULL, created_at)` with indexes on (`organisation_id`, `created_at`, `actor_member_id`). RLS per I-09. Upgrade/downgrade as WP-01 pattern. `sabiroute_members.password_hash` (already in S0 schema) starts being written here.
- **Domain & state machines:** Session `active → revoked|expired` (idle 12 h, absolute 7 d, CR-OD-R6); rotated on role change; cookie `HttpOnly; Secure; SameSite=Lax`. Invitation `pending → accepted | expired | revoked` (72 h, single-use, CR-OD-R7). Member `invited → active → disabled`. Password min 8 chars; lockout after 5 failures in 15 min (CR-OD-R7); memory-hard KDF (no plaintext, never logged). Last Org Owner cannot be removed or demoted.
- **Routes & API (doc 09 §3–§4, all new):** `POST /admin/auth/login` (200 session cookie; 401 `unauthenticated`; 429 `rate_limited`; lockout status per spec), `POST /admin/auth/logout` (204), `GET /admin/auth/me` (200 member+roles), `POST /admin/auth/invitations/accept` (200; 409 `conflict` if used/expired), `GET /admin/auth/sessions` (200), `DELETE /admin/auth/sessions/{id}` (204/404), `GET /admin/org/members` (200; emails redacted for workspace members), `POST /admin/org/members/invitations` (201; Owner/Admin only), `PATCH /admin/org/members/{member_id}` (200; role/status change), `DELETE /admin/org/members/{member_id}` (204; last-owner 409), `GET/POST /admin/org/workspaces` (200/201), `GET/PATCH /admin/org/workspaces/{ws_id}` (200), `POST /admin/org/workspaces/{ws_id}/archive` (200), `GET /admin/workspaces/{ws_id}/members` (200), `PUT/DELETE /admin/workspaces/{ws_id}/members/{member_id}` (200/204). **Authorization matrix per route × role** from doc 07 §5 / doc 09 §11: single `authorize(capability, resource)`; resource looked up tenant-scoped before authorization; cross-tenant id → **404 `not_found`**; deny-by-default 403 `forbidden`; unauthenticated 401; validation 422; conflict 409. Idempotency: invitation accept consumes the token once (single-use); no money idempotency here.
- **Frontend:** new tenant shell (login, invitation accept, org/workspace switcher, members page) in `web/dashboard/` or a sibling static bundle sharing components; WCAG 2.1 AA basics (skip-link, labels, focus-visible). No console writes beyond what TBR-14 permits.
- **Permissions/security boundary:** `authorize()` server-side only; operator routes keep `require_admin_key`/OIDC unchanged (`admin.py:62–66`; `auth.py:174`); no password or token ever in logs/audit/response; step-up re-auth hook for sensitive actions; audit row per write.
- **Data migration/backfill:** none (no legacy tenant data exists — tables are new).
- **Invariants & failure modes:** no session without digest match; expired/revoked session → 401; lockout counter window expiry; role change revokes sessions; one default workspace invariant inherited from WP-01.
- **Test matrix:** new `tests/test_s1_sessions_and_roles.py` with `test_route_role_matrix_every_route_every_role`, `test_cross_tenant_ids_return_404`, `test_lockout_after_five_failures_in_fifteen_minutes`, `test_invitation_token_single_use_and_72h_expiry`, `test_last_org_owner_cannot_be_removed_or_demoted`, `test_password_never_logged_or_stored_plaintext`, `test_session_rotated_on_role_change_and_idle_absolute_expiry`, `test_cookie_flags_httponly_secure_samesite_lax`, `test_audit_row_per_write`, `test_tenant_routes_403_when_cloud_account_disabled`, `test_operator_routes_unchanged`. Must stay green: `test_p6_admin_roles.py` (13), `test_p6_oidc.py` (23), `test_s0_account_persistence.py`, `test_tbr14_console_writes.py` (18), `test_dashboard_contract.py` (7), `test_user_quotas.py` (29), full suite.
- **Evidence:** generated matrix report, negative-test list, audit sample, flag-off proof.
- **Rollback:** revert; new tables only; no existing behaviour changed while flag off.
- **DoD:** §6.2 gate + acceptance entry.
- **Effort:** 6–8 ideal days (matrix WP-02).
- **Decisions / authorising sections:** CR-OD-R1, R2, R3, R4, R5, R6, R7, U1, M1, P4 (defer referrals — no work), AR-OD-A9, AR-OD-A8, CR-OD-G1, CR-OD-G2; matrix WP-02 lines 53–62; 09 §3–§4, §11; 07 §5; 10 X-13 (order conflict resolved by AR-OD-A8). `PROPOSED`: cookie session-name value; the exact lockout HTTP status (403 vs 429) — the spec fixes it.

### 4.4 WP-03 / S2 — Tenant-scoped keys + `allowed_providers`

- **Objective & scope fence:** wire key ownership (`organisation_id`, `workspace_id`, `owner_member_id` from S0), tenant-scoped visibility (member = own; workspace admin = workspace; org roles = all), expired-key refusal, `last_used_at`, and optional per-key `allowed_providers` with `allowed_models` semantics. **Routes ride on the existing TBR-14 six only** (CR-OD-W7: "No new write route beyond a TBR-14-approved key-lifecycle route; the existing six-route scope is unchanged"). `[BE-check]` read how `allowed_models` is validated today (`api/admin.py:1416–1442`, `security/keys.py`).
- **Files & insertion points:** `src/sabiroute/security/store.py` (add columns via new revision; update `_API_KEYS`); `src/sabiroute/security/keys.py` (`ApiKeyRecord` fields, validation helper); `src/sabiroute/api/admin.py` key routes (1326, 1416, 1443, 1542, 1568, 1601, 1620, 1731, 1797, 1832, 1855 — add scoping, never change shape); `src/sabiroute/routing/router.py` eligibility (`evaluate_candidates` 281, before selection) + `api/completions.py` attempt loop (2725–2767); `src/sabiroute/config/models.py` if an identifier resolver is added (declared identities from C0 — read-only); tests `tests/test_s2_tenant_scoped_keys.py` (new); `web/dashboard/dashboard.js` Keys page permission-aware (frontend), only behind the flag.
- **Schema:** migration `0013-wp03-api-key-tenant-extensions` (**PROPOSED** id): ADD `allowed_providers` JSON NULL on `sabiroute_api_keys` (mirror `allowed_models`), ADD `expires_at` DateTime NULL, `last_used_at` DateTime NULL; indexes on `workspace_id`, `owner_member_id`. No backfill: NULL tenant = legacy operator key; NULL `allowed_providers` = unrestricted. Upgrade/downgrade per WP-01 pattern. RLS for tenant-scoped key rows: `[BE-check]` RLS on `sabiroute_api_keys` is not in S0 — the spec must decide whether to add a policy that ignores rows with NULL `organisation_id`.
- **`allowed_providers` contract (CR-OD-W7, verbatim effect):** `None` = unrestricted; set = fail-closed at eligibility **before** selection; validated at issue/rotate against configured provider/source identities from C0; filters on the deployment's **declared** source/provider identity; never the actual upstream provider behind an aggregator (unknown stays unknown).
  - **Enforcement:** a pure predicate `provider_allowed(key: ApiKeyRecord, deployment: ProviderDeployment) -> bool` evaluated inside `Router.evaluate_candidates` (or immediately after it in `completions.py:2767`) over the candidate set, excluding a deployment with reason `provider:<declared>` before `choose_deployment` returns; fail-closed: an empty intersection yields the existing no-candidate typed error (do not fabricate a fallback provider); legacy keys (NULL) are unrestricted; a key with a set that matches nothing is refused at issue/rotate (422 `validation_error`).
  - **Identifier namespace `PROPOSED — owner confirmation needed` (P-03):** an `allowed_providers` entry matches a deployment's declared `model_name` alias (e.g. `sabiroute-openrouter`), its declared `aggregator` (e.g. `openrouter`), or its declared `source_type` (default `first_party`); values normalised lower-case; validation at issue/rotate accepts only values present in the current config's declared set. The owner answer names "configured provider/source identities from C0" without fixing the namespace — the spec must put this exact rule to the owner; the rest of the slice builds without it by isolating the resolver in one function.
- **Routes & API:** existing `POST /admin/api-keys` (201; request adds `allowed_providers?` plus the doc 09 §5 fields `workspace_id?`, `owner_member_id?`, `allowed_models?`; secret only in the 201 body), `POST /admin/api-keys/{key_id}/rotate` (201; the other write path where `allowed_providers` may be set), `POST …/revoke` (200; idempotent), `GET /admin/api-keys` (200; scoped), `GET /admin/api-keys/{key_id}` (**new read**, 200; detail with budget usage, rate-limit state, `last_used_at`, `allowed_providers`; never `key_hash`/secret), `GET …/usage`, budgets/rate-limit untouched in shape but tenant-scoped; **`PATCH /admin/api-keys/{key_id}` (doc 09 §5 key edit) is a new write route → `PROPOSED — owner confirmation needed`**: exclude from WP-03 unless the owner's S2 spec explicitly extends TBR-14 to it (I-12). Errors: 401 expired/revoked key at `/v1/*` (`unauthenticated`), 403 `forbidden`, 404 `not_found` for cross-tenant key id, 409 `conflict`, 422 `validation_error` for unknown `allowed_providers` value, plus the existing `403 console_writes_disabled` on console-actor writes when the flag is off. Idempotency: create/rotate remain the existing non-idempotent writes; `revoke` is idempotent.
- **Frontend:** existing TBR-14 Keys page made permission-aware and tenant-scoped; detail-view fields; key shown once at create/rotate; no new mutating control without the flag/route gate.
- **Permissions/security boundary:** key create (own workspace), read own/workspace/all per doc 07 §5; rotate/revoke/edit; never `key_hash`/secret in any read path or DOM; `test_console_sends_no_mutating_request` stays green; TBR-14 flag-off regression.
- **Data migration/backfill:** none.
- **Invariants & failure modes:** legacy NULL-tenant keys behave exactly as before; expired key → 401 on `/v1/*`; fail-closed provider filter; unknown stays unknown; no upstream identity lookup; no digest in read paths; cross-tenant key id → 404.
- **Test matrix:** new `tests/test_s2_tenant_scoped_keys.py`: `test_own_workspace_all_visibility_by_role`, `test_legacy_null_tenant_keys_behave_as_before`, `test_key_hash_and_secret_never_in_reads_or_dom`, `test_expired_key_refused_401_on_v1`, `test_cross_tenant_key_id_404`, `test_tbr14_flag_off_behaviour_unchanged`, `test_allowed_providers_none_is_unrestricted`, `test_allowed_providers_filters_before_selection_fail_closed`, `test_allowed_providers_validated_against_c0_declared_identities_at_issue_and_rotate`, `test_allowed_providers_rejects_unknown_value_422`, `test_allowed_providers_never_uses_real_upstream_identity`, `test_allowed_providers_survives_rotate_and_not_in_secret_response`. Router: extend `tests/test_router.py` only if a new exclusion reason is added. Must stay green: `test_tbr14_console_writes.py` (18), `test_api_key_validation.py` (27), `test_c0_source_typing.py` (15 items), `test_dashboard_contract.py` (7), `test_phase18_router_selection.py` (11), `test_router.py` (7), `test_s0_account_persistence.py`, `test_s1_sessions_and_roles.py`, `test_r6_settlement_integrity.py` (6), full suite.
- **Evidence:** role matrix output, DOM scan, TBR-14 regression, `allowed_providers` decision table listing declared identities used.
- **Rollback:** revert; new nullable columns harmless; legacy behaviour unchanged.
- **DoD:** §6.2 gate + acceptance entry in which the owner confirms or rejects P-03 and the PATCH route.
- **Effort:** 3–4 ideal days (matrix WP-03).
- **Decisions / authorising sections:** CR-OD-W7 (line 32), CR-OD-U1, CR-OD-R1, CR-OD-R5, CR-OD-M1 (admin API only), AR-OD-A3/A5 (declared identities), AR-OD-A8, AR-OD-A9; matrix WP-03 lines 64–73; 09 §5; 10 X-17; C0 spec §3.3.

### 4.5 WP-04 / S3 — Workspace budgets + single evaluation order

- **Objective & scope fence:** workspace budget policy objects (`limit_usd` + `reset_interval`), strict interval ordering, one evaluation function used by the request path with **workspace budget → key budget → rate limit → routing**, refusal 403 `budget_exceeded` naming the broadest exceeded interval, `FS-002 budget.exhausted` emission, per-key budgets preserved. Extends, never removes, per-key budgets. No wallet/ledger (I-01: ledger at/after WP-04).
- **Files & insertion points:** new `src/sabiroute/security/workspace_budgets.py` (policy + evaluation); `src/sabiroute/api/completions.py` admission block around `quota_reserve` (2040) and `budget_reserve` (2159) — insert the workspace-level evaluation before the key-level reserve; `src/sabiroute/monitoring/webhooks.py` (`BUDGET_EXHAUSTED` at 36 already exists); new router `src/sabiroute/api/tenant_budgets.py` included in `main.py`; migration `0014-wp04-workspace-budgets` (**PROPOSED** id).
- **Schema:** `sabiroute_workspace_budgets(id PK, workspace_id FK NOT NULL, interval String(16) NOT NULL, limit_micro_usd BigInteger NOT NULL, created_by_member_id NULL, updated_at NOT NULL)`; UNIQUE (`workspace_id`, `interval`); CHECK `limit_micro_usd > 0` in store; `sabiroute_workspace_settings(workspace_id PK, include_byok_spend Boolean NULL default false)`. Index `workspace_id`. RLS per I-09. Upgrade/downgrade as WP-01 pattern. `interval ∈ {daily, weekly, monthly, lifetime}` (CR-OD-C1).
- **Domain & state machines:** `BudgetPolicy` per workspace per interval; ordering invariant `lifetime > monthly > weekly > daily` (a longer interval's limit must be ≥ the shorter one's; violation → 422 `validation_error` on write); spend aggregation per interval computed from existing usage records (`sabiroute_request_usage` chain in `store.py`) or an index; no stored balance.
- **Routes & API (doc 09 §6, all new, behind `cloud_account.enabled`):** `GET /admin/workspaces/{ws_id}/budgets` (200 list), `PUT /admin/workspaces/{ws_id}/budgets` (200 replace-set; Owner/Admin only; 422 ordering/invalid; 409 conflict), `PATCH /admin/workspaces/{ws_id}/settings` (200; `include_byok_spend`), `GET /admin/workspaces/{ws_id}/budgets/activity` (200; workspace admin read). Refusal body golden: `{"detail":{"type":"budget_exceeded","message":"Workspace monthly budget exceeded","scope":"workspace","interval":"monthly","limit_micro_usd":…,"spent_micro_usd":…}}` (09 §2). Rate limit still 429 `rate_limited`. Idempotency: PUT is a declarative replace; no money idempotency key (no money moves).
- **Frontend:** Budgets page (budget rows with progress bars, interval labels, edit restricted to Org Owner/Admin); key budget UI reused.
- **Permissions/security boundary:** read = workspace read roles; write = Org Owner/Admin only (CR-OD-C2); activity = workspace admin read; refusals never leak other tenants' spend.
- **Data migration/backfill:** none.
- **Invariants & failure modes:** evaluation order fixed and tested pairwise; a missing workspace budget means unlimited at that layer (key budget still governs); `include_byok_spend` default false and BYOK out of v1 (CR-OD-C3 N/A); crash-release paths unchanged (`release_budget` 1274–1277, 1569, 1685); no regression in existing per-key reserve/reconcile/release (completions 2159, 1286) or quotas (2040).
- **Test matrix:** new `tests/test_s3_workspace_budgets.py`: `test_interval_ordering_validation_table`, `test_evaluation_order_workspace_before_key_before_rate_limit_before_routing`, `test_refusal_body_matches_golden_fixture_and_names_broadest_interval`, `test_budget_exhausted_webhook_event_emitted`, `test_workspace_budget_edit_owner_admin_only_role_matrix`, `test_workspace_budget_activity_workspace_admin_only`, `test_include_byok_spend_default_false`, `test_cross_tenant_workspace_budget_404`, `test_flag_off_403`. Must stay green: `test_security_budgets_estimation.py` (15), `test_r6_settlement_integrity.py` (6), `test_pl12_t5_idempotency.py` (7), full suite.
- **Evidence:** ordering/order test lists, refusal JSON fixture, event capture.
- **Rollback:** revert; new tables only; flag off returns prior behaviour.
- **DoD:** §6.2 gate + acceptance entry.
- **Effort:** 4–5 ideal days.
- **Decisions / authorising sections:** CR-OD-C1, C2, C3 (N/A), C4; CR-OD-R1; AR-OD-A9, AR-OD-A8; matrix WP-04 lines 75–84; 09 §6; 07 §5.

### 4.6 WP-05 / S4a — Wallet ledger, checkout, entitlement wiring

- **Objective & scope fence:** (a) persist the append-only ledger and make it the single source of truth for money (AR-OD-A1; residual R-01: the spec chooses `CreditWallet` as projection or retirement); (b) explicit `ROUND_HALF_UP` and the negative check before conversion; (c) durable idempotency with unique reference; (d) checkout intent persistence, Paystack verify-by-reference, signed webhook, credit exactly once, refunds/disputes as `supersedes` adjustments; (e) entitlement wiring at settlement after budgets. **Hard gate:** WP-04 COMPLETE; WP-06 COMPLETE before enablement; `billing.enabled`/`cloud_account.enabled` stay false until the owner enables them.
- **Files & insertion points:** `src/sabiroute/credits.py` (reuse `EntryKind`, `LedgerEntry` semantics — do not fork); new `src/sabiroute/billing/ledger_store.py` (SQLAlchemy, same engine pattern as `security/store.py`); `src/sabiroute/billing/wallets.py:23–24` (rounding + guard — the one code change E-2 names); `src/sabiroute/billing/checkout.py` (persist intent; keep signature; add verify callable); `src/sabiroute/security/store.py` (revisions appended); `src/sabiroute/api/completions.py` settlement path (after `state.idempotency.complete` 3477 and the reconcile at 1286; budget admission stays first at 2159) — flag-gated; new router `src/sabiroute/api/tenant_wallet.py`; migration `0015-wp05-wallet-ledger` + `0016-wp05-checkout-payments` (**PROPOSED** ids).
- **Rounding (E-2, exact):**
  ```python
  def debit_at_cost(self, cost_usd: Decimal) -> bool:
      if cost_usd < 0:                       # refused before conversion
          raise ValueError("cost must be >= 0")
      micro = int((cost_usd * Decimal(1_000_000)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
      ...
  ```
  `margins._to_micro` (`margins.py:74–97`, guard at 95, quantize at 97) is the reference implementation and must stay `ROUND_HALF_UP`. A float cost is refused (as `margins.py:84–92`).
- **Schema (additive):** `sabiroute_wallet_ledger(entry_id PK, organisation_id FK NOT NULL, kind String(16) NOT NULL, amount_micro_usd BigInteger NOT NULL, currency String(8) NOT NULL default 'USD', reference String(128) NULL, idempotency_key String(128) NOT NULL, supersedes String(36) NULL, note TEXT NULL, created_by_member_id NULL, created_at NOT NULL)`; UNIQUE `idempotency_key`; UNIQUE `reference` where non-null; index (`organisation_id`, `created_at`); no UPDATE/DELETE grant path in code (append-only, supersede-only corrections — `credits.py:1–236` semantics); `sabiroute_wallets(organisation_id PK, balance_micro_usd BigInteger NOT NULL default 0, updated_at)` **only if** the spec chooses a projection (R-01) — otherwise read-time balance only; `sabiroute_checkout_intents(reference PK, organisation_id FK, amount_micro_usd BigInteger, amount_cents Integer, currency_display, currency String(3) default 'USD', status String(16), idempotency_key UNIQUE, checkout_url, created_at, paid_at NULL, ledger_entry_id NULL, expires_at NULL)` with status enum `pending|paid|failed|expired|cancelled`; `sabiroute_payment_events(provider_event_id PK, reference FK NULL, event_type, payload_hash, verified Boolean, received_at)`. RLS per I-09. Upgrade/downgrade: append-only, reverse SQL documented.
- **Domain model & state machines:** checkout intent `pending → paid | failed | expired | cancelled`; payment event dedup by `provider_event_id`; ledger row kinds `grant`/`spend`/`refund`/`adjustment` (existing `EntryKind` values — the spec maps doc 06 §3.1's `topup/plan_grant/usage/refund/chargeback` onto these or extends the enum, `PROPOSED — owner confirmation needed` P-05). Idempotency keys: `paystack:<reference>` (top-up), `usage:<request_id>` (spend), `refund:<case_id>`, `cb:<provider_case_id>` (06 §3.1). Overdraft lock: a single serialized transaction — `SELECT … FOR UPDATE` on the wallet row or `UPDATE … WHERE balance >= :amount`; SQLite uses `BEGIN IMMEDIATE` in tests.
- **Routes & API (doc 09 §7, all new, behind `cloud_account.enabled` + `billing.enabled`; webhook signature-only):** `GET /admin/org/wallet` (200 `{balance_micro_usd, currency:"USD", buckets:{wallet, quota?}}`), `GET /admin/org/wallet/ledger` (200 paginated `{items:[ledger_entry]}`), `POST /admin/org/wallet/checkout-intents` (201; body `{amount_micro_usd}` + `Idempotency-Key` header; replay returns the same intent; 409 `checkout_exists`/`checkout_mismatch`; 422), `GET /admin/org/wallet/checkout-intents/{reference}` (200 status), `POST /admin/org/wallet/checkout-intents/{reference}/verify` (200; server-side verify by reference; amount compare; idempotent), `POST /admin/billing/paystack/webhook` (200 always after processing/ignoring; **HMAC-SHA512** — distinct from `monitoring/webhooks.py:50–59` which is HMAC-SHA256 for FS-002; do not reuse `signature_header`), `GET /admin/org/wallet/invoices` (200), `POST /admin/org/wallet/adjustments` (200/201; Owner/operator; `{amount_micro_usd, reason, idempotency_key}`). Errors: 401 `unauthenticated`, 402 `wallet_insufficient_funds` (CR-OD-W4, no overdraft), 403 `forbidden`, 404 `not_found`, 409 `checkout_exists`/`checkout_mismatch`, 422 `validation_error`, 429 `rate_limited`. Amount compare on verify; credits never granted on the client return URL alone.
- **Entitlement wiring:** request admission unchanged — budgets first (I-01, R-06); wallet/credit is an additional entitlement checked after budgets are met; spend row written from cost provenance after settlement; **unknown cost is never zero** (`margins.py:11–13`; `cost.py:11–12`); flag-off request path byte-identical (existing `test_r6_settlement_integrity.py` and `test_security_budgets_estimation.py` must pass unchanged).
- **Frontend:** Wallet & Billing pages (balance, ledger table, top-up flow, receipts/invoices, adjustments for Owner) behind flags.
- **Permissions/security boundary:** Owner for top-up/verify/adjust; wallet read for org roles (07 §5); webhook has no session and authenticates by signature only; no secret/PAN in logs; USD ledger with NGN display only (D02); processor fee as separate disclosed adjustment row (R-09, CR-OD-W3); no auto-recharge (CR-OD-W6 defer); subscription rail Paystack for Nigeria (CR-OD-W8) — `[BE-check]` the rail exists before enabling.
- **Data migration/backfill:** none (no historical money rows exist). In-memory `CreditLedger` state is not migrated (nothing persisted it).
- **Invariants & failure modes:** balance = Σ signed rows at read time; no negative balance; duplicate webhook credits once; out-of-order events handled; tampered signature rejected; replay returns the original result; crash between ledger write and response replays via `usage:<request_id>` unique key; `correct()` writes cancellation + superseding rows, never edits.
- **Test matrix:** new `tests/test_s4a_wallet_ledger.py`: `test_debit_rounds_half_up_at_half_boundaries`, `test_negative_cost_refused_before_conversion`, `test_float_cost_refused`, `test_ledger_append_only_no_update_or_delete`, `test_supersede_chain_walkable_and_original_retained`, `test_balance_equals_sum_of_signed_rows_property`, `test_no_negative_balance_under_concurrent_debits_property`, `test_duplicate_idempotency_key_returns_original_result`, `test_crash_replay_after_unique_violation_yields_single_row`, `test_overdraft_lock_sqlite_and_postgres`; new `tests/test_s4a_checkout.py`: `test_intent_persisted_with_server_reference_and_idempotency_key`, `test_verify_by_reference_amount_mismatch_rejected`, `test_duplicate_webhook_credits_once`, `test_unsigned_or_tampered_webhook_rejected`, `test_out_of_order_events_never_double_credit`, `test_client_return_url_alone_never_credits`, `test_refund_and_chargeback_written_as_superseding_adjustments`, `test_processor_fee_booked_as_separate_disclosed_adjustment`; new `tests/test_s4a_entitlement_wiring.py`: `test_budgets_still_first_and_wallet_never_bypasses`, `test_spend_row_written_from_cost_provenance_after_settlement`, `test_unknown_cost_never_zero`, `test_flag_off_request_path_unchanged`. Must stay green: `test_p59_billing.py` (4), `test_p8_credit_ledger.py` (14), `test_p8_margin.py` (14), `test_p8_a2a_hook.py`, `test_r6_settlement_integrity.py` (6), `test_security_budgets_estimation.py` (15), `test_pl12_t5_idempotency.py` (7), `test_p58_cloud_accounts.py` (4), full suite.
- **Evidence:** property-test output, webhook replay output, sandbox Paystack run report, migration log both backends, explicit unknowns list.
- **Rollback:** revert; flags remain false; new tables harmless; no existing column altered.
- **DoD:** §6.2 gate + acceptance entry; WP-06 COMPLETE; owner separately enables flags.
- **Effort:** 6–8 ideal days (matrix WP-05).
- **Decisions / authorising sections:** AR-OD-A1, AR-OD-A2 + CR-OD-W2, AR-OD-A4 (Phase 20 local/self-hosted only), CR-OD-W1 (never-expiring), W3, W4, W5, W6 (defer), W8, X3 (receipts), L1–L3 (text before enablement), P1/A7 (no BYOK), CR-OD-A1/AR-OD-A9 order; residual R-01, R-02 (included credit amount unset — no plan grant built), R-04 (gate name mapping `billing.enabled` → `BillingSettings.enabled`), R-05; matrix WP-05 lines 86–95 (its `ROUND_HALF_EVEN` is withdrawn); 04 C2–C4; 06 R-01…R-09.

### 4.7 WP-06 / S4b — Legal, pricing, disclosure pages

- **Objective & fence:** public Terms, Refunds, Privacy, Pricing pages and a subprocessor list; copy that matches D02 only (USD list, $5/month, zero inference fee, never-expiring top-ups, no expiring credits, processor fees separate); links from the footer and the checkout. **Must be complete before any live money (WP-05 enablement).** No backend logic beyond serving static pages; no schema; no API.
- **Files & insertion points:** `web/dashboard/landing.html` siblings (`terms.html`, `refunds.html`, `privacy.html`, `pricing.html` or a single legal bundle) served by the same static mount as `landing.html` (`[BE-check]` BE-08); `web/dashboard/landing.js` footer links; new `tests/test_s4b_legal_pages.py`.
- **Schema / migrations:** none. **Domain model:** none. **Routes:** none new API; static GET paths only (e.g. `/legal/terms`, `/legal/refunds`, `/legal/privacy`, `/pricing` — exact paths `PROPOSED — owner confirmation needed`, P-06). Status codes: 200; 404 for unknown slug.
- **Frontend:** four pages + footer links + checkout-page link; no unverified claims; no fee tiers or multipliers (CR-OD-L3); refunds explicit, not silent (CR-OD-L2); subprocessor named only after owner approval (CR-OD-N3).
- **Permissions/security boundary:** public read-only; no secrets; no account data.
- **Data migration:** none.
- **Invariants & failure modes:** copy test asserts D02 facts present; fails if any page claims a percentage fee, expiring credits, or unverified figures.
- **Test matrix:** `tests/test_s4b_legal_pages.py`: `test_terms_refunds_privacy_pricing_return_200_and_are_linked_from_checkout`, `test_copy_asserts_d02_facts_only`, `test_no_percentage_fee_or_expiring_credit_claim`, `test_subprocessor_list_present_and_owner_approved_marker`. Existing `tests/test_dashboard_contract.py` (7), `test_phase15_dashboard_static.py` (64) stay green.
- **Evidence:** published URLs/paths, owner-approved text record (R-03), copy-test output.
- **Rollback:** remove the pages and links.
- **DoD:** §6.2 gate + acceptance entry + owner-approved text (conditional answers CR-OD-L1/L2/L3/W5/X3/N3 → residual R-03).
- **Effort:** 1–2 ideal days.
- **Decisions / authorising sections:** CR-OD-L1, L2, L3, W5, X3, N3 (all "ANSWERED — CONDITIONAL" on owner text), CR-OD-X2 (default region only — a copy fact, no regional infra); D02; 09 edge 7; matrix WP-06 lines 97–106.

### 4.8 WP-07 / S5 — Tenant activity analytics

- **Objective & fence:** tenant-scoped read-only analytics endpoints and pages (Overview, Trends, Explore) over existing usage/trace rows; query allowlists; org id injected server-side; `MAX_USAGE_WINDOW_DAYS = 366` cap retained (`admin.py:70`); `source: provider_reported|estimated` per metric (note `provider_reported` is never written yet — `cost.py:36`); CSV export audited for Org Owner/Admin/Viewer only. **No new source of truth**, no writes to usage, no prompt/completion content.
- **Files & insertion points:** new `src/sabiroute/monitoring/activity_query.py` (allowlisted query builder); new router `src/sabiroute/api/tenant_activity.py` included in `main.py`; reuse `monitoring/usage_series.py` (aggregate_daily_usage 133, day_window_utc 114, project_recent_requests 243) and `monitoring/request_log.py`; optional index revision `0018-wp07-activity-index` (**PROPOSED** id; `[BE-check]` whether the right index already exists on `sabiroute_request_usage`).
- **Schema:** none unless the spec proves an index gap; if added: index on (`project_id`/tenant, `created_at`) — no new source of truth.
- **Routes & API (doc 09 §10, new, behind `cloud_account.enabled`):** `GET /admin/activity/overview` (200 totals reconcile with overview), `GET /admin/activity/trends` (200), `GET /admin/activity/explore` (200; metric × one group-by × one subgroup), `GET /admin/activity/export` (200 CSV; 403 for WAdmin/WMember/WViewer per 07 §5; audit row). Errors: 422 `validation_error` for unknown metric/group/subgroup/dimension or over-long window, 403 `forbidden`, 404 `not_found` cross-tenant, 400 `bad_request`, 429 `rate_limited`. Pagination/limit caps per doc 09 §10. Idempotency: none (reads).
- **Frontend:** tenant Activity pages Overview, Trends, Explore (line/bar/table), URL-persisted filters, empty/error/loading states, drill to trace.
- **Permissions/security boundary:** member read within workspace; export Org Owner/Admin/Viewer only; tenant injected server-side, never from a client parameter; no content fields in any row.
- **Invariants & failure modes:** two-org injection test (no leakage); totals reconcile with overview; unknown metric/group rejected; export by member 403.
- **Test matrix:** `tests/test_s5_activity_analytics.py`: `test_unknown_metric_or_group_rejected_422`, `test_two_orgs_tenant_injection_never_leaks`, `test_filter_url_round_trip`, `test_export_member_403_and_org_roles_200_audited`, `test_pagination_and_limit_caps`, `test_totals_reconcile_with_overview`, `test_flag_off_403`. Stay green: `test_user_quotas.py` (29), `test_phase15_console_routing_table.py` (14), `test_dashboard_contract.py` (7), full suite.
- **Evidence:** contract tests per endpoint, cross-tenant test, CSV sample without secrets.
- **Rollback:** revert; reads only.
- **Effort:** 5–6 ideal days.
- **Decisions / authorising sections:** CR-OD-X1, CR-OD-U1, CR-OD-R1; matrix WP-07 lines 108–117; 09 §10; 07 §5; AR-OD-X15 (Phase 15 acceptance entry — now present as TBR-19, uncommitted).

### 4.9 WP-08 / S6 — Notifications

- **Objective & fence:** email channel (org members only) behind an injected transport, FS-002 signed custom webhook events, event subscriptions (FS-002 3 events + budget thresholds + low balance), delivery state, test send, SSRF validation of webhook URL, webhook secret stored encrypted and never returned. Slack deferred (CR-OD-N1 later).
- **Files & insertion points:** new `src/sabiroute/notifications/` package (`settings_store.py`, `transport.py`, `dispatcher.py`); reuse `src/sabiroute/monitoring/webhooks.py` event constants (35–37) without changing FS-002 signature semantics; new router `src/sabiroute/api/tenant_notifications.py`; migration `0019-wp08-notifications` (**PROPOSED** id).
- **Schema:** `sabiroute_notification_settings(workspace_id, channel, config_encrypted, enabled, updated_at)` PK (`workspace_id`, `channel`); `sabiroute_notification_subscriptions(workspace_id, event, channel)` PK (`workspace_id`, `event`, `channel`); `sabiroute_notification_deliveries(id PK, workspace_id, channel, event, status, attempt, created_at)`. RLS per I-09.
- **Domain & state machine:** delivery `pending → delivered | retrying → dead` (bounded retries); subscription on/off; recipient must be an org member (CR-OD-N1).
- **Routes & API (doc 09 §8 + one `[new contract]`):** `GET /admin/workspaces/{ws_id}/notifications` (200 masked), `PUT /admin/workspaces/{ws_id}/notifications` (200/422), `POST /admin/workspaces/{ws_id}/notifications/test` (200/202 delivery recorded), webhook subscription CRUD **`[new contract]`** to be added to doc 09 before build (09 §8 names it as new contract). Errors: 401, 403, 404 cross-tenant, 409, 422, 429. Idempotency: delivery per (event, subscription) not duplicated on retry.
- **Frontend:** Notifications page (channels, event map, test send, masked secrets); Webhooks page edited for tenant scope.
- **Permissions/security boundary:** Owner read/write; Org Admin read (matrix: notifications config Owner only); secret never in response/log; SSRF rejection cases; non-member email refused; unsubscribe honoured.
- **Invariants:** secret encrypted at rest and masked; SSRF validator rejects private/link-local/metadata addresses; errors never echo config.
- **Test matrix:** `tests/test_s6_notifications.py`: `test_non_member_email_refused`, `test_unsubscribe_honoured`, `test_secret_never_in_response_or_log`, `test_ssrf_rejection_cases`, `test_test_send_delivery_recorded`, `test_webhook_event_emission_keeps_fs002_signature_tests_green`, `test_budget_threshold_events_emitted`. Stay green: `test_fs002_webhooks.py` (19), `test_fs002_webhook_events.py` (7), `test_dashboard_contract.py` (7), full suite.
- **Evidence:** delivery records, SSRF test list, FS-002 regression.
- **Rollback:** revert; new tables only; channel disabled by default.
- **Effort:** 3–4 ideal days.
- **Decisions / authorising sections:** CR-OD-N1, N2, N3 (conditional on subprocessor approval), CR-OD-R1, CR-OD-U1; matrix WP-08 lines 119–128; 09 §8; R-03.

### 4.10 WP-09 / S8 — Privacy + ZDR enforcement

- **Objective & fence:** workspace privacy settings; content logging **off by default** (nothing stored when off); opt-in recorded with actor/time; retention deletes after period (7-day default, selectable 1–30, workspace-admin visibility — CR-OD-P5); `zdr_required` evaluated deterministically in routing, refusal with typed error when no eligible ZDR provider; `allowed_data_collection` enum; the training opt-in stays held (CR-OD-P3).
- **Files & insertion points:** new `src/sabiroute/security/privacy_store.py`; routing eligibility in `src/sabiroute/routing/router.py` (`evaluate_candidates` 281) with a `zdr_required` filter (`PROPOSED — owner confirmation needed` P-09: where ZDR capability is declared — a deployment config field like `source:` or a capability flag; `[BE-check]` `DeploymentConfig.capabilities` for a zdr-ish field); new router `src/sabiroute/api/tenant_privacy.py`; retention job in the existing jobs facade (`jobs/store.py`); migration `0020-wp09-workspace-privacy` (**PROPOSED** id).
- **Schema:** `sabiroute_workspace_privacy(workspace_id PK, content_logging_enabled Boolean NOT NULL default false, content_logging_visibility String(16) NULL, retention_days Integer NULL, zdr_required Boolean NOT NULL default false, allowed_data_collection String(16) NULL, updated_by_member_id NULL, updated_at NOT NULL)`. Optional `sabiroute_content_logs` table **only if** a later owner-approved scope enables it — **not in v1** of this slice (`PROPOSED`: keep content logs out; the slice proves "off = nothing stored"). RLS per I-09.
- **Routes & API (doc 09 §8):** `GET /admin/workspaces/{ws_id}/privacy` (200), `PATCH /admin/workspaces/{ws_id}/privacy` (200; Org Admin only; 422 retention range); ZDR refusal error type **`[new contract]`** in doc 09 §2 (proposed `zdr_no_eligible_provider`, 503 or 403 — spec decides). Idempotency: none.
- **Frontend:** Privacy settings page; privacy disclosure page (links to WP-06 pages).
- **Permissions/security boundary:** read = workspace admin read; write = Org Admin; no content field in responses; audit row per write.
- **Invariants:** default-off proves no content stored; enabling produces an audit row; retention job deletes; `zdr=true` never routes to a non-ZDR provider; refusal when none eligible; privacy page lists metadata fields.
- **Test matrix:** `tests/test_s8_privacy_zdr.py`: `test_content_logging_default_off_stores_nothing`, `test_enabling_writes_audit_row_with_actor_and_time`, `test_retention_job_deletes_after_period`, `test_zdr_required_never_routes_to_non_zdr_provider`, `test_zdr_refusal_when_no_eligible_provider`, `test_privacy_page_lists_metadata_fields_only`, `test_training_opt_in_held_false`. Stay green: `test_router.py` (7), `test_phase18_router_selection.py` (11), `test_c0_source_typing.py`, full suite.
- **Rollback:** revert; new table only; default off.
- **Effort:** 4–6 ideal days.
- **Decisions / authorising sections:** CR-OD-P2, P3, P5, X2, R1; matrix WP-09 lines 130–139; 09 §8; legal sign-off owed (R-03).

### 4.11 WP-10 / S10 — Org settings, audit viewer, exports (with per-member quotas conditional)

- **Objective & fence:** tenant audit query + CSV export (audited); org settings; security settings page with MFA **placeholder only** (CR-OD-R4 defer); per-member quotas only if the owner asks (F-52 conditional). No MFA toggle shipped.
- **Files & insertion points:** reuse `sabiroute_tenant_audit` from WP-02; new `src/sabiroute/security/tenant_audit_query.py`; new router `src/sabiroute/api/tenant_settings.py`; optional index revision `0021-wp10-audit-index` (**PROPOSED**; likely already in WP-02's audit indexes — `[BE-check]`).
- **Routes & API (doc 09 §9):** `GET /admin/org/audit` (200 paginated; Owner/Admin/Viewer), `GET /admin/org/audit/export` (200 CSV; audited; per CR-OD-X1), org settings read/write (doc 09 §9), security settings page (placeholder). Errors: 403/401/404 cross-tenant/422/429.
- **Permissions/security boundary:** read per 07 §5; export audited; no secrets in export; cross-tenant 404.
- **Frontend:** Org settings, Audit page, Settings/Security page.
- **Invariants:** export sample carries no secrets; every export writes an audit row before responding.
- **Test matrix:** `tests/test_s10_org_settings_audit.py`: `test_viewer_can_read_audit_per_matrix`, `test_export_is_audited_and_secret_free`, `test_no_mfa_toggle_shipped`, `test_cross_tenant_audit_404`, `test_export_member_403`. Stay green: full suite; existing audit/seats suites if touched (`[BE-check]` names).
- **Rollback:** revert; reads + settings table only.
- **Effort:** 4–6 ideal days.
- **Decisions / authorising sections:** CR-OD-X1, R4, R3, U1; matrix WP-10 lines 141–150; 09 §9; 07 §5.

### 4.12 WP-11 — Free Pool org allowance (Phase 60 addendum)

- **Objective & fence:** org-level allowance keyed by `organisation_id`, evaluated through existing `freepool/eligibility.py:90` (`evaluate_free_pool`) with a recorded eligibility decision per request; allowance never expiring (D02); shown on Overview/wallet read view with "no expiry" copy. Phase 60 controls (`abuse/controls.py`) untouched in behaviour.
- **Files & insertion points:** `src/sabiroute/freepool/eligibility.py` (org-keyed evaluation beside `evaluate_free_pool` 90 / `shared_inference_denial` 132); `src/sabiroute/api/completions.py` free-pool admission path (`[BE-check]` where `shared_inference_denial` is called); extend an existing Free Pool admin **read** with org scope (`[new contract row]` in doc 09); migration `0022-wp11-org-allowances` (**PROPOSED** id).
- **Schema:** `sabiroute_org_allowances(organisation_id, pool, granted_at, used_micro_usd BigInteger NOT NULL default 0)` PK (`organisation_id`, `pool`); granted by operator only. RLS per I-09.
- **Routes:** extend the existing Free Pool admin read (no new write route; grants are operator-only via the existing admin surface — `[BE-check]` the existing Free Pool admin route).
- **Permissions:** read for wallet-read roles; grant operator only (admin-key/OIDC).
- **Invariants:** no grant without `free_pool.enabled`; eligibility decision recorded; allowance cannot be converted to an expiring credit; no expiry column.
- **Test matrix:** `tests/test_wp11_freepool_org_allowance.py`: `test_no_grant_without_flag`, `test_eligibility_decision_recorded_per_request`, `test_allowance_cannot_become_expiring_credit`, `test_org_isolation_two_orgs`. Stay green: existing free-pool/abuse suites (`[BE-check]` names), full suite.
- **Rollback:** revert; new table only; flag off.
- **Effort:** 2–3 ideal days (after WP-01).
- **Decisions / authorising sections:** AR-OD-A4 (Phase 20, local/self-hosted only), CR-OD-P1/A7 (no BYOK spend), D02; matrix WP-11 lines 152–161; Phase 60 row `PHASE_MAP.md`; build brief §4 WP-11.

### 4.13 WP-12 — Operator console polish + accessibility (overlap — route to Operation Lantern)

- **Objective & fence:** F-74 (G-21, G-22 operator surface): navigation grouping, consistent filter bar/table/empty states, skip-link, labels, focus-visible, aria on operator pages, URL state for operator filters. Backend none; endpoints unchanged; permissions unchanged.
- **Status:** `OPERATION_LANTERN_BUILD_BRIEF.md` (100 lines) covers the Phase 15 console upgrade and lists the a11y baseline, CDP a11y harness and screenshots; `docs/planning/OPERATION_LANTERN_ENGINEERING_BLUEPRINT.md` (715 lines) exists; the build brief (line 49) says WP-12 is "Covered by Operation Lantern". **Do not duplicate it.** If Glasshouse ever builds it, it needs its own spec + phase number.
- **Files if built:** `web/dashboard/dashboard.js`, `dashboard.css`, `index.html`; a11y harness scripts.
- **Tests:** `test_phase15_dashboard_static.py` (64), `test_phase15_a11y_*` suites, `test_dashboard_contract.py` (7) stay green; new axe-style checks.
- **Effort:** 2–3 ideal days; **decisions:** CR-OD-U1 (console write scope unchanged), CR-OD-R4; matrix WP-12 lines 163–171; X-15 / AR-OD-X15 (TBR-19 entry uncommitted in working tree).
- **DoD:** no work until the owner directs whether Lantern alone covers it.

### 4.14 WP-13 / S9 — Plans / quotas (CONDITIONAL — default: defer)

- **Condition:** CR-OD-W1 — owner answer "Plan credits never expire"; "WP-13 remains conditional on owner opting into plans". **Default: defer.** No code until the owner explicitly opts in and an accepted spec exists.
- **Scope if opened:** quota bucket, cycle grants, idempotent reset, quota-first debit order, plan-change leftover to wallet, plan-change leftover policy; two-bucket ledger tests. **Never expiring paid credits** (D02, CR-OD-W1); residual R-02: included credit amount **unset** — the spec must return to the owner.
- **Files:** `credits.py`/ledger extensions; new tables `sabiroute_plan_subscriptions`, `sabiroute_quota_buckets` (PROPOSED); routes from doc 09 §7 `buckets:{wallet,quota}`; migration `0023-wp13-plan-quotas` (**PROPOSED** id).
- **Tests if opened:** reset idempotent; debit order quota-first; leftover policy; no expiring paid credits.
- **Effort:** 5–7 ideal days; **after WP-05**.
- **Decisions:** CR-OD-W1, W3, AR-OD-A1, CR-OD-A1/AR-OD-A9; matrix WP-13 lines 172–176; research doc 10 §S9.

### 4.15 WP-14 / S7 — Guardrail policy container (CONDITIONAL — default: defer)

- **Condition:** CR-OD-G3 — owner answer: reuse per-key/workspace fields first; container later. **Default: defer.**
- **Scope if opened:** policy object with deterministic evaluation and policy log; policy page and guardrail activity tab; doc 09 extension `[new contract]`; depends on WP-04 and WP-09.
- **Files:** new `src/sabiroute/routing/policy_container.py`; new tables (PROPOSED `sabiroute_policies`, `sabiroute_policy_log`); migration `0024-wp14-policy-container` (**PROPOSED** id); routes `[new contract]`.
- **Tests if opened:** evaluation order, default-deny, policy-log completeness; no duplicate enforcement path with `allowed_models`.
- **Effort:** 6–8 ideal days.
- **Decisions:** CR-OD-G3, CR-OD-P2; matrix WP-14 lines 178–181; research doc 10 §S7.

### 4.16 WP-15 — Tenant BYOK credential plane (OUT OF v1)

- **Status:** **out of v1** unless CR-OD-P1 = AR-OD-A7 is revised by the owner. `AccountMode.BYOK` stays inert (`cloud/accounts.py:20`). No schema, no route, no envelope encryption, no BYOK settings page in v1. The registered answer is "No — tenant BYOK is out of v1; record CR-OD-C3 as N/A".
- **Record:** note in the ledger that WP-15 is excluded; F-61, F-62 remain future/not-adopted even if F-60 ever proceeds.
- **Decisions:** CR-OD-P1 = AR-OD-A7, CR-OD-C3 (N/A); matrix WP-15 lines 183–186; 02 §6; C0 spec §9.

---

## 5. Decision traceability

Every slice maps to owner-decision IDs and to the deliverable section that authorises (or fails to authorise) it. **No new decisions are created here.** Items inside a slice that every source leaves open are marked `PROPOSED — owner confirmation needed` and isolated in the slice's own function/spec section so the rest builds.

### 5.1 Slice → decision IDs → authorising section

| Slice | Owner-decision IDs (register refs) | Authorising deliverable section |
|---|---|---|
| WP-00 | CR-OD-G1, G2, A1; AR-OD-A9, A6, X15; CR-OD-P3 | Register §0.1; 11 §2 P0; matrix WP-00 lines 35–40 |
| C0 | AR-OD-A3, A5, A8, A9; CR-OD-A1, G1, G2, P1/A7, W7 (consumer) | C0 spec §2–§12; 04 C0; 11 §2 P1; 13 §2 E-1 |
| WP-01 / S0 | CR-OD-A1; AR-OD-A9, A8, A1 (excluded), A7/P1; CR-OD-R1 (role names); CR-OD-G1, G2 | S0 spec §3–§12; matrix WP-01; 04 C1; 09 §3 |
| WP-02 / S1 | CR-OD-R1, R2, R3, R4, R5, R6, R7, U1, M1, P4; AR-OD-A8, A9 | Matrix WP-02; 09 §3–§4, §11; 07 §5; 04 C5 |
| WP-03 / S2 | CR-OD-W7, U1, R1, R5, M1; AR-OD-A3, A5 (declared identities), A8, A9; CR-OD-P1/A7 | Matrix WP-03; 09 §5; 13 §6; C0 spec §3.3 |
| WP-04 / S3 | CR-OD-C1, C2, C3 (N/A), C4, R1; AR-OD-A8, A9 | Matrix WP-04; 09 §6; 04 C6 |
| WP-05 / S4a | AR-OD-A1, A2 + CR-OD-W2 (C-01), A4 (Phase 20), A6, A7/P1; CR-OD-W1, W3, W4, W5, W6, W8, X3, L1–L3, N3 (disclosure), R1 | Register §0.1, §0.4 R-01/R-02/R-04/R-05; matrix WP-05; 04 C2–C4; 06; 13 §2 E-2 |
| WP-06 / S4b | CR-OD-L1, L2, L3, W5, X3, N3 (all conditional on owner text), X2; D02 | Matrix WP-06; register §0.1 line 33; 09 edge 7 |
| WP-07 / S5 | CR-OD-X1, U1, R1; AR-OD-X15 (TBR-19) | Matrix WP-07; 09 §10; 07 §5; 04 C7 |
| WP-08 / S6 | CR-OD-N1, N2, N3, R1, U1 | Matrix WP-08; 09 §8; 04 C7 |
| WP-09 / S8 | CR-OD-P2, P3, P5, X2, R1; CR-OD-L1 (disclosure page) | Matrix WP-09; 09 §8; 04 C7 |
| WP-10 / S10 | CR-OD-X1, R4, R3, U1, R1 | Matrix WP-10; 09 §9; 07 §5 |
| WP-11 | AR-OD-A4; CR-OD-P1/A7; D02 | Matrix WP-11; build brief §4; PHASE_MAP Phase 60 row |
| WP-12 | CR-OD-U1, R4; AR-OD-X15 | Matrix WP-12; build brief line 49; `OPERATION_LANTERN_BUILD_BRIEF.md` |
| WP-13 / S9 | CR-OD-W1 (conditional), W3; AR-OD-A1; CR-OD-A1/AR-OD-A9 | Matrix WP-13; research doc 10 §S9; register §0.1 line 31 |
| WP-14 / S7 | CR-OD-G3 (conditional), P2 | Matrix WP-14; research doc 10 §S7 |
| WP-15 | CR-OD-P1 = AR-OD-A7 (No), CR-OD-C3 (N/A) | Register §0.1; matrix WP-15; 02 §6 |

### 5.2 The 48 IDs (39 CR + 9 AR) and where each is consumed

| Group | IDs | Consumed by |
|---|---|---|
| Governance/orientation (CR) | CR-OD-G1, G2, A1; CR-OD-U1, M1 | WP-00, C0, every slice |
| Roles/auth (CR) | CR-OD-R1, R2, R3, R4, R5, R6, R7 | WP-02; R1 also WP-03/04/07/08/09/10; R4 also WP-10 |
| Competitor product choices (CR) | CR-OD-P1 (= AR-OD-A7), P2, P3, P4, P5 | P1 → WP-15 exclusion, WP-04 C3 N/A, C0 `byok` enum; P2/P3/P5 → WP-09; P4 → WP-02 (no work) |
| Money (CR) | CR-OD-W1…W8 + X3 | WP-05 (W1–W6, W8, X3); W1 → WP-13 condition; W5 → WP-06; W7 → WP-03 (line 32) |
| Budgets (CR) | CR-OD-C1…C4 | WP-04 |
| Notifications (CR) | CR-OD-N1…N3 | WP-08; N3 → WP-06 disclosure |
| Legal (CR) | CR-OD-L1…L3 | WP-06 (all conditional on owner text) |
| Exports/region (CR) | CR-OD-X1, X2 | X1 → WP-07, WP-10; X2 → copy only (no regional infra) |
| Guardrails (CR) | CR-OD-G3 | WP-14 condition |
| Architecture (AR) | AR-OD-A1…A9 | A1 → WP-05 (ledger canonical) / WP-13; A2 → WP-05 rounding (E-2); A3, A5 → C0 (done) and WP-03 validation; A4 → WP-05/11 enablement (Phase 20 local/self-hosted only); A6 → wording only; A7 → WP-15/04 (No); A8 → ordering; A9 → phase-number rule |
| Audit extras (12 §3 terms) | AR-OD-A10 (sequencing — answered by AR-OD-A8); AR-OD-X15 (Phase 15 APPROVALS entry — TBR-19, uncommitted) | A8 ordering; TBR-19 records X-15 in the working tree |

### 5.3 `PROPOSED — owner confirmation needed` items (isolated; none blocks the rest of its slice)

| # | Item | Slice | Isolation |
|---|---|---|---|
| P-01 | RLS policy predicate text for the five S0 tables (`organisation_id = current_setting('sabiroute.organisation_id')` or equivalent) | WP-01 | policy creation isolated in `0010`; tables and store build without it; I-09 demands RLS on every new tenant table, so the spec must confirm the predicate |
| P-02 | Session cookie name; lockout HTTP status (403 vs 429) | WP-02 | constants in one module |
| P-03 | `allowed_providers` identifier namespace (deployment `model_name` alias / declared `aggregator` / declared `source_type`) and whether `PATCH /admin/api-keys/{key_id}` (a new write route) is admitted via an explicit TBR-14 extension | WP-03 | resolver in one function; PATCH route omitted unless the spec extends TBR-14 |
| P-04 | `include_byok_spend` is structurally present but N/A in v1; no proposal beyond default false | WP-04 | column default |
| P-05 | Mapping of doc 06 §3.1 entry kinds (`topup/plan_grant/usage/refund/chargeback`) onto the existing `EntryKind` enum (`grant/spend/refund/adjustment`) or an enum extension; `CreditWallet` projection vs retirement (re-opened by residual R-01, not new) | WP-05 | enum adapter in the ledger store |
| P-06 | Legal page URL paths | WP-06 | static route paths |
| P-09 | How a deployment declares ZDR eligibility (new config field vs capability) | WP-09 | one routing predicate |
| P-12 | Whether WP-12 is Lantern-only or Glasshouse builds it | WP-12 | no code |
| P-MIG | Migration ids after `0011` | every schema slice | ids fixed inside the slice spec; chain is `SCHEMA_MIGRATIONS` (`store.py:354–373`) |
| P-HYP | Property tests without `hypothesis` (deterministic boundary tables + `random.Random(seed)` sweeps) vs adding `hypothesis` as a dev dependency | WP-05 | test helper only; no runtime change |

Conditional defaults: **WP-13 defer** (CR-OD-W1 does not opt into plans); **WP-14 defer** (CR-OD-G3 = reuse fields first); **WP-15 out of v1** (CR-OD-P1 = AR-OD-A7 = No).

---

## 6. Verification and completion protocol

### 6.1 Commands (run from the repo root with the project interpreter `.venv/bin/python`; `uv` 0.11.33 is present)

```bash
# 0. state
git rev-parse --abbrev-ref HEAD && git rev-parse HEAD && git status --porcelain | wc -l

# 1. focused suites for the slice (example: the S0 slice)
.venv/bin/python -m pytest -q tests/test_s0_account_persistence.py tests/test_store_migrations.py \
  tests/test_api_key_validation.py tests/test_store_method_branches.py tests/test_tbr14_console_writes.py \
  tests/test_p57_engine_contract.py tests/test_c0_source_typing.py tests/test_dashboard_contract.py

# 2. full suite, excluding the known pin-drift file (excluded exactly as the 2026-12-20/21 gate reports do)
.venv/bin/python -m pytest -q --ignore=tests/test_harness_conformance_r2b.py

# 3. confirm the exclusion is only the known pin-drift (2 failures only in that file; do not "fix" them)
.venv/bin/python -m pytest -q tests/test_harness_conformance_r2b.py

# 4. PostgreSQL integration (opt-in; without the variable these skip)
SABIROUTE_TEST_PG_URL="postgresql://user:pass@localhost:5432/sabiroute_test" \
  .venv/bin/python -m pytest -q tests/test_store_migrations.py tests/test_s0_account_persistence.py \
  tests/test_user_quotas.py tests/test_shared_inference.py tests/test_fs003_key_lifecycle.py

# 5. lint and types
.venv/bin/ruff check src tests
.venv/bin/mypy src

# 6. migration proof (pattern for every schema slice): fresh SQLite + fresh PostgreSQL,
#    apply twice (idempotent), check_schema passes, then run the reverse SQL in a scratch DB
.venv/bin/python -c "from sabiroute.security.store import apply_schema_migrations, check_schema; ..."
```

Notes: `pyproject.toml` sets `testpaths=["tests"]`, `pythonpath=["src"]`, `asyncio_mode="auto"`, `addopts="-ra"`; `mypy` is `strict = true` on Python 3.11; `ruff` line length 100. The full-suite pass count is a `[BE-check]` (BE-01, BE-11) — record the numbers the run actually prints; the build brief's "5042 passed, 11 skipped" was not re-run for this blueprint. A full run in this session was not attempted.

**Known pin-drift:** `tests/test_harness_conformance_r2b.py` (18 `def test_`) carries 2 pre-existing pin-drift failures (candidates: `test_pinned_versions_are_what_the_runners_report` at line 198 and one conformance test — `[BE-check]` the exact two by running command 3). They are excluded from the gate, never edited by a Glasshouse slice.

### 6.2 Per-slice completion gate (all must hold before COMPLETED is written)

- [ ] Accepted scope spec exists in `APPROVALS.md` (owner-authored) and a phase number was assigned at acceptance (AR-OD-A9); the slice is named in the blueprint or the spec.
- [ ] Focused suites green (new + regressed); **full suite green excluding `tests/test_harness_conformance_r2b.py`**; command 3 shows only the 2 known failures.
- [ ] `ruff check src tests` clean; `mypy src` clean over all `src` files (no `# type: ignore` added to silence a real error).
- [ ] PostgreSQL run (`SABIROUTE_TEST_PG_URL`) green for every schema slice; migration applies twice idempotently; `check_schema` passes; reverse SQL documented and exercised in a scratch database.
- [ ] Flag-off proof: with default config the new routes are absent or 403 and no existing behaviour changes (golden comparison where the slice touches routing or settlement).
- [ ] Zero failed reads/flags: no `enabled=True` default added; no flag flipped in `config/config.yaml`; TBR-14 six-route scope unchanged; no new write route ahead of its gate.
- [ ] No secret material in diff, logs, tests, fixtures or evidence; no literal key in config.
- [ ] For WP-08-class reads (notifications, privacy, audit export, activity export, wallet ledger reads): a security review note is attached (SSRF, cross-tenant 404, redaction, audit row) by a reviewer who is not the author.
- [ ] Evidence pack written under `artifacts/` (path in the ledger row); `[BE-check]` items from §1.6 that the slice touched are resolved with a file:line.
- [ ] Rollback note (additive = harmless; revert commit; reverse SQL).
- [ ] No commit, push, merge or branch switch was made unless the owner explicitly instructed it in the slice record.
- [ ] Owner/agent record: the status line is written by the owner in `APPROVALS.md`/`PHASE_MAP.md`; the builder only fills the ledger row.

A slice is **COMPLETE only when its gate evidence passes and its own acceptance entry exists.** A slice with green tests and no acceptance entry is `BUILT — acceptance owed` (this is C0's state today, and the code fact does not make it record-complete).

### 6.3 COMPLETED ledger template

Copy one row per slice into the evidence file (suggested: `artifacts/operation-glasshouse-<slice>-<date>/COMPLETED_LEDGER.md`) and nothing into `APPROVALS.md` or `PHASE_MAP.md`.

| WP | Phase (owner-assigned) | Spec accepted (APPROVALS.md heading + date) | Commands run (full, with result counts) | Evidence paths | Gate result | Date |
|---|---|---|---|---|---|---|
| WP-NN | `—` until assigned | `—` | `pytest …` → … passed, … skipped; `ruff` clean; `mypy src` clean; PG run … | `artifacts/…/` | PASS / BLOCKED (reason) | YYYY-MM-DD |

### 6.4 Operation Glasshouse completion rule

Operation Glasshouse is COMPLETE **only when** every non-conditional slice (WP-00 record; C0 record; WP-01, WP-02, WP-03, WP-04, WP-05, WP-06, WP-07, WP-08, WP-09, WP-10, WP-11; WP-12 disposition recorded) is COMPLETE; the conditional slices WP-13 and WP-14 are each formally deferred or shipped with an owner answer; WP-15 is recorded out of v1; every flag that was meant to stay off is still off unless the owner enabled it in a dated record; and the **final declaration is made by the owner in `APPROVALS.md` / `PHASE_MAP.md`**. An agent never declares Operation Glasshouse complete.

### 6.5 What an agent may never declare without the owner

- That C0, S0 or any slice is *accepted* (acceptance is an `APPROVALS.md` entry written by the owner).
- That any phase number exists for a Glasshouse slice.
- That a flag is on, or that a flag may be turned on.
- That the full suite, `ruff`, `mypy` or Postgres runs were green when they were not re-run in that slice's record.
- That Operation Glasshouse, the cloud plane, billing or the commercial architecture is approved.

---

## 7. Contradictions and errata (every conflict found while reconciling 01–13, the build brief, the research findings, the register and the code)

Resolution rule: **owner answers in register §0 and the errata in 13 §2 win**; then accepted governance; then verified code; then the audit pack (with 13 §2 over 10/11); research synthesis is planning input and loses to all of the above. "Stale" = was true at an earlier snapshot or a wrong line/count; not a substantive conflict.

| # | Conflict / stale item | Where it appears | Verified reality (2026-12-22, `e3c0730`) | Resolution — which source wins |
|---|---|---|---|---|
| X-01 | Prefix count: 10 X-01 and 11 §4 say "12 distinct prefixes" | `10_…:11,40`; `11_…:56` | 14 entries, 13 distinct prefixes (`openai` ×2 at `config.yaml:24` and `:318`); `sabiroute-pollinations` is `openai/openai` at `:318` with `api_base` at `:319` | **13 §2 E-1 wins**; 10/11 carry the "Errata: see 13 §2" pointer; their bodies are not rewritten |
| X-02 | Rounding: matrix WP-05 (line 88) and doc 06 §2.1 recommend `ROUND_HALF_EVEN`; audit OD-A2 recommends `ROUND_HALF_UP`; 11 §2 P3 says both | matrix line 88; `06_…:35`; 05/12 §3 | `wallets.py:23` implicit context rounding; `margins.py:97` already `ROUND_HALF_UP` | **Owner answer (register §0.1 AR-OD-A2 + CR-OD-W2; 13 §2 E-2) wins: `ROUND_HALF_UP` everywhere, negative check before conversion.** Matrix/doc 06 line is stale for WP-05; C-01 closed |
| C-02 | Order: matrix WP-05 "depends on WP-02; Phase 20 gate"; audit C1–C4 before tenancy; research S0→S1→S2→S3→S4 | matrix line 17, §5; 11 §3; 04 delivery order | — | **AR-OD-A8 owner answer wins: C0 → WP-01 → WP-02 → WP-03 → WP-04; ledger at/after WP-04**; money-chain-before-tenancy rejected; 11 §3 is recommendation-only |
| C-04 | `OD-A1` collision (competitor "slices as phases" vs audit "money model") | 10 §3; 12 §2 | — | **Prefix policy wins** (register §1): CR-OD-A1 vs AR-OD-A1; OD-PH1→CR-OD-A1, OD-A10→AR-OD-A10, OD-X15→AR-OD-X15 (13 §3) |
| X-03 | 04 C2 refers to "OD-B" | 04 | No OD-B exists | Editorial → **AR-OD-A1** |
| X-04 | 04 C3 says "hardening" as if existing code | 04 | No Paystack client, webhook, HMAC or ledger idempotency key exists (`billing/checkout.py` 51 lines; `credits.py` has no idempotency key) | WP-05 wording adopted; all new code |
| X-05 | "fail-closed quotas" must not be read as an entitlement gate | 01, 04, 06 | `credits.py` docstring lines 17–20 | Note only; no conflict |
| X-12 | "BYOK" means two things (D12 SabiRoute-held direct keys vs doc 11 tenant BYOK) | 10 X-12 | — | **Terminology ruling**: "direct provider deployments (SabiRoute-held)" vs "tenant BYOK (not in v1)"; CR-OD-P1 = AR-OD-A7 = No |
| X-13 | Billing vs tenancy order | 10 X-13 | — | **AR-OD-A8 wins** (as C-02) |
| X-14 | C0 has no research counterpart; must get its own accepted spec | 10 X-14; 09 §2 | Spec exists as `C0_SOURCE_TYPING_SCOPE_SPEC.md` but header reads DRAFT; no `APPROVALS.md` entry; commit message claims "accepted scope spec in APPROVALS" | **Code is `[DONE]` (`e3c0730`); acceptance entry is OWED**; the commit message's claim is stale; the builder does not edit the spec or APPROVALS |
| X-15 | Phase 15 has no `APPROVALS.md` entry; status lines "Proposed" | 10 X-15; 09 §2 | Working-tree `APPROVALS.md` lines 1224–1263 add **TBR-19 — Phase 15 console upgrade: Accepted (2026-12-21, owner)**; **uncommitted** (file tracked). Committed HEAD (1223 lines) has no entry. `PHASE_MAP.md` unchanged | **TBR-19 resolves X-15 in the working tree only**; durable only when the owner commits; AR-OD-X15 recorded; WP-12/WP-07 may cite TBR-19 as the working-tree record with that caveat |
| X-16 | Phase 20 gate open; neither workstream may treat it as closed | 10 X-16; 11 P4 | Register §0.1 AR-OD-A4: confirmed satisfied per 2026-12-04 record, **local/self-hosted only**, public exposure declined | **Register §0.1 wins**; R-05 residual: any public-exposure change is a new owner decision |
| X-17 | Three numbering systems (C0–C7, S0–S10, WP-00–WP-15) | 10 X-17 | — | **WP-* is the reference**; no phase numbers assigned; this blueprint's §5.1 maps all three |
| R-34 | "34 decisions" | 01/05/08; morning README line 35 | 32 distinct IDs in `11_SABIROUTE_OWNER_DECISIONS_REQUIRED.md` | **48 = 32 + 7 + 9** (13 §4; register §11) |
| R-W7 | Register says CR-OD-W7 unanswered in two places | register line 39 (§0.2), line 79 (§0.6 row 4) | Line 32 (§0.1) is the answer; §0.3 (41–47) and §11 (297) say answered, 0 unanswered; 13 §6 records it | **§0.1 line 32 / §0.3 / §11 win; 48/48**; lines 39 and 79 are stale inside the register (do not edit the register — record in the slice evidence) |
| R-AR | Register §3 heading "AR — 9, all unresolved" and §5 "must be answered together" | register lines 154, 186 | §0.1 answers AR-OD-A1…A9; §0.5 marks C-01…C-04 resolved | **§0.1/§0.5 win**; headings stale |
| R-BLK | Register §8 lists CR-OD-G1, G2, A1, AR-OD-A3, A5, A8 as blocking the next stage | register lines 238–260 | All answered (§0.1) | **§0.1 wins**; only owner **acceptance records** (§3.3) block now |
| R-04 | Audit R-04 cites `wallets.py:25-27`; matrix line 91 cites `ROUND_HALF_EVEN` | 06 R-04; matrix 91 | `wallets.py:23–24`; `margins.py:97` | Line refs stale; rounding per X-02 |
| L-SHIFT | Line numbers moved by C0 (+7 in `config/config.yaml` after 200; +100 in `config/models.py` after 216) | 01 §1 (`models.py:590-598`, `:908`, `:886-893`, `router.py:102`); 04; 05; 12; 13 §2 E-1 (`config.yaml:311`/`:312`, `196-218`); register R-04 (`models.py:886-898`); 09 §1 | At `e3c0730`: `ConsoleSettings` 691–700; `BillingSettings` 987–996; `CloudAccountSettings` 1009–1018; `SourceTypingSettings` 680–689; `choose_deployment` `router.py:118`; `Router(...)` `gateway.py:448,712`; openrouter entry 196–225; pollinations `model:` at `:318`, `api_base` at `:319` | **Snapshot drift, not conflict**: citations at `d69e799` remain true for `d69e799`; use `e3c0730` numbers from this blueprint |
| L-DB | Task brief / common belief: migrations under `src/sabiroute/db/` | prompt wording | **No `src/sabiroute/db/` directory exists.** Migrations are `SCHEMA_MIGRATIONS` in `src/sabiroute/security/store.py:354–373`, ending `0009-fs006-memory-injected` | Stale path; S0 adds `("0010-…")`, `("0011-…")` there |
| C0-SPEC | C0 spec §7 says `source_typing.enabled` "ships false in `config/config.yaml`" | C0 spec §7, §11 | `config/config.yaml` has **no** `source_typing:` (or `cloud_account:`, `billing:`, `console:`) section; the default is `False` from `SourceTypingSettings` (`models.py:686`) | Wording stale; **flag false by model default**; no config key exists to flip |
| C0-SPEC2 | C0 spec header "DRAFT — NOT ACCEPTED" vs commit message "accepted scope spec in APPROVALS" | C0 spec line 3; `git show e3c0730` | No matching entry in `APPROVALS.md` (HEAD or working tree) | **Neither is an acceptance entry**; C0 is built, acceptance is OWED |
| C0-TEST | Build brief says `test_c0_source_typing.py` (15 tests) | brief line 58 | 11 `def test_`, **15 collected items** (parametrized) | Both true at different altitude; record "11 functions / 15 items" |
| A-CONSOLE | Audit says TBR-14 actor gate guards "six key-lifecycle routes"; code calls `_key_write_actor` at 1422, 1446, 1545 only | 01 §1; `api/admin.py` | The three POST handlers (create, rotate, revoke) call it; budget and rate-limit write handlers (1568, 1620, 1797, 1855) are admin-key protected but do **not** call the actor gate. TBR-14 D-14-A lists the approved mutating set: `POST /admin/api-keys`, `POST …/rotate`, `POST …/revoke`, `PUT\|DELETE …/budget`, `PUT\|DELETE …/rate-limit` (TBR-14 spec line 30) | **Code is the evidence**: WP-03 additions to create/rotate ride the gated handlers; any new write (e.g. `PATCH` key) is outside TBR-14 until the spec extends it; do not "fix" the budget/rate-limit handlers in a Glasshouse slice |
| A-HMAC | Matrix WP-05 and 09 §7 say webhook HMAC-SHA512; existing `monitoring/webhooks.py:50–59` is HMAC-SHA256 | matrix 88; 09 §7; `webhooks.py` | FS-002 signature is `hmac.new(…, sha256)` with a `sha256=` prefix; Paystack uses SHA512 over the raw body | **Not a conflict — two different webhooks.** WP-05 adds its own Paystack verifier; do not reuse `signature_header` |
| A-ROUND-13 | 13 §5 says "no tracked modification" at baseline; today 3 tracked files modified | 13 §5 | 183 `??`, 3 ` M` (`APPROVALS.md`, `tests/test_rem_wave1_console_trust.py`, `web/dashboard/dashboard.js`) | Snapshot drift; pre-existing dirty files are protected (I-24) |
| A-C0-BRIEF | Build brief line 6: "C0 committed `e3c0730` on branch … not merged, not pushed"; line 35 "APPROVALS entry still to append; branch name to correct" | brief | Matches `git log main..HEAD` (single commit `e3c0730`); `APPROVALS.md` has no entry; branch still named `operation-compass` | Consistent; owner acts remain |
| A-04-ORDER | 04 delivery order "C0 → C1 → C2 → C3 → C4 → C5 → C6 → C7" (billing before tenancy) vs AR-OD-A8 | 04 §"Delivery order & gates" | — | **AR-OD-A8 wins**; 04 order is superseded (audit 04 is an accepted baseline document — not rewritten) |
| A-S0-GREEN | S0 spec line 10: greenfield verdict not recorded; assumes existing codebase at `d69e799` is the base | S0 spec | Register §0.1 CR-OD-G2 answered "`main` @ `d69e799` is the only base branch" | Consistent; no open question |
| A-MIG | WP-01 matrix says "persist `CloudAccount` under org" and "mapping flat account → org + default workspace"; S0 spec explicitly excludes `CloudAccount` persistence and wallets | matrix 43–49 vs S0 spec §1, §9 | S0 spec is the later, more specific document; nothing in `cloud/accounts.py` references a store | **S0 spec wins** (later, slice-specific); `CloudAccount` persistence is not in WP-01; a later slice owns it (`PROPOSED`: none owns it yet — the owner decides) |
| A-MFA | Register CR-OD-R4 answer accepted as written (defer MFA, placeholder only); matrix WP-10 matches | §0.2 | — | Consistent; no placeholder toggle ships |
| A-45 | 12 §3 calls OD-A10 "(new)"; register §1 shows it as AR-OD-A10 | 12; register §0.1 | Owner answer AR-OD-A8 subsumes the sequencing question | AR-OD-A10 is answered by AR-OD-A8; nothing to ask |
| A-PH15 | Matrix WP-07 "Phase 15 operator console → proposed S5"; Phase 15 is merged (PR #31 `2072dbf`) | 09 §2 | Phase 15 code lives in `web/dashboard/`; TBR-19 uncommitted | Framework only; no conflict |
| A-01-F2 | 01 F-2 "No source-type vocabulary exists" | 01 §3 | C0 added it at `e3c0730` (`models.py:222–330`) | **Superseded by C0**; F-2 stands for the `d69e799` baseline only |

---

## 8. Coding-agent execution protocol

### 8.1 Kickoff card (read this if you read nothing else)

- **Invariant line:** *SabiRoute decides, LiteLLM executes; money is integer micro-USD, `ROUND_HALF_UP`, negative cost refused before conversion, durable idempotency with a unique reference; flags `cloud_account.enabled`, `billing.enabled`, `console.writes_enabled`, `source_typing.enabled` stay default-off; no new write route beyond TBR-14; no new phase number; no Git action without explicit owner instruction; never edit `PHASE_MAP.md`, `APPROVALS.md` or accepted docs.*
- **Slice order:** `WP-00 record → C0 [DONE e3c0730; acceptance record owed] → WP-01/S0 → WP-02/S1 → WP-03/S2 → WP-04/S3 → WP-05/S4a (after WP-06/S4b complete before enablement) → WP-07/S5, WP-08/S6, WP-09/S8, WP-10/S10, WP-11 → WP-12 (Lantern overlap) → WP-13/S9, WP-14/S7 (conditional, default defer) → WP-15 (out of v1)`.
- **Gates:** accepted spec in `APPROVALS.md` + phase number (owner) → build → focused suites → `pytest -q --ignore=tests/test_harness_conformance_r2b.py` → `ruff check src tests` → `mypy src` → migration + rollback proof + `SABIROUTE_TEST_PG_URL` run → flag-off proof → evidence pack → ledger row. COMPLETE only when the gate passes **and** the acceptance entry exists.
- **Commands:** see §6.1 (copy verbatim). Starting state: branch `feat/operation-compass-c0-source-typing`, HEAD `e3c0730`; do not switch, commit, merge, rebase or push.

### 8.2 Read order (one slice at a time)

1. This file §2, §3.2 (your slice's row), §4 (your slice's contract), §5.1 (your slice's decisions).
2. `docs/research/dashboard-synthesis-2026-12-21/CONSOLIDATED_OWNER_DECISION_REGISTER.md` §0.1, §0.4, §0.5 — and the rows for your slice only.
3. `docs/planning/OPERATION_GLASSHOUSE_BUILD_BRIEF.md` §2, §3, §4 row for your slice.
4. Your slice's scope spec if one exists (`C0_SOURCE_TYPING_SCOPE_SPEC.md`, `S0_ACCOUNT_PERSISTENCE_SCOPE_SPEC.md`, or the spec named in the acceptance entry).
5. The audit pack sections your contract cites (04 slice, 11 row, 13 §2, 06 risks); for Compass findings, only the research section your contract names (04, 05, 06, 07 §5, 08, 09, 10, 11, register).
6. The code files in your contract's "files, insertion points", read before editing; re-verify every line number.

Do not re-read the 13 research files as background. Do not re-open answered decisions. Do not read `.env`.

### 8.3 The slice loop

1. **Confirm the gate:** is the acceptance entry in `APPROVALS.md` present for this slice and is a phase number recorded? If not → stop (record `BLOCKED: acceptance owed`).
2. **Baseline:** record branch/HEAD/`git status --short`; run the focused suites and the §6.1 commands; note counts.
3. **Build only the scope fence** of §4 for that slice. If you need something outside the fence, stop and write it as a scope question.
4. **Tests first or alongside:** add the named test file(s) and names from the contract; keep every listed regression suite green.
5. **Gate:** §6.2 checklist; fill the §6.3 ledger row in the evidence pack.
6. **Report:** diff summary, test output, migration diff, risk-register delta, remaining-unverified list, `[BE-check]` items resolved or still open.
7. **Stop.** Do not start the next slice without its own acceptance entry.

### 8.4 Stop conditions (hard stops)

- No acceptance entry / no phase number for the slice → stop.
- Slice is conditional (WP-13, WP-14) with no owner opt-in → stop; WP-15 → never start.
- A change would add a write route beyond TBR-14, flip a default flag, alter an existing column, add a dependency, or touch an accepted document → stop.
- A `PROPOSED` item in §5.3 is unresolved and the slice cannot isolate it → stop and ask.
- Tests fail in a way that needs a change outside the fence → stop; do not "fix" unrelated files (including the two pre-existing dirty files and the pin-drift test).
- Any Git action is requested implicitly → stop; only the owner's explicit instruction authorises it.

### 8.5 Evidence

- Write evidence under `artifacts/operation-glasshouse-<slice>-<date>/` (untracked; do not delete or move other artifacts); one ledger row per slice (§6.3); label facts vs inference (`file:line` for every claim); list what is not proven.
- Never write secret material, `.env` values, raw keys or PANs into evidence, logs or tests.

### 8.6 Prohibited (repeat of the invariants that are most often broken)

- Editing `PHASE_MAP.md`, `APPROVALS.md`, the research files, the audit pack, the register, the C0/S0 spec headers or any accepted doc.
- `git commit`, `push`, `merge`, `rebase`, `branch`, `checkout`, `stash`, `reset`, `clean`, `amend` — none without an explicit owner instruction in the slice record.
- Turning on `cloud_account.enabled`, `billing.enabled`, `console.writes_enabled`, `source_typing.enabled`, or adding a config key that turns one on by default.
- Reusing `monitoring/webhooks.py`'s HMAC-SHA256 `signature_header` for Paystack (WP-05 uses SHA512) or importing a provider SDK.
- Treating C0 as acceptance-complete because it is committed, or treating a green test run as an acceptance entry.

---

*End of blueprint. Status: DRAFT. No implementation, migration, code, schema, test, config or accepted-document change was made to write it; no Git action was taken; no phase number was created.*
