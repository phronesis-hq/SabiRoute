# S3 — Workspace budgets and single evaluation order scope spec (DRAFT for owner acceptance)

**Name disambiguation:** this is the S3 slice (Operation Glasshouse WP-04; readiness matrix WP-04; AR-OD-A8 order C0 → WP-01/S0 → WP-02/S1 → WP-03/S2 → **WP-04/S3** → WP-05/S4a). It is not the older Phase 57 "S3" wording, not the TBR-19 slices named S1/S2/S3 in `APPROVALS.md:635`, and not any TBR-19 Wave work package. It builds on accepted S0 (WP-01, `APPROVALS.md:1326`, Phase 58), accepted S1 (WP-02, `APPROVALS.md:1344`, completed `APPROVALS.md:1365`) and accepted S2 (WP-03, `APPROVALS.md:1398–1422`, Phase 80).

**Status:** **Accepted (2026-12-22, owner) — Phase 82** (`APPROVALS.md`, entry "Operation Glasshouse WP-04/S3", verbatim acceptance). All P-S3-01…P-S3-24 confirmed as proposed; Phase 82 assigned under AR-OD-A9. Originally drafted 2026-12-23 as DRAFT for owner acceptance. The `PROPOSED — owner confirmation needed` tags in the sections below are kept as written at draft time; the owner's acceptance line resolves them as proposed.
**Date:** 2026-12-23 · **Owner:** SabiRoute owner
**Proposed phase (owner assignment at acceptance, AR-OD-A9):** **Phase 81 `PROPOSED — owner confirmation needed`** — checked 2026-12-23: `APPROVALS.md` assigns Phase 78 (C-WP-01, `:1369`), Phase 79 (C-WP-02, `:1426`) and Phase 80 (S2, `:1398`); **no Phase 81 or Phase 82** appears in `APPROVALS.md`, `PHASE_MAP.md` or any `*SCOPE_SPEC.md` (grep 2026-12-23; `PHASE_MAP.md` stops at Phase 77 in its own table). The build prompt expected 82; that number is not recorded anywhere in the repository. If the owner reserves 81 for another slice, Phase 82 is the next unused; the draft claims neither.
**Base:** `main` @ `d69e799` (only base branch, CR-OD-G2); working branch `feat/operation-compass-c0-source-typing` @ `e3c0730`, with C0 committed and S0, S1, S2, Compass C-WP-01/C-WP-02 uncommitted in the working tree. `feat/sabiroute-routing-foundation` is stale, not used. Line numbers below are at that working tree (2026-12-23) and must be re-read before editing.

---

## 0. Open choices — all `PROPOSED — owner confirmation needed`

| Id | Open choice | Proposed default | Section |
|---|---|---|---|
| P-S3-01 | **Phase number** | None claimed; owner assigns at acceptance (AR-OD-A9). 81 is the next unused number; 82 if 81 is reserved. | Header |
| P-S3-02 | **Route / method ceiling** | Exactly four new tenant routes (2 reads, 2 writes), all in new `src/sabiroute/api/tenant_budgets.py`, all behind `cloud_account.enabled` and tenant-session only: `GET /admin/workspaces/{ws_id}/budgets`, `PUT /admin/workspaces/{ws_id}/budgets`, `PATCH /admin/workspaces/{ws_id}/settings`, `GET /admin/workspaces/{ws_id}/budgets/activity`. No change to TBR-14 routes, operator `/admin/api-keys/*` routes or S1/S2 routes. The two writes need an explicit owner line because they are tenant write routes beyond TBR-14 (blueprint §3.2 stop condition). | §4 |
| P-S3-03 | **Revision id and tables** | `0014-wp04-workspace-budgets`: new tables `sabiroute_workspace_budgets`, `sabiroute_workspace_settings`, `sabiroute_workspace_budget_reservations` (P-S3-07). No existing table or column altered, no backfill. | §6 |
| P-S3-04 | **Intervals and ordering rule** | Interval set `daily`, `weekly`, `monthly`, `lifetime` (CR-OD-C1). For any two configured intervals, the longer interval's limit must be `>=` the shorter interval's limit (`lifetime >= monthly >= weekly >= daily`); absent intervals impose no constraint. Duplicate interval in PUT → 422. | §5.2 |
| P-S3-05 | **Unit and field names** | Integer micro-USD everywhere (I-04): request/response field `limit_micro_usd` (`Integer`/`BigInteger >= 1`). Blueprint §4.5's `limit_usd` / `reset_interval` are read as documentation shorthand for `limit_micro_usd` and `interval`. | §5.2 |
| P-S3-06 | **Refusal body and error envelopes** | Workspace refusal is HTTP **403** with the doc 09 §2 golden body `{"detail":{"type":"budget_exceeded","message":"Workspace <interval> budget exceeded","scope":"workspace","interval":...,"limit_micro_usd":...,"spent_micro_usd":...}}`. New budget-route validation errors use the S1 envelope `{"detail":{"error":{"type","message"}}}` (422 `validation_error`, 403 `forbidden`, 404 `not_found`, 503 `tenancy_unavailable`). Existing per-key budget refusal (429 `{"error":{...}}`) is **not** changed. | §5.5 |
| P-S3-07 | **Race safety: workspace reservations table** | New `sabiroute_workspace_budget_reservations` with one row per (request_id, workspace_id, interval, period_start); reserve/reconcile/release inside one transaction mirroring the per-key path (`store.py:1888–2002`). Alternative: read-time sum only, no reservation — rejected as racy under concurrency. | §5.3 |
| P-S3-08 | **Spend source** | Workspace spend = Σ `accounted_micro_usd` of workspace reservation rows for the current period, per interval (in-flight estimates included). Alternative: read `sabiroute_request_usage` joined to `sabiroute_api_keys.workspace_id` — costlier and includes rows never admitted through the workspace gate. | §5.3 |
| P-S3-09 | **Period boundaries** | UTC. `daily` = 00:00 same day; `weekly` = Monday 00:00 (ISO week); `monthly` = 1st 00:00; `lifetime` = single unbounded period (`period_start` NULL, `period_end` NULL). | §5.3 |
| P-S3-10 | **Single evaluation order and golden test** | **Golden evaluation-order test is written and green against the unmodified request path first** (blueprint §3.2 hard stop). Target order when `cloud_account.enabled=true` and the key has a non-NULL `workspace_id`: **workspace budget → key budget → rate limit → routing** (blueprint §4.5), encoded in one function `evaluate_admission` in `security/workspace_budgets.py`. With `cloud_account.enabled=false`, and for legacy NULL-workspace keys, the existing order is preserved byte-identically (see §3.2: today's order is rate limit → free-pool eligibility → quota → main eligibility/routing → key budget). | §3 |
| P-S3-11 | **Key budget under the consolidated order** | Key budget is checked/reserved before rate limit and routing with the same worst-case estimate (`estimated_cost_usd(candidates, estimated_input, max_tokens)`, `budgets.py:44–72`); pricing unknown → existing 503 `budget_pricing_unavailable`; if a later routing gate refuses (`no_capable_deployment`, `no_healthy_deployment`), both key and workspace reservations are released before returning that 503. Key refusal stays 429 `budget_exceeded` with `window`. | §3.4 |
| P-S3-12 | **Broadest interval and webhook fields** | When more than one workspace interval is exceeded, refuse naming the broadest exceeded interval in order `lifetime > monthly > weekly > daily`. Workspace refusal emits FS-002 `budget.exhausted` (`monitoring/webhooks.py:36`, `emit` `:143`) with `key_id`, `window=<interval>`, `request_id`, `scope="workspace"`, `workspace_id`, `limit_micro_usd`, `spent_micro_usd`. Existing key-budget event payload is unchanged (no new field). | §5.5 |
| P-S3-13 | **`include_byok_spend`** | Column on `sabiroute_workspace_settings`, `Boolean NULL DEFAULT false`. Readable and writable through `PATCH …/settings`; inert in v1 because BYOK is out of v1 (CR-OD-C3 = N/A, CR-OD-P1 = AR-OD-A7 = No) and no BYOK rows exist. Default stays false; never defaulted true. | §5.7 |
| P-S3-14 | **Auth and capability mapping** | Tenant session (`sabi_session` cookie) + `X-Sabi-Tenant-Request: 1` on non-GET (S1 P-S1-12), request-time 403 `cloud_account_disabled` when the flag is off. `GET …/budgets` = existing `Capability.WORKSPACE_READ` (all six roles); `PUT …/budgets` and `PATCH …/settings` = existing `Capability.ORG_EDIT` (org_owner, org_admin only — CR-OD-C2); `GET …/budgets/activity` = one new `Capability.WORKSPACE_BUDGET_ACTIVITY` (`workspace:budget:activity`) held by org_owner, org_admin, workspace_admin. S1's `_resolve_caller` is reused through two small public wrappers added to `api/tenant_admin.py` (additive, no S1 behaviour change). | §4 |
| P-S3-15 | **Tenant audit** | Successful `PUT …/budgets` writes one `sabiroute_tenant_audit` row with new action `workspace.budget_updated`; successful `PATCH …/settings` writes one with `workspace.settings_updated` (both appended to `AUDIT_ACTIONS`, `tenancy_store.py:206–231`), carrying `organisation_id`, `workspace_id`, `actor_member_id`, `target_type="workspace_budget"`/`"workspace_settings"`, `target_id=ws_id`, `request_id`; no limits' amounts in the row. Reads and refusals write no audit row (S1 pattern). | §5.6 |
| P-S3-16 | **RLS in `0014`** | No RLS policy in `0014`, same as accepted P-S2-15; owner predicate P-01 still open. Predicate helper stays isolated for a later slice. | §6 |
| P-S3-17 | **Activity route** | `GET …/budgets/activity` returns a bounded, read-only list (default last 30 days, max 200 rows) of budget-refusal events derived from `sabiroute_request_usage` rows of keys in the workspace with `failure_category='budget_exceeded'` (and workspace refusals if recorded); no new event table. Alternative: defer the route. | §5.8 |
| P-S3-18 | **Frontend** | No UI change in S3. The Budgets page (blueprint §4.5 frontend bullet) belongs to Compass C-WP-05 / Lantern and is excluded. | §8 |
| P-S3-19 | **Operator boundary** | Operator admin routes and `KeyAuditLog` unchanged; the operator credential does not open the new tenant routes and the tenant session does not open operator routes. Existing operator-managed per-key budgets (`api/admin.py:2226–2312`) unchanged. | §4 |
| P-S3-20 | **Migration-test tail edits** | Chain-tail assertions in `tests/test_store_migrations.py:229–234`, `tests/test_usage_source.py:159–161`, `tests/test_s0_account_persistence.py:74–79` move to include `0014`; `tests/test_schema_validators.py` table inventory gains the new tables (same pattern accepted at S1/S2). | §7 |
| P-S3-21 | **Test and evidence paths** | New `tests/test_s3_workspace_budgets.py`; evidence `artifacts/operation-glasshouse-wp04-s3-<build-date>/` in the blueprint §6.3 ledger format plus the PostgreSQL-opt-in run. | §7 |
| P-S3-22 | **Rollback** | New tables only. Revert build; reverse SQL in `REVERSE_SQL_0014` drops the three tables (FK order); `0014` row in `sabiroute_schema_versions` left in place per WP-01 pattern. Flag never turned on. | §9 |
| P-S3-23 | **Flags** | No new flag, no flag flip: reuse `cloud_account.enabled` (default `false`, `config/models.py:1010–1019`). Flag-off request path and routes stay byte-identical to today. | §3.3 |
| P-S3-24 | **`_REQUEST_USAGE` write coverage** | Confirm in the build that every request path that can be admitted under `cloud_account.enabled=true` writes a usage row or a workspace reservation, so the workspace spend cannot be bypassed by a secondary route (e.g. `api/chat.py`, streaming failure paths). If a path is found, it is listed in evidence and asked as a scope question rather than patched here. | §2.1 |

---

## 1. Goal

Give each tenant workspace (S0 `sabiroute_workspaces`) optional spend ceilings per interval — `daily`, `weekly`, `monthly`, `lifetime` — with save-time ordering validation, a workspace read/write API on the S0/S1 tenant plane behind `cloud_account.enabled`, and **one evaluation function** used by the `/v1` request path whose order is `workspace budget → key budget → rate limit → routing`. Workspace refusal is a typed 403 `budget_exceeded` naming the broadest exceeded interval and emitting FS-002 `budget.exhausted`. Existing per-key budget reserve/reconcile/release (`store.py:1888–2002`, `completions.py:1299`, `1582`, `1698`, `2196`, `2211`) is preserved and extended, never removed. `include_byok_spend` exists with default `false`.

Done means: a workspace owner/admin can set an ordered budget set and a member cannot; a key in a workspace with an exhausted interval is refused 403 naming the broadest exceeded interval before key budget, rate limit and routing; a key budget refusal still returns today's 429; a concurrency test cannot oversubscribe an interval; a legacy key with no workspace, and every request while `cloud_account.enabled=false`, behaves exactly as today; a golden evaluation-order test pins the order; cross-tenant workspace ids return the same 404 as unknown ids; the migration applies twice idempotently and reverses.

## 2. Verified starting point (working tree, 2026-12-23)

| Fact | Evidence |
|---|---|
| Schema chain ends at `0013-wp03-api-key-tenant-extensions`; migrations are tuples in `SCHEMA_MIGRATIONS` in `security/store.py` (no `src/sabiroute/db/` directory); new tables registered in `_METADATA` and created by `_METADATA.create_all` in `ensure_schema_in_connection` | `store.py:482–519` (tail `:517–518`), `:911`, `:945`; S2 ledger |
| S0 workspace table: `sabiroute_workspaces(id, organisation_id FK NOT NULL, name, slug, is_default, mode, created_at, archived_at)` with `(organisation_id, slug)` unique and one-default partial index | `store.py:373–408`; `Workspace` dataclass `tenancy_store.py:128–137`; `get_workspace(organisation_id, workspace_id)` scopes by organisation `:575–580` |
| Tenant tables from S1: `sabiroute_sessions`, `sabiroute_login_attempts`, `sabiroute_tenant_audit`; `REVERSE_SQL_0012` exists | `store.py:523–597`; `REVERSE_SQL_0013` `:600–607` |
| Per-key budget tables: `sabiroute_api_key_budgets(key_id PK, daily_tokens, monthly_tokens, daily_cost_usd NUMERIC(20,10), monthly_cost_usd, updated_at)` and `sabiroute_budget_reservations(request_id, key_id, window_kind, window_start PK, reserved_tokens, accounted_tokens, estimated_cost_usd, accounted_cost_usd, created_at, lineage_id)` | `store.py:1017–1041` |
| Budget store API: `get_budget` `:1820`, `set_budget` `:1838`, `get_budget_usage` `:1866`, `reserve_budget` `:1888–1953` (lock row `with_for_update`, sums reservations per daily/monthly window, denies `*_tokens_exceeded` / `*_cost_exceeded` / `*_pricing_unknown` / `budget_changed`), `reconcile_budget` `:1955`, `release_budget` `:1991`; key-budget schema is **tokens + cost USD, daily + monthly only** — no weekly/lifetime, no workspace dimension | `store.py:1888–2002`; `security/keys.py:438–457` protocol |
| Budget estimation helpers: `estimate_input_tokens`, `estimated_cost_usd(deployments, input_tokens, max_output_tokens)` (worst-case max over candidates; `None` when any price is missing) | `security/budgets.py:14–72` |
| Request usage table holds per-request `key_id`, `created_at`, `estimated_cost_usd`, `actual_cost_usd`, `cost_source`, `failure_category`; rows written at `store.py:2201`; no `workspace_id` column (workspace reachable via `sabiroute_api_keys.workspace_id`) | `store.py:88–126`, `:2201`; S2 `api_keys.workspace_id` (`store.py:64–70`) |
| Current admission order in `chat_completions` (`completions.py:949`): **(1)** rate limit `get_rate_limit` + `rate_limiter.admit` `:1741–1777` (429 `rate_limit_exceeded`); **(2)** free-pool `evaluate_candidates` `:1995`; **(3)** Free Chat quota `quota_reserve` `:2054` (429 `quota_exceeded`); **(4)** main `evaluate_candidates` `:2119` → 503 `no_capable_deployment` / `no_healthy_deployment`; **(5)** key budget pricing check and `budget_reserve` `:2170–2196` → 429 `budget_exceeded`; **(6)** idempotency claim `:2311`; cache hit after admission. Settlement `reconcile_budget` at `:1299`; `release_budget` at `:1290`, `:1582`, `:1698`, `:2211` | `api/completions.py` |
| Key-budget refusal body today: `_error_response(429, "The API key's configured budget would be exceeded.", "budget_exceeded", window=<daily\|monthly>)` → `{"error":{"message","type","window"}}`; emits `state.webhooks.emit("budget.exhausted", key_id=…, window=…, request_id=…)` | `completions.py:2281–2303`; `completion_helpers.py:143–153`; `monitoring/webhooks.py:36, 143` |
| Target contract in the blueprint: `workspace budget → key budget → rate limit → routing`; refusal **403** `budget_exceeded` naming the broadest exceeded interval; `include_byok_spend` default false; per-key budgets preserved; crash-release paths unchanged; hard stop before touching admission order without the golden order test | blueprint §3.2 (WP-04 row), §4.5 (`:354–370`); doc 05 §5 (`:94–98`); doc 09 §2 golden (`:41`), §6 routes (`:106–115`); matrix WP-04 (`:75–84`) |
| Owner decisions: CR-OD-C1 intervals + strict ordering, CR-OD-C2 Org Owner/Admin edits only, CR-OD-C3 N/A with default exclude, CR-OD-C4 403 shape naming broadest interval | consolidated register `:131–134` |
| Tenant plane: `tenant_auth_router` `/admin/auth`, `tenant_org_router` `/admin` (`tenant_admin.py:65–66`); `_resolve_caller` `:203`, `_caller_read` `:235`, `_require` `:240`; router has `GET/PATCH /org/workspaces/{workspace_id}`, `POST …/archive`, `GET/PUT/DELETE /workspaces/{workspace_id}/members…` `:1092–1300`; tenant error envelope `_error` → `HTTPException(detail={"error":{"type","message"}})` `:74–80`; cookie `sabi_session`, CSRF `X-Sabi-Tenant-Request` `:60–61`; routers included only when `cloud_account.enabled` (`main.py:561–566`) | `api/tenant_admin.py`; `main.py` |
| Role capabilities: `Capability` 20 values incl. S2 key capabilities (`tenant_authorize.py:20–33`); `authorize(capability, grants, *, workspace_id=None)` `:138`; `WORKSPACE_READ` held by all six roles; `ORG_EDIT` by org_owner and org_admin only; `ORG_AUDIT_READ` by org_owner/org_admin/org_viewer (not workspace_admin); `workspace_admin` holds `WORKSPACE_READ/EDIT/MEMBERS_READ/MEMBERS_EDIT` + S2 key caps | `security/tenant_authorize.py:35–129` |
| `AUDIT_ACTIONS` closed vocabulary incl. S2 `key.*` actions; `write_audit` `:1257`; `list_audit` `:1296` | `security/tenancy_store.py:206–231` |
| Flag: `CloudAccountSettings.enabled: bool = False`, `extra="forbid"`, frozen | `config/models.py:1010–1019` |
| Accepted slice records: S0 Phase 58 (`APPROVALS.md:1326`), S1 (`:1344`, completed `:1365`), S2 Phase 80 (`:1398–1422`); no Phase 81/82 recorded | `docs/planning/APPROVALS.md`; `PHASE_MAP.md` |
| Test anchors: `test_security_budgets_estimation.py` 15, `test_r6_settlement_integrity.py` 6, `test_quotas_admission.py` 15, `test_rate_limit.py` 7, `test_pl12_t5_idempotency.py` 7, `test_s2_tenant_scoped_keys.py` 23, `test_s1_sessions_and_roles.py` 28, `test_s0_account_persistence.py` 20, `test_store_migrations.py` 13, `test_schema_validators.py` 17, `test_usage_source.py` 12 (counts by `grep -c '^def test_'`, 2026-12-23) | `tests/` |

### 2.1 `[BE-check]` items touched by this slice

| # | Claim to verify at build | How |
|---|---|---|
| S3-a | `candidates` and the candidate deployment list are already materialised before the point where the key budget reserve currently runs, so a pre-routing workspace/key reserve can compute the same worst-case estimate | read `completions.py:1950–2200`; compare `estimated_cost_usd` inputs before and after the reorder |
| S3-b | No other request path calls `reserve_budget` / `reconcile_budget` / `get_budget_usage` (only `completions.py` and `api/admin.py:539, 2281`) and no second admission implementation exists | `grep -rn "reserve_budget\|reconcile_budget\|get_budget_usage" src` |
| S3-c | Every request admitted under the new gate writes a `sabiroute_request_usage` row or a workspace reservation row (streaming, cache hit, failure, `api/chat.py`, jobs) — see P-S3-24 | inspect `store.py:2201` callers; run a workspace-spend test hitting a cache hit and a streamed request |
| S3-d | `sabiroute_api_keys.workspace_id` is populated for every tenant-created key and NULL for legacy keys after S2 | `security/keys.py` `ApiKeyRecord.workspace_id`; `test_s2_tenant_scoped_keys.py` legacy test |
| S3-e | `_METADATA.create_all` + `ensure_schema_in_connection` creates new tables on both SQLite and PostgreSQL in the WP-01 pattern, and `check_schema` / `_REQUIRED_COLUMNS` needs entries for the new tables | `store.py:911–960`, `:1268`, `tests/test_schema_validators.py` |
| S3-f | No other test pins the exact migration tail or the `sabiroute_request_usage.failure_category` vocabulary for the activity route | `grep -n "0013-wp03\|failure_category" tests` |
| S3-g | `webhooks.emit` accepts arbitrary keyword fields (`scope`, `workspace_id`, `limit_micro_usd`, `spent_micro_usd`) and existing `budget.exhausted` tests assert only the current keys | `monitoring/webhooks.py:143–168`; webhook tests |
| S3-h | `ORG_EDIT`-only authorization via `authorize(ORG_EDIT, caller.grants)` refuses every workspace-scoped role and both viewers (no workspace-scoped grant carries `ORG_EDIT`) | `tenant_authorize.py:35–129`; role-matrix test |

## 3. Evaluation order and the single evaluation function (P-S3-10, P-S3-11, P-S3-23; `PROPOSED — owner confirmation needed`)

### 3.1 Why this is the risky part

Today the request path checks **rate limit first, key budget almost last** (`completions.py:1741–1777` then `:2196`), with Free Chat quota and routing eligibility in between. Blueprint §4.5 and doc 05 §5 require **workspace budget → key budget → rate limit → routing**. Reaching that order changes which typed refusal a caller sees when two gates would both refuse (e.g. rate-limited *and* over budget; over budget *and* no healthy deployment), and therefore changes observable behaviour for existing per-key budgets. Blueprint §3.2 makes this a hard stop: no admission-order edit before a golden order test exists. This spec therefore splits the work in two gated steps.

### 3.2 Step A — golden evaluation-order test first (no behaviour change)

- Add `test_evaluation_order_golden_legacy_path` to the new test file and run it against the **unmodified** request path before any code edit. It records and pins the existing order of outcomes as a table of (conditions → status, typed error, whether a key reservation row was written):
  1. rate-limited key → 429 `rate_limit_exceeded` (no key reservation row, no routing call);
  2. Free Chat quota refused → 429 `quota_exceeded`;
  3. no capable deployment → 503 `no_capable_deployment` (no key reservation row);
  4. no healthy deployment → 503 `no_healthy_deployment` (no key reservation row);
  5. key budget exceeded with a healthy deployment → 429 `budget_exceeded` with `window`, one `budget.exhausted` emission, no provider call;
  6. key budget exceeded on a key that is also rate-limited → today the rate limit wins (429 `rate_limit_exceeded`, no `budget.exhausted`);
  7. key budget exceeded on a request with no healthy deployment → today 503 `no_healthy_deployment` wins.
- The golden table is committed into the test as literal expectations; it is the baseline that proves the flag-off path is byte-identical after Step B.

### 3.3 Step B — one `evaluate_admission` function

- `security/workspace_budgets.py` owns: interval ordering validation (`validate_budget_set`), period maths (`period_bounds(interval, now)`), spend query (`workspace_spend(store, workspace_id, now)`), the pure decision (`decide_admission`: given the ordered gate results, return the first refusal and, for a workspace refusal, the broadest exceeded interval), and the async orchestration **`evaluate_admission(...)`** — the single place the order is written, returning `Admitted | Refused(status, type, body, failure_category)`.
- `chat_completions` calls `evaluate_admission(...)` once in place of its inline ordering when `cloud_account.enabled` is true **and** `identity.workspace_id` is non-NULL (tenant key). It then performs only the side effects (workspace reserve, key reserve, release on later refusal) returned by that plan.
- **Flag-off and legacy keys:** when `cloud_account.enabled` is false, or `identity.workspace_id` is NULL, the code path is the current one, unchanged line for line; Step A's golden test must still pass with identical outcomes. This keeps I-03 ("flag-off behaviour is byte-identical") and leaves operator-issued key budgets exactly as today.
- **Tradeoff (cost of the recommendation):** two orders exist in code while the flag can be off — a reader must know that the consolidated order is the cloud/tenant path. The alternatives: **(B)** apply the consolidated order to every request whenever the flag is on, including legacy keys — one order, but flips operator key-budget refusal precedence the moment the flag is enabled; **(C)** keep key budget after routing for everyone and put only workspace budget before rate limit — smaller change, but contradicts blueprint §4.5's stated order and CR-OD-C4's intent. Recommendation: as proposed (flag-gated consolidated order, legacy path preserved).

### 3.4 Consolidated order when the flag is on and the key has a workspace

1. **Workspace budget** (read + reserve in one transaction per interval) — refuse 403 on the first exceeded interval, naming the broadest exceeded one (P-S3-12). No workspace budget rows → this layer is unlimited and the step is a no-op.
2. **Key budget** — existing `reserve_budget` logic with the same estimate calculation; 429 `budget_exceeded` with `window` (unchanged body); 503 `budget_pricing_unavailable` / `budget_store_unavailable` unchanged.
3. **Rate limit** — existing limiter, 429 `rate_limit_exceeded` unchanged.
4. **Routing** — existing `evaluate_candidates` and selection unchanged (including S2 `allowed_providers` and C0 source filter).
5. If step 3 or 4 refuses after workspace/key reservations were taken, both reservations are released through the existing release helpers before the refusal response; cache hit and settlement reconcile/release both reservations exactly as the per-key path does today (`completions.py:1299`, `1582`, `1698`, `2211`), including the cancellation-compensation blocks (`:2211` path).
- Free Chat quota (`quota_reserve`, `:2054`) is a S0-hosted-chat signal keyed to a SabiChat user, not a workspace budget layer; under the consolidated path it stays immediately after rate limit and before routing. Its position is included in the golden order test.
- Pairwise order is pinned by tests: workspace-vs-key, key-vs-rate-limit, rate-limit-vs-routing, workspace-vs-routing (see §7).

## 4. API and auth contract (P-S3-02, P-S3-14, P-S3-19; `PROPOSED — owner confirmation needed`)

New router `src/sabiroute/api/tenant_budgets.py`, included in `main.py` in the same `cloud_account.enabled` block as the S1 routers (`main.py:561–566`), with the same request-time flag gate (403 `cloud_account_disabled`). Tenant session only; the operator credential never opens it. Reuse S1 resolution via two additive public wrappers in `api/tenant_admin.py` (`resolve_tenant_caller_read`, `resolve_tenant_caller_write`), each calling `_resolve_caller(..., enforce_csrf=False/True)` — no change to S1 behaviour.

| Method | Path | Capability (existing unless noted) | Roles allowed | Body / response |
|---|---|---|---|---|
| GET | `/admin/workspaces/{ws_id}/budgets` | `WORKSPACE_READ` | all six roles | 200 `{"budgets":[{"id","interval","limit_micro_usd","spent_micro_usd","period_start","period_end","exceeded"}],"include_byok_spend"}` (doc 09 §6); `period_start`/`period_end` null for `lifetime` |
| PUT | `/admin/workspaces/{ws_id}/budgets` | `ORG_EDIT` | org_owner, org_admin | Request `{"budgets":[{"interval","limit_micro_usd"}]}` full replace set; 200 validated set in the GET shape; 422 `validation_error` on ordering/limit/interval/duplicate |
| PATCH | `/admin/workspaces/{ws_id}/settings` | `ORG_EDIT` | org_owner, org_admin | Request `{"include_byok_spend": bool}`; 200 `{"include_byok_spend": bool}`; 422 on unknown fields (`extra="forbid"`) |
| GET | `/admin/workspaces/{ws_id}/budgets/activity` | **new** `WORKSPACE_BUDGET_ACTIVITY` (`workspace:budget:activity`) | org_owner, org_admin, workspace_admin | 200 `{"items":[{"at","interval","key_id","limit_micro_usd","spent_micro_usd"?}]}` read-only, bounded (P-S3-17) |

- Workspace scoping: `get_workspace(caller.organisation.id, ws_id)` first; `None` → identical 404 `not_found` whether unknown or another tenant's. Archived workspace: read allowed with its budgets; writes refused — **PROPOSED:** writes to an archived workspace return 422 `validation_error` ("Workspace is archived.").
- No new per-key route; per-key budget routes stay as accepted in S2 (tenant session already reaches them through S2 `KEY_BUDGET_WRITE`).
- Idempotency: PUT is a declarative full-set replace (repeating the same PUT is a no-op set, no duplicate rows); no money moves, so no idempotency key.

## 5. Domain rules (P-S3-04…P-S3-13, P-S3-15, P-S3-17; `PROPOSED — owner confirmation needed`)

### 5.1 Budget set
- A workspace may configure any subset of `{daily, weekly, monthly, lifetime}`; no row for an interval = unlimited at that interval.
- Each row: `id` (uuid string), `workspace_id` (FK), `interval` (String(16)), `limit_micro_usd` (BigInteger > 0), `created_by_member_id` (nullable), `created_at`, `updated_at`; UNIQUE (`workspace_id`, `interval`); index `workspace_id`.
- `PUT` validates the whole set before writing (all-or-nothing in one transaction): unknown interval, `limit_micro_usd` not an integer ≥ 1, duplicate interval, or ordering violation → 422 `validation_error`; the stored set is unchanged.

### 5.2 Ordering rule (CR-OD-C1)
- Sort configured intervals by length: `daily < weekly < monthly < lifetime`. For every pair where the longer interval is configured, `limit(longer) >= limit(shorter)` for the nearest shorter configured interval (equivalently: the sequence of configured limits is non-decreasing by interval length). Equal values are allowed (blueprint: "must be ≥").
- Examples pinned in `test_interval_ordering_validation_table`: `{daily: 5, monthly: 4}` → 422; `{daily: 5, monthly: 5}` → 200; `{weekly: 10, lifetime: 9}` → 422; `{monthly: 100}` → 200; `{daily: 1, weekly: 2, monthly: 3, lifetime: 4}` → 200; duplicate `daily` → 422; `limit_micro_usd: 0` / `-1` / `1.5` / string → 422.

### 5.3 Spend, periods and race safety (P-S3-07/08/09)
- Period bounds (UTC): daily start = today 00:00; weekly start = Monday 00:00 of the ISO week; monthly start = 1st 00:00 of the month; lifetime = one period (start/end null). `[start, end)` half-open.
- Spend per interval = Σ `accounted_micro_usd` of `sabiroute_workspace_budget_reservations` rows for (`workspace_id`, `interval`, `period_start`). Reserve inserts `reserved_micro_usd = accounted_micro_usd = estimated` inside the same transaction that locks the workspace budget rows (`with_for_update` on PostgreSQL; `engine.begin()` write serialisation on SQLite — same pattern as `reserve_budget`, `store.py:1888–1953`).
- Admission check per interval in broadest-first order before inserting: `spent + estimate > limit_micro_usd` → refuse naming the broadest exceeded interval. Estimate is the same worst-case `estimated_cost_usd(candidates, estimated_input, max_tokens)`; pricing unknown → 503 `budget_pricing_unavailable` (same typed refusal as key budget, no fabrication). A request that would write no reservation rows (no configured intervals) is admitted.
- Reconcile sets `accounted_micro_usd = actual` when the settlement cost is known; release deletes the request's rows. Both are called at the same settle/release/crash-release points as the key budget and are idempotent; a missing row is a no-op.
- Concurrency: two simultaneous requests at the limit boundary cannot both be admitted (one sees the other's in-flight reservation inside the lock). Tested with two concurrent transactions/threads.

### 5.4 Compatibility with the per-key path (blueprint §4.5; CR-OD-C1)
- Per-key budget tables, routes, reserve/reconcile/release and refusal body are untouched. Workspace evaluation **extends** them: both must pass; key refusal keeps 429 `{"error":{...,"window":...}}`, workspace refusal is 403 with the doc 09 §2 golden body.
- Estimated-cost consistency: workspace and key reservation for one request use the same estimate value computed once per request (no second pricing pass).
- Crash-release paths (`completions.py:1290`, `1582`, `1698`, `2211` cancellation compensation) release both reservations; `reconcile_budget` at `:1299` reconciles both.

### 5.5 Error taxonomy and refusal body (P-S3-06, P-S3-12)

| Status | Type | When |
|---|---|---|
| 403 | `budget_exceeded` (doc 09 §2 body: `detail` with `type`, `message`, `scope:"workspace"`, `interval`, `limit_micro_usd`, `spent_micro_usd`) | workspace interval exceeded; `interval` is the broadest exceeded interval (`lifetime > monthly > weekly > daily`) |
| 429 | `budget_exceeded` with `window` (`{"error":{...}}`, unchanged) | per-key budget exceeded (flag-off path, legacy keys, or key layer under consolidated order) |
| 429 | `rate_limit_exceeded` | existing limiter (unchanged) |
| 422 | `validation_error` (S1 envelope) | invalid PUT set, bad/duplicate interval, archived workspace write, unknown PATCH field |
| 403 | `forbidden` / `cloud_account_disabled` / `csrf_header_required` | missing capability / flag off / missing CSRF header |
| 401 | `unauthenticated` | no/invalid session |
| 404 | `not_found` / `key_not_found` | unknown or cross-tenant workspace/key id (same body) |
| 503 | `budget_pricing_unavailable` / `budget_store_unavailable` / `tenancy_unavailable` | pricing unknown / store fault / tenant store absent |
| 409 | none proposed | no unique-constraint conflict is reachable (PUT replaces within one transaction) |

Golden fixture: the exact doc 09 §2 object (`message` "Workspace daily budget exceeded" for example) stored as JSON in the test file; a test asserts byte-for-byte equality, including that `interval` is the broadest when two intervals are exceeded (`{daily: 10, monthly: 20}`, spend over both → `interval:"monthly"`).
FS-002: workspace refusal calls `state.webhooks.emit("budget.exhausted", key_id=identity.key_id, window=<interval>, request_id=request_id, scope="workspace", workspace_id=<id>, limit_micro_usd=<limit>, spent_micro_usd=<spent>)` before the response; the existing key-budget emission is unchanged. Rate-limit refusals emit nothing (unchanged).

### 5.6 Audit (P-S3-15)
- `PUT …/budgets` success → one `sabiroute_tenant_audit` row `workspace.budget_updated`; `PATCH …/settings` success → one row `workspace.settings_updated`; `AUDIT_ACTIONS` extended by those two strings. Actor = session member; `workspace_id` = path workspace; `request_id` from the S1 request id; no secret and no spend data.
- Reads (GET budgets, GET activity) and refusals write no tenant audit row.

### 5.7 `include_byok_spend` (P-S3-13; CR-OD-C3 = N/A)
- `sabiroute_workspace_settings(workspace_id PK FK sabiroute_workspaces.id NOT NULL, include_byok_spend Boolean NULL DEFAULT false, updated_at NOT NULL, updated_by_member_id NULL)`.
- Default false when no row exists. PATCH may write false or true; in v1 the value has no effect because no BYOK credential plane exists (WP-15 out of v1) and every counted row is a non-BYOK workspace key. A test asserts the default is false and that no code path treats a missing row as true.

### 5.8 Activity route (P-S3-17)
- Read-only: recent budget-refusal rows for keys in the workspace derived from `sabiroute_request_usage` where `key_id IN (keys of workspace)` and `failure_category='budget_exceeded'`, bounded to the last 30 days and at most 200 rows. If the build cannot attribute rows cheaply, the route may instead read workspace reservation rows over limit; the owner may also defer the route. No new event/policy-log table in `0014`.

## 6. Schema — revision `0014-wp04-workspace-budgets` (P-S3-03, P-S3-16; `PROPOSED — owner confirmation needed`)

Appended to `SCHEMA_MIGRATIONS` after `0013-wp03-api-key-tenant-extensions` (`store.py:517–518`). Additive tables only; no existing column altered, no backfill; tables registered in `_METADATA` so `create_all` creates them on SQLite and PostgreSQL (WP-01 pattern); `_REQUIRED_COLUMNS` / `check_schema` entries added.

| Table | Columns | Constraints / indexes |
|---|---|---|
| `sabiroute_workspace_budgets` | `id` String(36) PK; `workspace_id` String(36) FK `sabiroute_workspaces.id` NOT NULL; `interval` String(16) NOT NULL; `limit_micro_usd` BigInteger NOT NULL; `created_by_member_id` String(36) NULL; `created_at` DateTime(tz) NOT NULL; `updated_at` DateTime(tz) NOT NULL | UNIQUE (`workspace_id`, `interval`); index `workspace_id`; `limit_micro_usd > 0` checked in store (and CHECK constraint if supported on both backends) |
| `sabiroute_workspace_settings` | `workspace_id` String(36) PK FK `sabiroute_workspaces.id` NOT NULL; `include_byok_spend` Boolean NULL DEFAULT false; `updated_at` DateTime(tz) NOT NULL; `updated_by_member_id` String(36) NULL | PK `workspace_id` |
| `sabiroute_workspace_budget_reservations` | `request_id` String(36) NOT NULL; `workspace_id` String(36) FK NOT NULL; `interval` String(16) NOT NULL; `period_start` DateTime(tz) NOT NULL; `reserved_micro_usd` BigInteger NOT NULL; `accounted_micro_usd` BigInteger NOT NULL; `created_at` DateTime(tz) NOT NULL | PK (`request_id`, `workspace_id`, `interval`, `period_start`); index (`workspace_id`, `interval`, `period_start`) |

- RLS: none in `0014` (P-S3-16; P-01 predicate still open).
- Reverse SQL `REVERSE_SQL_0014` in FK order: `DROP TABLE sabiroute_workspace_budget_reservations`, `DROP TABLE sabiroute_workspace_settings`, `DROP TABLE sabiroute_workspace_budgets`; the `0014` row in `sabiroute_schema_versions` is left in place.
- Schema head note: `0014` is chosen because `0013` is already in the working-tree chain (S2). Id is fixed by this spec at acceptance (blueprint P-MIG).

## 7. Tests, gates and evidence (P-S3-20, P-S3-21; `PROPOSED — owner confirmation needed`)

New `tests/test_s3_workspace_budgets.py`:
- `test_evaluation_order_golden_legacy_path` (Step A; written first, green before any admission edit; flag-off and legacy-key outcomes identical after Step B)
- `test_evaluation_order_workspace_before_key_before_rate_limit_before_routing` (pairwise: workspace vs key; key vs rate limit; rate limit vs routing; workspace vs routing; `evaluate_admission` is the only order)
- `test_workspace_refusal_is_403_broadest_interval_and_matches_golden_fixture`
- `test_budget_exhausted_webhook_event_emitted` (workspace fields; key event payload unchanged)
- `test_interval_ordering_validation_table` (all examples in §5.2)
- `test_workspace_budget_put_replaces_set_and_bad_input_leaves_set_unchanged`
- `test_workspace_budget_edit_owner_admin_only_role_matrix` (six roles + operator credential)
- `test_workspace_budget_activity_workspace_admin_only` (org_owner, org_admin, workspace_admin allowed; viewer/member refused)
- `test_include_byok_spend_default_false`
- `test_cross_tenant_workspace_budget_404` (identical body to unknown, reads and writes)
- `test_flag_off_403_and_routes_absent` (`cloud_account.enabled=false` default)
- `test_workspace_budget_race_two_concurrent_admissions_cannot_oversubscribe` (SQLite; PG opt-in repeats it)
- `test_workspace_reservation_release_and_reconcile_mirror_key_budget` (success, refusal after reserve, cancellation, crash paths)
- `test_per_key_budget_reserve_reconcile_release_unchanged` (existing refusal 429 + `window`, `budget.exhausted`)
- `test_workspace_audit_rows_written_for_writes_only`
- `test_0014_upgrade_twice_and_reverse_sql_sqlite` (+ PostgreSQL opt-in)
- `test_missing_workspace_budget_is_unlimited_at_that_layer`

Also: move the migration tails in `tests/test_store_migrations.py:229–234`, `tests/test_usage_source.py:159–161`, `tests/test_s0_account_persistence.py:74–79` to include `0014`; `tests/test_schema_validators.py` gains the new tables.
Must stay green: `test_security_budgets_estimation.py` (15), `test_r6_settlement_integrity.py` (6), `test_quotas_admission.py` (15), `test_rate_limit.py` (7), `test_pl12_t5_idempotency.py` (7), `test_s2_tenant_scoped_keys.py` (23), `test_s1_sessions_and_roles.py` (28), `test_s1_tenant_isolation.py` (5), `test_s1_auth_contract.py` (5), `test_s0_account_persistence.py` (20), `test_store_migrations.py` (13), `test_schema_validators.py` (17), `test_usage_source.py` (12), full suite excluding the known pin-drift `tests/test_harness_conformance_r2b.py` (2 known failures only).

Gates before COMPLETED (blueprint §6.2): focused suites; full pytest excluding pin-drift; pin-drift check; `0014` upgrade ×2 + `check_schema` + `REVERSE_SQL_0014` + re-upgrade on SQLite **and** PostgreSQL; `SABIROUTE_TEST_PG_URL` opt-in run; flag-off proof (routes absent/403; golden order unchanged; existing key budget tests unchanged); `ruff check src tests`; `mypy src`; evidence pack at `artifacts/operation-glasshouse-wp04-s3-<build-date>/` with `COMPLETED_LEDGER.md` (blueprint §6.3), focused log, full log, pin-drift log, PG-opt-in log, migration proof, golden/pairwise order output, refusal JSON fixture, role matrix output, race test output, ruff/mypy logs.

## 8. Out of scope (restated)

S4+ billing/wallet/ledger/checkout; Compass UI and any `web/**` change (C-WP-05 owns the Budgets page); new flags or any flag flip; `PHASE_MAP.md`; accepted docs/specs beyond this file; S1/S2 rewrite; operator `/admin/api-keys/*` changes; TBR-14 extension; new key format; BYOK enforcement or credential plane (WP-15 out of v1); member-level budgets via guardrails (WP-14 deferred); spend alerts (S-BUD-08); notifications; exports; analytics; RLS policy text (P-01); new dependencies; edits to TBR-14, Lantern or Compass working-tree files.

## 9. Rollback (P-S3-22; `PROPOSED — owner confirmation needed`)

New tables only; no existing data touched; flag never turned on. Production rollback = revert the build (the three tables are harmless to existing code). Dev/test reverse SQL (`REVERSE_SQL_0014`): `DROP TABLE sabiroute_workspace_budget_reservations; DROP TABLE sabiroute_workspace_settings; DROP TABLE sabiroute_workspace_budgets;` (PostgreSQL and SQLite; `0014` row left in `sabiroute_schema_versions`).

## 10. Owner gate (checkboxes) and sign-off choices

- [x] Owner accepts `docs/planning/S3_WORKSPACE_BUDGETS_SCOPE_SPEC.md` in `docs/planning/APPROVALS.md` and assigns the phase number under AR-OD-A9 (**P-S3-01**: 81 next unused; 82 if 81 is reserved; none claimed here).
- [x] WP-03/S2 is COMPLETE and untouched (`APPROVALS.md:1398`); AR-OD-A8 order C0 → WP-01/S0 → WP-02/S1 → WP-03/S2 → **WP-04/S3** → WP-05/S4a.
- [x] **P-S3-02** route ceiling: exactly four new tenant routes (2 reads, 2 writes) in `api/tenant_budgets.py`; explicit owner line for the two writes (`PUT …/budgets`, `PATCH …/settings`) beyond TBR-14; no change to TBR-14 or operator routes.
- [x] **P-S3-03/04/05/06** revision `0014-wp04-workspace-budgets`; intervals and ordering rule; micro-USD integer unit; 403 golden refusal body vs 422 S1 envelope.
- [x] **P-S3-07/08/09** reservations table, spend source, UTC period boundaries.
- [x] **P-S3-10/11** golden evaluation-order test first; consolidated order workspace → key → rate limit → routing only when `cloud_account.enabled=true` and key has `workspace_id`; legacy/flag-off path byte-identical; key-budget release after later refusal; (or choose alternative B/C).
- [x] **P-S3-12/13** broadest interval + webhook fields; `include_byok_spend` default false, inert in v1.
- [x] **P-S3-14/15/16/17** auth/capability mapping incl. new `WORKSPACE_BUDGET_ACTIVITY`; tenant audit actions; no RLS in `0014`; activity route scope.
- [x] **P-S3-18/19/20/21/22/23/24** no UI; operator boundary; migration-tail test edits; test/evidence paths; rollback; no new flag/no flip; usage-write coverage check.
- [x] Builder does not edit S1/S2/S0 accepted specs, `web/**`, `PHASE_MAP.md`, accepted docs, or config beyond the S3 entry/status; flags stay false; no commit/merge/rebase/push.

**Exact sign-off choices for the owner:** (1) accept this spec and assign the phase (81 or 82); (2) P-S3-02 — allow the four tenant routes including the two writes; (3) P-S3-03 — `0014-wp04-workspace-budgets` with the three new tables (incl. reservations); (4) P-S3-06 — 403 doc 09 §2 golden body and S1 envelope for validation errors; (5) P-S3-10 — golden test first and flag/workspace-gated consolidated order (or alternative B one order for all when flag on, or C keep key budget after routing); (6) P-S3-14 — new `workspace:budget:activity` capability for org_owner/org_admin/workspace_admin; (7) P-S3-17 — activity route as read from usage rows or defer; (8) P-S3-16 — no RLS in `0014`; (9) P-S3-23 — no new flag, reuse `cloud_account.enabled` default-off.

## 11. Traceability

CR-OD-C1 · CR-OD-C2 · CR-OD-C3 (N/A) · CR-OD-C4 · CR-OD-R1 · CR-OD-P1 = AR-OD-A7 · AR-OD-A8 · AR-OD-A9 · I-03 (flags default-off) · I-04 (micro-USD) · I-09/RLS (P-01 open) · I-12 (TBR-14 unchanged) · I-13 (write route gated) · I-18 (additive migrations) · I-22 (no Git action) · readiness matrix WP-04 (`:75–84`) · blueprint §3.2 WP-04 row · §4.5 (`:354–370`) · §5.3 P-04 (include_byok_spend default false) / P-MIG · §6.1–§6.3 (gates, ledger) · doc 05 §5 (`:94–98`) · doc 09 §2 (`:41`), §6 (`:106–115`) · FS-002 `budget.exhausted` (`docs/planning/FS-002_event_webhooks.md:66`) · accepted S0 spec (`APPROVALS.md:1326`) · S1 spec · S2 spec §0 P-S2-15, §5.6 · S2 ledger `artifacts/operation-glasshouse-wp03-s2-2026-12-22/COMPLETED_LEDGER.md`.

## 12. `[BE-check]` register for S3

| # | Claim to verify at build | How |
|---|---|---|
| S3-a | Candidate deployments are available before the new pre-routing reserve so the worst-case cost estimate is unchanged | read `completions.py:1950–2200`; test estimate equality before/after |
| S3-b | `reserve_budget` / `reconcile_budget` / `get_budget_usage` are called only from `completions.py` and `api/admin.py` | grep `src`; no second admission path |
| S3-c | Every request path admitted under the cloud gate writes a workspace reservation or usage row (P-S3-24) | callers of `store.py:2201`; cache-hit/stream/failure tests; list any uncovered path in evidence |
| S3-d | Tenant keys carry `workspace_id`; legacy keys are NULL | `ApiKeyRecord` and S2 legacy test |
| S3-e | New tables are created by `_METADATA.create_all` on SQLite and PostgreSQL and covered by `check_schema` / `_REQUIRED_COLUMNS` | `store.py:911–960`, test fits |
| S3-f | No other test pins the `0013` migration tail or the usage `failure_category` vocabulary beyond the named files | grep tests |
| S3-g | `webhooks.emit` accepts the extra workspace fields and existing `budget.exhausted` tests assert only current fields | `monitoring/webhooks.py:143–168`; run webhook tests |
| S3-h | `ORG_EDIT` refuses all workspace-scoped grants and viewers | `tenant_authorize.py`; role-matrix test |
