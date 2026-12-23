# Phase 15 — Full-Suite Failure Triage (2026-12-23)

Status: **Phase 15 COMPLETE — owner visual sign-off recorded 2026-12-23 (see Sign-off below).**
No repository files were modified for this triage; only this report was added.

## Command

```
./.venv/bin/python -m pytest -q --tb=long \
  tests/test_fs003_key_lifecycle.py::test_v1_models_reports_the_callers_allowlist \
  tests/test_fs003_key_lifecycle.py::test_v1_models_for_an_unrestricted_key_lists_resolvable_names \
  tests/test_g_wp05b_routes.py::test_polar_webhook_missing_or_tampered_signature_401_no_write \
  tests/test_s4a_checkout.py::test_intent_persisted_with_server_reference_and_idempotency_key \
  tests/test_s4a_checkout.py::test_unsigned_or_tampered_webhook_rejected_401_no_write \
  tests/test_s4a_checkout.py::test_client_return_url_alone_never_credits \
  tests/test_sc_t7_02_plugin_index.py::test_checked_in_index_validates_and_checks
```

Result: **7 failed, 0 passed in 1.27s** (full traceback in `/tmp/lantern-triage-pytest.log` during triage).
Baseline control: clean `git archive HEAD` export in a temp dir, `PYTHONPATH=<export>/src`, ran `tests/test_fs003_key_lifecycle.py` and `tests/test_sc_t7_02_plugin_index.py`: **29 passed, 1 skipped, exit 0** (the two untracked billing test files do not exist at HEAD). This proves the failures are not pre-existing in HEAD; they come from dirty-tree/uncommitted code or wall-clock timing.

System clock during triage: `Wed Dec 23 17:09:47 UTC 2026`.

## Failure matrix

| # | Test | Traceback summary | Class | Cause | Recommended owner |
|---|------|-------------------|-------|-------|-------------------|
| 1 | `test_fs003_key_lifecycle.py::test_v1_models_reports_the_callers_allowlist` | `assert 422 == 200` on `GET /v1/models` | **B** — unrelated dirty-tree change | `src/sabiroute/api/model_discovery.py:55-59`: the `@router.get("/v1/models")` decorator was left on the new helper `model_names_for_identity(state: Any, identity: Any)`, so FastAPI treats `state` and `identity` as required query parameters and returns 422. The real handler `list_models` (`:80`) is now undecorated. | Owner of the MCP / model-discovery change in `src/sabiroute/api/model_discovery.py` (move decorator back to `list_models`). |
| 2 | `test_fs003_key_lifecycle.py::test_v1_models_for_an_unrestricted_key_lists_resolvable_names` | `assert 422 == 200` on `GET /v1/models` | **B** — unrelated dirty-tree change | Same decorator misplacement in `src/sabiroute/api/model_discovery.py:55-59`. | Same as #1. |
| 3 | `test_g_wp05b_routes.py::test_polar_webhook_missing_or_tampered_signature_401_no_write` | `assert 'expired' == 'pending'` | **C** — environmental (wall-clock) in uncommitted billing work | `WalletLedgerStore._effective_intent` (`src/sabiroute/billing/ledger_store.py:363-371`) compares `expires_at` to real `datetime.now(UTC)`. The test injects a fixed `tenant_clock` of `NOW = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)` (`tests/test_g_wp05b_routes.py:39`, `:162`). `INTENT_TTL` is 30 min, so `expires_at = 12:30 UTC`; the run at 17:09 UTC is past it and every fresh intent reads as `expired`. | Owner of G-WP-05B billing (`ledger_store._effective_intent` should use the injected clock or tests should inject matching time). |
| 4 | `test_s4a_checkout.py::test_intent_persisted_with_server_reference_and_idempotency_key` | `assert ('expired' == 'pending')` | **C** — environmental (wall-clock) in uncommitted billing work | Same root cause as #3: `Env.clock_now = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)` (`tests/test_s3_workspace_budgets.py:96`) vs real clock in `ledger_store.py:371`. | Same as #3. |
| 5 | `test_s4a_checkout.py::test_unsigned_or_tampered_webhook_rejected_401_no_write` | `assert (... 'expired' == 'pending')` | **C** — environmental (wall-clock) in uncommitted billing work | Same root cause as #3/#4. | Same as #3. |
| 6 | `test_s4a_checkout.py::test_client_return_url_alone_never_credits` | `assert (200 == 200 and 'expired' == 'pending')` | **C** — environmental (wall-clock) in uncommitted billing work | Same root cause as #3/#4. | Same as #3. |
| 7 | `test_sc_t7_02_plugin_index.py::test_checked_in_index_validates_and_checks` | `['index is stale vs plugins/ folder (regenerate with --write)']` | **B** — unrelated dirty-tree change | Untracked new `plugins/sabiroute-mcp/` plus hand-edited `plugins/index.json`. Regenerated canonical index differs: `index_sha256` checked-in `8d275ce6…` vs expected `01ed9e34…`, and the `sabiroute-mcp` entry is built as `api_version: null`, `registered: false` while `index.json` claims `1` / `true`. Clean HEAD export passes 29/1 skipped. | Owner of the `sabiroute-mcp` plugin / plugin-index work (`sabiroute plugins index --write` after the plugin registers correctly). |

## Direct evidence for Phase 15 exclusion

- No failure touches `web/dashboard/`, `tests/test_phase15_dashboard_static.py`, `theme-boot.js`, CSP config, or flags.
- `git diff --stat` shows the failing areas (`src/sabiroute/api/model_discovery.py`, `plugins/index.json`, new `plugins/sabiroute-mcp/`, uncommitted billing files) as separate dirty-tree work.
- Clean HEAD export passes both tracked failing test files (29 passed, 1 skipped).
- The six billing failures are a pure time-of-day artifact: fixed test clock 12:00 UTC, 30-min TTL, run at 17:09 UTC; no Phase 15 file is on that path.

## Action taken

- All seven proven unrelated (B/C). No source, test, or dashboard files were modified; `web/dashboard/` untouched; CSP `script-src 'self'` and default-off flags unchanged.
- Full-suite rerun not required because the tree did not change and classification was confirmed by targeted reproduction + clean-HEAD control.
- No commit, push, branch, rebase, or merge performed.

## Owner sign-off (2026-12-23)

Owner accepted the Phase 15 dashboard evidence and this triage: all seven full-suite failures are outside Phase 15; the three PL-1 uncommitted regressions were fixed separately and the four time-of-day billing-test failures (`tests/test_s4a_checkout.py` ×3, `tests/test_g_wp05b_routes.py` ×1) are carried separately as environmental. **Phase 15 is COMPLETE** by owner visual sign-off; no zero-failure full-suite claim is made. Recorded in `docs/planning/APPROVALS.md` under "Operation Lantern Phase 15 — Owner visual sign-off and closure (2026-12-23)". Strict `script-src 'self'` CSP unchanged; no commit, push, branch, rebase, or merge.
