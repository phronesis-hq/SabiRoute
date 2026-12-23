# Operation Compass — C-WP-04 COMPLETED ledger

**Slice:** Operation Compass C-WP-04 — Keys (customer tenant keys) (Phase 83, owner-assigned under AR-OD-A9).
**Spec:** `docs/planning/C_WP04_KEYS_SCOPE_SPEC.md` — Accepted (2026-12-22, owner) — Phase 83; recorded verbatim in `docs/planning/APPROVALS.md` (heading "Operation Compass C-WP-04", line 1549) — §11 gate ticked.
**Branch / HEAD:** `feat/operation-compass-c0-source-typing` @ `69ddbe5` (was `e3c0730` at acceptance; a checkpoint commit by another owner landed while this slice was being built) — unchanged by C-WP-04; no branch, commit, merge, rebase or push.
**Gate result:** PASS for the C-WP-04 fence (see table). **Status:** COMPLETE (builder gate passed; owner closure recorded in `APPROVALS.md` 2026-12-23 as an append-only entry; `PHASE_MAP.md` remains owner-only and was not edited).

## Ledger row

| WP | Phase (owner-assigned) | Spec accepted (APPROVALS.md heading + date) | Commands run (full, with counts) | Evidence paths | Gate result | Date |
|---|---|---|---|---|---|---|
| C-WP-04 | 83 | `## Operation Compass C-WP-04 — Keys (customer tenant keys): Accepted (2026-12-22, owner) — Phase 83` (`APPROVALS.md:1549`, 2026-12-22) | Focused Compass suites: static 9, route-registry 6, a11y-contract 10, auth-contract 2, activity-contract 5, keys-contract 13 → 45 passed; live a11y harness `tests/test_compass_a11y_tree.py` → 1 passed, **24/24** (`EXPECTED_CHECKS = 24`, C21–C24); `node --check` both files OK; `ruff check` on the five touched Python files → All checks passed; `mypy src` → Success, 368 files; full pytest `--ignore=tests/test_harness_conformance_r2b.py` (see `full_suite_excl_pindrift.log`) | `artifacts/operation-compass-cwp04-2026-12-22/` (this dir) | PASS (C-WP-04 fence) | 2026-12-22 (evidence written 2026-12-23 local) |

## Evidence files

| File | Content |
|---|---|
| `static_tests.log` | `tests/test_compass_webapp_static.py` → 9 passed |
| `route_registry_tests.log` | `tests/test_compass_route_registry.py` → 6 passed |
| `a11y_contract.log` | `tests/test_compass_a11y_contract.py` → 10 passed |
| `auth_contract.log` | `tests/test_compass_auth_contract.py` → 2 passed |
| `activity_contract.log` | `tests/test_compass_activity_contract.py` → 5 passed |
| `keys_contract.log` | `tests/test_compass_keys_contract.py` → 13 passed (new) |
| `a11y_tree_test.log` | live browser a11y test → 1 passed (24/24, 63s) |
| `a11y-tree.json` | harness summary: `expectedChecks: 24`, `passed: 24`, `failed: 0`; C21–C24 details; **no `sr_live_` value anywhere in the file** (0 matches) |
| `shots/` | 52 PNG: the C-WP-01/02/03 targets + scope-open + activity views + 16 C-WP-04 keys shots (`portal-keys-empty`, `portal-key-reveal`, `portal-key-detail`, `portal-key-revoked` × dark/light × 1440/390) |
| `node-check.txt` | `node --check web/compass/compass.js` OK; `node --check scripts/compass_a11y_tree_verify.mjs` OK |
| `ruff.txt` | `ruff check` on the five touched Python test files → All checks passed |
| `ruff_full.txt` | informational: `ruff check .` → 238 pre-existing errors, none in C-WP-04 files (docs/planning harness-plane tools, tools/monitor, S4a tests, etc.) |
| `mypy.txt` | `mypy src` → Success: no issues found in 368 source files |
| `no_secret_scan.txt` | pattern scan over `web/compass/**`, harness, touched tests and evidence; only test/harness regexes and forbidden-marker lists contain `sr_live_`-shaped text; `api_key` appears once in `compass.js` (`var value = body.api_key;`); no `key_hash`/`digest`/`reconcile-lineage`/`PATCH`/`/admin/usage`/`/v1/` in shipped assets |
| `full_suite_excl_pindrift.log` | full pytest excluding the known pin-drift file: **5329 passed, 4 failed, 11 skipped** in 237s; all 4 failures are `tests/test_s4a_checkout.py::…` (concurrent S4a checkout work by another owner, not a C-WP-04 file and untouched by this slice) |
| `pre_post_hashes.json` | sha256 of protected paths (`web/dashboard/**`, `config/config.yaml`, `PHASE_MAP.md`, `src/sabiroute/api/admin.py`, `src/sabiroute/api/tenant_admin.py` = unchanged), C-WP-04 files, HEAD/branch and `git status --porcelain` snapshot |
| `rollback.txt` | exact rollback steps per file |
| `not_proven.md` | what these tests do not prove (BE-check residuals, non-owner live roles, clipboard, PG, etc.) |

## What was built

| File | Change |
|---|---|
| `web/compass/index.html` | registry `keysContract` (nameMax 128, projectIdFrom workspace, rate limit 1–1,000,000, four budget fields, page size 50/200, `keyIdPattern` `^[A-Za-z0-9_-]{1,64}$`, mutatingRoles per action); `"offset"` in `queryKeys`; `contract:"keys-v2"` on `keys` and `key-detail`; five hidden dialogs (`keys-create-dialog`, `key-reveal-dialog` with `tabindex="-1"`, `key-rotate-dialog`, `key-revoke-dialog`, `keys-confirm-dialog`); `aria-labelledby`/`aria-describedby` are set by JS only when the title exists (no dangling IDREFs while hidden). |
| `web/compass/compass.js` | C-WP-04 Keys section: `KEYS_BASE = "/admin/api-keys"`, `keysContract()`, `keysPath()`, `keysQuery()`/`keysListQuery()`/`keysHash()`/`keyDetailHash()` (only `limit` 1–200 clamped, `offset` ≥0, others dropped; 0 dropped), `parseKeyId()` (pattern; anything else → `not-found`, no request), `oneTimeSecretFrom()` (the single `body.api_key` read), `keyCan()` role matrix, `keyStatusOf()`/`allowlistSummary()`/`rateLimitSummary()`/`budgetSummary()`/`splitKeyTokens()`; `state.workspaces` cached from `loadScopes`; keys list (status/seq state, toolbar with role-gated Create + reason, table with caption/`scope="col"`, status chips text+symbol, "Not used yet"/"Never"/"Not set"/"Unrestricted", Previous/Next); key detail (identity `<dl>`, allowlists + static note, rate-limit form `PUT`/confirm `DELETE`, budget form `PUT` only non-empty/confirm `DELETE`, usage read-only, Rotate/Revoke with disabled reasons); create/rotate dialogs; one-time reveal modal (secret only as `#reveal-secret` `textContent`, Copy + live "Copied.", checkbox-gated Done, Escape/close clears via `dialog._onClose` and recorded-node `setNodeText`/`dropOwnText`, never stored); typed-name revoke dialog; generic confirm dialog; 401 → signed-out, 403 → forbidden, 403 `cloud_account_disabled` → disabled, 404 → "Key not found.", 422 → envelope message, 429/5xx + request id + Retry; canonical hash via `history.replaceState`; nav current + announcer + title for Keys/Key detail. Key state fields: `workspaces, keysList*/keysDetail*/keysNotice`. |
| `web/compass/compass.css` | keys toolbar/table/pager, `.status-chip` (+ revoked/active borders), `.key-meta`, `.key-section`, `.key-form`, `.field-inline`, `.button-danger`, `.state-error-text`, `.reveal-secret` + dialog styles; dark/light tokens preserved; no `outline: none`. |
| `scripts/compass_a11y_tree_verify.mjs` | `EXPECTED_CHECKS = 24`; `ALLOWED_ADMIN` +6 S2 key path regexes (list, detail, rotate, revoke, rate-limit, budget; no `reconcile-lineage`); keys request tracker + `keySecretSeen` boolean (bodies never retained); **C21** empty list + Create key enabled + only allowlisted `/admin/api-keys` GET `?limit=200&offset=0` + invalid key id never reaches the API; **C22** create "A11y key" → reveal modal (`role="dialog"`, `aria-modal="true"`, title/desc copy, `sr_live_…` shape, focus inside, not in URL) → checkbox-gated Done → dialog hidden, secret cleared, no `sr_live_` in document, notice text, one Active row, no storage/cookie/global; **C23** detail metadata, Rotate/Revoke enabled, rate-limit field labels, cancel remove-confirm, re-audit clean, one `h1`, nav current Keys, announcer "Key detail…"; **C24** rotate dialog Escape closes and returns focus to Rotate key, revoke typed-name gate (wrong/right), revoked state disables Rotate/Revoke with "Key is already revoked", unknown id → 404 read shown as "Key not found.", no secret in DOM, only S1+S2 paths and GET/POST/PUT/DELETE; screenshots `portal-keys-empty` (target) + `portal-key-reveal/-detail/-revoked` captured in the viewport loop × dark/light × 1440/390. |
| `tests/test_compass_keys_contract.py` | new Node VM contract: `keysContract`, paths (incl. `%2F` id encoding), query/hash/id pattern, `oneTimeSecretFrom` only reads `api_key` (a `secret` field returns null), display helpers (no fake zero), role×action matrix for owner/member/viewer/ws-admin/ws-viewer, list ready + empty-state guards, forbidden + error (request id) states, create + reveal lifecycle (secret only in `#reveal-secret`, cleared after Done, absent from all text/state), member workspace restriction, detail meta, rate-limit save/invalid/remove, budget save/validation/render/remove, revoke typed-name gate + revoked disables, rotate → reveal, 404/viewer/error/secret-shaped-id/401 states, source scan. |
| `tests/test_compass_webapp_static.py` | allowlist +2 S2 literals; `api_key` narrowed to the single `var value = body.api_key;` read (count exactly 1, none in HTML/CSS); forbidden adds `reconcile-lineage`, `key_hash`, `digest`, `PATCH`; `sr_live_`/`sk-`/… stay forbidden. |
| `tests/test_compass_route_registry.py` | `QUERY_KEYS` + `offset`; allowlist +2; `test_keys_contract_metadata` (all contract values, role subsets, `contract:"keys-v2"`, `offset`, no prefix/last4/secret query keys). |
| `tests/test_compass_a11y_contract.py` | `EXPECTED_CHECKS = 24`; `test_keys_shell_a11y_contract` (dialog ids/ARIA, reveal semantics, danger button, status chip text+symbol, caption/headers, CSS markers, focus trap + `_onClose` hook). |
| `tests/test_compass_a11y_tree.py` | census assertions 20 → 24 (`24/24 checks passed`, `expectedChecks == 24`). |
| `docs/planning/APPROVALS.md` | owner's C-WP-04 acceptance appended verbatim (`:1549`). |

No `src/sabiroute/**`, `web/dashboard/**`, `scripts/phase15_a11y_tree_verify.mjs`, `config/config.yaml`, `PHASE_MAP.md`, TBR-14, Glasshouse S1/S2/S3 specs, `tests/test_s2_tenant_scoped_keys.py` or `tests/test_harness_conformance_r2b.py` edit was made by C-WP-04. `src/sabiroute/api/admin.py` and `tenant_admin.py` hashes unchanged. Concurrent work by other owners is present in the shared working tree and left untouched.

## 24/24 harness checks with C21–C24

- C01–C20: unchanged from C-WP-02/C-WP-03 (pass).
- C21: PASS. C22: PASS. C23: PASS. C24: PASS. See `a11y-tree.json`.

## Gate table

| Gate | Result |
|---|---|
| static (`test_compass_webapp_static.py`) | 9 passed |
| route-registry (`test_compass_route_registry.py`) | 6 passed |
| a11y-contract (`test_compass_a11y_contract.py`) | 10 passed |
| auth-contract / activity-contract / portal-mount | 2 / 5 / 5 passed |
| keys-contract (`test_compass_keys_contract.py`) | 13 passed |
| live a11y (`test_compass_a11y_tree.py`) | 1 passed, 24/24, `expectedChecks == 24` |
| `node --check` compass.js + harness | OK / OK |
| `ruff check` touched files | All checks passed |
| `mypy src` | Success (368 files) |
| full pytest excl. `test_harness_conformance_r2b.py` | 5329 passed, 11 skipped, 4 failed — all 4 in `tests/test_s4a_checkout.py` (concurrent S4a work; outside C-WP-04 and untouched) |
| no-secret scan | clean on shipped assets; evidence JSON has 0 `sr_live_` matches |
| dark/light 1440/390 screenshots | 16 keys PNG in `shots/` |
| touched protected paths | `web/dashboard/**`, `config.yaml`, `PHASE_MAP.md`, `admin.py`, `tenant_admin.py` hashes unchanged |

## [BE-check] items (documented in spec §10; verification recorded in the code/tests)

| Item | Where verified |
|---|---|
| BE-CWP04-01 `project_id` semantics | UI sends `project_id = chosen workspace id` and `workspace_id`; create body built in `openCreateDialog`; VM contract asserts POST `/admin/api-keys` with CSRF; the seeded S2 app accepts it (C22 201). |
| BE-CWP04-02 no `prefix`/last-4 in S2 | `api/admin.py:510-575` audit: inventory carries only `key_id`; UI shows `key_id` as sole id; C23 asserts no `key_hash`/`last4` in detail text. |
| BE-CWP04-03 201 field is `api_key` | `oneTimeSecretFrom` reads `body.api_key` only; static test allows exactly this one occurrence; VM asserts `{secret: …}` yields null. |
| BE-CWP04-04 `allowed_models` 422 message | form shows the envelope message verbatim (`setNodeText(errorNode, fail.message …)`); live app returns the available-models list. |
| BE-CWP04-05 `allowed_providers` 422 token list | same verbatim display; lower-cased tokens sent. |
| BE-CWP04-06 `expires_at` format | `datetime-local` → `toISOString()` → `isoSeconds()` RFC 3339 UTC `…Z`; `_validated_expires_at` rejects past dates (422 shown verbatim). |
| BE-CWP04-07 `budget_usage` shape | detail renders `budget_usage` periods as `tokens / $cost` when present; VM asserts "Usage month 12 tokens / $0.25"; no separate `/budget` GET needed. |
| BE-CWP04-08 tenant audit rows | S2 tests (`tests/test_s2_tenant_scoped_keys.py`) own that assertion; C24 shows the browser only calls the accepted write paths. |
| BE-CWP04-09 seeded S1+S2 app can create/rotate/revoke on SQLite | C22 created a real key (201), C24 revoked it (200) against the test-local SQLite app. |

## Open items carried forward

- Owner closure: record Phase 83 completion in `APPROVALS.md`/`PHASE_MAP.md` (owner act; `PHASE_MAP.md` untouched by the builder).
- Full pytest: 5329 passed, 11 skipped, 4 failed — the four are `tests/test_s4a_checkout.py` (duplicate webhook, out-of-order events, refund/chargeback superseding adjustment, processor fee), concurrent S4a work by another owner; no C-WP-04 file failed.
- `ruff check .` whole-repo shows 238 pre-existing errors outside C-WP-04 files (`docs/planning/harness-plane/tools/**`, `tools/monitor/**`, S4a tests, etc.) — informational only, not touched.
- Clipboard "Copied." confirmation depends on browser permission; fallback is selectable `#reveal-secret`.
