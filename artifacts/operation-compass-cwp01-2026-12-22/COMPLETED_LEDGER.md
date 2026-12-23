# Operation Compass — C-WP-01 COMPLETED ledger

**Slice:** Operation Compass C-WP-01 — Customer webapp foundation (Phase 78, assigned under AR-OD-A9).
**Spec:** `docs/planning/C_WP01_CUSTOMER_WEBAPP_FOUNDATION_SCOPE_SPEC.md` — Status: Accepted (2026-12-22, owner) — Phase 78.
**Owner acceptance:** `docs/planning/APPROVALS.md:1367-1391` (`Operation Compass C-WP-01 — Customer webapp foundation`), verbatim owner message recorded 2026-12-22.
**Branch / HEAD:** `feat/operation-compass-c0-source-typing` @ `e3c0730`; no branch, commit, merge, rebase, or push.
**Gate result:** PASS (see checklist below). **Status:** BUILT — accepted; owner declaration of overall completion is the owner's act.

| Slice | Operation / Run ID | Spec accepted (date/ref) | Commands run | Evidence path(s) | Gate result | Date |
|---|---|---|---|---|---|---|
| C-WP-01 | Compass / `C-WP-01` | Accepted 2026-12-22 — Phase 78 — `APPROVALS.md:1367-1391`; spec Status line Accepted | Focused: `.venv/bin/python -m pytest -q tests/test_compass_webapp_static.py tests/test_compass_route_registry.py tests/test_compass_a11y_contract.py` → 20 passed; Live a11y: `.venv/bin/python -m pytest -q tests/test_compass_a11y_tree.py` → 1 passed, harness 12/12; Full: `.venv/bin/python -m pytest -q -p no:cacheprovider --ignore=tests/test_harness_conformance_r2b.py` → 5,183 passed, 11 skipped; `ruff check` new C-WP-01 tests → clean; `node --check web/compass/compass.js` and `scripts/compass_a11y_tree_verify.mjs` → OK; `mypy src` → clean (362 files) | `artifacts/operation-compass-cwp01-2026-12-22/` (`focused_tests.log`, `a11y_tree_test.log`, `a11y-tree.json`, `shots/`, `full_suite_excl_pindrift.log`, `ruff_new_tests.txt`, `node-check.txt`, `mypy.txt`, `no_secret_scan.txt`, `pre_hashes.json`, `protected_delta.json`, `not_proven.md`, `rollback.txt`) | PASS | 2026-12-22 |

## What was built

- New `web/compass/index.html`: customer shell, skip link, banner/navigation/main/contentinfo landmarks, 23-route embedded JSON registry (`base: "/portal/"`), route announcer, no network/storage/secrets.
- New `web/compass/compass.css`: customer design-system tokens (dark default + light prefers-color-scheme override), shell/layout, shared component/state classes, focus-visible, prefers-reduced-motion, 1440/390 responsive rules.
- New `web/compass/compass.js`: zero-build hash router; 23 routes; activity tab fallback (`overview|trends|explore`, guardrails rejected to overview); allowed query filter; disabled/auth-shell/not-found renderers; non-submitting auth shells; mobile nav disclosure; dialog focus-trap helpers; no fetch/storage/innerHTML.
- New `web/compass/design-system.html`: static component/state preview, no live data.
- New `scripts/compass_a11y_tree_verify.mjs`: Chrome CDP accessibility-tree harness, `EXPECTED_CHECKS = 12`, optional `--out`/`--shots-dir`, no admin key.
- New tests: `tests/test_compass_webapp_static.py`, `tests/test_compass_route_registry.py`, `tests/test_compass_a11y_contract.py`, `tests/test_compass_a11y_tree.py`.
- Evidence: `a11y-tree.json` (12/12 passed, 0 failed), 12 screenshots (`portal-{overview,signin,design-system}-{dark,light}-{1440,390}.png`), logs, hashes, delta, rollback/not-proven notes.
- Spec/acceptance: C-WP-01 spec Status → Accepted (2026-12-22, owner) — Phase 78; all route references amended to `/portal/`; §11 checkboxes ticked; `APPROVALS.md:1367-1391` acceptance recorded verbatim.
- No FastAPI `/portal/` mount added (deferred, P-CWP01-06). No edits to `web/dashboard/`, `src/sabiroute/`, `config/`, `PHASE_MAP.md`, accepted docs/specs beyond the acceptance entry and spec amendment, or existing tests.

## Untouched / concurrent-work note

C-WP-01 wrote only the files listed above plus `docs/planning/APPROVALS.md` (acceptance entry) and `docs/planning/C_WP01_CUSTOMER_WEBAPP_FOUNDATION_SCOPE_SPEC.md` (status/route/checkbox amendments). Concurrent Glasshouse S1 and Lantern work was active during the build; `protected_delta.json` records 3 changed protected files outside C-WP-01 scope (`src/sabiroute/api/tenant_admin.py`, `tests/test_schema_validators.py`, `web/dashboard/dashboard.css`). No C-WP-01 command edited those paths.

## Unresolved / not proven

- No live auth/data; no FastAPI `/portal/` mount; automated a11y is not a human screen-reader pass; full-repo `ruff check .` includes pre-existing/untracked and concurrent-slice errors outside C-WP-01 (`ruff_src_tests.txt`: 4 errors in existing tests; new C-WP-01 tests clean).
