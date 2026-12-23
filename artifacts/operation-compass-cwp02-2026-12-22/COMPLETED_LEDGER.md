# Operation Compass — C-WP-02 COMPLETED ledger

**Slice:** Operation Compass C-WP-02 — Authentication, invitations, session and scope switcher (Phase 79, assigned under AR-OD-A9).
**Spec:** `docs/planning/C_WP02_AUTH_ACCESS_PORTAL_SCOPE_SPEC.md` — Status: Accepted (2026-12-22, owner) — Phase 79.
**Owner acceptance:** `docs/planning/APPROVALS.md:1426-1448` (`Operation Compass C-WP-02 — Authentication, invitations, session and scope switcher`), verbatim owner message recorded 2026-12-22.
**Branch / HEAD:** `feat/operation-compass-c0-source-typing` @ `e3c0730`; no commit, branch, merge, rebase, or push.
**Gate result:** PASS for the C-WP-02 gates; full-suite residual failures are outside the slice (see `not_proven.md`). **Status:** BUILT — acceptance recorded; owner declaration of overall completion is the owner's act.

| Slice | Operation / Run ID | Spec accepted (date/ref) | Commands run | Evidence path(s) | Gate result | Date |
|---|---|---|---|---|---|---|
| C-WP-02 | Compass / `C-WP-02` | Accepted 2026-12-22 — Phase 79 — `APPROVALS.md:1426-1448`; spec Status line Accepted | Focused: `.venv/bin/pytest -q tests/test_compass_webapp_static.py tests/test_compass_route_registry.py tests/test_compass_a11y_contract.py tests/test_compass_auth_contract.py tests/test_compass_portal_mount.py tests/test_s1_auth_contract.py tests/test_s1_sessions_and_roles.py tests/test_s1_tenant_isolation.py` → 94 passed; Compass 20: `.venv/bin/pytest -q tests/test_compass_webapp_static.py tests/test_compass_route_registry.py tests/test_compass_a11y_contract.py` → 20 passed; Live a11y: `COMPASS_A11Y_OUT=... COMPASS_A11Y_SHOTS_DIR=... .venv/bin/pytest -q tests/test_compass_a11y_tree.py` → 1 passed, harness 16/16 (C15 signedIn branch), 24 shots; Full: `.venv/bin/pytest -q --ignore=tests/test_harness_conformance_r2b.py` → 5,224 passed, 9 failed (6 fs011, 1 fs006, 1 security, 1 S1 operator-route count owned by concurrent S2), 11 skipped; `ruff check` touched files → all checks passed; `node --check web/compass/compass.js scripts/compass_a11y_tree_verify.mjs` → OK; `mypy src` → 6 pre-existing errors in routing/router.py + api/admin.py (0 in C-WP-02 files) | `artifacts/operation-compass-cwp02-2026-12-22/` (`focused_tests.log`, `a11y_tree_test.log`, `a11y-tree.json`, `shots/` 24 PNG, `full_suite_excl_pindrift.log`, `ruff.txt`, `node-check.txt`, `mypy.txt`, `no_secret_scan.txt`, `source_mtimes.txt`, `not_proven.md`, `rollback.txt`, this ledger) | PASS (slice) / FAIL residual outside scope | 2026-12-22 |

## What was built

- `web/compass/compass.js`: live S1 client (`request`/`parseErrorEnvelope`, CSRF header only on writes, relative paths, `credentials: "same-origin"`), state machine (`booting|disabled|signed_out|signed_in|error`), `boot()` via `/admin/auth/me` (200/401/404/403/500 handling), sign-in form (email/password, optional slug on ambiguous 422, focused assertive alert), invitation accept (token from form field only, never URL), session list/revoke, scope switcher listbox (`aria-haspopup`, `aria-expanded`, `aria-controls`, `aria-selected`, ArrowDown/Up, Escape focus return), `scopeChoicesFrom` org vs workspace-role lookup, honest sign-up/OIDC/MFA copy, no storage/cookie/innerHTML/http literals.
- `web/compass/index.html`: static `session-panel-title` heading inside `#session-panel` (IDREF invariant), `#scope-switcher`/`#scope-listbox` ARIA hooks, nav Escape handling.
- `web/compass/compass.css`/`design-system.html`: supporting styles/state classes for the new states.
- `src/sabiroute/api/portal.py`: `portal_dir`, `mount_portal` (returns False when `web/compass` absent), `PORTAL_MOUNT_PATH=/portal`, `PORTAL_MOUNT_NAME=customer-portal`.
- `src/sabiroute/main.py`: `mount_portal(app, web_dir)` inside the existing `web_dir` block after `mount_dashboard`; tenant routers stay gated by `cloud_account.enabled` (default off).
- `scripts/compass_a11y_tree_verify.mjs`: `EXPECTED_CHECKS = 16`; C12 request allowlist, C13 sign-in names/focused alert, C14 invitation token/masked email, C15 scope switcher semantics (signedIn branch proven 2026-12-23), C16 honest sign-up/OIDC/MFA; scope-open screenshot when signed in.
- Tests: new `tests/test_compass_auth_contract.py`, `tests/test_compass_portal_mount.py`; updated `tests/test_compass_webapp_static.py`, `tests/test_compass_route_registry.py`, `tests/test_compass_a11y_contract.py`, `tests/test_compass_a11y_tree.py` (seeded S1 app, 16/16, 24 shots).
- Spec/acceptance: spec Status → Accepted (2026-12-22, owner) — Phase 79; §11 owner boxes ticked; `APPROVALS.md:1426-1448` verbatim acceptance.
- `src/sabiroute/api/admin.py`: S2 coexistence repair (lazy `_require_admin_or_tenant_dep` forward, `getattr`-safe `request.state` lookups) — outside the C-WP-02 fence, made only to keep the shared app importable and the S1/S2 tests green; flagged in `not_proven.md`.

## Owner / gate checklist mapping

- [x] P-CWP02-01 scope fence: only S1 relative paths in `web/compass`; no new S1 route; no sign-up endpoint; no `web/dashboard/`, Glasshouse key logic, migrations or operator route edits by C-WP-02.
- [x] P-CWP02-02 option A: `/portal/` always served; flag off → `/admin/auth/me` 404 → honest disabled state (`test_compass_portal_mount.py`).
- [x] P-CWP02-03: `state:"auth-shell"` + `liveAuth:true` on sign-in/sign-up/invitation-accept.
- [x] P-CWP02-04: sign-up honest unavailable page.
- [x] P-CWP02-05: in-memory scope selection, org-role `/admin/org/workspaces?limit=200` and workspace-role per-id lookup with fallback label.
- [x] P-CWP02-06: `EXPECTED_CHECKS = 16`, 16/16 live.
- [x] P-CWP02-07: evidence under `artifacts/operation-compass-cwp02-2026-12-22/`.
- [x] S1 COMPLETE recorded; no commit/branch/merge/rebase/push; secrets absent from assets; `.impeccable/config.json`, `PHASE_MAP.md`, accepted specs untouched beyond acceptance/status/ticks.
