# WP-IDEM-07A-S3R - Legacy Queue Quarantine Security and Reconciliation Spec

## 1. Scope and verdict

This document refines WP-IDEM-07A-S3 into an implementation-ready, fail-closed specification. It is planning-only and does not authorize S4 implementation, migration, queue mutation, replay, disposal, PostgreSQL activation, provider calls or infrastructure changes.

**S4 readiness: READY WITH EXPLICIT BLOCKERS.** The design can proceed only after the owner decides retention, evidence storage, reconciliation authority, operator roles and deployment sequence. No historical row is safe to replay merely because this document exists.

Source verification found a material documentation contradiction: the WP-IDEM-07A-R report says legacy ordinary rows are “permanently quarantined,” but source has no quarantine mechanism. Source inspection confirms that historical `ordinary` rows remain in the replayable scope set and historical `REPLAYING` rows can be returned to `PENDING` by `drain()`. That report wording must not be read as runtime behavior.

## 2. Provider outcome and replay safety

### 2.1 Outcome state model

The reconciliation state is a six-value enum. It is evidence, not provider-party assertion.

| State | Replay status | Minimum evidence | Owner approval | Provider semantics | Original-operation rule | Conflict or verification failure |
|---|---|---|---|---|---|---|
| `PROVIDER_SUCCESS_CONFIRMED` | Prohibited | Verified provider success record, exact request correlation, provider operation reference and authoritative provenance | Required to document disposition | Provider-specific idempotency and side effects are mandatory | Never replay the original queue job; if a separate operation is needed, require a new explicitly classified request/key | Quarantine and open reconciliation |
| `PROVIDER_FAILED_NO_EFFECT_CONFIRMED` | Potentially eligible | Reliable evidence that provider execution never performed a relevant side effect, exact queue snapshot match and provider-specific semantics | Required | A provider error response is not sufficient; verify provider receipt and side-effect possibility | Original replay may be considered only with durable PG authority and owner reconciliation | Quarantine if evidence conflicts or is not independently verifiable |
| `PROVIDER_INVOCATION_NEVER_STARTED` | Potentially eligible | Verified pre-send/transport boundary evidence tied to the exact queue attempt, with no provider receipt | Required | No provider-specific side-effect reconciliation should be inferred | Original replay may proceed only through an authorized replay claim and PG authority | Quarantine; never infer this from `FAILED`, local retry exhaustion or process state |
| `PROVIDER_OUTCOME_UNKNOWN` | Prohibited | None establishes execution/no-execution | Required at minimum to authorize external reconciliation; replay remains prohibited until resolved | Timeout/reset/crash/lease expiry are unknown outcomes | No replay | Quarantine indefinitely or reconcile externally |
| `PROVIDER_OUTCOME_EXTERNAL_RECONCILIATION_REQUIRED` | Prohibited until reconciled | External provider-side evidence locator and operator-authorized review process | Required | Use provider-specific ledger, logs and semantics | No replay while unresolved | Quarantine if evidence cannot be resolved |
| `INSUFFICIENT_EVIDENCE` | Prohibited | Any missing, malformed or untrusted source | Required for any final disposition; replay is never auto-authorized | Unknown | No replay | Remain quarantined; preserve evidence and do not delete |

The six states are mutually exclusive. Unknown/malformed data must map to `INSUFFICIENT_EVIDENCE`, not an optimistic default.

### 2.2 Mandatory replay eligibility

An original queue record is replay-eligible only if all of these hold:

1. The exact queue row and snapshot checksum match.
2. Provenance is trusted: the row is a demonstrably legitimate ordinary operation or `admin_unkeyed` keyless operation.
3. The outcome state is `PROVIDER_FAILED_NO_EFFECT_CONFIRMED` or `PROVIDER_INVOCATION_NEVER_STARTED`, as confirmed by external evidence.
4. Owner reconciliation explicitly authorizes replay for that exact queue ID and snapshot.
5. The replay metadata guard passes before body parsing or engine construction.
6. PostgreSQL durable authority is consulted for every key-bearing or durable-equivalent operation.
7. The PG store is ready and the operation claim/reservation is authorized for the exact logical operation.
8. The provider execution path does not bypass the PG authority through direct engine construction or a local fallback.

Owner approval is required for each replay decision. It is not transferable to another queue ID, body hash or snapshot.

### 2.3 Confirmed success

`PROVIDER_SUCCESS_CONFIRMED` never authorizes replay of the original job. Re-execution could duplicate effects. A successful outcome may support disposal only after a separate owner authorization and approved retention policy. A new operation may be submitted only as a new, server-classified request with explicit scope and a separately approved key where durable semantics apply.

### 2.4 Ambiguity classes

The following are unknown or ambiguous, never proof of no provider effect:

- HTTP 4xx/5xx status without provider receipt and side-effect evidence.
- Transport timeout.
- Connection reset.
- Process crash.
- Expired local lease.
- `REPLAYING` state.
- SQLite `attempts`, `last_error_class` or retry exhaustion.
- A provider error payload that does not prove pre-send handling.
- Missing or corrupt provider reconciliation evidence.

Provider-specific semantics, especially provider idempotency, must be evaluated before replay. A provider that supports idempotency may deduplicate some side effects but that does not prove a missing provider call or authorize replay outside the PG boundary.

### 2.5 PostgreSQL authority interaction

SQLite reconciliation is evidence and does not establish PostgreSQL authority. For a historically key-bearing or durable-equivalent operation, both requirements are mandatory:

- a valid SQLite owner reconciliation record for the exact snapshot; and
- a valid PG authority decision for the same logical operation under the existing idempotency implementation.

If PG is unavailable, not ready, returns an unresolved state or cannot prove exact logical-operation ownership, replay is prohibited. SQLite may remain quarantined. It must never create or repair a PG claim on behalf of a historical queue record.

The current source has a PostgreSQL store and activation machinery, but no cross-process historical replay result was verified in this work package. This spec therefore makes PG coordination a prerequisite, not an assumption.

## 3. Snapshot security and evidence integrity

### 3.1 Snapshot content field classification

The following table applies to the future snapshot record and protected evidence store.

| Field | Classification | Rule |
|---|---|---|
| `queue_id` | Plaintext required | Exact primary key; safe for operator metadata |
| `execution_scope` | Plaintext required | Preserve exact bytes, not normalized value |
| `original_state` | Plaintext required | Preserve exact existing state string |
| `idempotency_key` | Replaced by cryptographic digest and never copied by default | Store only a keyed or unkeyed digest/opaque reference as appropriate; no raw key in audit output |
| `client_scope` | Plaintext required or replaced by keyed digest | It is currently a SHA-256-derived value; preserve exact snapshot and optionally retain digest |
| `body_sha256` | Plaintext required | Exact existing source value and snapshot verification value |
| `body` | Separately access-controlled protected evidence; plaintext prohibited in operator metadata | `redact_secrets()` is not sufficient confidentiality control |
| `enqueued_at` | Plaintext required | Canonical existing string plus source/schema version |
| `expires_at` | Plaintext required | Canonical existing string plus source/schema version |
| `attempts` | Plaintext required | Exact integer or NULL/malformed marker |
| `last_error_class` | Plaintext required only if redacted | Preserve exact text in protected evidence; operator table stores normalized class and length if useful |
| `snapshot_created_at` | Plaintext required | Authoritative monotonic or UTC timestamp |
| `source_schema_version` | Plaintext required | Record software/schema migration evidence |
| `snapshot_checksum` | Plaintext required | Digest over canonical snapshot bytes |
| `checksum_version` | Plaintext required | Required digest-format version |
| `quarantine_reason` | Plaintext required | Enumerated code |
| `quarantining_source` | Plaintext required | startup inventory, direct replay, drain, drain_one, purge or lifecycle |
| `quarantining_actor` | Authenticated identity or system service identity | No hostname/IP-only provenance |
| `protected_evidence_reference` | Authorized reference in plaintext | Opaque URI/key; never embed payload |

Raw prompt text, messages, tools, provider metadata, application-specific values and user data remain sensitive even after secret redaction. They must not be copied into operator-visible tables or logs. If plaintext snapshot support is not authorized, future implementation must store only a protected reference and a canonical digest.

### 3.2 Canonical checksum serialization

Future implementation must define and pin:

- Encoding: UTF-8.
- JSON: RFC 8785-style canonical object/member ordering or an equivalent pinned JSON canonicalization algorithm.
- Strings: exact Unicode scalar sequence; no normalization.
- Integers: decimal canonical integer representation.
- Numbers: prohibited in snapshot source fields unless explicitly represented as decimal strings.
- NULL: represented as an explicit `null` sentinel.
- Missing column/key: represented by the explicit sentinel `__MISSING_COLUMN__` or `__MISSING_FIELD__`.
- Malformed value: preserved as a base64 string with a `MALFORMED:<encoding>` envelope, never silently coerced.
- Newline, NUL and binary bytes: preserved in base64 or reject as malformed with an integrity-safe record.
- Arrays/objects: canonical JSON member sort and exact source representation.

The source fields covered by the checksum must be listed in a schema/algorithm version. At minimum:

`queue_id`, `execution_scope`, `original_state`, `idempotency_key`, `client_scope`, `body_sha256`, `enqueued_at`, `expires_at`, `attempts`, `last_error_class`, `source_schema_version`, `snapshot_created_at`, `protected_evidence_reference` and the canonical representation of the original body or body digest.

The initial algorithm must be SHA-256 with format version `QSNAP-SHA256-V1`. SHA-256 is an integrity/deduplication mechanism, not encryption or proof of provenance. Any algorithm change requires a new checksum version and migration verification; old and new values must not be compared as equivalent.

### 3.3 Tampering and duplicate snapshots

- Recompute the checksum from the exact canonical source fields on every eligibility decision.
- Any mismatch, missing snapshot, unknown checksum version or missing protected evidence is fail closed.
- Duplicate snapshot attempts for the same `queue_id` may return the existing immutable snapshot only if checksum and source snapshot fields match.
- Conflicting duplicate snapshot attempts must preserve both records in an audit table and remain quarantined.
- Snapshot records are append-only. Later reconciliation must never overwrite or delete the original snapshot.
- Reconciliation binds to `queue_id`, `snapshot_checksum`, `checksum_version` and `source_schema_version`.
- A reconciliation record for a different queue or mismatched checksum is ignored and invalid.

### 3.4 Encryption at rest and key separation

No current encryption capability is assumed. Before an implementation writes protected payload evidence, the owner must decide and document:

- key source and custody;
- whether application, operator and PG processes receive different keys;
- key rotation and re-encryption procedure;
- backup/restore behavior;
- key destruction and deletion record;
- database/backup encryption and snapshot evidence-store encryption.

The key source must support separation of duties. The application replay process may need snapshot metadata access but must not receive protected payload evidence by default. Snapshot reads require the least-privilege role.

### 3.5 Access control

Minimum roles:

- `queue-inventory-reader`: counts and redacted metadata only.
- `snapshot-metadata-reader`: queue ID, state, scope, checksum, timestamps and reconciliation status.
- `protected-evidence-reader`: separately authorized access to payload/provider evidence.
- `reconciliation-owner`: owner-approved outcome classification and replay decision.
- `disposal-owner`: separate individual-row authorization to dispose snapshot or original evidence.
- `system-replay`: read-only eligibility and a one-row claim, with no reconciliation/disposal privilege.

Evidence references must be opaque and resolve only after authorization. Direct filesystem paths, presigned URLs or raw payloads must not appear in API responses, CLI output, metrics or logs.

### 3.6 Confidentiality in logs and interfaces

- Log only queue ID, snapshot checksum, reason code and actor role.
- Never log body text, idempotency keys, provider headers, prompts or raw provider errors.
- CLI JSON must use redacted metadata and protected-evidence references only.
- Metrics must use enumerated reason and outcome categories, never values.
- Errors must use stable typed codes and no SQL row details or payload fragments.
- Backups must preserve the same encryption boundary or be excluded from protected evidence; restore verification must not expose payloads.

### 3.7 Retention and disposal

No retention duration is invented. No automatic deletion or purge is allowed. Disposal requires a separate owner record for the exact queue ID and snapshot:

- individual owner identity;
- timestamp;
- reason;
- approved retention/disposal policy ID;
- exact disposal scope;
- evidence reference;
- result and any residual evidence location.

If protected evidence is in a separate store, disposal must leave an auditable tombstone or disposal record in both systems. Deleting only the protected payload while retaining the snapshot metadata is permitted only as an authorized disposal scope and must leave the snapshot checksum/reconciliation lifecycle auditable.

Purge must not delete unresolved evidence. It must not convert ambiguous rows to `EXPIRED` or `FAILED` solely to enable deletion.

## 4. Atomicity and concurrency

### 4.1 Authoritative quarantine status

The authoritative status is the SQLite quarantine snapshot/metadata record, not queue `state` alone. The original queue state is immutable evidence. A `PENDING`, `REPLAYING` or `PAUSED` row is replayable only if the replay predicate finds no blocking quarantine record and every reconciliation/provenance rule passes.

### 4.2 Transaction boundaries

Discovery and quarantine must occur in one SQLite transaction:

1. `BEGIN IMMEDIATE`.
2. Read the exact row and verify schema/malformed-value handling.
3. Create or verify the immutable snapshot and checksum.
4. Insert quarantine metadata without changing the original row state or evidence fields.
5. Commit.

The transaction must prevent a PENDING-to-REPLAYING transition for the same `queue_id`. SQLite `BEGIN IMMEDIATE` serializes writers for the duration of the transaction. After any I/O or lock failure, the original row remains untouched and no replay claim proceeds.

Before replay, the executor must atomically:

1. Re-read row and quarantine metadata under `BEGIN IMMEDIATE`.
2. Evaluate the complete replay predicate.
3. Verify PG authority when required.
4. Claim PENDING to REPLAYING in the same transaction.
5. Insert or increment a lease/replay claim record with the snapshot checksum.
6. Commit.

The provider-boundary check must repeat eligibility after the SQLite claim and immediately before engine construction/provider submission. This closes the gap between a stored snapshot and future alternate executors.

### 4.3 Cross-process assumptions

SQLite `BEGIN IMMEDIATE` can guarantee a local database write-order and local claim winner for processes sharing the same SQLite file and lock assumptions. It does not provide:

- a distributed provider-execution exactly-once protocol;
- process-independent provider outcome reconciliation;
- PostgreSQL coordination unless explicitly implemented and atomically consulted;
- recovery across a database replaced by backup/restore;
- guarantee that a provider call can be rolled back after a crash.

Cross-process protection requires the existing PostgreSQL authority and independent provider invocation evidence. A SQLite claim must not be described as exactly once.

### 4.4 Crash points

- Crash before snapshot transaction commit: no snapshot exists and no replay is authorized.
- Crash after snapshot commit: quarantine metadata is authoritative and original row remains preserved.
- Crash during reconciliation: reconciliation is append-only and state is unresolved unless the commit includes a complete valid record.
- Crash after SQLite REPLAYING claim but before provider call: provider outcome is unknown, and the row must remain quarantined/reconciled rather than being automatically returned to PENDING.
- Crash after provider call before reconciliation: provider outcome is unknown; no success or no-effect inference.
- Database lock or I/O failure: fail closed and emit a typed storage error; no alternate replay path.
- Missing/corrupt snapshot: fail closed; no claim, recovery or purge.

### 4.5 Concurrent direct/CLI/scheduler replay

Every path must use the same `replay_eligible(queue_id, snapshot_checksum=None)` predicate immediately before its claim and immediately before execution. `BatchScheduler` must not create executor tasks for blocked entries. `drain_one()` must re-evaluate rather than trusting a PENDING list. Direct `_replay_entry()` must be the provider-boundary final gate, not only a scope guard.

The PostgreSQL authority must be consulted before a durable-equivalent provider call. PostgreSQL and SQLite coordination cannot occur under one database transaction because they are separate databases; they require a documented claim protocol and compensation/reconciliation. No implementation may assume that SQLite claim commit and PG claim commit are atomic.

### 4.6 Purge and lifecycle

Pause/resume/cancel must preserve quarantine. Resume must not return an ambiguous or snapshot-blocked row to PENDING. Purge must reject any row protected by a quarantine snapshot and must not mark it EXPIRED or delete it. No `FAILED`, `DELIVERED`, `EXPIRED` or `CANCELLED` state is provider-outcome proof.

## 5. Implementation batch refinement

The six S3 batches are not equally independent. Replay prevention must precede inventory or snapshot migration if active workers or CLIs are running. Therefore the deployment sequence must put the replay gate in front of inventory or snapshot work. The gate may require an additive quarantine predicate and tables to evaluate, while the original row behavior remains conservative.

### Batch 0 — Replay prevention prerequisite

**Status:** Missing in S3 and required for safe ordering.

**Likely source files:**

- `src/sabiroute/queue/store.py`
- `src/sabiroute/commands.py`
- `src/sabiroute/queue/scheduler.py`
- `src/sabiroute/queue/jobs.py`
- focused queue/CLI/scheduler tests

**Scope and purpose:**

- Add a fail-closed replay predicate before PENDING-to-REPLAYING, stranded recovery and provider engine construction.
- Quarantine current untrusted categories: NULL, unknown/malformed, historical ordinary without independent provenance, `DURABLE_EXECUTION_SCOPE`, stranded `REPLAYING`, and any snapshot/integrity failure.
- Block admin lifecycle resume for ambiguous rows.
- Block purge of quarantine candidates.

**Prerequisites:** owner approval for the fail-closed historical classification; snapshot/checksum schema design not yet required for initial gate if no replay is allowed. It should not be deployed as a behavior change without owner approval.

**Acceptance:**

- Every historical ordinary/NULL/unknown/REPLAYING row produces zero provider calls.
- Direct replay, serial drain, `drain_one`, CLI concurrent drain and scheduler block the same row set.
- PG unavailable is tested for durable-equivalent replay.

**Independence:** This batch is the prerequisite and must not be skipped.

### Batch 1 — Snapshot and inventory

**Likely confirmed files:**

- `src/sabiroute/queue/store.py`
- tests under `tests/test_fs013_offline_queue.py`
- a future approved SQLite migration module, likely additive; source confirmation of no existing queue quarantine module.

**Scope:** snapshot and inventory only, no replay or deletion.

**Prerequisites:** replay gate Batch 0 active; owner-approved encryption/evidence decision; canonical checksum format; backup procedure.

**Schema:** separate snapshot and quarantine/audit tables. Do not reuse queue `state` as quarantine status. Migration must preserve legacy NULL values.

**Security:** no raw key/body in audit tables; protected evidence reference is required. Snapshots must remain append-only.

**Acceptance:** exact source fields preserved or protected by authorized evidence reference, canonical checksum verification passes, no row state/attempt change during inventory.

**Failure/recovery:** migration failure leaves old database behavior fail closed under Batch 0. Snapshot failure leaves no replay eligible state.

**Independence:** can be implemented only after Batch 0.

### Batch 2 — Central replay eligibility gate hardening

**Likely confirmed files:**

- `src/sabiroute/queue/store.py`
- `src/sabiroute/commands.py`
- `src/sabiroute/queue/scheduler.py`
- `src/sabiroute/queue/jobs.py`
- focused queue, CLI, scheduler and replay tests

**Scope:** replace the simple scope checks with the complete predicate, centralize claim and add final provider-boundary verification.

**Prerequisites:** Batch 0 and snapshot representation.

**Acceptance:** ambiguous, missing snapshot, snapshot mismatch and PG unresolved produce no provider calls.

**Failure/recovery:** gate errors fail closed. No rollback may restore old direct PENDING-to-REPLAYING behavior.

### Batch 3 — Quarantine transition and purge protection

**Likely confirmed files:**

- `src/sabiroute/queue/store.py`
- `src/sabiroute/commands.py`
- `src/sabiroute/api/jobs_admin.py` and `src/sabiroute/queue/jobs.py` only for lifecycle quarantine behavior

**Scope:** snapshot-first quarantine metadata, preserve original row/state, block drain, resume, purge and expiry deletion.

**Prerequisites:** Batch 1 snapshots and Batch 2 gate.

**Acceptance:** crash and lock failure leave evidence unchanged and replay blocked. Purge does not delete quarantined rows.

**Rollback:** preserve snapshots and keep replay blocked.

### Batch 4 — Reconciliation and disposal records

**Likely confirmed files:**

- `src/sabiroute/queue/store.py`
- new reconciliation module or approved migration module
- admin authentication/authorization surfaces
- focused unit/API/integration tests

**Scope:** append-only reconciliation and separate individual-row disposal authorization.

**Prerequisites:** owner-approved evidence format, authenticated owner identity, protected evidence access control and PG authority contract.

**Acceptance:** exact checksum/queue match; malformed/duplicate/conflicting records fail closed; replay and disposal are independently denied.

**Failure/recovery:** commit only complete records. Any partial or missing outcome record leaves quarantine unresolved.

**Independence:** no disposal or replay should be activated before independent verification.

### Batch 5 — Remove implicit ordinary default

**Confirmed files:**

- `src/sabiroute/queue/store.py`
- `src/sabiroute/queue/enqueue.py`
- `src/sabiroute/queue/jobs.py`

**Provisional/caller files:**

- `src/sabiroute/api/jobs_admin.py`
- `src/sabiroute/api/completions.py`
- test callsites listed in §7

**Scope:** remove `execution_scope="ordinary"` from `QueueStore.enqueue()` and require explicit scope.

**Prerequisites:** complete caller audit, Batch 2 gate and explicit tests.

**Acceptance:** every production/test call passes scope explicitly; missing scope raises/returns `invalid_execution_scope`.

**Compatibility:** existing explicit ordinary completion and `admin_unkeyed` behavior remain compatible.

### Batch 6 — Verification and staged rollout

**Scope:** unit, migration, process, CLI, scheduler, PostgreSQL and adversarial verification. No activation or data replay.

**Prerequisites:** no unresolved owner blockers, database backup procedure, operator role design and rollback owner.

**Acceptance:** all provider-counter, cross-process and PG tests pass; no historical row is replayed as part of rollout.

**Failure/recovery:** leave gate and quarantine in effect; never fall back to pre-S3 replay behavior.

### 5.1 Missing batch and unsafe ordering

Batch 0 is missing from S3 and must be inserted. Snapshot-only inventory cannot protect active workers. Evidence snapshot support must follow replay prevention. Quarantine classification follows inventory. Purge protection follows quarantine classification. Reconciliation/disposal follows complete snapshot and audit support. The implicit ordinary default removal is last among behavioral changes because it requires a caller-complete audit.

## 6. Replay-path completeness

| Path | Current insertion/state/provider behavior | Future quarantine control |
|---|---|---|
| `_queue_exhausted_request()` / `/v1/chat/completions` | Known durable calls fail before ordinary queue; ordinary completion calls `maybe_queue()` | Preserve classification and require explicit scope; PG unresolved fails closed |
| `maybe_queue()` in `queue/enqueue.py` | Explicit ordinary enqueue | Remove implicit helper behavior only after explicit scope audit |
| `/admin/jobs` | Server passes `admin_unkeyed`; rejects key metadata | Preserve S1; lifecycle and replay cannot change scope or clear quarantine |
| `JobFacade.submit()` | Explicit scope; internal key for keyless admin | Add quarantine lookup and no replay claim from submit/retry |
| `QueueStore.enqueue()` | Default ordinary | Remove default; every caller explicit |
| Direct `_replay_entry()` | Ordinary forwards stored key; admin is keyless and metadata guarded | Final shared replay predicate plus PG authority before engine construction |
| `QueueStore.drain()` | Stranded REPLAYING moved to PENDING; scopes selected and claimed | No automatic REPLAYING recovery or FAILED conversion; gate before claim |
| `QueueStore.drain_one()` | PENDING-to-REPLAYING claim then executor | Gate before claim and immediately before executor |
| CLI serial drain | Calls `store.drain()` | Inherits complete gate and purge protection |
| CLI concurrent drain | Calls `drain_one()` via `BatchScheduler` | No worker task for blocked/quarantined rows |
| `BatchScheduler.run_pending()` | Reads PENDING and invokes arbitrary executor | Gate before task creation and again inside `drain_one()` |
| Pause/resume/cancel | Resume turns PAUSED to PENDING | Resume preserves quarantine and refuses ambiguous rows |
| `purge()` | Marks PENDING/REPLAYING expired and deletes every EXPIRED row | Quarantined rows cannot be expired/deleted; unresolved evidence remains |
| SQLite direct SQL | No application writer found outside `QueueStore` | External database mutation is an untrusted boundary and cannot prove provenance |
| PostgreSQL batch worker | Separate `sabiroute_batch_jobs` worker calls chat pipeline | Out of scope for SQLite quarantine; coordinate as separate replay/idempotency system |

Every SQLite replay path enters `_replay_entry()` only after `drain*` currently claims; future code must enforce at store and provider boundaries.

## 7. PostgreSQL batch worker disposition

The separate batch system uses `sabiroute_batch_jobs`, SQLAlchemy/PostgreSQL or test SQLite storage and `BatchWorker._execute()` to call the chat pipeline. It is not the SQLite `queue_entries` historical system.

**Disposition: out of scope for the SQLite quarantine implementation.** It must not be modified or automatically included in S4. It is, however, a separate replay/idempotency risk if its chat jobs are expected to have durable semantics:

- it creates ordinary chat-completion requests;
- its worker does not carry an SQLite queue record;
- it can invoke the chat pipeline outside the historical SQLite gate;
- it may require its own scope and PostgreSQL authority design.

S4 must document and test this separation but must not silently expand it to change PG batch behavior. A separate work package is required before that worker is treated as durable-idempotency eligible.

## 8. Historical evidence and owner workflow

A future authorized operation must follow this procedure:

1. **Read-only inventory.**
2. Create and verify a database backup.
3. Count rows by scope, state and expiry category.
4. Reconstruct schema and migration version; flag missing/duplicate/malformed fields.
5. Verify duplicate queue IDs and `client_scope`/idempotency uniqueness conflicts.
6. Snapshot or protect all ambiguous evidence without changing state.
7. Quarantine rows whose origin/provenance cannot be proven.
8. Separate interrupted `REPLAYING` rows and unknown provider outcomes.
9. Identify records already deleted by prior purge or backup/restore gap.
10. Record evidence that cannot be recovered.
11. Assign individual owner review.
12. Require reconciliation and replay/disposal decisions for exact queue IDs and snapshot checksums.
13. Preserve unresolved rows indefinitely under the approved nondeletion policy.

No live database is to be accessed for S3R or S4 until separately authorized.

Evidence that must be supplied by the owner/operator:

- original database backup and verified checksum;
- migration and deployment history;
- application/operator logs around `REPLAYING`, drain and provider calls;
- provider request/receipt/response/ledger records;
- PG operation and reservation state;
- exact queue deployment and software version;
- approved reconciliation-owner identities;
- approved protected-evidence storage and retention policy;
- policy for successful provider outcomes, pre-send failures and external manual reconciliation.

Deleted or purged historical evidence cannot be recovered from the queue table alone. An operator must supply an independent backup or provider evidence; absence of evidence remains insufficient for replay.

## 9. Finding reconciliation

| Finding | Current status | Evidence verified | Design refinement | Future batch | Required regression test | Remaining uncertainty/residual risk |
|---|---|---|---|---|---|---|
| `S2-F-01` | OPEN | Source proves no origin-route/writer/operation-type provenance; historical ordinary/NULL cannot be divided | Snapshot exact fields plus independent-origin proof and owner reconciliation | 0/1/4 | Historical ordinary fixture, snapshot mismatch, provenance conflict, zero provider calls | Owner may lack external evidence; replay remains blocked |
| `S2-F-02` | OPEN | `REPLAYING` is only a state; source has no lease owner/expiry/receipt | All stranded REPLAYING rows are unknown outcome and cannot recover automatically | 0/2/3 | Crash synthetic and zero-call recovery tests | Unknown provider invocation/outcome may remain unresolved |
| `S2-F-03` | OPEN | `drain()` and `drain_one()` mark unknown/NULL PENDING/REPLAYING non-replayable to FAILED | Original state preserved; no automatic FAILED/EXPIRE/DELETE | 0/1/3 | Legacy NULL PENDING/REPLAYING snapshot and drain/purge tests | Real DB evidence and backup restore remain unavailable |
| `S2-F-04` | OPEN | `purge()` marks past-TTL PENDING/REPLAYING EXPIRED and deletes EXPIRED | Purge blocks snapshot/quarantine evidence | 0/3 | Purge with quarantined expired rows asserts no deletion | Pre-snapshot purge may have destroyed evidence |
| `IDEM-07AR-01` | OPEN | Pre-S1 design source and current facade show historical ordinary/admin ambiguity | New replay gate plus provenance and reconciliation; new admissions remain admin_unkeyed | 0/1/2/4 | Historical ordinary fixture, direct/serial/concurrent replay, mock-provider zero calls | PostgreSQL/cross-process/provider reconciliation not verified |
| `IDEM-07AR-02` | OPEN | Additive `execution_scope` migration leaves existing rows NULL; drain converts unknown rows FAILED | Legacy NULL quarantine and original-state snapshot | 0/1/3 | Synthetic pre-column schema and migration; drain/purge no mutation | Real historical evidence and disposition remain unavailable |
| `IDEM-06R-01` | PARTIALLY CLOSED | Completion durability exclusion and S1 new-admin guard are source-verified; historical ordinary remains replayable | Central replay gate, snapshot, PG authority and reconciliation | 0/2/4 | Direct/serial/scheduled/CLI/PG unavailable tests | Exactly once and cross-process provider invocation remain unproved |

No finding is marked fixed or closed by this specification.

## 10. Contradictions and unsupported claims in prior reports

- The R reconciliation report states legacy ordinary rows are “permanently quarantined.” The current source has no quarantine mechanism, so this is not source-verified runtime behavior.
- S3 says the original queue row should remain preserved until authorized disposal, but also refers to a “redacted operational snapshot” without a binding confidentiality/retention implementation. S3R makes the protected evidence store and access roles explicit prerequisites.
- S3 says a confirmed provider outcome can be reconciled and replay may be allowed. S3R narrows this: confirmed success prohibits replay; confirmed no-effect and pre-send-never-started are potentially eligible but still require owner and PG authority.
- S3 uses checksum as a tamper signal but does not define canonical serialization or key separation. S3R defines an initial format and requires an owner decision for any encryption at rest.
- S3’s two-table design does not itself guarantee that a concurrent process cannot claim a row. S3R requires `BEGIN IMMEDIATE`, re-evaluation at claim and provider-boundary gates.
- S3 states `REPLAYING` can be snapshot/recovered; S3R prohibits automatic recovery and requires outcome reconciliation.
- The previous implementation report recommendation to mark IDEM-06R-01 “REMEDIATED” is not retained. Source evidence supports partial closure only.

## 11. Required owner decisions

- approve or reject Batch 0 fail-close deployment;
- approve canonical snapshot/checksum format;
- approve protected evidence storage and encryption/key custody;
- approve access-control roles and evidence reference format;
- approve reconciliation evidence requirements and external provider reconciliation process;
- approve retention/disposal policy and disposal owners;
- approve PG authority contract for historical replay;
- approve backup and restore procedure;
- authorize real historical inventory only after an implementation and owner decision exist;
- authorize later S4 implementation separately.

## 12. S4 Readiness Assessment

**READY WITH EXPLICIT BLOCKERS**

S4 can be prepared only after owner decisions for replay gate activation, protected evidence storage, reconciliation authority and PG authority. The remaining blockers are evidence, policy and cross-process verification rather than missing design structure.

No live database, runtime test or provider call is authorized by this report.
