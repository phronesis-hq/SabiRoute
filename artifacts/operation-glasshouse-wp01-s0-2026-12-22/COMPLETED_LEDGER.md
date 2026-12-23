# Operation Glasshouse — WP-01 / S0 COMPLETED ledger

**Slice:** WP-01 / S0 — account persistence (Phase 58, assigned under AR-OD-A9).
**Spec:** `docs/planning/S0_ACCOUNT_PERSISTENCE_SCOPE_SPEC.md` — accepted 2026-12-22 (owner), recorded in `docs/planning/APPROVALS.md` lines 1308–1322 ("Operation Glasshouse S0 — Account persistence scope spec: Accepted (2026-12-22, owner) — Phase 58").
**Branch / HEAD:** `feat/operation-compass-c0-source-typing` @ `e3c0730` — unchanged; no branch, commit, merge, rebase or push.
**Gate result:** PASS (see checklist below). **Status:** BUILT — accepted; owner declaration of overall completion is the owner's act.

## Ledger row

| WP | Phase (owner-assigned) | Spec accepted (APPROVALS.md heading + date) | Commands run (full, with result counts) | Evidence paths | Gate result | Date |
|---|---|---|---|---|---|---|
| WP-01 / S0 | 58 | `## Operation Glasshouse S0 — Account persistence scope spec: **Accepted (2026-12-22, owner) — Phase 58**` (APPROVALS.md:1308, 2026-12-22) | `.venv/bin/python -m pytest -q --ignore=tests/test_harness_conformance_r2b.py` → **5076 passed, 11 skipped, 1 warning in 179.83s**; `.venv/bin/python -m pytest -q tests/test_harness_conformance_r2b.py` → **2 failed, 16 passed** (the two known pin-drift tests: `test_pinned_versions_are_what_the_runners_report`, `test_claude_code_conformance_passes`); focused suites → **173 passed, 1 skipped**; `SABIROUTE_TEST_PG_URL=postgresql://airm2@/s0_glasshouse_test?host=/tmp .venv/bin/python -m pytest -q tests/test_s0_account_persistence.py` → **20 passed**; `.venv/bin/ruff check src tests` → **All checks passed!** (exit 0); `.venv/bin/mypy src` → **Success: no issues found in 357 source files**; reverse-SQL proof on scratch SQLite → clean | `artifacts/operation-glasshouse-wp01-s0-2026-12-22/` | PASS | 2026-12-22 |

## Evidence files

| File | Content |
|---|---|
| `full_suite_excl_pindrift.log` | full suite excluding the pin-drift file (5076 passed) |
| `focused_suites.log` | S0 + migration + schema + usage-source + key/TBR-14/C0/contract suites (173 passed, 1 PG skip) |
| `s0_tests_pg.log` | S0 file against local scratch Postgres `s0_glasshouse_test` (20 passed) |
| `ruff_check_src_tests.log` | `ruff check src tests` |
| `mypy_src.log` | `mypy src` |
| `rollback_proof.txt` | forward upgrade, reverse SQL (`DROP COLUMN` ×3, `DROP TABLE` ×5), legacy key row survives |

## What was built

| File | Change |
|---|---|
| `src/sabiroute/security/store.py` | Five tables `_ORGANISATIONS`, `_WORKSPACES`, `_MEMBERS`, `_MEMBER_ROLES`, `_INVITATIONS`; three nullable columns `organisation_id`, `workspace_id`, `owner_member_id` on `_API_KEYS`; revisions `0010-s0-account-tenancy`, `0011-s0-api-key-ownership`; `_migrate_api_key_ownership_columns` (PG `ADD COLUMN IF NOT EXISTS` + index `IF NOT EXISTS`, else inspector path); registered in `_schema_tables()`, `CORE_TABLES`, `_REQUIRED_COLUMNS`, `check_schema` required list; called from `ensure_schema_in_connection` |
| `src/sabiroute/security/tenancy_store.py` (new) | `SqlTenancyStore` / `TenancyStore` protocol, dataclasses, `TenancyError` / `TenancyConflictError`, `normalise_slug`, `normalise_email`, `open_tenancy_store`; SQLite `PRAGMA foreign_keys=ON` listener so the accepted `ON DELETE CASCADE` on member roles holds on SQLite; not imported by `main.py`, `gateway.py` or any router (tested) |
| `tests/test_s0_account_persistence.py` (new) | 19 SQLite tests + 1 Postgres-opt-in test (skips without `SABIROUTE_TEST_PG_URL`) |
| `tests/test_store_migrations.py` | +2 tests: S0 revisions appended after 0009; defensive column migration on Postgres |
| `tests/test_schema_validators.py` | hand-built core fixture and Core inventory contract extended with the five S0 tables |
| `tests/test_usage_source.py` | exact `SCHEMA_MIGRATIONS` chain assertion extended with 0010/0011 |
| `docs/planning/APPROVALS.md` | S0 acceptance entry, lines 1307–1322 |
| `docs/planning/S0_ACCOUNT_PERSISTENCE_SCOPE_SPEC.md` | Status line only: "Accepted (2026-12-22, owner) — Phase 58 (assigned under AR-OD-A9); recorded in `docs/planning/APPROVALS.md`" |

## Schema summary

| Object | Kind | Notes |
|---|---|---|
| `sabiroute_organisations` | table | `id` PK, `name`, `slug` UNIQUE, `status` default `active`, `created_at` |
| `sabiroute_workspaces` | table | FK `organisation_id` RESTRICT; UNIQUE (`organisation_id`, `slug`); `is_default` default false; partial unique index `uq_sabiroute_workspaces_one_default` (SQLite + PG `WHERE is_default`) |
| `sabiroute_members` | table | FK RESTRICT; UNIQUE (`organisation_id`, `email`); `password_hash` NULL; `status` default `invited` |
| `sabiroute_member_roles` | table | FK org RESTRICT, FK member **ON DELETE CASCADE**; UNIQUE (`member_id`, `scope_type`, `scope_id`, `role`) |
| `sabiroute_invitations` | table | FK RESTRICT; `workspace_ids` JSON NULL; `token_hash` UNIQUE NULL (never issued here); index (`organisation_id`, `email`) |
| `sabiroute_api_keys` | 3 nullable columns | `organisation_id`, `workspace_id`, `owner_member_id`, each indexed; no backfill; no FK |

## Gate checklist (§6.2 of the blueprint)

- [x] Accepted scope spec in `APPROVALS.md`; phase number 58 assigned at acceptance.
- [x] Focused suites green; full suite 5076 passed / 11 skipped excluding `test_harness_conformance_r2b.py`; that file shows only its 2 known pin-drift failures.
- [x] `ruff check src tests` clean; `mypy src` clean (357 files).
- [x] PostgreSQL run green on a scratch database; revisions idempotent (re-run recorded once); `check_schema` passes; reverse SQL exercised.
- [x] Flag-off proof: no config key added; `CloudAccountSettings`, `ConsoleSettings`, `BillingSettings`, `SourceTypingSettings` defaults false (tested); no route added (37 admin routes unchanged; `tenancy_store` not imported by `sabiroute.main`).
- [x] No flag flipped; TBR-14 routes untouched; no write route added.
- [x] No secret material in diff/tests/evidence.
- [x] Security review note: not applicable to WP-08-class reads; cross-tenant lookups return `None`, repos carry no secrets.
- [x] Evidence pack `artifacts/operation-glasshouse-wp01-s0-2026-12-22/`.
- [x] Rollback note: additive; revert commit; reverse SQL recorded in `rollback_proof.txt`.
- [x] No commit/push/merge/branch switch made.
- [x] Owner record: ledger row written; owner declaration is the owner's.

## Not proven / open items

- PostgreSQL `ensure_schema` on an *existing* pre-S0 database (ALTER path on a populated table) was exercised through the SQLite inspector path and the fake-Postgres driver test, not against a populated Postgres table. `[BE-check]` on a staging clone before relying on it.
- RLS policies on the five tenant tables: not created. The blueprint's P-01 (predicate text) is `PROPOSED — owner confirmation needed` and the S0 spec does not name a policy; nothing reads these tables yet.
- Non-`admin.py` router count (BE-04): the S0 contract test asserts the `api/admin.py` surface only (37 routes, as before).
- The full-suite skip count (11) is unchanged from the plan's expectation; 1 warning unresolved (pre-existing).
- `.impeccable/config.json` shows modified again at 10:38:46 — a `marquee` suppression added by a "codex reviewer", not by this build; left untouched.
