# WP-IDEM-07A-S1 — Admin Job Queue Replay Containment Report

## Verdict

**PARTIALLY CLOSED.** New admin job submissions cannot carry provider
idempotency metadata into the SQLite queue. They receive the explicit
`admin_unkeyed` execution scope, and direct plus scheduled replay rejects
stored admin key metadata before provider invocation.

The historical bypass is not fully closed: a pre-existing admin job may have
`execution_scope="ordinary"`, the same value as a legitimate ordinary queue
entry. The current row fields do not identify its origin. Ordinary entries
remain replayable and `_replay_entry()` forwards their stored key, so a
historical admin row could still invoke LiteLLM without PostgreSQL authority.
No safe historical-row migration or reclassification was authorized in S1.

No exactly-once external provider guarantee, PostgreSQL integration result,
cross-process protection, or production activation is claimed.

## Finding and bounded decision

WP-IDEM-07A-R confirmed that the admin HTTP route and `JobFacade.submit()`
could create an ordinary-scoped SQLite row from a client key and replay it
directly through LiteLLM without consulting PostgreSQL. S1 uses the existing
SQLite `execution_scope` field; it adds no schema or distributed-queue
protocol.

The server classifies admin jobs as `admin_unkeyed`. Any supplied
`idempotency_key`—including an explicitly supplied null field—an
`Idempotency-Key` request header, a body key, or that header in `extra_headers`
is rejected rather than downgraded. Malformed or ambiguous `extra_headers`
are rejected. These refusals occur before queue persistence and do not consult
or fall back from PostgreSQL.

Keyless admin jobs remain supported. The facade generates a fresh internal
`admin-job-<uuid>` SQLite key for queue uniqueness, hides it from the API job
view, and replay does not forward it to the provider. Separate keyless HTTP
submissions are not idempotent with one another.

Ordinary completion queue admission remains explicitly `ordinary`, and its
existing out-of-scope behavior is preserved. The low-level
`QueueStore.enqueue()` default remains for compatibility; the security-sensitive
admin facade now requires an explicit execution scope.

## Replay path findings

| Path | Guard and evidence | Result |
|---|---|---|
| Direct `_replay_entry()` | Rejects unknown scopes and malformed/key-bearing metadata for `admin_unkeyed`; does not forward the internal key. Focused direct-replay tests assert zero provider calls. | New admin rows fail closed. Existing `ordinary` rows remain replayable. |
| Serial queue drain | `QueueStore.drain()` only dispatches configured replayable scopes; `_replay_entry()` applies the admin metadata guard before engine creation. | New admin rows use the same policy. |
| Scheduled `drain_one()` | Scope guard runs before claim/executor; the API regression verifies an allowed keyless job can retry once after a mock provider failure and then deliver. | Retry policy retained; key-bearing admin metadata never reaches the provider. |
| CLI concurrent/background drain | The CLI scheduler worker calls `QueueStore.drain_one()`, which then invokes `_replay_entry()`. A regression submits a malicious `admin_unkeyed` row through `queue drain --concurrency 2`; it remains pending for retry and the shared mock-provider counter stays at zero. | The actual concurrent CLI path uses the same guard. |
| Historical admin row stored as `ordinary` | The current row does not record whether it came from the admin facade or the ordinary completion queue. `ordinary` is intentionally replayable and its key is forwarded. | **Remaining provider-invocation path without PostgreSQL authority.** Historical rows must be dispositioned separately. |

Legacy `NULL` execution-scope handling was not changed; it remains the separate
WP-IDEM-07A-S2 work package.

## Regression coverage

The focused selection covers:

- Admin keys in the HTTP envelope, request header, request body, and
  `extra_headers`, including case variations and conflicting sources.
- Malformed and ambiguous metadata, including explicit null/non-object
  `extra_headers`.
- The facade boundary independently rejecting key-bearing and malformed
  metadata.
- Keyless compatibility, distinct internal queue identities, and internal-key
  non-disclosure/non-forwarding.
- Direct replay and CLI concurrent/background replay, with provider invocation
  counters asserting zero calls for rejected metadata.
- Scheduled retry of a keyless admin job after a mock provider failure.
- Existing ordinary queue-full refusal and ordinary replay regressions.

The ordinary queue-full test exercises the completion queue's configured
capacity. S1 did not add an admin-specific atomic capacity limit: the admin
facade does not currently enforce `QueueSettings.max_entries`, and adding a
concurrent-safe capacity protocol would exceed this durable-idempotency
containment scope.

## Validation evidence

Commands ran from the repository root; Python tests used the explicit project
interpreter `./.venv/bin/python`.

| Command | Exit | Result |
|---|---:|---|
| `./.venv/bin/python -m pytest -q tests/test_p7_jobs_api.py tests/test_p7_job_model.py tests/test_p7_scheduler.py tests/test_p7_scheduler_wiring.py tests/test_fs013_queue_http.py tests/test_fs013_offline_queue.py tests/test_pl12_t5_idempotency.py tests/test_fallback_injection.py tests/test_completions_freepool_and_stream.py tests/test_p5_hedge_race.py` | 0 | 151 passed |
| `./.venv/bin/python -m pytest -q tests/test_p7_scheduler_wiring.py::test_scheduled_drain_rejects_key_bearing_admin_row_before_provider` | 0 | 1 passed; this test is also included in the 151-test selection and is not an additional unique test |
| `./.venv/bin/python -m pytest -q --ignore=tests/test_harness_conformance_r2b.py` | 0 | 5539 passed, 13 skipped, 2 warnings |
| `./.venv/bin/ruff check src/sabiroute/api/jobs_admin.py src/sabiroute/queue/jobs.py src/sabiroute/queue/store.py src/sabiroute/queue/enqueue.py src/sabiroute/commands.py tests/test_p7_jobs_api.py tests/test_p7_job_model.py tests/test_p7_scheduler.py tests/test_p7_scheduler_wiring.py` | 0 | All checks passed |
| `./.venv/bin/mypy src/sabiroute/api/jobs_admin.py src/sabiroute/queue/jobs.py src/sabiroute/queue/store.py src/sabiroute/queue/enqueue.py src/sabiroute/commands.py` | 0 | No issues found in 5 source files |
| `git diff --check -- src/sabiroute/api/jobs_admin.py src/sabiroute/queue/jobs.py src/sabiroute/queue/store.py src/sabiroute/queue/enqueue.py src/sabiroute/commands.py tests/test_p7_jobs_api.py tests/test_p7_job_model.py tests/test_p7_scheduler.py tests/test_p7_scheduler_wiring.py docs/planning/SABIROUTE_WP00_MASTER_DEFECT_REGISTER.md` | 0 | No whitespace errors |

Full-suite skips: five Redis persistence tests, one Redis control test, four
Redis rate-limit tests, one registration-digest contract test awaiting
authorized ledger instantiation, and two PostgreSQL tests skipped because
`SABIROUTE_TEST_PG_URL` did not meet the loopback requirement. Therefore this
run provides **no PostgreSQL or Redis integration evidence**. The two warnings
were the `sabiroute.migrate` runpy import warning and a Starlette per-request
cookie deprecation warning.

The harness/SabiCrew conformance test file named in the `--ignore` option was
not inspected or run, as required. No live provider was invoked; the provider
counter was a test double.

## Operational and architectural boundaries

- **Architectural position:** admin API admission and SQLite replay, before
  LiteLLM/provider execution. For new admin rows, an explicit server-derived
  scope and replay metadata filter precede provider invocation.
- **PostgreSQL:** unchanged; no authority claim, schema change, or integration
  verification was performed.
- **Redis:** unchanged; its integrations were skipped.
- **Telemetry:** unchanged.
- **Security:** admin key-bearing metadata is rejected at both the HTTP and
  facade boundaries; no credential or secret values were read or printed.
- **Future intelligence:** unchanged.
- **Roadmap:** bounded WP-IDEM-07A-S1 remediation of the confirmed alternate
  queue admission finding; no Phase 13 training or production activation.
- **Dependencies:** admin submissions and all direct/serial/scheduled CLI
  replays depend on the explicit scope and metadata checks. Historical
  ordinary-scoped admin rows require a separate disposition.

## Git and scope record

Initial and final branch: `main`. Initial and final HEAD:
`c961d9a3a70d5ab82a1c78ced8ed586f010cda33`. The branch remained
`main...origin/main [ahead 1, behind 2]`. The working tree was already dirty at
the initial inspection; pre-existing edits and untracked files were preserved.
Final `git status --short --branch` recorded 59 tracked worktree paths, 235
untracked paths, and 0 staged paths; the two S1 reports are among the
untracked deliverables.
No staging, commit, branch/ref mutation, fetch, pull, push, merge, rebase,
reset, stash, or cleanup occurred.

No `.env` values, credentials, SabiCrew files, or container/deployment state
were inspected or changed.

## Required next step

Keep the verdict partial until an owner-approved policy safely dispositions
historical `ordinary`-scoped admin rows. Preserve legacy `NULL` handling for
WP-IDEM-07A-S2. Do not infer historical origin from body/key shape, migrate
rows, activate durable idempotency in production, or claim exactly-once
provider execution.
