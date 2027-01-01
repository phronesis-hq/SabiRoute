# S4-D2-04 / S4R-01 — Phase 1 Wiring + Quarantine Design + True Postmaster Restart Probe: File-by-File Handoff

Date: 2026-12-31. Written under the verbatim owner instruction: "SabiRoute — S4-D2-04 / S4R-01 Phase 1 Wiring + Quarantine Persistence Design + True Postmaster Restart Probe … OWNER AUTHORIZATION for this run: (A) Phase 1 production wiring of the accepted Phase 0 provenance verifier contracts; (B) design-only quarantine persistence + retention/disposal path (no schema/migration change is authorized — propose it, do not apply it); (C) re-run the S4R-C PostgreSQL postmaster stop/restart probe against the local Homebrew PostgreSQL 17 instance only."

Supersedes nothing; linked from nothing yet; sits with the other `docs/planning/` handoffs.

## 1. Git state

| | Initial | Final |
|---|---|---|
| Branch | main | main |
| HEAD | c961d9a3a70d5ab82a1c78ced8ed586f010cda33 | c961d9a3a70d5ab82a1c78ced8ed586f010cda33 |
| Git mutations | none | none (no commit/stage/push/branch/etc.) |
| Worktree | dirty (pre-existing) | dirty (pre-existing + the changes below) |

## 2. Files read

- `src/sabiroute/provenance.py` (full — Phase 0 contracts: `AdmissionRecord`, `SignedAdmissionRecord`, `InMemorySigner`/`InMemoryEvidenceLog`/`InMemoryWormStore`, `OfflineAdmissionVerifier.verify()` l.364-461).
- `src/sabiroute/queue/eligibility.py` (`_origin_pair_valid` l.26-33, `is_origin_provenance_eligible` l.36-44, `is_replay_eligible` l.47-85 — verifier already enforced here when supplied).
- `src/sabiroute/queue/store.py` (schema, `_row`, `_enqueue`, `purge`, `pause`/`resume`, `drain_one`, `drain`).
- `src/sabiroute/commands.py` (`_replay_entry` l.505-700 — verifier enforced at eligibility and pre-provider boundaries).
- `src/sabiroute/idempotency.py` (`claim_queue_authority` l.578-666, `queue_recovery_status/decision` l.668-870, `authorize_queue_invocation` l.966-1015, `complete` l.1064-1136, `mark_unknown` l.1138, `mark_confirmed_failure` l.1167).
- `src/sabiroute/security/store.py` (`_IDEMPOTENCY_OPERATIONS` = table `sabiroute_idempotency_operations`, l.386+).
- Registers (both) — S4-D2-04/S4R-01/IDEM-07AR-01 rows, owner decisions A–G record, Phase 0 acceptance, all 2026-12-31 entries.
- `docs/planning/SABIROUTE_WP_IDEM_07A_S4_D2_04_LONG_TERM_ADMISSION_PROVENANCE_IMPLEMENTATION_PLAN.md` (Phase 1/2 sections, test matrix).
- `docs/planning/SABIROUTE_WP_IDEM_07A_S4_D2_04_LONG_TERM_ADMISSION_PROVENANCE_AND_EVIDENCE_CUSTODY_OWNER_DECISION_BRIEF.md` (decisions A–G, Phase 0 acceptance, residual risks).
- `docs/planning/SABIROUTE_WP_IDEM_07A_S4_D2_04_HISTORICAL_ROW_COMPATIBILITY_HANDOFF.md` (Gaps 1–3 — the gaps this run acts on).
- `docs/planning/SABIROUTE_WP_IDEM_07A_S4R_08_EXTERNAL_RECONCILIATION_OWNER_DECISION_BRIEF.md` (Q1/Q2 decision record).
- `tests/test_s4_d2_phase0_provenance.py` (harness pattern reuse), `tests/test_s4r08_outcome_persistence_outage_regression.py` (probe setup pattern).

## 3. Files changed (Part A — code + tests, authorized)

| File | Change |
|---|---|
| `src/sabiroute/queue/store.py` | `drain_one()` and `drain()` gained optional keyword-only `provenance_verifier` / `signed_admission_record` / `evidence_object_reference`. Every `is_replay_eligible()` call inside them (drain_one pre-claim, post-claim re-check; drain blocked/live classification) now passes them through, so a supplied verifier is enforced fail-closed (`status != "verified"` — including `unavailable` — blocks the claim; the drain reports the row as `blocked` and never executes). `drain_one` forwards the verifier to the canonical `_replay_entry` provider-boundary call; `drain` forwards to `drain_one`. Default `None` preserves existing behaviour exactly — no new default grants authority, no bypass added. Admin replay and queue replay remain disabled (untouched code paths still refuse them). |
| `tests/test_s4_d2_04_phase1_verifier_wiring.py` (new) | 8 focused regressions, no services needed: valid signature accepted (claim passes the gate; replay then fails closed without PostgreSQL authority → retained, attempts 1); missing record / tampered signature / stale-duplicate binding / substituted queue ID / unavailable signer all rejected with zero state change (attempts 0); `drain` reports verifier rejection as `blocked` without executing; no-verifier default leaves classification unchanged. |

No schema/migration/dependency/config/workflow/secret change was made. Durable signed-record/reference persistence does not fit the existing schema; it is recorded as a proposed owner decision (see §6), not applied.

## 4. Files changed (Part B — documentation only, authorized)

- `docs/planning/SABIROUTE_WP_IDEM_07A_QUARANTINE_PERSISTENCE_AND_RETENTION_DESIGN_PROPOSAL.md` (new): persisted `quarantined` state + fixed reason enum derived from stored values only (no inference/backfill); immutable snapshot via decision-D evidence store; retention/disposal strictly per decision F (owner-only per-ID authorization, no automatic expiry, never a sweep); the exact proposed schema change (3 nullable columns, no DEFAULT, guarded single-row `store.quarantine()` operation) flagged as requiring separate owner authorization; owner decisions OD-1–OD-4 raised, all open.

## 5. Part C — true postmaster restart probe (evidence only)

One-off script `/tmp/s4r08_partc_probe.py` (not checked in; removed nothing from the repo). PostgreSQL **17.10 (Homebrew)**, loopback `127.0.0.1:5432`, database `sabiroute_test_s4r08` only (URL redacted to host/db). Pre-check: `pg_stat_activity` showed only the `postgres` maintenance database — no non-test activity; safe to restart.

Method: synthetic authority row bound/claimed/authorized to `INVOCATION_MAY_HAVE_STARTED`; a SQLAlchemy `before_cursor_execute` hold blocked inside `complete()`'s first UPDATE; genuine `brew services stop postgresql@17` (rc=0, down observed) then `brew services start postgresql@17` (rc=0, up observed); hold released after restoration so the outcome write executed on the dead pre-restart connection.

Results (all asserted, exit 0):

| Observation | Result |
|---|---|
| State before `complete()` | `INVOCATION_MAY_HAVE_STARTED` |
| Postmaster start time | 2026-12-26 08:47:29+01 → **2026-12-31 13:35:32+01** (genuine restart proven) |
| `complete()` during outage | failed, `OperationalError` |
| State after restart | still `INVOCATION_MAY_HAVE_STARTED` — unknown stayed unknown |
| Stale authorization / stale completion | both refused |
| After expiring only this row's lease | second claim `in_progress`; recovery `reconcile`, `owner_reconciliation_required=True`, `automatic_replay_allowed=False`, `invocation_allowed=False`, `terminal=False` |
| Auto-replay | none; zero provider calls (no provider involved at all) |
| Teardown | synthetic row removed (keyed to the probe's blind index only) |

## 6. Validation commands and results

| Command (env: `set -a; . /tmp/s4r08-test-env; set +a` for PG runs) | Result |
|---|---|
| `pytest tests/test_s4_d2_04_phase1_verifier_wiring.py` (no services) | **8 passed**, exit 0 |
| `pytest` wiring + Phase 0 + admin-containment + response-loss + FS-013 offline + FS-013 HTTP (no services) | **103 passed**, exit 0 |
| PG-gated: `test_s4r08_outcome_persistence_outage_regression.py` + `test_s4r08_two_process_recovery_regression.py` + `test_wp_idem_06_postgres.py` (with env) | **19 passed**, exit 0 |
| Skip path: same two regression files with `SABIROUTE_TEST_PG_URL` unset | **2 skipped**, exit 0 |
| `/tmp/s4r08_partc_probe.py` (with env) | all assertions passed, exit 0 |
| `ruff check src/sabiroute/queue/store.py tests/test_s4_d2_04_phase1_verifier_wiring.py` | passed |
| `ruff format tests/test_s4_d2_04_phase1_verifier_wiring.py` | reformatted (new file only; `store.py` has pre-existing format drift, untouched) |
| `mypy src/sabiroute/queue/store.py tests/test_s4_d2_04_phase1_verifier_wiring.py` | Success, 2 files |
| `git diff --check` | clean |

## 7. Owner decisions raised (NOT decided here)

1. **OD-1–OD-4** (quarantine proposal §4): `quarantined` state vocabulary/reason enum; snapshot carrier; the proposed schema change; acceptance of indefinite accumulation until disposal exists.
2. **Durable signed-record/reference persistence**: the wiring accepts an externally supplied verifier/record; nothing in the existing schema can persist signed admission records or evidence references durably. Schema/migration authorization remains pending.
3. **Production default-verifier wiring**: no production call site supplies a verifier yet (by design — no new default grants authority). Making verification mandatory for ordinary/admin authority requires the external signer/evidence infrastructure of decisions A/B/D plus explicit authorization; until then containment rests on the existing scope/origin pair checks (the known S4R-01 limitation).

**Owner acceptance condition (2026-12-31), recorded verbatim in the registers as well:** the provenance verifier remains optional at all call sites and no production caller constructs a real verifier/signer yet — enforcement applies only when a verifier is supplied; Phase 2 (real signer/wiring) remains unauthorized.

## 8. Residual risks

- The drain-path enforcement is only active for callers that supply a verifier; without one, containment is unchanged (string checks) — the S4R-01 limitation persists by design, not oversight.
- `ruff format` drift in `store.py` is pre-existing; this run did not reformat it (would touch unrelated pre-existing lines).
- The Part C probe is one-off evidence, not checked-in coverage; the checked-in regressions still cover backend-termination and lease-isolation equivalents only.
- Statical limits: no production activation, no exactly-once claim, no S4R-08 closure; all five finding statuses unchanged and open.

Next step: owner answers OD-1–OD-4 and the durable-persistence/default-wiring questions; no implementation beyond Part A is authorized.