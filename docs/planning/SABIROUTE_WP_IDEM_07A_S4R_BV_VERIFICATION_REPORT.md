# WP-IDEM-07A-S4R-BV — Verification Report

## 1. Executive verdict

**PARTIAL**

S4R-B is substantially improved and has reproducible disposable-PostgreSQL, migration, stale-fencing and synchronized two-process claim evidence. It is not ready for closure as a complete replay-security guarantee.

Verified:

- 0019 queue authority migration and schema on PostgreSQL 17.10.
- Exact queue ID, tenant, lineage, key, operation class, fingerprint and protocol binding.
- Duplicate reservation-to-queue and queue/tenant/fingerprint substitution rejection.
- A synchronized two-process race yields exactly one valid invocation authorization.
- Ordinary replay fails closed without PG authority.
- The canonical `_replay_entry()` boundary cannot be bypassed by an arbitrary executor or forged marker.
- Unknown timeout outcomes remain `REPLAYING` and are not reactivated as PENDING.
- The focused, broader and full permitted suites pass with the disposable PG URL configured.

Not verified:

- A separate-process exact SQLite-row mutation race through the real provider boundary.
- Process restart/recovery from every claim and invocation state.
- Real provider timeout, response-loss or process-termination behavior.
- PostgreSQL failure during provider outcome persistence.
- Immutable external quarantine snapshot/storage.
- Real historical queue databases or production infrastructure.

No exactly-once provider execution is claimed.

## 2. Initial repository state

- Branch: `main`
- HEAD: `c961d9a3a70d5ab82a1c78ced8ed586f010cda33`
- Initial upstream: `main...origin/main [ahead 1, behind 2]`
- Initial staged count: 0
- Initial tracked modified count: 62
- Initial untracked count: 249
- Master defect register initial SHA-256 at baseline: `5072e221b9f0e807b94182591ea0f2c27925185e07e49209634f674f0ae5adeb`
- Existing tracked/untracked/modified/deleted files were preserved.
- No commit, branch, index, ref, push, fetch, pull, merge, rebase, reset, checkout, stash or clean operation occurred.

## 3. Disposable PostgreSQL environment

- PostgreSQL: `17.10 (Homebrew)`
- Host: loopback `127.0.0.1`
- Port: `55432`
- Database: dedicated disposable database `sabiroute_test_s4rbv`
- Encoding: UTF-8
- Blind-index test key: synthetic in-memory test key only
- Migration mechanism: `ensure_schema(..., groups="full")`

The first test run exposed and corrected a separate environment/implementation issue:

- The initial disposable cluster used SQL_ASCII, causing a bytes/string server-version mismatch in SQLAlchemy/psycopg initialization.
- It was recreated as UTF-8 from `template0`.
- A real binding defect was then reproduced: successful PG inserts could be misclassified by SQLAlchemy `rowcount`. `bind_queue_authority()` was corrected to treat a completed transaction insert without portable rowcount as success.

This source correction was verified by PG tests.

## 4. Migration and schema verification

Migration 0019 was verified against a clean full-schema disposable database:

- `queue_id`
- `queue_fingerprint`
- `queue_protocol_version`
- `queue_admission_class`
- `queue_bound_at`

The `queue_id` column is nullable for legacy/unbound operations and unique when populated. Repeated `ensure_schema()` and migration rerun tests passed.

Existing idempotency operations remain readable. No production database or migration was used.

## 5. PG exact-binding results

The disposable PG suite passed 6/6 tests:

1. Concurrent existing claim and stale worker.
2. Conflict, timeout and tenant scope.
3. Exact queue bind, claim and stale fencing.
4. Queue substitution and duplicate binding rejection.
5. Synchronized two-process claim.
6. 0019 schema and migration idempotence.

The two-process test used a `multiprocessing.Barrier(2)`, independent OS processes and independent PostgreSQL connections. Both processes attempted the same queue claim concurrently. Exactly one process obtained `authorized=true`; the losing process could not pass final invocation authorization.

## 6. Final provider-boundary verification

The canonical replay boundary is [commands.py](/Users/airm2/My%20ML%20Hub/SabiRoute/src/sabiroute/commands.py:506).

The queue store no longer recognizes caller-supplied `_sabiroute_authorized_replay` markers. It checks canonical `_replay_entry` function identity and quarantines any other ordinary/admin executor.

Regression:

- `test_arbitrary_executor_marker_cannot_bypass_provider_authority`
- Provider invocation counter remained zero.
- Arbitrary executor was marked `REPLAYING` with `unauthorized_executor`.

Direct replay, drain, drain-one and scheduler paths route ordinary/admin replay through `_replay_entry()` rather than arbitrary callback execution.

The HTTP queue test suite confirms ordinary HTTP exhaustion fails closed when durable authority is unavailable.

## 7. Provider outcome ambiguity

A controlled timeout engine was tested through the canonical replay boundary:

- Provider timeout raised `LiteLLMClientError(timed_out=True)`.
- Queue state became `REPLAYING`.
- Attempts became 1.
- `last_error_class` became `provider_outcome_unknown`.
- The row was not returned to PENDING.

Lease expiry cannot reclaim an unknown row as ordinary replay. Real provider acceptance, response-loss and process crash evidence remain untested.

## 8. Adversarial acceptance matrix

| ID | Attack/failure | Result | Evidence/location | Evidence type |
|---|---|---|---|---|
| A01 | Forged SQLite origin | Rejected | `test_historical_ordinary_origin_is_blocked_without_state_rewrite` | Unit |
| A02 | Ordinary scope changed in SQLite | Rejected | `test_unknown_malformed_and_durable_scopes_block_lower_executor` | Unit |
| A03 | Queue ID substitution | Rejected | `test_disposable_postgres_queue_substitution_and_duplicate_binding_rejected` | Disposable PG |
| A04 | Cross-tenant reservation substitution | Rejected | PG exact tenant predicates and substitution test | Source/disposable PG |
| A05 | Key-lineage substitution | Rejected | `claim_queue_authority()` exact-lineage predicates | Source/PG method |
| A06 | Operation class/version substitution | Rejected | Exact operation-class/protocol predicates | Source |
| A07 | Fingerprint substitution | Rejected | `test_disposable_postgres_queue_substitution_and_duplicate_binding_rejected` | Disposable PG |
| A08 | Duplicate reservation-to-queue binding | Rejected | `bind_queue_authority()` and duplicate PG test | Disposable PG |
| A09 | Competing workers claim same queue | Exactly one authorization | `test_disposable_postgres_two_process_claim_has_one_invocation_authorization` | Two-process PG |
| A10 | Stale worker executes after fencing transfer | Rejected | Stale owner test and exact owner/lease/generation predicates | Disposable PG/source |
| A11 | Queue row mutated after claim | Rejected in source unit case | Body hash/fingerprint exact reread | Unit/source; separate-process mutation unproved |
| A12 | PostgreSQL unavailable | Fail closed | Ordinary replay/HTTP fail-close tests | Unit/HTTP |
| A13 | Missing/incompatible 0019 schema | Fail closed | `ready()` 0019 column and revision validation | Unit/schema |
| A14 | Provider timeout | Unknown/REPLAYING | `test_unknown_provider_outcome_is_quarantined` | Controlled mock |
| A15 | Provider response lost | Not live-proven | Outcome state design | Blocked |
| A16 | Process restart with unresolved operation | Not live-proven | Source preserves REPLAYING/UNKNOWN | Static gap |
| A17 | Arbitrary scheduler executor | Rejected | `test_arbitrary_executor_marker_cannot_bypass_provider_authority` | Unit/provider counter |
| A18 | Direct drain/CLI bypass | Canonical replay required | Store drain-one identity and CLI wiring tests | Unit/HTTP |
| A19 | Resume racing drain | Guarded exact transition | `test_resume_rejects_mutated_admission_origin` | Unit |
| A20 | Purge unresolved evidence | Evidence preserved | Purge synthetic tests | Unit |
| A21 | Historical NULL/malformed row | Quarantined | Historical ordinary/unknown/malformed scope tests | Unit |
| A22 | Admin job ordinary authority | Rejected/separate | Admin replay tests | Unit |
| A23 | Lease expires unknown | No new invocation permission | State/lease source | Static/PG method |
| A24 | Reconciliation missing exact evidence | No reconciliation path | No outcome or queue evidence is invented | Out-of-scope blocker |

## 9. Suite reconciliation

### With disposable PostgreSQL

Command:

`SABIROUTE_TEST_PG_URL='postgresql://.../sabiroute_test_s4rbv' ./.venv/bin/python -m pytest -q --ignore=tests/test_harness_conformance_r2b.py`

- Exit: 0
- Passed: 5559
- Failed: 0
- Skipped: 11
- Warnings: 2

Skips:

- 10 Redis tests: `SABIROUTE_TEST_REDIS_URL` unset.
- 1 registration-digest contract test: authorised ledger not instantiated.

Warnings:

- `sabiroute.migrate` runpy warning.
- Starlette per-request cookie deprecation.

### Without disposable PostgreSQL

Command:

`./.venv/bin/python -m pytest -q --ignore=tests/test_harness_conformance_r2b.py`

- Exit: 0
- Passed: 5553
- Failed: 0
- Skipped: 17
- Warnings: 2

The 17 skips are the 11 Redis/contract skips plus 6 PG tests. This reconciles historical 13/15 skip counts: environment and test collection were changed by newer PostgreSQL test additions.

### Focused

`tests/test_fs013_offline_queue.py tests/test_fs013_queue_http.py tests/test_p7_jobs_api.py tests/test_p7_job_model.py tests/test_p7_scheduler.py tests/test_p7_scheduler_wiring.py`

- Exit: 0
- 127 passed

### Broader

The broader replay/idempotency selection:

- Exit: 0
- 165 passed

### Disposable PG

`tests/test_wp_idem_06_postgres.py`:

- Exit: 0
- 6 passed

No SabiCrew/harness conformance test was run.

## 10. Static validation

- Relevant Ruff: passed.
- Relevant mypy: passed.
- `uv lock --check`: passed.
- `git diff --check`: passed.

## 11. S4R-BV dispositions

- S4R-BV-01: **FIXED — VERIFY / PARTIAL**
- S4R-BV-02: **FIXED — VERIFY**
- S4R-BV-03: **FIXED — VERIFY**
- S4R-BV-04: **OPEN / PARTIAL**
- S4R-BV-05: **FIXED — VERIFY**
- S4R-BV-06: **PARTIAL**
- S4R-BV-07: **EVIDENCE GAP**
- S4R-BV-08: **PARTIAL**
- S4R-BV-09: **FIXED — VERIFY**

## 12. Remaining risks

- No separate-process queue-row mutation race was run.
- No controlled process termination/restart provider test was run.
- No real lost-response or HTTP-acceptance-but-response-loss evidence was run.
- No PG failure injection during outcome persistence was run.
- No immutable external snapshot/quarantine system exists.
- Real SQLite and PG cross-store consistency remains stronger at source level than in live two-store mutation evidence.

## 13. Recommended next work

The smallest next step is a dedicated exact-row and process-recovery package that uses disposable PostgreSQL and disposable SQLite, independent OS processes, row mutation, controlled provider fakes and process termination. It should precede any Batch 1 or production activation decision.
