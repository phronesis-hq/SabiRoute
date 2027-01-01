# WP-IDEM-07A-S4-D1 — File-by-File Handoff

## 1. Scope

S4-D1 implemented the complete read-only recovery contract and expired-lease recovery for `EXECUTION_AUTHORIZED`. It did not implement owner reconciliation or external evidence storage.

## 2. Repository state

- Branch: `main`
- HEAD: `c961d9a3a70d5ab82a1c78ced8ed586f010cda33`
- Existing dirty/untracked state preserved.
- No Git mutation.

## 3. Files inspected

| Repository-relative path | Action | Purpose/findings | Status |
|---|---|---|---|
| `src/sabiroute/idempotency.py:430-950` | Inspected and modified | State transitions, recovery, completion | Added RecoveryDecision, queue_recovery_decision, recover_execution_authorized |
| `src/sabiroute/commands.py:506-790` | Inspected | Final provider boundary/outcome handling | No change |
| `src/sabiroute/queue/store.py:809-886` | Inspected | Stranded REPLAYING recovery | recovered=[]; no automatic recovery |
| `src/sabiroute/security/store.py:386-430,621,1073-1106` | Inspected | 0019 schema/reconciliation metadata | No queue evidence table |
| `src/sabiroute/context_intelligence/recovery/store.py` | Inspected | Existing recovery-object storage | Unrelated to queue evidence |
| `src/sabiroute/context_intelligence/recovery/audit.py` | Inspected | Existing recovery audit | Unrelated to queue evidence |
| `tests/test_wp_idem_06_postgres.py` | Modified | Recovery matrix/process exit | Added decision, recovery, terminal and process-exit tests |
| `tests/test_fs013_offline_queue.py` | Inspected | Queue stranded behavior | No change |
| `docs/planning/SABIROUTE_WP00_MASTER_DEFECT_REGISTER.md` | Modified surgically | S4-D1 dispositions | Added S4-D1 rows |

## 4. Exact changes

### `src/sabiroute/idempotency.py`

- Added `RecoveryDecision`.
- Added `queue_recovery_decision()`.
- Changed `queue_recovery_status()` to distinguish EXECUTION_AUTHORIZED, IN_PROGRESS and EXPIRED.
- Added `recover_execution_authorized()` guarded expired-lease recovery.

### `tests/test_wp_idem_06_postgres.py`

- Added recovery decision matrix.
- Added expired EXECUTION_AUTHORIZED recovery.
- Added process exit after EXECUTION_AUTHORIZED.
- Added terminal and synthetic EXPIRED matrix.

## 5. Validation

| Command | Exit | Result |
|---|---:|---|
| S4-D1 PG/recovery suite | 0 | 15 passed |
| Broader replay/idempotency | 0 | 168 passed |
| Full with PG | 0 | 5571 passed, 11 skipped, 2 warnings |
| Full without PG | 0 | 5556 passed, 26 skipped, 2 warnings |
| Ruff | 0 | All checks passed |
| mypy | 0 | No issues found |
| `uv lock --check` | 0 | Lock consistency passed |
| `git diff --check` | 0 | No whitespace errors |

## 6. Follow-on plan

### S4-D2

Controlled mock response-loss, timeout/reset/process-termination tests. Real provider acceptance remains unproven.

### S4-D3

Owner decision for immutable evidence storage, key custody, encryption, audit, retention/disposal.

### S4-D4

Owner reconciliation workflow tied to exact queue ID and verified provider outcome/pre-send evidence.

## 7. Operational confirmations

- No Git mutation.
- No production database/queue/provider operation.
- No real provider call.
- No SabiCrew access.
- No `.env`, credential or secret access.
- Disposable PostgreSQL stopped after verification.
