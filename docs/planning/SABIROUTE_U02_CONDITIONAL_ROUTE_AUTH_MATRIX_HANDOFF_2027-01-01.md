# U-02 Conditional-Route Authorization Matrix Handoff

Date: 2027-01-01

## Disposition

This is additive authorization evidence and a focused MCP model-allowlist
regression. U-02 remains **OPEN**. No production authorization defect was
reproduced, and no finding closure or production activation is claimed.

No production source, configuration, dependency, schema, workflow, secret, or
database change was made. No live provider or external network call was made.
The only new behavioral test proves that MCP chat cannot bypass a caller
key's model allowlist. An existing SCIE-03 test fixture was aligned with the
strict opt-in contract after the combined test run showed that it expected an
admin-auth response from a route it had not mounted.

## Git state and change boundary

- Initial state: branch `main`; HEAD
  `c961d9a3a70d5ab82a1c78ced8ed586f010cda33`; upstream `origin/main`;
  ahead 1 / behind 2; deliberately dirty worktree.
- The worktree had 396 status entries at the beginning of this task. Existing
  tracked modifications and untracked paths were preserved.
- No Git mutation was performed. No files were staged, committed, fetched,
  pulled, checked out, reset, stashed, or cleaned.
- Task changes: `tests/test_tbr08_mcp_server.py`,
  `tests/test_scie_03_cache_alignment.py`, both U-02 register notes, and this
  handoff.

## Route inventory evidence

The counts below are runtime OpenAPI HTTP-operation counts from local
`create_app()` instances. Only GET, POST, PUT, PATCH, and DELETE operations
are counted. The ordinary base inventory is 52 operations: 3 public health
operations, 11 `/v1` operations, and 38 `/admin` operations. Those exact
52 route tuples are asserted by
`test_default_app_route_inventory_and_auth_dependency` in
[`tests/test_u02_auth_route_authorization.py`](../../tests/test_u02_auth_route_authorization.py);
the test also compares the actual public/HTTPBearer security schemes with the
explicit public allowlist.

| Configuration | OpenAPI HTTP operations | Evidence / interpretation |
|---|---:|---|
| Default | 52 | Runtime probe; default route-inventory regression |
| `deferred_features.scie=true` plus required context-intelligence config | 74 | Adds 22 admin-protected SCIE operations |
| `deferred_features.mcp=true` | 53 | Adds `POST /mcp` |
| `deferred_features.admin_extensions=true`, queue off | 82 | Adds 30 operations; queue on adds a separate six-operation jobs surface (88 total) |
| `admin_extensions=true`, `shared_inference=true` | 84 | Adds the two shared-inference admin operations to the 82-operation admin configuration |
| `tenant=true`, `cloud_account.enabled=true` | 80 | Adds 28 tenant auth/org/workspace/budget operations |
| `tenant=true`, `billing=true`, cloud-account and billing settings enabled | 90 | Adds ten billing wallet/webhook operations to tenant's 80 |
| `deferred_features.legal=true` | 54 | Adds public pricing and legal-page operations when the web directory exists |
| Harness plane enabled | 53 | Adds `POST /api/seats/{seat_id}/memory/propose` |
| Harness plane and seat dashboard enabled | 73 | OpenAPI count; includes the seat proposal and 20 admin dashboard/plugin operations. `GET /dashboard/seats` is one additional mounted schema-hidden alias (74 actual route tuples) |
| Outcomes enabled | 55 | Adds three client-key outcome operations |
| Playground enabled | 53 | Adds one client-key operation |

The named flags are not aliases for each other. SCIE needs both the strict
`deferred_features.scie` opt-in and the valid context-intelligence
configuration; shared inference needs both its own flag and
`admin_extensions`; tenant needs both its flag and `cloud_account.enabled`;
billing additionally needs `billing=true` and `billing.enabled`; seat
dashboard needs both harness-plane and seat-dashboard settings. Legal is
public by design, not authenticated. Outcomes and playground use their own
feature settings. Static `/app`, dashboard/portal shells, and hidden `include_in_schema=False`
routes/assets do not appear in these OpenAPI counts. The hidden
`GET /dashboard/seats` alias and `GET /legal/assets/legal.css` are separately
classified below; they are not counted as OpenAPI operations.

### Default 52-operation matrix

This table gives the exact default mounted route set by endpoint family;
each operation inherits the family policy and scope shown. The route-level
inventory and public/authentication assertion is exercised per route by the
U-02 inventory test, and the existing route-by-route audit identifies each
handler and its authorization policy.

| Family | Exact mounted operations | Authentication and scope | Gate / test evidence |
|---|---|---|---|
| Health (3) | `GET /health`; `GET /health/live`; `GET /health/ready` | Public; deployment health only | Always mounted; default inventory test |
| Gateway (2) | `POST /v1/chat/completions`; `GET /v1/models` | Client API key; completion policy uses authenticated key identity, model allowlist and request capability; model listing refuses admin credentials | Always mounted; U-02 inventory and completion/model discovery suites |
| SabiChat (9) | `POST /v1/auth/register`; `POST /v1/auth/login`; `POST /v1/auth/logout`; `GET /v1/auth/me`; `GET /v1/chat/quota-summary`; `POST /v1/conversations`; `GET /v1/conversations`; `GET /v1/conversations/{conversation_id}`; `POST /v1/conversations/{conversation_id}/messages` | Registration/login public; remaining operations require SabiChat session; conversation IDs are owner-scoped to the authenticated user | Always mounted; `tests/test_chat_*.py` and default inventory test |
| Operator/key administration (38) | `GET /admin/api-endpoints`; `GET /admin/api-keys`; `POST /admin/api-keys`; `GET /admin/api-keys/{key_id}`; `DELETE /admin/api-keys/{key_id}/budget`; `GET /admin/api-keys/{key_id}/budget`; `PUT /admin/api-keys/{key_id}/budget`; `DELETE /admin/api-keys/{key_id}/rate-limit`; `GET /admin/api-keys/{key_id}/rate-limit`; `PUT /admin/api-keys/{key_id}/rate-limit`; `POST /admin/api-keys/{key_id}/reconcile-lineage`; `POST /admin/api-keys/{key_id}/revoke`; `POST /admin/api-keys/{key_id}/rotate`; `GET /admin/api-keys/{key_id}/usage`; `POST /admin/chaos`; `GET /admin/combos`; `GET /admin/costs`; `GET /admin/errors`; `GET /admin/feature-flags`; `GET /admin/gateway/capabilities`; `POST /admin/gateway/restart`; `POST /admin/gateway/shutdown`; `GET /admin/health`; `GET /admin/insights`; `GET /admin/latency`; `GET /admin/metrics`; `GET /admin/pricing`; `GET /admin/requests`; `GET /admin/requests/recent`; `GET /admin/routing/health`; `GET /admin/transform/policy`; `POST /admin/transform/preview`; `POST /admin/translate`; `GET /admin/translate/scenarios`; `GET /admin/usage`; `GET /admin/usage/daily`; `GET /admin/usage/savings`; `GET /admin/webhooks` | Operator-only routes require admin credential. Supported key-lifecycle routes may use tenant session auth and then tenant key capability/resource scope; they do not accept arbitrary tenant ownership from the request body as authorization. | Always mounted; U-02 inventory and state-changing route tests; `tests/test_s2_tenant_scoped_keys.py` |
| Model discovery | `GET /v1/models` | Client key; models filtered by key allowlist; admin credential rejected | Always mounted; MCP and model-discovery suites |

## Conditional-route authorization matrix

Unless a row says otherwise, “admin” means the server's operator
`require_admin_key` dependency, not a tenant session. An admin endpoint with a
caller-selectable `tenant_id` is operator-scoped: that value selects the
tenant namespace for an already authenticated administrator; it is not
ordinary client-key authorization or proof of tenant membership.

### SCIE — 22 operations, strict `deferred_features.scie`

All rows require `require_admin_key`. Context-intelligence subfeature settings
control whether an operation applies or reports disabled; they are not
additional tenant membership or plan gates.

| Method / route | Scope source and gate | Existing evidence |
|---|---|---|
| GET `/internal/context/policies` | Global effective config; SCIE mount + policy settings | `test_policies_endpoint_requires_admin`; `test_policies_endpoint_reports_disabled_by_default` |
| GET `/internal/context/cache-alignment` | Global config/drift view; SCIE mount + cache-alignment settings | `test_cache_alignment_endpoint_requires_admin`; `test_cache_alignment_endpoint_reports_config_profiles_and_drift` |
| GET `/internal/context/recovery/stats` | Global aggregate; SCIE mount + recovery settings | `test_recovery_routes_require_admin_auth`; recovery flow test |
| POST `/internal/context/recovery/retrieve` | Body `tenant_id` + recovery reference; store rejects foreign tenant/ref pair | `test_recovery_routes_retrieve_stats_purge_and_delete`; cross-tenant retrieval service test |
| POST `/internal/context/recovery/purge` | Global expiry purge; SCIE mount + recovery store | `test_recovery_routes_require_admin_auth`; recovery flow test |
| DELETE `/internal/context/recovery/{reference}` | Path reference + query `tenant_id`; store enforces tenant match | recovery admin-auth and delete flow test |
| POST `/internal/context/mcp/declare` | Global server/tool declaration; SCIE mount + MCP optimizer settings | `test_mcp_routes_require_admin_key`; enabled/disabled flow test |
| GET `/internal/context/mcp/tools` | Global compact tool index | MCP optimizer admin-auth and flow tests |
| GET `/internal/context/mcp/tools/{server}/{name}/schema` | Path server/name selects indexed schema | MCP optimizer admin-auth and flow tests |
| POST `/internal/context/mcp/responses/project` | Body may supply `tenant_id`; admin selects optimizer storage scope | MCP optimizer admin-auth and projection tests |
| GET `/internal/context/retrieval/status` | Global configured status | `test_retrieval_routes_require_admin_key` |
| POST `/internal/context/retrieval/query` | Body request context; no tenant/store identity | retrieval admin-auth and query-plan tests |
| POST `/internal/context/retrieval/retrieve` | Optional body `tenant_id`; enables tenant-specific recovery store when configured | retrieval admin-auth and retrieval flow tests |
| GET `/internal/context/codebase/status` | Global process-local index/config status | `test_codebase_routes_require_admin_key` |
| POST `/internal/context/codebase/index` | Body files update global process-local index | codebase admin-auth and index-flow tests |
| POST `/internal/context/codebase/retrieve` | Optional body `tenant_id` for recovery store | codebase admin-auth and retrieval-flow tests |
| POST `/internal/context/codebase/map` | Global process-local index; no caller tenant field | codebase admin-auth and map-flow tests |
| GET `/internal/context/conversation/status` | Global manager status | `test_conversation_routes_require_admin_key` |
| POST `/internal/context/conversation/manage` | Optional body `tenant_id` and `request_id`; administrator-selected recovery/audit scope | conversation admin-auth and round-trip tests |
| POST `/internal/context/conversation/original` | Body recovery reference and optional `tenant_id`; recovery store enforces scope | conversation admin-auth and round-trip tests |
| GET `/internal/context/semantic/status` | Global backend settings/status | `test_admin_status_route_registered_and_requires_admin_key` |
| GET `/internal/control/hooks` | Global self-host hook status; no tenant resource | `test_status_route_requires_admin_key`; `test_status_route_returns_defaults_and_has_no_mutation_routes` |

These surfaces do not implement a customer plan/capability gate; they are
operator-only. Where request bodies accept `tenant_id`, the existing API
contract grants the authenticated operator a selected tenant namespace. A
separate delegated-tenant-admin model is not implemented or claimed here.

### MCP — one operation, `deferred_features.mcp`

| Method / route | Authentication, scope, gate | Evidence |
|---|---|---|
| POST `/mcp` | Client API key; `gateway.chat` routes through normal completions and its model allowlist/budget/policy checks; `gateway.models` is filtered to that key. Fixed capability names and closed arguments. | `test_unauthenticated_calls_are_rejected`, `test_models_capability_respects_the_key_allowlist`, new `test_chat_capability_respects_the_key_model_allowlist`, `test_budget_is_shared_with_ordinary_api_keys` |

The new regression uses an in-memory key restricted to `secondary`, requests
`primary` through `gateway.chat`, observes HTTP 403, and asserts the provider
stub received no call. This directly exercises “feature on, capability not
granted”; it did not expose a bypass.

### Admin extensions — 30 operations, `deferred_features.admin_extensions`

The admin routes below require the admin credential; the client proposal route
requires a client key. Admin extension routes do not accept a tenant key as a
substitute for the admin credential. Queue job endpoints are a separate
`queue.enabled` subgate and are not part of the 82-operation baseline.

| Method / route | Scope and gate | Evidence |
|---|---|---|
| GET `/admin/agent-protocols` | Global aggregate status; admin | U-02 admin auth tests; A2A protocol status aggregate-only test |
| GET `/admin/console` | Global console status; admin | U-02 admin route inventory |
| GET `/admin/capabilities` | Global capability catalog; admin | U-02 admin route inventory |
| GET `/admin/decisions` | Global decision list; admin | U-02 admin route inventory |
| GET `/admin/decisions/{logical_request_id}` | Global decision ID; admin | U-02 admin route inventory |
| GET `/admin/cost/reconciliation` | Global cost reconciliation; admin | U-02 admin route inventory |
| GET `/admin/config/policy` | Global config; admin | U-02 admin route inventory |
| GET `/admin/config/summary` | Global config; admin | U-02 admin route inventory |
| GET `/admin/memory/status` | Global memory store status; admin | U-02 admin route inventory |
| GET `/admin/memory/counts` | Global memory metadata; admin | U-02 admin route inventory |
| GET `/admin/memory/search` | Global memory search; admin | U-02 admin route inventory |
| GET `/admin/memory/facts` | Global memory facts; admin | U-02 admin route inventory |
| GET `/admin/memory/export` | Global memory export; admin | U-02 admin route inventory |
| PUT `/admin/memory/settings` | Global memory settings; admin | U-02 state-changing admin credential matrix |
| POST `/admin/memory/facts/{fact_id}/accept` | Global fact ID; admin | U-02 state-changing admin credential matrix |
| PUT `/admin/memory/facts/{fact_id}` | Global fact ID; admin | U-02 state-changing admin credential matrix |
| DELETE `/admin/memory/facts/{fact_id}` | Global fact ID; admin | U-02 state-changing admin credential matrix |
| DELETE `/admin/memory/projects/{project_id}` | Admin-authorized project ID; admin | U-02 state-changing admin credential matrix |
| POST `/v1/memory/proposals` | Client key; proposed-by identity is server-derived | U-02 route inventory and lifecycle tests |
| GET `/admin/cache/status` | Global cache status; admin | U-02 admin route inventory |
| GET `/admin/cache` | Global cache view; admin | U-02 admin route inventory |
| DELETE `/admin/cache` | Global cache mutation; admin | U-02 admin state-changing credential test |
| GET `/admin/audit` | Global audit view; admin | U-02 admin route inventory and audit tests |
| GET `/admin/audit/status` | Global audit status; admin | U-02 admin route inventory and audit tests |
| GET `/admin/conversations` | Admin-selected tenant query scope; admin | U-02 admin route inventory |
| GET `/admin/conversations/{conversation_id}` | Admin-selected tenant + conversation ID; admin | U-02 admin route inventory |
| DELETE `/admin/conversations/{conversation_id}` | Admin-selected tenant + conversation ID; admin | U-02 state-changing credential test |
| GET `/admin/radar` | Global catalog; admin | U-02 admin route inventory |
| GET `/admin/tool-catalog` | Global catalog; admin | U-02 admin route inventory |
| GET `/admin/models` | Global logical model catalog; admin | U-02 admin route inventory |

Queue-on adds `POST /admin/jobs`, `GET /admin/jobs`,
`GET /admin/jobs/{job_id}`, and three job control POST operations; those six
remain admin-protected and are exercised by `tests/test_p7_jobs_api.py`.

### Shared inference — two operations, `admin_extensions` + `shared_inference`

| Method / route | Scope and authorization | Evidence |
|---|---|---|
| GET `/admin/shared-inference` | Global operator settings; admin credential | `test_admin_mutation_requires_authentication`; `test_client_credential_rejected_on_admin_boundary` |
| PUT `/admin/shared-inference` | Global operator mutation; admin credential | Same tests; shared inference behavior tests |

### Tenant organization, workspace and budget — 28 operations,
`deferred_features.tenant` + `cloud_account.enabled`

Tenant routes authenticate SabiRoute tenant sessions. Read routes use
`resolve_tenant_caller_read`; mutations use CSRF-protected
`resolve_tenant_caller_write` / `_caller_csrf`. Organisation identity always
comes from the authenticated `Caller`; workspace/member/invitation identifiers
are looked up within that organisation. Workspace-scoped capabilities also
bind the path `workspace_id`. No caller-supplied org ID selects the principal.

| Method / route | Capability / tenant scope | Evidence |
|---|---|---|
| POST `/admin/auth/login` | Public credential exchange; account lookup | session/auth tests |
| POST `/admin/auth/logout` | Session-bound self operation | session/auth tests |
| GET `/admin/auth/me` | Session-bound self operation | session expiry matrix |
| GET `/admin/auth/sessions` | Session-bound self list | session/auth tests |
| DELETE `/admin/auth/sessions/{session_id}` | Own session ID; self-session capability | session/auth tests |
| GET `/admin/auth/invitations/{token}` | Public bearer invitation token; no tenant principal | invitation terminal-state matrix |
| POST `/admin/auth/invitations/accept` | Public bearer invitation token; acceptance binds invitation's stored organisation/member | invitation terminal-state matrix |
| GET `/admin/org` | `ORG_READ`; principal organisation | tenant role matrix |
| PATCH `/admin/org` | `ORG_EDIT`; principal organisation | tenant role matrix and audit tests |
| GET `/admin/org/members` | `ORG_MEMBERS_READ`; principal organisation | tenant role matrix |
| POST `/admin/org/members/invitations` | `ORG_INVITE`; principal organisation; body workspace IDs are checked in-org | tenant role/invitation tests |
| GET `/admin/org/invitations` | `ORG_MEMBERS_READ`; principal organisation | tenant role/invitation tests |
| POST `/admin/org/invitations/{invitation_id}/revoke` | `ORG_INVITE`; invitation looked up within principal organisation | tenant invitation tests |
| PATCH `/admin/org/members/{member_id}` | `ORG_MEMBERS_EDIT`; member looked up within principal organisation | tenant role tests |
| DELETE `/admin/org/members/{member_id}` | `ORG_MEMBERS_REMOVE`; member looked up within principal organisation | tenant role tests |
| GET `/admin/org/workspaces` | `ORG_READ`; principal organisation | tenant workspace tests |
| POST `/admin/org/workspaces` | `ORG_WORKSPACES_CREATE`; new workspace bound to principal organisation | tenant workspace tests |
| GET `/admin/org/workspaces/{workspace_id}` | `WORKSPACE_READ`; org-qualified lookup + workspace path scope | foreign-workspace 404 tests |
| PATCH `/admin/org/workspaces/{workspace_id}` | `WORKSPACE_EDIT`; org-qualified lookup + workspace path scope | tenant workspace role/audit tests |
| POST `/admin/org/workspaces/{workspace_id}/archive` | `WORKSPACE_ARCHIVE`; org-qualified lookup + workspace path scope | workspace archive tests |
| GET `/admin/workspaces/{workspace_id}/members` | `WORKSPACE_MEMBERS_READ`; org-qualified lookup + workspace path scope | tenant member tests |
| PUT `/admin/workspaces/{workspace_id}/members/{member_id}` | `WORKSPACE_MEMBERS_EDIT`; member and workspace checked in principal org | tenant member role tests |
| DELETE `/admin/workspaces/{workspace_id}/members/{member_id}` | `WORKSPACE_MEMBERS_EDIT`; member and workspace checked in principal org | tenant member role tests |
| GET `/admin/workspaces/{workspace_id}/budgets` | `WORKSPACE_READ`; org-qualified workspace + path scope | `test_role_matrix_and_audit_and_cross_tenant` |
| PUT `/admin/workspaces/{workspace_id}/budgets` | `ORG_EDIT`; org-qualified workspace + path scope | `test_role_matrix_and_audit_and_cross_tenant` |
| PATCH `/admin/workspaces/{workspace_id}/settings` | `ORG_EDIT`; org-qualified workspace + path scope | workspace budget settings tests |
| GET `/admin/workspaces/{workspace_id}/budgets/activity` | `WORKSPACE_BUDGET_ACTIVITY`; org-qualified workspace + path scope | `test_role_matrix_and_audit_and_cross_tenant` |
| GET `/admin/org/audit` | `ORG_AUDIT_READ`; principal organisation | tenant audit tests |

The two public invitation operations are intentionally token-authorized, not
session-authorized. `test_disabled_tenant_member_login_is_refused`, the named
session/invitation matrix, tenant role matrices, and foreign workspace/key
tests cover exercised states. No independent paid-plan gate is implemented for
these tenant control-plane operations; the applicable gates are mount flags,
session state, role capability and server-derived organisation/workspace
ownership.

### Billing — ten operations, tenant flags + billing settings

Wallet operations derive organisation from the authenticated tenant caller;
they do not accept an organisation selector. Read operations require
`WALLET_READ`; management operations require `WALLET_MANAGE`. Webhooks have no
human session dependency; they require a valid provider signature and both
feature flags.

| Method / route | Capability / scope | Evidence |
|---|---|---|
| GET `/admin/org/wallet` | `WALLET_READ`; caller organisation | `test_role_matrix_and_capabilities` |
| GET `/admin/org/wallet/ledger` | `WALLET_READ`; caller organisation; query reference is only a filter | role and cross-org reference 404 tests |
| GET `/admin/org/wallet/invoices` | `WALLET_READ`; caller organisation | role tests |
| GET `/admin/org/wallet/billing-options` | `WALLET_READ`; global catalogue, returned to authenticated tenant | role tests |
| POST `/admin/org/wallet/checkout-intents` | `WALLET_MANAGE`; caller organisation | wallet route suite |
| GET `/admin/org/wallet/checkout-intents/{reference}` | `WALLET_MANAGE`; org-qualified reference lookup | cross-org reference 404 identical-response test |
| POST `/admin/org/wallet/checkout-intents/{reference}/verify` | `WALLET_MANAGE`; org-qualified reference lookup | wallet verification tests |
| POST `/admin/org/wallet/adjustments` | `WALLET_MANAGE`; caller organisation | role matrix and wrong-capability U-02 test |
| POST `/admin/billing/paystack/webhook` | No session; signed provider request; tenant + billing feature gate | webhook signature/flag tests |
| POST `/admin/billing/polar/webhook` | No session; signed provider request; tenant + billing feature gate | webhook signature/flag tests |

Cross-organisation wallet references return the same 404 as unknown references;
the wallet role matrix denies viewer mutations. No separate commercial plan
entitlement is applied at these routes beyond the configured billing catalog,
feature gates, role capability and organisation ownership.

### Legal, seats, seat dashboard, outcomes and playground

| Method / route | Authentication, scope, gate | Existing evidence |
|---|---|---|
| GET `/pricing` | Public; legal opt-in + web-directory mount | `test_flags_off_pages_still_public_and_other_routes_identical` |
| GET `/legal/{slug}` | Public; slug selects only published legal content; legal opt-in + web-directory mount | legal publication/unknown-slug tests |
| GET `/legal/assets/legal.css` | Public static stylesheet; legal opt-in + web-directory mount; `include_in_schema=False` | `api/legal.py::legal_stylesheet`; legal CSP/stylesheet tests |
| POST `/api/seats/{seat_id}/memory/propose` | Client key; server derives project from key; key must be bound to exactly the path seat; body cannot set project; harness-plane flag | seat proposal success, other-seat 403 and unbound-key 403 tests |
| GET `/dashboard/seats` | Admin; global seat inventory | `test_requires_admin`; seat dashboard data tests |
| GET `/dashboard/seats/` | Admin; same global inventory alias | seat dashboard route inventory; common router dependency |
| GET `/dashboard/seats/{name}` | Admin; path selects seat | `test_unknown_seat_404`; common router dependency |
| GET `/dashboard/seats/{name}/journal` | Admin; path selects seat | seat journal tests; common router dependency |
| GET `/dashboard/seats/{name}/budget` | Admin; path selects seat | seat budget tests; common router dependency |
| GET `/dashboard/mission-control` | Admin; global aggregate | dashboard plugin router dependency |
| GET `/dashboard/approvals` | Admin; global aggregate | dashboard plugin router dependency |
| GET `/dashboard/workflows` | Admin; global aggregate | dashboard plugin router dependency |
| GET `/dashboard/images` | Admin; global aggregate | dashboard plugin router dependency |
| GET `/dashboard/plugins` | Admin; global plugin catalogue | `test_plugins_page_requires_admin`; plugin catalogue tests |
| GET `/dashboard/evaluation/configurations` | Admin; global aggregate | dashboard plugin router dependency |
| GET `/dashboard/evaluation/trends` | Admin; global aggregate | dashboard plugin router dependency |
| GET `/dashboard/evaluations/schedule` | Admin; global aggregate | dashboard plugin router dependency |
| GET `/dashboard/evaluations` | Admin; global aggregate | dashboard plugin router dependency |
| GET `/dashboard/evaluation` | Admin; global aggregate | dashboard plugin router dependency |
| GET `/dashboard/checkpoints` | Admin; global aggregate | dashboard plugin router dependency |
| GET `/dashboard/recovery` | Admin; global aggregate | dashboard plugin router dependency |
| GET `/dashboard/for-you` | Admin; global aggregate | dashboard plugin router dependency |
| GET `/dashboard/activity` | Admin; global aggregate | dashboard plugin router dependency |
| POST `/dashboard/for-you/dismiss` | Admin; request ID is admin-authorized dashboard state | dashboard plugin router dependency |
| POST `/dashboard/approvals/{request_id}/answer` | Admin; approval request ID; approval policy runs before mutation | dashboard approval tests |
| POST `/v1/outcomes` | Client key; write owner comes from authenticated key ID/project/lineage | `test_write_returns_201_and_is_readable`; outcome ownership tests |
| GET `/v1/outcomes/{logical_request_id}` | Client key; owner-scoped request lookup | `test_cross_key_outcome_access_is_denied`; same-project different-key test |
| GET `/v1/outcomes` | Client key; owner-scoped bounded query and aggregate | outcome key-isolation tests |
| POST `/admin/playground` | Client key; regular gateway path, project-scoped hourly cap, normal model/capability/budget checks | `test_playground_requires_a_client_key`, cap/model tests |

Dashboard routes require an operator credential, not a per-seat identity.
Seat proposal routes, by contrast, bind client-key identity to the seat. Legal
and pricing pages are public by design and return only published, owner-approved
content. Outcome ownership is key/project/lineage-scoped. Playground uses
project scope for its cap and ordinary completion authorization for model
eligibility.

`GET /dashboard/seats` is also registered as a schema-hidden alias
(`include_in_schema=False`); it is covered by the same router-level admin
dependency but is excluded from the 73-operation OpenAPI count, giving 74
actual route tuples when that alias is included. The legal stylesheet is also
a real public GET route but is excluded from the 54-operation legal OpenAPI
count. Static UI ASGI mounts are not OpenAPI operations.

## Authorization and residual assessment

**Verified by runtime / tests**

- Default route inventory remains exactly 52 and every listed default route
  has its declared OpenAPI security posture.
- Each named deferred family changes only its expected route set at its
  corresponding opt-in combination; counts match the table above.
- SCIE authentication is admin-key based; selected tenant IDs are explicitly
  operator-selected and the recovery store enforces reference/tenant binding.
- Tenant routes derive organisation from authenticated server-side caller;
  workspace IDs are looked up within that organisation and capability checks
  include the workspace path ID. Existing suites cover role, capability,
  foreign workspace/key, and wallet cross-organisation cases.
- MCP chat cannot call a model outside the authenticated key allowlist; the
  regression observes 403 and zero provider-stub calls.
- Seat client proposal requires a matching seat binding; outcomes are
  owner-scoped; playground requires a client key; billing write/read roles
  and signed webhook boundary have focused suites.

**No confirmed authorization defect**

The first broad test run found two failures in
`test_scie_03_cache_alignment.py`: a fixture made requests to a SCIE endpoint
while leaving `deferred_features.scie` off, so the expected 401 response was
instead 404 and the second response body had no endpoint payload. This was a
stale fixture caused by the strict SCIE opt-in, not an authorization defect.
The fixture now sets `deferred_features.scie=true` and
`context_intelligence.enabled=true`; assertions are unchanged. The rerun
passed.

**Residual / incomplete evidence**

- The matrix identifies where tenant IDs are caller-selected by an
  administrator, but no delegated tenant-scoped SCIE administrator is
  implemented; SCIE is an operator surface.
- No distinct subscription/paid-plan gate exists in these router handlers.
  Do not infer one from capability/role checks or the route-mount flags.
- Dashboard plugin routes share a router-level admin dependency; selected
  endpoints have runtime tests, while not every plugin handler is separately
  called unauthenticated. Their common dependency is directly inspected.
- Static UI mounts and schema-hidden asset routes are outside OpenAPI counts.
- Organization archive remains a known fixture/store gap from the preceding
  session/invitation matrix; no fake archive state was created here.
- PG-gated S4-D2/S4R-08 was not attempted: `SABIROUTE_TEST_PG_URL` was absent.
- Existing project-wide mypy diagnostics remain; see command results below.
- U-02's full tenant-capability matrix and independent review remain partial.

No assertions were removed or weakened, and no tests were skipped or xfailed
to force a pass. The only assertion addition is the MCP chat model-allowlist
regression.

## Commands and results

All commands ran from the repository root.

| Command | Exit | Result |
|---|---:|---|
| `git --no-pager status --short --branch && git rev-parse --show-toplevel && git rev-parse HEAD` | 0 | Confirmed `main`, expected HEAD, `origin/main` ahead 1 / behind 2; initial deliberately dirty tree |
| Local route-inventory Python probe using `create_app()` and `app.openapi()` | 0 | Confirmed 52, 74, 53, 82, 84, 80, 90, 54; also seats 53, seat dashboard 73, outcomes 55, playground 53 |
| `./.venv/bin/python` MCP model-allowlist probe using `TestClient` and `StubLiteLLMClient` | 0 | `gateway.chat` returned 403; provider calls `[]` |
| `./.venv/bin/pytest -q tests/test_tbr08_mcp_server.py` | 0 | 9 passed |
| Initial combined U-02/conditional suite command (same selectors as successful rerun below) | 1 | 703 passed, 2 failed; both were SCIE-03 fixture omission (route returned 404) |
| `./.venv/bin/pytest -q tests/test_u02_auth_route_authorization.py tests/test_s1_sessions_and_roles.py tests/test_s2_tenant_scoped_keys.py tests/test_s3_workspace_budgets.py tests/test_s4a_entitlement_wiring.py tests/test_fs008_sabicrew.py tests/test_phase46_seat_dashboard.py tests/test_fs011_outcomes.py tests/test_tbr17_playground.py tests/test_tbr08_mcp_server.py tests/test_shared_inference.py tests/test_s4b_legal_pages.py tests/test_scie_01_contracts.py tests/test_scie_03_cache_alignment.py tests/test_scie_05_recovery.py tests/test_scie_07_mcp_optimizer.py tests/test_scie_08_query_retrieval.py tests/test_scie_09_codebase_intelligence.py tests/test_scie_10_conversation_management.py tests/test_scie_11_semantic_backend.py tests/test_scie_12_control_plane_hooks.py tests/test_fs006_phase34_lifecycle.py tests/test_p6_audit.py tests/test_p7_jobs_api.py tests/test_tbr15_agent_protocols.py` | 0 | 705 passed, 1 pre-existing Starlette cookie deprecation warning |
| `./.venv/bin/ruff check tests/test_tbr08_mcp_server.py tests/test_scie_03_cache_alignment.py tests/test_u02_auth_route_authorization.py` | 1 (initial) | One import-order finding in the SCIE test file; import order corrected |
| `./.venv/bin/mypy tests/test_tbr08_mcp_server.py tests/test_scie_03_cache_alignment.py` | 1 | 92 diagnostics in 3 files, chiefly existing `tests/conftest.py` errors; changed test modules also contain pre-existing untyped tests/unused ignores. No production source was checked or changed in this task |
| `git --no-pager diff --check` | 0 | No tracked-diff whitespace errors |
| Direct whitespace scan of the new handoff and both register files | 0 | No trailing whitespace in the handoff or WP-00 register; the security register contains trailing spaces on earlier U-02 entries (lines 568, 574, 581, 588), not in the new note |
| `env \| grep '^SABIROUTE_TEST_PG_URL=' \|\| true` | 0 | No authorized PostgreSQL URL present; PG-gated selection not run |

Final focused re-runs:

- `./.venv/bin/pytest -q tests/test_tbr08_mcp_server.py tests/test_scie_03_cache_alignment.py` — exit 0; 55 passed.
- `./.venv/bin/ruff check tests/test_tbr08_mcp_server.py tests/test_scie_03_cache_alignment.py tests/test_u02_auth_route_authorization.py` — exit 0; all checks passed.
- `git --no-pager diff --check && git --no-pager status --short --branch && printf '\nSTATUS_ENTRY_COUNT=' && git status --short | wc -l` — exit 0; branch/HEAD relation unchanged, final status showed 398 entries. No Git mutation occurred.

## Files read and changed

Key source and test files read:

- `src/sabiroute/main.py:148-210,423-635` — harness, outcomes, dashboard and deferred mount gates.
- `src/sabiroute/config/models.py:526-560,748-785,962-990,1057-1085` — harness, playground, seat-dashboard and billing settings.
- `src/sabiroute/context_intelligence/{api/routes,recovery/api,mcp/api,retrieval/api,codebase/api,conversation/api,semantic/api,control_plane/api}.py` — SCIE route auth and scope.
- `src/sabiroute/api/{seat_memory,seat_dashboard,outcomes,playground,tenant_admin,tenant_budgets,tenant_wallet,legal}.py` and `src/sabiroute/mcp/server.py` — conditional route auth/scope.
- `tests/test_u02_auth_route_authorization.py:301-410,692-790` — default inventory, deferred flags, tenant-capability and unauthenticated regressions.
- Existing SCIE, MCP, tenant, billing, seats, outcomes, playground, and legal suites listed in the test command above.
- Prior U-02 route-by-route audit, tenant capability matrix, and session/invitation handoff.

Files changed:

| File | Change |
|---|---|
| `tests/test_tbr08_mcp_server.py:161-191` | Added `test_chat_capability_respects_the_key_model_allowlist`; denied model returns 403 and makes no provider call. |
| `tests/test_scie_03_cache_alignment.py:17-20,753-762` | Test helper now explicitly opts into SCIE and enables required context configuration; no assertions changed. |
| `SabiRoute OSS v1 — Evidence-First Release Inventory Audit/SABIROUTE_MASTER_SECURITY_REGISTER.md` | Additive U-02 evidence paragraph; no status line or other finding changed. |
| `docs/planning/SABIROUTE_WP00_MASTER_DEFECT_REGISTER.md` | Additive U-02 evidence subsection; no status line or other finding changed. |
| `docs/planning/SABIROUTE_U02_CONDITIONAL_ROUTE_AUTH_MATRIX_HANDOFF_2027-01-01.md` | This file: route matrix, evidence, residuals and command record. |

The initial worktree had 396 status paths. Final `git status --short` counted
398 paths; the `--short --branch` output contains one additional branch header
line. The increase is consistent with the newly modified SCIE test and the
new handoff; it does not imply that other dirty paths were modified by this
task. Existing dirty state was preserved.
