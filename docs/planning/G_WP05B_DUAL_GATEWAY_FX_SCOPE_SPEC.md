# G-WP-05B — Global multi-currency checkout with Polar and Paystack (ACCEPTED — Phase 87)

**Status:** Accepted (2026-12-23, owner) — Phase 87 · **Date:** 2026-12-23 · **Owner:** SabiRoute owner
**Operation:** Operation Glasshouse (commercial/account-plane backend). Compass `C-WP-06` consumes this contract; Glasshouse `S4b` updates public disclosure text. This is not a Compass, Lantern, S4b infrastructure, or new-operation build.
**Phase:** 87, assigned by the owner at acceptance (2026-12-23) under AR-OD-A9. Acceptance recorded in `APPROVALS.md` ("Operation Glasshouse G-WP-05B — … Accepted (2026-12-23, owner) — Phase 87").
**Proposed migration:** `0017-wp05b-dual-gateway-fx`, appended after `0016-wp05-checkout-payments`.
**Base inspected:** working branch `feat/operation-compass-c0-source-typing` @ `00de7077` plus uncommitted accepted S1–S4b/Compass/Lantern work.

**This document is the single normative spec.** “Scope spec” and “engineering spec” are not separate artifacts here: this file contains the accepted boundary, owner decisions, contracts, schema, tests, gates, and non-goals. A later implementation plan may sequence work, but it must not redefine these contracts.

**Hard enablement gate:** `cloud_account.enabled` and `billing.enabled` remain `false` (defaults) until the owner separately enables them. No live Polar or Paystack request is required in unit tests. Enablement requires sandbox proofs for both providers, FX-failure proof, PostgreSQL migration proof, and dated owner approval of updated S4b text. This spec does not flip a flag.

---

## 0. Owner decisions locked in principle

| Id | Decision | Locked rule |
|---|---|---|
| D-GW05B-01 | Provider/currency routing | Currency is the user-controlled toggle. Provider is selected from a deployment-configured, provider-entitled currency matrix. Default policy: Paystack is available for African local currencies its merchant account is entitled to accept (for example NGN, GHS, KES, ZAR, RWF, XOF where approved); Polar handles global presentment currencies (USD, CAD, EUR, GBP, CNY, INR and other entitled currencies). Paystack may be used for a global currency only when that merchant account explicitly supports it; it is never assumed. Geo/IP may only prefill UI and never selects or overrides the server-side provider. |
| D-GW05B-02 | Top-up catalogue | Server-owned fixed credit-pack catalogue. Each pack has a stable id and integer credit micro-USD, plus provider/currency price entries. Polar entries reference the provider one-time product/price for that currency; Paystack amounts derive from the locked FX quote after merchant-currency eligibility is confirmed. No arbitrary client-supplied amount or provider override in the new checkout contract. |
| D-GW05B-03 | FX sources and freshness | **Primary source: open-source Exchange API (`fawazahmed0/exchange-api`) USD-base snapshots, self-hosted/mirrored by SabiRoute. Alternate: self-hosted Frankfurter** for currencies it covers. **Optional tertiary: Open Exchange Rates (OXR)** only when an owner-supplied free/paid credential and current plan terms allow the configured refresh schedule; it is not open source and is never the sole required source. Runtime uses a configured per-currency source chain, records the selected source and source `as_of` timestamp, and locks that quote into the checkout intent. No hard-coded rates and no averaging. A source is usable only while fresh for its publication cadence; a currency lacking a supported fresh quote is disabled. USD identity rate is `1`; existing locked intents keep their locked quote until expiry. |
| D-GW05B-04 | Lock and rounding | Lock provider, currency, presentment minor-unit amount, canonical decimal FX rate, source, and timestamp into the checkout intent. Use integer minor units and `ROUND_HALF_UP`. Never reprice at webhook or verification. |
| D-GW05B-05 | Credit semantics | A pack defines a fixed micro-USD wallet credit. The provider collects the locked presentment amount. Verification/webhook must match both locked amount and currency exactly before crediting. |
| D-GW05B-06 | Fees, refunds, chargebacks | Processor fees are never deducted from credits; they are separate disclosed adjustments when evidenced. Refunds/chargebacks are append-only superseding adjustments using the original intent's locked quote/rate; full refund reverses the original credited micro-USD exactly. |
| D-GW05B-07 | Preference | No profile preference table in v1. UI may remember a selection locally, but every checkout request is explicit and server-validated. |
| D-GW05B-08 | Legal | S4b public text must name Polar and Paystack, explain Merchant-of-Record versus local processor roles, multi-currency presentment, FX locking, refunds, and fees. Existing page infrastructure is reused; pages remain 404/unlinked until owner-approved text records exist. The USD list-price rule remains; local-currency checkout display is explained rather than inventing multiple public price tables. |
| D-GW05B-09 | Enablement | Keep existing flags default-off. Require both provider sandbox proofs, missing/stale FX tests, replay tests, PostgreSQL `0017` upgrade/reverse/re-upgrade proof, and owner-approved legal text before enabling. |
| D-GW05B-10 | Performance infrastructure | Database reservations and append-only ledger remain authoritative. No Redis balance/hold dual-write, no edge cache, no Cloudflare Worker, and no live FX fallback constants in this slice. |

---

## 1. Goal and done definition

Extend accepted S4a from one USD list price with a Paystack seam to a global multi-currency checkout path with Polar and Paystack while preserving the S4a wallet invariants: integer micro-USD accounting, append-only ledger, read-time balance, organisation-row overdraft lock, one-pending-intent rule, idempotency, signature-only webhooks, tenant isolation, and default-off operation.

Done means: the public checkout contract exposes a fixed pack plus explicit currency from the entitled currency catalogue; each currency routes through exactly one configured primary provider; every non-USD quote locks an ISO 4217 minor-unit amount, canonical FX rate, source, and timestamp; Paystack is offered only for currencies the merchant account is entitled to accept; Polar-backed global currencies use configured provider prices; webhooks and verification credit exactly once only when provider, intent, amount, and currency match; replay never creates a second grant; stale or missing FX rates fail closed; existing wallet holds/spend settlement continue to use micro-USD with no routing bypass; old S4a invariants remain covered; and flag-off behaviour is unchanged.

---

## 2. Verified starting point

| Fact | Evidence |
|---|---|
| S4a ledger/store exists and is append-only with read-time balance and organisation-row locking | `src/sabiroute/billing/ledger_store.py`; `src/sabiroute/security/store.py` `0015`/`0016`, append-only triggers |
| Checkout intent currently forces `currency="USD"`, `currency_display="NGN"`, and one pending intent per organisation | `ledger_store.py:382-410`; `tenant_wallet.py:149-236` |
| Phase 59 checkout helper explicitly rejects non-USD and has Paystack-only names | `src/sabiroute/billing/checkout.py` |
| `BillingSettings` has `enabled=False`, fixed `currency="USD"`, and only Paystack key fields | `src/sabiroute/config/models.py:988-999` |
| Payment-event dedupe is Paystack-shaped and credit keys use `paystack:<reference>` | `ledger_store.py:457-670` |
| Paystack webhook verifies HMAC-SHA512 and returns 401 for missing/bad signatures, 200 otherwise | `src/sabiroute/api/tenant_wallet.py:361-426` |
| Production wiring currently has injected `wallet_store`, `paystack_initiator`, and `paystack_verifier` seams with no Polar equivalent | `src/sabiroute/gateway.py`; grep shows test-only store/initiator wiring |
| S4b legal infrastructure is built but has no approved records; every page is 404/unlinked | `docs/legal/README.md`; `src/sabiroute/api/legal.py` |
| Accepted S4b text rules name Paystack and require an owner-approved revision before publication | `docs/planning/S4B_LEGAL_PRICING_DISCLOSURE_SCOPE_SPEC.md`; `APPROVALS.md` Phase 85 |
| Current migration head is `0016-wp05-checkout-payments` | `src/sabiroute/security/store.py:484-540` |

---

## 3. Scope

### 3.1 In scope

1. Glasshouse billing configuration for an extensible enabled-currency catalogue, per-provider merchant entitlements, primary-provider routing, fixed packs with provider/currency price entries, provider credentials, FX source/cache settings, and injected provider seams.
2. Server-side FX rate service with freshness checks and no hard-coded fallback for new checkouts.
3. Provider-neutral checkout domain plus Paystack and Polar adapters.
4. Additive migration `0017-wp05b-dual-gateway-fx` adding quote/provider/ISO-minor-unit metadata to checkout intents, payment events, and ledger rows.
5. New authenticated read route for billing options and updated checkout-intent create/get/verify contracts.
6. Polar webhook route and provider-neutral event ingestion/dedupe; existing Paystack route remains reachable.
7. Tests, PostgreSQL proof, flag-off proof, sandbox/evidence requirements, and rollback.
8. Handoff contract for Compass `C-WP-06` and a text-revision list for Glasshouse `S4b`.

### 3.2 Out of scope

- Compass UI implementation (`C-WP-06`) and public legal page implementation; those slices consume this contract.
- S4b templates/router rewrite; only the required text-revision list is defined here.
- Lantern operator-console changes.
- Subscriptions, recurring billing, plan grants, trials, coupons, taxes/VAT engines, invoicing/email, auto-top-up, low-balance alerts, reusable card tokens, refunds UI, or disputes UI.
- Geo-IP routing or trusting CDN country headers as payment authority.
- Asserting that Paystack supports every African currency or a global currency without checking the merchant account's actual entitlement; disabling a currency because FX metadata is unavailable; auto-failing over a currency to a different provider without an explicit route; averaging/arbitraging rates across FX sources; crypto; or payment methods that do not use the two provider adapters.
- Redis hot balances/holds, Redis Streams, outbox workers, Cloudflare Workers, edge caches, or Neon/Upstash deployment choices.
- Changes to routing, completion admission, provider/model routing, API-key budgets, workspace budgets, S1/S2/S3 contracts, or TBR-14 routes.
- New balance projection table, editable ledger history, hidden FX spread, token markup, margin figures, or expiring credits.
- Any flag flip, commit, branch, merge, rebase, or push without separate owner instruction.

---

## 4. Configuration contract

Extend `BillingSettings` without a new top-level flag:

- `enabled: bool = False` unchanged; all new routes remain behind `cloud_account.enabled` AND `billing.enabled`.
- `paystack_currency_allowlist`: ISO 4217 currencies the connected Paystack merchant account is explicitly entitled to accept. This is owner/config data supported by merchant evidence; it is never inferred from a continent or country list. Unknown currency codes or unsupported values are a startup/config error when billing is enabled.
- `polar_currency_allowlist`: ISO 4217 currencies for which active Polar products/prices exist. This is owner/config data supported by provider capability; it is never assumed for every global currency.
- `currency_routes`: immutable mapping from each enabled currency to exactly one primary provider (`polar` or `paystack`). A route is valid only when the currency appears in that provider's allowlist. This produces an ordered currency catalogue; there is no implicit provider failover. A currency can be added by configuration once provider entitlement, ISO metadata, FX availability, and an active pack price all exist.
- `supported_currencies`: derived from valid `currency_routes`; `USD` is always supported when billing is enabled via the identity rate. Other currencies are returned only when fresh/available FX and an active pack price exist at request time.
- `packs`: tuple of `BillingPackSettings` with `id` (stable slug), `credit_micro_usd` positive integer, `list_price_micro_usd` positive integer and equal to credit under current D02 top-up semantics, `prices` entries for provider/currency/amount, and `active: bool`. Polar entries carry a non-empty `polar_product_id`/provider price reference; Paystack entries use the locked FX quote. Production pack ids/amounts/product ids are deployment config, not invented in code.
- `polar_access_token: str | None = None`, `polar_webhook_secret: str | None = None`, `polar_api_base_url` optional for sandbox; secrets resolve from config or the corresponding `SABIROUTE_POLAR_*` env vars and are never logged/returned.
- `paystack_secret_key`/`paystack_public_key` remain optional; `SABIROUTE_PAYSTACK_SECRET_KEY` remains supported.
- `fx_provider_order: tuple[str, ...] = ("exchange_api", "frankfurter", "open_exchange_rates")`; `exchange_api` and `frankfurter` may point at self-hosted snapshot/mirror URLs with no API key. `open_exchange_rates` is disabled unless an owner-supplied app id is configured. Each source entry has `enabled`, `base_url`/`snapshot_path`, `cache_seconds`, `max_age_seconds`, and optional env-referenced credential. `fx_max_disagreement_bps: int = 200` controls cross-check tolerance when two fresh sources cover the same currency.
- Source defaults: `exchange_api` cache <= 6 h and max snapshot age <= 72 h; `frankfurter` cache <= 6 h and max age <= 72 h; `open_exchange_rates` cache <= 6 h and max age per its current plan/publication cadence (conservative default 6 h). No source may serve a quote older than its configured maximum age.
- Existing `currency: str = "USD"` remains for compatibility and means the wallet/list-price currency. It does not permit non-USD ledger normalization.

When billing is enabled, missing provider credentials are surfaced as typed 503 at the affected provider call. Missing/invalid FX configuration blocks only non-USD checkout with `fx_unavailable`; USD uses the identity rate and remains available. If the snapshot does not return a configured currency, that currency is omitted from options rather than quoted with a fake value.

---

## 5. Currency and FX contract

### 5.1 Supported presentment

The enabled catalogue is the intersection of: ISO 4217 currency metadata, a configured `currency_routes` entry, the provider's explicit merchant/product allowlist, a current FX quote (except USD identity), and an active pack price for that provider/currency. The catalogue is extensible and must include African local currencies such as `GHS` (correct ISO code; not historical `GHC`), `KES`, `ZAR`, `RWF`, `XOF` and others only where Paystack entitlement exists, plus global currencies such as `CAD`, `EUR`, `GBP`, `CNY`, `INR` and others where Polar (or explicitly entitled Paystack) supports them. No exhaustive currency list is hard-coded into routes.

The wallet and all routing/accounting remain micro-USD. Presentment currency is locked quote metadata, not a second wallet balance. If both providers are entitled for one currency, configuration selects exactly one primary route in v1; it never auto-switches based on geography, amount, or provider failure.

### 5.2 FX service

Define an injected interface equivalent to:

```text
FxRate(base: "USD", quote: str, rate: Decimal, source: str, as_of: datetime, captured_at: datetime)
get_rate(quote: str) -> FxRate
```

- USD rate is exactly `Decimal("1")`, source `identity`, captured_at request time, and needs no network.
- The primary adapter is open-source `fawazahmed0/exchange-api` USD-base snapshots (self-hosted/mirrored). Its raw JSON and publication timestamp are normalized to a positive, finite canonical decimal string; store at most 18 fractional digits without binary float conversion. `as_of` is the snapshot's publication time, never the fetch time.
- The alternate adapter is self-hosted Frankfurter for the currencies its ECB-based coverage includes. It provides a fallback/validation path for global currencies such as USD, CAD, EUR, GBP, CNY, INR and the covered currencies; it must not be treated as covering NGN/GHS/KES/RWF/XOF unless its actual source data includes them.
- The optional OXR adapter is enabled only with an owner-supplied app id and a plan/terms-compatible refresh schedule. Because it is not open source, OXR is not required for correctness and cannot be the only source for a launch currency.
- Source selection for a currency is deterministic: validate configured sources in `fx_provider_order`, reject disabled/unsupported/stale/malformed entries, and select the first valid fresh quote. If two fresh sources cover the currency, compare them and fail closed with `fx_unavailable` when divergence exceeds `fx_max_disagreement_bps`; never average or silently pick the higher/lower value.
- Source failure, timeout, malformed rate, non-positive rate, missing currency, or stale cache skip that source; if no valid source remains, return 503 `fx_unavailable`. No fallback constant is used for new checkouts.
- A currency absent from every configured FX response is unsupported until an owner-approved source covers it. There is no triangulation through an unapproved currency and no hard-coded fallback.
- A previously created intent keeps its stored rate/amount until expiry even if the live cache later changes. Webhook/verification never fetches a new rate.
- Unit tests inject a fake clock/provider; no test makes a live FX network request.

Selection rationale: [`fawazahmed0/exchange-api`](https://github.com/fawazahmed0/exchange-api) provides broad fiat coverage and can be mirrored without a vendor subscription. [`Frankfurter`](https://frankfurter.dev/) ([source](https://github.com/lineofflight/frankfurter)) is a strong self-hosted open-source option but tracks ECB reference currencies and does not provide most African local currencies (for example NGN/GHS/KES/RWF/XOF). The open-source trade-off is daily community-maintained data rather than a paid intraday SLA; therefore we store `fx_as_of`, reject snapshots older than each source's allowed age, lock every checkout quote, and never claim the rate is a live market quote. Frankfurter remains valuable as an independent alternate/check for global currencies, not as the sole source. [`Open Exchange Rates`](https://openexchangerates.org/) remains an optional adapter where its free-plan terms and quota fit the deployment.

OXR free-tier assessment: OXR can be technically viable as an optional tertiary source if the current free plan's monthly request quota, update cadence, USD-base restriction, attribution and commercial-use terms fit our single shared scheduled fetch. At a 6-hour refresh, one process makes about 120 requests per 30-day month, so quota is not inherently prohibitive; per-request or per-worker fetching is. However, OXR free is not open source, has no production SLA and its quota/terms can change, so it must be disabled by default unless configured and must never be assumed to remain free.

### 5.3 Quote calculation

For a pack with `list_price_micro_usd`, an ISO 4217 currency exponent `E` (for example NGN/KES/GHS/ZAR/USD/EUR/GBP/CAD/CNY/INR = 2; RWF/XOF = 0; currencies such as KWD = 3 when enabled), and a rate `R` (quote units per USD):

- `presentment_amount_minor = quantize((list_price_micro_usd / 1_000_000) * R * 10^E, ROUND_HALF_UP)` as an integer in ISO 4217 minor units. For USD, `R=1`; pack price must be cent-aligned and exactness can use integer division rather than float.
- `fx_rate` is the exact canonical decimal `R`; no float arithmetic. `presentment_currency` is the selected ISO 4217 code and the minor-unit exponent is stored with the quote for audit. `amount_micro_usd` remains the pack's fixed credit.
- Each provider adapter receives/returns domain amounts in ISO 4217 minor units and explicitly converts to/from any provider-specific API unit (for example if a provider requires a fixed subunit convention for a zero-decimal currency). The adapter owns and tests that normalization; no generic `*100` assumption is allowed.
- Reject a quote whose presentment amount is not positive.
- `fx_locked_at` is the quote-lock timestamp; `fx_as_of` is the source publication timestamp used for freshness; `fx_source` is the adapter/snapshot identifier. `fx_as_of` must be fresh even though `fx_locked_at` is later.
- **`provider_price` sentinel (owner guardrail, 2026-12-23):** for a Polar-routed, provider-priced currency there is no FX quote; the locked quote records `fx_source="provider_price"` and `fx_rate="1"` as a non-FX sentinel, with `fx_as_of=fx_locked_at` at lock time. It is never displayed or compared as a market rate, never enters `fx_provider_order`, and is excluded from the FX cross-source disagreement check (which compares only real source quotes).

---

## 6. API contract

All tenant routes keep S1/S4a auth, CSRF, error envelope, tenant isolation, capability checks, and audit rules. They exist only when both flags are enabled.

### 6.1 `GET /admin/org/wallet/billing-options`

New read-only route (`WALLET_READ`). Returns the currently enabled currency routes, active packs, ISO minor-unit metadata, and indicative amounts using the current valid rates. Only the intersection defined in §5.1 is returned; unavailable currencies/providers are omitted with an honest reason. Response fields include:

```json
{
  "currency_routes": {"NGN": "paystack", "GHS": "paystack", "USD": "polar", "EUR": "polar"},
  "currencies": [
{"code": "NGN", "minor_units": 2, "provider": "paystack", "fx_rate": "1600.00", "fx_source": "exchange_api", "fx_as_of": "<ISO>", "fx_fresh": true},
{"code": "RWF", "minor_units": 0, "provider": "paystack", "fx_rate": "<canonical-decimal>", "fx_source": "exchange_api", "fx_as_of": "<ISO>", "fx_fresh": true},
    {"code": "USD", "minor_units": 2, "provider": "polar", "fx_rate": "1", "fx_source": "identity", "fx_fresh": true}
  ],
  "packs": [
    {"id": "<slug>", "credit_micro_usd": 10000000, "list_price_micro_usd": 10000000,
     "indicative": {"NGN": 1600000, "USD": 1000, "EUR": 920}}
  ]
}
```

Amounts are ISO 4217 presentment minor units. These amounts are indicative and never grant/credit. If a configured currency's FX is unavailable, that currency is omitted or marked unavailable rather than inventing a rate; USD remains listed through its identity rate. Paystack currencies are listed only when they are in `paystack_currency_allowlist`; Polar currencies only when an active provider price exists.

### 6.2 `POST /admin/org/wallet/checkout-intents`

The accepted S4a arbitrary-amount body is superseded for new checkouts because billing is default-off and no live client exists. New body is exactly a pack id plus any enabled ISO currency code:

```json
{"pack_id": "<active pack id>", "currency": "<enabled ISO 4217 currency>"}
```

`Idempotency-Key` remains required. Server validates the currency against the current entitled catalogue, derives the single primary provider from `currency_routes`, and computes/locks the quote; a client-supplied provider/amount is rejected with 422. Same key + same `{pack_id,currency}` replays the original intent (200/201); same key with different body is 409 `checkout_mismatch`; pending intent for another key remains 409 `checkout_exists`.

Creation order: validate pack/currency -> obtain fresh/current rate -> compute quote -> insert pending intent with locked fields -> invoke provider adapter -> store checkout URL/provider checkout id -> audit. Provider failure marks the new intent failed and returns 503 `checkout_unavailable`; no pending orphan remains.

201 response adds: `provider`, `pack_id`, `amount_micro_usd` (credit), `presentment_currency`, `presentment_minor_units` (the ISO exponent), `presentment_amount_minor`, `fx_rate`, `fx_source`, `fx_as_of`, `fx_locked_at`, `provider_checkout_id`, `checkout_url`, `expires_at`, `status`.

### 6.3 Existing get/verify/intents

- `GET /admin/org/wallet/checkout-intents/{reference}` returns the locked quote/provider fields for the caller's organisation; cross-tenant is identical 404.
- `POST .../{reference}/verify` selects the verifier from the stored provider, passes the stored reference/provider checkout id, and compares returned status plus exact presentment amount/currency. Mismatch marks failed, writes no credit, and returns 409 `checkout_mismatch`. Repeating verify on terminal states remains idempotent.
- `GET /admin/org/wallet/invoices` adds provider and presentment fields; existing USD micro-USD fields remain.
- `GET /admin/org/wallet` and ledger reads remain micro-USD; returns `currency: "USD"` and uses the existing bucket shape.

### 6.4 Provider-neutral adapter contract

Define one domain interface used by routes/store:

```text
initiate(intent, pack, quote) -> ProviderCheckout(provider, checkout_url, provider_checkout_id)
verify(intent) -> VerifyResult(status, amount_minor, currency, provider_order_id)
verify_webhook(raw_body, headers) -> NormalizedEvent(event_id, event_type, reference, provider_order_id, amount_minor, currency)
```

Concrete adapters live under `billing/providers/` (names may be finalized without changing this contract): `paystack` uses its transaction initialize/verify API and HMAC-SHA512 webhook verification, with currency/amount-unit conversion checked per enabled Paystack currency; `polar` creates a one-time checkout for the configured product/price for the selected currency, places the server checkout reference/intent binding in provider metadata/external reference, and verifies webhooks with the provider's official signature mechanism. Existing `httpx` is used through injected clients; no live network in unit tests. Exact event names/signature headers and provider amount-unit rules are verified against provider documentation and pinned in adapter fixtures before enablement.

Polar subscription/renewal events never grant credits in this slice. Only a verified one-time paid event matching a pending intent grants. If a provider reports a refund/dispute event that can be mapped safely, normalize it to the S4a refund/adjustment path; otherwise record the verified event without a ledger row and require a manual audited adjustment.

---

## 7. Data model — additive migration `0017-wp05b-dual-gateway-fx`

No new tables, no projection balance, and no existing column renamed or removed.

| Table | Added nullable columns | Meaning |
|---|---|---|
| `sabiroute_checkout_intents` | `provider String(16)`, `pack_id String(64)`, `provider_checkout_id String(128)`, `presentment_currency String(3)`, `presentment_minor_units SmallInteger`, `presentment_amount_minor BigInteger`, `fx_rate String(64)`, `fx_source String(64)`, `fx_as_of DateTime(timezone=True)`, `fx_locked_at DateTime(timezone=True)` | Immutable locked quote and selected rail for one checkout intent |
| `sabiroute_wallet_ledger` | `provider String(16)`, `presentment_currency String(3)`, `presentment_minor_units SmallInteger`, `presentment_amount_minor BigInteger`, `fx_rate String(64)`, `fx_source String(64)`, `fx_as_of DateTime(timezone=True)`, `fx_locked_at DateTime(timezone=True)` | Provenance copied to grant/refund/chargeback rows; spend rows keep these NULL because inference costs are USD micro-USD |
| `sabiroute_payment_events` | `provider String(16)` | Reporting and provider-aware event handling; existing rows are interpreted as Paystack |

New rows must populate provider and quote fields for checkout/payment events and grant/refund/chargeback ledger rows. Legacy nullable values remain readable for compatibility; no history rewrite. Checkout `currency` remains `"USD"` (normalized ledger unit); `currency_display` becomes the selected ISO presentment currency for new rows. Existing `amount_cents` remains the credit's USD-cent projection for backward-compatible reads; `presentment_amount_minor` in ISO 4217 minor units plus `presentment_minor_units` is authoritative for provider collection and verification.

Payment-event idempotency uses a canonical provider-prefixed event key `paystack:<event-id>` or `polar:<event-id>` in the existing primary key. The handler also checks a legacy unprefixed Paystack id to prevent a replay from double-processing a row written before migration. Ledger grant idempotency is `paystack:<reference>` or `polar:<reference>`; existing unique grant-per-reference remains as a second guard.

Upgrade/downgrade proof: apply `0017` twice on SQLite and PostgreSQL; `check_schema` requires the added columns; reverse SQL drops only the added columns in dialect-safe order; re-upgrade succeeds; append-only triggers still block UPDATE/DELETE on wallet rows after the DDL. Revision row remains in `sabiroute_schema_versions` after reverse per existing pattern.

---

## 8. Provider routing, webhooks, and ledger rules

### 8.1 Routes

- Existing `POST /admin/billing/paystack/webhook` remains signature-only and unchanged in external auth semantics.
- New `POST /admin/billing/polar/webhook` is signature-only, no session, verifies raw body through the Polar adapter, returns 401 `invalid_signature` for missing/invalid signature with no write, and 200 after verified processing/ignore/duplicate.
- Both webhooks are present only with `cloud_account.enabled` + `billing.enabled`; outside the tenant session plane.

### 8.2 Event handling

1. Verify signature before parsing/DB writes; record payload hash, provider, canonical event id, type, and reception.
2. Dedupe by canonical provider event key in the same transaction as processing.
3. Resolve intent from our stored `reference`; never trust payload-supplied organisation/credit/price. Reject/ignore if reference is unknown.
4. For a paid event, require intent status `pending`, provider match, exact `presentment_amount_minor` and `presentment_currency`, and non-expired intent. Only then mark paid and append the fixed-credit `grant` exactly once.
5. Failure event marks pending intent failed. Out-of-order refund/chargeback before grant is recorded/ignored with no ledger row; manual reconciliation may add an audited adjustment once evidence exists.
6. Fee events append a separate negative `adjustment` only when the provider event supplies an explicit evidenced fee amount; never infer or subtract from the grant.
7. Full refund/chargeback supersedes the original grant and reverses its exact credited micro-USD. Partial reversal uses the original intent's locked rate/quote, rounds with `ROUND_HALF_UP`, and is capped at the original credit; never re-fetches FX. Processed mismatches never silently credit; they are recorded for reconciliation and returned ignored/409 where the route permits.

### 8.3 Invariants preserved

- Append-only ledger; balance is read-time sum; no `sabiroute_wallets` table.
- Organisation-row lock serializes reservations and debits on both backends.
- Admission order remains workspace budget -> key budget -> wallet hold -> rate limit -> routing; no wallet bypass.
- Unknown inference cost remains unknown and never becomes zero.
- Cross-tenant intent/reference lookup is indistinguishable from unknown 404.
- No secret, signature, raw card data, or provider credential appears in responses, audit rows, logs, tests, or evidence.

---

## 9. Compass C-WP-06 handoff

Compass owns the customer UI in a separate accepted spec. It consumes only:

- `GET /admin/org/wallet/billing-options` for the multi-currency selector, enabled currency routes, active packs, ISO minor-unit metadata, indicative local amounts, provider names, and freshness/availability states.
- `POST /admin/org/wallet/checkout-intents` with `{pack_id, currency}` and `Idempotency-Key`; it redirects to returned `checkout_url` only.
- Existing get/verify/invoice/wallet/ledger routes for status and history.

UI rules: wallet balance always labels USD credit; tariff shows the selected presentment currency and amount from the server; local amount is visibly indicative until checkout creates the locked intent; disabled currencies explain provider/FX unavailability; no client-side FX arithmetic, fallback rate, provider override, card data, or acceptance of a return URL as proof of payment. A remembered currency is convenience only, not authority.

---

## 10. S4b legal/disclosure revision list

Reuse existing approval-gated legal infrastructure. No page is published by this slice.

- Subprocessors: add Polar as a payment/Merchant-of-Record processor alongside Paystack, subject to owner text approval.
- Terms/Pricing: keep USD list price and fixed packs; explain that checkout presents a locked amount in the selected enabled currency (including Paystack-entitled African currencies and Polar-supported global currencies) and that USD wallet credits remain the accounting unit.
- Refunds/chargebacks: explain provider-dependent handling, manual/audited ledger reversal, and original-quote normalization; no row edits.
- Privacy: payment contact/transaction reference/order id may be processed; no card data stored by SabiRoute.
- Fees: processor fees disclosed separately and never hidden in token price; no margin figure.
- Remove the assumption that Paystack is the only payment processor before any money page is approved.

Any existing copy test that forbids all non-USD currency mentions on Pricing must be amended through the S4b text-approval process, not bypassed.

---

## 11. Tests and release gates

### 11.1 Focused tests

- Provider routing: each configured currency derives exactly one validated primary provider; unknown/unentitled currency or provider rejected; client provider override rejected; global currency defaults to Polar unless explicitly entitled and routed to Paystack; Paystack African/local entitlement boundaries enforced.
- Pack catalogue: inactive/unknown pack rejected; cent alignment/minimum $5 preserved; no arbitrary amount path.
- FX: identity USD; `exchange_api`/Frankfurter/optional OXR adapters; deterministic source-order failover; `fx_as_of` freshness and cache expiry; disagreement over 200 bps fails closed; stale/malformed/non-positive/missing-currency rejected; no averaging/fallback constant; locked intent survives live-rate change; OXR disabled without credential and never required.
- Quote: integer/decimal boundary rounds `ROUND_HALF_UP`; ISO 4217 exponents including 0-decimal RWF/XOF and 2-decimal currencies; provider amount-unit normalization per configured currency; exact stored provenance.
- Checkout: lock fields persisted; idempotent replay; mismatch 409; one pending intent; provider failure marks failed/no pending orphan.
- Verify: provider selected from stored intent; amount/currency mismatch fails with no credit; terminal replay idempotent.
- Polar and Paystack webhooks: missing/tampered signature 401 no write; valid duplicate processed once; cross-provider event-id isolation; wrong amount/currency/provider ignored; out-of-order events safe; unknown event 200 no-op.
- Ledger: grant carries quote/provider; full refund reverses exact credit; partial uses original quote; fee separate; append-only still enforced; balance remains read-time.
- Security/tenancy: cross-tenant 404; no secret/PAN/signature leakage; audit rows only for accepted write events.
- Flag-off: both new/modified routes absent or refused exactly as S4a when either flag is off; routing/completion path byte-identical.

### 11.2 Migration and integration gates

- SQLite and PostgreSQL `0017` upgrade twice, `check_schema`, reverse SQL, re-upgrade.
- PostgreSQL concurrency proof for wallet holds/debits unchanged.
- Existing S4a wallet/checkout/entitlement suites remain green except tests whose public request payload intentionally changes to `{pack_id,currency}`; those are updated with explicit assertions for the new locked quote.
- Existing S3 golden admission-order test remains green.
- Full suite excluding known pin-drift harness test when directed by repo convention; ruff/mypy gates.
- Evidence directory proposed `artifacts/operation-glasshouse-g-wp05b-<date>/`: focused logs, full-suite log, migration SQLite/PostgreSQL logs, reverse SQL log, flag-off proof, no-secret scan, sandbox proof checklists for Polar/Paystack (owner-owned before enablement), rollback note, and explicit unknowns.

### 11.3 Pre-enablement (not unit-test substitutes)

- Paystack sandbox checkout in each launch-enabled Paystack currency + signed webhook + verify.
- Polar sandbox checkout in each launch-enabled Polar currency + signed webhook + verify.
- Open-source snapshot live check for every launch currency, Frankfurter coverage check where enabled, and optional OXR quota/terms check if configured; include outage, failover, disagreement, stale and missing-currency evidence.
- Owner-approved S4b text records present.
- Both billing/cloud flags explicitly enabled by owner instruction.

### 11.4 Owner gate

- [x] Owner accepts this spec in `docs/planning/APPROVALS.md` and assigns the phase under AR-OD-A9 — **Accepted 2026-12-23, owner: Phase 87** (`APPROVALS.md` — "Operation Glasshouse G-WP-05B").
- [ ] Pre-enablement gate (§11.3) — OPEN: sandbox proofs, live FX checks, PostgreSQL 0017 proof, owner-approved S4b text records, and explicit owner flag enablement remain outstanding before either flag may be enabled.

---

## 12. Rollback

No data projection or destructive change. Revert the code and drop only the `0017` added columns with documented reverse SQL; revision row remains in `sabiroute_schema_versions` per repo pattern. Because flags remain false, rollback does not affect routing, budgets, or existing wallet tables. Any sandbox/test intents are disposable; no production money migration is performed by this slice.

---

## 13. Explicit non-goals and deferred work

| Item | Disposition |
|---|---|
| Redis hot balance, Lua holds, usage streams, hold reaper, dual-write | Rejected for this slice; DB reservations are authoritative. Revisit only with measured performance evidence and a separate accepted spec. |
| Cloudflare Worker/edge API-key cache | Deferred; no current bottleneck proof. |
| Auto-top-up, low-balance alerts, reusable card tokens | Separate later product slices; not required for dual-gateway checkout. |
| Subscriptions, plans, monthly credits | S9/plans remain conditional/deferred under CR-OD-W1; not part of top-up credits. |
| Currencies lacking provider entitlement, ISO metadata, or an open-source snapshot quote | Disabled until the missing dependency is supplied; adding a currency is configuration, not a code rewrite. |
| Developer dashboard/SDK/landing page | Separate product work; Compass C-WP-06 consumes backend contract only. |
| Margin/spread modeling, token markup | Rejected by D02. |
| Expiring credits | Rejected by D02. |
| Profile-level provider preference table | Deferred; explicit per-checkout currency is sufficient for v1. |

