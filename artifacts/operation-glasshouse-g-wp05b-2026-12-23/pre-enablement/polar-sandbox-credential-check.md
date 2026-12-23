# Polar sandbox credential check — 2026-12-23

New evidence file; supersedes the "BLOCKED — no sandbox credentials" status in `polar-sandbox-verification.md`; linked from `polar-sandbox-verification.md` and `README.md`. Owner instruction: continue Polar sandbox verification; never print/echo/log the token; confirm sandbox token and sandbox host; check remaining inputs; run the eight-case proof only when inputs exist.

**Result: PARTIALLY UNBLOCKED — eight-case proof NOT run. No billing/cloud flag enabled; §11.4 stays OPEN; zero-decimal and automatic partial-refund handling stay disabled.**

## 1. Token loading (no value displayed)

| Check | Result |
|---|---|
| Loaded through repo mechanism (`sabiroute.config.loader._load_environment_file`, the loader `load_config` calls) | **Yes** — `SABIROUTE_POLAR_ACCESS_TOKEN` present and non-empty after load |
| Format metadata | length 53, prefix `polar_oat_` (Organization Access Token); value never printed, logged or committed |
| `.env` mode 600 | owner-supplied; the file was not opened directly by the builder, only through the repo loader |

## 2. Sandbox host and token type

- Verified from Polar docs (`https://polar.sh/docs/integrate/sandbox`, fetched 2026-12-23): sandbox API host is **`https://sandbox-api.polar.sh`**; production API is `https://api.polar.sh`; "Production tokens don't work in the sandbox, and sandbox tokens don't work in production."
- `BillingSettings.polar_api_base_url` defaults to `https://api.polar.sh` (production) and no `billing:` block exists in `config/config.yaml`. **No production endpoint was called with this token.** Probes went only to `https://sandbox-api.polar.sh`.
- **Token is a sandbox token (VERIFIED BY RUNTIME):** `GET https://sandbox-api.polar.sh/v1/checkouts/?limit=1` → HTTP **200**, body `{"items":[],"pagination":{"total_count":0,"max_page":0}}`. A production token is rejected by the sandbox per Polar docs.
- Trailing-slash note: `GET /v1/checkouts?limit=1` returns 307 to `/v1/checkouts/?limit=1`.

## 3. OAT scope check (minimum required: `checkouts:read`, `checkouts:write`, `refunds:write`)

Probes are read-only or validation-only (`{}` bodies that create nothing); no resource was created.

| Scope | Probe | Result | Verdict |
|---|---|---|---|
| `checkouts:read` | `GET /v1/checkouts/?limit=1` | 200 | **present** |
| `checkouts:write` | `POST /v1/checkouts/` body `{}` | 422 `RequestValidationError` (missing CheckoutCreate fields) — auth accepted | **present** (no 403) |
| `refunds:write` | `POST /v1/refunds/` body `{}` | 422 `RequestValidationError` (missing `order_id`, `reason`, …) — auth accepted | **present** (no 403) |

No extra product/order/webhook scopes were requested or probed.

## 4. Remaining owner inputs — BLOCKING the eight-case proof

| # | Missing input | State | Exact setup still needed |
|---|---|---|---|
| 1 | `SABIROUTE_POLAR_WEBHOOK_SECRET` | **absent** (unset in process env and repo env loader) | Create a sandbox webhook endpoint in `https://sandbox.polar.sh` → organization settings → Webhooks, pointing at a reachable callback URL for `POST /admin/billing/polar/webhook`. Locally: expose the local API over HTTPS with a tunnel (e.g. `cloudflared tunnel --url http://127.0.0.1:<port>` or ngrok) or use the `polar webhook listen` CLI forwarder; subscribe to at least `checkout.updated`, `order.paid`, `order.refunded`, `refund.created`, `refund.updated`; copy the endpoint's signing secret into `SABIROUTE_POLAR_WEBHOOK_SECRET` in the gitignored `.env`. |
| 2 | Sandbox product/price IDs for the approved $5 plan — one two-decimal currency (e.g. USD) and one zero-decimal currency (e.g. JPY) | **absent** (no `SABIROUTE_POLAR_PRODUCT_ID*` env or billing config) | Create the single approved $5 plan product(s) in the sandbox organization with a fixed price per test currency and supply the product IDs. Token lacks `products:read` by design, so the builder cannot list them; owner must supply IDs. |
| 3 | Sandbox API base URL configuration | default production `https://api.polar.sh`; no billing block in `config/config.yaml` | Set `polar_api_base_url: https://sandbox-api.polar.sh` in the sandbox test configuration before any app-level run. |

## 5. Eight-case proof status

| Case | Result |
|---|---|
| 1 two-decimal checkout | **NOT RUN** — needs #2 product ID + #3 base URL |
| 2 zero-decimal representation | **NOT RUN** — needs #2 zero-decimal product ID; zero-decimal checkout remains disabled |
| 3 full refund | **NOT RUN** — needs a paid sandbox order |
| 4 partial refund | **NOT RUN** — automatic partial-refund processing remains disabled; audited manual adjustment only |
| 5 webhook replay | **NOT RUN** — needs #1 webhook secret + endpoint |
| 6 delayed/out-of-order webhooks | **NOT RUN** — needs #1 |
| 7 amount/currency mismatch rejection | **NOT RUN** — needs #1 and a paid checkout |
| 8 locked-quote reconciliation | **NOT RUN** — needs checkouts/orders |

No provider request/response evidence beyond the probes above exists; nothing is claimed passed.
