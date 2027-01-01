# WP-IDEM-07A-S4 Batch 0 — File-by-File Handoff

## 1. Scope and result

This run implemented WP-IDEM-07A-S4 Batch 0 replay prevention only. It did not implement Batch 1–6, snapshots, quarantine tables, reconciliation, disposal or PostgreSQL activation.

Final implementation result: **COMPLETE** for SQLite replay prevention if final validation remains passing.

## 2. Initial and final repository state

- Initial/final branch: `main`.
- Initial/final HEAD: `c961d9a3a70d5ab82a1c78ced8ed586f010cda33`.
- Initial upstream state: `main...origin/main [ahead 1, behind 2]`.
- Initial staged count: 0.
- Initial register SHA-256: `2bc2c5446c7d453ef55d2d18d2a703b5fb1e83f820b559e5634f10c99192b8d3`.
- Initial S4 report targets: absent.
- Final staged count: 0.
- No commit, branch/ref, index, push, fetch, pull, merge, rebase, reset, checkout, cherry-pick, stash, clean or history operation occurred.

The working tree was already dirty and remains dirty. Pre-existing modifications and untracked paths were preserved.

## 3. Files inspected

| Repository-relative path | Action | Purpose/findings | Status |
|---|---|---|---|
| `docs/planning/SABIROUTE_WP_IDEM_07A_S3R_QUARANTINE_SECURITY_AND_RECONCILIATION_SPEC.md` | Inspected | Governing S3R replay, snapshot and Batch 0 requirements | No change |
| `docs/planning/SABIROUTE_WP_IDEM_07A_S3R_FILE_BY_FILE_HANDOFF.md` | Inspected | S3R repository/evidence baseline | No change |
| `docs/planning/SABIROUTE_WP_IDEM_07A_S3_LEGACY_QUEUE_QUARANTINE_IMPLEMENTATION_PLAN.md` | Inspected | Previous batch architecture | No change |
| `docs/planning/SABIROUTE_WP_IDEM_07A_S2_LEGACY_QUEUE_CLASSIFICATION_AND_QUARANTINE_DESIGN.md` | Inspected | Historical provenance limitations | No change |
| `docs/planning/SABIROUTE_WP_IDEM_07A_S1_ADMIN_JOB_REPLAY_CONTAINMENT_REPORT.md` | Inspected | Existing admin key containment | No change |
| `docs/planning/SABIROUTE_WP00_MASTER_DEFECT_REGISTER.md` | Inspected and modified surgically | IDEM finding dispositions | Only IDEM-06R-01, IDEM-07AR-01 and IDEM-07AR-02 were changed |
| `src/sabiroute/queue/store.py` | Inspected and modified | Schema, enqueue, purge, lifecycle, drain and claim behavior | Added origin provenance and central replay gate |
| `src/sabiroute/queue/eligibility.py` | Inspected and modified | Existing queue eligibility module | Added centralized replay/origin policy |
| `src/sabiroute/queue/enqueue.py` | Inspected and modified | Completion exhaustion queue writer | Added ordinary origin classification |
| `src/sabiroute/queue/jobs.py` | Inspected and modified | Job facade and replay scope | Added scope-matched origin classification |
| `src/sabiroute/queue/__init__.py` | Inspected and modified | Queue package exports | Exported centralized replay functions |
| `src/sabiroute/api/jobs_admin.py` | Inspected | Admin route and key rejection | No change |
| `src/sabiroute/api/completions.py` | Inspected, targeted search | Durable queue refusal and exhaustion path | No change |
| `src/sabiroute/commands.py` | Inspected and modified | Direct, serial and concurrent replay; purge | Added final `_replay_entry()` eligibility check |
| `src/sabiroute/queue/scheduler.py` | Inspected | Concurrent scheduler executor selection | No change |
| `src/sabiroute/jobs/store.py` | Inspected | Separate PostgreSQL batch-job store | No change |
| `src/sabiroute/jobs/worker.py` | Inspected | Separate chat pipeline worker | No change |
| `src/sabiroute/idempotency.py` | Inspected, targeted search | PostgreSQL authority implementation | No change |
| `src/sabiroute/security/store.py` | Inspected, targeted search | Idempotency schema/activation state | No change |
| `src/sabiroute/migrate.py` | Inspected | Activation boundary | No change |
| `tests/test_fs013_offline_queue.py` | Inspected and modified | Queue/purge/direct/stranded replay coverage | Added Batch 0 focused regressions |
| `tests/test_fs013_queue_http.py` | Inspected | Ordinary HTTP queue path | No change |
| `tests/test_p7_jobs_api.py` | Inspected and tested | Admin/direct/scheduled replay | No change |
| `tests/test_p7_job_model.py` | Inspected and tested | Job lifecycle and retry | No change |
| `tests/test_p7_scheduler.py` | Inspected and tested | Scheduler behavior | No change |
| `tests/test_p7_scheduler_wiring.py` | Inspected and tested | Concurrent CLI drain | No change |
| `tests/test_pl12_t5_idempotency.py` | Inspected and tested | Idempotency behavior | No change |
| `tests/test_fallback_injection.py` | Inspected and tested | Provider fallback behavior | No change |
| `tests/test_completions_freepool_and_stream.py` | Inspected and tested | Chat/free-pool behavior | No change |
| `tests/test_p5_hedge_race.py` | Inspected and tested | Hedge/routing behavior | No change |
| `pyproject.toml` | Inspected | Python/tool configuration | No change |
| `uv.lock` | Inspected via lock check | Dependency lock consistency | No change |

## 4. Files created

| Repository-relative path | Action | Purpose | Status |
|---|---|---|---|
| `docs/planning/SABIROUTE_WP_IDEM_07A_S4_BATCH_0_REPLAY_PREVENTION_REPORT.md` | Created | Batch 0 implementation and evidence report | Created |
| `docs/planning/SABIROUTE_WP_IDEM_07A_S4_BATCH_0_FILE_BY_FILE_HANDOFF.md` | Created | This standalone handoff | Created |

## 5. Exact implementation changes

### `src/sabiroute/queue/eligibility.py`

- Added origin constants:
  - `ordinary_completion_v1`
  - `admin_job_v1`
- Added `is_origin_provenance_eligible()`.
- Added `is_replay_eligible()` for PENDING state, scope/origin pairing, expiry and scope replayability.

### `src/sabiroute/queue/store.py`

- Added additive `admission_origin TEXT` column and `_row()` parsing.
- Added origin validation/pairing during enqueue.
- Server-fills origin when omitted, but mismatched explicit origin is refused.
- Updated `purge()` to preserve ambiguous and `REPLAYING` records.
- Updated `resume()` to refuse provenance-ambiguous paused rows.
- Updated `drain_one()` to re-read and claim under `BEGIN IMMEDIATE`.
- Updated `drain()` to block without state rewrites and stop stranded `REPLAYING` recovery.
- Passed a PENDING-shaped dataclass to provider executors after the local claim.

### `src/sabiroute/queue/enqueue.py`

- New ordinary completion queue entries carry `ordinary_completion_v1`.

### `src/sabiroute/queue/jobs.py`

- Ordinary facade jobs carry `ordinary_completion_v1`.
- Admin facade jobs carry `admin_job_v1`.

### `src/sabiroute/commands.py`

- `_replay_entry()` calls the shared eligibility predicate before body parsing or engine construction.

### `tests/test_fs013_offline_queue.py`

- Added historical ordinary, unknown/malformed/durable, stranded REPLAYING and purge-preservation regressions.
- Updated old FAILED/recovery assertions to the fail-closed preservation behavior.

### Master defect register

- Updated only IDEM-06R-01, IDEM-07AR-01 and IDEM-07AR-02 status/corrective/evidence text.
- No other register row or unrelated text was intentionally changed.

## 6. Test and validation commands

| Command | Exit | Result |
|---|---:|---|
| `./.venv/bin/python -m pytest -q tests/test_fs013_offline_queue.py tests/test_fs013_queue_http.py tests/test_p7_jobs_api.py tests/test_p7_job_model.py tests/test_p7_scheduler.py tests/test_p7_scheduler_wiring.py` | 0 | 119 passed |
| `./.venv/bin/python -m pytest -q tests/test_fs013_offline_queue.py tests/test_fs013_queue_http.py tests/test_p7_jobs_api.py tests/test_p7_job_model.py tests/test_p7_scheduler.py tests/test_p7_scheduler_wiring.py tests/test_pl12_t5_idempotency.py tests/test_fallback_injection.py tests/test_completions_freepool_and_stream.py tests/test_p5_hedge_race.py` | 0 | 157 passed |
| `./.venv/bin/ruff check src/sabiroute/queue/eligibility.py src/sabiroute/queue/store.py src/sabiroute/queue/enqueue.py src/sabiroute/queue/jobs.py src/sabiroute/commands.py tests/test_fs013_offline_queue.py` | 0 | All checks passed after import ordering fix |
| `./.venv/bin/mypy src/sabiroute/queue/eligibility.py src/sabiroute/queue/store.py src/sabiroute/queue/enqueue.py src/sabiroute/queue/jobs.py src/sabiroute/commands.py` | 0 | No issues found |
| `uv lock --check` | 0 | Lock consistency passed |
| `git diff --check -- <changed source/test/register paths>` | 0 | No whitespace errors |
| `./.venv/bin/python -m pytest -q --ignore=tests/test_harness_conformance_r2b.py` | 0 | 5545 passed, 13 skipped, 2 warnings in 265.38s |

The 13 full-suite skips were:

- five Redis persistence tests in `tests/test_phase12_persistence_redis.py`;
- one Redis control test in `tests/test_r3_real_service_controls.py`;
- four Redis rate-limit tests in `tests/test_rate_limit_redis.py`;
- one authorised-ledger contract test in `tests/test_r6_registration_digest_conformance.py`;
- two PostgreSQL tests in `tests/test_wp_idem_06_postgres.py`.

The two warnings were the `sabiroute.migrate` runpy import warning and the Starlette per-request cookie deprecation warning.

No PostgreSQL or Redis integration tests were intentionally enabled. No live provider call or real queue operation was performed.

## 7. Defect traceability

| ID | Batch 0 disposition |
|---|---|
| `IDEM-06R-01` | PARTIAL — SQLite replay is fail closed for untrusted and ambiguous records; PostgreSQL authority and exactly-once remain open |
| `IDEM-07AR-01` | PARTIAL — historical ordinary replay is blocked by missing/mismatched origin; no snapshot or reconciliation exists |
| `IDEM-07AR-02` | PARTIAL — NULL/unknown drain and purge state loss is blocked; real legacy quarantine remains future work |
| `S2-F-01` | OPEN — no historical origin evidence |
| `S2-F-02` | OPEN — no provider/lease outcome reconciliation |
| `S2-F-03` | OPEN — real legacy data was not available or mutated |
| `S2-F-04` | OPEN — purge protection exists, but real historical evidence remains outside scope |

## 8. Operational confirmations

- No prohibited Git operation occurred.
- No commit, staging, ref, branch or history operation occurred.
- No SabiCrew file or implementation was inspected or modified.
- No `.env` or credential value was read or printed.
- No live provider was contacted.
- No real historical queue database was read or changed.
- No production migration or idempotency activation was performed.
- No container or infrastructure state was changed.

## 9. Remaining risks and Batch 1 readiness

Remaining risks are historical provenance, real SQLite migration behavior, PostgreSQL authority, provider outcome reconciliation and exactly-once evidence.

Batch 1 is conditionally ready only after owner review of Batch 0 evidence. This handoff does not authorize Batch 1.
