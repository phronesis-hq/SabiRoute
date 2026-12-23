# Compass — Phase 15 A-A11 target-size fix (2026-12-23)

Scope: Compass presentation/test/probe + evidence only. No commits, branches, merges or pushes.
`PHASE_MAP.md`, `APPROVALS.md`, Glasshouse G-WP-05B, Lantern, S4b, flags and unrelated work untouched.

## What was wrong

`tests/test_phase15_a11_target_size.py` errored in fixture setup under the full suite
(`artifacts/operation-glasshouse-g-wp05b-2026-12-23/pytest-full.log`, 11:34):
75 `a.nav-item` targets measured 207x42 in `web/dashboard` (the bundle served by
`scripts/phase15_console_table_probe.mjs`), and the ~68 KB probe JSON was cut off at 65,466 bytes
through pytest's stdout pipe (Node's `process.exit()` drops buffered stdout on POSIX pipes).

## Fix

- `scripts/phase15_console_table_probe.mjs`
  - targets scenario prints compact JSON (26,503 bytes; was 64,684 pretty-printed).
  - stdout is flushed before `process.exit()` (`flushOut()` on `process.stdout`).
  - Target-size assertion unchanged: floor 44, self-test 24x24 control still required to fail.
- `web/dashboard/dashboard.css` `.nav-item` carries `min-height: 44px` (already present in the
  working tree when this pass started; measured 207x44 in all five views, 75 instances).
  No Compass console file (`web/compass/*`) needed a change: its nav uses `.nav-link`.

## Evidence

| File | Result |
|---|---|
| `targets-probe.json` / `.stderr` | 4/4 checks; 166 targets; 75 nav items min 207x44; 0 undersized; exit 0 |
| `focused_suites.log` | 45 passed (target-size 4, static, route-registry, a11y-contract, budgets-contract) |
| `live_a11y.log` | 1 passed (live a11y harness, EXPECTED_CHECKS = 28) |
| `full_suite.log` | 5435 passed, 11 skipped, 0 failed, 0 errors (excl. `tests/test_harness_conformance_r2b.py`) |
| `node-check.log` | `node --check` clean |
| `probe.diff` | diff of probe script |

## Not verified

- Nav height at widths below 1440 was not re-measured; the base `.nav-item` rule's `min-height: 44px`
  is not overridden by any media query (inspected).
- `web/dashboard/dashboard.css` was being edited concurrently during this pass (mtime 11:48, after the
  11:34 failing log); its uncommitted diff remains untouched by this work.
