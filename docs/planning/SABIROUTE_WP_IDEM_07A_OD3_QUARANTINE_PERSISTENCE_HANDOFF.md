# SabiRoute — S4-D2-04 / S4R-01 OD-3 Quarantine Persistence: File-by-File Handoff

Date: 2026-12-31. Branch `main`. Scope: the owner's separate schema/migration
authorization for **OD-3 only** — the three additive quarantine columns and the
guarded single-row quarantine operation (consolidated prerequisites decision,
OD-1–OD-4 Option 1). Findings S4-D2-04, S4R-01, IDEM-07AR-01, S4R-08 and
S4-D2-05 remain OPEN. **No activation.**

This report supersedes nothing. It is linked from the two additive register
notes added on 2026-12-31 (master security register before §5.10, WP00 defect
register before §6), and it records the implementation of OD-3 as approved in
`SABIROUTE_WP_IDEM_07A_PROVENANCE_ACTIVATION_PREREQUISITES_OWNER_DECISION_BRIEF.md`.

---

## 1. Git state

| | Initial | Final |
|---|---|---|
| Branch | `main` | `main` |
| HEAD | `c961d9a3a70d5ab82a1c78ced8ed586f010cda33` | `c961d9a3a70d5ab82a1c78ced8ed586f010cda33` (unchanged) |
| `git status --porcelain` lines | 354 | 356 (+1 test file, +1 register note edit counted in place, +this handoff) |
| `git diff --check` | clean | clean |

No Git mutation of any kind was performed: no commit, stage, push, pull, fetch,
checkout, switch, branch, tag, worktree, reset, rebase, stash or clean. All
pre-existing tracked and untracked changes were preserved.

## 2. Files read (evidence base)

| File | What was taken from it |
|---|---|
| `docs/planning/SABIROUTE_WP_IDEM_07A_PROVENANCE_ACTIVATION_PREREQUISITES_OWNER_DECISION_BRIEF.md` | P4/P6 section: OD-3 Option 1 approved (three additive columns + guarded single-row operation, as one separate future authorization); the recorded A–G decisions |
| `docs/planning/SABIROUTE_WP_IDEM_07A_QUARANTINE_PERSISTENCE_AND_RETENTION_DESIGN_PROPOSAL.md` | §2.1 state vocabulary, §2.2 fixed reason enum and no-inference rule, §2.3 snapshot carrier, §2.4 retention, §3 exact schema shape |
| `SabiRoute OSS v1 — Evidence-First Release Inventory Audit/SABIROUTE_MASTER_SECURITY_REGISTER.md` | Prior Phase 1/Phase 2/gap-closure/acceptance/decision notes; insertion point before §5.10 |
| `SabiRoute OSS v1 — Evidence-First Release Inventory Audit/SABIROUTE_WP00_MASTER_DEFECT_REGISTER.md` | Same note series; insertion point before §6 |
| `src/sabiroute/queue/store.py` | `_SCHEMA`, the additive `ALTER TABLE` upgrade path in `_connect`, `QueueEntry`/`_row`, state constants, `purge`, `_transition`, `pause`/`resume`/`cancel`, `drain`/`drain_one` |
| `src/sabiroute/queue/eligibility.py` | `_origin_pair_valid`, `is_origin_provenance_eligible`, `is_replay_eligible` (the `state == "pending"` gate) |
| `src/sabiroute/security/store.py` | PostgreSQL schema/migration conventions (`_migrate_idempotency_queue_columns`, `ensure_schema`); confirmed `queue_entries` has **no** PostgreSQL counterpart |
| `src/sabiroute/migrate.py` | The explicit migration entry point; schema changes are never applied at startup |
| `tests/test_schema_validators.py` | Validator convention (PostgreSQL product tables only) |
| `tests/test_s4r08_outcome_persistence_outage_regression.py` | The `SABIROUTE_TEST_PG_URL` skip convention (loopback, `test` in the name, exact database) |
| `tests/test_s4_d2_04_phase2_gap_closure.py` | Row-insertion and counting-executor helper conventions |

## 3. Files changed

### `src/sabiroute/queue/store.py`

| Symbol | Lines (final) | Change |
|---|---|---|
| `QUARANTINED` | 43 | New terminal state constant, labelled "never authority" |
| `STATES` | 45-54 | `QUARANTINED` appended; existing seven states unchanged and in the same order |
| `QUARANTINE_REASONS` | 57-63 | The fixed five-value reason enum |
| `_SCHEMA` | 100-102 | Three additive columns in the fresh table DDL |
| `QueueEntry` | 137-139 | Three nullable reference fields |
| `_quarantine_shape_matches` | 214-236 | Guard: the reason must describe the row's stored shape; no inference, no backfill |
| `_row` | 244-246 | Reads the three columns |
| `_connect` upgrade path | 333-352 | Additive `ALTER TABLE` for the three columns on existing databases (no DEFAULT, no backfill) |
| `QueueStore.quarantine` | 736-780 | The guarded single-row operation |

`quarantine()` refuses, in order: unknown reason (`invalid_reason`); missing
evidence reference or authorization (`quarantine_unauthorized`); unknown id
(`unknown_job`); any state other than `pending` (`invalid_state`); a reason the
row's shape does not match (`quarantine_not_applicable`); and a lost guarded
UPDATE (`invalid_state`, `quarantine_row_changed`). Its UPDATE touches only
`state`, `quarantine_reason`, `quarantine_snapshot_ref` and `quarantined_at`,
guarded by `WHERE queue_id = ? AND state = 'pending'`.

### `src/sabiroute/queue/eligibility.py`

| Symbol | Lines (final) | Change |
|---|---|---|
| `is_origin_provenance_eligible` | 38-41 | Returns `False` for a `quarantined` row, so it is never expired, deleted or resumed. Every other branch is unchanged |

`is_replay_eligible` was **not** changed: it already requires `state == "pending"`,
which makes `quarantined` terminal and non-replayable without weakening any
existing check.

### `tests/test_s4_d2_04_od3_quarantine_persistence.py` (new, 485 lines)

14 tests: 13 pass, 1 PostgreSQL skip when `SABIROUTE_TEST_PG_URL` is unset.

| Test | Line | Asserts |
|---|---|---|
| `test_fresh_schema_has_the_three_columns` | 116 | Fresh schema has all three columns |
| `test_upgrade_path_adds_columns_and_keeps_existing_rows` | 122 | A pre-change database gains the columns; its legacy row keeps `pending` and NULL quarantine fields |
| `test_new_columns_have_no_default_and_no_backfill` | 163 | All three columns have a NULL default |
| `test_quarantine_accepts_an_allowed_stored_reason` | 179 | Stores reason/snapshot/timestamp; scope and origin untouched |
| `test_reason_enum_is_fixed` | 204 | The enum is exactly the five approved values |
| `test_each_storable_reason_in_the_fixed_enum` | 214 | Each of the five reasons is storable on a matching row shape |
| `test_quarantine_rejects_an_invalid_reason` | 260 | `invalid_reason`; row stays `pending` |
| `test_quarantine_refuses_without_authorization_or_evidence` | 280 | `quarantine_unauthorized`; row stays `pending` |
| `test_quarantine_refuses_a_reason_the_row_does_not_match` | 299 | `quarantine_not_applicable`; row stays `pending` |
| `test_quarantine_is_single_row_and_only_from_pending` | 316 | One row per call; non-pending refused; unknown id refused |
| `test_quarantined_row_is_terminal_and_not_replayable` | 364 | `is_replay_eligible` False; `drain_one` returns `quarantined`; `drain` replays 0; executor never called |
| `test_quarantine_never_grants_authority` | 391 | Resume refused; `purge` marks 0 and deletes 0; row stays `quarantined` |
| `test_quarantine_does_not_alter_ordinary_pending_rows` | 415 | A live ordinary row stays replay-eligible and alone in `would_replay`; state counts split correctly |
| `test_queue_entries_is_sqlite_only_and_postgres_schema_is_unaffected` | 467 | Skips cleanly without the URL; with it set, PostgreSQL schema applies and holds no `queue_entries` table |

### Registers (additive notes only)

One dated additive note each, verified present exactly once:
`SABIROUTE_MASTER_SECURITY_REGISTER.md` (before §5.10) and
`SABIROUTE_WP00_MASTER_DEFECT_REGISTER.md` (before §6). No ID redefined, no
finding closed, no prior note altered.

## 4. Migration name / revision

**No named revision exists or was added.** The repository has two schema
mechanisms and neither takes a named revision for this table:

- SQLite `queue_entries`: columns are added by the store's own additive
  `ALTER TABLE … ADD COLUMN` path inside `QueueStore._connect` (the same
  convention as `execution_scope`, `admission_origin` and the nine `authority_*`
  columns). Fresh databases get the columns from `_SCHEMA`; existing databases
  get them from the `ALTER TABLE` loop. There is no Alembic, no revision chain
  and **no downgrade/reverse-SQL convention** anywhere in the repository, so no
  reverse SQL was written.
- PostgreSQL: `queue_entries` does not exist there, so `sabiroute_schema_versions`
  gained no revision and `ensure_schema` was unchanged. The authoritative
  PostgreSQL schema is untouched (pinned by the PG-gated test).

## 5. Commands and results

| Command | Result |
|---|---|
| `./.venv/bin/python -m pytest tests/test_s4_d2_04_od3_quarantine_persistence.py -q` | **13 passed, 1 skipped** (PG skip), exit 0 |
| `pytest` on the 14-file S4-D2 / FS-013 / P7 / S4R-08 / schema selection, URL unset | **196 passed, 2 skipped**, exit 0 |
| `set -a; . /tmp/s4r08-test-env; set +a` then `pytest` on the OD-3 + S4R-08 + WP-IDEM-06 PG selection | **33 passed**, exit 0 |
| Broad `-k "queue or job or scheduler or provenance or s4_d2 or s4r08 or idem or eligibility or schema"` | **463 passed, 5218 deselected**, exit 0 |
| Full `pytest tests/ -q` (URL unset) | **5648 passed, 31 skipped, 2 failed** — both failures in `tests/test_harness_conformance_r2b.py`, pinned Claude Code CLI `2.1.347` vs installed `2.1.358`; unrelated to this change |
| `ruff check` on the three touched files | All checks passed |
| `mypy` on `store.py`, `eligibility.py` | Success: no issues found in 2 source files |
| `git diff --check` | Clean, exit 0 |

Environment: PostgreSQL **17.10 (Homebrew)**, loopback, database
`sabiroute_test_s4r08`; credentials sourced from `/tmp/s4r08-test-env` in the
same shell and never printed or logged. Redis was not used. No live or paid
provider call, no production resource, no dependency/workflow/secret change, no
P1/P2 provisioning, no activation, no SabiCrew access.

## 6. Residual risks

- `snapshot_ref` is a stored string reference only. Nothing verifies that it
  points at a real WORM object, because the evidence log and WORM store are P1
  infrastructure that remains unauthorized and unprovisioned. The column is a
  label; it grants nothing.
- `authorized_by` is a stored identity string. No authorization record, digest
  or external verification exists yet; where per-ID disposal authorizations live
  is one of the four unresolved owner questions.
- `quarantine` is callable from any code that holds a `QueueStore`. It is
  guarded by shape, state and required arguments, not by an authentication or
  audit boundary; no HTTP surface exposes it and none was added.
- The `reconciliation_pending` reason matches on `last_error_class ==
  "provider_outcome_unknown"`. That is the store's own marker, not an external
  reconciliation record.
- Two full-suite failures remain in `tests/test_harness_conformance_r2b.py` from
  the pinned CLI version in this environment. They predate this change and were
  not touched.
- Project-wide `ruff check .` and `mypy .` still report pre-existing findings in
  untouched dirty-worktree files; validation was scoped to the touched files.

## 7. Remaining owner decisions (all still open)

1. Where per-ID disposal authorization records live (external signed log vs a
   companion `quarantine_authorizations` table vs both).
2. Legal-hold interaction with disposal-authorization processing.
3. Whether the `quarantined` vocabulary and disposal mechanism extend to newly
   blocked rows or only to legacy historical rows.
4. Disposal "proof" artifact format.
5. Activation itself, and P1 (durable signed-record/evidence/WORM stores) and P2
   (real KMS key custody) provisioning — all separately unauthorized.