# WP-IDEM-07A-S4R-B — PostgreSQL Replay Authority Report

## 1. Verdict

**BLOCKED — PostgreSQL replay authority implementation exists, but live disposable-PostgreSQL and multiprocess fencing evidence was not established.**

S4R-B does not activate production idempotency or claim exactly-once provider execution.

## 2. What was implemented

- Added PostgreSQL queue-ID binding columns and revision `0019-wp-idem-07a-s4rb`.
- Added `bind_queue_authority()`, `claim_queue_authority()` and `authorize_queue_invocation()` to `PostgresIdempotencyStore`.
- Ordinary queue admission now requires durable PostgreSQL authority before SQLite insertion.
- SQLite ordinary queue rows persist exact authority operation, owner, lease, generation and tenant/fingerprint fields.
- `_replay_entry()` rereads the exact SQLite row, verifies body hash and canonical fingerprint, claims PG authority and performs a final PG fenced invocation authorization.
- Arbitrary queue executors are rejected unless marked by the authorized replay boundary.
- Unknown provider outcomes remain `REPLAYING` and mark PG state `UNKNOWN`; they do not return to PENDING.
- Resume uses exact scope/origin guarded UPDATE.
- Purge preserves ordinary/admin EXPIRED evidence rather than deleting it.

## 3. Admission and replay contract

Admission sequence:

1. Eligibility is checked.
2. The exact queue ID is generated.
3. PostgreSQL creates or verifies a reservation bound uniquely to that queue ID.
4. The canonical stored-body fingerprint and identity fields are validated.
5. SQLite ordinary queue insertion occurs only after PG binding.
6. SQLite insertion failure releases/cancels the PG reservation.

No SQLite-and-PG distributed transaction is claimed. The PG bind precedes SQLite insertion, so partial failure leaves no executable SQLite row if insertion fails.

Replay sequence:

1. Eligibility is checked.
2. The exact persisted SQLite row is reread.
3. Body hash and canonical fingerprint are verified.
4. PG resolves exact queue ID and validates tenant, lineage, key ID, operation class and fingerprint.
5. PG creates a replay claim with a new lease and fencing generation.
6. `_replay_entry()` performs one atomic PG update from `RESERVED` to `INVOCATION_MAY_HAVE_STARTED` using exact queue ID, tenant, fingerprint, owner, lease and generation.
7. Only after that update is the LiteLLM provider call made.
8. Success completes the existing PG operation; any engine exception marks it UNKNOWN rather than retrying to PENDING.

## 4. Execution-path map

```text
Ordinary exhaustion/admission
  -> eligibility
  -> PG bind_queue_authority(queue_id, tenant, lineage, key, fingerprint)
  -> SQLite ordinary queue insertion
  -> PENDING
  -> drain/scheduler/CLI/JobFacade
  -> central eligibility
  -> PENDING -> REPLAYING claim
  -> exact SQLite reread
  -> PG claim_queue_authority(queue_id, exact identity/fingerprint)
  -> PG authorize_queue_invocation(exact owner/lease/generation)
  -> INVOCATION_MAY_HAVE_STARTED
  -> final _replay_entry provider boundary
  -> provider success: PG complete
  -> provider ambiguity/error: PG UNKNOWN; SQLite REPLAYING
```

Admin jobs do not use ordinary durable replay authority and remain separate. Arbitrary executor callbacks are not accepted for ordinary/admin queue replay.

## 5. Source evidence

- PG contract: [idempotency.py](/Users/airm2/My%20ML%20Hub/SabiRoute/src/sabiroute/idempotency.py:464), [idempotency.py](/Users/airm2/My%20ML%20Hub/SabiRoute/src/sabiroute/idempotency.py:563), [idempotency.py](/Users/airm2/My%20ML%20Hub/SabiRoute/src/sabiroute/idempotency.py:639)
- PG 0019 migration: [security/store.py](/Users/airm2/My%20ML%20Hub/SabiRoute/src/sabiroute/security/store.py:390), [security/store.py](/Users/airm2/My%20ML%20Hub/SabiRoute/src/sabiroute/security/store.py:1073)
- SQLite authority fields/admission: [store.py](/Users/airm2/My%20ML%20Hub/SabiRoute/src/sabiroute/queue/store.py:69), [store.py](/Users/airm2/My%20ML%20Hub/SabiRoute/src/sabiroute/queue/store.py:415)
- Admission protocol: [enqueue.py](/Users/airm2/My%20ML%20Hub/SabiRoute/src/sabiroute/queue/enqueue.py:67)
- Final replay/provider boundary: [commands.py](/Users/airm2/My%20ML%20Hub/SabiRoute/src/sabiroute/commands.py:506)
- Scheduler/executor enforcement: [scheduler.py](/Users/airm2/My%20ML%20Hub/SabiRoute/src/sabiroute/queue/scheduler.py:90), [store.py](/Users/airm2/My%20ML%20Hub/SabiRoute/src/sabiroute/queue/store.py:673)
- Resume and purge: [store.py](/Users/airm2/My%20ML%20Hub/SabiRoute/src/sabiroute/queue/store.py:484), [store.py](/Users/airm2/My%20ML%20Hub/SabiRoute/src/sabiroute/queue/store.py:622)

## 6. Adversarial acceptance matrix

| ID | Attack/failure | Result | Evidence |
|---|---|---|---|
| A01 | Forged SQLite origin | Rejected by missing PG authority | Unit source/replay tests |
| A02 | Ordinary scope changed in SQLite | Rejected without matching PG queue/fingerprint | Unit + PG method tests |
| A03 | Queue ID substitution | Rejected exact PG lookup | Disposable-PG test added, PG skipped |
| A04 | Cross-tenant reservation substitution | Rejected exact tenant predicates | Disposable-PG test added, PG skipped |
| A05 | Key-lineage substitution | Rejected exact lineage predicates | PG claim/final predicate source |
| A06 | Operation class/version substitution | Rejected exact class/protocol predicates | PG claim/final predicate source |
| A07 | Fingerprint substitution | Rejected canonical fingerprint mismatch | Unit + PG test added |
| A08 | Duplicate reservation-to-queue binding | Rejected; queue ID unique and logical operation already bound is refused | PG test added, PG skipped |
| A09 | Competing workers claim same queue | PG claim update is fenced; exact live concurrency unproved | Existing PG lease tests + new PG test |
| A10 | Stale worker after fencing transfer | Exact owner/lease/generation update rejects stale | PG test added, PG skipped |
| A11 | Queue row mutated after claim | Exact reread plus body hash and PG fingerprint check reject | Unit source/test coverage |
| A12 | PostgreSQL unavailable | `_replay_entry`/admission fail closed | Unit and HTTP fail-close tests |
| A13 | Missing/incompatible authority schema | `ready()` requires 0019 queue columns and activation revision | Schema/unit tests |
| A14 | Provider timeout | Mark UNKNOWN and preserve REPLAYING | Synthetic quarantine test |
| A15 | Provider response lost | Mark UNKNOWN; no automatic replay | Synthetic quarantine behavior |
| A16 | Restart with unresolved operation | State remains REPLAYING/UNKNOWN; no PENDING recovery | Source plus synthetic state tests |
| A17 | Arbitrary scheduler executor | Refused by authorized replay marker | Synthetic scheduler test |
| A18 | Direct drain/CLI bypass | Final replay boundary and executor marker required | Source plus CLI/unit tests |
| A19 | Resume racing drain | Resume uses guarded exact scope/origin update | Unit resume test |
| A20 | Purge unresolved evidence deletion | Ordinary/admin EXPIRED evidence preserved | Synthetic purge test |
| A21 | Historical NULL/malformed row | Remains quarantined/non-executable | Synthetic queue tests |
| A22 | Admin job ordinary authority | Separate admin scope and no ordinary PG claim | Admin replay tests |
| A23 | Lease expiry with unknown outcome | Unknown state cannot be reclaimed as PENDING | Source and synthetic test |
| A24 | Reconciliation missing exact queue/evidence | No reconciliation path added; unresolved remains blocked | Out of scope, no outcome invented |

## 7. S4R-B finding dispositions

- S4R-B-01: **PARTIAL** — exact PG binding exists; direct SQLite and real PG trust remain unproved.
- S4R-B-02: **PARTIAL/CLOSED AT BOUNDARY** — replay authority is source-implemented and unavailable PG fails closed; live PG not exercised.
- S4R-B-03: **PARTIAL** — exact reread/fencing is implemented; two-process SQLite+PG mutation evidence is absent.
- S4R-B-04: **IMPLEMENTED LOCALLY** — unknown outcomes remain quarantined; reconciliation remains blocked.
- S4R-B-05: **IMPLEMENTED LOCALLY** — scheduler/direct executors cannot bypass the marker boundary.
- S4R-B-06: **IMPLEMENTED LOCALLY** — atomic resume guard.
- S4R-B-07: **PARTIAL** — purge preserves evidence, but immutable external snapshot/storage is not implemented.
- S4R-B-08: **PARTIAL** — synthetic unit evidence and schema tests pass; PG/concurrency/provider integration is skipped.
- S4R-B-09: **COMPLETE** — historical/current suite totals are reconciled in this report.

## 8. Validation

- Focused replay suite: **113 passed**.
- Broader replay/idempotency suite: **164 passed**.
- Full permitted suite: **5552 passed, 15 skipped, 2 warnings**.
- Disposable PG tests: collected as part of `tests/test_wp_idem_06_postgres.py`; **4 PG tests skipped** because `SABIROUTE_TEST_PG_URL` was unset or not loopback.
- Ruff: passed.
- Mypy: passed.
- `uv lock --check`: passed.
- `git diff --check`: passed.

The 15 full-suite skips include 11 Redis/contract skips and 4 PostgreSQL/PG-environment skips. Warnings remain the `sabiroute.migrate` runpy warning and Starlette cookie deprecation.

## 9. Remaining blockers

- No disposable PostgreSQL URL was configured, so real PG replay claims, concurrent claims and stale fencing were not runtime-proved.
- No two-process SQLite/PG mutation test was run.
- No real provider or provider response-loss test was run.
- No immutable external evidence snapshot table/policy was implemented.
- No real historical queue database was read or mutated.
- No production activation or migration was performed.

## 10. Final limits

S4R-B provides a fail-closed source implementation and synthetic verification. It does not prove distributed exactly-once provider execution, production replay safety, real PG concurrency or real provider reconciliation.
