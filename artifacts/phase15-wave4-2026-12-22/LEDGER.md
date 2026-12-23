# TBR-19 Wave 4 ledger — WP-07, WP-08, WP-09 — COMPLETED

- **Status:** COMPLETED (2026-12-23 WAT; owner acceptance recorded 2026-12-22).
- **Accepted spec:** `docs/planning/TBR-19_WAVE4_SCOPE_SPEC.md` (Status: Accepted (2026-12-22, owner) — Phase 15; §9 W4-A…W4-G ticked at acceptance).
- **Acceptance:** `docs/planning/APPROVALS.md:1475` (verbatim owner instruction; amendments: WP-09 in scope, raw latency sample buffer bounded to 10,000 most recent samples per tracker before percentiles ship; WP-08 fixed allowlist = D4 security sign-off, planted-value test; A22–A24 / `EXPECTED_CHECKS = 26`, 104-image matrix, this evidence dir, single Wave 3 count-pin update).
- **Branch:** `feat/operation-compass-c0-source-typing`. HEAD observed at start `e3c0730`; during the build another actor committed `69ddbe5` ("chore(checkpoint): integrated C0, Glasshouse S0–S2, Lantern WP-01 + Waves 1–3, Compass C-WP-01/C-WP-02"). No commit, branch, merge, rebase or push was made by this build; every Wave 4 change is uncommitted in the working tree against `69ddbe5`.

## Built (files)

| File | Change | WP |
|---|---|---|
| `docs/planning/APPROVALS.md` | +74: Wave 4 acceptance entry at `:1475` (verbatim owner instruction) | acceptance |
| `docs/planning/TBR-19_WAVE4_SCOPE_SPEC.md` | new, 543 lines; Status → Accepted (2026-12-22, owner) — Phase 15; W4-A…W4-G ticked; §10 B4/B5/B6 resolved by inspection | acceptance |
| `src/sabiroute/monitoring/latency.py` | `MAX_SAMPLES = 10_000`; `_nearest_rank` (index `ceil(q*n)-1`, no interpolation); `_trim` caps `samples` and `_observations` per model on `record()` and on hydration; `snapshot()` adds `p50_ms`/`p95_ms` (rounded 2 dp), existing fields unchanged | WP-09 |
| `src/sabiroute/api/config_summary_admin.py` | new, 132 lines: admin-only `GET /admin/config/summary`, router-level `require_admin_key`, exact allowlist (`providers[].{provider,env_var,set}`, `flags.*`, `bind.{host,non_loopback_opt_in}`, `config.{path,loaded}`, `validation`, `definitions.set`); env read only as `bool(os.environ.get(name, "").strip())`; env names validated `^[A-Z][A-Z0-9_]*$`; no logger/print; only a GET route | WP-08 |
| `src/sabiroute/main.py` | +4: import and `app.include_router(config_summary_admin_router)` beside `config_admin_router` (line 472) | WP-08 |
| `web/dashboard/dashboard.js` | +281: WP-07 keys expand column, `aria-expanded`/`aria-controls` toggle, named `role=region` detail, on-demand `getJSON` to `/budget`, `/rate-limit`, `/usage?limit=50&offset=0`, in-memory `keyDetail` cache invalidated by `state.updatedAt`, honest "No budget set" / "Not configured" / "Key no longer exists" / "… read failed" words, no write control; WP-08 on-demand `getJSON("/admin/config/summary")` credential header (table named "Provider credential status", `set`/`empty`/`—` words, fallback sentence, client mirror reads only `provider`/`env_var`/`set`), placed after the FS-014 block so Wave 2's static slice is untouched; WP-09 `p50`/`p95` `<abbr title="milliseconds">` columns only when the payload carries them, else plain "avg only" sub-title; bar-ring p95 over deployment averages unchanged; `ENDPOINTS` unchanged (no new poll) | WP-07/08/09 |
| `web/dashboard/dashboard.css` | +12: `.key-expand`, `tr.key-detail-row > td`, `.key-detail`, `.credential-head` rules; tokens only, no colour literal | WP-07/08 |
| `scripts/phase15_browser_verify.py` | +72: `seed_keys(state)` seeds one FIXTURE active key (`key-fixture-wave4-001`, digest of a placeholder string) with budget, rate limit and one usage event through the configured key store; skipped without a store; never prints secrets | WP-07 harness |
| `scripts/phase15_a11y_tree_verify.mjs` | +137: A22 (Keys expand), A23 (Providers credential header), A24 (Latency percentile columns / avg-only); `EXPECTED_CHECKS` 23 → 26 | a11y |
| `tests/test_tbr19_wave4_scope.py` | new, 457 lines: 20 tests — WP-08 401/allowlist/planted sentinel/never-resolve/no-write; WP-09 nearest-rank/rounding/single sample/empty/bound on record/bound on hydration/`/admin/latency` carries p50/p95; static poll-map, no-write-verb, contract texts, CSS tokens, harness pins; node probes over `credentialStatusWord`/`credentialRow`/`credentialRows`/`keyDetailId`/`keyDetailWords`/`latencyHasPercentiles`/`msHeader` | all |
| `tests/test_latency_tracker.py` | pinned `snapshot()` exact dict updated with `p50_ms: 10.0`, `p95_ms: 30.0` (the one pre-existing test WP-09 changes) | WP-09 |
| `tests/test_tbr19_wave3_scope.py` | single count pin: `const EXPECTED_CHECKS = 26;` (owner-confirmed) | harness |
| `tests/test_phase15_a11y_tree_census.py` | +12: the census app has no key store (`DATABASE_URL` unset under pytest), so after start it gets an `InMemoryApiKeyStore` and `_harness.seed_keys(app.state.gateway)` (same FIXTURE key as the live harness). Needed so A22 has an active row in the census run; no assertion changed | harness support |

## Gates (VERIFIED BY RUNTIME)

| Gate | Command | Result | Log |
|---|---|---|---|
| Targeted suite | `pytest -q` wave4 + wave1–3 scope, dashboard static, routing table, dashboard serving, console trust, admin_models, latency_tracker, admin, a11y census | **191 passed** | `pytest-targeted.log` |
| `dashboard.js`-reading tests | `pytest -q $(grep -rl "dashboard.js" tests/*.py \| grep -v test_harness_conformance)` | **255 passed** | `pytest-dashboard-js-reading.log` |
| Routing-table tests | `tests/test_phase15_console_routing_table.py` (inside targeted) | passed, unchanged | `pytest-targeted.log` |
| Full suite | `pytest -q --ignore=tests/test_harness_conformance_r2b.py` | **5284 passed, 11 skipped, 3 failed** in 230.68 s | `pytest-full.log` |
| ruff | `ruff check web tests src` | 15 findings, **all in `tests/test_s3_workspace_budgets.py`** (pre-existing uncommitted Glasshouse S3 file, untouched); 0 in Wave 4 files | `ruff.txt` |
| mypy | `mypy src` | Success: no issues found in 366 source files | `mypy.txt` |
| node --check | `dashboard.js`, `phase15_a11y_tree_verify.mjs`, `capture-wave4.mjs` | OK | `node-check.txt` |
| Live a11y | `node scripts/phase15_a11y_tree_verify.mjs --url http://127.0.0.1:8099/admin/dashboard/` | **26/26 checks passed**, failed 0, scope caveat recorded (automated tree inspection, not a human screen-reader pass) | `a11y-run.log`, `a11y-tree-live-run.json` |
| Live capture | `node artifacts/phase15-wave4-2026-12-22/capture-wave4.mjs` | **104 shots** (26 cells × 4 combos), consoleErrors 0, failedAdminRequests 0 | `capture.log`, `live-report.json`, `shots/` |

### The 3 full-suite failures are pre-existing and not Wave 4

`tests/test_s3_workspace_budgets.py` (Glasshouse S3, uncommitted in the tree, untouched by Wave 4): 3 failures only inside the full run (`spent_micro_usd` / quota assertions — test-order/env dependent). Standalone: `pytest -q tests/test_s3_workspace_budgets.py` → **26 passed**. The same file holds all 15 ruff findings. Not fixed: other workstream.

### Live setup

Throwaway Postgres 17 at `127.0.0.1:55433`, cluster `/tmp/p15-w4-pgdata` (`initdb` trust, DB `sabiroute`, `python -m sabiroute.migrate` → "Migrations applied (groups=full)"), started with `DATABASE_URL=postgresql://postgres@127.0.0.1:55433/sabiroute` and `SABIROUTE_ADMIN_KEY` from a mode-600 temp file (value never printed), `scripts/phase15_browser_verify.py` on `SABIROUTE_P15_PORT=8099`. Live probes (VERIFIED BY RUNTIME): `/admin/config/summary` 401 without key, 200 with; `/admin/api-keys` returns the seeded fixture key; `/admin/latency` returns `p50_ms`/`p95_ms`. Server and cluster stopped after the run; temp key file deleted.

## D5 ruling at build

**HOLDS.** `LatencyTracker.samples` stores the raw per-request samples; WP-09 shipped with the owner's amendment: `MAX_SAMPLES = 10_000` most recent samples per model, enforced on `record()` and on hydration (both `samples` and `_observations` trimmed from the front). Unit test `test_latency_buffer_is_bounded_to_most_recent_samples` (10,005 records → 10,000 kept, p50 5004.0, p95 9504.0) and `test_latency_hydration_is_bounded_too` (10,003 hydrated → 10,000 kept) prove the bound.

## WP-08 security sign-off (D4)

Owner-approved fixed allowlist (`APPROVALS.md:1475`). Evidence (`tests/test_tbr19_wave4_scope.py`, 4 tests): 401 without key; response keys exactly the allowlist at every level; `monkeypatch.setenv("GROQ_API_KEY", SENTINEL)` → `set: true` and the sentinel string is absent from `response.text`; whitespace value → `set: false`; invalid env names and keyless/literal deployments report `null` never a name/value; module source has exactly one `os.environ.get(` occurrence (the boolean), no `os.environ[`, no logger/print, no `_resolve_os_environ_value`/`resolve_env`; router declares only GET. Client mirror reads only `provider`, `env_var`, `set` (static test + node probe with extra `value`/`secret` fields → not echoed).

## `[BE-check]` register closure

| # | Status | How closed |
|---|---|---|
| B1 | CLOSED | `seed_keys()` in `scripts/phase15_browser_verify.py` uses `store.get/create/set_budget/set_rate_limit/create_usage_event` through `state.key_store`; live run seeded one key and the Keys expand read it back (A22, keys-expanded shots). Census run uses `InMemoryApiKeyStore` (same methods). |
| B2 | CLOSED | Owner 2026-12-22 approved the allowlist as the D4 sign-off; planted-value tests pass. |
| B3 | CLOSED | Owner confirmed D5 holds + nearest-rank; names `p50_ms`/`p95_ms`, 2 dp confirmed as proposed. |
| B4 | CLOSED | Confirmed in code; bound added per amendment. |
| B5 | CLOSED | Usage read called with `limit=50` (ceiling 100 documented in spec §1). |
| B6 | CLOSED | Spec cites the current tree; no code depends on stale blueprint lines. |
| B7 | CLOSED | `tests/test_latency_tracker.py` pinned dict updated (one test). |
| B8 | CLOSED | `EXPECTED_CHECKS = 26` and `tests/test_tbr19_wave3_scope.py` count pin moved together; wave3 scope test passes. |
| B9 | CLOSED | Static test `test_wave4_reads_are_never_in_the_poll_map`; `ENDPOINTS` block has no `config/summary`, `/budget`, `/rate-limit`, `/usage?limit`. |
| B10 | CLOSED | Static test `test_wave4_frontend_adds_no_write_verb_and_no_storage_key`; live console flags `writes_enabled: false`; no write control in shots. |
| B11 | CLOSED | `bind.host` is `resolve_bind_host()` (configuration default); stated in module docstring and spec, not claimed in UI as a socket probe. |
| B12 | OPEN — owner decision | Commit/branch instruction not part of this build; nothing committed. |
| B13 | CLOSED | WP-06 part B and WP-11 not started. |

## Fences observed

- No commit, branch, merge, rebase, or push by this build (HEAD `69ddbe5` is another actor's checkpoint; all Wave 4 changes are uncommitted).
- Waves 1–3 code/tests: untouched except `tests/test_tbr19_wave3_scope.py:612` (owner-confirmed count pin). Wave 1–3 evidence dirs untouched; `artifacts/phase15-upgrade-2026-12-21/**` untouched.
- Glasshouse S1–S3 (`src/sabiroute/security/store.py`, `tests/test_s3_workspace_budgets.py`), Compass (`web/compass/**`), `.impeccable/config.json` untouched.
- `PHASE_MAP.md` untouched; accepted specs untouched beyond this entry/status/ticks; no new phase number (Phase 15 retained).
- No backend write, no flag or default change, no migration, no new dependency, no new storage key, no `aria-sort`, no config editing, no env value in any response/log/evidence. `.env`/`secrets/**` never read by this build; admin key printed nowhere.
- One extra test-file edit beyond the spec's "single Wave 3 pin": `tests/test_phase15_a11y_tree_census.py` (+12 lines) to give the census app the in-memory key store and seed the FIXTURE key so A22 has an active row; no assertion changed. Recorded here as a risk/observation for the owner.

## Hosting class notes

- All SQL in this evidence came from the throwaway Postgres (`localhost` only); no production data, no external network.
- Automated accessibility-tree inspection only; a human screen-reader pass remains unverified.
- Visual review: `visual-review.md` (dark/light 1440 and 390 samples of keys-expanded, routes-providers-credential, latency-percentiles).
