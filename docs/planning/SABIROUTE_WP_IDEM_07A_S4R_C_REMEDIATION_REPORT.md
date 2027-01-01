# WP-IDEM-07A-S4R-C — Bounded Remediation Report

## 1. Verdict

**PARTIAL**

The bounded remediation closed the tested automatic-retry and completion-persistence paths. It did not implement owner reconciliation or immutable external evidence storage.

## 2. Source-level assessment

Finding 1 — restart/recovery state matrix:

- `claim_queue_authority()` only permits state `RESERVED`.
- `INVOCATION_MAY_HAVE_STARTED`, `PROVIDER_ACCEPTED`, `UNKNOWN`, `RECONCILIATION_REQUIRED` and completed/cancelled states are not reclaimable.
- Queue drain reports stranded `REPLAYING` but `recovered=[]`.
- No complete state matrix or owner reconciliation workflow exists.

Finding 2 — provider response loss:

- Ambiguous `EngineError` and generic exceptions now raise `ProviderOutcomeUnknown`.
- `drain_one()` preserves `REPLAYING` for `ProviderOutcomeUnknown`.
- Real provider response-loss remains unproved.

Finding 3 — PG outage during outcome persistence:

- `_replay_entry()` previously swallowed `complete()` exceptions as false.
- That allowed `drain_one()` to return PENDING below attempt limit.
- `_replay_entry()` now rethrows `ProviderOutcomeUnknown` on complete exception.
- Actual PG stop probe observed `OperationalError`; restart returned `INVOCATION_MAY_HAVE_STARTED`.

Finding 4 — queue restart/evidence:

- Queue `drain()` always reports `recovered=[]`.
- SQLite preserves stranded `REPLAYING`.
- No external immutable evidence table or key-custody policy exists.
- External evidence storage requires an owner decision; this run stopped at that boundary.

## 3. Implemented remediation

### Read-only recovery classifier

Added `PostgresIdempotencyStore.queue_recovery_status()`:

- Exact queue ID and tenant/key/fingerprint validation.
- `RESERVED` -> `claimable`.
- `INVOCATION_MAY_HAVE_STARTED` / `PROVIDER_ACCEPTED` / `UNKNOWN` / `RECONCILIATION_REQUIRED` -> `reconciliation_required`.
- `COMPLETED` -> `completed`.
- `CONFIRMED_FAILURE` -> `confirmed_failure`.
- `CANCELLED` -> `cancelled`.
- `EXECUTION_AUTHORIZED` / `IN_PROGRESS` -> `in_progress`.
- No mutation.

Test matrix covers:

- RESERVED claimable.
- INVOCATION_MAY_HAVE_STARTED reconciliation required.
- UNKNOWN reconciliation required.
- RECONCILIATION_REQUIRED reconciliation required.

### Completion exception quarantine

`_replay_entry()` now:

- Rethrows `ProviderOutcomeUnknown` when `complete()` returns false.
- Converts complete exception to `ProviderOutcomeUnknown`.
- No ordinary false result is returned for PG completion failure.

### Outcome state

`ProviderOutcomeUnknown` is a subclass of `EngineError`. `drain_one()` recognizes it and preserves `REPLAYING`.

## 4. Regression evidence

- Recovery matrix: 12 disposable PG tests passed.
- Completion exception test: ProviderOutcomeUnknown raised.
- Scope/provenance mutation test: provider calls zero.
- Idempotency key substitution: authority_conflict.
- Process exit after authorization: restart claim in_progress.
- Process exit after provider mock invocation: restart claim in_progress.
- Actual PG outage: complete OperationalError; restart in_progress.

## 5. Validation

- Focused replay: 129 passed.
- Broader replay/idempotency: 167 passed.
- Disposable PG: 12 passed.
- Full with PG: 5568 passed, 11 skipped, 2 warnings.
- Full without PG: 5556 passed, 23 skipped, 2 warnings.
- Ruff: passed.
- mypy: passed.
- `uv lock --check`: passed.
- `git diff --check`: passed.

## 6. Remaining blockers

- Complete completed/confirmed/cancelled/expired state matrix.
- Owner reconciliation record tied to exact queue ID.
- Immutable external evidence storage/key custody.
- Real provider response-loss/accepted-before-response evidence.
- Complete restart/recovery workflow.

External evidence storage requires owner decision and security/key-custody design. It was not invented.

## 7. Final limits

No exactly-once external provider execution is claimed. No production activation or migration occurred.
