# S4-D2-04 / S4R-01 / IDEM-07AR-01 Admin Replay Containment — File-by-File Handoff

Date: 2026-12-30
Owner decision: interim fail-closed containment accepted.

## Outcome

The confirmed admin scope/provenance mutation bypass is contained for the current code paths.

The current tree now:

- rejects every replay of `execution_scope == "admin_unkeyed"` at central queue eligibility;
- denies admin replay again at canonical `_replay_entry()` provider boundary;
- rejects new admin admission through HTTP, facade, generic store, dedicated admin store and private `_enqueue()`;
- preserves existing admin rows as evidence;
- denies resume, pause and cancel for existing admin rows;
- skips pending past-TTL admin rows in purge;
- preserves expired admin rows;
- leaves ordinary PostgreSQL-authorized replay unchanged.

This is containment, not closure of the long-term independent admin provenance/evidence authority issue.

The independent re-review returned **ACCEPTED WITH CONDITIONS**. It closed the three prior rejection conditions:

- past-TTL admin rows remain unchanged through `drain_one()`, serial `drain()`, scheduler and concurrent CLI drain;
- ordinary fake-authority timeout/reset ambiguity through `drain_one()` proves `replaying`, attempts 1, `provider_outcome_unknown`, and no second provider call;
- HTTP resume denial, stale admin-object/current ordinary substitution, and mocked-authority unit labeling are covered honestly.

Evidence remains source inspection, unit/mock authority tests and mocked provider behavior. PostgreSQL integration remains skipped because `SABIROUTE_TEST_PG_URL` is unset; 16 tests skipped. Cross-process mutation evidence remains unproved. Real-provider response-loss evidence remains outside this package. Owner final acceptance remains required. Long-term independent admin provenance and immutable evidence/key custody remain open owner decisions.

## Initial state

- Branch: `main`
- HEAD: `c961d9a3a70d5ab82a1c78ced8ed586f010cda33`
- Upstream: `ahead 1, behind 2`
- Staged: `0`
- Working tree: dirty with extensive pre-existing tracked modifications and untracked paths.
- Existing reproduction test `tests/test_s4_d2_provider_response_loss.py::test_admin_mutation_authority_removed_current_bypass_reproduced` passed before editing and expected provider calls `1`.
- Exact reproduction command:

```bash
./.venv/bin/python -m pytest tests/test_s4_d2_provider_response_loss.py::test_admin_mutation_authority_removed_current_bypass_reproduced -q
```

Exit: `0`
Result: `1 passed in 0.21s`

No historical queue database, production resource, provider, credential, secret or SabiCrew access was used.

## Files changed during this run

### `src/sabiroute/queue/eligibility.py`

Action: modified.

Symbols:

- `is_replay_eligible()`

Exact change:

- central replay eligibility now accepts only `execution_scope == "ordinary"`;
- `admin_unkeyed` is fail-closed denied.

Purpose:

- central deny applies to serial drain, `drain_one()`, scheduler and direct canonical replay claims.

### `src/sabiroute/commands.py`

Action: modified.

Symbol:

- `_replay_entry()`

Exact change:

- immediately returns `False` when `execution_scope == ADMIN_JOB_EXECUTION_SCOPE`.

Purpose:

- defense-in-depth at canonical provider boundary.

### `src/sabiroute/queue/jobs.py`

Action: modified.

Symbol:

- `JobFacade.submit()`

Exact change:

- admin scope immediately returns `JobRefusal.QUEUE_ERROR`, detail `admin_replay_not_supported`;
- removed unreachable old admin key/body validation branch;
- removed unused `uuid` and `Mapping` imports.

Purpose:

- internal facade callers cannot create new admin rows.

### `src/sabiroute/queue/store.py`

Action: modified.

Symbols:

- `_enqueue()`
- `enqueue_admin_job()`
- `drain_one()`
- `drain()`
- `purge()`
- `resume()`
- `pause()`
- `cancel()`

Exact changes:

- `_enqueue()` rejects `execution_scope == "admin_unkeyed"` with `QueueError("admin_replay_not_supported")`;
- `enqueue_admin_job()` rejects new admin admission;
- `drain_one()` past-TTL admin branch returns current state without rewrite;
- `drain()` expired-safe excludes admin; expired-blocked includes admin;
- purge skips past-TTL pending admin rows;
- resume rejects admin rows;
- pause/cancel reject existing admin rows;
- expired admin rows remain preserved.

Purpose:

- central internal store rejection and evidence-preservation lifecycle guards.

### `src/sabiroute/api/jobs_admin.py`

Action: modified.

Symbol:

- `submit_job()`

Exact change:

- `_facade(request)` first preserves queue-disabled 503 behavior;
- raises typed HTTP 409 `job_admin_replay_not_supported`;
- removed old unreachable submit/facade logic;
- removed old idempotency rejection helper;
- removed now-unused datetime/UTC/QueueError/ADMIN scope imports.

Purpose:

- HTTP cannot accept new admin jobs.

### `tests/test_s4_d2_admin_replay_containment.py`

Action: created.

Tests:

- `test_existing_admin_direct_drain_scheduler_and_serial_are_denied`
- `test_mutation_variants_and_stale_substitution_are_denied`
- `test_existing_admin_resume_purge_pause_cancel_preserve_evidence`
- `test_past_ttl_admin_drain_one_serial_and_scheduler_preserve_evidence`
- `test_new_admin_admission_is_rejected_at_facade_and_store`
- `test_valid_mock_authority_ordinary_replay_unit_positive_control`
- `test_ordinary_mock_authority_timeout_reset_through_drain_one_is_quarantined`
- `test_stale_admin_object_current_ordinary_is_not_substituted`

Purpose:

- focused direct replay, drain, scheduler, serial drain, stale substitution, mutation variants, lifecycle preservation, admission rejection and ordinary positive control.

The positive control and timeout/reset test use a fake durable authority object described as unit authority, not live PostgreSQL.

### `tests/test_s4_d2_provider_response_loss.py`

Action: modified.

Test:

- `test_admin_mutation_authority_removed_current_bypass_is_denied`

Exact change:

- current ordinary→admin authority-cleared mutation reproduction now expects `_replay_entry()` false and provider calls `0`;
- renamed from current-bypass-reproduced to current-bypass-denied.

### `tests/test_p7_jobs_api.py`

Action: modified.

Exact changes:

- HTTP admin submission tests expect 409 `job_admin_replay_not_supported`;
- existing admin replay test uses a raw existing-row fixture and expects false/zero provider calls;
- direct/scheduled existing admin replay tests expect pending/attempts zero;
- lifecycle cancel/pause tests expect 503 `replay_not_allowed` and unchanged pending evidence;
- HTTP resume existing paused admin test expects 503 `replay_not_allowed`, state paused, attempts zero;
- malformed idempotency metadata tests expect 409 admin replay unsupported;
- stored body test expects 409 and zero queue entries;
- added raw existing-admin row fixture.

### `tests/test_p7_job_model.py`

Action: modified.

Test:

- `test_admin_scope_rejects_all_new_admission`

Exact change:

- all admin facade admission variants now expect detail `admin_replay_not_supported`.

### `tests/test_p7_scheduler_wiring.py`

Action: modified.

Test:

- `test_scheduled_drain_rejects_key_bearing_admin_row_before_provider`
- `test_concurrent_drain_past_ttl_admin_preserves_evidence`

Exact change:

- creates a raw existing admin row;
- scheduler concurrent drain expects provider zero, state pending, attempts zero, last error none.

### `tests/test_fs013_offline_queue.py`

Action: modified.

Test:

- `test_admin_admission_is_rejected_without_provider_outcome`

Exact change:

- `enqueue_admin_job()` now expected to raise `admin_replay_not_supported`;
- no provider outcome or quarantine transition occurs.

### `SabiRoute OSS v1 — Evidence-First Release Inventory Audit/SABIROUTE_MASTER_SECURITY_REGISTER.md`

Action: modified.

Exact changes:

- S4-D2-04 summary status: `CONTAINED / INDEPENDENT RE-REVIEW ACCEPTED WITH CONDITIONS / OWNER FINAL ACCEPTANCE AND LONG-TERM PROVENANCE OPEN`;
- S4R-01 summary status: `CONTAINED FOR ADMIN REPLAY / INDEPENDENT RE-REVIEW ACCEPTED WITH CONDITIONS / OWNER FINAL ACCEPTANCE AND PERSISTED ORIGIN TRUST OPEN`;
- detailed S4-D2-04 status and 2026-12-30 containment evidence;
- detailed S4R-01 status and 2026-12-30 containment evidence.
- independent re-review verdict, evidence limits, owner final acceptance and open long-term provenance.

Preserved IDs and history.

### `SabiRoute OSS v1 — Evidence-First Release Inventory Audit/SABIROUTE_WP00_MASTER_DEFECT_REGISTER.md`

Action: modified.

Exact changes:

- S4-D2-04 summary: `CONTAINED / INDEPENDENT RE-REVIEW ACCEPTED WITH CONDITIONS / OWNER FINAL ACCEPTANCE AND LONG-TERM PROVENANCE OPEN`;
- IDEM-07AR-01 summary: `CONTAINED / INDEPENDENT RE-REVIEW ACCEPTED WITH CONDITIONS / OWNER FINAL ACCEPTANCE AND HISTORICAL PROVENANCE OPEN`;
- S4R-01 summary: `CONTAINED FOR ADMIN REPLAY / INDEPENDENT RE-REVIEW ACCEPTED WITH CONDITIONS / OWNER FINAL ACCEPTANCE AND PERSISTED ORIGIN TRUST OPEN`;
- S4R-A residual history updated to contain admin replay/admission while long-term origin trust remains open;
- 15.1 priority text states interim containment is active and independent provenance remains open.
- independent re-review verdict and evidence limits recorded.

Preserved IDs and history.

### Closeout documentation-only update

This closeout updated only the three named documents:

1. `SabiRoute OSS v1 — Evidence-First Release Inventory Audit/SABIROUTE_MASTER_SECURITY_REGISTER.md`
   - replaced stale “awaiting independent re-review” status wording with the independent re-review verdict;
   - recorded `ACCEPTED WITH CONDITIONS`;
   - retained owner final acceptance, PostgreSQL/cross-process evidence limits, real-provider evidence gap and long-term provenance open.
2. `SabiRoute OSS v1 — Evidence-First Release Inventory Audit/SABIROUTE_WP00_MASTER_DEFECT_REGISTER.md`
   - replaced stale status wording for S4-D2-04, IDEM-07AR-01 and S4R-01;
   - preserved IDs/history;
   - recorded independent re-review accepted with conditions and owner final acceptance/open evidence conditions.
3. `docs/planning/SABIROUTE_WP_IDEM_07A_S4_D2_04_ADMIN_REPLAY_CONTAINMENT_FILE_BY_FILE_HANDOFF.md`
   - revised the existing handoff to record the independent re-review verdict;
   - listed the three modified documents and exact status/evidence changes;
   - retained historical validation counts and current review evidence limits.

No code, test, configuration, dependency, migration, schema or `.github/**` change was made by this documentation-only closeout.

## Files inspected but not modified

- `src/sabiroute/queue/store.py`
- `src/sabiroute/queue/eligibility.py`
- `src/sabiroute/queue/jobs.py`
- `src/sabiroute/api/jobs_admin.py`
- `src/sabiroute/commands.py`
- `src/sabiroute/idempotency.py`
- `src/sabiroute/security/store.py`
- `src/sabiroute/migrate.py`
- `src/sabiroute/queue/enqueue.py`
- `src/sabiroute/api/completions.py`
- `src/sabiroute/queue/scheduler.py`
- `src/sabiroute/providers/protocol.py`
- `src/sabiroute/security/auth.py`
- `src/sabiroute/security/keys.py`
- `src/sabiroute/main.py`
- `tests/test_s4_d2_provider_response_loss.py`
- `tests/test_s4_d2_admin_replay_containment.py`
- `tests/test_fs013_offline_queue.py`
- `tests/test_fs013_queue_http.py`
- `tests/test_p7_jobs_api.py`
- `tests/test_p7_job_model.py`
- `tests/test_p7_scheduler.py`
- `tests/test_p7_scheduler_wiring.py`
- `tests/test_wp_idem_06_postgres.py`
- `tests/test_store_migrations.py`
- `SabiRoute OSS v1 — Evidence-First Release Inventory Audit/SABIROUTE_MASTER_SECURITY_REGISTER.md`
- `SabiRoute OSS v1 — Evidence-First Release Inventory Audit/SABIROUTE_WP00_MASTER_DEFECT_REGISTER.md`
- `docs/planning/SABIROUTE_WP_IDEM_07A_S4_D2_PROVIDER_RESPONSE_LOSS_REPORT.md`
- `docs/planning/SABIROUTE_WP_IDEM_07A_S4R_A_TRUSTED_ADMISSION_PROVENANCE_REPORT.md`
- `docs/planning/SABIROUTE_WP_IDEM_07A_R_QUEUE_ISOLATION_EVIDENCE_RECONCILIATION.md`

The file list above distinguishes inspected-only files from modified files. `src/sabiroute/idempotency.py`, `security/store.py`, `migrate.py`, and PG tests were inspected for authority/schema scope only; no migration/schema change was made.

## Exact commands and results

### Before editing

```bash
./.venv/bin/python -m pytest tests/test_s4_d2_provider_response_loss.py::test_admin_mutation_authority_removed_current_bypass_reproduced -q
```

Exit `0`; `1 passed in 0.21s`.

### Focused after editing

```bash
./.venv/bin/python -m pytest tests/test_s4_d2_admin_replay_containment.py tests/test_s4_d2_provider_response_loss.py::test_admin_mutation_authority_removed_current_bypass_is_denied -q
```

Exit `0`; `10 passed in 2.70s`.

### HTTP

```bash
./.venv/bin/python -m pytest tests/test_p7_jobs_api.py -q
```

Exit `0`; `24 passed in 2.72s`.

### Broader queue/facade/scheduler

```bash
./.venv/bin/python -m pytest tests/test_p7_job_model.py tests/test_p7_scheduler.py tests/test_p7_scheduler_wiring.py tests/test_fs013_offline_queue.py tests/test_s4_d2_admin_replay_containment.py tests/test_s4_d2_provider_response_loss.py::test_admin_mutation_authority_removed_current_bypass_is_denied -q
```

Exit `0`; `105 passed in 2.72s`.

### PostgreSQL authority tests

```bash
./.venv/bin/python -m pytest tests/test_wp_idem_06_postgres.py -q
```

Exit `0`; `16 skipped` because `SABIROUTE_TEST_PG_URL` was not set.

No PostgreSQL integration evidence is claimed.

### Full suite

```bash
./.venv/bin/python -m pytest -q
```

Exit `1`; `5591 passed, 27 skipped, 2 failed, 2 warnings`.

Failures:

1. `tests/test_harness_conformance_r2b.py::test_pinned_versions_are_what_the_runners_report`
   - pinned Claude version expected `2.1.347`, installed binary reported `2.1.358`.
2. `tests/test_harness_conformance_r2b.py::test_claude_code_conformance_passes`
   - harness evidence version `2.1.358`, expected `2.1.347`.

The full-suite failures are excluded environment drift. The restart-policy test passed in the full suite, but exact rerun of the three named failures produced `3 failed`: restart-policy observed no scheduled item, and the two Claude version failures remained.

### Ruff

```bash
./.venv/bin/ruff check src/sabiroute/queue/eligibility.py src/sabiroute/commands.py src/sabiroute/queue/jobs.py src/sabiroute/queue/store.py src/sabiroute/api/jobs_admin.py tests/test_s4_d2_admin_replay_containment.py tests/test_s4_d2_provider_response_loss.py tests/test_p7_jobs_api.py tests/test_p7_job_model.py tests/test_p7_scheduler_wiring.py tests/test_fs013_offline_queue.py
```

Exit `0`; `All checks passed!`

### mypy

```bash
./.venv/bin/mypy src/sabiroute/queue/eligibility.py src/sabiroute/commands.py src/sabiroute/queue/jobs.py src/sabiroute/queue/store.py src/sabiroute/api/jobs_admin.py
```

Exit `0`; `Success: no issues found in 5 source files`.

### diff check

```bash
git diff --check
```

Exit `0`.

## Final Git state

- Branch: `main`
- HEAD: `c961d9a3a70d5ab82a1c78ced8ed586f010cda33`
- Upstream: `ahead 1, behind 2`
- Staged: `0`
- Working tree remained dirty with extensive pre-existing tracked modifications and untracked paths.
- No Git mutation command was used.
- No files were staged, committed, pushed, fetched, pulled, reset, stashed, rebased or switched.

## Post-change behavior

### New admin admission

- HTTP `POST /admin/jobs`: 409 `job_admin_replay_not_supported`.
- Queue disabled: existing 503 `queue_disabled` behavior remains.
- Facade admin submit: queue error detail `admin_replay_not_supported`.
- `QueueStore.enqueue_admin_job()`: `QueueError("admin_replay_not_supported")`.
- `QueueStore._enqueue()` admin scope: `QueueError("admin_replay_not_supported")`.
- Generic `QueueStore.enqueue()` admin scope: existing `trusted_admission_required`.
- No new admin row.

### Existing admin rows

- Direct replay: false.
- Serial drain: blocked.
- `drain_one()`: current state, no claim, no attempt increment.
- Past-TTL admin `drain_one()`: current pending state, expiry unchanged.
- Scheduler: no provider call, no row mutation.
- Past-TTL scheduler: current pending state, expiry unchanged.
- Resume: denied.
- Pause/cancel: denied.
- Purge pending past-TTL: skipped.
- Purge expired admin: preserved.
- Existing admin row state/attempts/last_error remain unchanged.

### Ordinary replay unit control

- Mocked-authority ordinary replay positive control remains unit-only.
- Timeout/reset ambiguity through `drain_one()` becomes `replaying`, attempts 1, last error `provider_outcome_unknown`, no second provider call.
- This uses a fake authority store; it is not real PostgreSQL evidence.
- Live PostgreSQL integration remains unperformed/skipped.

## Residual risks

- Independent admin provenance/evidence authority remains open.
- Persisted `admission_origin` remains mutable plaintext SQLite data.
- Direct database writer with PostgreSQL write access could forge PG authority.
- Live PostgreSQL integration was skipped.
- Cross-process protection was not independently exercised.
- Provider exactly-once is not claimed.
- Real provider response-loss evidence remains outside this package.
- Existing queued admin jobs remain evidence but are not replayable.
- Legitimate admin jobs temporarily cannot replay.
- HTTP `_facade()` creates an empty queue database before 409 denial.
- Full suite has two excluded Claude version failures.
- Exact rerun of the three named failures had a flaky restart-policy failure.

## Documentation-only closeout

This existing handoff was revised as a deliverable. The independent re-review returned ACCEPTED WITH CONDITIONS. Owner final acceptance remains required. No code, test, configuration, dependency, migration, schema or `.github/**` change was made by this closeout. No secrets or credentials were read or exposed.
