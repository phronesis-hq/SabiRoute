# G-WP-05B pre-enablement evidence pack (2026-12-23)

New index file; no prior file superseded; linked from `../LEDGER.md` and `docs/planning/APPROVALS.md` (owner direction 2026-12-23). Verification and preparation only — no flag activation, no checkout launch, no legal-page publication.

| File | What it is | Status |
|---|---|---|
| `paystack-currency-research.md` | Documented Paystack currency evidence + required merchant-account evidence per currency | NGN launch-approved; all others research only, disabled |
| `polar-sandbox-verification.md` | Required Polar sandbox proofs + credential availability | **BLOCKED — no sandbox credentials** |
| `billing.config.template.yaml` | Dormant env-controlled config template for the single approved $5 plan | Not active; placeholders only |
| `s4b-owner-review-drafts.md` | Owner-review drafts for Terms, Refunds, Privacy, Subprocessors, Pricing, receipt wording + owner-input register | Drafts only; pages remain 404/unlinked |

## Unresolved owner gates (§11.4 stays OPEN and unused)

1. Paystack per-merchant currency entitlements, including whether RWF is actually entitled (NGN is the sole launch-approved currency).
2. Polar sandbox proof for zero-decimal amounts and partial-refund event mapping (partial refunds stay blocked from automatic processing; audited manual adjustment only).
3. Production pack/product/currency-route configuration and credentials (only the approved $5 plan; no hard-coded production IDs; no implicit provider fallback).
4. Dated S4b legal/pricing/receipt text approval and remaining owner-input values, with all five pages remaining 404/unlinked.

**Update 2026-12-23 (Polar credential check):** `polar-sandbox-credential-check.md` — `SABIROUTE_POLAR_ACCESS_TOKEN` now loads via the repo env loader; it is a sandbox token (sandbox API 200) with `checkouts:read`, `checkouts:write`, `refunds:write`; sandbox host `https://sandbox-api.polar.sh`. Still absent: `SABIROUTE_POLAR_WEBHOOK_SECRET`, sandbox product IDs for the $5 plan (two-decimal and zero-decimal), and `polar_api_base_url` sandbox override. Eight-case proof NOT RUN; §11.4 OPEN; flags default-off.

**Update 2026-12-23 (Polar proof attempt — BLOCKED):** `polar-sandbox-proof-run-blocked.md` — `SABIROUTE_POLAR_WEBHOOK_SECRET` is not loaded (unset after repo env loader; no POLAR/WEBHOOK env name besides the access token); sandbox org has zero products and the supplied ID list was the literal placeholder `[PASTE IDS]`. Eight-case proof NOT RUN; §11.4 OPEN; flags default-off.

**Update 2026-12-23 (Polar callback staging):** `polar-sandbox-callback-staging.md` — local harness on `127.0.0.1:8765` (ephemeral `/tmp` config, sandbox base URL, empty state) with localhost.run tunnel; public callback URL `https://52b3caf2630fd0.app.lhr.life/admin/billing/polar/webhook` reaches the route (401 `invalid_signature`, secret unset). Tunnel domain is temporary/rotates. Eight-case proof NOT RUN; §11.4 OPEN; repo flags default-off.

**Update 2026-12-23 (Polar callback staging):** `polar-sandbox-callback-staging.md` — local harness on `127.0.0.1:8765` (ephemeral `/tmp` config, sandbox base URL, empty state) with localhost.run tunnel; public callback URL `https://52b3caf2630fd0.app.lhr.life/admin/billing/polar/webhook` reaches the route (401 `invalid_signature`, secret unset). Tunnel domain is temporary/rotates. Eight-case proof NOT RUN; §11.4 OPEN; repo flags default-off.

**Update 2026-12-23 (callback proof-capable rebuild):** `polar-sandbox-callback-staging.md` updated — harness now runs on a disposable PostgreSQL cluster (`127.0.0.1:55432`, db `gw05b`) with migration `0017-wp05b-dual-gateway-fx` applied and a DB-backed `WalletLedgerStore`, sandbox base URL in ephemeral `/tmp` config only; new tunnel URL `https://45b6edde004778.app.lhr.life/admin/billing/polar/webhook` returns 401 `invalid_signature` (secret unset). Proof NOT RUN; awaits `SABIROUTE_POLAR_WEBHOOK_SECRET` and sandbox product IDs. §11.4 OPEN; repo flags default-off.
