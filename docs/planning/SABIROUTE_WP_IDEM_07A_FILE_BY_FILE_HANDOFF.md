# SabiRoute WP-IDEM-07A - File-by-File Handoff

**Date:** 2026-12-29
**Work package:** WP-IDEM-07A queue replay isolation
**Mode:** Implementation

## 1. Repository state

Initial/final branch: `main`

Initial/final HEAD: `c961d9a3a70d5ab82a1c78ced8ed586f010cda33`

Tracking: `main...origin/main [ahead 1, behind 2]`

No Git publication or mutation occurred. No commit, branch, ref, index,
publication, push, fetch or pull action was performed.

Pre-existing tracked modifications and untracked files were preserved.

## 2. Files modified

| Repository-relative path | Classification | Pre-existing? | Purpose/findings | Exact changes | Validation |
|---|---|---|---|---|---|
| `src/sabiroute/api/completions.py` | modified | Yes | Durable exhaustion queue admission | Added explicit `durable_idempotent` propagation to `_queue_exhausted_request()` and a guard before queue persistence | 49 focused and 103 broader tests passed |
| `src/sabiroute/queue/enqueue.py` | modified | No known prior diff | Queue admission helper | Added defensive `durable_idempotent` argument and `durable_idempotent_not_queueable` refusal | 49 focused tests passed |
| `src/sabiroute/queue/store.py` | modified | Yes | SQLite queue storage and drain | Added additive `execution_scope` column/field, ordinary/durable scope constants, migration, drain-one guard, bulk-drain guards and unclassified fail-close behavior | 49 focused and 103 broader tests passed |
| `src/sabiroute/commands.py` | modified | Yes | Direct queue replay | `_replay_entry()` now returns false unless execution scope is `ordinary`, before provider engine invocation | 49 focused tests passed |
| `tests/test_fs013_offline_queue.py` | modified | Yes | Queue unit regressions | Added durable admission, durable drain, unclassified drain and direct replay tests | 49 focused tests passed |
| `tests/test_fs013_queue_http.py` | modified | Yes | HTTP exhaustion boundary regression | Added durable exhaustion unit/HTTP-boundary test proving header presence alone is insufficient | 49 focused tests passed |
| `docs/planning/SABIROUTE_WP00_MASTER_DEFECT_REGISTER.md` | modified | Yes | Defect disposition | IDEM-06R-01 changed to confirmed-and-remediated; other defect IDs unchanged | Direct Markdown inspection |

## 3. Files created

| Repository-relative path | Classification | Purpose | Final status |
|---|---|---|---|
| `docs/planning/SABIROUTE_WP_IDEM_07A_QUEUE_REPLAY_ISOLATION_IMPLEMENTATION_REPORT.md` | created | Implementation evidence and limitations | created |
| `docs/planning/SABIROUTE_WP_IDEM_07A_FILE_BY_FILE_HANDOFF.md` | created | Complete file accounting | created |

## 4. Files inspected only

| Repository-relative path | Classification | Purpose/findings |
|---|---|---|
| `docs/planning/SABIROUTE_WP_IDEM_06R_IMPLEMENTATION_EVIDENCE_AUDIT.md` | inspected | Confirmed defect and exact remediation boundary |
| `docs/planning/SABIROUTE_WP_IDEM_06R_REMEDIATION_PLAN.md` | inspected | Safe implementation batch and stop boundaries |
| `docs/planning/SABIROUTE_WP_IDEM_06R_REMEDIATION_PLAN_FILE_BY_FILE_HANDOFF.md` | inspected | Prior planning handoff |
| `src/sabiroute/queue/eligibility.py` | inspected | Ordinary queue eligibility unchanged |
| `src/sabiroute/idempotency.py` | inspected | Durable claim and execution marker understood; activation excluded |
| `src/sabiroute/providers/litellm_client.py` | inspected | Error classification unchanged; IDEM-06R-04 excluded |
| `src/sabiroute/api/health.py` | inspected | Readiness unchanged; IDEM-06R-03 excluded |
| `src/sabiroute/migrate.py` | inspected | Activation unchanged; IDEM-06R-02 excluded |
| `src/sabiroute/routing/hedge_race.py` | inspected | Existing hedge guard unchanged |
| `tests/test_p7_job_model.py` | inspected | QueueStore direct usage remains ordinary |
| `tests/test_p7_scheduler.py` | inspected | Scheduler drain behavior remains compatible |
| `tests/test_p7_scheduler_wiring.py` | inspected | CLI/scheduled drain call path uses `_replay_entry` guard |
| `tests/test_pl12_t5_idempotency.py` | inspected/tested | Durable idempotency behavior; broader suite passed |
| `tests/test_p5_hedge_race.py` | inspected/tested | Hedge behavior; broader suite passed |
| `tests/test_harness_conformance_r2b.py` | not inspected/tested | Explicit SabiCrew boundary |

## 5. Validation commands

| Command | Exit code | Result |
|---|---:|---|
| `./.venv/bin/python -m compileall -q src/sabiroute/queue src/sabiroute/api/completions.py src/sabiroute/commands.py tests/test_fs013_offline_queue.py tests/test_fs013_queue_http.py` | 0 | no syntax errors |
| `./.venv/bin/python -m pytest -q tests/test_fs013_offline_queue.py tests/test_fs013_queue_http.py` | 0 | 49 passed |
| broader queue/completion/idempotency/hedge suite | 0 | 103 passed |
| `./.venv/bin/python -m ruff check ...changed files...` | 0 | all checks passed |
| `./.venv/bin/python -m mypy ...changed source files...` | 0 | no issues |
| `git diff --check ...changed source/test files...` | 0 | clean |
| `./.venv/bin/python -m pytest -q --ignore=tests/test_harness_conformance_r2b.py` | 0 | 5517 passed, 13 skipped, 2 warnings |

## 6. Limitations

No live provider or production database was used.

No disposable PostgreSQL test was rerun in the full-suite run because
`SABIROUTE_TEST_PG_URL` was unset; the two WP-IDEM PostgreSQL tests were
skipped in that run.

Redis integration tests were skipped because
`SABIROUTE_TEST_REDIS_URL` was unset.

The excluded SabiCrew conformance test was not inspected or run.
