# Operation Compass — C-WP-05 COMPLETED ledger

**Slice:** Operation Compass C-WP-05 — Budgets (customer workspace budgets) (Phase 86, owner-assigned under AR-OD-A9).
**Spec:** `docs/planning/C_WP05_WORKSPACE_BUDGETS_SCOPE_SPEC.md` — Status "Accepted (2026-12-22, owner) — Phase 86"; recorded verbatim in `docs/planning/APPROVALS.md` (heading "Operation Compass C-WP-05 — Budgets (customer workspace budgets)", appended 2026-12-22); §11 owner checkboxes (P-CWP05-01…P-CWP05-21 and the phase line) ticked. The builder-confirm checkbox is confirmed below.
**Branch / HEAD:** `feat/operation-compass-c0-source-typing` @ `00de7077` — unchanged by C-WP-05; no branch, commit, merge, rebase or push.
**Gate result:** PASS for the C-WP-05 fence (see table). **Status:** COMPLETE (builder gate passed; `PHASE_MAP.md` was not edited by the builder and remains owner-only).
**Date:** 2026-12-23.

## Ledger row

| WP | Phase (owner-assigned) | Spec accepted (APPROVALS.md heading + date) | Commands run (full, with counts) | Evidence paths | Gate result | Date |
|---|---|---|---|---|---|---|
| C-WP-05 | 86 | `## Operation Compass C-WP-05 — Budgets (customer workspace budgets): Accepted (2026-12-22, owner) — Phase 86` (appended, 2026-12-22) | static 10, route-registry 8, a11y-contract 11, auth-contract 2, activity-contract 5, keys-contract 13, budgets-contract 12, portal-mount 5 → all passed; live a11y 28/28 (`EXPECTED_CHECKS = 28`, C25–C28 pass); `node --check` compass.js + harness OK; `ruff check` touched files: All checks passed; `mypy src`: Success (371 files); full pytest excl. `test_harness_conformance_r2b.py`: 5385 passed, 11 skipped, 0 failed; no-secret scan clean on shipped assets and evidence | `artifacts/operation-compass-cwp05-2026-12-23/` (`COMPLETED_LEDGER.md`, per-suite logs, `a11y-tree.json`, `shots/` with 16 budgets PNG, `no_secret_scan.txt`, `pre_post_hashes.json`, `node-check.txt`, `ruff.txt`, `mypy.txt`, `rollback.txt`, `not_proven.md`) | PASS | 2026-12-23 |

## Files changed (exactly spec §4)

| Path | Change |
|---|---|
| `web/compass/index.html` | `budgetsContract` (`intervals` shortest-first, `intervalOrder` longest-first, `workspaceIdPattern`, `editRoles`, `microUsdScale: 1000000`, `contract: "budgets-v1"`); `contract: "budgets-v1"` on the `budgets` row (state stays `disabled`); two hidden dialog shells `#budget-edit-dialog` / `#budget-remove-dialog` (`role="dialog" aria-modal="true" hidden`, no static labelling, no `value=`). 23 routes, states 19/3/1, `queryKeys` unchanged. |
| `web/compass/compass.js` | C-WP-05 section: `budgetsContract`, `budgetsPath`, `budgetsHash`, `budgetsQuery`, `parseWorkspaceId`, `formatMicroUsd` (exact string math), `usdInputToMicro` / `microToUsdInput` (exact decimal scaling × 1,000,000, no floats), `intervalLabel`, `validateBudgetDraft` (ordering `lifetime >= monthly >= weekly >= daily` among configured intervals), `sameBudgetSet`, `budgetsRoles`, `canEditBudgets`, `resetBudgets`, `ensureBudgets`, `handleBudgetsResponse`, `renderBudgets`, `buildBudgetRow`, `buildBudgetsStatusBlock`, `budgetsAnnouncement`, `openBudgetEditDialog`, `openBudgetRemoveDialog`, `budgetsWrite`; state slices; wiring in `resetSignedIn`, `filterParams` (`budgets` branch), `canonicalizeActivityHash`, `renderRoute` (canonicalize, render, announcer), hashchange notice/announce reset. Calls only `GET`/`PUT /admin/workspaces/{ws_id}/budgets` through the existing `request()` (`csrf: true` on PUT). No `PATCH`, no `/settings`, no `/budgets/activity`, no `/admin/api-keys`, no `parseFloat(`/`toFixed(` in the budgets section, no `innerHTML`, no storage, no cookie read, no absolute URL. |
| `web/compass/compass.css` | `.budgets-view`, `.budgets-toolbar`, `.budget-settings`, `.budget-refusal-note`, `.budget-rows`, `.budget-row`, `.budget-amounts`, `.budget-bar` / `.budget-bar-fill` / `.budget-bar.is-exceeded .budget-bar-fill`, `.budget-percent`, `.budget-exceeded` chip + symbol, `.budget-exceeded-note`, `.budget-reset`, `.budget-actions`, `.budget-form`; tokens, focus-visible, reduced-motion, dark/light and 1440/390 preserved; state carried by text + width, not colour alone. |
| `scripts/compass_a11y_tree_verify.mjs` | `EXPECTED_CHECKS` 24 → 28; `ALLOWED_ADMIN` gains only `/admin/workspaces/{id}/budgets`; `budgetRequests` tracking (method, path, postData, status); checks C25–C28; `portal-budgets-{empty,configured,edit,remove}-{theme}-{1440,390}` screenshots; scope string updated. |
| `tests/test_compass_webapp_static.py` | allowlist +`/admin/workspaces`; new `test_budgets_contract_paths_and_math_guards` (budgets section literal paths == `{"/admin/workspaces"}`, forbidden `PATCH`/`/settings`/`/budgets/activity`/`/admin/api-keys`/`/admin/usage`/`/v1/`/`parseFloat(`/`toFixed(`/`innerHTML`/storage/cookie, exact-math helpers present, single-key PUT body + csrf, no org id, `api_key` count still 1, dialog shells carry no values/amounts). |
| `tests/test_compass_route_registry.py` | allowlist +`/admin/workspaces`; `test_budgets_contract_metadata`; `test_budgets_hash_normalization_and_budgets_contract_js` (default kept, `from=1` dropped, `../x`/space/>64 dropped, valid unknown id kept, `budgetsPath`, `parseWorkspaceId`, contract values). |
| `tests/test_compass_a11y_contract.py` | census `EXPECTED_CHECKS = 28` + C25–C28 ids; `test_budgets_shell_a11y_contract` (progressbar role + aria-value* + label, exceeded chip text + hidden symbol, dialog roles/labelling/focus trap/openDialog/closeDialog usage, labelled fields + hint `aria-describedby`, disabled reason, `role="alert"`, `<time datetime>` + title, CSS markers, no colour-only state). |
| `tests/test_compass_budgets_contract.py` | **new** Node VM contract (12 tests): metadata/path/pattern, micro-USD math tables (incl. `0.1`/`0.2` exactness, rejects `0`, `-1`, `1.1234567`, `abc`, `1e3`), ordering validation, role × action matrix for all six roles, rendering (server order, progressbar ARIA, exceeded chip + sentence, `100%+`, capped `aria-valuenow` vs actual `aria-valuetext`, missing spent → `-`, lifetime `No reset` and epoch never shown, extra fields ignored, BYOK line + refusal note), state machine (empty/loading/forbidden/cloud_account_disabled/not-found/422/429/500+request id/401), workspace selection (scope → `is_default` → first, explicit query, selector change), add full-set flow + announcer, unchanged-save disabled, edit prefilled, remove-by-resending (remaining set, last → `[]`), 422/403/500/404 write outcomes, whole-run GET/PUT-only check, source scan. |
| `tests/conftest.py` | P-CWP05-19 test-only: `InMemoryApiKeyStore` gains `get_workspace_budgets`, `set_workspace_budgets`, `get_workspace_settings`, `get_workspace_budget_spend` (+ `workspace_budgets` / `workspace_settings` dicts) mirroring `security/store.py:2288-2473`. No production store change. |
| `tests/test_compass_a11y_tree.py` | census assertions 24 → 28 (`28/28 checks passed`, `expectedChecks == 28`, `passed == 28`). |
| `docs/planning/APPROVALS.md` | owner's C-WP-05 acceptance appended verbatim (append-only; existing lines untouched). |
| `docs/planning/C_WP05_WORKSPACE_BUDGETS_SCOPE_SPEC.md` | Status set to Accepted (2026-12-22, owner) — Phase 86; §11 owner checkboxes and phase line ticked; title/end-note aligned. No other text changed. |
| `artifacts/operation-compass-cwp05-2026-12-23/` | new evidence directory. |

Not touched: `src/sabiroute/**`, `web/dashboard/**`, `scripts/phase15_a11y_tree_verify.mjs`, `config/config.yaml`, `docs/planning/PHASE_MAP.md`, the accepted S0/S1/S2/S3/S4A/C-WP01–C-WP04 specs, `tests/test_s2_tenant_scoped_keys.py`, `tests/test_s3_workspace_budgets.py`, TBR-14 tests, `tests/test_harness_conformance_r2b.py`, lockfiles. Other `src/` / `web/dashboard/` / test modifications present in `git status` are concurrent Glasshouse/Lantern/owner work and were left as found.

## 28/28 harness checks with C25–C28

- C01–C24: unchanged from C-WP-02/C-WP-03/C-WP-04 (all pass).
- **C25** PASS — signed in, `#/budgets`: h1 "Budgets", workspace select named "Workspace" showing the default workspace, `data-state="empty"` ("No workspace budgets set." / "This workspace has no spend ceiling."), Add budget named and enabled, 0 rows (no fabricated metric), exactly one allowlisted `GET /admin/workspaces/<default-id>/budgets`, nav current "Budgets", announcer starts "Budgets".
- **C26** PASS — add (J4): dialog `role="dialog"` `aria-modal="true"`, labelled by `#budget-edit-title`, focus inside, four labelled text/decimal fields with hint `aria-describedby`; Daily 5 + Monthly 4 → inline ordering message and Save disabled (0 PUTs); Daily 5, Weekly 10, Monthly 20 → Save → exactly one `PUT /admin/workspaces/<default-id>/budgets` with body `{"budgets":[{"interval":"daily","limit_micro_usd":5000000},{"interval":"weekly","limit_micro_usd":10000000},{"interval":"monthly","limit_micro_usd":20000000}]}`; rows in **server order** `monthly, weekly, daily` (S3 `_LONGEST_FIRST`; the spec prose listed "Daily/Weekly/Monthly in server order" — server truth wins, BE-CWP05-01) with `role="progressbar"`, `aria-valuemin="0"`, `aria-valuenow="0"`, `aria-valuemax` = limit, `aria-valuetext` "$0.00 of $5.00" (daily), `<time datetime title>` under "Resets"; `data-state="ready"`, dialog closed, announcer "Workspace budgets saved."; no `/settings`, `/budgets/activity` or `/admin/api-keys` request.
- **C27** PASS — Edit prefilled (5/10/20, unchanged → Save disabled), Daily → 8 → one PUT with three intervals, row shows `aria-valuemax="8000000"`; Remove → confirmation dialog (`role="dialog"`, `aria-modal="true"`, labelled, desc "Remove the daily workspace budget ($8.00)? Requests will no longer be checked against this limit.") → confirm → PUT with Weekly and Monthly only, Daily row gone, announcer "Workspace budget removed."; re-audit: no unnamed controls, no broken IDREFs, no duplicate ids, one h1, no focusable aria-hidden content.
- **C28** PASS — select "Second" → hash `#/budgets?workspace=<second-id>`, one GET for the second workspace, empty state; `#/budgets?workspace=missing_ws_cwp05` → GET 404 → "Workspace not found." + "Back to budgets" (`#/budgets`); sign out → `#/budgets` shows the signed-in prompt with zero budget requests; whole-run budget requests are GET/PUT on `/admin/workspaces/{id}/budgets` only; no `/settings`, `/budgets/activity`, `/admin/usage` or `/v1` request anywhere.

`a11y-tree.json`: `expectedChecks: 28`, `passed: 28`, `failed: 0`.

## Gate table

| Gate | Command | Result |
|---|---|---|
| static | `.venv/bin/python -m pytest -q tests/test_compass_webapp_static.py` | 10 passed (`static_tests.log`) |
| route-registry | `.venv/bin/python -m pytest -q tests/test_compass_route_registry.py` | 8 passed (`route_registry_tests.log`) |
| a11y-contract | `.venv/bin/python -m pytest -q tests/test_compass_a11y_contract.py` | 11 passed (`a11y_contract.log`) |
| auth-contract | `.venv/bin/python -m pytest -q tests/test_compass_auth_contract.py` | 2 passed (`auth_contract.log`) |
| activity-contract | `.venv/bin/python -m pytest -q tests/test_compass_activity_contract.py` | 5 passed (`activity_contract.log`) |
| keys-contract | `.venv/bin/python -m pytest -q tests/test_compass_keys_contract.py` | 13 passed (`keys_contract.log`) |
| budgets-contract | `.venv/bin/python -m pytest -q tests/test_compass_budgets_contract.py` | 12 passed (`budgets_contract.log`) |
| portal-mount | `.venv/bin/python -m pytest -q tests/test_compass_portal_mount.py` | 5 passed (`portal_mount.log`) |
| live a11y | `COMPASS_A11Y_OUT=… COMPASS_A11Y_SHOTS_DIR=… .venv/bin/python -m pytest -q tests/test_compass_a11y_tree.py` | 1 passed, 28/28, `expectedChecks == 28` (`a11y_tree_test.log`, `a11y-tree.json`) |
| `node --check` | `node --check web/compass/compass.js`, `node --check scripts/compass_a11y_tree_verify.mjs` | OK / OK (`node-check.txt`) |
| full pytest excl. `test_harness_conformance_r2b.py` | `.venv/bin/python -m pytest -q -p no:cacheprovider --ignore=tests/test_harness_conformance_r2b.py` | 5385 passed, 11 skipped, 0 failed (skips are Redis/real-service/uninstantiated-ledger skips) (`full_suite_excl_pindrift.log`) |
| ruff (touched files) | `.venv/bin/ruff check tests/test_compass_budgets_contract.py tests/test_compass_webapp_static.py tests/test_compass_route_registry.py tests/test_compass_a11y_contract.py tests/test_compass_a11y_tree.py tests/conftest.py` | All checks passed (`ruff.txt`) |
| mypy | `.venv/bin/mypy src` | Success: no issues found in 371 source files (`mypy.txt`) |
| no-secret scan | grep over touched files + evidence (`no_secret_scan.txt`) | clean: 0 minted-secret matches in `web/compass/**`, 0 `sr_live_` values in `a11y-tree.json`; only pre-existing pattern-name assertions in C-WP-01/C-WP-04 tests |
| dark/light 1440/390 screenshots | harness screenshot loop | 16 budgets PNG in `shots/` (`portal-budgets-{empty,configured,edit,remove}-{dark,light}-{1440,390}.png`); 68 total incl. re-captured C-WP-01..04 shots |
| protected hashes | `pre_post_hashes.json` | `web/dashboard/**`, `config/**`, `PHASE_MAP.md`, `admin.py`, `tenant_admin.py`, `phase15` script, stable web assets, harness files: unchanged vs C-WP-04 evidence |

## [BE-check] items (spec §10; verification recorded in the code/tests)

| Item | Where verified |
|---|---|
| BE-CWP05-01 GET shape, order, `exceeded = spent >= limit`, `include_byok_spend` default false | live C25 (empty, Off) / C26–C27 (real S3 GET after PUT); VM rendering test (`exceeded` read from server boolean only) |
| BE-CWP05-02 lifetime `period_start` epoch, `period_end` null | VM rendering test: `No reset` for lifetime, epoch `1970` never in rendered text, no `<time>` for lifetime |
| BE-CWP05-03 PUT body exactly `{"budgets":[...]}`, intervals in `daily..lifetime` order | live C26/C27 exact `postData`; VM saved/edit/remove body equality; `test_only_get_and_put_budgets_routes_in_the_whole_run` |
| BE-CWP05-04 422 archive message shown verbatim | VM `test_write_error_outcomes` ("Workspace is archived.", dialog stays open, alert focused) |
| BE-CWP05-05 identical neutral 404 for unknown/cross-tenant | live C28 (`missing_ws_cwp05` → 404 → "Workspace not found." + Back to budgets); VM not-found state |
| BE-CWP05-06 `ORG_EDIT` only org_owner/org_admin | VM role matrix (all six roles rendered); server side covered by S3 tests |
| BE-CWP05-07 `InMemoryApiKeyStore` lacked the four methods | `tests/conftest.py` extended (test-only); live C25–C27 GET/PUT succeed against the seeded app |
| BE-CWP05-08 seeded workspace ids / `is_default` | C25 reads the default workspace id from the select; C28 reads the Second workspace id; default chosen by `is_default` when scope is org-level |
| BE-CWP05-09 no DELETE; last remove = `PUT {"budgets":[]}` | live C27 removes one of several; VM `removedLast` PUT body is `{"budgets":[]}` |
| BE-CWP05-10 `PATCH …/settings` not called | harness C26/C28 forbidden-request checks; VM whole-run GET/PUT-only; static source scan |

## Owner gate / builder confirmations

- Owner gate: accepted 2026-12-22 as Phase 86 with P-CWP05-01…P-CWP05-21 confirmed as proposed (`APPROVALS.md`); spec §11 owner boxes ticked.
- Builder confirms: no edits to `PHASE_MAP.md`, accepted specs beyond the C-WP-05 status/gate ticks, or existing tests outside §4; no backend/S3/S4/operator changes; no branch/commit/merge/rebase/push; no secrets; flags remain default-off (`cloud_account.enabled` only inside the pytest fixture); all previously accepted behaviour remains (C-WP-01..04 suites green).

## Rollback and not-proven

See `rollback.txt` (spec §9) and `not_proven.md`.
