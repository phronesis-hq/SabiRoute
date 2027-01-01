# WP-IDEM-07A-S4R-A — File-by-File Handoff

## 1. Scope and result

S4R-A removed the low-level ordinary scope/admission-origin fallback and added dedicated ordinary/admin server-admission methods. It did not add PG authority, snapshot/quarantine, provider reconciliation or Batch 1 functionality.

Final verdict: **PARTIAL**.

## 2. Initial and final repository state

- Initial/final branch: `main`.
- Initial/final HEAD: `c961d9a3a70d5ab82a1c78ced8ed586f010cda33`.
- Initial/final upstream state: `main...origin/main [ahead 1, behind 2]`.
- Initial staged count: 0.
- Initial register SHA-256: `62a861b9a1249d9f6407e40d2ca47b2cbc1be7abc52333902dd77c25c86053ab`.
- Initial S4R-A report targets: absent.
- Final staged count: 0.
- No commit, branch/ref, index, push, fetch, pull, merge, rebase, reset, checkout, cherry-pick, stash, clean or history operation occurred.

Pre-existing tracked and untracked work was preserved.

## 3. Files inspected

| Repository-relative path | Action | Purpose/findings |
|---|---|---|
| `docs/planning/SABIROUTE_WP_IDEM_07A_S3R_QUARANTINE_SECURITY_AND_RECONCILIATION_SPEC.md` | Inspected | Governing replay and provenance rules |
| `docs/planning/SABIROUTE_WP_IDEM_07A_S4_BATCH_0_REPLAY_PREVENTION_REPORT.md` | Inspected | Batch 0 baseline |
| `docs/planning/SABIROUTE_WP_IDEM_07A_S4_BATCH_0_FILE_BY_FILE_HANDOFF.md` | Inspected | Batch 0 file accounting |
| `docs/planning/SABIROUTE_WP_IDEM_07A_S4_BATCH_0R_ADVERSARIAL_REVIEW.md` | Inspected | S4R-01 finding and required remediation |
| `docs/planning/SABIROUTE_WP_IDEM_07A_S4_BATCH_0R_FILE_BY_FILE_HANDOFF.md` | Inspected | 0R repository and evidence limits |
| `src/sabiroute/queue/store.py` | Inspected and modified | Removed implicit scope/origin fallback; added dedicated admission methods |
| `src/sabiroute/queue/eligibility.py` | Inspected; no change | Replay/origin validation remains existing |
| `src/sabiroute/queue/enqueue.py` | Inspected and modified | Ordinary completion uses dedicated admission |
| `src/sabiroute/queue/jobs.py` | Inspected and modified | Facade uses dedicated ordinary/admin admission |
| `src/sabiroute/api/jobs_admin.py` | Inspected | Server passes explicit admin scope |
| `src/sabiroute/queue/scheduler.py` | Inspected | No admission origin construction |
| `src/sabiroute/commands.py` | Inspected | Existing replay boundary unchanged |
| `src/sabiroute/jobs/worker.py` | Inspected | Separate PostgreSQL batch worker is outside scope |
| `src/sabiroute/jobs/store.py` | Inspected | Separate PostgreSQL batch store outside scope |
| `tests/test_fs013_offline_queue.py` | Inspected and modified | Added missing scope, ordinary scope and origin regressions |
| `tests/test_fs013_queue_http.py` | Inspected and modified | Updated ordinary fixture |
| `tests/test_p7_jobs_api.py` | Inspected and modified | Updated admin fixture to dedicated method |
| `tests/test_p7_job_model.py` | Inspected | Existing facade ordinary/admin call coverage |
| `tests/test_p7_scheduler.py` | Inspected | Existing scheduler ordinary facade coverage |
| `tests/test_p7_scheduler_wiring.py` | Inspected and modified | Updated scheduler fixtures and removed unused import |
| `tests/test_pl12_t5_idempotency.py` | Inspected and tested | Relevant idempotency suite |
| `tests/test_fallback_injection.py` | Inspected and tested | Broader replay/fallback suite |
| `tests/test_completions_freepool_and_stream.py` | Inspected and tested | Broader completion suite |
| `tests/test_p5_hedge_race.py` | Inspected and tested | Broader routing suite |
| `pyproject.toml` | Inspected | Tool configuration context |
| `uv.lock` | Inspected via `uv lock --check` | No dependency change |

## 4. Files modified

| Repository-relative path | Action | Exact changes |
|---|---|---|
| `src/sabiroute/queue/store.py` | Modified | Removed ordinary default and origin parameter; generic enqueue requires explicit scope and rejects ordinary/admin; added dedicated ordinary/admin methods |
| `src/sabiroute/queue/enqueue.py` | Modified | Ordinary completion now uses dedicated admission |
| `src/sabiroute/queue/jobs.py` | Modified | Ordinary/admin facade now routes to dedicated admission methods |
| `tests/test_fs013_offline_queue.py` | Modified | Updated ordinary fixtures and added provenance-fallback regressions |
| `tests/test_fs013_queue_http.py` | Modified | Updated ordinary fixture |
| `tests/test_p7_jobs_api.py` | Modified | Updated synthetic admin fixture |
| `tests/test_p7_scheduler_wiring.py` | Modified | Updated ordinary/admin fixtures and removed unused import |
| `docs/planning/SABIROUTE_WP00_MASTER_DEFECT_REGISTER.md` | Modified surgically | Added S4R-01 disposition; no other row intentionally changed |

## 5. Files created

| Repository-relative path | Action | Status |
|---|---|---|
| `docs/planning/SABIROUTE_WP_IDEM_07A_S4R_A_TRUSTED_ADMISSION_PROVENANCE_REPORT.md` | Created | Validated |
| `docs/planning/SABIROUTE_WP_IDEM_07A_S4R_A_FILE_BY_FILE_HANDOFF.md` | Created | Validated |

## 6. Exact validation commands

| Command | Exit | Result |
|---|---:|---|
| `./.venv/bin/python -m pytest -q tests/test_fs013_offline_queue.py tests/test_fs013_queue_http.py tests/test_p7_jobs_api.py tests/test_p7_job_model.py tests/test_p7_scheduler.py tests/test_p7_scheduler_wiring.py` | 0 | 123 passed |
| `./.venv/bin/python -m pytest -q tests/test_fs013_offline_queue.py tests/test_fs013_queue_http.py tests/test_p7_jobs_api.py tests/test_p7_job_model.py tests/test_p7_scheduler.py tests/test_p7_scheduler_wiring.py tests/test_pl12_t5_idempotency.py tests/test_fallback_injection.py tests/test_completions_freepool_and_stream.py tests/test_p5_hedge_race.py` | 0 | 161 passed |
| `./.venv/bin/python -m pytest -q --ignore=tests/test_harness_conformance_r2b.py` | 0 | 5549 passed, 13 skipped, 2 warnings |
| `./.venv/bin/ruff check <changed source/test files>` | 0 | All checks passed |
| `./.venv/bin/mypy <changed queue modules>` | 0 | No issues found |
| `uv lock --check` | 0 | Lock consistency passed |
| `git diff --check -- <S4R-A source/test/register paths>` | 0 | No whitespace errors |

The 13 skips remain:

- 10 Redis tests;
- 1 authorised-ledger contract test;
- 2 PostgreSQL tests.

Warnings remain:

- runpy `sabiroute.migrate` warning;
- Starlette per-request cookie deprecation.

## 7. Defect traceability

- `S4R-01`: OPEN — low-level caller fallback removed, but mutable persisted origin trust is unresolved.
- `S4R-02`: unchanged;
- `S4R-03`: unchanged;
- `S4R-04`: unchanged;
- `S4R-05`: unchanged;
- `S4R-06`: unchanged;
- `S4R-07`: unchanged;
- `S4R-08`: unchanged.

`IDEM-06R-01`, `IDEM-07AR-01`, `IDEM-07AR-02` and `S2-F-01` through `S2-F-04` were not changed beyond the earlier S4R-A register context.

## 8. Operational confirmations

- no prohibited Git operation;
- no source outside the bounded S4R-A files;
- no SabiCrew access;
- no `.env`, credential or secret access;
- no real queue database access;
- no provider call;
- no PostgreSQL/Redis/live infrastructure operation;
- no Batch 1 or other remediation package started.
