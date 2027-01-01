# U-07 / SEC-A10 SSRF Residual Reproduction

Date: 2027-01-01

## Scope and verdict

Read-only local reproduction of the four named residual risks. No source,
test, config or schema file was changed. No external network, live provider,
production resource or secret was used.

Results:

1. Proxy environment rerouting: **CONFIRMED** for the shared urllib wrapper,
   therefore the confirmed OIDC, plugin, onboarding and semantic urllib call
   sites can be routed through a proxy selected by `HTTP_PROXY`,
   `HTTPS_PROXY` or `ALL_PROXY`.
2. IPv6 mixed-answer DNS: **UNCONFIRMED as an exploit**. The helper walks
   every answer and rejects the mixed public/private answer locally.
3. Resolved-address log leakage: **UNCONFIRMED**. The reviewed outbound
   exception paths do not include a resolved address, but this was not a
   complete repository-wide log audit.
4. Unconfirmed call sites: inventory complete below. The only confirmed
   HTTPX call site wired to the pinned transport is webhook delivery.

U-07 / SEC-1 / SEC-SSRF-CONNECT / SEC-A10 remains OPEN.

## 1. Proxy environment rerouting

### Reproduction

Command:

```text
./.venv/bin/python - <<'PY'
... local HTTP proxy stub + sabiroute.onboarding.live._urllib_fetch
PY
```

Exit code: 0.

HTTPS environment:

- `HTTPS_PROXY=http://127.0.0.1:<ephemeral>`
- `ALL_PROXY=http://127.0.0.1:<ephemeral>`
- `NO_PROXY=''`
- Requested URL: `https://93.184.216.34/probe`

Observed:

- `_urllib_fetch` returned `ProviderError(fetch_failed: OSError)`.
- The local proxy stub observed:
  `CONNECT 93.184.216.34:443`.
- Destination: loopback proxy stub, not the URL's public address.

HTTP environment:

- `HTTP_PROXY=http://127.0.0.1:<ephemeral>`
- `ALL_PROXY=http://127.0.0.1:<ephemeral>`
- `NO_PROXY=''`
- Requested URL: `http://93.184.216.34/probe`

Observed:

- `_urllib_fetch` returned `ProviderError(http_502)`.
- The local proxy stub observed the absolute URI:
  `http://93.184.216.34/probe`.

### Scope

The shared `validated_urlopen` builds a normal urllib opener
[outbound.py](/Users/airm2/My%20ML%20Hub/SabiRoute/src/sabiroute/security/outbound.py:184).
That opener retains urllib's default proxy handling. The confirmed OIDC,
plugin registry, onboarding and semantic call sites all use this wrapper.
The wrapper validates the URL before opening, but it does not bind the
proxy-selected destination to the validated address.

The HTTPX webhook path uses an explicit custom transport and does not build
an HTTPX proxy mount from environment variables
[webhooks.py](/Users/airm2/My%20ML%20Hub/SabiRoute/src/sabiroute/monitoring/webhooks.py:263).

### Proposed bounded remediation

For urllib call sites, either disable proxy handling with an explicit
`ProxyHandler({})` or require an explicit operator-approved proxy policy.
If proxies are allowed, validate and pin the proxy destination separately,
and ensure `NO_PROXY` cannot silently bypass the policy. Add local proxy
stub tests for HTTP, HTTPS, `ALL_PROXY`, `NO_PROXY` and redirect behavior.

## 2. IPv6 mixed-answer DNS

### Reproduction

Command:

```text
./.venv/bin/python - <<'PY'
import socket
from unittest.mock import patch
from sabiroute.security.outbound import validate_outbound_url
answers = [
  (AF_INET, SOCK_STREAM, 6, "", ("93.184.216.34", 443)),
  (AF_INET6, SOCK_STREAM, 6, "", ("fe80::1", 443, 0, 0)),
]
with patch("socket.getaddrinfo", return_value=answers):
    validate_outbound_url("https://mixed.test/")
PY
```

Exit code: 0.

Observed:

- `OutboundUrlError: outbound URL resolves to a forbidden address`
- The public answer was not sufficient to allow connection.

The helper iterates every answer and rejects the private/link-local answer
[outbound.py](/Users/airm2/My%20ML%20Hub/SabiRoute/src/sabiroute/security/outbound.py:96).
This residual is therefore **UNCONFIRMED** for the current helper.

## 3. Resolved-address log leakage

### Static and runtime evidence

The helper's validation errors contain only generic policy text:

- forbidden address
- host could not be resolved
- no usable resolved address
- unsafe destination

They do not interpolate `resolved_address` or a resolved address string
[outbound.py](/Users/airm2/My%20ML%20Hub/SabiRoute/src/sabiroute/security/outbound.py:69).

Reviewed exception paths:

- OIDC converts refusal to `OIDC JWKS destination is unsafe`
  [oidc.py](/Users/airm2/My%20ML%20Hub/SabiRoute/src/sabiroute/security/oidc.py:265).
- Plugin registry converts refusal to a generic unsafe-destination reason
  [plugin_registry.py](/Users/airm2/My%20ML%20Hub/SabiRoute/src/sabiroute/harness/plugin_registry.py:588).
- Onboarding converts refusal to `ProviderError("unsafe_destination")`
  [live.py](/Users/airm2/My%20ML%20Hub/SabiRoute/src/sabiroute/onboarding/live.py:150).
- Semantic adapter converts refusal to `remote_endpoint_unsafe`
  [adapter.py](/Users/airm2/My%20ML%20Hub/SabiRoute/src/sabiroute/context_intelligence/semantic/adapter.py:65).
- Webhook delivery classifies failures without logging resolved addresses
  [webhooks.py](/Users/airm2/My%20ML%20Hub/SabiRoute/src/sabiroute/monitoring/webhooks.py:263).

No direct resolved-address log was reproduced. This residual remains
**UNCONFIRMED**, because a complete repository-wide logging audit was not
performed and downstream logging of transport exceptions remains possible.

### Proposed bounded remediation

Keep resolved addresses out of exception/detail/log fields. If diagnostics
require destination identity, use a stable hostname or a redactable digest,
and add tests that assert forbidden-address exceptions and transport errors
never contain private IP literals.

## 4. Unconfirmed call-site inventory

| Inventory site | Reachability | Validator/pinning state | Reproduction result |
|---|---|---|---|
| `security/oidc.py:fetch_jwks_from` | Caller/config influenced issuer | Wired to `validated_urlopen`; redirects disabled | Confirmed wrapper path |
| `security/tenant_oidc.py` | Delegates to OIDC fetch | Inherits OIDC wrapper | Not separately reproduced |
| `harness/plugin_registry.py:fetch_index` | Caller/config/index URL | Wired to `validated_urlopen`; redirects disabled | Confirmed wrapper path |
| `harness/plugin_registry.py:fetch_index_digest` | Caller/config/derived URL | Wired to `validated_urlopen`; redirects disabled | Confirmed wrapper path |
| `onboarding/live.py:_urllib_fetch` | Operator/provider base URL | Wired to `validated_urlopen` | Proxy rerouting confirmed |
| `onboarding/live.py:_urllib_probe` | Operator/provider base URL | Wired to `validated_urlopen` | Same wrapper |
| `semantic/adapter.py:compress` | Configured remote endpoint | Wired to `validated_urlopen` | Confirmed wrapper path |
| `_validate_webhooks` | Operator webhook config | Central validator at config time | Wired, not a connection transport |
| `monitoring/webhooks.py:_post` | Operator webhook config | Wired to prevalidation plus pinned HTTPX backend | Wired/pinned |
| `providers/litellm_client.py` | Caller/operator `api_base` | **Unwired**; ordinary HTTPX client | Not changed |
| `billing/fx.py:http_get_text` | Config/operator base URL | **Unwired**; ordinary HTTPX sync client | Not changed |
| `billing/providers/polar.py:_call` | Config/operator `base_url` | **Unwired**; ordinary HTTPX client | Not changed |
| `billing/providers/paystack.py:_call` | Config/operator `base_url` | **Unwired**; ordinary HTTPX client | Not changed |
| `agent_protocols/acp.py:AcpClient` | Configured peer name/base URL | Custom private-peer policy only; ordinary HTTPX | Not central validator/pinning |
| `agent_protocols/a2a.py` | In-process ASGI request | **Not reachable as outbound network** | ASGITransport only |
| `api/chat.py` | In-process ASGI request | **Not reachable as outbound network** | ASGITransport only |
| `api/playground.py` | In-process ASGI request | **Not reachable as outbound network** | ASGITransport only |
| `sdk/client.py` | Caller-supplied client base URL | Caller-owned SDK client; ordinary HTTPX | Out of scope |
| `seat_supervisor_cli.py` doctor health | Operator `gateway_url` | **Unwired**; ordinary urllib `urlopen` | Unchanged |

The table uses the 18-site inventory plus the explicit not-outbound and
caller-owned distinctions. No unconfirmed HTTPX or urllib site was guessed
or changed.

## Proposed bounded remediation

Priority is bounded to:

1. Disable urllib proxy handling or make proxy policy explicit and separately
   validated/pinned for confirmed call sites.
2. Wire `LiteLLMClient`, billing HTTPX, Paystack/Polar and seat-supervisor
   urllib through the central validator only after an owner-approved policy
   for private/provider destinations is chosen.
3. Leave ACP's private-peer design intact unless its own policy is separately
   authorized.
4. Do not alter in-process ASGI transports or caller-owned SDK behavior.

## Commands and exit codes

All commands ran from the repository root.

1. `git --no-pager status --short --branch`
   - Exit 0.
2. `git --no-pager rev-parse HEAD`
   - Exit 0.
3. Local HTTPS proxy stub plus `_urllib_fetch`
   - Exit 0.
   - Proxy observed `CONNECT 93.184.216.34:443`.
4. Local HTTP proxy stub plus `_urllib_fetch`
   - Exit 0.
   - Proxy observed `http://93.184.216.34/probe`.
5. Mixed public/private fake DNS answer
   - Exit 0.
   - Helper raised `OutboundUrlError`.
6. Static/source inventory of confirmed and unconfirmed call sites
   - Exit 0.

No tests were changed or added.
