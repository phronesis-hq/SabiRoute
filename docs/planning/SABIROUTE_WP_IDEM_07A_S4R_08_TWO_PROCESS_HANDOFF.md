# S4R-08 two-process recovery regression — file-by-file handoff (2026-12-31)

Owner-authorized task: add exactly one opt-in PostgreSQL-gated pytest regression using two real
spawned worker processes for recovery after a PostgreSQL outcome-write loss (S4R-08 / S4-D2-05).
Supersedes nothing; complements the accepted in-process regression
(`tests/test_s4r08_outcome_persistence_outage_regression.py`) whose second worker was in-process.
Findings remain OPEN.

## Git state

| | Initial | Final |
|---|---|---|
| Branch | `main` | `main` |
| HEAD | `c961d9a3a70d5ab82a1c78ced8ed586f010cda33` | `c961d9a3a70d5ab82a1c78ced8ed586f010cda33` (unchanged) |
| Worktree | deliberately dirty (pre-existing tracked + untracked) | same, plus the files below |

No Git mutation of any kind was performed. `git diff --check`: clean (exit 0). All pre-existing
changes and untracked files preserved.

## Files changed (all additive; no production source changed)

1. **`tests/test_s4r08_two_process_recovery_regression.py` — CREATED** (~340 lines, 1 test).
   Symbols: `_pg_url` (skip gate: unset / non-loopback / DB name lacks "test" / DB is not
   `sabiroute_test_s4r08`), `_psycopg_url`, `_authority_row`, `_worker_a`, `_worker_b`,
   `test_two_process_recovery_after_outcome_write_loss`.

2. **`SabiRoute OSS v1 — Evidence-First Release Inventory Audit/SABIROUTE_MASTER_SECURITY_REGISTER.md` — MODIFIED**
   (§5.9, one dated additive entry after the in-process regression entry). Statuses unchanged.

3. **`SabiRoute OSS v1 — Evidence-First Release Inventory Audit/SABIROUTE_WP00_MASTER_DEFECT_REGISTER.md` — MODIFIED**
   (one dated additive entry after the in-process regression entry). S4R-08 row unchanged.

4. **`docs/planning/SABIROUTE_WP_IDEM_07A_S4R_08_TWO_PROCESS_HANDOFF.md` — CREATED** (this file).

## Files read (baseline and code study)

- Both registers — S4R-08 / S4-D2-05 sections, including the prior 2026-12-31 entries.
- `docs/planning/SABIROUTE_WP_IDEM_07A_S4R_08_CHECKED_IN_REGRESSION_HANDOFF.md` (the accepted
  in-process handoff; baseline confirmed present).
- `tests/test_wp_idem_06_postgres.py` — two-process precedent:
  `test_disposable_postgres_outcome_write_loss_requires_reconciliation` (:1161-1330; worker A
  in-process, worker B spawned), `_pg_unknown_outcome_recovery_worker` (:172-250), skip-gate
  `_pg_url` (:28-38), `_store` (:41-48), statement-matched `terminate_outcome_write` listener
  (:1182-1208).
- `tests/test_s4r08_outcome_persistence_outage_regression.py` — the accepted in-process regression.
- Previously studied (unchanged, not re-read this turn): `src/sabiroute/commands.py:507-802`
  (`_replay_entry`), `src/sabiroute/idempotency.py` (bind/claim/authorize/complete/recovery),
  `src/sabiroute/queue/store.py` (`drain_one`, `enqueue_ordinary_completion`).

## Baseline confirmation

- Registers carry S4R-08 PARTIAL / S4-D2-05 open; the prior in-process regression and its handoff
  are present and accepted. No prior two-spawned-process version existed (`ls tests/` + grep).
- `/tmp/s4r08-test-env` present, mode 600; variable names only checked, values never printed.

## Multiprocessing topology

- Parent (pytest process): creates the test store, wipes `_IDEMPOTENCY_OPERATIONS`, generates the
  queue ID and fingerprint, spawns worker A, verifies its result and the PG row, expires the
  synthetic lease, spawns worker B, asserts the recovery dict, cleans up in `finally`.
- **Worker A** (`multiprocessing.Process`, macOS default spawn context): sets
  `DATABASE_URL` / `SABIROUTE_IDEMPOTENCY_BLIND_INDEX_KEY` in its own environment, binds the
  synthetic queue authority, enqueues the SQLite row, replays via `drain_one` → `_replay_entry`
  through the fake accepting provider, fails the outcome write, then exits normally
  (`exitcode 0`).
- **Worker B** (second `multiprocessing.Process`): fresh store instance; recovery decision,
  claim, stale authorization, stale completion, direct replay, drain. Zero provider calls.
- Results flow parent←worker through `multiprocessing.Queue`; workers join with timeouts and are
  terminated in `finally` if alive.

## Fault-injection method

Statement-matched SQLAlchemy `Engine`-level `before_cursor_execute` listener inside worker A:
fires only after fake-provider acceptance, only on the outcome UPDATE
(`update sabiroute_idempotency_operations` + `response_fingerprint`), reads the executing
connection's `pg_backend_pid()`, and calls `pg_terminate_backend(:pid)` from a second pooled
connection of the same engine. Only `sabiroute_test_s4r08` backends are affected; the system
PostgreSQL server was never stopped, restarted or reconfigured. Termination asserted
`{"attempted": True, "succeeded": True}`.

## Commands and results (all `./.venv/bin/python`; env sourced via
`set -a; . /tmp/s4r08-test-env; set +a`; URLs/password never echoed)

| Command | Result | Exit |
|---|---|---|
| `pytest tests/test_s4r08_two_process_recovery_regression.py -q` | 1 passed | 0 |
| same, re-run after lint fixes | 1 passed | 0 |
| `pytest` new + in-process S4R-08 + `test_wp_idem_06_postgres.py` + 3 S4-D2 suites | 50 passed | 0 |
| `env -u SABIROUTE_TEST_PG_URL pytest <new file> -q -rs` | 1 skipped (reason shown) | 0 |
| `ruff check <new file>` | All checks passed | 0 |
| `mypy <new file>` | Success, no issues | 0 |
| `git diff --check` | clean | 0 |

One lint iteration: unused top-level `QueueStore` import and a stale `type: ignore` removed;
no behaviour change. No product defect was reproduced; no production source modified.

## Environment facts

- PostgreSQL **17.10** (Homebrew), loopback, database **`sabiroute_test_s4r08`** only.
- Fake providers only; zero live/paid calls; no production resources; no SabiCrew access;
  no schema/migration/dependency/workflow/secret changes; no activation. Redis DB 15 not needed.
- Teardown deletes the synthetic authority row and disposes engines; the SQLite queue lives under
  pytest `tmp_path`.

## Residual risks / scope limits

- Covers one scoped cross-process recovery path only: not the full outage/recovery matrix,
  server restart during `complete()`, external reconciliation/evidence custody, authenticated
  Redis, historical database compatibility, or production behavior.
- Worker A exits normally rather than being killed mid-flight; process-crash-during-drain is
  separately covered by the process-exit cases in `tests/test_wp_idem_06_postgres.py`.
- The kill targets the statement-matched outcome UPDATE by SQL text; a schema change to the
  UPDATE shape would silently disable injection (test would fail loudly, not pass falsely).
- Not exactly-once evidence; no production-readiness claim. S4R-08 and S4-D2-05 remain OPEN.

## Next step

None authorized beyond this. Owner acceptance of this regression, any register status movement,
and further outage-variant evidence each require separate owner authorization.