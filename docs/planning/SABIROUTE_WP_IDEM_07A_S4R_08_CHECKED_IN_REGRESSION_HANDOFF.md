# S4R-08 checked-in regression — file-by-file handoff (2026-12-31)

Owner-authorized task: add one opt-in PostgreSQL-gated pytest regression encoding the
scoped connection-loss outcome-persistence drill (S4R-08 / S4-D2-05). Findings remain OPEN.

## Git state

| | Initial | Final |
|---|---|---|
| Branch | `main` | `main` |
| HEAD | `c961d9a3a70d5ab82a1c78ced8ed586f010cda33` | `c961d9a3a70d5ab82a1c78ced8ed586f010cda33` (unchanged) |
| Worktree | deliberately dirty (pre-existing tracked + untracked) | same, plus the files below |

No Git mutation of any kind was performed (no commit/stage/push/checkout/etc.).
`git diff --check`: clean (exit 0). All pre-existing local changes and untracked files preserved.

## Files changed (all additive; no production source changed)

1. **`tests/test_s4r08_outcome_persistence_outage_regression.py` — CREATED** (~250 lines, 1 test).
   Opt-in PG-gated regression. Symbols: `_pg_url` (skip gate: unset / non-loopback / DB name lacks
   "test" / DB is not `sabiroute_test_s4r08`), `_psycopg_url`, `_store`, `_authority_row`,
   `test_connection_loss_during_outcome_persistence_is_unknown_not_replayed`.
   Fault injection: `PostgresIdempotencyStore.complete` wrapped via `monkeypatch.setattr`; a
   SQLAlchemy `before_cursor_execute` listener fires `pg_terminate_backend` from a separate control
   engine, filtered to `datname = current_database()` and excluding the control backend itself, on
   the first statement of the first `complete()` call. Teardown (`finally`) deletes the synthetic
   authority row and disposes engines; the SQLite queue lives under pytest `tmp_path`.

2. **`SabiRoute OSS v1 — Evidence-First Release Inventory Audit/SABIROUTE_MASTER_SECURITY_REGISTER.md` — MODIFIED**
   (§5.9, after the isolated-drill paragraph, before §5.10). One dated additive entry recording the
   checked-in regression and its validation counts; explicitly marked as superseding the
   "no checked-in automated regression" gap note. Status lines unchanged (PARTIAL / OPEN).

3. **`SabiRoute OSS v1 — Evidence-First Release Inventory Audit/SABIROUTE_WP00_MASTER_DEFECT_REGISTER.md` — MODIFIED**
   (after the 2026-12-31 isolated-drill entry, before §6). One dated additive entry, same scope.
   S4R-08 row and status table unchanged.

4. **`docs/planning/SABIROUTE_WP_IDEM_07A_S4R_08_CHECKED_IN_REGRESSION_HANDOFF.md` — CREATED** (this file).

Note: the register directory `SabiRoute OSS v1 — Evidence-First Release Inventory Audit/` is
untracked in this worktree (pre-existing state, verified with `git ls-files`). The register edits
are working-tree changes to those untracked files; no tracking/staging was performed.

## Files read (read-only baseline and code study)

- Both registers (S4R-08 / S4-D2-05 sections; S4-D2-04 / S4R-01 / IDEM-07AR-01 entries).
- `docs/planning/` — S4-D2-05 stop-handoff, live-evidence handoff, S4R-A reports (grep-level only).
- `tests/test_s4_d2_provider_response_loss.py` (249 lines) — offline fake-authority coverage.
- `tests/test_wp_idem_06_postgres.py` — PG skip-gate pattern, `_store()` fixture, recovery-worker pattern.
- `src/sabiroute/commands.py:507-802` — `_replay_entry` (claim → authorize → provider → complete;
  complete-failure path raises `ProviderOutcomeUnknown`, commands.py:783-801).
- `src/sabiroute/idempotency.py` — `parse_blind_index_key` (:78-102), `bind_queue_authority`
  (:478-576), `claim_queue_authority` (:578-657), `queue_recovery_decision` (:729-871),
  `authorize_queue_invocation` (:966-1015, sets `INVOCATION_MAY_HAVE_STARTED`).
- `src/sabiroute/queue/store.py` — `enqueue_ordinary_completion` (:420), `record_outcome` (:666),
  `drain_one` (:683-799, records `provider_outcome_unknown` at :784-790).
- `src/sabiroute/queue/eligibility.py:36-85` — `is_origin_provenance_eligible`, `is_replay_eligible`.
- `src/sabiroute/providers/protocol.py:22-45` — `EngineError`, `ProviderOutcomeUnknown(EngineError)`.

## Baseline confirmation

- Registers present with S4R-08 PARTIAL / S4-D2-05 open; prior 2026-12-31 one-off drill recorded.
- Prior session added **no** checked-in regression for this drill (no matching file in `tests/`;
  confirmed by `ls tests/` and register text). No duplication or overwrite of prior work.
- `/tmp/s4r08-test-env` present, mode 600; contains `SABIROUTE_TEST_PG_URL` and
  `SABIROUTE_TEST_REDIS_URL` only (names checked, values never printed). Redis DB 15 not needed
  by this test.

## Test behaviour encoded (assertions, in order)

1. Bind synthetic queue authority in PG; enqueue ordinary completion row.
2. Fake provider invoked once and returns acceptance; drain_one records the outcome.
3. Backend termination fires exactly once during `complete()`; outcome persistence fails.
4. Queue state `replaying`, `last_error_class` `provider_outcome_unknown`.
5. PG authority state `INVOCATION_MAY_HAVE_STARTED`; not `CONFIRMED_FAILURE`.
6. Synthetic lease expired; second-worker (fresh store instance) recovery decision
   `reconciliation_required` / action `reconcile`, `invocation_allowed` false,
   `automatic_replay_allowed` false, `owner_reconciliation_required` true.
7. Second-worker claim `in_progress`; stale authorization refused; stale-generation
   completion refused.
8. Direct replay returns false; drain stays `replaying`; provider call count stays 1.

## Commands and results (all with `./.venv/bin/python`; env sourced via
`set -a; . /tmp/s4r08-test-env; set +a`; URLs/password never echoed)

| Command | Result | Exit |
|---|---|---|
| `pytest tests/test_s4r08_outcome_persistence_outage_regression.py -q` | 1 passed | 0 |
| same, re-run after lint fixes | 1 passed | 0 |
| `pytest` focused + `test_wp_idem_06_postgres.py` + 3 S4-D2 suites | 49 passed | 0 |
| `pytest` `test_wp_idem_06_postgres.py` + 3 S4-D2 suites + `test_pl12_t5_idempotency.py` | 56 passed | 0 |
| `env -u SABIROUTE_TEST_PG_URL pytest <new file> -q -rs` | 1 skipped (skip reason shown) | 0 |
| `ruff check <new file>` | All checks passed | 0 |
| `mypy <new file>` | Success, no issues | 0 |
| `git diff --check` | clean | 0 |

Iterative failures during authoring (test-side, not product defects; no production source changed):
(a) first draft fabricated authority fields without a real PG bind → claim `authority_missing`,
drain returned `pending`; fixed by calling `bind_queue_authority` first; (b) raw-SQL lease update
used the wrong table name; fixed by using the `_IDEMPOTENCY_OPERATIONS` table object.

## Environment facts

- PostgreSQL **17.10** (Homebrew), loopback, database **`sabiroute_test_s4r08`** only.
- System server never stopped/restarted/reconfigured; only `sabiroute_test_s4r08` backends were
  terminated, via `pg_terminate_backend` from a control connection, scoped by
  `datname = current_database() AND pid <> pg_backend_pid()`.
- Fake provider only (`_AcceptingEngine`); zero live/paid calls; no production resources;
  no SabiCrew access; no migrations/schema/dependency/workflow/secret changes; no activation.
- Test-only env vars set inside the test via `monkeypatch`: `DATABASE_URL` (the test PG URL) and
  `SABIROUTE_IDEMPOTENCY_BLIND_INDEX_KEY` (`hex:` of the test key), matching the explicit
  `blind_index_key=bytes(range(32))` used by the test stores so the internally created store
  fences identically.

## Residual risks / scope limits

- The "second worker" is a fresh store instance in-process, not a separate OS process;
  `tests/test_wp_idem_06_postgres.py` retains the true two-process claim evidence.
- Covers one scoped connection-loss path only: not the full outage/recovery matrix, server
  restart during `complete()` (S4R-C probe not re-run), external reconciliation/evidence custody,
  authenticated Redis, historical database compatibility, or production behavior.
- Not exactly-once evidence; no production-readiness claim. S4R-08 and S4-D2-05 remain OPEN.
- The kill fires on the first `complete()` statement; if `complete()` ever stops issuing SQL
  before its transaction begins, the injection point would need revisiting.

## Next step

None authorized beyond this. Owner acceptance of this regression, any register status movement,
and further outage-variant evidence each require separate owner authorization.