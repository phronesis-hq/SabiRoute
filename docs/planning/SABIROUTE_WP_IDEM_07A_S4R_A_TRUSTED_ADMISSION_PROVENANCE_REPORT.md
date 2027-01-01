# WP-IDEM-07A-S4R-A — Trusted Admission Provenance Report

## 1. Outcome

**PARTIAL**

S4R-A removes the low-level ordinary/admission-origin fallback and introduces dedicated server-owned ordinary and admin admission methods. It does not establish independently trustworthy persisted provenance because `admission_origin` remains mutable plaintext SQLite text.

## 2. S4R-01 disposition

**OPEN — caller API fallback remediated; persisted origin trust unresolved**

Evidence:

- `QueueStore.enqueue()` no longer has an ordinary execution-scope default.
- `QueueStore.enqueue()` now requires `execution_scope`.
- It rejects ordinary and `admin_unkeyed` scope; these scopes require dedicated methods.
- `admission_origin` is no longer an enqueue argument.
- `enqueue_ordinary_completion()` sets `ordinary_completion_v1` internally.
- `enqueue_admin_job()` sets `admin_job_v1` internally.
- Missing scope and caller-supplied matching origin are rejected or raise named validation failures.

Remaining trust boundary:

- Direct SQLite mutation can change `execution_scope` and `admission_origin` together.
- No independent admission authority or snapshot/checksum binds the provenance fields.
- A direct writer with SQLite database access can therefore create a replay-eligible-looking row.

S4R-01 is not marked fixed because persisted origin is still not independently trustworthy.

## 3. Admission architecture

The trusted server-owned entry points are:

- `QueueStore.enqueue_ordinary_completion(...)`
- `QueueStore.enqueue_admin_job(...)`

Both are narrow methods that set the matching scope and origin internally. Public HTTP fields, headers and request metadata do not select origin.

Ordinary completion exhaustion admission uses `enqueue_ordinary_completion()`.

`JobFacade.submit()`:

- routes `ordinary` to `enqueue_ordinary_completion()`;
- routes `admin_unkeyed` to `enqueue_admin_job()`.

The generic `enqueue()` API:

- requires explicit scope;
- rejects ordinary and admin scopes;
- persists only explicit non-replayable/durable synthetic scope through existing architecture.

## 4. Complete caller audit

| Caller | Control/trust | Scope | Replay eligible | Protection |
|---|---|---|---|---|
| `maybe_queue()` in `queue/enqueue.py` | Server-side ordinary completion exhaustion classification | ordinary | Yes | Dedicated ordinary method; origin internal |
| `JobFacade.submit()` ordinary | Server-side facade scope parameter | ordinary | Yes | Dedicated ordinary method; caller cannot pass origin |
| `JobFacade.submit()` admin | HTTP admin route/facade | `admin_unkeyed` | Keyless admin only | Dedicated admin method; key metadata rejection |
| `/admin/jobs` | Admin-authenticated route | `admin_unkeyed` | Keyless admin only | Server passes explicit scope; dedicated facade method |
| CLI/scheduler | Operates existing queue rows | Existing scope/origin | Central gate | No admission origin construction |
| Tests/fixtures | Synthetic disposable SQLite | Explicit dedicated methods or durable generic scope | Only synthetic ordinary/admin expectations | Missing-scope and origin tests |
| Arbitrary direct SQLite writer | External/untrusted database boundary | Arbitrary | Could forge origin | Open residual risk; no independent authority |

No direct SQL insert was found outside `QueueStore` in the repository. Direct database mutation remains an external trust boundary.

## 5. Legacy behavior

No historical rows were modified or backfilled.

Additive `admission_origin` migration behavior remains:

- existing databases receive `admission_origin TEXT`;
- existing rows retain NULL origin;
- missing origin stays ineligible;
- no replay retroactively trusts historical ordinary rows.

## 6. Replay eligibility

The existing origin validation remains:

- missing origin is ineligible;
- unknown origin is ineligible;
- malformed scope/origin is ineligible;
- the replay gate remains PENDING-only;
- stranded `REPLAYING` remains non-recoverable.

The dedicated methods strengthen which application call paths can create ordinary/admin provenance. They do not establish independent proof against direct SQLite mutation.

## 7. Regression evidence

New focused tests cover:

- omitted `execution_scope` raises `TypeError`;
- low-level ordinary scope raises `trusted_admission_required`;
- `admission_origin` is not accepted as an argument;
- ordinary/admin dedicated admission behavior;
- legacy ordinary/NULL/unknown/malformed scope blocking.

Validation:

| Command | Exit | Result |
|---|---:|---|
| `./.venv/bin/python -m pytest -q tests/test_fs013_offline_queue.py tests/test_fs013_queue_http.py tests/test_p7_jobs_api.py tests/test_p7_job_model.py tests/test_p7_scheduler.py tests/test_p7_scheduler_wiring.py` | 0 | 123 passed |
| `./.venv/bin/python -m pytest -q tests/test_fs013_offline_queue.py tests/test_fs013_queue_http.py tests/test_p7_jobs_api.py tests/test_p7_job_model.py tests/test_p7_scheduler.py tests/test_p7_scheduler_wiring.py tests/test_pl12_t5_idempotency.py tests/test_fallback_injection.py tests/test_completions_freepool_and_stream.py tests/test_p5_hedge_race.py` | 0 | 161 passed |
| `./.venv/bin/python -m pytest -q --ignore=tests/test_harness_conformance_r2b.py` | 0 | 5549 passed, 13 skipped, 2 warnings |
| `./.venv/bin/ruff check src/sabiroute/queue/store.py src/sabiroute/queue/eligibility.py src/sabiroute/queue/enqueue.py src/sabiroute/queue/jobs.py tests/test_fs013_offline_queue.py tests/test_fs013_queue_http.py tests/test_p7_jobs_api.py tests/test_p7_scheduler_wiring.py` | 0 | All checks passed |
| `./.venv/bin/mypy src/sabiroute/queue/store.py src/sabiroute/queue/eligibility.py src/sabiroute/queue/enqueue.py src/sabiroute/queue/jobs.py` | 0 | No issues found |
| `uv lock --check` | 0 | Lock consistency passed |
| `git diff --check -- <S4R-A paths>` | 0 | No whitespace errors |

The 13 skips and 2 warnings are unchanged from prior evidence:

- 10 Redis tests skipped because `SABIROUTE_TEST_REDIS_URL` was unset;
- 1 registration-digest contract skip awaiting authorised ledger instantiation;
- 2 PostgreSQL tests skipped because the PG URL did not meet loopback requirements;
- warnings: runpy import and Starlette per-request cookie deprecation.

## 8. Remaining risks

- persisted origin is mutable SQLite text;
- direct SQL writers can forge origin/scope together;
- PostgreSQL replay authority remains outside S4R-A;
- provider ambiguity and retry remain outside scope;
- cross-process exactness remains unproved.

S4R-02 through S4R-08 remain unchanged.

## 9. Next dependency

S4R-B or a later independently authorized work package must establish an authority stronger than mutable SQLite origin text before S4R-01 can be closed.

No Batch 1 work was started or authorized.
