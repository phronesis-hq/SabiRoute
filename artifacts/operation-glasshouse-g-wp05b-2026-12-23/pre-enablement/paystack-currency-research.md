# Paystack currency research — owner direction 2026-12-23

**Status:** RESEARCH ONLY. No currency other than NGN is launch-approved. GHS, KES, ZAR, RWF, XOF, USD and every other currency stay disabled until the actual merchant account proves entitlement and the required business evidence is supplied (owner direction, `APPROVALS.md`, 2026-12-23). Nothing in this note changes config or code. Supersedes the 2026-12 Paystack bullet in `LEDGER.md`.

## Launch-approved scope

| Currency | State | Evidence |
|---|---|---|
| NGN | **Launch-approved (owner, 2026-12-23)** — sole Paystack launch currency | Owner direction; Paystack docs list NGN (Kobo, ×100) |
| GHS | Disabled — research only | Not entitled on the connected merchant account (no evidence) |
| KES | Disabled — research only | Not entitled on the connected merchant account (no evidence) |
| ZAR | Disabled — research only | Not entitled on the connected merchant account (no evidence) |
| USD | Disabled — research only | Not entitled on the connected merchant account (no evidence) |
| XOF | Disabled — research only | Not on Paystack's current API reference currency table |
| RWF | Disabled — research only | **Not listed** in Paystack's current API reference or country list |

Entitlement is **per merchant account**, never inferred from country, continent, or a public product list. Public docs are not merchant-account evidence.

## What Paystack's current documentation says (checked 2026-12-23, docs mirror — paystack.com returned HTTP 403 to the fetch tool)

| Field | Documented | Source |
|---|---|---|
| Supported currency codes (API reference table) | NGN (Kobo), USD (Cent), GHS (Pesewa), ZAR (Cent), KES (Cent). RWF and XOF do **not** appear. | `documentation-v2.netlify.app/api/` ("Supported Currency" table; sample selector `NGNUSDGHSZARKES`) |
| Amount unit | "When sending an amount, it must be sent in the subunit of that currency… multiplying the base amount by 100." All five listed currencies use ×100. | same |
| Currency parameter | "On[e] of the supported currency the charge should be performed in. It defaults to your integration currency." | `…/docs/payments/accept-payments/` |
| Channels | `['card', 'bank', 'ussd', 'qr', 'mobile_money', 'bank_transfer']` — availability depends on account/currency. | same |
| Countries endpoint (`GET /country`) | Sample response shows only Nigeria (NG, default NGN, relationships NGN/USD) and Ghana (GH, default GHS, relationships GHS/USD). | `…/docs/api/miscellaneous/` |
| Settlement currency | Not documented on the pages reachable without a dashboard login. Public secondary sources say settlement is in the account's market currency, with USD settlement possible for some markets. **Unverified — needs merchant dashboard evidence.** | — |
| Activation of extra currencies | No official page reachable. Secondary sources say a Nigerian account defaults to NGN and additional currencies must be enabled in the dashboard or via Paystack support. **Unverified — needs merchant dashboard evidence.** | — |
| Account restrictions | Not documented on reachable pages. | — |

Public-source conflicts worth recording: some third-party integration docs also list XOF (Côte d'Ivoire) and one npm wrapper lists RWF; Paystack's own API reference table and country list do not. Treat every non-NGN code as unverified until the merchant account shows it.

## Merchant-account evidence required before any other currency is enabled

For each candidate currency (GHS, KES, ZAR, USD, XOF, RWF, others):

1. Paystack dashboard (or written Paystack support confirmation) showing the currency is enabled/available on the connected merchant account.
2. Settlement currency and payout account for that currency.
3. Accepted channels for that currency.
4. Any activation requirement or account restriction attached to it.
5. A sandbox/live test transaction reference in that currency.
6. Business evidence Paystack requires for the market (e.g. registered entity / compliance documents).

Until all six exist for a currency, it must not appear in `paystack_currency_allowlist`, `currency_routes`, or any pack price.

## Sources (checked 2026-12-23)

- https://documentation-v2.netlify.app/api/ — Supported Currency table (mirror of Paystack developer docs)
- https://documentation-v2.netlify.app/docs/payments/accept-payments/ — currency parameter, channels
- https://documentation-v2.netlify.app/docs/api/miscellaneous/ — `GET /country` sample response
- https://paystack.com/docs/api/ — search-result snippet only (page returned HTTP 403 to the fetch tool)
- Secondary (not evidence): https://www.chargebee.com/docs/payments/2.0/payment-gateways-and-configuration/paystack ; https://www.onlinestore.support/docs/payments/payment-gateways/paystack ; https://mctaba.com/learn/paystack/paystack-currency-not-supported-error ; https://eventify.io/knowledge-base/paystack-payment-gateway
