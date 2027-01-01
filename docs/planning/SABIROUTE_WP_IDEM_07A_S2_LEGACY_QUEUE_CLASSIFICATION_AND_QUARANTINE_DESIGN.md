# WP-IDEM-07A-S2 — Legacy Queue Classification and Quarantine Design

## 1. Executive verdict

**Historical queue origin cannot be established reliably from the current SQLite data model.**

The current schema can distinguish `ordinary`, `durable`, `admin_unkeyed`, `NULL`, and unknown text values, but it has no immutable provenance field for API route, writer, operation class, trusted execution boundary, or durable-authority consultation. Therefore:

- Historical `ordinary` rows cannot be divided safely into legitimate completion work, historical admin work, other operations, and corrupted records.
- Historical `NULL` rows cannot be assumed ordinary or unsafe-to-discard; they may predate the scope column or represent an interrupted/other insertion.
- A `REPLAYING` state proves only that the queue changed the local row to a replay state. It does not prove provider execution started, and lease expiry is not proof of non-execution.
- Normal drain currently fails closed for NULL/unknown scopes, but it does so by changing local state and attempts; this is not safe quarantine or recovery.

The recommended default is **preserve and block**: add a later implementation that snapshots legacy rows and marks them quarantined only after the owner approves the mechanism, while preventing every ambiguous row from reaching a provider executor.

No queue data was mutated and no source, test, schema, migration, dependency, or deployment file was changed during this investigation.

## 2. Scope and limitations

This is source-and-metadata analysis only. It does not inspect real queue payloads, credentials, or queue databases, does not create or run a queue, and does not make provider calls. It does not implement quarantine or validate PostgreSQL authority against historical rows.

Runtime behavior that is only described by source or synthetic tests is labeled source/inferred rather than live-verified.

## 3. Actual schema and migration findings

The `queue_entries` model is implemented in [src/sabiroute/queue/store.py](/Users/airm2/My%20ML%20Hub/SabiRoute/src/sabiroute/queue/store.py):

- `queue_id` — TEXT primary key.
- `idempotency_key` — TEXT, not null, unique with `client_scope`.
- `client_scope` — TEXT, not null; current admin/completion code uses a hashed project identity.
- `body_sha256` — TEXT hash of the redacted serialized body.
- `body` — TEXT containing the redacted serialized body.
- `enqueued_at` — TEXT creation timestamp.
- `expires_at` — TEXT TTL expiry timestamp.
- `attempts` — INTEGER retry counter.
- `last_error_class` — TEXT outcome/error marker.
- `state` — TEXT queue state.
- `execution_scope` — nullable TEXT added as `ordinary`, `durable`, or `admin_unkeyed`.

There are no origin-route, writer-process, operation-class, durable-authority, lease-owner, lease-generation, start-time, completion-result, or software-version columns. The only PostgreSQL authority is a separate PostgreSQL idempotency table and activation mechanism; it is not linked to SQLite queue rows.

[src/sabiroute/queue/store.py](/Users/airm2/My%20ML%20Hub/SabiRoute/src/sabiroute/queue/store.py:193-203) adds `execution_scope` at `QueueStore._connect()` by `ALTER TABLE ... ADD COLUMN execution_scope TEXT` when absent. It is not a formal PostgreSQL migration 0018 and does not backfill existing SQLite rows; an added column leaves existing values NULL. The current `_SCHEMA` declaration permits NULL.

The HEAD snapshot lacks `execution_scope`; the current worktree implementation was added by the pre-existing WP-IDEM-07A/S1 changes. Read-only diff evidence shows the scope column, scope constants, migration, drain guards, direct replay guard, and S1 admin admission changes were all in the current worktree rather than the original HEAD file content.

This means:

- Databases created before the scope introduction can contain rows with no column and, once opened, receive NULL in the additive column migration.
- Databases first opened after `_SCHEMA` exists create the column and are responsible for writer-provided scope values.
- No persisted software build, S1 boundary introduction timestamp, or origin route can prove which S1 or pre-S1 writer created a row.
- The low-level writer's default is `ordinary`, not NULL or a fail-closed value.
- The row can be rewritten by normal `state`, `attempts`, and `last_error_class` updates, so it does not have immutable execution evidence.

## 4. Complete queue-writer inventory

| Writer | External reachability | Scope authority | Key/body metadata | Historical risk |
|---|---|---|---|---|
| `_queue_exhausted_request()` [completions.py](</Users/airm2/My ML Hub/SabiRoute/src/sabiroute/api/completions.py:4760-4810>) | `/v1/chat/completions` exhaustion path | Server receives `durable_idempotent`; durable claims are refused. Non-durable work calls `maybe_queue()` explicitly ordinary | Header/key and request passthrough body; may persist ordinary provider idempotency key | Eligible ordinary completion work is in scope; known durable work is not queued |
| `maybe_queue()` [enqueue.py](</Users/airm2/My ML Hub/SabiRoute/src/sabiroute/queue/enqueue.py:67-126>) | Internal helper reached by completion exhaustion | Explicitly calls `QueueStore.enqueue(... execution_scope=ordinary)` | It can persist a header-derived key and redacted request body | Correct for this known caller, but it is not a general trust boundary |
| `QueueStore.enqueue()` [store.py](</Users/airm2/My%20ML%20Hub/SabiRoute/src/sabiroute/queue/store.py:183-250>) | Library/internal SQL boundary | Validates scope; default is `ordinary` | Accepts caller-provided key, scope, body and scope | A reachable direct caller that omits scope can misclassify work as ordinary |
| `JobFacade.submit()` [jobs.py](</Users/airm2/My%20ML%20Hub/SabiRoute/src/sabiroute/queue/jobs.py:184-269>) | HTTP admin facade and library callers | Now requires explicit scope; admin scope rejects key-bearing or malformed metadata and generates an internal key | Keyless admin uses a server-generated internal queue key; ordinary jobs use caller key | S1 contained new submissions; pre-S1 rows remain ordinary |
| `POST /admin/jobs` [jobs_admin.py](</Users/airm2/My%20ML%20Hub/SabiRoute/src/sabiroute/queue/jobs.py:171-243>) | Admin-authenticated HTTP route | Server passes `admin_unkeyed` and rejects key/header/body metadata | Keyless body remains replayable, provider key not retained | New work protected; historical pre-S1 work lacks origin |
| CLI `queue drain` [commands.py](</Users/airm2/My%20ML%20Hub/SabiRoute/src/sabiroute/commands.py:275-400>) | Operator CLI | No new write admission; executes existing rows through store drain guards | `_replay_entry()` forwards keys only for ordinary scope | CLI can recover ordinary REPLAYING and can transform unknown/NULL PENDING or REPLAYING |
| Concurrent CLI drain/scheduler [scheduler.py](</Users/airm2/My%20ML%20Hub/SabiRoute/src/sabiroute/queue/scheduler.py:55-135>) | Operator CLI with `--concurrency` | Calls `drain_one()` before executor | Uses `_replay_entry()` at provider boundary | Same scope policy, but concurrent `REPLAYING` recovery is not proof of provider outcome |
| Test/direct SQL callers | Test or application library only | Some omit scope and therefore exercise low-level default ordinary | Synthetic payload/key | Not evidence of production origin; direct SQL writes are only possible in source through `QueueStore`, except external SQLite users |

No separate application insertion path or SQL write outside `QueueStore` was found. Any external process that can directly mutate SQLite remains outside the application trust boundary and cannot be attributed from row fields.

## 5. Historical ordinary-row classification

Historical `execution_scope="ordinary"` is **not classifiable** as a reliable origin. The fields are caller-influenced or mutable:

- `idempotency_key` is a queue/deduplication value and can overlap provider durable-operation keys.
- `body` was client-derived/redacted and can contain an operation body; it is not immutable provenance.
- `client_scope` is a hashed identity but does not say whether the writer was `/admin/jobs` or `/v1/chat/completions`.
- `enqueued_at`, TTL and attempt count do not establish route or execution boundary.
- `state`, `last_error_class`, and `attempts` are rewritten by queue transitions.
- `body_sha256` proves no origin and is computed from stored redacted content.

The task-authorized categories are therefore:

1. **Legitimate ordinary completion work:** possible, but no trusted historical origin exists to prove it in a mixed database.
2. **Historical admin work:** possible and confirmed by the pre-S1 bypass investigation.
3. **Other operation types:** possible from direct low-level callers or external SQLite mutation.
4. **Ambiguous/corrupted:** the safe default for all rows lacking external provenance.

No trusted distinction can be made using payload shape, key text, model, timestamp, or naming patterns.

## 6. Legacy NULL-scope analysis

NULL can represent:

- A row created before `execution_scope` existed.
- A row whose value was left NULL by a pre-change table.
- A row reclassified or externally written with NULL.
- A legitimate ordinary completion row or a historical admin/other row.

NULL is not equivalent to admin or ordinary. Current behavior is documented by source:

- `drain_one()` sees a live PENDING NULL row and increments attempts, sets `last_error_class="execution_scope_not_replayable"`, and changes state to FAILED. It does not clear a field that does not exist as a lease.
- Bulk `drain()` has separate stranded-REPLAYING and live-PENDING branches. Stranded REPLAYING NULL is changed to FAILED; live PENDING NULL is changed to FAILED.
- It can mark expired PENDING rows EXPIRED before scope rejection. Expiry is TTL-based and is not provider execution proof.
- `purge()` marks past-TTL PENDING/REPLAYING rows EXPIRED and deletes every EXPIRED row. It can remove evidence.
- `REPLAYING` rows are converted to PENDING if replayable scope is ordinary/admin; unknown/NULL rows are marked FAILED.

The queue has no lease owner, lease ID, lease expiry, or generation column. `REPLAYING` is the only local interruption marker. Its presence is compatible with:

- execution never started;
- execution started and crashed before outcome;
- execution completed but outcome write crashed;
- the row was artificially stranded.

Therefore lease or process-loss reasoning cannot prove non-execution.

## 7. Queue-state and recovery matrix

| Execution scope | Queue state | Lease condition | Required investigation | Safe immediate disposition |
|---|---|---|---|---|
| ordinary | PENDING | No lease field | No immutable origin/provenance evidence | Quarantine; do not replay or auto-FAIL |
| ordinary | REPLAYING | Active concept only; no stored lease | Unknown whether executor started or outcome wrote | Quarantine; do not auto-replay |
| ordinary | REPLAYING | Expired concept only; no stored lease expiry | Lease expiry would not prove non-execution | Quarantine; reconciliation required |
| ordinary | DELIVERED/COMPLETED | Any | Verify external/provider evidence before retaining a result claim | Preserve evidence; no replay |
| ordinary | FAILED | Any | Last error may be retry outcome or scope quarantine; it is not provider proof | Preserve evidence; reconcile only with external evidence |
| NULL | PENDING | No lease field | Could be legitimate, admin or other | Quarantine; do not auto-FAIL |
| NULL | REPLAYING | Active concept | Provider may have started | Quarantine; block replay; reconcile |
| NULL | REPLAYING | Expired concept | Provider may have started before or after claim | Quarantine; block replay; reconcile |
| NULL | DELIVERED/COMPLETED | Any | External provider result needed to establish completion | Preserve and reconcile |
| NULL | FAILED | Any | Current failure may be `execution_scope_not_replayable`, retry failure or ambiguous outcome | Preserve; do not treat as definitive provider failure |
| admin_unkeyed | PENDING/REPLAYING/FAILED/DELIVERED/EXPIRED/CANCELLED | Any | Confirm keyless metadata and no stored provider key | PENDING/REPLAYING block until owner policy; replay guard already blocks key-bearing metadata |
| unknown | Any | Any | Scope value has no trusted meaning | Quarantine/fail closed; no executor |

The schema uses no explicit COMPLETED state; source state names expose `DELIVERED` as the successful terminal value. This report uses “completed” generically to avoid conflating local success with provider truth.

## 8. Quarantine alternatives

### A. Dedicated quarantine state

The queue would gain a state such as `QUARANTINED`, with original state preserved separately or reconstructed from a snapshot.

Advantages: simple operator visibility and drain predicates. Risks: a state-only update can erase original evidence and can be partially overwritten. Requires implementation authorization and careful state-transition rules.

### B. Separate quarantine table/metadata record

Add an immutable-ish record containing the original row snapshot, scope, state, attempt/error, quarantine reason and audit timestamp.

Advantages: original queue row and evidence remain available; quarantine reasons are auditable. Risks: two-row atomicity and snapshot/rollback complexity. This is a schema addition, prohibited for this batch and requiring separate approval.

### C. Immutable snapshot plus controlled state transition

Copy eligible rows to an immutable outside-queue snapshot, then preserve the original or apply one explicit transition approved for quarantine.

Advantages: strongest data-preservation boundary and evidence review. Risks: storage lifecycle, data redaction, backup/retention and atomic consistency require owner decisions.

### D. External operator quarantine tool

Read rows by immutable queue ID and export only redacted metadata to a separate review artifact.

Advantages: can avoid schema change; audit data can be controlled. Risks: without a provider-execution atomic boundary, future drains may still replay unless admission is explicitly blocked.

## 9. Recommendation

Recommend **C for evidence preservation**, implemented later together with a fail-closed drain gate:

1. Snapshot original row values before any state transition.
2. Add no automatic provider replay.
3. Preserve the original queue row and its evidence wherever possible.
4. Add an explicit, auditable quarantine marker through a separately approved mechanism.
5. Record a stable quarantine reason for each row.
6. Never convert ambiguous PENDING/REPLAYING rows to FAILED merely because scope is NULL/unknown or origin is uncertain.
7. Never purge EXPIRED or failed ambiguous rows until retention/disposal authority exists.
8. Prevent all ordinary/NULL/unknown/REPLAYING rows from reaching `_replay_entry()` until owner-authorized reconciliation.
9. Expose only redacted queue ID, scope, state, timestamps, attempts and error class to operators; never expose stored request payload or key text.
10. Require explicit owner authorization and a recovery runbook for replay.

A dedicated state alone is less safe than C because it can lose original state. A separate table alone is also insufficient unless it atomically blocks replay.

## 10. Defect dispositions

### IDEM-07AR-01 — historical admin queue replay

- **Status:** OPEN / PARTIALLY CONTAINED.
- **Severity:** High.
- **Affected:** `JobFacade.submit()`, `POST /admin/jobs`, `QueueStore`, direct and drain replay.
- **Root cause:** pre-S1 admin work could use ordinary scope and retain key material, while replay called LiteLLM directly.
- **S1 containment:** new admin submissions require `admin_unkeyed`, reject key metadata and never forward their internal key.
- **Unresolved:** pre-S1 ordinary/admin origin is impossible to derive.
- **Classification:** not reliable from current persisted fields.
- **Recommended disposition:** quarantine ambiguous ordinary rows; preserve legitimate ordinary work only if external immutable origin evidence is later available.
- **Closure evidence:** a historical inventory, immutable snapshot, provenance reconciliation policy, and owner-authorized replay test with provider-invocation count.

### IDEM-07AR-02 — legacy NULL compatibility/data loss

- **Status:** OPEN / CONFIRMED source risk.
- **Severity:** High.
- **Affected:** additive SQLite migration, drain, drain-one, stranded recovery and purge.
- **Root cause:** the scope column was added without backfill; normal drain performs destructive state changes for NULL.
- **S1 containment:** none; S1 expressly did not change NULL behavior.
- **Unresolved:** which historical NULL rows were legitimate ordinary/admin/other, and whether provider execution already occurred.
- **Classification:** impossible to prove solely from row fields.
- **Recommended disposition:** snapshot and quarantine; suppress provider replay and purge until recovery authority.
- **Closure evidence:** owner-approved migration/quarantine implementation, synthetic legacy database tests, backup/restore evidence and row-preservation audit.

### IDEM-06R-01 — durable queue replay isolation

- **Status:** PARTIALLY CLOSED.
- **Severity:** High.
- **Affected:** completion exhaustion, queue admission, admin facade, direct replay, serial/scheduled/CLI replay.
- **Root cause:** queue replay bypassed PostgreSQL authority.
- **S1 containment:** server-derived ordinary/durable paths and new admin-unkeyed metadata boundaries.
- **Unresolved:** historical ordinary/admin and NULL rows; unknown execution; provider reconciliation; exactly-once.
- **Classification:** historical origin remains unprovable.
- **Recommended disposition:** quarantine ambiguous historical rows first; do not add broader operation classes or activate durable idempotency.
- **Closure evidence:** immutable row snapshot, reconciliation authority, cross-process provider invocation evidence and separately authorized rollout.

## 11. New findings

No new defect identifier was reused.

- **S2-F-01 — Source has no historical origin provenance:** severity High; the SQLite queue has no route/writer/operation/provenance field.
- **S2-F-02 — REPLAYING has no lease provenance:** severity High; the state is mutable and has no owner, ID, expiry or generation field.
- **S2-F-03 — Current NULL quarantine is destructive:** severity High/compatibility; drain increments attempts and changes state to FAILED rather than preserving records as quarantined.
- **S2-F-04 — Purge can delete ambiguous evidence:** severity High; expired rows are deleted after state transition.

## 12. Owner decisions

1. What should happen to historical `ordinary` admin-like rows whose origin cannot be established? Safe default: quarantine indefinitely; no replay.
2. Should ambiguous jobs remain quarantined indefinitely pending review? Safe default: yes.
3. What evidence authorizes replay? Require an owner-approved reconciliation record tying the queue ID to provider outcome or a verified pre-send determination.
4. Who may discard a historical job and under what documented authorization? No safe repository default; require named owner approval.
5. What retention period and audit trail apply? Owner decision; preserve the snapshot and quarantine reason until a signed retention/disposal policy exists.
6. How should interrupted unknown-outcome replay be handled? No automatic replay; reconciliation is mandatory.
7. Should `QueueStore.enqueue()` remove its ordinary default? Recommend yes, separately implemented; require every caller to pass an explicit scope.

## 13. Proposed implementation sequence

1. Add a read-only inventory tool that counts scopes/states without payload/key output.
2. Create an immutable snapshot outside normal queue transitions.
3. Add a fail-closed quarantine gate before every drain/recovery/scheduler executor.
4. Implement atomic snapshot/quarantine metadata and auditable reasons.
5. Add synthetic legacy tests: NULL PENDING, NULL REPLAYING, ordinary ambiguity and purged evidence prevention.
6. Require operator authorization and reconciliation evidence before recovery.
7. Remove the low-level ordinary default only after all callers and tests explicitly classify scope.
8. Run full regressions and owner review; do not activate migration 0018 or production durable idempotency.

## 14. Validation requirements for later implementation

- Source/SQLite synthetic fixture for every scope/state combination.
- Assert no executor/provider call for ambiguous/unknown/NULL rows.
- Assert snapshots preserve original state, attempts, error, timestamps and payload hash.
- Assert quarantine reasons and audit records are complete.
- Assert no `REPLAYING`-to-PENDING recovery occurs until reconciliation.
- Assert purge cannot delete quarantined evidence.
- Assert ordinary known-safe rows remain replayable and ordinary key forwarding remains unchanged.
- Assert direct, serial, CLI scheduled and scheduler replay share the same gate.
- Assert PostgreSQL unavailable/unresolved authority fails closed.
- Use mock shared invocation counters and, if cross-process evidence is later requested, independent processes sharing PostgreSQL and a provider counter.

## 15. Residual risks and unresolved questions

- No real queue database or payload was inspected.
- No live provider or PostgreSQL evidence was produced.
- No historical software/build metadata can prove origin.
- No row proves provider started/not-started.
- The current drain and purge behavior can alter evidence and delete expired rows.
- Exactly-once provider execution remains outside scope.
- Documentation drift: `U-09/DB-1` in the master register says PostgreSQL implementation/migration remains unstarted. The current repository and register also contain 0018 and implementation evidence, so this is stale narrative for separate reconciliation.
