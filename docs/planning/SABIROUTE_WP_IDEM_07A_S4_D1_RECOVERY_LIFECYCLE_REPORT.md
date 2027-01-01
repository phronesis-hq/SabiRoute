# WP-IDEM-07A-S4-D1 — Recovery Lifecycle Report

## 1. Executive verdict

**PARTIAL**

S4-D1 establishes a complete read-only durable recovery contract and a safe expired-lease recovery transition for `EXECUTION_AUTHORIZED`. It does not implement owner reconciliation or immutable external evidence storage.

Implemented:

- `RecoveryDecision` read-only contract.
- `queue_recovery_decision()` exact queue/tenant/key/fingerprint classification.
- `recover_execution_authorized()` after expired lease.
- Complete state matrix coverage for current represented states.
- Process-exit test after `EXECUTION_AUTHORIZED`.
- Exact queue/fingerprint/key binding remains enforced.

Verified:

- Disposable PostgreSQL 17.10.
- 15 PG/recovery tests passed.
- 168 broader replay/idempotency tests passed.
- Full with PG: 5571 passed, 11 skipped, 2 warnings.
- Full without PG: 5556 passed, 26 skipped, 2 warnings.
- Ruff, mypy, lock check and diff check passed.

Not implemented:

- Owner reconciliation workflow.
- Immutable external evidence storage/key custody.
- Real provider response-loss evidence.
- Complete completed/confirmed/cancelled/expired transition lifecycle in PostgreSQL.

No exactly-once provider execution or production activation is claimed.

## 2. State contract

| PG state | Restart observation | Claimable | Invocation permitted | Automatic replay | Owner reconciliation | Terminal | Recovery action |
|---|---|---|---|---|---|---|---|
| RESERVED | Exact queue authority row | Yes | Only after new claim/final authorization | No | No | No | claim |
| EXECUTION_AUTHORIZED | Normal chat authorization but invocation not marked started | No | No | No | No | No | wait while lease active; recover to RESERVED after expiry |
| INVOCATION_MAY_HAVE_STARTED | Provider invocation may have begun | No | No | No | Yes | No | reconcile |
| PROVIDER_ACCEPTED | Provider acceptance known by a future transition | No | No | No | Yes | No | reconcile |
| UNKNOWN | Outcome unknown | No | No | No | Yes | No | reconcile |
| RECONCILIATION_REQUIRED | Explicit reconciliation required | No | No | No | Yes | No | reconcile |
| COMPLETED | Durable response completed | No | No | No | No | Yes | terminal_completed |
| CONFIRMED_FAILURE | Confirmed provider failure | No | No | No | No | Yes | terminal_confirmed_failure |
| CANCELLED | Explicit cancellation | No | No | No | No | Yes | terminal_cancelled |
| EXPIRED | Not represented by current PG transitions | No | No | No | No | Yes if represented | terminal_expired |
| IN_PROGRESS | Legacy/unrepresented in-progress state | No | No | No | Lease-expiry dependent | No | wait if lease active; reconcile after expiry |

`EXPIRED` is not a current PostgreSQL operation-state transition. Direct SQL synthetic state tests prove classifier behavior only; they do not prove a real transition.

## 3. Implemented changes

### RecoveryDecision

`RecoveryDecision` is a frozen read-only contract with:

- status
- action
- claimable
- invocation_allowed
- automatic_replay_allowed
- owner_reconciliation_required
- terminal
- exact row

### queue_recovery_decision()

Exact queue/tenant/workspace/key-lineage/key/fingerprint validation is performed before decision.

Authority unavailable, missing or conflicting returns `fail_closed`.

### recover_execution_authorized()

Safely recovers `EXECUTION_AUTHORIZED` only after lease expiry:

- exact queue/tenant/fingerprint validation;
- state must be `EXECUTION_AUTHORIZED`;
- lease expiry must be <= now;
- guarded UPDATE to `RESERVED`;
- new owner, lease, expiry and fencing generation;
- stale worker cannot regain authority.

Active lease returns `lease_active` and performs no mutation.

## 4. Test evidence

Disposable PostgreSQL 17.10:

- 15 PG/recovery tests passed.
- `RESERVED` -> claimable.
- `EXECUTION_AUTHORIZED` -> wait while lease active.
- Expired `EXECUTION_AUTHORIZED` -> recovered RESERVED with generation increment.
- `INVOCATION_MAY_HAVE_STARTED` -> reconciliation_required.
- `UNKNOWN` -> reconciliation_required.
- `RECONCILIATION_REQUIRED` -> reconciliation_required.
- `PROVIDER_ACCEPTED` -> reconciliation_required.
- `COMPLETED` -> terminal_completed.
- `CONFIRMED_FAILURE` -> terminal_confirmed_failure.
- `CANCELLED` -> terminal_cancelled.
- `EXPIRED` synthetic -> terminal_expired.
- `IN_PROGRESS` -> wait while lease active.
- Process exit after `EXECUTION_AUTHORIZED` -> recovery after expiry.

The direct synthetic state tests prove classifier behavior, not real transitions.

## 5. S4-D2 — Provider response-loss evidence

Actual boundary:

- `_replay_entry()` provider call.
- `ProviderOutcomeUnknown` for timeout/status-less/5xx/generic exception.
- `complete()` persistence.

S4-D2 should use controlled mock provider fault injection for:

- accepted then response dropped;
- timeout before invocation;
- timeout after invocation;
- connection reset;
- process termination after acceptance;
- response returned but PG persistence failed.

Mocks can prove invocation count and local state. They cannot prove real provider acceptance or real external exactly-once behavior.

## 6. S4-D3 — Immutable evidence storage

Existing facilities inspected:

- PostgreSQL `reconciliation_metadata` JSON exists on idempotency operations.
- `context_intelligence/recovery/store.py` and audit facilities are unrelated recovery-object storage.
- No queue-specific immutable evidence table or key-custody policy exists.

S4-D3 requires owner decisions for:

- evidence schema and exact queue ID binding;
- encryption at rest/in transit;
- key generation/custody/rotation/recovery;
- access control/audit;
- backup/restore;
- retention/disposal;
- tamper detection and deletion protection.

No storage system was invented in S4-D1.

## 7. S4-D4 — Owner reconciliation

Proposed workflow:

1. Exact queue ID and PG operation lookup.
2. Evidence snapshot and provider outcome determination.
3. Owner authorization record.
4. Reconciliation decision:
   - confirmed no-effect -> safe retry permission;
   - confirmed provider success -> completed/replay-safe;
   - unknown -> remain reconciliation-required;
   - discard -> explicit per-queue owner authorization.
5. Audit every decision and actor/timestamp.

No reconciliation implementation was added.

## 8. Validation

- S4-D1 PG/recovery suite: 15 passed.
- Broader replay/idempotency: 168 passed.
- Full with PG: 5571 passed, 11 skipped, 2 warnings.
- Full without PG: 5556 passed, 26 skipped, 2 warnings.
- Ruff: passed.
- mypy: passed.
- `uv lock --check`: passed.
- `git diff --check`: passed.

## 9. Remaining risks

- Real provider response-loss remains unproved.
- Complete real transition matrix for completed/confirmed/cancelled/expired remains incomplete.
- Owner reconciliation and immutable evidence storage require owner decisions.
- No exactly-once external provider guarantee.

## 10. Next batch

S4-D2 should implement controlled mock provider response-loss fault injection and a real provider-outcome evidence boundary. S4-D3 requires an owner decision before storage implementation. S4-D4 should follow D3 so reconciliation evidence has immutable storage.
