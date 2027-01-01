# WP-IDEM-07A-S4R-C — File-by-File Handoff

## 1. Scope and result

**PARTIAL**

S4-C verified cross-process SQLite payload mutation, process exit/restart no-reclaim, provider mock invocation exit, PG outage persistence and final boundary enforcement. Complete restart/reconciliation and real provider response-loss remain unproved.

## 2. Repository state

- Initial/final branch: `main`
- Initial/final HEAD: `c961d9a3a70d5ab82a1c78ced8ed586f010cda33`
- Initial upstream: `main...origin/main [ahead 1, behind 2]`
- Initial staged count: 0
- Initial tracked modified count: 62
- Initial untracked count: 251
- Initial master defect register SHA-256: `0a926c7f68f52a616018c17f3c82f2f41d5c8cb59c304ed5799e7624d799cc3a`
- Existing dirty/untracked state preserved.
- No Git mutation occurred.

## 3. Files inspected

| Repository-relative path | Action | Purpose/findings | Status |
|---|---|---|---|
| `docs/planning/SABIROUTE_WP_IDEM_07A_S4R_BV_VERIFICATION_REPORT.md` | Inspected | S4R-BV partial dispositions and missing exact-row/restart evidence | No change |
| `docs/planning/SABIROUTE_WP_IDEM_07A_S4R_BV_FILE_BY_FILE_HANDOFF.md` | Inspected | S4R-BV repository/evidence baseline | No change |
| `docs/planning/SABIROUTE_WP00_MASTER_DEFECT_REGISTER.md` | Inspected and modified | Added S4-C-01 through S4-C-10 dispositions | Modified |
| `src/sabiroute/idempotency.py:464-681,738-810` | Inspected and modified | PG bind, claim, final fence, complete rowcount | Added client-key blind-index validation; complete rowcount check |
| `src/sabiroute/security/store.py:386-430,621,1073-1106` | Inspected | 0019 schema and queue-ID uniqueness | No change |
| `src/sabiroute/queue/store.py:673-820` | Inspected and modified | Claim, executor identity, outcome and recovery | Canonical replay identity and exact row behavior |
| `src/sabiroute/queue/eligibility.py:26-62` | Inspected | Scope/origin replay eligibility | No change |
| `src/sabiroute/queue/enqueue.py:67-173` | Inspected | Ordinary admission PG binding | No change |
| `src/sabiroute/queue/jobs.py:184-275` | Inspected | Ordinary/admin facade | No change |
| `src/sabiroute/queue/scheduler.py:90-129` | Inspected | Scheduler executor path | No change |
| `src/sabiroute/commands.py:506-790` | Inspected and modified | Final replay boundary, key binding, outcome ambiguity | Exact reread, key validation, unknown outcome and completion result |
| `src/sabiroute/providers/protocol.py:20-61` | Modified | EngineError/unknown outcome | Added ProviderOutcomeUnknown |
| `src/sabiroute/api/completions.py:4760-4805` | Inspected | Ordinary exhaustion admission | No change |
| `tests/test_wp_idem_06_postgres.py` | Modified | Disposable PG and process recovery | Added key substitution, completion fence, cross-process payload mutation, process exit, provider exit |
| `tests/test_fs013_offline_queue.py` | Modified | Scope/provenance and unknown outcome | Added admin-scope mutation and timeout quarantine |
| `tests/test_p7_jobs_api.py` | Modified | Scheduled admin ambiguity | Unknown outcome remains REPLAYING |
| `tests/test_p7_job_model.py` | Inspected | Resume lifecycle | No change |
| `tests/test_p7_scheduler.py` | Inspected | Arbitrary executor behavior | No change |
| `tests/test_p7_scheduler_wiring.py` | Inspected | CLI/scheduler wiring | No change |

## 4. Exact modifications

### `src/sabiroute/idempotency.py`

- `claim_queue_authority()` accepts `client_key`.
- Stored blind index is compared against the replay-forwarded idempotency key.
- `complete()` large-response branch now returns rowcount success/failure.

### `src/sabiroute/commands.py`

- `_replay_entry()` validates provider key through PG claim.
- Final PG authorization is followed by exact SQLite reread/comparison.
- Scope/provenance mutation to admin is rejected.
- Timeout/transport/HTTP-5xx ambiguity raises `ProviderOutcomeUnknown`.
- Generic exceptions raise `ProviderOutcomeUnknown`.
- Successful provider response requires `complete()` true.

### `src/sabiroute/providers/protocol.py`

- Added `ProviderOutcomeUnknown`.

### `tests/test_wp_idem_06_postgres.py`

- Added key substitution.
- Added stale completion fence.
- Added independent-process payload mutation.
- Added process exit after final authorization.
- Added process exit after provider mock invocation.

### `tests/test_fs013_offline_queue.py`

- Added ordinary-to-admin scope/provenance mutation provider-counter test.
- Added controlled timeout quarantine.

## 5. Exact validation

| Command | Exit | Result |
|---|---:|---|
| Focused replay suite | 0 | 129 passed |
| Broader replay/idempotency suite | 0 | 167 passed |
| Disposable PG suite | 0 | 11 passed |
| Full suite with disposable PG | 0 | 5566 passed, 11 skipped, 2 warnings |
| Full suite without PG | 0 | 5555 passed, 22 skipped, 2 warnings |
| Relevant Ruff | 0 | All checks passed |
| Relevant mypy | 0 | No issues found |
| `uv lock --check` | 0 | Lock consistency passed |
| `git diff --check` | 0 | No whitespace errors |

## 6. Process and outage evidence

- Independent process payload mutation: provider calls zero.
- Process exit after authorization: restart claim in_progress.
- Process exit after provider mock invocation: restart claim in_progress.
- Actual PG stop during complete: OperationalError.
- PG restart: claim in_progress, state INVOCATION_MAY_HAVE_STARTED.

## 7. Evidence limitations

- No real provider call.
- No real provider response-loss.
- No complete restart state matrix.
- No immutable external evidence system.
- No real historical queue database.
- No production migration/activation.
- No exactly-once external execution claim.

## 8. Infrastructure cleanup

- Disposable PostgreSQL 17.10 stopped after verification.
- Dedicated test database remained disposable.
- No existing non-disposable service was modified.

## 9. Git and operational confirmations

- No Git mutation.
- No `.env`, credential or secret value read/printed.
- No SabiCrew access.
- No real provider call.
- No production database/queue access.
- No production migration/activation.
- No container/image/deployment change.
