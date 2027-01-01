# WP-IDEM-07A-S4R-BV — File-by-File Handoff

## 1. Scope and result

**PARTIAL**

The BV package verified disposable PostgreSQL migration, exact binding, synchronized two-process fencing and canonical provider-boundary enforcement. It did not establish process-restart, exact-row mutation or real-provider ambiguity evidence.

## 2. Initial and final repository state

- Initial/final branch: `main`
- Initial/final HEAD: `c961d9a3a70d5ab82a1c78ced8ed586f010cda33`
- Initial upstream state: `main...origin/main [ahead 1, behind 2]`
- Initial staged count: 0
- Initial tracked modified count: 62
- Initial untracked count: 249
- Initial master defect register SHA-256: `5072e221b9f0e807b94182591ea0f2c27925185e07e49209634f674f0ae5adeb`
- Final master defect register SHA-256: recorded below
- No Git mutations occurred.

## 3. Files inspected

| Repository-relative path | Action | Purpose/findings | Status |
|---|---|---|---|
| `docs/planning/SABIROUTE_WP_IDEM_07A_S4R_B_POSTGRESQL_REPLAY_AUTHORITY_REPORT.md` | Inspected | S4R-B claims and known blockers | No change |
| `docs/planning/SABIROUTE_WP_IDEM_07A_S4R_B_FILE_BY_FILE_HANDOFF.md` | Inspected | S4R-B file/evidence baseline | No change |
| `docs/planning/SABIROUTE_WP00_MASTER_DEFECT_REGISTER.md` | Inspected and modified surgically | Added S4R-BV dispositions | Modified |
| `src/sabiroute/idempotency.py:220-681` | Inspected and modified | PG store, bind, claim and fencing | Rowcount bug fixed; exact methods tested |
| `src/sabiroute/security/store.py:386-430,621,1073-1106,1378-1447,1819-1860` | Inspected | 0019 schema/migration/checks | Migration behavior verified |
| `src/sabiroute/queue/store.py:55-115,192-278,319-461,484-510,622-770,772-820` | Inspected and modified | SQLite authority fields, claim, executor and outcome behavior | Canonical replay identity enforced |
| `src/sabiroute/queue/enqueue.py:67-173` | Inspected | Ordinary PG admission protocol | No change |
| `src/sabiroute/queue/jobs.py:184-275` | Inspected | Ordinary/admin facade admission | No change |
| `src/sabiroute/queue/scheduler.py:90-129` | Inspected | Scheduler and arbitrary executor | No change |
| `src/sabiroute/commands.py:506-718` | Inspected and modified | Final replay boundary and ambiguity | Added exact timestamp; ambiguous EngineError now rethrows |
| `src/sabiroute/api/completions.py:4760-4805` | Inspected | Ordinary exhaustion admission call | No change |
| `src/sabiroute/api/jobs_admin.py:150-190` | Inspected | Admin separation | No change |
| `src/sabiroute/providers/litellm_client.py:64-122` | Inspected | Timeout/HTTP/transport behavior | No change |
| `src/sabiroute/providers/protocol.py:20-61` | Inspected | EngineError and engine protocol | No change |
| `tests/test_wp_idem_06_postgres.py` | Modified | Disposable PG migration/fencing/concurrency | Added exact-binding, duplicate-binding, two-process and 0019 schema tests |
| `tests/test_fs013_offline_queue.py` | Modified | Replay final-boundary and unknown outcome | Added arbitrary-marker and unknown-outcome coverage |
| `tests/test_fs013_queue_http.py` | Inspected | HTTP fail-close | No change |
| `tests/test_p7_jobs_api.py` | Modified | Scheduled admin outcome expectation | Unknown outcome remains REPLAYING |
| `tests/test_p7_job_model.py` | Inspected | Resume/job lifecycle | No change |
| `tests/test_p7_scheduler.py` | Modified | Arbitrary executor expectations | No fake executor delivery |
| `tests/test_p7_scheduler_wiring.py` | Inspected | CLI/scheduler wiring | No change |
| `tests/test_store_migrations.py` | Inspected | Migration revision tests | No change |
| `tests/test_usage_source.py` | Inspected | Migration rerun tests | No change |

## 4. Files created

| Repository-relative path | Action | Purpose/status |
|---|---|---|
| `docs/planning/SABIROUTE_WP_IDEM_07A_S4R_BV_VERIFICATION_REPORT.md` | Created | Verification evidence and acceptance matrix |
| `docs/planning/SABIROUTE_WP_IDEM_07A_S4R_BV_FILE_BY_FILE_HANDOFF.md` | Created | Standalone file/evidence handoff |

## 5. Exact modifications

### `src/sabiroute/idempotency.py`

- Fixed `bind_queue_authority()` so successful PG insert is not rejected because DBAPI `rowcount` is unavailable/non-portable.
- Preserved exact queue-ID uniqueness and duplicate logical-operation rejection.

### `src/sabiroute/queue/store.py`

- Removed caller-supplied marker authority.
- Ordinary/admin queue replay accepts only canonical `_replay_entry` function identity.
- Arbitrary executor callbacks are quarantined as `unauthorized_executor`.

### `src/sabiroute/commands.py`

- Added an optional replay claim timestamp.
- `_replay_entry()` now uses the drain timestamp for eligibility.
- Ambiguous timeout/transport/HTTP-5xx engine failures rethrow into `drain_one()` for quarantine.

### `tests/test_wp_idem_06_postgres.py`

- Added exact binding and stale fencing.
- Added queue/tenant/fingerprint substitution.
- Added duplicate binding.
- Added synchronized two-process claim test.
- Added 0019 schema/idempotence test.

### `tests/test_fs013_offline_queue.py`

- Added forged arbitrary-executor marker provider-counter test.
- Added controlled timeout `REPLAYING` quarantine test.

### `tests/test_p7_jobs_api.py`

- Updated scheduled admin provider ambiguity to preserve `REPLAYING` and no retry.

### `tests/test_p7_scheduler.py`

- Arbitrary fake executors no longer appear to deliver ordinary jobs.

## 6. Exact commands and results

| Command | Exit | Result |
|---|---:|---|
| Disposable PG test suite with loopback URL | 0 | 6 passed |
| Focused replay suite | 0 | 127 passed |
| Broader replay/idempotency suite | 0 | 165 passed |
| Full suite with disposable PG | 0 | 5559 passed, 11 skipped, 2 warnings |
| Full suite without disposable PG | 0 | 5553 passed, 17 skipped, 2 warnings |
| Relevant Ruff | 0 | All checks passed |
| Relevant mypy | 0 | No issues found |
| `uv lock --check` | 0 | Lock consistency passed |
| `git diff --check` | 0 | No whitespace errors |

## 7. Skip reconciliation

When PG is configured:

- 10 Redis tests skipped.
- 1 authorised-ledger contract test skipped.
- No PG tests skipped.

When PG is unset:

- 11 Redis/contract tests skipped.
- 6 PostgreSQL tests skipped.

This explains the historical 13/15 skip variation; 6 PG tests were added to the current suite.

## 8. Evidence limitations

- No real provider call.
- No real process restart/recovery test.
- No separate-process SQLite-row mutation test.
- No real PG outcome-persistence failure injection.
- No real historical queue database access.
- No immutable external snapshot system.
- No production activation or migration.

## 9. Disposable infrastructure

- PostgreSQL 17.10 started on loopback `127.0.0.1:55432`.
- Dedicated UTF-8 test database was used.
- The disposable PG server was stopped after verification.

## 10. Final report hashes

Final external artifact integrity:

- Master defect register: SHA-256 `0a926c7f68f52a616018c17f3c82f2f41d5c8cb59c304ed5799e7624d799cc3a`, 164 lines, 55348 bytes.
- Verification report: SHA-256 `b9407bc2e29598d98747bb87b2503ebf6f0743b6847e5c20cdea07d06af450f0`, 236 lines, 10905 bytes.

## 11. Operational confirmations

- No Git mutation.
- No `.env` or credential value read or printed.
- No SabiCrew access.
- No real provider call.
- No production PostgreSQL or queue database operation.
- No production migration or activation.
- No container, image or deployment state changed.
