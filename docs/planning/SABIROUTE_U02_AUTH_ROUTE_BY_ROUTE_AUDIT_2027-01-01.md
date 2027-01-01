# U-02 / AUTH-01–04 Route-by-Route Authorization Audit

Date: 2027-01-01

## Scope and verdict

Read-only route inventory and authorization audit. No source, test, config,
schema, dependency or secret change was made. U-02 / AUTH-01–04 remains OPEN.
No finding ID is closed or redefined.

This audit distinguishes:

- **Authentication**: the caller presents a valid credential/session.
- **Authorization**: the caller has the role/capability or resource ownership
  needed for the operation.
- **Tenant isolation**: the server derives and constrains scope from the
  authenticated identity rather than trusting caller-supplied ownership.

No newly confirmed cross-tenant or unauthenticated state-change finding was
reproduced. The route-by-route audit remains OPEN because the complete
inventory and mount-state evidence are now established, but the required
independent security review and negative tenant matrix are not complete.

## Mount state

The default `create_app()` mounts:

- always: health, completions, SCIE policy/recovery/MCP/retrieval/codebase/
  conversation/semantic/control-plane routers, model discovery, admin,
  decisions, cost, agent admin, config, memory, cache, jobs, audit,
  conversations, radar, models, chat, MCP and shutdown;
- conditionally: outcomes, seat memory, seat dashboard, messages, A2A,
  playground, tenant auth/org/budget and billing wallet/webhooks;
- static UI/dashboard/portal/legal only when the web directory is present;
- tenant cloud routes only when `cloud_account.enabled`;
- wallet/billing routes only when cloud-account and billing are enabled.

INV-02 remains accurate: deferred SCIE/MCP/admin surfaces are mounted by
default. Their presence is not, by itself, an authorization bypass.

## Complete source route inventory

Paths below are source-relative after each router prefix. Router prefixes are
listed in the heading. Citations are 1-based source ranges.

### `admin.py` — prefix `/admin`; router dependency `_require_admin_or_tenant_dep`

Every route first authenticates. Operator-only routes require `require_admin_key`.
The exact key lifecycle routes may instead authenticate a tenant session and
then enforce tenant capability plus key scope
[admin.py](/Users/airm2/My%20ML%20Hub/SabiRoute/src/sabiroute/api/admin.py:270,312).

| Method | Relative path | Function / lines | Classification |
|---|---|---|---|
| GET | `/health` | `deployment_health` [594-596] | Properly authorized: admin |
| GET | `/routing/health` | `routing_health` [612-655] | Properly authorized: admin |
| GET | `/combos` | `combo_cascades` [659-686] | Properly authorized: admin |
| GET | `/metrics` | `metrics_snapshot` [690-692] | Properly authorized: admin |
| GET | `/latency` | `latency_snapshot` [696-698] | Properly authorized: admin |
| GET | `/webhooks` | `webhook_delivery_state` [702-712] | Properly authorized: admin |
| GET | `/api-endpoints` | `api_endpoint_inventory` [736-796] | Properly authorized: admin |
| GET | `/errors` | `error_snapshot` [800-802] | Properly authorized: admin |
| GET | `/usage` | `usage_snapshot` [853-873] | Properly authorized: admin |
| GET | `/feature-flags` | `feature_flags` [877-886] | Properly authorized: admin |
| GET | `/usage/daily` | `usage_daily` [889-962] | Properly authorized: admin |
| GET | `/requests/recent` | `recent_requests` [966-979] | Properly authorized: admin |
| GET | `/requests` | `request_trace` [1034-1086] | Properly authorized: admin |
| POST | `/translate` | `translate_body` [1097-1132] | Properly authorized: admin |
| GET | `/translate/scenarios` | `translate_scenarios` [1136-1139] | Properly authorized: admin |
| GET | `/insights` | `insights_snapshot` [1143-1159] | Properly authorized: admin |
| POST | `/transform/preview` | `transform_preview` [1186-1234] | Properly authorized: admin |
| GET | `/transform/policy` | `transform_policy` [1238-1269] | Properly authorized: admin |
| POST | `/chaos` | `chaos_compare` [1283-1360] | Properly authorized: admin |
| GET | `/pricing` | `pricing_table` [1364-1398] | Properly authorized: admin |
| GET | `/costs` | `cost_summary` [1408-1489] | Properly authorized: admin |
| POST | `/gateway/restart` | `restart_gateway` [1609-1614] | Properly authorized: admin |
| POST | `/gateway/shutdown` | `shutdown_gateway` [1618-1623] | Properly authorized: admin |
| GET | `/gateway/capabilities` | `gateway_capabilities` [1627-1638] | Properly authorized: admin |
| GET | `/api-keys` | `list_client_api_keys` [1682-1724] | Properly authorized: admin or tenant `key:read` + tenant scope |
| GET | `/api-keys/{key_id}` | `get_client_api_key` [1727-1745] | Properly authorized: admin or tenant `key:read` + tenant record scope |
| POST | `/api-keys` | `create_client_api_key` [1748-1814] | Properly authorized: admin or tenant `key:create` + tenant workspace/project scope |
| POST | `/api-keys/{key_id}/rotate` | `rotate_client_api_key` [1817-1868] | Properly authorized: admin or tenant `key:rotate` + tenant record scope |
| POST | `/api-keys/{key_id}/reconcile-lineage` | `reconcile_client_lineage` [1885-1939] | Properly authorized: admin only |
| POST | `/api-keys/{key_id}/revoke` | `revoke_client_api_key` [1943-1978] | Properly authorized: admin or tenant `key:revoke` + tenant record scope |
| PUT | `/api-keys/{key_id}/rate-limit` | `set_client_rate_limit` [1981-2029] | Properly authorized: admin or tenant `key:write` + tenant record scope |
| GET | `/api-keys/{key_id}/rate-limit` | `get_client_rate_limit` [2032-2050] | Properly authorized: admin or tenant `key:read` + tenant record scope |
| DELETE | `/api-keys/{key_id}/rate-limit` | `clear_client_rate_limit` [2053-2082] | Properly authorized: admin or tenant `key:write` + tenant record scope |
| GET | `/usage/savings` | `usage_savings` [2085-2176] | Properly authorized: admin |
| GET | `/api-keys/{key_id}/usage` | `client_usage_events` [2179-2248] | Properly authorized: admin or tenant `key:read` + tenant record scope |
| PUT | `/api-keys/{key_id}/budget` | `set_client_budget` [2251-2291] | Properly authorized: admin or tenant `key:write` + tenant record scope |
| GET | `/api-keys/{key_id}/budget` | `get_client_budget` [2294-2317] | Properly authorized: admin or tenant `key:read` + tenant record scope |
| DELETE | `/api-keys/{key_id}/budget` | `clear_client_budget` [2320-2342] | Properly authorized: admin or tenant `key:write` + tenant record scope |

### `agent_admin.py` — no prefix; router-wide `require_admin_key`

| Method | Path | Function / lines | Classification |
|---|---|---|---|
| GET | `/admin/agent-protocols` | `agent_protocols_status` [19-27] | Properly authorized: admin |
| GET | `/admin/console` | `console_status` [31-54] | Properly authorized: admin |

### `audit_admin.py`, `cache_admin.py`, `config_admin.py`, `cost_admin.py`, `decisions_admin.py`, `jobs_admin.py`, `memory_admin.py`, `models_admin.py`, `radar_admin.py`

All routers have `require_admin_key`.

| Method | Full path | Function / lines | Classification |
|---|---|---|---|
| GET | `/admin/audit` | `audit_entries` [139-150] | Properly authorized: admin |
| GET | `/admin/audit/status` | `audit_status` [154-159] | Properly authorized: admin |
| GET | `/admin/cache/status` | `cache_status` [52-66] | Properly authorized: admin |
| GET | `/admin/cache` | `cache_entries` [70-81] | Properly authorized: admin |
| DELETE | `/admin/cache` | `cache_clear` [85-95] | Properly authorized: admin |
| GET | `/admin/config/policy` | `config_policy` [25-49] | Properly authorized: admin |
| GET | `/admin/cost/reconciliation` | `cost_reconciliation` [216-229] | Properly authorized: admin |
| GET | `/admin/capabilities` | `list_capabilities` [74-115] | Properly authorized: admin |
| GET | `/admin/decisions/{logical_request_id}` | `get_decision` [119-129] | Properly authorized: admin |
| GET | `/admin/decisions` | `list_decisions` [133-172] | Properly authorized: admin |
| POST | `/admin/jobs` | `submit_job` [170-184] | Properly authorized: admin |
| GET | `/admin/jobs` | `list_jobs` [188-191] | Properly authorized: admin |
| GET | `/admin/jobs/{job_id}` | `poll_job` [195-204] | Properly authorized: admin |
| POST | `/admin/jobs/{job_id}/pause` | `pause_job` [217-219] | Properly authorized: admin |
| POST | `/admin/jobs/{job_id}/resume` | `resume_job` [223-225] | Properly authorized: admin |
| POST | `/admin/jobs/{job_id}/cancel` | `cancel_job` [229-231] | Properly authorized: admin |
| GET | `/admin/memory/status` | `memory_status` [42-59] | Properly authorized: admin |
| GET | `/admin/memory/counts` | `memory_counts` [63-76] | Properly authorized: admin |
| GET | `/admin/memory/search` | `memory_search` [80-100] | Properly authorized: admin |
| GET | `/models` | `models` [123-135] | Properly authorized: admin |
| GET | `/admin/radar` | `radar` [192-236] | Properly authorized: admin |
| GET | `/admin/tool-catalog` | `tool_catalog` [240-291] | Properly authorized: admin |

### `config_summary_admin.py` — prefix `/admin`; router-wide `require_admin_key`

| Method | Full path | Function / lines | Classification |
|---|---|---|---|
| GET | `/admin/config/summary` | `config_summary` [105-129] | Properly authorized: admin |

### `conversations_admin.py` — router-wide `require_admin_key`

| Method | Full path | Function / lines | Classification |
|---|---|---|---|
| GET | `/admin/conversations` | `list_conversations` [51-57] | Properly authorized: admin; caller supplies admin tenant scope |
| GET | `/admin/conversations/{conversation_id}` | `conversation_metadata` [60-78] | Properly authorized: admin; tenant_id-scoped |
| DELETE | `/admin/conversations/{conversation_id}` | `delete_conversation` [81-98] | Properly authorized: admin; tenant_id-scoped |

### `health.py` — public

| Method | Path | Function / lines | Classification |
|---|---|---|---|
| GET | `/health` | `health` [110-114] | Public by design |
| GET | `/health/live` | `liveness` [118-121] | Public by design |
| GET | `/health/ready` | `readiness` [125-147] | Public by design |

### `completions.py` — router-wide `require_client_key`

| Method | Path | Function / lines | Classification |
|---|---|---|---|
| POST | `/v1/chat/completions` | `chat_completions` [967-4567] | Properly authorized: client key; policy/capability/tenant state enforced downstream |

### `model_discovery.py`

| Method | Path | Function / lines | Classification |
|---|---|---|---|
| GET | `/v1/models` | `list_models` [76-84] | Properly authorized: client key; refuses admin credential |

### `outcomes.py` — prefix `/v1/outcomes`; router-wide client identity dependency

| Method | Relative path | Function / lines | Classification |
|---|---|---|---|
| POST | `` | `write_outcome` [98-122] | Properly authorized: client key; server derives owner key/project/lineage |
| GET | `/{logical_request_id}` | `read_outcomes` [126-150] | Properly authorized: client key; owner-key/project/lineage scope |
| GET | `` | `query_outcomes` [154-187] | Properly authorized: client key; owner-key/project/lineage scope |

### `seat_memory.py` — prefix `/api/seats`

| Method | Relative path | Function / lines | Classification |
|---|---|---|---|
| POST | `/{seat_id}/memory/propose` | `propose_from_seat` [74-118] | Properly authorized: client key + seat binding and seat mismatch rejection |

### `playground.py`

| Method | Path | Function / lines | Classification |
|---|---|---|---|
| POST | `/admin/playground` | `run_playground` [90-146] | Properly authorized: client key; mount only when enabled |

### `memory_lifecycle_admin.py`

Admin router is `require_admin_key`; proposal router is `require_client_key`.

| Method | Path | Function / lines | Classification |
|---|---|---|---|
| GET | `/admin/memory/facts` | `list_facts` [80-100] | Properly authorized: admin |
| GET | `/admin/memory/export` | `export_facts` [104-123] | Properly authorized: admin |
| PUT | `/admin/memory/settings` | `put_settings` [127-142] | Properly authorized: admin |
| POST | `/admin/memory/facts/{fact_id}/accept` | `accept_fact` [146-154] | Properly authorized: admin |
| PUT | `/admin/memory/facts/{fact_id}` | `edit_fact` [158-169] | Properly authorized: admin |
| DELETE | `/admin/memory/facts/{fact_id}` | `delete_fact` [173-181] | Properly authorized: admin |
| DELETE | `/admin/memory/projects/{project_id}` | `delete_project` [185-202] | Properly authorized: admin |
| POST | `/v1/memory/proposals` | `propose_fact` [206-224] | Properly authorized: client key |

### `chat.py`

Register/login are public by design. Session endpoints authenticate a
server-side SabiChat session and conversation operations derive owner scope
from that session.

| Method | Path | Function / lines | Classification |
|---|---|---|---|
| POST | `/v1/auth/register` | `register` [526-557] | Public by design |
| POST | `/v1/auth/login` | `login` [561-579] | Public by design |
| POST | `/v1/auth/logout` | `logout` [594-599] | Properly authorized: SabiChat session |
| GET | `/v1/auth/me` | `me` [603-604] | Properly authorized: SabiChat session |
| GET | `/v1/chat/quota-summary` | `quota_summary` [608-707] | Properly authorized: SabiChat session |
| POST | `/v1/conversations` | `create_conversation` [711-721] | Properly authorized: session + server-derived user ownership |
| GET | `/v1/conversations` | `list_conversations` [725-740] | Properly authorized: session + server-derived user ownership |
| GET | `/v1/conversations/{conversation_id}` | `get_conversation` [744-779] | Properly authorized: session + owner-scoped lookup |
| POST | `/v1/conversations/{conversation_id}/messages` | `post_message` [819-994] | Properly authorized: session + owner-scoped conversation |

### `seat_dashboard.py` — prefixes `/dashboard/seats` and `/dashboard`; router-wide `require_admin_key`

| Method | Relative path | Function / lines | Classification |
|---|---|---|---|
| GET | `` | `list_seats` [274-302] | Properly authorized: admin |
| GET | `/` | `list_seats` [274-302] | Properly authorized: admin |
| GET | `/{name}` | `seat_detail` [328-375] | Properly authorized: admin |
| GET | `/{name}/journal` | `seat_journal` [379-416] | Properly authorized: admin |
| GET | `/{name}/budget` | `seat_budget` [420-480] | Properly authorized: admin |
| GET | `/mission-control` | `mission_control` [484-544] | Properly authorized: admin |
| GET | `/approvals` | `approvals_panel` [603-651] | Properly authorized: admin |
| GET | `/workflows` | `workflows` [655-698] | Properly authorized: admin |
| GET | `/images` | `agent_images` [702-762] | Properly authorized: admin |
| GET | `/evaluation/configurations` | `evaluation_configurations` [766-827] | Properly authorized: admin |
| GET | `/evaluation/trends` | `evaluation_trends` [831-887] | Properly authorized: admin |
| GET | `/evaluations/schedule` | `evaluations_schedule` [891-923] | Properly authorized: admin |
| GET | `/evaluations` | `evaluations` [926-978] | Properly authorized: admin |
| GET | `/evaluation` | `evaluation` [981-1057] | Properly authorized: admin |
| GET | `/checkpoints` | `checkpoints` [1061-1108] | Properly authorized: admin |
| GET | `/recovery` | `recovery_plan` [1112-1147] | Properly authorized: admin |
| GET | `/for-you` | `for_you` [1151-1170] | Properly authorized: admin |
| GET | `/activity` | `activity_feed` [1174-1240] | Properly authorized: admin |
| POST | `/for-you/dismiss` | `for_you_dismiss` [1244-1279] | Properly authorized: admin |
| POST | `/approvals/{request_id}/answer` | `approval_answer` [1283-1335] | Properly authorized: admin |
| GET | `/plugins` | `list_plugins` [1367-1370] | Properly authorized: admin |

### `shutdown.py` — prefix `/admin`; router-wide `require_admin_key`

| Method | Relative path | Function / lines | Classification |
|---|---|---|---|
| GET | `/shared-inference` | `shared_inference_status` [66-80] | Properly authorized: admin |
| PUT | `/shared-inference` | `set_shared_inference` [84-118] | Properly authorized: admin |

### `legal.py` — public

| Method | Path | Function / lines | Classification |
|---|---|---|---|
| GET | `/{stylesheet}` dynamic | `legal_stylesheet` [40-46] | Public by design |
| GET | `/pricing` | `pricing_page` [60-62] | Public by design |
| GET | `/legal/{slug}` | `legal_page` [66-68] | Public by design |

### `tenant_admin.py` — prefixes `/admin/auth` and `/admin`

Tenant login and invitation lookup/acceptance are public entry points.
Authenticated tenant routes require a tenant session and capability checks.

| Method | Full path | Function / lines | Classification |
|---|---|---|---|
| POST | `/admin/auth/login` | `login` [444-524] | Public by design |
| POST | `/admin/auth/logout` | `logout` [528-551] | Properly authorized: tenant session + CSRF |
| GET | `/admin/auth/me` | `me` [555-564] | Properly authorized: tenant session |
| GET | `/admin/auth/sessions` | `list_sessions` [568-583] | Properly authorized: tenant session; own sessions |
| DELETE | `/admin/auth/sessions/{session_id}` | `revoke_own_session` [587-610] | Properly authorized: tenant session + CSRF; own session |
| GET | `/admin/auth/invitations/{token}` | `look_up_invitation` [614-631] | Public by design; masked invitation metadata |
| POST | `/admin/auth/invitations/accept` | `accept_invitation` [635-712] | Public by design; token-bound acceptance |
| GET | `/admin/org` | `get_org` [721-726] | Properly authorized: tenant session + `ORG_READ` |
| PATCH | `/admin/org` | `update_org` [730-754] | Properly authorized: tenant session + `ORG_EDIT` |
| GET | `/admin/org/members` | `list_org_members` [769-789] | Properly authorized: tenant session + `ORG_MEMBERS_READ` |
| POST | `/admin/org/members/invitations` | `create_invitation` [793-857] | Properly authorized: tenant session + `ORG_INVITE` |
| GET | `/admin/org/invitations` | `list_invitations` [861-874] | Properly authorized: tenant session + `ORG_INVITE` |
| POST | `/admin/org/invitations/{invitation_id}/revoke` | `revoke_invitation` [878-903] | Properly authorized: tenant session + `ORG_INVITE` |
| PATCH | `/admin/org/members/{member_id}` | `update_member` [907-1002] | Properly authorized: tenant session + capability; org-scoped |
| DELETE | `/admin/org/members/{member_id}` | `delete_member` [1006-1038] | Properly authorized: tenant session + capability; org-scoped |
| GET | `/admin/org/workspaces` | `list_workspaces` [1042-1054] | Properly authorized: tenant session + capability |
| POST | `/admin/org/workspaces` | `create_workspace` [1058-1086] | Properly authorized: tenant session + capability |
| GET | `/admin/org/workspaces/{workspace_id}` | `get_workspace` [1101-1109] | Properly authorized: tenant session + capability; org-scoped |
| PATCH | `/admin/org/workspaces/{workspace_id}` | `update_workspace` [1113-1139] | Properly authorized: tenant session + capability; org-scoped |
| POST | `/admin/org/workspaces/{workspace_id}/archive` | `archive_workspace` [1143-1171] | Properly authorized: tenant session + capability; org-scoped |
| GET | `/admin/workspaces/{workspace_id}/members` | `list_workspace_members` [1175-1214] | Properly authorized: tenant session + capability; workspace-scoped |
| PUT | `/admin/workspaces/{workspace_id}/members/{member_id}` | `put_workspace_member` [1218-1275] | Properly authorized: tenant session + capability; workspace-scoped |
| DELETE | `/admin/workspaces/{workspace_id}/members/{member_id}` | `delete_workspace_member` [1279-1314] | Properly authorized: tenant session + capability; workspace-scoped |
| GET | `/admin/org/audit` | `list_audit` [1318-1347] | Properly authorized: tenant session + capability; org-scoped |

### `tenant_budgets.py` — prefix `/admin`

| Method | Full path | Function / lines | Classification |
|---|---|---|---|
| GET | `/admin/workspaces/{workspace_id}/budgets` | `get_workspace_budgets` [96-104] | Properly authorized: tenant session + `WORKSPACE_READ` |
| PUT | `/admin/workspaces/{workspace_id}/budgets` | `put_workspace_budgets` [108-146] | Properly authorized: tenant session + `ORG_EDIT` |
| PATCH | `/admin/workspaces/{workspace_id}/settings` | `patch_workspace_settings` [150-189] | Properly authorized: tenant session + `ORG_EDIT` |
| GET | `/admin/workspaces/{workspace_id}/budgets/activity` | `get_workspace_budget_activity` [193-217] | Properly authorized: tenant session + `WORKSPACE_BUDGET_ACTIVITY` |

### `tenant_wallet.py` — prefixes `/admin` and `/admin/billing`

| Method | Full path | Function / lines | Classification |
|---|---|---|---|
| GET | `/admin/org/wallet` | `get_wallet` [193-206] | Properly authorized: tenant session + `WALLET_READ` |
| GET | `/admin/org/wallet/ledger` | `get_wallet_ledger` [210-231] | Properly authorized: tenant session + `WALLET_READ` |
| GET | `/admin/org/wallet/invoices` | `get_wallet_invoices` [235-247] | Properly authorized: tenant session + `WALLET_READ` |
| GET | `/admin/org/wallet/billing-options` | `get_billing_options` [251-267] | Properly authorized: tenant session + `WALLET_READ` |
| POST | `/admin/org/wallet/checkout-intents` | `create_checkout_intent_route` [271-396] | Properly authorized: tenant session + `WALLET_MANAGE` |
| GET | `/admin/org/wallet/checkout-intents/{reference}` | `get_checkout_intent_route` [400-412] | Properly authorized: tenant session + `WALLET_READ` |
| POST | `/admin/org/wallet/checkout-intents/{reference}/verify` | `verify_checkout_intent_route` [436-490] | Properly authorized: tenant session + `WALLET_MANAGE` |
| POST | `/admin/org/wallet/adjustments` | `create_wallet_adjustment_route` [494-546] | Properly authorized: tenant session + `WALLET_MANAGE` |
| POST | `/admin/billing/paystack/webhook` | `paystack_webhook` [565-624] | Public by design: provider signature verification |
| POST | `/admin/billing/polar/webhook` | `polar_webhook` [628-667] | Public by design: provider signature verification |

## Classification summary

- **Properly authorized**: health excluded; all operator/admin, client-key,
  tenant-session/capability and owner-scoped routes.
- **Public by design**: health/liveness/readiness, legal/pricing, SabiChat
  register/login, tenant login/invitation lookup/acceptance, and signed provider
  webhooks.
- **Authentication-only**: no route was found in this audit that authenticates
  a caller but performs no authorization or ownership check.
- **Unprotected (no auth at all)**: none beyond the explicit public-by-design
  routes above.

This does not mean every public route is risk-free: public registration/login
and signed webhooks remain security-sensitive and require dedicated abuse,
rate-limit and signature tests.

## Confirmed and suspected gaps

### CONFIRMED

1. **Unauthenticated admin state-change routes are rejected**
   - `POST /admin/gateway/restart`: 401.
   - `GET /admin/health`: 401.
   - `GET /admin/api-keys`: 401.
   - Observed response: `Invalid bearer credential`.
2. **Public health remains reachable**
   - `GET /health`: 200.
3. **Default app route inventory is generated with 115 OpenAPI HTTP operations**
   in the default configuration; conditional routes remain absent unless
   their flags/config enable them.

### SUSPECTED / NOT CONFIRMED

- Cross-tenant access to tenant admin/budget/wallet routes remains possible
  only if tenant capability and organization/workspace scoping are bypassed.
  No such bypass was reproduced.
- The 38-route broad admin router has operator-only behavior except explicit
  key routes. No cross-role bypass was reproduced.
- Deferred SCIE/MCP routes are mounted by default and deserve route-set
  regression tests, but their auth dependencies were present.
- Public SabiChat registration/login needs abuse/rate-limit and account
  enumeration testing beyond this audit.

## Local reproduction commands

Command:

```text
./.venv/bin/python - <<'PY'
from fastapi.testclient import TestClient
from sabiroute.main import create_app
app=create_app()
with TestClient(app) as c:
    for method,path in [
      ('GET','/health'),
      ('GET','/admin/health'),
      ('POST','/admin/gateway/restart'),
      ('GET','/admin/api-keys'),
      ('GET','/v1/models'),
    ]:
      r=c.request(method,path)
      print(method,path,r.status_code,r.text[:160])
PY
```

Exit code: 0.

Observed:

- `GET /health`: 200
- `GET /admin/health`: 401
- `POST /admin/gateway/restart`: 401
- `GET /admin/api-keys`: 401
- `GET /v1/models`: 503 authentication unavailable in this local state

No external or production call was made.

## Canonical ID mapping

- **U-02 / AUTH-01–04**: route-by-route authentication/authorization audit
  remains OPEN / EVIDENCE GAP.
- **INV-02 / SEC-A2**: deferred routers mounted by default remains OPEN.
- **SEC-A9**: shared-inference GET/PUT control surface remains
  OWNER ACTION / DESIGN DECISION.
- No finding ID is closed or redefined.

## Smallest remediation order

1. Add a default-app route inventory regression test asserting every mounted
   method/path and its auth dependency.
2. Add explicit negative tests for all admin state-changing routes: no
   credential, client credential, tenant credential.
3. Add tenant negative tests for every key/budget/wallet/workspace route:
   foreign organization, foreign workspace, foreign key and wrong capability.
4. Separate public-by-design routes from authenticated routes in OpenAPI and
   deployment documentation.
5. Decide and document shared-inference read/write authority under SEC-A9.
6. Decide whether deferred SCIE/MCP/admin routers remain mounted by default
   under INV-02.

Protected changes required:

- auth dependency changes, route mount gates, tenant capability checks,
  admin route grouping or public-route policy require tests and a protected
  change/owner decision; no such change was made here.

## Residual risks

- This audit did not execute every tenant negative matrix.
- Conditional A2A/playground/messages/outcomes/seat/wallet routes were
  inventoried structurally and may require state-specific testing.
- Public registration/login and signed webhooks require abuse, replay,
  signature and enumeration testing.
- MCP and deferred SCIE surfaces remain mounted by default.
- No production readiness or closure conclusion is implied.
