# WP-IDEM-07A-S4 — Batch 0 Replay Prevention Report

## 1. Outcome

**COMPLETE, subject to remaining PostgreSQL and provider-outcome evidence.**

Batch 0 establishes fail-closed replay admission for the SQLite queue. It does not implement historical inventory, snapshots, quarantine records, reconciliation, disposal or PostgreSQL activation.

## 2. Complete SQLite execution graph

### 2.1 Admission

- `QueueStore.enqueue()` writes `execution_scope` and the new `admission_origin` field.
- `maybe_queue()` explicitly submits `ordinary_completion_v1`.
- `JobFacade.submit()` submits `admin_job_v1` for `admin_unkeyed` and `ordinary_completion_v1` for ordinary.
- `/admin/jobs` continues to reject key-bearing metadata and creates `admin_unkeyed` jobs.
- A low-level enqueue without an origin receives the server-derived origin matching its explicit scope. Existing rows do not gain an origin because the additive migration leaves `admission_origin` NULL.

### 2.2 Replay and execution paths

| Path | Enforcement |
|---|---|
| Direct `_replay_entry()` | Central `is_replay_eligible()` check runs before JSON parsing, engine construction or provider submission. |
| Serial `QueueStore.drain()` | Filters by central replay eligibility, never marks blocked rows FAILED, never deletes blocked rows and invokes `drain_one()` only for eligible entries. |
| Scheduled `drain_one()` | Uses `BEGIN IMMEDIATE`, re-reads and rechecks eligibility, atomically claims PENDING to REPLAYING, and passes a PENDING-shaped dataclass to the provider boundary. |
| CLI serial drain | Calls `store.drain()` and inherits the same gate. |
| CLI concurrent drain | Calls `drain_one()` through `BatchScheduler`; no blocked entry reaches its executor. |
| `BatchScheduler.run_pending()` | It receives only PENDING entries, but `drain_one()` remains the authoritative claim-time gate for every scheduled executor. |
| Administrative pause/resume/cancel | Pause/cancel do not replay. Resume rejects rows without proven origin or with ambiguous state and never returns them to PENDING. |
| Stranded `REPLAYING` recovery | No automatic PENDING recovery. The row remains REPLAYING and is reported, not rewritten. |
| Purge | PENDING past-TTL rows with proven origin may expire; ambiguous rows are not marked EXPIRED or deleted. `REPLAYING` rows are not recovered or purged. |
| Arbitrary lower-level executor | `drain_one()` applies the central gate before it invokes any executor. |

No alternate SQLite queue writer was found outside `QueueStore`. Direct external SQLite mutation remains untrusted and cannot establish origin provenance.

## 3. Central eligibility policy

`src/sabiroute/queue/eligibility.py` defines the shared policy.

An entry is replay-eligible only when:

- state is PENDING;
- execution scope is exactly ordinary or `admin_unkeyed`;
- `admission_origin` matches the scope:
  - ordinary: `ordinary_completion_v1`;
  - admin: `admin_job_v1`;
- the expiry timestamp is valid and in the future;
- the admin metadata guard passes before provider engine construction.

The following are blocked:

- NULL or malformed execution scope;
- NULL or mismatched `admission_origin`;
- historical ordinary rows;
- unknown scope text;
- malformed scope text;
- durable scope;
- `REPLAYING`;
- expired or malformed expiry data;
- key-bearing or malformed admin replay metadata.

No blocked record is silently rewritten by drain or purge.

## 4. Provider-boundary protection

`_replay_entry()` now calls the central eligibility predicate before:

- JSON body parsing;
- model/message extraction;
- stored header handling;
- LiteLLM engine construction;
- `chat_completion()` invocation.

This means a bypass of store-level claim checks cannot reach the provider through the normal replay function.

## 5. Concurrency and failure behavior

`drain_one()` uses `BEGIN IMMEDIATE` and re-reads the exact queue row before its PENDING-to-REPLAYING claim. Processes sharing the SQLite file get local claim serialization through SQLite; a second application worker cannot claim the same PENDING row after the first claim wins.

The eligibility check is also repeated inside `_replay_entry()`. The record remains REPLAYING after a crash until outcome reconciliation exists; it is not returned to PENDING.

Limitations:

- SQLite atomicity does not prove exactly-once provider execution.
- A process crash after provider submission remains provider-outcome unknown.
- PostgreSQL authority is not consulted in this Batch 0 implementation.
- SQLite is not a distributed claim authority.
- Direct external database mutation can corrupt origin metadata; the gate fails closed for mismatched or NULL values.

## 6. PostgreSQL batch worker

The separate PostgreSQL `sabiroute_batch_jobs` worker is unchanged. It submits ordinary chat-completion requests through the pipeline and is not the SQLite `queue_entries` system. It remains outside Batch 0. If its jobs are intended to be durable-idempotency eligible, that requires a separate work package.

## 7. State-transition safety

Batch 0 does not:

- return stranded `REPLAYING` rows to PENDING;
- mark ambiguous PENDING/REPLAYING rows FAILED or EXPIRED;
- purge ambiguous evidence;
- delete blocked records;
- infer provider outcome from HTTP status or local state;
- replay unknown provider outcomes.

It preserves the original state and does not invent reconciliation.

## 8. Regression evidence

Required synthetic coverage was added in `tests/test_fs013_offline_queue.py`:

- historical ordinary origin is blocked;
- NULL, unknown, malformed and durable scopes are blocked;
- lower-level `drain_one()` executor calls remain zero;
- direct replay rejects untrusted entries;
- stranded `REPLAYING` remains unchanged;
- purge does not mark or delete ambiguous history;
- existing ordinary/admin replay compatibility remains covered.

The focused 119-test queue/admin/scheduler selection passed.

The broader 157-test replay/idempotency selection passed.

The full suite passed with the SabiCrew conformance file excluded: **5545 passed, 13 skipped, 2 warnings**.

## 9. What Batch 0 prevents

- legacy ordinary/NULL/unknown/durable rows from reaching provider execution through drain or direct replay;
- stranded `REPLAYING` rows from being reclaimed automatically;
- `drain()`, `drain_one()`, CLI serial/concurrent drain and `BatchScheduler` from bypassing one gate;
- purge from converting or deleting ambiguous rows;
- resume from converting ambiguous PAUSED rows to PENDING;
- arbitrary lower-level executor invocation for blocked queue records.

## 10. What Batch 0 does not establish

- a real historical quarantine mechanism;
- snapshot or checksum integrity;
- owner reconciliation or disposal;
- PostgreSQL durable authority for queue replay;
- provider invocation outcome reconciliation;
- exactly-once external provider execution;
- cross-process provider-execution evidence;
- real historical queue evidence.

## 11. Remaining risks

- historical provenance is still unavailable without real queue evidence;
- the additive origin field is a server admission marker, not a snapshot or cryptographic origin proof;
- SQLite claim serialization does not coordinate PostgreSQL or provider-side outcome;
- provider ambiguity remains unresolved;
- real database migration/backup behavior was not exercised.

## 12. Batch 1 readiness

Batch 1 should begin only after owner review of Batch 0 evidence and separate authorization. Batch 0 provides replay prevention, but no historical snapshot or reconciliation implementation exists.
