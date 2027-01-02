# SabiRoute post-merge handoff — 2027-01-02

Documentation-only handoff after PR #334 merged. No code or test changes are made here.

## Merged PRs #327–#334 (origin/main)

| PR | Merge commit | Scope |
|---|---|---|
| #327 | `87f5f8bd95033499c9855df263fbdf519d2bdd4b` | Ignore local agent, runtime and audit cruft |
| #328 | `c9786b75132028964c448b1eefb0fa7c772f1067` | OSS readiness landing a11y, SCIE-06 e2e proof, PHASE_MAP 78-87 |
| #329 | `19e744e984c1f115aefa4a1043b4fdcc32502c66` | Central outbound URL validation and redirect safeguards |
| #330 | `2ad46eb877dec0636a797fa385812a140eedd929` | INV-02 deferred feature opt-ins, U-02 A2A ownership, SCIE mount gate |
| #331 | `64d1dddb5a6a1bfa34f6ade9173e34735f84e43f` | Provenance, queue quarantine and replay containment |
| #332 | `2a1009d010349bacd4def51431ff4bb095b1bb24` | Runtime config, gateway transport and cleanup sweep |
| #333 | `00f508b52895fbe06766ea4040c18c84e6f24f9a` | Audit registers, handoffs and U-07 SSRF investigation evidence |
| #334 | `875e0559b1c38a30c30f0daf292ef03c6e6db9e1` | Restore green main after deferred-feature and SSRF gates |

## Green main CI

Run `53249367348` for headSha `875e0559b1c38a30c30f0daf292ef03c6e6db9e1`: **success**. All 15 steps succeeded (setup, containers, checkout, uv, locked deps, headless Chrome, pinned OpenCode 2.4.5, test suite, routing benchmark pack, doctor shipped config, plugin registry index, Ruff check, Mypy, frontend syntax check, application container build). Test suite: `5737 passed, 13 skipped, 2 warnings`.

## Residual items

- **PG-gated tests:** 28 skipped in the full suite (10 files) when `SABIROUTE_TEST_PG_URL` is unset: `tests/test_fs003_key_lifecycle.py`, `tests/test_r3_real_service_controls.py`, `tests/test_s0_account_persistence.py`, `tests/test_s4_d2_04_od3_quarantine_persistence.py`, `tests/test_s4r08_outcome_persistence_outage_regression.py`, `tests/test_s4r08_two_process_recovery_regression.py`, `tests/test_shared_inference.py`, `tests/test_tbr06_job_persistence.py`, `tests/test_user_quotas.py`, `tests/test_wp_idem_06_postgres.py`. Rerun once a disposable Postgres DSN is provided:
  `SABIROUTE_TEST_PG_URL=<disposable-pg-dsn> uv run pytest -q <the 10 files above>`
  The two S4R08 tests additionally require a database named `sabiroute_test_s4r08`. No services were started and no credentials were guessed.
- **Org-archive fixture gap:** `Organisation.status` includes `archived` and `_resolve_caller` rejects archived organisations, but `TenancyStore`/`SqlTenancyStore` has no organisation archive or status-update operation, and the tenant API exposes workspace archive only. Code-level enforcement is a STATIC-ANALYSIS FINDING with no end-to-end test (`docs/planning/SABIROUTE_U02_SESSION_INVITATION_AUTH_MATRIX_HANDOFF_2027-01-01.md:41`).
- **237 pre-existing Ruff errors outside CI scope:** `uv run ruff check .` reports 237 errors in paths excluded from `uv run ruff check src tests scripts config` (for example `artifacts/` and `tools/`). The exact CI Ruff command passes.
- **Remaining OPEN findings:** `U-02 / AUTH-01-04` (owner accepted `ACCEPTED WITH CONDITIONS` and confirmed both stated conditions closed on 2027-01-02; finding remains OPEN, no closure or production-readiness/paid-plan-enforcement claim), `U-07 / SEC-1 / SEC-SSRF-CONNECT / SEC-A10`, `INV-01 / SEC-A1`, `INV-02 / SEC-A2`, `INV-03 / SEC-A3`, `SEC-SECRET-CI / SEC-A5`, `INV-04 / SEC-A6`, `SEC-A7`, `SEC-A8` (design decision), `SEC-A13`, `SEC-A14`, `S4-D2-04`, `S4-D2-05`, `S4R-01`, `S4R-08`. See `SabiRoute OSS v1 — Evidence-First Release Inventory Audit/SABIROUTE_MASTER_SECURITY_REGISTER.md` for authoritative statuses.
