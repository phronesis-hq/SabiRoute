# U-07 / SEC-1 / SEC-SSRF-CONNECT / SEC-A10 — SSRF Investigation and Local Reproduction

Date: 2027-01-01. Branch: `main`, HEAD `c961d9a3` (unchanged; no Git mutation).
Scope: read-only investigation plus reproduction with local test doubles only.
No source, test, or config file was changed. Findings remain OPEN. No closure claim.

Method: every reproduction ran in one process against loopback HTTP(S) servers
bound to `127.0.0.1` on ephemeral ports, plus a monkeypatched resolver for the
async path. No external network, no live provider, no production system.
Harness: `/tmp/ssrf-repro-07/repro.py` (throwaway, outside the repo), run as
`uv run python /tmp/ssrf-repro-07/repro.py` from the repo root; exit code 0;
12 checks, 12 CONFIRMED, 0 unconfirmed.

Harness test doubles:
- `sink`: plain HTTP server on 127.0.0.1, records every request it receives.
- `origin-http` / `origin-https`: servers that answer every request with
  `302 Location: http://127.0.0.1:<sink-port>/sink` (the https one uses a
  throwaway self-signed cert; the harness disables in-process TLS verification
  to simulate an origin holding a legitimately trusted certificate, which the
  real attack also has).
- Async resolver double: `socket.getaddrinfo` and
  `anyio._core._sockets.getaddrinfo` patched so the URL host string stays
  public-looking (`rebind.localtest`) while connect-time resolution returns
  `127.0.0.1`.

## 1. Confirmed reproductions

### Finding 1 — webhook config validator is scheme-only (repo path corrected)

The path is `src/sabiroute/config/validation.py` — symbol `_validate_webhooks`,
lines 127–168, reached from `validate_config` line 96, itself called from
`src/sabiroute/config/loader.py:269` and `src/sabiroute/onboarding/apply.py:44`.

The only URL rule is `endpoint.url.startswith("https://")` (line 148). No host,
IP, or resolution check. Verified by direct call:

```
_validate_webhooks(enabled=True, endpoints=[
  https://127.0.0.1:9/sink, https://2130706433/sink, https://169.254.169.254/sink])
→ all three accepted
```

`2130706433` is the decimal form of `127.0.0.1`. So a config file can direct
webhook delivery at loopback or the cloud-metadata address, and delivery
(`monitoring/webhooks.py:_post`, httpx) will dial it.

### Finding 2 — urllib redirect bypass (all locally reachable call sites)

Each site passed its entry-level check on the original https (or http, for the
unvalidated ones), then urllib's default opener followed the 302 to the
loopback sink. Observed sink hits:

| Call site | Entry check | Redirect followed to sink | Status |
|---|---|---|---|
| `harness/plugin_registry.py:588` `fetch_index` | `_HTTPS_URL` prefix regex, line 597 | yes (`/sink` hit recorded) | CONFIRMED |
| `harness/plugin_registry.py:630` `fetch_index_digest` | `_HTTPS_URL` prefix regex, line 641 | yes | CONFIRMED |
| `security/oidc.py:264` `fetch_jwks_from` | `issuer.startswith("https://")`, line 267 | yes; then `OidcError` on non-JSON sink body | CONFIRMED |
| `onboarding/live.py:147` `_urllib_fetch` | none at call site (upstream `validate_provider_base_url`, see below) | yes | CONFIRMED |
| `onboarding/live.py:157` `_urllib_probe` | none at call site | yes | CONFIRMED |
| `context_intelligence/semantic/adapter.py:77` | none (endpoint wholly unvalidated, see Finding 3) | yes | CONFIRMED |

Not reproduced (kept as gaps):
- `seat_supervisor_cli.py:3947` (gateway health): identical `urlopen` pattern,
  but exercising it requires the full CLI harness; structural only.
- `security/tenant_oidc.py`: delegates to `security/oidc.py:fetch_jwks_from`,
  so it inherits the same behavior; not separately reproduced.

### Finding 3 — `SemanticBackendSettings.endpoint` is unvalidated

`src/sabiroute/context_intelligence/config.py:260` — `endpoint: str | None`,
no validator anywhere on the model or in `validate_config`. Direct
construction accepted all of:

```
http://127.0.0.1:9/sink          → accepted
http://2130706433/               → accepted (decimal loopback)
http://169.254.169.254/latest/meta-data/ → accepted (metadata)
```

And `LLMLingua2Adapter.compress` (remote inference) actually POSTs the
configured endpoint; with a loopback origin it followed the redirect to the
sink (observed `/sink` hits).

### Finding 4 — httpx connects on resolve-time address; no pinning or re-check

With the resolver double (URL host `rebind.localtest`, connect-time answer
`127.0.0.1`), an httpx POST in the exact shape of
`monitoring/webhooks.py:_post` (lines 262–270, `httpx.AsyncClient(...).post(url, ...)`)
succeeded: status 200, sink hit recorded, exactly one resolution for the host.
No SabiRoute code pins the validated address or re-validates the resolved IP
at any httpx call site (`monitoring/webhooks.py:269`, `providers/litellm_client.py:~99`,
`billing/fx.py:144`, `billing/providers/polar.py:63`, `billing/providers/paystack.py:47`).
The TOCTOU window between any config-time string check and connect-time
resolution is real and unmitigated.

### Related confirmed validator fact — decimal-IP acceptance in `validate_provider_base_url`

`src/sabiroute/config/models.py:119`. Direct calls:

```
http://2130706433/        → ACCEPTED   (decimal 127.0.0.1)
http://127.0.0.1:4000/    → ACCEPTED   (loopback allowed by design for local providers)
http://2130706433:4000/   → ACCEPTED
https://169.254.169.254/  → REJECTED   (literal match only)
```

The link-local/metadata refusal matches literals only; equivalent encodings of
the metadata address (decimal, other integer forms) pass. This is the
validator `onboarding/live.py` and `providers/registry.py:161` rely on.

## 2. Full outbound-URL inventory (18 sites)

| # | Path : lines | Symbol | Input source | Validation | Status |
|---|---|---|---|---|---|
| 1 | `src/sabiroute/security/oidc.py:264-273` | `fetch_jwks_from` | config (`OidcSettings.issuer`) | https prefix only | CONFIRMED gap (redirect bypass reproduced) |
| 2 | `src/sabiroute/security/tenant_oidc.py` | tenant JWKS path | config | inherits #1 | GAP (inherits #1; not separately reproduced) |
| 3 | `src/sabiroute/harness/plugin_registry.py:588-628` | `fetch_index` | manifest/index URL | `_HTTPS_URL` regex, entry only | CONFIRMED gap |
| 4 | `src/sabiroute/harness/plugin_registry.py:630-655` | `fetch_index_digest` | derived `<url>.sha256` | `_HTTPS_URL` regex, entry only | CONFIRMED gap |
| 5 | `src/sabiroute/onboarding/live.py:147-155` | `_urllib_fetch` | operator `api_base` config | upstream `validate_provider_base_url` (scheme + literal-metadata only) | CONFIRMED gap (redirect reproduced; decimal-IP acceptance confirmed) |
| 6 | `src/sabiroute/onboarding/live.py:157-170` | `_urllib_probe` | same as #5 | same as #5 | CONFIRMED gap |
| 7 | `src/sabiroute/context_intelligence/semantic/adapter.py:62-79` | `LLMLingua2Adapter.compress` (remote) | config `SemanticBackendSettings.endpoint` | NONE | CONFIRMED gap |
| 8 | `src/sabiroute/config/validation.py:127-168` | `_validate_webhooks` | config webhook endpoints | https prefix only | CONFIRMED gap (Finding 1) |
| 9 | `src/sabiroute/monitoring/webhooks.py:262-270` | `WebhookDispatcher._post` | validated (scheme-only) endpoint URL | scheme-only at config time; none at connect time | CONFIRMED gap (TOCTOU shape reproduced) |
| 10 | `src/sabiroute/providers/litellm_client.py:~85-101` | `LiteLLMClient` request | operator `api_base` | `validate_provider_base_url` (literal-only) | GAP (same validator class as #5; not separately dialed) |
| 11 | `src/sabiroute/billing/fx.py:138-146` | `http_get_text` | config `base_url` (default fixed https hosts) | none beyond config defaults | GAP (destination operator-fixed; not reproduced) |
| 12 | `src/sabiroute/billing/providers/polar.py:60-73` | `PolarClient._call` | config `polar_api_base_url` | none | GAP (not reproduced) |
| 13 | `src/sabiroute/billing/providers/paystack.py` | Paystack client call | config base URL | none | GAP (not reproduced) |
| 14 | `src/sabiroute/agent_protocols/acp.py:70-86, 127-137` | `validate_peers` / `AcpClient` | config peer `base_url` | private/loopback-only by design (D-15-F) | NOT a defect (allowlist is the design; decimal-IP loopback is within its intent) |
| 15 | `src/sabiroute/agent_protocols/a2a.py:192` | A2A handler | in-process ASGI | n/a | NOT outbound |
| 16 | `src/sabiroute/sdk/client.py:221` | SDK client | caller-supplied `base_url` | n/a | OUT OF SCOPE (client-side library; caller owns the destination) |
| 17 | `src/sabiroute/api/chat.py:301`, `api/playground.py:129` | chat/playground | in-process dispatch | n/a | NOT outbound |
| 18 | `src/sabiroute/seat_supervisor_cli.py:3941-3955` | doctor gateway health | operator `gateway_url` config | none | GAP (structural twin of #5; not reproduced) |

Counts: 8 CONFIRMED gap rows (1, 3, 4, 5, 6, 7, 8, 9), 6 gaps by structure or
inheritance not reproduced (2, 10, 11, 12, 13, 18), 4 non-outbound/out-of-scope
rows (14, 15, 16, 17).

## 3. Canonical ID mapping

All findings roll up under U-07 / SEC-1 / SEC-SSRF-CONNECT / SEC-A10
("SSRF, DNS rebinding and redirect handling", `SABIROUTE_MASTER_SECURITY_REGISTER.md`
line 143, section 4.10, status OPEN / verification required). No new register
ID is claimed. The register note added alongside this report is narrow and
additive: it records the reproduction evidence, keeps status OPEN.

Mapping to register §4.10 concerns:
- "Redirects may bypass the original destination check" → Finding 2, CONFIRMED.
- "DNS resolution may change between validation and connection" → Finding 4, CONFIRMED (shape).
- "User-controlled URL may reach loopback/private/link-local/metadata" → Findings 1, 3 and the decimal-IP validator fact, CONFIRMED.
- IPv4/IPv6 mixed answers, proxy/env behavior, log disclosure → still UNVERIFIED (not in scope of this reproduction).

## 4. Bounded remediation order (proposal only; nothing applied)

1. Central destination validator (`ipaddress`-based, resolves and checks
   A/AAAA, rejects loopback/private/link-local/metadata/multicast/reserved,
   handles decimal and alternate IP encodings) in one module; reuse it from
   `validate_provider_base_url`, `_validate_webhooks`, and
   `SemanticBackendSettings`.
2. Disable redirect following on every urllib site (custom opener with
   `HTTPRedirectHandler` removed) or re-validate each hop; six call sites,
   mechanical change.
3. Connect-time pinning or re-validation for the httpx sites, or at minimum
   resolve-then-validate-then-dial-the-same-IP.
4. `SemanticBackendSettings.endpoint`: require https plus the central validator
   when `inference == "remote"`.
5. Decimal-IP hardening inside `validate_provider_base_url` (normalize via
   `ipaddress.ip_address` after `urlsplit`; the current literal-only metadata
   match misses equivalent encodings).
6. Test matrix per route: for each of the 8 confirmed sites, one test asserting
   loopback/decimal/metadata destinations are refused at validation or
   connection, and one asserting a legitimate https destination still works.

## 5. Residual risks (unverified)

- Proxy environment variables (`HTTP_PROXY`/`HTTPS_PROXY`/`NO_PROXY`) are
  honored by urllib and httpx defaults and can reroute any of these calls;
  not tested.
- Log/error leakage of internal addresses: `OidcError` messages embed the
  underlying exception, which can contain the resolved address; not audited.
- Single-label host acceptance in `_is_internal_host` (ACP path) is deliberate
  but worth a second look under the central validator.
- Pre-existing `tests/test_harness_conformance_r2b.py` failures remain
  unrelated and untouched.

## 6. Commands and results

```
uv run python /tmp/ssrf-repro-07/repro.py   → exit 0
TOTAL: 12 checks; CONFIRMED=12; GAP=0
```

Direct validator probes (inline, exit 0):
- `_validate_webhooks` accepted loopback / decimal-IP / link-local https URLs.
- `validate_provider_base_url` accepted `http://2130706433/`,
  `http://127.0.0.1:4000/`, `http://2130706433:4000/`; rejected
  `https://169.254.169.254/`.

Observed destinations: every recorded request landed on the 127.0.0.1 sink
server; no request left the machine.