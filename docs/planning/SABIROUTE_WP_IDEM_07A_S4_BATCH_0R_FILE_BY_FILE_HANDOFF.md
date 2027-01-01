# WP-IDEM-07A-S4 Batch 0R — File-by-File Handoff

## 1. Scope and result

Strictly read-only independent adversarial review of S4 Batch 0 and S4R-A.

Final verdict: **PARTIAL — REMEDIATION REQUIRED**.

No source, test, configuration, migration, dependency or master-defect-register edit was made.

## 2. Repository state

- Initial/final branch: `main`
- Initial/final HEAD: `c961d9a3a70d5ab82a1c78ced8ed586f010cda33`
- Initial upstream state: `main...origin/main [ahead 1, behind 2]`
- Initial/final staged count: no staged entry added or removed by this review
- Pre-existing tracked and untracked dirty state preserved

Read-only Git commands:

- `git status --short --branch`
- `git rev-parse HEAD`
- `git branch --show-current`

No Git mutation was performed.

## 3. Files inspected

| Repository-relative path | Action | Purpose/findings | Status |
|---|---|---|---|
| `docs/planning/SABIROUTE_WP_IDEM_07A_S3R_QUARANTINE_SECURITY_AND_RECONCILIATION_SPEC.md` | Inspected | Governing replay, snapshot, PG and reconciliation requirements | No change |
| `docs/planning/SABIROUTE_WP_IDEM_07A_S3R_FILE_BY_FILE_HANDOFF.md` | Inspected | Prior repository/evidence accounting | No change |
| `docs/planning/SABIROUTE_WP_IDEM_07A_S4_BATCH_0_REPLAY_PREVENTION_REPORT.md` | Inspected | Batch 0 claims | No change |
| `docs/planning/SABIROUTE_WP_IDEM_07A_S4_BATCH_0_FILE_BY_FILE_HANDOFF.md` | Inspected | Batch 0 file/accounting claims | No change |
| `docs/planning/SABIROUTE_WP_IDEM_07A_S4_BATCH_0R_ADVERSARIAL_REVIEW.md` | Inspected and modified | Prior 0R evidence; replaced by this independent run | Updated |
| `docs/planning/SABIROUTE_WP_IDEM_07A_S4_BATCH_0R_FILE_BY_FILE_HANDOFF.md` | Inspected and modified | Prior 0R handoff; replaced by this independent run | Updated |
| `docs/planning/SABIROUTE_WP_IDEM_07A_S4R_A_TRUSTED_ADMISSION_PROVENANCE_REPORT.md` | Inspected | S4R-A implementation outcome | No change |
| `docs/planning/SABIROUTE_WP_IDEM_07A_S4R_A_FILE_BY_FILE_HANDOFF.md` | Inspected | S4R-A file/evidence accounting | No change |
| `src/sabiroute/queue/eligibility.py:26-62` | Inspected | Central origin/replay policy | No change |
| `src/sabiroute/queue/store.py:234-363` | Inspected | Dedicated scope/origin admission and explicit low-level rejection | No change |
| `src/sabiroute/queue/store.py:365-385` | Inspected | Purge | No change |
| `src/sabiroute/queue/store.py:480-510` | Inspected | Lifecycle transitions and resume | No change |
| `src/sabiroute/queue/store.py:531-590` | Inspected | Claim, replay, retry and outcome recording | No change |
| `src/sabiroute/queue/store.py:603-690` | Inspected | Serial drain, blocked and stranded rows | No change |
| `src/sabiroute/queue/enqueue.py:70-130` | Inspected | Ordinary completion exhaustion admission | No change |
| `src/sabiroute/queue/jobs.py:180-275` | Inspected | Ordinary/admin facade admission and metadata rejection | No change |
| `src/sabiroute/queue/jobs.py:286-310` | Inspected | Lifecycle facade | No change |
| `src/sabiroute/queue/__init__.py:1-40` | Inspected | Queue exports | No change |
| `src/sabiroute/queue/scheduler.py:70-129` | Inspected | Scheduler PENDING selection and arbitrary executor path | No change |
| `src/sabiroute/commands.py:350-410` | Inspected | CLI serial/concurrent drain composition | No change |
| `src/sabiroute/commands.py:506-588` | Inspected | Final replay/provider boundary and ordinary key forwarding | No change |
| `src/sabiroute/api/jobs_admin.py:150-190` | Inspected | `/admin/jobs` server scope and key rejection | No change |
| `src/sabiroute/api/completions.py` | Targeted search/inspection | Durable queue refusal and exhaustion admission | No change |
| `src/sabiroute/idempotency.py:304-429` | Inspected | PostgreSQL claim/replay authority | No change |
| `src/sabiroute/jobs/worker.py:70-120` | Inspected | Separate PostgreSQL batch worker | No change |
| `src/sabiroute/jobs/store.py` | Targeted inspection | Separate batch store | No change |
| `src/sabiroute/providers/litellm_client.py:64-122` | Inspected | Timeout, transport and HTTP provider boundary | No change |
| `src/sabiroute/providers/protocol.py:45-61` | Targeted inspection | Engine protocol/error boundary | No change |
| `tests/test_fs013_offline_queue.py:785-956` | Inspected/executed | Replay forwarding, origin, scope and purge | No change |
| `tests/test_fs013_offline_queue.py:427-468` | Inspected/executed | Synthetic replay failure/retry | No change |
| `tests/test_fs013_queue_http.py` | Inspected/executed | HTTP ordinary queue path | No change |
| `tests/test_p7_jobs_api.py:252-329` | Inspected/executed | Direct/scheduled admin replay and key metadata | No change |
| `tests/test_p7_job_model.py` | Inspected/executed | Facade/lifecycle behavior | No change |
| `tests/test_p7_scheduler.py` | Inspected/executed | Scheduler fake-executor behavior | No change |
| `tests/test_p7_scheduler_wiring.py:80-215` | Inspected/executed | CLI, pause and expiry behavior | No change |
| `tests/test_pl12_t5_idempotency.py` | Executed | Broader idempotency behavior | No change |
| `tests/test_fallback_injection.py` | Executed | Broader fallback behavior | No change |
| `tests/test_completions_freepool_and_stream.py` | Executed | Broader completion behavior | No change |
| `tests/test_p5_hedge_race.py` | Executed | Broader routing behavior | No change |
| `tests/test_phase12_persistence_redis.py` | Executed as full-suite discovery | Redis skips | No change |
| `tests/test_r3_real_service_controls.py` | Executed as full-suite discovery | Redis control skip | No change |
| `tests/test_rate_limit_redis.py` | Executed as full-suite discovery | Redis rate-limit skips | No change |
| `tests/test_r6_registration_digest_conformance.py:570` | Executed as full-suite discovery | Authorized-ledger contract skip | No change |
| `tests/test_wp_idem_06_postgres.py:27` | Executed as full-suite discovery | PG loopback-gated skips | No change |
| `tests/test_migrate.py::test_running_the_module_exits_with_the_main_return_code` | Executed | Runpy warning | No change |
| `tests/test_s2_tenant_scoped_keys.py::test_tenant_routes_absent_or_403_when_cloud_account_disabled` | Executed | Cookie deprecation warning | No change |
| `pyproject.toml` | Inspected | Ruff/mypy/pytest configuration | No change |
| `uv.lock` | Checked by `uv lock --check` | Lock consistency | No change |

## 6. Post-review remediation files

| Repository-relative path | Action | Exact remediation and associated tests |
|---|---|---|
| `src/sabiroute/commands.py` | Modified | `_replay_entry()` now fails ordinary replay closed without PG authority and rethrows timeout/transport/5xx ambiguity for quarantine; test: `test_fs013_offline_queue.py::test_ordinary_replay_is_fail_closed_without_pg_authority` |
| `src/sabiroute/queue/store.py` | Modified | `resume()` now uses an atomic PAUSED-to-PENDING guarded update; `drain_one()` preserves `REPLAYING` for `EngineError` outcome ambiguity; tests: `test_p7_job_model.py::test_resume_rejects_mutated_admission_origin`, `test_fs013_offline_queue.py::test_unknown_provider_outcome_is_quarantined` |
| `src/sabiroute/queue/scheduler.py` | Modified | `run_pending()` refuses PENDING rows without origin eligibility before executor invocation; test: `test_p7_scheduler.py::test_scheduler_rejects_mutated_provenance_before_executor` |
| `tests/test_fs013_offline_queue.py` | Modified | Ordinary replay now asserts zero provider invocation; synthetic unknown timeout is quarantined and no retry occurs |
| `tests/test_p7_jobs_api.py` | Modified | Synthetic admin provider failure now asserts `REPLAYING` and only one provider call |
| `tests/test_p7_job_model.py` | Modified | Added paused-row origin mutation resume rejection |
| `tests/test_p7_scheduler.py` | Modified | Added mutated-origin scheduler executor non-invocation regression |

## 7. Remediation validation

| Command | Exit | Result |
|---|---:|---|
| Focused queue/admin/scheduler | 0 | **125 passed** |
| Broader replay/idempotency selection | 0 | **164 passed** |
| Full suite excluding SabiCrew conformance | 0 | **5552 passed, 13 skipped, 2 warnings** |
| Relevant Ruff | 0 | All checks passed |
| Relevant mypy | 0 | No issues found |
| `git diff --check` | 0 | No whitespace errors |

The master defect register was not inspected or modified for this run.

## 4. Files not accessed

Not accessed:

- SabiCrew source/tests;
- `.env` or credential-bearing files;
- real historical SQLite queue databases;
- live PostgreSQL, Redis or provider services;
- provider credentials;
- container, image, volume or deployment configuration;
- unrelated pre-existing untracked user files.

No secret or credential value was read or printed.

## 5. Exact commands and results

| Command | Exit | Result |
|---|---:|---|
| `git status --short --branch` | 0 | Read-only state; `main...origin/main [ahead 1, behind 2]`; dirty pre-existing worktree |
| `git rev-parse HEAD` | 0 | `c961d9a3a70d5ab82a1c78ced8ed586f010cda33` |
| `git branch --show-current` | 0 | `main` |
| `./.venv/bin/python -m pytest -q tests/test_fs013_offline_queue.py tests/test_fs013_queue_http.py tests/test_p7_jobs_api.py tests/test_p7_job_model.py tests/test_p7_scheduler.py tests/test_p7_scheduler_wiring.py` | 0 | **123 passed** |
| `./.venv/bin/python -m pytest -q tests/test_fs013_offline_queue.py tests/test_fs013_queue_http.py tests/test_p7_jobs_api.py tests/test_p7_job_model.py tests/test_p7_scheduler.py tests/test_p7_scheduler_wiring.py tests/test_pl12_t5_idempotency.py tests/test_fallback_injection.py tests/test_completions_freepool_and_stream.py tests/test_p5_hedge_race.py` | 0 | **161 passed** |
| `./.venv/bin/python -m pytest -q --ignore=tests/test_harness_conformance_r2b.py` | 0 | **5549 passed, 13 skipped, 2 warnings** |
| `./.venv/bin/ruff check src/sabiroute/queue/store.py src/sabiroute/queue/eligibility.py src/sabiroute/queue/enqueue.py src/sabiroute/queue/jobs.py src/sabiroute/commands.py tests/test_fs013_offline_queue.py tests/test_fs013_queue_http.py tests/test_p7_jobs_api.py tests/test_p7_scheduler_wiring.py` | 0 | All checks passed |
| `./.venv/bin/mypy src/sabiroute/queue/store.py src/sabiroute/queue/eligibility.py src/sabiroute/queue/enqueue.py src/sabiroute/queue/jobs.py` | 0 | Success: no issues found |
| `git --no-pager diff --check` | 0 | No whitespace errors |
| `uv lock --check` | 0 | Lock consistency passed |

## 6. 119, 157 and 5545 reconciliation

- Historical 119 focus: not reproduced on current HEAD; current focus produced 123.
- Historical 157 broader: not reproduced on current HEAD; current broader selection produced 161.
- Historical 5545 full suite: not reproduced on current HEAD; current full suite produced 5549.

The 123/161/5549 selections overlap. The 5549 full suite contains the focused and broader selections and is not additive.

## 7. Skips and warnings

The 13 skips:

- 10 Redis tests: `SABIROUTE_TEST_REDIS_URL` unset;
- 1 registration-digest contract test: authorised ledger not instantiated;
- 2 PostgreSQL tests: loopback PG URL requirements not met.

The 2 warnings:

- `sabiroute.migrate` runpy warning;
- Starlette per-request cookie deprecation warning.

Skips/warnings provide no passing integration evidence.

## 8. Evidence and limitations

- Unit-test evidence: synthetic queue state, replay, fake executors and lifecycle.
- Static/code-flow evidence: origin mutation, PG omission, TOCTOU and alternate executor.
- Integration evidence: none for replay with PostgreSQL/Redis/provider.
- Concurrency evidence: none for exact-row mutation or cross-process replay.
- Production evidence: none.

No real queue database, provider, PostgreSQL, Redis or infrastructure operation was performed. No exactly-once or cross-process guarantee was established.

## 9. Operational confirmations

- no source/test/configuration/dependency/migration/defect-register edit;
- no SabiCrew access;
- no `.env`, secret or credential access;
- no provider call or live service operation;
- no container/image/volume/deployment change;
- no Git mutation;
- no Batch 1 work or authorization.
