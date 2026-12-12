# P-8: Credits, reseller margins, A2A payments

- **Status:** Accepted (2026-12-11, owner) — see `docs/planning/APPROVALS.md`
- **Date:** 2026-12-11
- **Phase:** 56 (parking lot P-8; catalog score 28)
- **Depends on:** phase 10 (budgets), phase 24 (cost provenance), phase 20 (production architecture)
- **Why:** a reseller or credit model needs a ledger and margins. Payment processing needs contracts, tax and fraud review, which is why this is parked last.
- **Non-goals:** no payment processing until the contracts/tax/fraud review is recorded; no margin that changes routing; no credit that bypasses budgets.

## 1. Ledger

- Append-only credit ledger per tenant: grant, spend, refund, adjustment.
- Corrections supersede, never overwrite.
- Balance is computed at read time, never stored.

## 2. Margins

- A per-tenant margin over the cost provenance from phase 24.
- Margin is a billing input, never a routing input.

## 3. A2A payments

- A hook interface only; no processor integration in this phase.
- The hook is off by default and refuses without a recorded review.

## 4. Acceptance

- Ledger is append-only and balances compute at read time.
- Margin is applied to billing, not routing.
- No payment processor is called; the hook refuses without a review record.
- A test proves the hook is off by default.

## 5. Owner decisions

- [ ] D-P8-A: ledger only; no payment processing.
- [ ] D-P8-B: margin is billing-only, never routing.
- [ ] D-P8-C: A2A hook off until a recorded contracts/tax/fraud review.

## 6. Build slices

1. Append-only credit ledger.
2. Margin over cost provenance.
3. A2A hook interface, off by default.
