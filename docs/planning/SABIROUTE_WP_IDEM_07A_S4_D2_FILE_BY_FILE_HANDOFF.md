# WP-IDEM-07A-S4-D2 — File-by-File Handoff

## 1. Scope

S4-D2 verified controlled provider response-loss, timeout/reset/status ambiguity, persistence failure, stale authorization and process-exit behavior. It did not implement reconciliation or immutable evidence storage.

## 2. Repository state

- Branch: `main`
- HEAD: `c961d9a3a70d5ab82a1c78ced8ed586f010cda33`
- Existing dirty/untracked state preserved.
- No Git mutation.

## 3. Files inspected

| Repository-relative path | Action | Purpose/findings | Status |
|---|---|---|---|
| `src/sabiroute/commands.py:506-790` | Inspected and modified | Final provider boundary/ambiguity | Status-bearing errors now POU; complete exception POU |
| `src/sabiroute/idempotency.py:564-690,738-880` | Inspected and modified | Replay claim/state transitions | Typed confirmed/cancelled/expired outcomes |
| `src/sabiroute/queue/store.py:673-790` | Inspected | drain_one unknown outcome | POU preserves REPLAYING |
| `src/sabiroute/providers/protocol.py:20-61` | Inspected | ProviderOutcomeUnknown | Existing |
| `src/sabiroute/queue/eligibility.py:26-62` | Inspected | Scope/origin policy | Mutable origin remains |
| `tests/test_s4_d2_provider_response_loss.py` | Created | Controlled fault injection | 8 tests |
| `tests/test_wp_idem_06_postgres.py` | Modified | PG/process acceptance marker and terminal claim | 16 PG tests |
| `tests/test_fs013_offline_queue.py` | Inspected | Existing unknown outcome tests | No change |
| `docs/planning/SABIROUTE_WP00_MASTER_DEFECT_REGISTER.md` | Modified surgically | S4-D2 dispositions | Added S4-D2 rows |

## 4. Exact changes

### `src/sabiroute/commands.py`

- Status-bearing EngineError now raises ProviderOutcomeUnknown.
- No replay-specific confirmed-failure transition from HTTP status.
- Complete exception/false remains POU.

### `src/sabiroute/idempotency.py`

- claim_queue_authority typed CONFIRMED_FAILURE/CANCELLED/EXPIRED.

### `tests/test_s4_d2_provider_response_loss.py`

- Response lost after acceptance.
- Timeout/reset/status 400/500.
- Failure before invocation.
- Stale final authorization.
- Complete exception/false.
- Admin mutation authority removed current bypass reproduction.

### `tests/test_wp_idem_06_postgres.py`

- Process acceptance marker JSON.
- Terminal claim state classification.

## 5. Validation

| Command | Exit | Result |
|---|---:|---|
| S4-D2 fault-injection suite | 0 | 8 passed |
| S4-D2 PG/process suite | 0 | 16 passed |
| Broader replay/idempotency | 0 | 176 passed |
| Full with PG | 0 | 5580 passed, 11 skipped, 2 warnings |
| Full without PG | 0 | 5564 passed, 27 skipped, 2 warnings |
| Ruff | 0 | All checks passed |
| mypy | 0 | No issues found |
| `uv lock --check` | 0 | Lock consistency passed |
| `git diff --check` | 0 | No whitespace errors |

## 6. Remaining boundaries

- Real provider response-loss.
- Real provider acceptance.
- Admin mutation authority removed bypass.
- Owner reconciliation.
- Immutable evidence storage/key custody.

## 7. Operational confirmations

- No Git mutation.
- No real provider call.
- No production database/queue/provider operation.
- No SabiCrew access.
- No `.env`, credential or secret access.
- Disposable PostgreSQL stopped after verification.
