# SabiRoute WP-00 - Configuration Disposition Addendum

**Candidate:** `main` at `c961d9a3a70d5ab82a1c78ced8ed586f010cda33`
**Date:** 2026-12-28
**Purpose:** add source-verified parameter dispositions to the existing master configuration register

This addendum supplements rather than overwrites `SABIROUTE_WP00_MASTER_CONFIG_PARAMETER_REGISTER.md`. The existing register is not a complete parameter inventory and contains deployment assumptions that must be confirmed against current source. It should not be treated as an approved deployment manifest.

## 1. Core and deployment

| ID | Parameter | Current source/default | Override/consumption | Risk and disposition |
|---|---|---|---|---|
| CFG-001 | `litellm` package | `>=1.110.2` | `pyproject.toml:31` | Must be reconciled with Compose. Owner-approved final value. |
| CFG-002 | LiteLLM image | `v1.103.0` in Compose | `docker-compose.yml:8` | Mismatched with package/lock. Deployment blocker. |
| CFG-003 | `DATABASE_URL` | No safe implicit default | `migrate.py:27-29`, Compose, gateway | Required for durable PG mode. |
| CFG-004 | `SABIROUTE_DATABASE_URL` | Fallback migration URL | `migrate.py:27-29` | No value should be copied from reports. |
| CFG-005 | `SABIROUTE_CONFIG_PATH` | Unset/loader default | Gateway/CLI/config loader | Required when config is outside default location. |
| CFG-006 | `SABIROUTE_POLICY_FILE` | Unset | `src/sabiroute/routing/policy.py:204-217` | Missing file behavior must be tested. |
| CFG-007 | `SABIROUTE_REQUEST_DEADLINE_SECONDS` | `300.0` | `src/sabiroute/api/deadline.py:13-25` | Must remain positive; controls streaming/non-streaming deadline. |
| CFG-008 | `SABIROUTE_ALLOW_NON_LOOPBACK_BIND` | Unset/false unless explicitly approved | `src/sabiroute/config/remote_access.py` | Non-loopback exposure requires explicit opt-in. |
| CFG-009 | `SABIROUTE_API_PORT` | `8000` | `src/sabiroute/main.py:688-690` | Binds Uvicorn after resolved bind host. |
| CFG-010 | `SABIROUTE_HOST` | Depends on resolved remote-access policy | `src/sabiroute/main.py:688` | Loopback default/explicit public opt-in must be tested. |

## 2. Authentication and optional surfaces

| ID | Parameter | Current source/default | Disposition |
|---|---|---|---|
| CFG-020 | `SABIROUTE_ADMIN_KEY` | Unset | Required for admin operations; no default secret |
| CFG-021 | `SABIROUTE_ADMIN_VIEWER_KEY` | Unset | Optional role |
| CFG-022 | `SABIROUTE_ADMIN_OPERATOR_KEY` | Unset | Optional role |
| CFG-023 | `SABIROUTE_ADMIN_AUDIT` | Off unless configured | Enables process-memory audit surface |
| CFG-024 | `SABIROUTE_DOCS_ENABLED` | Off unless truthy | Controls API docs exposure |
| CFG-025 | `SABIROUTE_WEB_DIR` | Derived/repository/container value | Controls dashboard/portal static surface |
| CFG-026 | `SABIROUTE_LEGAL_DIR` | Repository `docs/legal` fallback | Controls published legal text |
| CFG-027 | `SABIROUTE_JOB_DATABASE_URL` | Unset | Optional job-store PG connection |

## 3. Feature flags and defaults

| ID | Block/parameter | Source/default | Disposition |
|---|---|---|---|
| CFG-040 | `cloud_account.enabled` | `False` | Tenant routes absent while false |
| CFG-041 | `billing.enabled` | `False` | Billing routes require cloud/billing both enabled |
| CFG-042 | `free_pool.enabled` | `False` | Not authorization for hosted/shared inference |
| CFG-043 | `outcomes.enabled` | `False` | Read/write isolation required before enablement |
| CFG-044 | `harness_plane.enabled` | `False` | SabiCrew scope excluded from WP-00 |
| CFG-045 | `seat_dashboard.enabled` | `False` | In addition to harness-plane enablement |
| CFG-046 | `context_intelligence.enabled` | `False` | Root SCIE master switch |
| CFG-047 | `context_intelligence.mode` | `OBSERVE` | No gateway bypass |
| CFG-048 | `context_intelligence.fail_open` | `True` | Opt-in failure behavior needs review |
| CFG-049 | `conversation.enabled` | `False` | Privacy/redaction/bounded retention |
| CFG-050 | `response_cache.enabled` | `False` | Cross-tenant cache key isolation required |
| CFG-051 | `semantic_cache.enabled` | `False` | False-hit and isolation risk |
| CFG-052 | `memory.enabled` | Feature-specific default/off | Trust boundary and project ownership required |
| CFG-053 | `queue.enabled` | `False` | Local durable queue behavior |
| CFG-054 | `offline_queue.enabled/path` | `False`, `.sabiroute/queue.db` | Deployment backup/recovery scope |
| CFG-055 | `webhooks.enabled` | `False` | No outbound delivery while disabled |
| CFG-056 | `otel.enabled` | `False` | Optional extra dependencies and export endpoint |

## 4. Billing and FX

| ID | Parameter | Source/default | Disposition |
|---|---|---|---|
| CFG-070 | `billing.currency` | `USD` | Account bookkeeping unit |
| CFG-071 | `billing.paystack_*` | Unset | No live provider call without credential and owner gate |
| CFG-072 | `billing.polar_*` | Unset/base `https://api.polar.sh` | Sandboxed credentials and replay policy required |
| CFG-073 | `billing.currency_routes` | Empty | No route without explicit approved mapping |
| CFG-074 | `billing.packs` | Empty | No checkout without complete server-locked pack |
| CFG-075 | FX source settings | `enabled: true` for declared source entries, source-specific base/cache fields | Live provider pre-enablement and stale-quote behavior must be approved |

## 5. Security and protocol flags

| ID | Parameter | Source/default | Disposition |
|---|---|---|---|
| CFG-090 | `SABIROUTE_ANTHROPIC_MESSAGES_ENABLED` | Unset/off | Protocol compatibility claim |
| CFG-091 | `SABIROUTE_OPENAI_RESPONSES_ENABLED` | Unset/off | Protocol compatibility claim |
| CFG-092 | `SABIROUTE_ALLOW_TEST_CREDENTIALS` | Off | Controlled test credentials only |
| CFG-093 | `SABIROUTE_OTEL_ENABLED` | Unset/off | Falsy values explicitly disable |
| CFG-094 | `SABIROUTE_QUOTA_PILOT_USERS` | Empty | Empty means nobody metered |
| CFG-095 | Tool firewall | Default-off or open policy depends on project | No-policy behavior must be owner-approved |

## 6. Provider credentials

Provider credentials remain environment references or deployment values. Literal API keys are refused by normal config validation unless an explicit marked test opt-in is used.

Required inventory procedure:

1. Enumerate provider environment variables in `docker-compose.yml` and deployment manifests.
2. Confirm each variable is unset/empty/set without printing values.
3. Record live/sandbox/blocker status only.
4. Reconcile provider aliases with `docs/providers.md` and conformance evidence.

## 7. Final disposition rule

No parameter in this addendum becomes final until:

- actual source/default is verified against the current candidate,
- allowed values and environment precedence are tested,
- security/reliability impact is assessed,
- required evidence is attached,
- an owner decision is recorded where public or financial behavior is affected.
