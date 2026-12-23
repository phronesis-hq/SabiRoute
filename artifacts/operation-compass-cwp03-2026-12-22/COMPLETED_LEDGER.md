# Operation Compass — C-WP-03 COMPLETED ledger

**Slice:** Operation Compass C-WP-03 — Overview and Activity (customer analytics) shell (Phase 81, owner-assigned under AR-OD-A9).
**Spec:** `docs/planning/C_WP03_OVERVIEW_ACTIVITY_SCOPE_SPEC.md` — Accepted (2026-12-22, owner) — Phase 81; recorded verbatim in `docs/planning/APPROVALS.md:1499` under "Operation Compass C-WP-03"; §11 gate ticked.
**Branch / HEAD:** `feat/operation-compass-c0-source-typing` @ `e3c0730` — unchanged; no branch, commit, merge, rebase or push.
**Gate result:** PASS for the C-WP-03 fence (see table). **Status:** COMPLETE (builder gate passed; owner closure entry in `APPROVALS.md`/`PHASE_MAP.md` is the owner's act and not yet recorded).

## Ledger row

| WP | Phase (owner-assigned) | Spec accepted (APPROVALS.md heading + date) | Commands run (full, with counts) | Evidence paths | Gate result | Date |
|---|---|---|---|---|---|---|
| C-WP-03 | 81 | `## Operation Compass C-WP-03 — Overview and Activity (customer analytics): Accepted (2026-12-22, owner) — Phase 81` (`APPROVALS.md:1499`, 2026-12-22) | Focused Compass suites (static, route-registry, a11y-contract, auth-contract, activity-contract, portal-mount) → **35 passed**; live a11y harness `tests/test_compass_a11y_tree.py` → **1 passed, 20/20 checks (C17–C20 pass)**; `node --check` compass.js + compass_a11y_tree_verify.mjs → OK; `ruff check` on touched Compass tests → **All checks passed**; `mypy src` → **no issues, 366 files**; full suite `--ignore=tests/test_harness_conformance_r2b.py` → **5260 passed, 1 failed, 11 skipped** (the one failure, `tests/test_phase15_a11y_tree_census.py::test_accessibility_tree_census` 25/26, is the concurrent Lantern Wave 4 operator-console harness in this dirty tree and passes when rerun in isolation; no Compass test failed) | `artifacts/operation-compass-cwp03-2026-12-22/` | PASS (C-WP-03 fence) | 2026-12-22 |

## Evidence files

| File | Content |
|---|---|
| `full_suite_excl_pindrift.log` | full pytest excluding the known pin-drift file: 5260 passed, 1 failed (phase15 operator census, concurrent Wave 4 tree state; passes isolated), 11 skipped |
| `focused_tests.log` | Compass static + route-registry + a11y-contract + auth-contract + activity-contract + portal-mount → 35 passed |
| `a11y_tree_test.log` | live browser a11y test → 1 passed (20/20) |
| `a11y-tree.json` | harness summary: `expectedChecks: 20`, `passed: 20`, `failed: 0`; C17–C20 details (tablist/arrow with filters kept; invalid tab/keys/date ignored and hash canonicalized; signed-in Overview+Activity honest `unavailable` with no metric values and disabled export; Activity re-audit clean) |
| `shots/` | 36 PNG: the 5 C-WP-02 targets + scope-open + 12 signed-in activity shots (overview/trends/explore × dark/light × 1440/390) |
| `ruff.txt`, `mypy.txt`, `node-check.txt`, `no_secret_scan.txt`, `pre_post_hashes.json`, `rollback.txt`, `not_proven.md` | static checks, secret scan (CLEAN on shipped assets + harness), hashes/git snapshot, rollback, unproven items |

## What was built

| File | Change |
|---|---|
| `web/compass/index.html` | `queryKeys` + `bucket,subgroup,limit,workspace,trace`; `activityContract` block (metrics spend/requests/tokens, buckets hour/day/week, empty group/subgroup/rollup lists until S5, defaultMetric requests, defaultBucket day, exportRoles org_owner/org_admin/org_viewer, limit 50/200, maxRangeDays 366, defaultRangeHours 24, tracePattern); overview/activity routes keep `state:"disabled"` + `contract:"activity-v1"`; 23 routes unchanged |
| `web/compass/compass.js` | C-WP-03 activity client: filter normalization (invalid/unknown dropped, range clamp with notice, limit clamp 1–200, opaque trace ref), shared hash-query state (`activityHash`, `overviewHash`, canonical hash via replaceState), doc 09 §10 request builders (`/admin/activity/overview|trends|explore|export` only, relative same-origin GET), scope `workspace` param for workspace scopes, state machine (loading/ready/empty/unavailable/forbidden/error/signed_out/disabled), Overview cards + source badges + no-fake-zero, Activity tablist (3 tabs, roving tabindex, arrow/Home/End), filter bar (range presets, tz, scope, key/status + org-only member inputs, disabled model/provider inputs, metric/bucket selects, Clear all), rows table with truncated notice, read-only trace subview (no prompt/completion fields), export control (org roles enabled; workspace roles disabled with "Requires Org Owner, Org Admin or Org Viewer"; unavailable → "Available when analytics are enabled"; same-origin navigation only), focus preservation |
| `web/compass/compass.css` | tablist/tab/panel, filter bar, metric cards, source badge, activity table, notice, trace view, export control, reduced-motion; dark/light tokens preserved |
| `scripts/compass_a11y_tree_verify.mjs` | `EXPECTED_CHECKS = 20`; C17–C20; `ALLOWED_ADMIN` +4 activity path regexes; signed-in activity screenshots; scope text updated |
| `tests/test_compass_activity_contract.py` | new: URL-state/normalization, request builders, source labels + no-fake-zero, export role boundary, state machine/render/trace scenarios (Node VM), no-secret/no-operator assertions |
| `tests/test_compass_webapp_static.py`, `test_compass_route_registry.py`, `test_compass_a11y_contract.py`, `test_compass_a11y_tree.py` | allowlist +4 activity paths and forbidden operator paths; query keys + contract metadata; activity a11y contract + census 20; live test expects 20/20 |
| `docs/planning/APPROVALS.md` | C-WP-03 acceptance entry appended verbatim (`:1499`) |
| `docs/planning/C_WP03_OVERVIEW_ACTIVITY_SCOPE_SPEC.md` | Status → Accepted (Phase 81); §11 gate ticked |

No `src/sabiroute/**`, `web/dashboard/**`, `config/config.yaml`, `PHASE_MAP.md`, Glasshouse/Lantern spec or operator-route edit was made by C-WP-03. Concurrent S3/Wave-4 edits by other owners are present in the shared tree and left untouched.

## Open items carried forward

- BE-CWP03-01..08 (S5 contract/build): live analytics/export, scope param acceptance, trace data source, group/subgroup/rollup allowlists and facets, export headers/audit, emitted `source`/`cost_source`, C0 labels in rows, seeded-app 404 path. Recorded in `not_proven.md` and spec §10.
