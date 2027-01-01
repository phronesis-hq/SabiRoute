# WP-IDEM-07A-S4R-C — Remediation File-by-File Handoff

## 1. Scope

Bounded remediation for:

- restart/recovery state classification;
- provider response-loss/timeout quarantine;
- PG outage during outcome persistence;
- queue restart/evidence boundary.

## 2. Repository state

- Branch: `main`
- HEAD: `c961d9a3a70d5ab82a1c78ced8ed586f010cda33`
- Existing dirty/untracked state preserved.
- No Git mutation.

## 3. Files inspected

| Repository-relative path | Action | Purpose/findings | Status |
|---|---|---|---|
| `src/sabiroute/idempotency.py:430-880` | Inspected and modified | PG state transitions, recovery, complete/unknown | Added queue_recovery_status; complete exception behavior |
| `src/sabiroute/commands.py:690-790` | Inspected and modified | Provider ambiguity and completion persistence | Complete exception raises ProviderOutcomeUnknown |
| `src/sabiroute/queue/store.py:809-886` | Inspected | Queue stranded recovery | recovered=[]; no automatic recovery |
| `src/sabiroute/providers/protocol.py:20-61` | Inspected | ProviderOutcomeUnknown | Existing |
| `tests/test_wp_idem_06_postgres.py` | Modified | Recovery matrix and PG tests | Added queue_recovery_status matrix |
| `tests/test_fs013_offline_queue.py` | Modified | Completion exception | Added ProviderOutcomeUnknown test |
| `docs/planning/SABIROUTE_WP00_MASTER_DEFECT_REGISTER.md` | Modified surgically | S4-C dispositions | Updated 07/08/09 |

## 4. Exact changes

### `src/sabiroute/idempotency.py`

- Added `queue_recovery_status()` read-only exact queue/tenant/fingerprint/key classification.
- No state mutation.
- Returns claimable/reconciliation_required/completed/confirmed_failure/cancelled/in_progress/unresolved.

### `src/sabiroute/commands.py`

- Complete exception now raises ProviderOutcomeUnknown.
- Complete false now raises ProviderOutcomeUnknown.
- No ordinary false result for PG completion failure.

### `tests/test_wp_idem_06_postgres.py`

- Added recovery matrix for RESERVED, INVOCATION_MAY_HAVE_STARTED, UNKNOWN, RECONCILIATION_REQUIRED.

### `tests/test_fs013_offline_queue.py`

- Added complete exception test.

## 5. Validation

| Command | Exit | Result |
|---|---:|---|
| Recovery/PG suite | 0 | 12 passed |
| Completion/mutation regressions | 0 | 3 passed |
| Focused replay suite | 0 | 129 passed |
| Broader replay/idempotency | 0 | 167 passed |
| Full with PG | 0 | 5568 passed, 11 skipped, 2 warnings |
| Full without PG | 0 | 5556 passed, 23 skipped, 2 warnings |
| Ruff | 0 | All checks passed |
| mypy | 0 | No issues found |
| `uv lock --check` | 0 | Lock consistency passed |
| `git diff --check` | 0 | No whitespace errors |

## 6. Remaining owner decisions

- External immutable evidence storage/key custody.
- Owner reconciliation record format and exact queue ID binding.
- Approved retention/disposal policy.

No external evidence system was invented.

## 7. Operational confirmations

- No Git mutation.
- No production database/queue/provider operation.
- No real provider call.
- No SabiCrew access.
- No `.env`, credential or secret access.
- Disposable PostgreSQL stopped after verification.
