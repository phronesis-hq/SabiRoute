# SabiRoute WP-IDEM-07A - Durable Idempotency Queue Replay Isolation

**Date:** 2026-12-29
**Work package:** WP-IDEM-07A
**Authorization:** Owner-approved bounded implementation batch
**Starting/ending HEAD:** `c961d9a3a70d5ab82a1c78ced8ed586f010cda33`
**Starting/ending branch:** `main`

## 1. Executive summary

**IMPLEMENTED AND VERIFIED** for the in-scope queue replay isolation criteria.

The implementation now prevents a PostgreSQL-durable chat operation from being
admitted to the independent SQLite queue or replayed by queue drain/direct
replay. The internal gate uses explicit durable claim state, not the presence
of the client `Idempotency-Key` header.

Verified by:

- 49 focused queue tests passed;
- 103 relevant queue/completion/idempotency/hedge tests passed;
- 5517 repository tests passed with the SabiCrew conformance boundary excluded;
- Ruff passed on all changed source and test files;
- mypy passed on changed source files;
- `git diff --check` passed.

Production activation was not performed. Provider exactly-once execution is
not guaranteed.

## 2. Original defect and root cause

IDEM-06R-01 identified an alternate replay path:

1. A key-bearing request could claim a PostgreSQL durable operation.
2. Provider exhaustion or ambiguity could reach `_queue_exhausted_request()`.
3. The queue eligibility check recognized only ordinary queue facts.
4. The queue could persist the request and receipt.
5. Queue drain or direct replay called the LiteLLM engine without consulting
   the PostgreSQL operation.

The queue therefore could provide an independent second execution boundary
after the durable execution-start marker.

## 3. Remediation

### 3.1 Explicit durable admission guard

The completion exhaustion call now derives `durable_idempotent` only from the
server-side `idem_claim` entry. It passes that internal value to
`_queue_exhausted_request()`.

`_queue_exhausted_request()` returns the stable refusal
`durable_idempotent_not_queueable` before creating or persisting a queue
entry.

`maybe_queue()` also defensively accepts `durable_idempotent=True` and refuses
before counting or enqueuing. This is a separate public queue-helper guard,
not a client-header inference.

### 3.2 Internal execution scope

SQLite queue entries now carry `execution_scope`:

- `ordinary`: safe out-of-scope queue behavior;
- `durable`: explicitly marked durable entries are never replayable;
- `NULL`: legacy/unclassified entries fail closed.

New ordinary queue entries created by `maybe_queue()` use the ordinary scope.
The SQLite schema is additive and existing rows receive `NULL` because no
existing table column is present.

### 3.3 Bulk drain protection

Bulk `drain()` and `drain_one()` reject entries whose scope is not
`ordinary`. They mark the entry failed and never invoke the executor.
Stranded `REPLAYING` durable or unclassified entries are not recovered.

### 3.4 Direct replay protection

`_replay_entry()` rejects entries unless `execution_scope == "ordinary"`.
Malformed objects and entries with no scope return `False` before provider
engine construction or invocation.

## 4. Before and after behavior

| Scenario | Before | After |
|---|---|---|
| Durable exhaustion | Could receive a queue receipt | Returns durable queue refusal, no record |
| Idempotency header alone | Header could appear eligible | Header alone does not set durable status |
| Committed invocation marker | Independent queue remained possible | Durable claim is propagated and queue is refused |
| UNKNOWN | Independent queue could still replay | No queue admission |
| RECONCILIATION_REQUIRED | Independent queue could still replay | No queue admission |
| Durable entry at drain | Executor could be called | Executor not called; entry marked failed |
| Direct replay | Provider engine could run | Durable/unclassified entry returns false |
| Malformed legacy entry | Scope unknown | Fail closed |
| Ordinary/headerless out-of-scope request | Existing queue behavior | Ordinary queue behavior remains |

## 5. Queue paths examined

Inspected and protected:

- authenticated completion exhaustion;
- `_queue_exhausted_request()`;
- `maybe_queue()`;
- `QueueStore.enqueue()`;
- `QueueStore.drain_one()`;
- `QueueStore.drain()`;
- stranded `REPLAYING` recovery;
- `_replay_entry()`;
- CLI drain and scheduled drain call sites.

The only source queue admission caller found was
`src/sabiroute/api/completions.py`. No separate application entry point was
found that creates queue entries through `maybe_queue()`.

## 6. Security and correctness review

1. **Alternate completion route:** every exhaustion call now receives
   `durable_idempotent` from `idem_claim`.
2. **Execution marker bypass:** marker/claim state is sufficient to refuse
   queue admission.
3. **Pre-existing queue entry bypass:** bulk/direct replay both reject scopes
   other than ordinary.
4. **Direct replay bypass:** `_replay_entry()` has an independent scope check.
5. **Caller manipulation:** no request field or header changes the
   server-derived durable claim.
6. **Unresolved retry:** unresolved operations remain outside queue admission.
7. **Ordinary behavior:** ordinary entries use `execution_scope="ordinary"` and
   retain existing replay behavior.
8. **Other entry points:** direct `QueueStore` execution paths also enforce the
   scope; no other application admission caller was found.

## 7. Regression results

Added coverage for:

- durable request is rejected before queue persistence;
- header presence alone does not mark a request durable;
- durable entry drain invokes zero executors;
- unclassified legacy entry drain invokes zero executors;
- direct replay rejects durable/unclassified entries;
- ordinary direct replay remains successful.

Focused result: **49 passed**.

Relevant broader result:
**103 passed** across queue, HTTP queue, schedulers, jobs, idempotency and
hedge suites.

Full result excluding SabiCrew:
**5517 passed, 13 skipped, 2 warnings**.

## 8. Validation commands

- `./.venv/bin/python -m pytest -q tests/test_fs013_offline_queue.py tests/test_fs013_queue_http.py`
  - exit 0, 49 passed.
- broader queue/completion/idempotency/hedge suite
  - exit 0, 103 passed.
- `./.venv/bin/python -m ruff check ...changed files...`
  - exit 0.
- `./.venv/bin/python -m mypy ...changed source files...`
  - exit 0.
- `git diff --check ...changed source/test files...`
  - exit 0.
- `./.venv/bin/python -m pytest -q --ignore=tests/test_harness_conformance_r2b.py`
  - exit 0, 5517 passed, 13 skipped, 2 warnings.

## 9. Known limitations

- Provider exactly-once remains unverified.
- Provider reconciliation and ambiguous outcome classification remain separate
  workstreams.
- IDEM-06R-02 activation key mismatch and IDEM-06R-03 readiness were not
  changed.
- IDEM-06R-04 provider error classification was not changed.
- The full suite's PostgreSQL tests were skipped because no disposable
  `SABIROUTE_TEST_PG_URL` was set for that run.
- Redis integration tests were skipped because
  `SABIROUTE_TEST_REDIS_URL` was unset.

## 10. Defect disposition

Recommended disposition for IDEM-06R-01:

**REMEDIATED - independent durable queue replay is blocked.**

PostgreSQL durability, provider reconciliation, production activation and
provider exactly-once remain open and are not claimed by this batch.
