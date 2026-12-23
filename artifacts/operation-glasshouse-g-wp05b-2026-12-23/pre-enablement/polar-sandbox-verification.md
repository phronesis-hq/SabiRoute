# Polar sandbox verification — pre-enablement evidence (owner direction 2026-12-23)

**Status: PARTIALLY UNBLOCKED (2026-12-23) — sandbox token present and verified; webhook secret and sandbox product IDs absent; eight-case proof NOT run.** See `polar-sandbox-credential-check.md` for the credential, host and scope check. No billing/cloud flag enabled; §11.4 stays OPEN.

| Credential (name only) | State |
|---|---|
| `SABIROUTE_POLAR_ACCESS_TOKEN` | **set in the gitignored `.env`** (sandbox token, verified against `https://sandbox-api.polar.sh`; scopes `checkouts:read`, `checkouts:write`, `refunds:write` present) |
| `SABIROUTE_POLAR_WEBHOOK_SECRET` | unset |
| Sandbox product IDs (approved $5 plan, two-decimal and zero-decimal) | absent |
| `polar_api_base_url` sandbox override | absent (default is production `https://api.polar.sh`) |

Until the proofs below exist, **zero-decimal checkout stays disabled** and **partial refunds stay blocked from automatic processing and require an audited manual adjustment** (owner direction, 2026-12-23).

## Required sandbox proofs (to run once an owner supplies sandbox credentials and a sandbox product id)

For each row record: exact request method/path/headers/body, response status/body, signature headers, event name, amounts, and observed result.

1. **Two-decimal checkout** — create checkout in a two-decimal currency (e.g. USD); confirm `POST /v1/checkouts/` request shape, `amount` in ISO minor units, returned checkout id/URL, and `checkout.updated`/`order.paid` webhook.
2. **Zero-decimal amount representation** — create checkout in a zero-decimal currency (e.g. JPY or RWF); confirm whether the API treats the amount as whole units or minor units and what it echoes back. Do not enable a zero-decimal Polar currency until this matches the adapter's encoding.
3. **Full refund** — refund the full sandbox payment; record the exact event name(s), payload fields (`order.refunded` carries `total_amount`/`refunded_amount`; `refund.created`/`refund.updated` carry `amount`), and the ledger result against the locked quote.
4. **Partial refund** — refund part of the sandbox payment; record whether an `amount` for the refunded part is present and in which event; confirm the adapter's current behaviour (partial refunds are not auto-processed — they must produce a recorded, ignored/blocked row that an operator resolves with an audited manual adjustment).
5. **Webhook replay** — deliver the same signed webhook twice; confirm idempotent dedupe on provider event id and no double credit.
6. **Delayed / out-of-order webhooks** — deliver `order.paid` after a delay and `refund.*` before `order.paid`; confirm ledger ordering, expiry check, and superseding-row behaviour.
7. **Amount / currency mismatch rejection** — signed webhook with a different amount or currency than the locked quote; confirm recorded and not credited.
8. **Reconciliation against the locked quote** — compare provider checkout amount, paid amount, and ledger row against `fx_rate`/`fx_source`/`presentment_amount_minor` from the lock.

## Unit-level coverage that already exists (not a substitute for sandbox proof)

`tests/test_g_wp05b_catalogue_adapters.py` and `tests/test_g_wp05b_routes.py` cover the adapter request shape, Standard Webhooks signature (`webhook-id`/`webhook-timestamp`/`webhook-signature`, `v1,` + base64 HMAC-SHA256 of `id.ts.body`), key formats (`whsec_`, legacy `polar_whs_`, raw), event dispatch, replay dedupe, mismatch rejection, and quote reconciliation with injected fixtures. These ran green on 2026-12-23 (focused suite 109 passed). They prove the adapter against documented shapes, not against Polar's sandbox.

## Owner inputs needed to unblock

- Polar sandbox organisation access token (`SABIROUTE_POLAR_ACCESS_TOKEN`) and webhook signing secret (`SABIROUTE_POLAR_WEBHOOK_SECRET`).
- Sandbox product id(s) for the approved $5 plan in the test currencies.
- `polar_api_base_url` override if the sandbox host differs from `https://api.polar.sh`.
