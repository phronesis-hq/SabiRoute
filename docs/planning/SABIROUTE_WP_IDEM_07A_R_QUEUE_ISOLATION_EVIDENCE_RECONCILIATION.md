# SabiRoute WP-IDEM-07A-R - Queue Isolation Evidence Reconciliation

**Date:** 2026-12-29
**Work package:** WP-IDEM-07A-R
**Mode:** Audit and evidence reconciliation only
**Baseline HEAD:** `c961d9a3a70d5ab82a1c78ced8ed586f010cda33`
**Baseline branch:** `main`

## 1. Executive verdict

| Required disposition | Result |
|---|---|
| WP-IDEM-06R-01 - durable queue replay bypass | **PARTIALLY VERIFIED** |
| Legacy queue compatibility | **CONFIRMED DEFECT** |
| Direct queue insertion bypass | **CONFIRMED DEFECT** |
| Drain/recovery/replay bypass | **VERIFIED SAFE** for guarded SQLite and CLI paths; alternate admin job insertion remains open |
| Ordinary queue regression risk | **CONFIRMED** for legacy ordinary rows |
| Test evidence reproducibility | **REPRODUCED**: focused 49; broader 122 (not the same 103); full 5517/13/2 |

WP-IDEM-07A correctly blocks the specific `/v1/chat/completions` exhaustion path it modified. It does not establish the whole invariant. The implementation derives a server-side durable flag for exhaustion, refuses durable queue admission, marks new entries explicitly ordinary, and rejects null/durable/malformed entries in the SQLite drain and direct replay paths. It does not add `execution_scope` admission semantics to the separate admin job facade, and legacy ordinary queue rows are permanently quarantined rather than preserved.

No external exactly-once guarantee is claimed. No source code or tests were modified during this audit.

## 2. Baseline repository state

- Repository root: `/Users/airm2/My ML Hub/SabiRoute`
- Branch: `main`
- HEAD: `c961d9a3a70d5ab82a1c78ced8ed586f010cda33`
- Tracking: `main...origin/main [ahead 1, behind 2]`
- Read-only status: many pre-existing tracked modifications and untracked files existed.
- Relevant queue/completion/test files were already modified at baseline and remained modified after this run.
- No commit, stage, push, fetch, pull, branch, ref, index, reset, rebase, stash, cleanup, or other Git mutation was performed.

The implementation report and prior handoff were present and read as historical evidence, not as substitutes for source inspection.

## 3. Scope and exclusions

Inspected source, queue migration behavior, all discovered queue insertion/replay surfaces, idempotency state transitions, tests, and the master defect register. Did not inspect or run SabiCrew. Did not modify credentials, secrets, containers, volumes, Docker, deployment configuration, source code, tests, migrations, or dependencies. No production activation occurred.

## 4. Legacy queue compatibility

### Audit result

**CONFIRMED DEFECT - ordinary legacy work can be lost.**

An existing pre-WP-IDEM-07A SQLite database lacks `execution_scope`. `_connect()` additive-migrates it by `ALTER TABLE ... ADD COLUMN execution_scope TEXT`, leaving existing rows `NULL` [store.py lines 181-194]. `_row()` maps missing/unknown values to `NULL` [store.py lines 146-164]. `_SCHEMA` also permits `NULL` [store.py lines 38-52].

Legacy behavior reproduced with a synthetic SQLite database containing both `PENDING` and `REPLAYING` rows:

- Both rows were read with `execution_scope=None`.
- A normal `drain()` returned `replayed=0`.
- It marked both `PENDING` and `REPLAYING` as `FAILED`.
- It set `last_error_class=execution_scope_not_replayable`.
- No executor was called.

State behavior:

1. Pre-WP pending ordinary entry: permanently marked failed; it is not retried.
2. Pre-WP `REPLAYING` entry: stranded recovery first sees `NULL`, marks it failed; it is not recovered.
3. No persisted evidence can prove that a legacy row was ordinary or durable.
4. Legacy rows cannot safely be collision-free/backfilled as ordinary because they predate the scope and may have been admitted under both ordinary and unclassified historical paths.
5. Expired legacy entries are handled by expiry before replay classification, but live legacy entries are lost.
6. `PENDING`, `REPLAYING`, `DELIVERED`, `FAILED`, `EXPIRED`, `PAUSED`, and `CANCELLED` are otherwise valid queue states [store.py lines 26-33].

Dry-run `drain(dry_run=True)` does not quarantine legacy rows, but reports ordinary recovery only; it does not report legacy quarantines explicitly. Normal drain permanently changes state.

Safe legacy classification cannot be proven from the current row fields. The body, idempotency key, client scope, and state do not establish a missing server-derived durable claim. Quarantine/manual review is the only safe default.

## 5. Admission and insertion callsite inventory

| Path | Caller | Classification | Identity/scope | Scope written | Failure behavior | Provider execution |
|---|---|---|---|---|---|---|
| Completion exhaustion | `_queue_exhausted_request()` [completions.py 4763-4797] | Server-derived `idem_claim.durable == "true"` [completions.py 4518-4527] | `_queue_client_identity(identity)` | Ordinary via `maybe_queue()`/`QueueStore.enqueue()` default | Durable returns `durable_idempotent_not_queueable` before storage | Guarded; no provider invocation |
| Queue helper | `maybe_queue()` [enqueue.py 62-116] | Explicit `durable_idempotent=True` or ordinary default | `client_scope(identity)` | Ordinary default | `invalid_execution_scope` only for direct invalid scope; durable helper refuses | None for durable |
| Queue store | `QueueStore.enqueue()` [store.py 210-250] | Default ordinary; caller may explicitly request durable | Caller scope | Default ordinary or explicit accepted value | Invalid scope raises | Store only |
| Job facade | `JobFacade.submit()` [jobs.py 159-205] | No durable/ordinary distinction; ordinary by omission | Admin-validated project scope [jobs_admin.py 91-171] | Ordinary by store default | Queue errors named | Store only; later replay |
| Admin HTTP job submit | `POST /admin/jobs` [jobs_admin.py 163-180] | Arbitrary admin-submitted body/key | Supplied client key resolved to project | Ordinary by omission | 503/4xx typed refusal | Only after replay |
| Direct SQLite insertion | No application call found | Unclassified historical insertion | Not trusted | `NULL` if legacy | `_row()` maps NULL and replay guards reject | Guarded at replay |
| Test/direct store | Tests and library callers | Unit/admin callers | Test scope | Default ordinary or explicit durable | Scope validated | Ordinary tests only |

The only HTTP queue admission caller found for exhaustion is `/v1/chat/completions`; the admin job API is a separate queue insertion mechanism.

### Direct insertion bypass finding

**Finding ID:** `IDEM-07A-R-01`

**Severity:** High.
**Affected paths:** `src/sabiroute/api/jobs_admin.py:163-180`; `src/sabiroute/queue/jobs.py:192-205`; `src/sabiroute/queue/store.py:210-250`; `src/sabiroute/commands.py:506-550`.

`JobFacade.submit()` calls `QueueStore.enqueue()` without an execution-scope argument, so SQLite writes `ordinary`. This route accepts an arbitrary idempotency key and body. `_replay_entry()` attaches that key and calls the LiteLLM engine directly without consulting PostgreSQL durable idempotency. If an admin submits a key corresponding to a request already in a durable operation boundary, the ordinary queue entry can independently authorize provider execution.

The route is admin-authenticated, but authorization of replay scope is not equivalent to durable operation authorization. This is a direct replay-admission bypass of the invariant.

## 6. Drain, recovery, and replay inventory

| Path | Execution-scope check | Missing/unknown rejection | Check before provider | Durable state consultation | Result |
|---|---|---|---|---|---|
| Serial `drain()` | Yes [store.py 491-553] | Yes | Yes | No, but scope ordinary/durable/NULL only | Verified safe for scope isolation |
| `drain_one()` | Yes [store.py 405-450] | Yes | Yes | No | Verified safe |
| Stranded `REPLAYING` recovery | Yes [store.py 491-520] | Yes | Yes | No; ordinary only recovered | Verified safe |
| Scheduled/concurrency drain | `drain_one()` | Yes | Yes | No | Verified safe |
| CLI serial drain | Store `drain()` | Yes | Yes | No | Verified safe |
| CLI scheduled drain | Store `drain_one()` | Yes | Yes | No | Verified safe |
| `_replay_entry()` | Yes [commands.py 506-550] | Yes | Yes | No | Verified safe for scope value, but bypass can enter as ordinary |
| Admin job replay | Inherits `_replay_entry()` ordinary scope | NULL/durable rejected | Yes | None | Unsafe admission origin |
| Background `JobFacade` scheduler | Store drain | Yes | Yes | None | Unsafe only if ordinary row is durable-equivalent |
| Provider exhaustion recovery | `_queue_exhausted_request()` | Durable flag set | Yes | Server claim is consulted | Verified safe for known eligible request |

There is no execution path found that re-enters the hedging engine after ordinary queue replay. `_replay_entry()` directly constructs the default LiteLLM engine and does not consult the durable store.

## 7. Durable idempotency boundary

The POST claim path performs reserve/claim, authorize, and `INVOCATION_MAY_HAVE_STARTED` [completions.py 2821-2969]. Completion, unknown, confirmed failure, and unresolved transitions exist in `PostgresIdempotencyStore` [idempotency.py 342-620].

For a known durable claim:

- Exhaustion refuses queue storage before persistence.
- `in_progress`, `unresolved`, and unavailable claim outcomes do not enter queue admission.
- PG outage or claim unavailable returns 503 rather than queueing.
- No stale queue row is consulted when evaluating the original completion claim.

Residual weakness:

- Queue replay has no durable-state reclaim.
- `_replay_entry()` will execute an ordinary row directly.
- Therefore SabiRoute can still create a second invocation if an ordinary/admin queue record represents the same logical operation. The ordinary scope does not prove that operation is outside the durable boundary.

## 8. Ordinary queue regression analysis

Ordinary rows created after migration with `execution_scope="ordinary"` remain replayable. Existing unit tests prove ordinary drain, direct replay, retry, expiry, and `REPLAYING` recovery.

Regression:

- Every legacy `PENDING` or `REPLAYING` row becomes `NULL`.
- Normal drain permanently marks it failed.
- This discards legitimate ordinary work and breaks upgrade compatibility.
- No collision-free way exists to infer whether a legacy row was ordinary or could correspond to a durable operation.

The implementation also creates an inconsistency: `JobFacade.submit()` has no explicit scope parameter, and because the store defaults to ordinary it makes the durable-equivalence risk possible.

## 9. Test evidence reconciliation

| Reproduced command | Exit | Exact result |
|---|---:|---|
| `./.venv/bin/python -m pytest -q tests/test_fs013_offline_queue.py tests/test_fs013_queue_http.py` | 0 | 49 passed |
| `./.venv/bin/python -m pytest -q tests/test_fs013_offline_queue.py tests/test_fs013_queue_http.py tests/test_fallback_injection.py tests/test_completions_freepool_and_stream.py tests/test_pl12_t5_idempotency.py tests/test_p5_hedge_race.py tests/test_p7_job_model.py tests/test_p7_scheduler.py tests/test_p7_scheduler_wiring.py` | 0 | 122 passed |
| `./.venv/bin/python -m ruff check src/sabiroute/api/completions.py src/sabiroute/queue/enqueue.py src/sabiroute/queue/store.py src/sabiroute/commands.py tests/test_fs013_offline_queue.py tests/test_fs013_queue_http.py` | 0 | All checks passed |
| `./.venv/bin/python -m mypy src/sabiroute/api/completions.py src/sabiroute/queue/enqueue.py src/sabiroute/queue/store.py src/sabiroute/commands.py` | 0 | No issues |
| `git --no-pager diff --check -- src/sabiroute/api/completions.py src/sabiroute/queue/enqueue.py src/sabiroute/queue/store.py src/sabiroute/commands.py tests/test_fs013_offline_queue.py tests/test_fs013_queue_http.py` | 0 | Clean |
| `./.venv/bin/python -m pytest -q --ignore=tests/test_harness_conformance_r2b.py` | 0 | 5517 passed, 13 skipped, 2 warnings |

Working directory for every command: `/Users/airm2/My ML Hub/SabiRoute`.

The reported `103 passed` result was not reproduced exactly because no exact command was recoverable. It was broader than the focused 49, and a 122-test reproduced selection passed. Counts cannot be added as unique tests.

Full-suite PostgreSQL/Redis integration tests were skipped. The skip output included Redis tests and `tests/test_wp_idem_06_postgres.py` due to missing/disallowed loopback PG environment. No command used separate OS application processes, a shared provider invocation counter, or a cross-process PostgreSQL replay assertion. The legacy reproduction used two synthetic SQLite rows and one process.

The new tests prove scope guards and ordinary replay in process/thread/object terms. They do not prove a cross-process provider invocation count or PG-authorized replay.

## 10. Finding dispositions

| Finding | Status | Severity | Evidence |
|---|---|---|---|
| WP-IDEM-06R-01 | **PARTIALLY VERIFIED** | High | Completion exhaustion is guarded; one alternate admin queue insertion/replay path remains |
| Legacy queue compatibility | **CONFIRMED DEFECT** | Medium | Synthetic legacy PENDING/REPLAYING recreation; both marked failed with no executor |
| Direct queue insertion bypass | **CONFIRMED DEFECT** | High | Admin job submission defaults to ordinary and replay directly calls LiteLLM |
| Drain/recovery/replay bypass | **VERIFIED SAFE** within scope guards | High residual | No missing/unknown/durable entry reached provider in guarded paths |
| Ordinary queue regression risk | **CONFIRMED** | Medium | Legacy ordinary work lost; post-migration ordinary work source-tested |
| Test evidence reproducibility | **PARTIALLY VERIFIED** | Medium | Focused/full counts reproduced; 103 not exact; PG cross-process evidence absent |

### IDEM-07A-R-01

- **Root cause:** The admin job facade omits the durable-scope trust decision and relies on `QueueStore` ordinary default.
- **Potential impact:** A key-bearing ordinary queued row can invoke the provider without PostgreSQL lease/authority.
- **Recommended bounded remediation:** Require server-derived scope from the job submit origin or explicitly classify the admin job route out of durable operations. At minimum, reject admin job submissions whose idempotency key is associated with the durable store or add a PostgreSQL reclaim/authorization check before `_replay_entry()` invokes any provider.
- **Required regressions:** PG-backed same-key admin submit vs completion; ordinary key without durable state; UNKNOWN/RECONCILIATION_REQUIRED/lease-expired cases; cross-process invocation count; interrupted replay; direct replay bypass.
- **Residual risk:** No exactly-once guarantee is possible until reconciliation/provenance is complete.

### Legacy compatibility remediation

- Quarantine existing `NULL` rows; do not backfill automatically as ordinary.
- Preserve rows and expose manual review/status.
- Owner-approved policy must determine replay eligibility for each row using independent evidence outside the row.
- Reclaim or run ordinary replay only after proving no corresponding durable PG operation exists.

## 11. Master register changes

The IDEM-06R-01 row should no longer be described as fully `REMEDIATED`. It should remain confirmed and remediated for the exhaustion path, but become `PARTIALLY VERIFIED - independent replay blocked for exhaustion/drain scope, but alternate admin job insertion remains open`. WP-IDEM-06R-02, -03, and -04 remain unchanged.

## 12. Recommended next bounded work package

Create a separate implementation work package for:

1. Job insertion scope classification or durable-key rejection.
2. PostgreSQL authority before replay for any key-bearing queue entry.
3. Legacy `NULL` quarantine and owner-approved recovery.
4. Cross-process PG + provider-invocation-count evidence.

Do not change the current implementation in this audit. Do not activate production durable idempotency.

## 13. Residual risks and owner decisions

- No owner decision yet on whether admin jobs are in or out of the durable idempotency domain.
- No owner decision yet on legacy queue manual recovery policy.
- The 103-result claim remains recoverability gap but does not invalidate reproduced 49/full evidence.
- Provider exactly-once remains unproved.
