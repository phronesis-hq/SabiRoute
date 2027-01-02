# Claude Code lane handoff: PH-75, WP-01–12, FIXED–VERIFY matrix, IDEM-06R-02/03 (2027-01-02)

**Base:** detached temp worktree of `origin/main` `2c87ffb2` at `/tmp/cc-lane-20270102`.
**Conduct:** no Git mutation (no commit/stage/branch/reset/stash/push), no PR/issue/comment, no GitHub Actions trigger, no SabiCrew, no live/paid provider calls, no secrets printed, register files untouched (integrator-only). All findings remain OPEN; no production-readiness claim; no acceptance inferred from a planning document.

---

## 1. PH-75: canonical source per phase 00–87

| Phases | Canonical source (status / numbering) | Supporting acceptance / evidence authority | Verification on `origin/main` `2c87ffb2` |
|---|---|---|---|
| 00–20 | Root `README.md` phase table (append-only, unchanged numbering) | `CLAUDE.md` §11 as historical overview only; `docs/routing.md` ADR for Phase 06 | 21 rows present; README status table is the operative source |
| 21–48 | `docs/planning/PHASE_MAP.md` ("Phases 21 to 48 (Accepted)", owner-signed 2026-12-09, D-07 = yes) | `docs/planning/APPROVALS.md` per-slice entries | 28 rows present |
| 49–56 | `docs/planning/PHASE_MAP.md` ("Canonical resolution 2026-12-12" and "Register correction 2026-12-13") | `APPROVALS.md` FS-015 Option A-documentary resolution | 8 rows present; supersedes D13 proposal numbering |
| 57–63 | `docs/planning/PHASE_MAP.md` ("Official D13 phases 57-63", accepted 2026-12-13) | `APPROVALS.md`; PL-1 owner closure 2026-12-23 | 7 rows present; PL-2/PL-4/PL-8 owner-held, NOT STARTED |
| 64–77 | `docs/planning/PHASE_MAP.md` ("SCIE phases 64-77", accepted 2026-12-16) and `README.md` rows 64–77 | `APPROVALS.md` Wave A–E gate entries; `PHASE_SWEEP_STATUS.md` as historical evidence index only | 14 rows present; README and PHASE_MAP status text agree on 64–77; SCIE-06 e2e artifact exists |
| 78–87 | `docs/planning/PHASE_MAP.md` ("Operation phases 78-87", backfilled 2026-12-24) and `README.md` rows 78–87 | `APPROVALS.md` and per-slice `artifacts/operation-*/LEDGER.md` / `COMPLETED_LEDGER.md` | 10 rows present; README and PHASE_MAP status text agree; 0 broken relative links in README phase rows, 0 broken `.md` refs in PHASE_MAP |

**Verification:** read-only Python over `README.md`, `docs/planning/PHASE_MAP.md`, `docs/planning/APPROVALS.md` and linked artifact paths; exit 0. README phase rows = 88 (00–87, no gaps); README phase-row broken relative links = 0; PHASE_MAP broken `.md` refs = 0; `APPROVALS.md` mentions of Phases 78–87 = 6/6/6/6/6/10/6/6/12/15.

### PH-75 four recorded issues, disposition on `origin/main`

| Recorded issue (defect register §12.2) | Disposition (VERIFIED BY INSPECTION) |
|---|---|
| Incomplete Phase 78–87 register coverage | Resolved on `origin/main`: README rows 78–87, PHASE_MAP rows 78–87, APPROVALS entries and slice ledgers all present and linked |
| Stale Phase 00–77 sweep | `PHASE_SWEEP_00-77_STATUS.md` absent; `PHASE_SWEEP_STATUS.md` is historical (recorded 2026-12-21, updated 2026-12-24, source `9350b8c`, 4813 passed / 2 failed pin drift / 18 skipped). Treat as evidence index, not acceptance authority |
| Missing referenced Phase 87 evidence | Present: `artifacts/operation-glasshouse-g-wp05b-2026-12-23/LEDGER.md` and `pre-enablement/`; `APPROVALS.md` records implementation closure 2026-12-23 and §11.4 pre-enablement gate OPEN |
| Phase documentation drift | README and PHASE_MAP agree on 64–87; `CLAUDE.md` §11 still carries older suite counts and Phase 18/19 wording (866/870/875, 967 passed) and is stale relative to `README.md` / repo evidence |

**No acceptance from planning docs:** an Accepted spec or builder DONE ledger is not owner completion. In 78–87 only Phases 83 and 86 have recorded owner closure ("Complete"); Phase 87 has implementation closure with an OPEN §11.4 pre-enablement gate; 78–82, 84–85 are `Implemented`. PH-75 itself is a reconciliation deliverable, not a finding closure.

---

## 2. Table 3: WP-01–12 reconciliation (PH-75)

Recorded scope source for original WP-01–12 identifiers: `docs/planning/SABIROUTE_WP00_FORMAL_REMEDIATION_PROGRAMME.md` §C, cross-referenced against `SABIROUTE_MASTER_SECURITY_REGISTER.md` primary work-package column and `SABIROUTE_OSS_V1_DEPLOYMENT_MASTER_PLAN.md` WP-H. Same-numbered WPs in TBR-19 console upgrade (WP-01–11) and WP-02A–E are separate inventories and are not merged here.

| WP | Recorded scope (short) | Canonical cross-reference | Allocation status | Reconciliation outcome |
|---|---|---|---|---|
| WP-01 | Routing, health, retry and streaming correctness | SEC-A8 (provider 401/403 retry and cooldown) | PARTIALLY REFERENCED | Reconciled scope: security register maps SEC-A8 to WP-01; owner-approved policy is route-level 401/403 cooldown (Codex lane implements). No acceptance inferred |
| WP-02 | Tenant, project, outcome and tool policy isolation | none recorded in original WP-01–12 security/defect cross-reference (distinct from WP-02A–E) | UNRECONCILED | **scope unavailable - archived**; no invention of finding mapping |
| WP-03 | Security boundary hardening | none recorded | UNRECONCILED | **scope unavailable - archived**; no invention |
| WP-04 | Dependency and LiteLLM alignment | SEC-A13 (mutable image and service tags) | PARTIALLY REFERENCED | Reconciled scope: security register maps SEC-A13 to WP-04 / WP-11; digest pins tracked in Copilot lane |
| WP-05 | Persistence, migration and recovery | none recorded | UNRECONCILED | **scope unavailable - archived**; no invention |
| WP-06 | Authentication, admin and audit security | SEC-A9 (shared-inference control surface) | PARTIALLY REFERENCED | Reconciled scope: security register maps SEC-A9 to WP-06 / WP-12; owner-approved off-by-default admin-only policy (Codex lane) |
| WP-07 | Billing, payment and webhook integrity | none recorded | UNRECONCILED | **scope unavailable - archived**; no invention |
| WP-08 | Observability and audit durability | none recorded | UNRECONCILED | **scope unavailable - archived**; no invention |
| WP-09 | Dashboard, portal and frontend correctness | SEC-A14 (CORS/browser policy) | PARTIALLY REFERENCED | Reconciled scope: security register maps SEC-A14 to WP-09 / WP-10; Codex lane owns CORS |
| WP-10 | Documentation and evidence integrity | SEC-A14 (CORS/browser policy) | PARTIALLY REFERENCED | Reconciled scope: SEC-A14 maps here as well; PH-75/COMP-01 documentation integrity remains separate |
| WP-11 | Operational security and external acceptance | SEC-SECRET-CI/SEC-A5, SEC-A7, SEC-A13 | PARTIALLY REFERENCED | Reconciled scope: security register maps SEC-A5, SEC-A7 and SEC-A13 to WP-11; Copilot lane owns CI hardening |
| WP-12 | Public scope and release authority | SEC-A9 (shared-inference control surface) | PARTIALLY REFERENCED | Reconciled scope: security register maps SEC-A9 to WP-06 / WP-12; no release authority granted |

Counts: 7 reconciled (WP-01, 04, 06, 09, 10, 11, 12), 5 marked `scope unavailable - archived` (WP-02, 03, 05, 07, 08).

---

## 3. FIXED–VERIFY verification matrix

All fixing source landed on `origin/main` in commit `fb437685` ("feat(idem): durable provenance wiring, queue quarantine and replay containment", merged via `64d1dddb` / PR #331). Line numbers below are current `origin/main` lines plus the two narrow lane fixes. Result vocabulary follows the lane: `VERIFIED (owner acceptance pending)` means source + focused tests pass with mock/disposable-PG evidence; `NOT VERIFIED - evidence gap` records an explicitly open residual. No finding is closed.

| ID | Fixing commit / current source line | Covering tests | Result |
|---|---|---|---|
| S4-D2-01 | `fb437685`; `src/sabiroute/commands.py:735-815`, `src/sabiroute/queue/store.py:797` | `tests/test_s4_d2_provider_response_loss.py` (5), `tests/test_s4_d2_admin_replay_containment.py::test_ordinary_mock_authority_timeout_reset_through_drain_one_is_quarantined` | VERIFIED (owner acceptance pending) for controlled timeout/reset/response-loss handling; real provider response loss NOT VERIFIED - evidence gap (S4-D2-05, owner evidence) |
| S4-D2-02 | `fb437685`; `src/sabiroute/commands.py:745-766` (status-bearing `EngineError` -> `ProviderOutcomeUnknown` + `mark_unknown`) | `tests/test_s4_d2_provider_response_loss.py::test_timeout_reset_and_status_errors_are_unknown` (400/500 cases included) | VERIFIED (owner acceptance pending) |
| S4-D2-03 | `fb437685`; `src/sabiroute/idempotency.py:600-689` (`claim_queue_authority` typed terminal states), `751-894` (`queue_recovery_decision`) | `tests/test_wp_idem_06_postgres.py::test_disposable_postgres_replay_claim_terminal_states_are_typed`, `::test_disposable_postgres_recovery_decision_terminal_and_expired_matrix` | VERIFIED (owner acceptance pending) for typed classification |
| IDEM-06R-01 | `fb437685`; `src/sabiroute/queue/enqueue.py:67`, `src/sabiroute/queue/store.py:491`, `src/sabiroute/commands.py:521-718` | `tests/test_fs013_offline_queue.py::test_ordinary_replay_is_fail_closed_without_pg_authority`, `tests/test_s4_d2_admin_replay_containment.py` (8) | NOT VERIFIED - evidence gap: completion exhaustion/new admissions guarded, alternate admin queue insertion remains open per `SABIROUTE_WP_IDEM_07A_R_QUEUE_ISOLATION_EVIDENCE_RECONCILIATION.md` |
| IDEM-06R-04 | `fb437685` partial: replay boundary `src/sabiroute/commands.py:745-766`; HTTP completion path `src/sabiroute/api/completions.py:3763-3780` still calls `mark_confirmed_failure` when `exc.status_code is not None` | `tests/test_s4_d2_provider_response_loss.py::test_timeout_reset_and_status_errors_are_unknown` (replay boundary only) | NOT VERIFIED - evidence gap: status-bearing `EngineError` ambiguity on the HTTP completion path unchanged; no live ambiguous-provider response test |
| IDEM-07AR-02 | `fb437685`; `src/sabiroute/queue/store.py:555,698`, `src/sabiroute/queue/eligibility.py:26-62`, `src/sabiroute/idempotency.py:690-894` | `tests/test_fs013_offline_queue.py::test_stranded_replaying_entry_is_recovered`, `tests/test_wp_idem_06_postgres.py::test_disposable_postgres_recovery_status_matrix` | NOT VERIFIED - evidence gap: synthetic NULL/unknown quarantine and stranded recovery pass; real legacy historical database evidence unavailable |
| S4R-02 | `fb437685`; `src/sabiroute/queue/store.py:491`, `src/sabiroute/commands.py:521-718`, `src/sabiroute/idempotency.py:988` | `tests/test_fs013_offline_queue.py::test_ordinary_replay_is_fail_closed_without_pg_authority`, `tests/test_s4_d2_admin_replay_containment.py::test_valid_mock_authority_ordinary_replay_unit_positive_control`, `tests/test_wp_idem_06_postgres.py::test_disposable_postgres_queue_bind_claim_and_stale_fencing` | VERIFIED (owner acceptance pending) for mock + disposable-PG authority; real provider not exercised |
| S4R-03 | `fb437685`; `src/sabiroute/commands.py:521-718` (exact SQLite reread, body hash, PG fingerprint) | `tests/test_fs013_offline_queue.py::test_mutated_ordinary_idempotency_key_is_rejected`, `tests/test_s4_d2_admin_replay_containment.py::test_stale_admin_object_current_ordinary_is_not_substituted`, `tests/test_wp_idem_06_postgres.py::test_disposable_postgres_queue_substitution_and_duplicate_binding_rejected` | VERIFIED (owner acceptance pending) |
| S4R-04 | `fb437685`; `src/sabiroute/commands.py:745-791` | `tests/test_fs013_offline_queue.py::test_pg_complete_exception_is_unknown_not_retryable`, `tests/test_s4_d2_provider_response_loss.py::test_timeout_reset_and_status_errors_are_unknown` | VERIFIED (owner acceptance pending) for synthetic/ambiguous exception paths; real provider ambiguity open |
| S4R-05 | `fb437685`; `src/sabiroute/queue/scheduler.py:81,111`, `src/sabiroute/queue/eligibility.py:51`, `src/sabiroute/queue/store.py:797` | `tests/test_fs013_offline_queue.py::test_arbitrary_executor_marker_cannot_bypass_provider_authority`, `tests/test_p7_scheduler.py::test_scheduler_rejects_mutated_provenance_before_executor` | VERIFIED (owner acceptance pending) |
| S4R-06 | `fb437685`; `src/sabiroute/queue/store.py:698` (guarded exact scope/origin UPDATE) | `tests/test_s4_d2_admin_replay_containment.py::test_existing_admin_resume_purge_pause_cancel_preserve_evidence`, `tests/test_fs013_offline_queue.py::test_stranded_replaying_entry_is_recovered` | NOT VERIFIED - evidence gap: atomic guard source-verified; dedicated two-process resume/drain race proof absent |
| S4R-07 | `fb437685`; `src/sabiroute/queue/store.py:555` (PRESERVE past-TTL ordinary/admin EXPIRED evidence) | `tests/test_fs013_offline_queue.py::test_purge_does_not_mark_or_delete_ambiguous_history`, `tests/test_s4_d2_admin_replay_containment.py::test_past_ttl_admin_drain_one_serial_and_scheduler_preserve_evidence` | NOT VERIFIED - evidence gap: purge/drain preservation passes; immutable external evidence snapshot not implemented |
| S4R-09 | `fb437685`; `src/sabiroute/queue/eligibility.py:26-62`, `src/sabiroute/queue/store.py:491-540`, `src/sabiroute/commands.py:521` | `tests/test_fs013_offline_queue.py::test_low_level_enqueue_requires_explicit_scope`, `::test_low_level_ordinary_scope_requires_trusted_admission`, `::test_matching_plaintext_origin_is_not_an_enqueuable_argument` | VERIFIED (owner acceptance pending) |

Matrix count (13 verification rows): 7 `VERIFIED (owner acceptance pending)` (S4-D2-02, S4-D2-03, S4R-02, S4R-03, S4R-04, S4R-05, S4R-09), 6 `NOT VERIFIED - evidence gap` (S4-D2-01 real-provider portion, IDEM-06R-01, IDEM-06R-04, IDEM-07AR-02, S4R-06, S4R-07). No row is marked closed.

---

## 4. IDEM-06R-02 and IDEM-06R-03 narrow fixes

| ID | File / change | Covering tests (new file `tests/test_idem06r02_index_and_readiness.py`) |
|---|---|---|
| IDEM-06R-02 | `src/sabiroute/idempotency.py:304-337`: `activate()` reads the existing `batch-a` activation row inside the transaction and returns `False` when a non-null `blind_index_key_fingerprint` differs or an `ACTIVATED` row has incompatible `schema_revision`, `protocol_version` or `hedge_policy_digest`. First activation from `PENDING` (null fingerprint) and same-key idempotent activation still succeed. Separate migration remains required for key rotation | `test_activation_refuses_different_blind_index_key`, `test_activation_refuses_incompatible_activated_row`, `test_activation_is_idempotent_with_same_key`, `test_pg_activation_refuses_key_overwrite` (PG-gated) |
| IDEM-06R-03 | `src/sabiroute/api/health.py:140-143`: removed the unconditional `return 503` after `idem_store.ready()`; ready durable store now proceeds to `_schema_failures()` and returns 200, not-ready returns 503 | `test_readiness_honours_durable_store_state[True-200]`, `test_readiness_honours_durable_store_state[False-503]` |

### Fix triage recorded during implementation
- `sqlite3.OperationalError: no such table`: test helper created a second empty in-memory SQLite engine; fixed by assigning the migrated engine to `store._engine` in the helper.
- `activate()` returning `False` on fresh schema: guard initially treated `PENDING` row with `blind_index_key_fingerprint=None` as a conflict; fixed by guarding only non-null differing fingerprints.
- `test_pg_activation_refuses_key_overwrite` initially used a separate SQLite engine; fixed by sharing `store_a._engine`.
- Local disposable PG initially used `SQL_ASCII` (`LANG=C`), causing psycopg 3.3.6 to return bytes for text and SQLAlchemy 2.1.1 reflection to fail; fixed by recreating the disposable cluster with `--encoding=UTF8 --locale=C`. No repository dependency or source change for this environment drift.

---

## 5. Exact commands, counts and exit codes

All commands run in `/tmp/cc-lane-20270102` with `/Users/airm2/My ML Hub/SabiRoute/.venv/bin/python` and `PYTHONPATH=/tmp/cc-lane-20270102/src:/tmp/cc-lane-20270102/tests`.

| Command (purpose) | Result | Exit |
|---|---|---|
| `pytest -q tests/test_idem06r02_index_and_readiness.py` (no PG URL) | 5 passed, 1 skipped (PG URL unset) | 0 |
| `pytest -q tests/test_idem06r02_index_and_readiness.py tests/test_wp_idem_06_postgres.py` with `SABIROUTE_TEST_PG_URL=.../sabiroute_cc_lane_test` | 23 passed | 0 |
| Verification matrix 14 suites without `SABIROUTE_TEST_PG_URL` | 142 passed, 21 skipped | 0 |
| Verification matrix 14 suites with `SABIROUTE_TEST_PG_URL=.../sabiroute_cc_lane_test` | 160 passed, 3 skipped (DB name must be `sabiroute_test_s4r08`) | 0 |
| Verification matrix 14 suites with `SABIROUTE_TEST_PG_URL=.../sabiroute_test_s4r08` (disposable local PostgreSQL 17.10, UTF8, loopback 55433) | **163 passed, 0 skipped** | 0 |
| `pytest -q tests/test_fs008_remediation_r2.py::test_restart_policy_fires_on_child_exit` x5 (Table 4 re-run) | 5/5 runs: 1 passed each | 0 each |
| `ruff check src/sabiroute/idempotency.py src/sabiroute/api/health.py tests/test_idem06r02_index_and_readiness.py` | All checks passed | 0 |
| `mypy src/sabiroute/idempotency.py src/sabiroute/api/health.py` | Success: no issues found in 2 source files | 0 |
| `git diff --check` | clean | 0 |

The 14 verification-matrix suites: `tests/test_idem06r02_index_and_readiness.py`, `tests/test_admin.py`, `tests/test_pl12_t5_idempotency.py`, `tests/test_s4_d2_provider_response_loss.py`, `tests/test_s4_d2_admin_replay_containment.py`, `tests/test_s4_d2_04_od3_quarantine_persistence.py`, `tests/test_s4_d2_04_phase1_verifier_wiring.py`, `tests/test_s4_d2_04_phase2_gap_closure.py`, `tests/test_s4_d2_04_phase2_offline_signer_wiring.py`, `tests/test_s4r08_outcome_persistence_outage_regression.py`, `tests/test_s4r08_two_process_recovery_regression.py`, `tests/test_fs013_offline_queue.py`, `tests/test_p7_scheduler.py`, `tests/test_wp_idem_06_postgres.py`.

Disposable PostgreSQL was stopped after the runs; no owner environment or protected file was modified.

---

## 6. Register-note draft (integrator-only; not written to any register)

- PH-75: canonical phase source per 00–87 established from README.md + PHASE_MAP.md + APPROVALS.md + slice ledgers on `origin/main` `2c87ffb2`; 88/88 phases covered, 0 broken evidence links, 5 of 12 original WPs marked `scope unavailable - archived`; no acceptance inferred from planning docs; `CLAUDE.md` §11 remains stale relative to README.
- FIXED–VERIFY matrix: 13 lane rows traced to `fb437685` and current source lines; focused matrix 163 passed / 0 skipped against disposable PostgreSQL; 7 rows `VERIFIED (owner acceptance pending)`, 6 rows `NOT VERIFIED - evidence gap` (including the real-provider response-loss portion of S4-D2-01). All findings stay OPEN pending independent review and owner acceptance.
- IDEM-06R-02: `activate()` now refuses incompatible blind-index fingerprint and activation version/digest overwrites; first activation and same-key re-activation remain idempotent; 4 focused tests (including PG) pass.
- IDEM-06R-03: `/health/ready` now returns 200 for a ready durable idempotency store and 503 for a not-ready store; 2 focused readiness tests pass.
- Table 4 restart-policy validation observation: `test_restart_policy_fires_on_child_exit` passed 5/5 reruns; flaky timing plausible but not reproduced here.

---

## 7. Part 2 — six NOT VERIFIED rows: triage, fixes and focused tests (2027-01-02, follow-up worktree `/tmp/cc-lane-fu-20270102`)

Per-row verdicts after triage against `SABIROUTE_WP00_MASTER_DEFECT_REGISTER.md` and `SABIROUTE_WP_IDEM_07A_R_QUEUE_ISOLATION_EVIDENCE_RECONCILIATION.md`. All findings remain OPEN; no register was written.

| Row | Action taken | Result |
|---|---|---|
| IDEM-06R-04 | **Narrow source fix** in `src/sabiroute/api/completions.py` (durable HTTP completion `except EngineError` branch): every `EngineError` on a durable claim now calls `mark_unknown`; the status-bearing `mark_confirmed_failure` branch is removed. An HTTP status is not proof of provider non-execution (response may be lost after acceptance); classification now matches the S4-D2-02 replay path (`commands.py:745-766`) and the register's acceptance criterion ("use UNKNOWN for transport or ambiguous status paths"). Focused test added: `tests/test_durable_admission_focused_regressions.py::test_durable_http_status_error_is_unknown_never_confirmed` (statuses 500/502/429; asserts `mark_unknown` called once with the claim fence, `mark_confirmed_failure` never called). | Source fixed + tested; row moves to FIXED (pending owner acceptance and independent review). Live ambiguous-provider response test remains an owner-evidence item. |
| IDEM-06R-01 | No source change: containment already exists (HTTP typed 409 `job_admin_replay_not_supported` in `api/jobs_admin.py:169-185`, facade refusal, `QueueStore.enqueue_admin_job` refusal) and the register (reconciliation doc line ~203) records that no owner decision on the admin durable domain exists yet. Focused HTTP admission test added: `test_admin_submit_with_durable_bound_key_is_refused_and_never_enqueued` — admin submit bearing a durable-bound idempotency key gets 409, zero queue rows, and the durable authority is never consulted (an `_UntouchedAuthority` double raises on any consult). | Containment verified by focused test; row stays OPEN pending owner decision on the admin durable domain. |
| S4R-06 | Focused race test added: `test_resume_guard_rejects_origin_mutation_between_read_and_update` — a two-connection interleaving where a second connection mutates `admission_origin` between `resume()`'s read and its guarded atomic UPDATE; asserts `QueueError(replay_not_allowed, origin_changed_during_resume)` and that the row stays PAUSED with the tampered origin (never resumed). | Guard proven against concurrent origin mutation; dedicated *two-process* proof still absent, so row stays OPEN (test-level containment added). |
| IDEM-06R-01 (durable domain owner decision) | — | Recorded: owner decision required; stopped on this row per lane rules. |
| IDEM-07AR-02 | No change possible: the residual is real legacy historical database evidence, which is unavailable in this lane. | Stays NOT VERIFIED - evidence gap; owner approval/legacy evidence required; stopped. |
| S4R-07 | No change possible: the residual is an immutable external evidence snapshot mechanism that is not implemented; that is a feature decision, not a test gap. | Stays NOT VERIFIED - evidence gap; owner scope decision required; stopped. |
| S4-D2-01 (non-live portion) | No new test needed: the non-live portion (controlled timeout/reset/response-loss/generic-exception handling, `drain_one` retaining REPLAYING) is already covered by `tests/test_s4_d2_provider_response_loss.py` (5 controlled tests) plus `tests/test_s4_d2_admin_replay_containment.py::test_ordinary_mock_authority_timeout_reset_through_drain_one_is_quarantined`. Live portion remains owner-authorized. | Non-live portion VERIFIED (owner acceptance pending); live portion NOT VERIFIED. |

### Part 2 verification runs (worktree `/tmp/cc-lane-fu-20270102`, venv `/Users/airm2/My ML Hub/SabiRoute/.venv/bin/python`, `PYTHONPATH=/tmp/cc-lane-fu-20270102/src`)

| Command (purpose) | Result | Exit |
|---|---|---|
| `pytest -q tests/test_durable_admission_focused_regressions.py` | 5 passed | 0 |
| Verification matrix 14 suites + `tests/test_durable_admission_focused_regressions.py` (15 suites) with `SABIROUTE_TEST_PG_URL=postgresql://airm2@127.0.0.1:55434/sabiroute_test_s4r08` (untainted UTF-8 PG cluster, loopback 55434) | **168 passed, 0 skipped** | 0 |
| `ruff check` on all changed/new files (`completions.py`, `health.py`, `idempotency.py`, both test files) | All checks passed | 0 |
| `git diff --check` | clean | 0 |

Note: an initial matrix run failed 21 PG tests solely because the URL used role `postgres`; the cluster's role is `airm2`. With the correct role the full matrix is green. No Git mutation, no PR/issue/comment, no Actions trigger, no SabiCrew, no live calls, no secrets printed.
