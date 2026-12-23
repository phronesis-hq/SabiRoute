# Operation Glasshouse WP-05/S4a — COMPLETED ledger (Phase 84)

Status: **DONE**.
Date: 2026-12-23. Branch `feat/operation-compass-c0-source-typing` @ `e3c0730` + uncommitted working tree. No commit/branch/merge/rebase/push.
Spec: `docs/planning/S4A_WALLET_LEDGER_SCOPE_SPEC.md` (Accepted 2026-12-22, owner — Phase 84). APPROVALS entry appended (verbatim) at end of `docs/planning/APPROVALS.md`; spec Status set Accepted; §10 owner gate ticked.

## Built
- `billing/ledger_store.py` (new) — `WalletLedgerStore`: read-time balance (Σ signed ledger rows, no stored balance, P-S4A-04), append-only ledger with unique `idempotency_key` replay, `reserve_wallet` (organisation-row lock, holds), `release_wallet_hold`, `settle_wallet_spend` (unknown cost → no spend row, never zero), checkout intents (`insert_intent`, `get_intent`, `pending_intent`, `credit_intent`, `list_invoices`), `apply_payment_event` (dedup by `provider_event_id`, charge.success/failed, refund/chargeback superseding rows, processor fee, out-of-order ignored), `to_micro_usd` ROUND_HALF_UP.
- `billing/wallets.py` — `debit_at_cost`: negative check before conversion, explicit `ROUND_HALF_UP`, float/bool/non-finite refused (P-S4A-06, E-2).
- `billing/checkout.py` — `PaystackVerifier`, frozen `VerifyResult` seam (P-S4A-14).
- `api/tenant_wallet.py` (new) — 8 routes (7 tenant-session: GET wallet/ledger/invoices, POST checkout-intents, GET intent, POST verify, POST adjustments; 1 signature-only webhook `POST /admin/billing/paystack/webhook`), mounted in `main.py` only when `cloud_account.enabled` AND `BillingSettings.enabled`; `WALLET_READ`/`WALLET_MANAGE`; S1 error envelope; audit rows `wallet.checkout_intent_created` / `wallet.adjustment_recorded` / `wallet.verify_attempted`.
- `api/completions.py` — consolidated order gains `"wallet"` after key budget and before rate limit/routing when `billing.enabled` + key has `organisation_id`; 402 `wallet_insufficient_funds` body; hold released on routing/rate-limit refusal and cancellation; settlement writes `spend` (`usage:<request_id>`) from actual cost provenance (unknown → no row); flag-off / legacy path unchanged.
- `security/workspace_budgets.py` — `admission_order(..., wallet_enabled=False)` adds `"wallet"` between `key_budget` and `rate_limit` only when enabled.
- `security/store.py` — tables `sabiroute_wallet_ledger` (partial unique grant reference, append-only triggers SQLite+PG), `sabiroute_wallet_reservations`, `sabiroute_checkout_intents` (unique org+idem, one pending partial unique), `sabiroute_payment_events`; revisions `0015-wp05-wallet-ledger`, `0016-wp05-checkout-payments`; `REVERSE_SQL_0015/0016`; CORE_TABLES / `_schema_tables` / check_schema / `_REQUIRED_COLUMNS`; `_ensure_wallet_ledger_append_only`.
- `security/keys.py` / `security/auth.py` — `ApiKeyIdentity.organisation_id` populated from the key record.
- `security/tenant_authorize.py` — `WALLET_READ` (org_owner, org_admin, org_viewer), `WALLET_MANAGE` (org_owner only).
- `security/tenancy_store.py` — three `wallet.*` audit actions. `config/models.py` — optional `paystack_secret_key`/`paystack_public_key` on `BillingSettings` (both None by default; webhook falls back to env `SABIROUTE_PAYSTACK_SECRET_KEY`). `gateway.py` — additive `wallet_store`, `paystack_initiator`, `paystack_verifier` fields/kwargs (default None).
- Tests: `tests/test_s4a_wallet_ledger.py` (11), `tests/test_s4a_checkout.py` (12), `tests/test_s4a_entitlement_wiring.py` (10); `tests/test_s3_golden_evaluation_order.py` extended with 2 wallet rows (6 tests total: 4 flag-off + 2 wallet); migration tails + schema fixtures updated for 0015/0016.

## Gates
- S4a + golden: `test_s4a_wallet_ledger` 11, `test_s4a_checkout` 12, `test_s4a_entitlement_wiring` 10, `test_s3_golden_evaluation_order` 6 — all passed.
- Focused suites (S4a, S3, S2, S1, S0, budgets/settlement/quota/rate-limit, p59/p8 billing family, migrations/schema/usage): **336 passed** (`focused.log`).
- Full pytest excluding `tests/test_harness_conformance_r2b.py`: **5346 passed, 11 skipped, 0 failed** (`full.log`).
- `ruff check src tests`: clean (`ruff.log`). `mypy src`: clean (`mypy.log`).
- PostgreSQL proof (`postgres_0015_0016_migration_and_race.log`): `0015`/`0016` upgrade ×2, `check_schema`, `REVERSE_SQL_0016` then `0015` drop all four tables, re-upgrade + `check_schema`, each revision recorded once; append-only trigger refuses UPDATE and DELETE; concurrent wallet holds admitted=1 refused=1. Throwaway cluster stopped (`pg_ctl: no server running`).
- PG opt-in suites with `SABIROUTE_TEST_PG_URL`: **233 passed** (`postgres_opt_in_pytest.log`).

## Deviations / notes
- Webhook secret: read from `BillingSettings.paystack_secret_key` (new optional field, default None, R-04 name mapping) and falls back to env `SABIROUTE_PAYSTACK_SECRET_KEY`; both flags default false still.
- `ApiKeyIdentity.organisation_id` added (additive) — required to know the wallet owner on the request path.
- Refund rows share the checkout `reference` with the grant; the partial unique index on `reference` covers `kind = 'grant'` only (a refund is a separate entry keyed `refund:<case_id>`).
- Out-of-order refunds are recorded and ignored (never auto-applied later) as specced; deferred spend reconciliation when cost is unknown is a store capability (`settle_wallet_spend` idempotent on `usage:<request_id>`), not yet called by a background worker.
- No sandbox Paystack HTTP run (injected initiate/verify callables only, per spec); RLS not added pending P-01; invoices derived from paid intents (no table).
- Lost/undocumented: no commit/push; Compass/Lantern and S1–S3 ledgers untouched.
