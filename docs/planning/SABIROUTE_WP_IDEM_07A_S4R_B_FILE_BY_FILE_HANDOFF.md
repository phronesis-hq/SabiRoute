# WP-IDEM-07A-S4R-B — File-by-File Handoff

## 1. Scope and result

**BLOCKED — implementation and unit evidence complete, live disposable PostgreSQL/multiprocess/provider evidence not established.**

No production activation or real infrastructure operation was performed.

## 2. Initial and final repository state

- Initial/final branch: `main`
- Initial/final HEAD: `c961d9a3a70d5ab82a1c78ced8ed586f010cda33`
- Initial upstream state: `main...origin/main [ahead 1, behind 2]`
- Initial staged state: no staged paths were added or removed by this run
- Master defect register initial SHA-256: `cdce40c99e13cfdff4812b8da8b9ac629d8be55a689249c6c0e8d20b6a0ba50c`
- Initial/final Git state: no Git mutation; existing dirty tracked and untracked state preserved

## 3. Files inspected and modified

| Repository-relative path | Action | Purpose/findings | Exact changes/status |
|---|---|---|---|
| `docs/planning/SABIROUTE_WP00_MASTER_DEFECT_REGISTER.md` | Inspected and surgically modified | Defect disposition evidence | Added S4R-B-01 through S4R-B-09 rows; unrelated text preserved |
| `docs/planning/SABIROUTE_WP_IDEM_07A_S3R_QUARANTINE_SECURITY_AND_RECONCILIATION_SPEC.md` | Inspected | Governing replay/quarantine requirements | No change |
| `docs/planning/SABIROUTE_WP_IDEM_07A_S4_BATCH_0_REPLAY_PREVENTION_REPORT.md` | Inspected | Prior implementation baseline | No change |
| `docs/planning/SABIROUTE_WP_IDEM_07A_S4_BATCH_0_FILE_BY_FILE_HANDOFF.md` | Inspected | Prior file accounting | No change |
| `docs/planning/SABIROUTE_WP_IDEM_07A_S4_BATCH_0R_ADVERSARIAL_REVIEW.md` | Inspected | Prior nine findings | No change |
| `docs/planning/SABIROUTE_WP_IDEM_07A_S4R_A_TRUSTED_ADMISSION_PROVENANCE_REPORT.md` | Inspected | S4R-A mutable-origin limitation | No change |
| `docs/planning/SABIROUTE_WP_IDEM_07A_S4R_A_FILE_BY_FILE_HANDOFF.md` | Inspected | S4R-A evidence baseline | No change |
| `src/sabiroute/idempotency.py:54,251,290,464,563,639` | Modified | PG replay protocol and exact queue fencing | Added 0019 protocol revision; bind, claim and final invocation authorization methods |
| `src/sabiroute/security/store.py:390,621,1073,1393,1446,1856` | Modified | PG schema 0019 and queue columns | Added queue authority columns, migration, revision and unique queue-ID index |
| `src/sabiroute/queue/store.py:69,113,257,319,415,484,622,673,772` | Modified | SQLite authority fields, admission, purge, resume and executor fencing | Added exact authority fields; strict ordinary admission; preserve evidence; guarded resume; reject arbitrary replay executors |
| `src/sabiroute/queue/enqueue.py:67-173` | Modified | Ordinary exhaustion admission | Requires durable PG authority and binds exact queue ID before SQLite insertion |
| `src/sabiroute/queue/jobs.py` | Modified | Ordinary job facade admission | Requires PG authority for ordinary facade jobs; admin jobs remain separate |
| `src/sabiroute/api/completions.py:4760-4805` | Modified | Exhaustion queue HTTP call | Passes durable authority store and tenant/lineage/key identity to queue admission |
| `src/sabiroute/commands.py:506-718` | Modified | Final replay/provider boundary | Exact SQLite reread, body hash/fingerprint check, PG claim/final authorization, UNKNOWN outcome handling |
| `src/sabiroute/queue/scheduler.py:90-129` | Modified | Scheduler replay enforcement | Scheduler eligibility and drain-one replay enforcement |
| `src/sabiroute/providers/litellm_client.py` | Inspected | Provider timeout/HTTP boundary | No change |
| `src/sabiroute/providers/protocol.py` | Inspected | Engine error contract | No change |
| `src/sabiroute/queue/eligibility.py` | Inspected | Replay scope/origin policy | No change |
| `src/sabiroute/queue/jobs.py` | Inspected and modified | Ordinary/admin facade scope | PG authority for ordinary; keyless admin unchanged |
| `src/sabiroute/api/jobs_admin.py` | Inspected | Admin route separation | No change |
| `tests/test_wp_idem_06_postgres.py` | Modified | Disposable PG exact queue binding | Added bind/claim/fencing, substitution and duplicate-binding regressions |
| `tests/test_fs013_offline_queue.py` | Modified | Ordinary authority and unknown outcome tests | Added authority-required, fail-close, quarantine and purge expectations |
| `tests/test_fs013_queue_http.py` | Modified | HTTP fail-close behavior | Ordinary queue HTTP now asserts PG-authority unavailable fail-close |
| `tests/test_p7_job_model.py` | Modified | Facade authority fixtures | Ordinary submit requires fake PG authority |
| `tests/test_p7_scheduler.py` | Modified | Scheduler executor fixtures | Authorized executor marker and provenance regressions |
| `tests/test_p7_scheduler_wiring.py` | Modified | CLI drain fixtures | Authorized replay executor and EXPIRED/PENDING evidence expectations |
| `tests/test_store_migrations.py` | Modified | 0019 migration revision | Updated expected revision list |
| `tests/test_s0_account_persistence.py` | Modified | 0019 revision order | Updated expected revision list |
| `tests/test_usage_source.py` | Modified | 0019 revision rerun | Updated complete migration list |

## 4. Files created

| Repository-relative path | Action | Purpose/status |
|---|---|---|
| `docs/planning/SABIROUTE_WP_IDEM_07A_S4R_B_POSTGRESQL_REPLAY_AUTHORITY_REPORT.md` | Created | S4R-B implementation, matrix and blocker report |
| `docs/planning/SABIROUTE_WP_IDEM_07A_S4R_B_FILE_BY_FILE_HANDOFF.md` | Created | Standalone accountability handoff |

## 5. Execution-path map

```text
Admission -> Eligibility -> PG bind exact queue ID -> SQLite ordinary row
-> PENDING -> central eligibility -> PENDING to REPLAYING
-> exact SQLite reread -> PG replay claim -> PG final invocation fence
-> LiteLLM provider call -> complete or UNKNOWN
```

## 6. Validation commands

| Command | Exit | Result |
|---|---:|---|
| Focused replay suite | 0 | 113 passed |
| Broader replay/idempotency suite | 0 | 164 passed |
| Full suite excluding SabiCrew conformance | 0 | 5552 passed, 15 skipped, 2 warnings |
| Disposable PG test file | 0 | Collected 4 tests; all 4 skipped with no PG URL |
| Relevant Ruff | 0 | All checks passed |
| Relevant mypy | 0 | No issues found |
| `uv lock --check` | 0 | Lock consistency passed |
| `git diff --check` | 0 | No whitespace errors |

## 7. PostgreSQL, concurrency and provider evidence

- `SABIROUTE_TEST_PG_URL` was unset; disposable PG tests did not execute.
- No real historical SQLite queue database was read or mutated.
- No real provider call or billable inference was made.
- No separate-process replay concurrency test was run.
- No Redis integration test was enabled.
- Unit/synthetic tests prove source behavior and fail-close boundaries.
- PG methods exist but live claim/fencing behavior remains unproved.

## 8. 24-case matrix

A01-A24 are reconciled in the implementation report. Unit evidence, PG test evidence and residual limitations are distinguished there.

## 9. S4R-B disposition

- S4R-B-01: PARTIAL
- S4R-B-02: PARTIAL/CLOSED AT SOURCE BOUNDARY
- S4R-B-03: PARTIAL
- S4R-B-04: IMPLEMENTED LOCALLY
- S4R-B-05: IMPLEMENTED LOCALLY
- S4R-B-06: IMPLEMENTED LOCALLY
- S4R-B-07: PARTIAL
- S4R-B-08: PARTIAL
- S4R-B-09: COMPLETE

## 10. Remaining blockers

- Configure a safe disposable loopback PostgreSQL test URL to execute the four PG regressions.
- Run real separate-process exact-row and stale-worker fencing tests.
- Establish immutable snapshot/quarantine storage if historical evidence preservation is to be stronger than in-place SQLite preservation.
- Run provider ambiguity/reconciliation tests with controlled mock outcomes.
- Do not activate production idempotency or migration.

## 11. Git and operational confirmations

- No Git mutation occurred.
- No secrets or `.env` values were inspected or printed.
- No SabiCrew files were inspected or modified.
- No real provider, Redis or PostgreSQL service was used.
- No production queue database or infrastructure was accessed.
- No Batch 1 or subsequent work package was started or authorized.
