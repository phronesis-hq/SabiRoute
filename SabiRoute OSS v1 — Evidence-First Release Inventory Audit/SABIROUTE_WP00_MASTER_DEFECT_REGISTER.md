# SabiRoute WP-00 Master Defect Register

**Document:** `SABIROUTE_WP00_MASTER_DEFECT_REGISTER.md`
**Project:** SabiRoute
**Purpose:** Canonical master inventory of defects, security findings, remediation history, verification evidence and residual risk
**Last consolidated investigation date:** 2026-12-30
**Register status:** Consolidated evidence record; not a declaration that every defect is resolved
**Implementation direction:** Continue defect and security investigation/remediation. OSS v1 implementation is NOT AUTHORIZED.

---

## 1. Purpose

This is the master defect register for SabiRoute.

It preserves the project's known defect families and investigation history across:

- WP-00 reconstruction and historical evidence.
- Security audit SEC-A1 through SEC-A14.
- Dependency and container vulnerability investigations.
- Tenant ownership and isolation.
- Authentication and authorization.
- SSRF and outbound connection controls.
- Redis/cache behaviour and process recovery.
- Durable idempotency.
- Queue admission, provenance, replay and quarantine.
- S4-D1 recovery lifecycle.
- S4-D2 queue and admin provenance findings.
- S4R independent review and remediation.
- Packaging, feature boundaries and release composition.
- Documentation and repository hygiene.
- CI, workflow, supply-chain and secret controls.
- Test, lint, type-check and runtime evidence.

The register must retain all original IDs and their remediation history.

### 1.1 Authority and relationship to other documents

This document is the broad engineering defect master.

`SABIROUTE_MASTER_SECURITY_REGISTER.md` is the security-focused companion register.

The two registers must cross-reference each other. They must not independently create duplicate IDs for the same root cause.

### 1.2 Register integrity rules

1. Do not delete an existing ID because the issue has been partially fixed.
2. Do not reuse an existing ID for a different finding.
3. Do not merge distinct root causes merely because they share a work package.
4. Do not split one root cause into duplicate IDs without a documented reason.
5. Preserve historical remediation and test evidence.
6. Distinguish code changes from verified behaviour.
7. Distinguish source evidence from runtime evidence.
8. Distinguish a test pass from production readiness.
9. Keep release impact separate from severity.
10. Record unknowns explicitly.
11. Cross-reference overlapping findings.
12. Do not mark a finding closed merely because a later work package reports a passing suite.

---

## 2. Status definitions

| Status | Meaning |
|---|---|
| OPEN | Defect remains unresolved. |
| PARTIAL | Some remediation exists, but material work remains. |
| FIXED — VERIFY | Remediation was implemented; verification or independent review remains. |
| FIXED — VERIFIED | Remediation passed the required scoped verification. |
| BLOCKED | Further work is blocked by a dependency, environment or owner decision. |
| DESIGN DECISION | An owner-approved policy or architecture decision is required. |
| OWNER ACTION | The owner must approve or perform the action. |
| EVIDENCE GAP | Available evidence does not establish the required behaviour. |
| HISTORICAL | Evidence is from an earlier state and must not be presented as current. |
| ACCEPTED RISK | Explicit owner acceptance is recorded. |
| SUPERSEDED | Replaced by another finding ID; original history remains. |

### 2.1 Verification labels

- SOURCE-CONFIRMED
- TEST-CONFIRMED
- RUNTIME-CONFIRMED
- SCAN-REPORTED
- HISTORICAL
- PARTIAL
- NOT REPRODUCED
- NOT TESTED

---

## 3. Executive summary

SabiRoute has completed substantial investigation and remediation work, but the project still has open defects and evidence gaps.

The most significant areas are:

1. Queue provenance and replay authority.
2. Unknown provider outcomes and duplicate-execution prevention.
3. SSRF and outbound connection safety.
4. Authentication and authorization coverage across all routes.
5. Default exposure of SabiChat, deferred routers and MCP.
6. Dependency and container supply-chain alignment.
7. CI security scanning and workflow permissions.
8. Secret-scan findings.
9. Shared-inference administrative controls.
10. Documentation and phase-register drift.
11. Packaging and product-boundary leakage.
12. CORS and browser-origin policy.
13. Provider authentication failure retry/cooldown behaviour.
14. PostgreSQL, Redis, process-restart and provider-boundary evidence gaps.

### 3.1 Current engineering position

- Tenant ownership validation has been materially improved.
- PostgreSQL-backed tenant HTTP isolation has meaningful controlled evidence.
- Redis outage and recovery behaviour has been investigated using disposable infrastructure.
- Durable idempotency has been implemented behind an activation gate.
- Queue replay has undergone several rounds of remediation and independent review.
- PostgreSQL-backed replay authority has been tested with concurrent processes.
- Unknown timeout outcomes have been prevented from automatically returning to PENDING in the tested path.
- Historical queue provenance and immutable evidence remain important unresolved concerns.
- Candidate LiteLLM compatibility has been tested, but deployment replacement is not authorized.
- OSS v1 implementation GO was rejected. The current objective is continued defect/security investigation and remediation.

---

## 4. Canonical ID and ownership rules

### 4.1 Existing ID families

Preserve these ID families and their existing meanings:

- `WP-00` and work-package IDs.
- `INV-*`
- `SEC-A*`
- `SEC-*`
- `SEC-SECRET-CI`
- `SEC-SSRF-CONNECT`
- `TRV-*`
- `DEP-*`
- `DOC-*`
- `PH-*`
- `BOUNDARY-*`
- `FEAT-*`
- `U-*`
- `AUTH-*`
- `IDEM-*`
- `S4R-*`
- `S4-D1-*`
- `S4-D2-*`

Do not invent replacements for an established ID.

### 4.2 Critical ID collision

`INV-04` means the MCP plugin licence conflict.

The historical orjson vulnerability finding must remain under:

- `TRV-2`
- `DEP-01A–D`
- SEC-A4 / SEC-A4b as audit cross-references.

Do not assign `INV-04` to orjson.

### 4.3 Duplicate handling

Where an audit finding and an engineering defect describe the same root cause:
- Keep the canonical engineering ID.
- Add the audit ID as a cross-reference.
- Do not create a second remediation history.

---

## 5. Master defect index

| ID / family | Defect | Severity | Status | Primary work area |
|---|---|---:|---|---|
| INV-01 / SEC-A1 | Public SabiChat registration | High | OPEN | Registration exposure |
| INV-02 / SEC-A2 | Deferred routers mounted by default | Medium–High | OPEN | Route exposure |
| INV-03 / SEC-A3 | MCP mounted by default | Medium–High | OPEN | MCP exposure |
| INV-04 / SEC-A6 | MCP plugin licence conflict | Medium | OPEN | Licence/governance |
| TRV-2 / DEP-01A–D / SEC-A4/A4b | LiteLLM/orjson vulnerability and dependency findings | High | PARTIAL | Dependency/image security |
| SEC-SECRET-CI / SEC-A5 | Missing CI security scans | High | OPEN | CI security |
| SEC-A7 | Workflow permissions/action pinning | Medium | OPEN | CI workflow hardening |
| SEC-A8 | Provider 401/403 retry/cooldown behaviour | Medium | DESIGN DECISION | Provider health/routing |
| SEC-A9 | Shared-inference control surface | Low | OWNER ACTION | Authorization |
| U-07 / SEC-1 / SEC-SSRF-CONNECT / SEC-A10 | SSRF, DNS rebinding and redirect handling | High | OPEN | Outbound security |
| IDEM-06R-04 / SEC-A11 | Provider status-bearing errors treated as confirmed non-execution | High | FIXED — VERIFY / PARTIAL | Idempotency |
| TRV-3 / SEC-A12 | Credential-shaped local values | High control concern | PARTIAL / OWNER ACTION | Secret hygiene |
| SEC-A13 | Mutable container/service tags | Medium | OPEN | Supply chain |
| SEC-A14 | CORS/browser security assumptions | Low | OPEN | Browser policy |
| DOC-01A–DOC-05 | Documentation/repository defects | Low–Medium | PARTIAL / OPEN | Documentation |
| PH-75 | Phase documentation/register drift | Medium | OPEN / RECONCILIATION REQUIRED | Planning evidence |
| BOUNDARY-01–02 | Package/release boundary leakage | Medium | OPEN | Packaging |
| FEAT-01A–F | Docker web asset boundary leakage | Medium | OPEN | Container packaging |
| DEP-03 | Optional MCP dependency in core dependencies | Medium | OPEN | Dependency architecture |
| DEP-04 | SBOM/third-party inventory and NOTICE gap | Medium | PARTIAL | Supply-chain evidence |
| DEP-05 | LiteLLM image/dependency security residuals | High | PARTIAL | Container security |
| DEP-06 | Candidate LiteLLM 1.115.1 residual findings | Medium | PARTIAL | Candidate review |
| U-02 / AUTH-01–04 | Route-by-route authentication/authorization audit incomplete | High | OPEN / EVIDENCE GAP | Authorization |
| S4-D2-01 | Controlled timeout/reset/response-loss handling | High | PARTIAL | Queue/provider boundary |
| S4-D2-02 | Replay-specific status-bearing errors | High | FIXED — VERIFY | Replay outcome classification |
| S4-D2-03 | Replay claim terminal-state classification | High | FIXED — VERIFY | Replay state |
| S4-D2-04 | Admin scope/provenance mutation authority | High | CONTAINED / INDEPENDENT RE-REVIEW ACCEPTED WITH CONDITIONS / OWNER FINAL ACCEPTANCE AND LONG-TERM PROVENANCE OPEN | Queue provenance |
| S4-D2-05 | Real provider response-loss evidence | High | REAL PROVIDER RESPONSE-LOSS EVIDENCE CAPTURED / SELECTED PG-PROCESS INTEGRATION VERIFIED / OTHER INTEGRATION GAPS OPEN | Provider boundary |
| IDEM-06R-01 | Queue replay bypass | High | PARTIAL | Queue replay |
| IDEM-06R-02 | Blind-index activation overwrite | High | OPEN / verify exact remediation | Durable idempotency |
| IDEM-06R-03 | Readiness branch always not ready | High | OPEN / verify exact remediation | Activation readiness |
| IDEM-06R-04 | Status-bearing provider error ambiguity | High | FIXED — VERIFY / PARTIAL | Provider outcome |
| IDEM-07AR-01 | Queue admission/replay eligibility weakness | High | CONTAINED / INDEPENDENT RE-REVIEW ACCEPTED WITH CONDITIONS / OWNER FINAL ACCEPTANCE AND HISTORICAL PROVENANCE OPEN | Queue replay |
| IDEM-07AR-02 | Stranded replay/recovery handling | High | PARTIAL | Queue recovery |
| S4R-01 | Low-level queue admission provenance | High | CONTAINED FOR ADMIN REPLAY / INDEPENDENT RE-REVIEW ACCEPTED WITH CONDITIONS / OWNER FINAL ACCEPTANCE AND PERSISTED ORIGIN TRUST OPEN | Provenance |
| S4R-02 | Ordinary replay lacks PG authority check | High | FIXED — VERIFY | Replay authority |
| S4R-03 | Stale/synthetic queue record during drain | High | FIXED — VERIFY | Concurrency |
| S4R-04 | Ambiguous EngineError requeued | High | FIXED — VERIFY / PARTIAL | Unknown outcome |
| S4R-05 | Scheduler accepts arbitrary executor | High | FIXED — VERIFY | Execution boundary |
| S4R-06 | Resume race | Medium | PARTIAL | Recovery concurrency |
| S4R-07 | Purge/drain race | Medium | PARTIAL | Evidence lifecycle |
| S4R-08 | Missing PG/Redis/process/provider evidence | High | PARTIAL — SELECTED PG/MULTIPROCESS AND REDIS-SERVICE TESTS VERIFIED / COMPLETE QUEUE-RECOVERY EVIDENCE OPEN | Integration evidence |
| S4R-09 | Replay-marker authority | High | FIXED — VERIFY | Replay identity |

---

**2026-12-31 owner decision record:** Owner decisions A–G for long-term admission provenance, evidence storage and key custody were recorded and approved for S4-D2-04, S4R-01 and IDEM-07AR-01. This is a decision record only. Implementation, activation, acceptance and closure remain not implemented/not accepted. Existing statuses, IDs and history are preserved. S4-D2-05 and S4R-08 statuses are unchanged.

**2026-12-31 Phase 0 implementation evidence for S4-D2-04 / S4R-01 / IDEM-07AR-01:** Provider-agnostic signed-admission, evidence-log and WORM contracts, offline fakes, and fail-closed verification are implemented in `src/sabiroute/provenance.py`; optional verifier hooks are exercised at eligibility and `_replay_entry()` boundaries. The focused Phase 0 plus plan-named containment/response-loss suites passed **31 tests** with no skips using `env -u DATABASE_URL -u SABIROUTE_TEST_PG_URL -u SABIROUTE_TEST_REDIS_URL PYTHONDONTWRITEBYTECODE=1 ./.venv/bin/python -m pytest -q -o addopts= tests/test_s4_d2_phase0_provenance.py tests/test_s4_d2_admin_replay_containment.py tests/test_s4_d2_provider_response_loss.py`. Ruff and mypy passed on the Phase 0 module and tests. No live/external service or provider was used. This records Phase 0 offline implementation only: historical rows remain quarantined, runtime defaults and disabled controls are unchanged, and the existing finding statuses remain open for owner acceptance and long-term provenance; no acceptance or closure is implied.

**2026-12-31 OWNER PHASE 0 ACCEPTANCE — S4-D2-04 / S4R-01 / IDEM-07AR-01:** The owner accepts only the offline Phase 0 contracts and tests: 14 focused tests passed; the combined Phase 0, containment and response-loss suites passed 31 tests (0 failed, 0 skipped); Ruff, mypy and `git diff --check` passed. The signer/stores remain offline fakes; there is no durable signed-record/reference persistence, production verifier wiring or real HSM/KMS/external log/WORM integration. Historical rows remain quarantined indefinitely, without backfill or provenance inference. Admin replay remains disabled; queue replay and durable-idempotency activation remain off; no production activation occurred. S4-D2-04, S4R-01 and IDEM-07AR-01 remain open/not closed; S4-D2-05 and S4R-08 are unchanged. Phase 1, Phase 2, external provisioning, dependency/schema/migration changes, activation and historical reconciliation require separate owner authorization. This acceptance does not close any finding.

**2026-12-31 read-only integration evidence for S4-D2-05 / S4R-08:** PostgreSQL 17.10 on the dedicated disposable loopback database `sabiroute_test_s4r08`: `tests/test_wp_idem_06_postgres.py` passed 16 tests, including exact queue-authority binding, stale-worker fencing, synchronized two-process claim, process-exit recovery and cross-process SQLite mutation rejection. A controlled `OperationalError` injected at the real PostgreSQL authority store's `complete()` boundary after a fake provider returned acceptance left the queue `REPLAYING` with `provider_outcome_unknown` and PostgreSQL at `INVOCATION_MAY_HAVE_STARTED`; a subsequent claim was `in_progress`, recovery required reconciliation, and there was no second provider call. This is method-level fault injection, not a PostgreSQL server outage. Separately, the S4R-C report documents an actual disposable-PostgreSQL stop/restart during `complete()`; after restart the operation remained `INVOCATION_MAY_HAVE_STARTED` and claim returned `in_progress`. The Redis-gated integration selection passed 36 tests against a newly spawned disposable local Redis 8.10.2 instance, database 15; the existing auth-protected Redis service was not exercised. These tests used fake providers only; no live provider or production resource was used, and no historical queue data was targeted. Both finding statuses above remain unchanged and open. Additional PostgreSQL failure/outage variants, the authenticated Redis instance, complete recovery/failover behavior, historical database compatibility and production behavior remain unproven; neither finding is closed.

---

**2026-12-31 focused integration rerun — additive evidence:** `tests/test_wp_idem_06_postgres.py` passed **16/16** on PostgreSQL **17.10** at `127.0.0.1/sabiroute_test_s4r08`. Two independent claimant processes yielded exactly one invocation authorization; a separate worker/mutator process pair changed the SQLite queue body after PG authorization and was rejected before provider invocation; fake-provider process exit after acceptance left the next PG claim `in_progress`; and the tested expired `EXECUTION_AUTHORIZED` lease recovered with a higher fencing generation while the stale fence was refused. The recovery status matrix classified `UNKNOWN` as reconciliation-required. Redis-gated commands passed **9** rate-limit/signal-persistence tests and **12** Redis control tests (**15 deselected**) against authenticated loopback Redis **8.10.2**, database **15**. Those Redis cases do not test queue replay authority. Fake-provider/SQLite tests kept unknown timeout/reset outcomes `REPLAYING` and made no second invocation. No live provider was called.

The existing S4R-C report documents a separate disposable-PostgreSQL stop/restart during `complete()`, with `OperationalError` and a subsequent `in_progress` claim. That fault was not repeated by the 16-test rerun. Remaining gaps include the complete restart/second-worker recovery matrix, external reconciliation/evidence custody, real historical database compatibility, broader provider coverage, and production behavior. Both findings remain open; no production-readiness or exactly-once claim is made.

**2026-12-31 isolated PostgreSQL outcome-persistence outage drill — fake provider only:** On PostgreSQL 17.10 at `127.0.0.1/sabiroute_test_s4r08`, a one-off connection hook terminated only the exact `PostgresIdempotencyStore.complete()` backend PID using `pg_terminate_backend`, constrained to the named test database/current role. The system PostgreSQL server was not stopped, restarted or reconfigured. The fake provider was invoked once and recorded acceptance; outcome persistence failed, leaving the queue `replaying`, attempts `1`, `provider_outcome_unknown`, and PostgreSQL `INVOCATION_MAY_HAVE_STARTED` with a live lease. After expiring only this synthetic row's lease, a separate worker got `in_progress`; its recovery decision was `reconciliation_required` / `reconcile`, automatic replay was false, stale authorization/completion were refused, queue drain remained `replaying`, direct replay returned false, and it made zero provider calls. PostgreSQL remained reachable and its postmaster start time was unchanged. The synthetic authority row and temporary SQLite queue were removed. Focused existing PG tests passed **16/16**; admin-containment and provider-response-loss tests passed **17/17**; the inline drill assertions passed. No checked-in automated regression currently performs this backend termination during `complete()`; the drill is one-off evidence, not persistent test coverage. This proves only the scoped connection-loss and second-worker path, not a complete recovery matrix, external reconciliation, historical compatibility, production behavior or exactly-once execution. S4-D2-05 and S4R-08 remain open.

**2026-12-31 checked-in S4R-08 regression (additive; supersedes the "no checked-in automated regression" gap note above):** `tests/test_s4r08_outcome_persistence_outage_regression.py` encodes the same scoped drill as one opt-in PostgreSQL-gated pytest test on `sabiroute_test_s4r08` only, with a fake provider, backend termination restricted to that test database during `complete()`, and teardown cleanup of the synthetic row. It asserts `replaying` / `provider_outcome_unknown`, `INVOCATION_MAY_HAVE_STARTED` with no confirmed failure, one provider call, second-worker `reconciliation_required` with zero provider calls, refused stale authorization/completion, drain staying `replaying`, and direct replay returning false; it skips cleanly without a loopback test database named `sabiroute_test_s4r08`. Focused run passed (exit 0); combined PG-gated and S4-D2 selection passed 49 with 0 failures; the skip path was confirmed with `SABIROUTE_TEST_PG_URL` unset (1 skipped); ruff, mypy and `git diff --check` passed. This is persistent coverage of one scoped connection-loss path only; the complete recovery matrix, external reconciliation, historical compatibility, production behavior and exactly-once execution remain unproven. S4R-08 and S4-D2-05 statuses are unchanged and open.

**2026-12-31 two-process S4R-08 recovery regression (additive):** `tests/test_s4r08_two_process_recovery_regression.py` extends the checked-in regression above from an in-process second worker to two real spawned OS processes on `sabiroute_test_s4r08` only. Worker A binds the synthetic authority, replays through a fake provider, fails the outcome write via a statement-matched scoped `pg_terminate_backend`, and exits leaving the queue `replaying` / `provider_outcome_unknown` and authority `INVOCATION_MAY_HAVE_STARTED`; after the parent expires the synthetic lease, worker B (separate process) returns `reconciliation_required` with zero provider calls, refuses stale authorization/completion, leaves drain `replaying`, and direct replay returns false. Focused run passed (exit 0); combined PG-gated and S4-D2/S4R-08 selection passed 50 with 0 failures; skip path confirmed with `SABIROUTE_TEST_PG_URL` unset (1 skipped); ruff, mypy and `git diff --check` passed. The system PostgreSQL server was never stopped or reconfigured; no live provider was called. This is persistent cross-process evidence for this one scoped recovery path only; the complete recovery matrix, external reconciliation, historical compatibility, production behavior and exactly-once execution remain unproven. S4R-08 and S4-D2-05 statuses are unchanged and open.

**2026-12-31 S4R-C stop/restart probe re-run — DB-isolation equivalent, evidence only:** Re-ran the S4R-C outage probe against the shared Homebrew PostgreSQL 17.10 at `127.0.0.1/sabiroute_test_s4r08` without stopping or restarting the postmaster (forbidden without owner approval). During `complete()`, the probe set `ALTER DATABASE sabiroute_test_s4r08 WITH allow_connections = off` and terminated the executing backend; new connections to the test DB were refused during the outage window; `allow_connections = on` restored service ("restart"). Fake provider only: one call, accepted; outcome write failed; queue `replaying` / `provider_outcome_unknown`; authority stayed `INVOCATION_MAY_HAVE_STARTED` after service returned; lease expiry led to `reconciliation_required` / `reconcile`, automatic replay false, claim `in_progress`, stale authorization refused, direct replay false, drain `replaying`, one total provider call. `pg_postmaster_start_time()` unchanged, so this is a database-isolation equivalent of the S4R-C server stop/restart, not a true postmaster restart — a named residual gap. `allow_connections` restored and verified; synthetic row removed. Evidence-only scope: no automated test added. S4R-08 and S4-D2-05 statuses are unchanged and open.

**2026-12-31 authenticated Redis gated runs — evidence only:** The "authenticated Redis instance … not exercised" gap is closed for this selection. The three Redis-gated suites (`tests/test_rate_limit_redis.py`, `tests/test_phase12_persistence_redis.py`, `tests/test_r3_real_service_controls.py`) passed **36 / 0 failed / 0 skipped** (per file 4 / 5 / 27; every command exit 0) against the authenticated loopback Redis **8.10.2** at `127.0.0.1:6379`, database **15** only, URL sourced from the owner-provided env file and never printed. Auth positively confirmed: `PING` via the configured URL succeeds with no `NOAUTH`, and the same endpoint rejects an unauthenticated client (`AuthenticationError`). This proves rate limiting, scoring-signal persistence and the R3 guard/redaction controls over the authenticated service; it does not prove queue replay authority, cooldown, tenant isolation beyond the asserted tests, failover, or production behavior. No code/test/config changes; the run remains manual, not CI. S4R-08 and S4-D2-05 statuses are unchanged and open.

**2026-12-31 historical-row compatibility analysis — S4-D2-04 / S4R-01 / IDEM-07AR-01 (additive; READ-ONLY, static analysis only):** Legacy queue shapes (NULL `execution_scope`/`admission_origin` rows, historical admin-like rows persisted as ordinary, ambiguous rows) were catalogued against the current eligibility/replay logic (`eligibility.py:26-85`, `store.py` purge/`drain_one`/`drain`/`resume`, `scheduler.py:104-108`, `commands.py:544-593`). STATIC-ANALYSIS FINDING: all three shapes are excluded from every replay, expiry, deletion, resume and scheduler path by the fail-closed scope/origin pair checks; none is marked FAILED or replayed; no backfill or provenance inference exists. Three gaps confirmed: (1) the `provenance_verifier` hook is optional and has no production call site, so valid-looking ordinary pairs remain protected only by the client-mutable string check; (2) there is no persisted quarantine state or quarantine reason — "quarantined indefinitely" is implicit `pending` + drain `blocked`, with no schema backing owner policy §11.5 item 6; (3) indefinitely blocked legacy rows are never purged and have no retention/disposal path. Reconciliation, verifier wiring, a quarantine schema and retention policy are owner decisions, not implemented. Full catalogue: `docs/planning/SABIROUTE_WP_IDEM_07A_S4_D2_04_HISTORICAL_ROW_COMPATIBILITY_HANDOFF.md`. No source/test/config/schema changes; no real queue queried; S4-D2-04, S4R-01 and IDEM-07AR-01 statuses are unchanged and open.

**2026-12-31 owner decision record — external reconciliation policy (S4R-08):** The owner decided the two policy questions in `docs/planning/SABIROUTE_WP_IDEM_07A_S4R_08_EXTERNAL_RECONCILIATION_OWNER_DECISION_BRIEF.md`. Q1: Option 2 — out-of-band signed reconciliation record plus WORM evidence, digest in PostgreSQL, consistent with approved decisions A/B/D/E/F. Q2: terminal-only — reconciliation may only resolve/close an unknown-outcome record with documented owner evidence; it does NOT enable replay or a second provider invocation; replay remains a separate, separately authorized owner action per exact queue ID, only with a confirmed provider outcome or verified pre-send determination. Fail-closed without PostgreSQL, no auto-replay, no silent conversion of unknown to failed/PENDING, no inference, no background sweeps are reaffirmed. This is a decision record only: nothing is implemented, activated, tested or accepted; S4R-08, S4-D2-05, S4-D2-04, S4R-01 and IDEM-07AR-01 statuses are unchanged and open.

**2026-12-31 Phase 1 verifier wiring + quarantine design + true postmaster restart probe (additive; owner-authorized A/B/C):** (A) The accepted Phase 0 provenance verifier is now plumbed through the queue drain decision points: `QueueStore.drain_one()` and `QueueStore.drain()` accept optional `provenance_verifier`/`signed_admission_record`/`evidence_object_reference` and enforce them fail-closed (any non-`verified` status, including `unavailable`, blocks the claim and records `blocked` without executing); the verifier is forwarded to the canonical `_replay_entry` provider boundary. No new default grants authority; callers that supply no verifier keep existing containment exactly. New focused regression `tests/test_s4_d2_04_phase1_verifier_wiring.py` passed **8/8** (valid signature accepted; missing/invalid/tampered signature, substituted queue ID, stale/duplicate binding rejected; unavailable verifier fails closed; no-verifier default grants nothing new); combined S4-D2 + FS-013 queue selection passed **103** with no services configured; PG-gated S4R-08 selection passed **19** on `sabiroute_test_s4r08`; skip path confirmed (2 skipped with `SABIROUTE_TEST_PG_URL` unset); ruff, mypy and `git diff --check` passed. Durable signed-record persistence does not exist in schema; that remains a proposed owner decision, not applied. (B) Quarantine persistence + retention/disposal design written as documentation only (`docs/planning/SABIROUTE_WP_IDEM_07A_QUARANTINE_PERSISTENCE_AND_RETENTION_DESIGN_PROPOSAL.md`); proposed schema columns and owner decisions OD-1–OD-4 are NOT applied/decided. (C) A genuine Homebrew PostgreSQL 17.10 stop/restart was performed during an in-flight synthetic `complete()` on `sabiroute_test_s4r08` only (postmaster start time moved 2026-12-26 → 2026-12-31): the outcome write failed with `OperationalError`, the row stayed `INVOCATION_MAY_HAVE_STARTED`, stale authorization/completion were refused, lease expiry led to `in_progress` + `reconcile` with `owner_reconciliation_required=True`, `automatic_replay_allowed=False`, zero provider calls; synthetic row removed. This closes the "true postmaster restart" gap recorded for S4R-C/S4R-08. Owner acceptance condition: the provenance verifier remains optional at all call sites and no production caller constructs a real verifier/signer yet — enforcement applies only when a verifier is supplied; Phase 2 (real signer/wiring) remains unauthorized. S4-D2-04, S4R-01, IDEM-07AR-01, S4R-08 and S4-D2-05 statuses are unchanged and open; no activation occurred.

**2026-12-31 Phase 2 offline signer call-site wiring (additive; owner-authorized offline scope):** The production call sites now construct and supply the accepted Phase 0 provenance verifier through an OFFLINE signer wiring: new `src/sabiroute/queue/provenance_wiring.py` (`AdmissionProvenanceWiring` — offline HMAC signer + evidence log + WORM store + in-process per-row registry; `install_offline_provenance_wiring`/`current_provenance_wiring`); the admission site (`queue/enqueue.py` `maybe_queue`) signs and binds each enqueued ordinary row and refuses admission (`provenance_unavailable`) when the signer/evidence/WORM stack is unavailable; the drain site (`commands.py` `_queue`) supplies the per-row resolving verifier to `store.drain`/`drain_one`/`_replay_entry` on both serial and concurrent paths. Fail closed everywhere: absent/invalid/tampered/stale/substituted/unavailable records block the claim and are never executed; nothing falls through to the static origin/scope pair check; no new default grants authority (with no wiring installed every call site passes `None` and behaviour is byte-identical to pre-Phase-2); admin replay and queue replay remain disabled; historical rows are never backfilled and stay quarantined (`blocked`, not found). New regression `tests/test_s4_d2_04_phase2_offline_signer_wiring.py` passed **15/15**; combined S4-D2/FS-013/scheduler selection **130 passed**; PG-gated S4R-08 selection **19 passed** on `sabiroute_test_s4r08`; skip path confirmed (2 skipped with `SABIROUTE_TEST_PG_URL` unset); ruff, mypy and `git diff --check` passed. Real signer key custody (HSM/KMS), a durable signed-record/evidence store and any external service are NOT implemented or emulated and remain separately authorized Phase 2b/Phase 3 owner decisions. S4-D2-04, S4R-01, IDEM-07AR-01, S4R-08 and S4-D2-05 statuses are unchanged and open; no activation occurred. `install_offline_provenance_wiring()` has no production call site and is never invoked at startup — enforcement is dormant unless installed; installation is an activation decision that remains unauthorized/pending owner decision.
**2026-12-31 Phase 2 blocking-gap closure — scheduler verifier supply + jobs-facade admission signing (additive; owner-authorized):** The two enforcement-coverage gaps confirmed by the readiness assessment are now closed in code (S4-D2-04 / S4R-01 / IDEM-07AR-01): (1) `queue/scheduler.py` `_run_one` now resolves `current_provenance_wiring()` and supplies the installed per-row verifier to its `store.drain_one` call, so the concurrent scheduler path no longer claims or state-mutates a row gated only by the static origin/scope pair check; (2) `queue/jobs.py` `JobFacade.submit` now runs the same signing/binding admission hook as `queue/enqueue.py` `maybe_queue` after `enqueue_ordinary_completion` — an admission refusal releases the bound queue authority and refuses with the new `JobRefusal.PROVENANCE_UNAVAILABLE` (detail `provenance_unavailable`) instead of returning a job for an unsigned row; no new HTTP surface, `POST /admin/jobs` remains a hard 409. Fail-closed preserved: with no wiring installed both sites pass nothing and behaviour is unchanged (regression-pinned); historical rows are never backfilled; nothing falls through to the static pair check when a verifier is present. The Phase 2 handoff/register "verifier supplied on both serial and concurrent paths" claim is corrected: the scheduler's own `drain_one` supplied no verifier until this pass (the `_scheduled_replay` closure's verifier was unreachable for ordinary rows). New regression `tests/test_s4_d2_04_phase2_gap_closure.py` passed **7/7**; combined offline selection **156 passed, 2 skipped**; PG-gated selection **145 passed** on `sabiroute_test_s4r08` (loopback disposable, credentials never printed); skip path confirmed; ruff/mypy clean on the touched files; `git diff --check` clean. `install_offline_provenance_wiring()` still has no production call site and is never invoked at startup — activation remains unauthorized/pending owner decision. Findings S4-D2-04, S4R-01, IDEM-07AR-01, S4R-08 and S4-D2-05 statuses are unchanged and OPEN; no IDs redefined, no findings closed. Detail: `docs/planning/SABIROUTE_WP_IDEM_07A_PHASE2_GAP_CLOSURE_HANDOFF.md`.
**2026-12-31 owner acceptance — Phase 2 blocking-gap closure (P5) accepted (additive; record only):** The owner accepted the closure of the two enforcement-coverage gaps confirmed by the readiness assessment and fixed in the gap-closure pass (scheduler `drain_one` verifier supply; jobs-facade admission signing with `provenance_unavailable` refusal; detail: `docs/planning/SABIROUTE_WP_IDEM_07A_PHASE2_GAP_CLOSURE_HANDOFF.md`). This is an acceptance record only: findings S4-D2-04, S4R-01, IDEM-07AR-01, S4R-08 and S4-D2-05 statuses are unchanged and remain OPEN; no IDs redefined, no findings closed. Activation remains gated pending the remaining separately authorized owner decisions P1-P4/P6: durable signed-record/evidence/WORM stores, real HSM/KMS signer key custody, a startup-installation owner and restart strategy, and a retention/disposal path for blocked rows (OD-1-OD-4 open). `install_offline_provenance_wiring()` still has no production call site and is never invoked at startup; no activation occurred.
**2026-12-31 owner decision — activation prerequisites P1/P2/P3/P4-P6 DECIDED (additive; decision record only):** The owner approved the four activation-prerequisite decision clusters (`docs/planning/SABIROUTE_WP_IDEM_07A_PROVENANCE_ACTIVATION_PREREQUISITES_OWNER_DECISION_BRIEF.md`): P1 Option 2 — external signed evidence log + WORM object store canonical, local stores hold only digest/reference/key id, with Option 3's local reference cache permitted later as performance-only and never able to grant authority; P2 Option 1 — cloud KMS signing key, managed rotation, IAM-audited use, key-id rotation/revocation semantics as described, fail closed on outage; P3 Option 1 as the end state — explicit bootstrap installer behind an owner-authorized enable flag, gated on P1+P2, Option 2 dormancy remains the state until then, Option 3 (auto-install in-memory) rejected; P4/P6 OD-1–OD-4 all Option 1 — terminal `quarantined` state + fixed reason enum (label only, never authority), external signed evidence log + WORM carrier, the three additive columns + guarded single-row quarantine operation as one separate future authorization (not applied now), and accumulation accepted indefinitely until a per-ID disposal authorization exists. Four items are recorded as unresolved owner questions: where per-ID disposal authorizations live; legal-hold interaction; extension of the quarantined vocabulary to newly blocked rows; and any remaining retention detail the brief names. This is a decision record only: activation, schema/migration, infrastructure provisioning and implementation remain separately unauthorized; findings S4-D2-04, S4R-01, IDEM-07AR-01, S4R-08 and S4-D2-05 statuses are unchanged and remain OPEN; no IDs redefined, no findings closed; no code, schema or infrastructure change; no activation occurred.

**2026-12-31 OD-3 quarantine persistence — additive schema columns + guarded single-row operation (additive; owner-authorized schema/migration scope):** Under the owner's separate schema/migration authorization for OD-3 only (the consolidated prerequisites decision, OD-1–OD-4 Option 1), the SQLite `queue_entries` table gains three additive columns — `quarantine_reason`, `quarantine_snapshot_ref`, `quarantined_at` — with no DEFAULT and no backfill (existing rows keep NULLs), added both in the fresh schema and by the store's existing additive `ALTER TABLE` upgrade path; `queue_entries` has no PostgreSQL counterpart, so no PostgreSQL table changed and the authoritative PostgreSQL schema is unaffected (regression-pinned). The application state vocabulary gains the terminal `quarantined` state and the fixed reason enum (`null_scope`, `null_origin`, `pair_mismatch`, `owner_review`, `reconciliation_pending`). New `QueueStore.quarantine(queue_id, reason=, snapshot_ref=, authorized_by=)` is a guarded single-row UPDATE `WHERE state = 'pending'`: it refuses an unknown reason (`invalid_reason`), refuses without an evidence reference or authorization (`quarantine_unauthorized`), refuses a reason the row's stored shape does not match (`quarantine_not_applicable`), refuses any non-pending row (`invalid_state`) and an unknown id (`unknown_job`), and never touches scope, origin or authority fields — a label only, never authority, never replay, never provenance inference, never a sweep. `is_origin_provenance_eligible` now returns False for a `quarantined` row, so it is never expired, deleted or resumed; `is_replay_eligible` already required `pending`, so quarantine is terminal without weakening any existing check. No automatic sweeping, no new defaults or bypasses; admin replay and queue replay remain disabled; legacy rows are not backfilled. New regression `tests/test_s4_d2_04_od3_quarantine_persistence.py` passed **13** with **1** PostgreSQL skip (14 collected); existing S4-D2/queue/S4R-08 selection **196 passed, 2 skipped** with the test URL unset; PG-gated selection **33 passed** on PostgreSQL **17.10 (Homebrew)** at `127.0.0.1/sabiroute_test_s4r08` (credentials never printed); broader queue/job/provenance/schema selection **463 passed**; full offline suite **5648 passed, 31 skipped** with 2 failures confined to `tests/test_harness_conformance_r2b.py` (pinned Claude Code CLI version 2.1.347 vs installed 2.1.358 — unrelated to this change, pre-existing in this environment); ruff and mypy clean on the touched files; `git diff --check` clean. No activation: `install_offline_provenance_wiring()` still has no production call site. Findings S4-D2-04, S4R-01, IDEM-07AR-01, S4R-08 and S4-D2-05 statuses are unchanged and remain OPEN; no IDs redefined, no findings closed. Activation, P1/P2 infrastructure provisioning and any disposal path remain separately unauthorized. Detail: `docs/planning/SABIROUTE_WP_IDEM_07A_OD3_QUARANTINE_PERSISTENCE_HANDOFF.md`.
## 6. Security and application-surface defects

### 6.1 INV-01 / SEC-A1 — Public SabiChat registration

**Severity:** High
**Status:** OPEN

Public SabiChat registration was identified as a security concern.

Required work:
- Inventory registration routes.
- Establish default exposure.
- Verify account activation and authorization.
- Ensure registration cannot create privileged gateway identities.
- Test default-disabled behaviour and explicitly enabled behaviour.

Cross-reference: `SABIROUTE_MASTER_SECURITY_REGISTER.md`, SEC-A1.

### 6.2 INV-02 / SEC-A2 — Deferred routers mounted by default

**Severity:** Medium–High
**Status:** OPEN

Deferred routers were found mounted by default.

Required work:
- Inventory mounted routes.
- Separate core and deferred surfaces.
- Make deferred functionality opt-in.
- Verify authorization on every enabled path.
- Test default route inventory.

**Remediation note (2027-01-01, additive; status remains OPEN):** Deferred
SCIE, MCP, product/admin extensions, shared-inference, legal, tenant and billing
routers now require explicit opt-in flags and default off. Core routes remain
mounted. The default route count changed from 115 to 52 HTTP operations.
Independent review remains required; no finding is closed.

**Blocker-fix note (2027-01-01, additive; status remains OPEN):** SCIE now
mounts only through `deferred_features.scie`; tenant fixtures explicitly opt
into tenant/billing/shared-inference routes. Migration and 404 behavior are
documented. Independent re-review remains required.

**Owner acceptance note (2027-01-01, additive; status remains OPEN):** Owner
accepted the independent re-review verdict `ACCEPTED WITH CONDITIONS`. Both
initial findings (IR-INV02-01 SCIE opt-in bypass; IR-INV02-02 tenant migration
break) are fixed and verified: SCIE mounts only with
`deferred_features.scie=true`; tenant/workspace/wallet suites pass with
explicit opt-ins. Confirmed: default 52 routes; SCIE 74, MCP 53, admin
extensions 82, shared inference 84, tenant 80, billing 90, legal 54; tenant
suites 26/31/10; U-02/deferred 507; PG-gated 74 passed, 3 skipped; ruff, mypy,
`git diff --check` passed. Residual conditions: top-level config
`extra="allow"`; existing deployments need migration opt-ins;
`admin_extensions` is a broad bundle; static UI mounts are outside OpenAPI
route counts. INV-02 remains OPEN; no finding closure is claimed and production
activation remains unauthorized.

Cross-reference: SEC-A2.

### 6.3 INV-03 / SEC-A3 — MCP mounted by default

**Severity:** Medium–High
**Status:** OPEN

MCP functionality was found mounted by default.

Required work:
- Make MCP opt-in where not required.
- Audit MCP authentication and authorization.
- Verify tenant identity propagation.
- Audit tool execution and outbound access.
- Test disabled MCP paths.

Cross-reference: SEC-A3.

### 6.4 INV-04 / SEC-A6 — MCP plugin licence conflict

**Severity:** Medium
**Status:** OPEN

MCP plugin licence metadata and the intended proprietary-versus-MIT position conflict.

Required work:
- Confirm source and third-party licensing.
- Obtain owner decision.
- Align plugin metadata, package metadata and repository documentation.
- Review notices and attribution.

**ID rule:** INV-04 is not an orjson finding.

---

## 7. Dependency, image and supply-chain defects

### 7.1 TRV-2 / DEP-01A–D — LiteLLM/orjson dependency vulnerability family

**Severity:** High historical supply-chain concern
**Status:** PARTIAL / verify current image

The earlier LiteLLM dependency graph included proxy extras and orjson vulnerability exposure.

Remediation history:
1. Removed LiteLLM proxy extras from the root dependency declaration.
2. Retained LiteLLM core.
3. Reconciled direct dependencies after collection failures.
4. Updated the lockfile.
5. Updated MCP plugin manifest and a stale manifest test assertion.
6. Conducted subsequent package and container investigation.

Important detail:
- SabiRoute's described architecture uses the HTTP LiteLLM client/provider harness rather than importing `litellm.proxy` in-process.
- Removing proxy extras from the root package does not, by itself, prove that the container image is safe.
- A local `.venv` later contained `orjson-3.12.0.dist-info/METADATA`, despite an earlier claim that it was absent. This requires reconciliation.

Recorded changes in WP-02A:
- `pyproject.toml`
- `uv.lock`
- `plugins/sabiroute-mcp/pyproject.toml`
- `tests/test_engine_boundary_imports.py`
- `tests/test_pl1_sabiroute_mcp.py`
- Master defect register
- New root-level closeout handoff

Recorded tests:
- Core suite: 5,507 passed, 11 skipped, 2 warnings, excluding `tests/test_harness_conformance_r2b.py` as SabiCrew/harness boundary.
- Focused suite: 93 passed.
- Provider/streaming: 124 passed.
- Broad Ruff: three findings.
- Mypy: two typing diagnostics in `src/sabiroute/outcomes.py:274–275`.

**Residual**
- Local virtual-environment metadata needs reconciliation.
- Exact image dependency graph requires current verification.
- The historical scan cannot establish current deployed-image status.

### 7.2 WP-02A-B — LiteLLM 1.103.0 container investigation

**Status:** PARTIAL / historical scan evidence

Exact image investigated:
- `ghcr.io/berriai/litellm:v1.103.0`
- Digest: `sha256:bd089afdcd35b894b14a93f9743cdc8b591f82da1a38dd43a010a7b0c9de5fd7`

Recorded properties:
- ARM64.
- CPython 3.13.15.
- Container runs as root.
- Approximate image size: 1.68 GB.
- No container was started or changed.
- No image was pulled and no registry was contacted during that investigation.

Offline Trivy scan of a manually reconstructed Docker overlay:
- 253 findings.
- 7 Critical.
- 79 High.
- 126 Medium.
- 41 Low.
- 127 OS packages.
- 126 Python packages.
- orjson 3.11.6.

Reported CVEs:
- `CVE-2026-120506` — Critical.
- `CVE-2026-111182` — High.
- `CVE-2026-111189` — Medium.
- `CVE-2026-111186` — no finding in that scan.
- Separate LiteLLM `CVE-2026-114612` — High, with fix guidance including 1.103.1.

SBOM:
- SPDX 2.3.
- 256 packages.

Caveats:
- Overlay reconstruction introduces scan limitations.
- The scan is not proof of a live exploit.
- The released-memoryview precondition for CVE-2026-111189 was not established.
- No container replacement was authorized.

Recorded validation:
- Full suite 5,507 passed, 11 skipped, 2 warnings, with the SabiCrew/harness exclusion.
- Targeted suite 124 passed.
- Targeted Ruff passed.
- Broad Ruff had three findings.
- Mypy had two diagnostics.
- `uv lock --check` passed.
- `git diff --check` passed.

### 7.3 WP-02A-C/D/E — LiteLLM 1.115.1 candidate

**Status:** PARTIAL / candidate only

Candidate findings:
- ARM64.
- CPython 3.13.18.
- `meteorjson` 3.13.0.
- orjson absent from candidate inventory.
- SPDX SBOM: 332 packages.
- Trivy: 4 Medium package findings.
- Trivy: 0 secret findings.
- Nine static misconfiguration findings requiring deployment review.

Reported Medium CVEs:
- PyJWT 2.14.0: `CVE-2026-101918`, `CVE-2026-102275`.
- opentelemetry-api 1.44.0: `CVE-2026-114603`, `CVE-2026-126360`.

Candidate runtime tests:
- Startup.
- Bearer authentication.
- Chat JSON.
- SSE.
- Usage.
- Provider error normalization.
- Timeout.
- Stream disconnect.
- Model listing.

Results:
- 9 PASS.
- 2 PARTIAL.

Limitations:
- No live SabiRoute application request.
- No live provider call.
- Candidate conditionally compatible, not fully integrated.
- No Compose image replacement authorization.

### 7.4 DEP-03 — Optional MCP dependency in core dependencies

**Severity:** Medium
**Status:** OPEN

The optional MCP dependency was identified in core dependencies.

Required work:
- Confirm whether MCP is truly optional at runtime and packaging time.
- Move it to an optional extra if appropriate.
- Verify plugin packaging and installation.
- Ensure core installation does not silently bring in unnecessary MCP functionality.
- Re-run dependency and import-boundary tests.

Cross-reference: INV-03 and INV-04, but do not merge the dependency finding with the licence finding.

### 7.5 DEP-04 — SBOM and third-party inventory / NOTICE

**Severity:** Medium
**Status:** PARTIAL

No `NOTICE` file was found in the recorded review.

Required work:
- Inventory third-party components.
- Review licence and attribution requirements.
- Generate SBOMs from exact release artifacts.
- Ensure notices correspond to shipped components.
- Preserve exact package/image evidence.

### 7.6 DEP-05 — LiteLLM package and image residuals

**Severity:** High
**Status:** PARTIAL

The package/container mismatch and historical image vulnerability findings remain a release assurance concern.

Required work:
- Align the dependency version and Compose image.
- Record exact image digest.
- Generate exact SBOM.
- Run fresh scans against the candidate artifact.
- Review all Critical/High findings and deployment misconfigurations.
- Verify runtime compatibility.

### 7.7 DEP-06 — Candidate LiteLLM residual findings

**Severity:** Medium
**Status:** PARTIAL

The 1.115.1 candidate has four reported Medium package findings and nine static misconfiguration findings.

Required work:
- Review each finding.
- Determine applicability.
- Review static deployment findings.
- Verify exact candidate image digest.
- Do not treat candidate testing as production acceptance.

### 7.8 SEC-A13 — Mutable image tags

**Severity:** Medium
**Status:** OPEN

Python, PostgreSQL and Redis image tags were identified as mutable.

Required work:
- Pin exact digests.
- Record architecture.
- Generate SBOM and scans.
- Define update and rollback policy.

---

## 8. CI and secret-management defects

### 8.1 SEC-SECRET-CI / SEC-A5 — Missing CI security scans

**Severity:** High
**Status:** OPEN

CI lacks required security scanning coverage.

Required controls:
- Dependency scanning.
- Container scanning.
- Secret scanning.
- Static security checks.
- SBOM generation.
- Defined blocking thresholds.
- Evidence retention.

### 8.2 SEC-A7 — Workflow permissions and action pinning

**Severity:** Medium
**Status:** OPEN

Privileged workflows and tag-pinned third-party actions require hardening.

Required controls:
- Least-privilege permissions.
- Immutable full commit-SHA pins.
- Untrusted-input review.
- Protected deployment environments.
- Restricted secret exposure.

### 8.3 TRV-3 / SEC-A12 — Credential-shaped local values

**Severity:** High control concern
**Status:** PARTIAL / OWNER ACTION

Historical Trivy scan reported seven secret detections in:
- `.env`
- `the owner's local .env backup`
- pytest cache
- `no-secret-scan.txt`

These are historical pattern matches, not proof that every value is an active credential.

Rules:
- Do not print values.
- Do not rotate credentials without owner approval.
- Determine tracked/distributed exposure.
- Record redacted dispositions.
- Add CI secret scanning.
- Preserve evidence until approved disposal.

No secret values were exposed or rotated during the described investigations.

---

## 9. Authentication, authorization and tenant-isolation defects

### 9.1 U-02 / AUTH-01–04 — Incomplete route-by-route authorization audit

**Severity:** High
**Status:** OPEN / EVIDENCE GAP

A complete route-by-route authentication and authorization audit has not been established in the consolidated evidence.

Required work:
- Inventory all routes and entry points.
- Record authentication requirements.
- Record role and permission requirements.
- Record tenant identity source.
- Record resource ownership checks.
- Record unauthenticated and cross-tenant negative tests.
- Include admin, MCP, tool, memory, outcome, job and shared-inference paths.
- Verify that alternate entry points cannot bypass the canonical controls.

Do not infer complete route security from a passing subset of tenant tests.

**Evidence addition (2027-01-01, additive; status remains OPEN / EVIDENCE GAP)**

Regression evidence was added in `tests/test_u02_auth_route_authorization.py`
for the default mounted route inventory, public-route marking,
no-credential/client-credential rejection on admin state-changing routes,
foreign-key/workspace rejection and tenant wrong-capability checks for key,
budget and wallet routes. Conditional A2A, playground, messages, outcomes and
seat unauthenticated probes were added where state setup was reachable. The
focused suite passed. A new A2A cross-key task-read reproduction confirmed
that a caller holding another key can read a submitted task ID. No finding is
closed and no production fix was applied. U-02 remains OPEN.

**U-02 A2A ownership containment (2027-01-01; additive, independent re-review required)**
The confirmed A2A cross-key task-read gap was contained by binding each new
task to the authenticated API key ID and requiring that owner for reads.
Foreign, unknown and process-local ownerless tasks return the same 404;
submission without a server-derived key identity fails closed. The admin
protocol endpoint remains an admin-only aggregate status surface and exposes
no task payload. Focused U-02/A2A tests, related suites, ruff, mypy and
`git diff --check` passed. U-02 remains OPEN; no closure or production
activation is claimed.

**2027-01-01 owner acceptance — A2A containment (additive; U-02 remains OPEN)**
The independent re-review verdict is **ACCEPTED WITH CONDITIONS**. Verified
evidence: 55 U-02/TBR-15 tests and 27 A2A-related tests passed; Ruff, mypy and
`git diff --check` passed; no cross-key task-data disclosure path was found.
Tasks are bound to authenticated `api_identity.key_id`; foreign, unknown and
ownerless reads return identical 404 responses; admin protocol status is
aggregate-only. The requested PostgreSQL-gated rerun was **not run** because
`SABIROUTE_TEST_PG_URL` was empty and the prior local env file was absent. No
URL was reconstructed and no database was contacted; the earlier 74-passed,
3-skipped run without the URL does not discharge this condition. Accepted
residuals: ownership is per-key, not per-tenant/project; tasks are process-local
and lost on restart; unrelated U-02 route and tenant-capability matrix items
remain partial. U-02 remains OPEN; the A2A gap is fixed and independently
verified, no finding closure is claimed, and production activation remains
unauthorized. PostgreSQL-gated verification remains open.

**U-02 session and invitation state evidence (2027-01-01; additive; still OPEN)**
New API regressions verified session idle and absolute expiry at the exact
deadlines using the injected clock, plus expired, revoked and accepted/already
used invitation behavior. The combined U-02/session/tenant suites passed 168
tests; Ruff passed. Isolated mypy found the pre-existing unused
`type: ignore[attr-defined]` at `tests/test_s1_sessions_and_roles.py:71`; it
passed with only `unused-ignore` disabled. The PG-gated selection produced 74
passed / 3 skipped because `SABIROUTE_TEST_PG_URL` was unset. Organisation
archive enforcement is visible in caller/login code, but this fixture has no
organisation-archive API or store operation, so the archived-state path remains
an explicit fixture gap. No authorization defect was reproduced; U-02 remains
OPEN and no finding closure is claimed.

### U-02 conditional-route authorization evidence — 2027-01-01 (additive; OPEN)

Runtime `create_app()` probes verified the 52-operation default and one-flag
OpenAPI inventories: SCIE 74, MCP 53, admin extensions 82, shared inference
84, tenant 80, billing 90 and legal 54. The supplemental harness-seat,
seat-dashboard, outcomes and playground configurations yielded 53, 73, 55 and
53 OpenAPI operations; schema-hidden aliases/assets are classified separately
in the matrix. The route-by-route conditional matrix, including method,
authentication, scope source and capability/mount gates, is recorded in
`docs/planning/SABIROUTE_U02_CONDITIONAL_ROUTE_AUTH_MATRIX_HANDOFF_2027-01-01.md`.
A new local MCP chat regression verified that a client key cannot invoke a
model outside its allowlist (403; zero provider-stub calls). The combined
focused U-02/tenant/conditional suite passed 705 tests. SCIE-03 test setup was
updated to enable its strictly opt-in router; assertions were not weakened.
No authorization defect was reproduced. PG-gated tests were not attempted
because `SABIROUTE_TEST_PG_URL` was absent; standard mypy reported existing
test/conftest diagnostics. **U-02 remains OPEN; no closure or production
activation is claimed.**

**U-02 SCIE injected-state mount guard — 2027-01-01 (additive; OPEN)**
Defense in depth at `create_app(state=...)` now requires both
`deferred_features.scie=true` and `context_intelligence.enabled=true` before
including SCIE routers. A regression verifies that an unvalidated injected
config with SCIE on/context intelligence off retains the 52-operation
inventory and exposes no SCIE paths, while the valid combination retains 74
operations. The new regression passed (1 test), the U-02 suite passed (40),
all SCIE suites passed (529), and the combined U-02/tenant/conditional
selection passed (706); Ruff passed. The focused mypy check for `main.py` and
the U-02 test passed with the pre-existing unused-ignore diagnostic excluded;
the broader strict targeted run retains existing test-annotation and
unused-ignore diagnostics. Existing config validation is unchanged. U-02
remains OPEN; no finding closure or production activation is claimed.

### 9.2 Tenant ownership remediation

**Status:** Significant remediation performed; scoped verification exists.

Original defect:
- Caller-supplied `project_id` was accepted from admin requests and used as identity scope without server-side ownership validation.

Remediation:
- Tenant project ID derives from verified workspace ID.
- Mismatched, incomplete, archived or unavailable tenant ownership fails closed.
- Cache, memory, outcome, tool and conversation scoping use canonical identity.

Changed files:
- `src/sabiroute/api/admin.py`
- `src/sabiroute/security/auth.py`
- `src/sabiroute/security/keys.py`
- `tests/test_s2_tenant_scoped_keys.py`
- `tests/test_s3_workspace_budgets.py`
- `tests/test_s4a_entitlement_wiring.py`
- `tests/test_s3_golden_evaluation_order.py`
- `docs/routing.md`
- Master defect register and handoff report

Validation:
- Tenant/security/outcome/tool suites: 113/114 pass across recorded executions; some tests overlap.
- Ruff and diff checks passed.
- No DB migration/schema, Git, container or configuration changes.
- No secrets changed.

Residual:
- Legacy keys.
- PostgreSQL tenant store integration beyond tested paths.
- LiteLLM container.
- CI security gates.
- External MCP/tool execution.
- Conversation-specific PostgreSQL HTTP coverage.

### 9.3 WP-TEN-02B — PostgreSQL-backed HTTP tenant isolation

**Status:** TEST-CONFIRMED within described scope.

Environment:
- Disposable PostgreSQL 16.15.
- Synthetic three-organization/workspace/member/key dataset.
- Actual FastAPI routes and TestClient.

Results:
- Login A/B/C: 200.
- Own key issuance: 201.
- Six foreign workspace budget attempts: 404.
- Mismatched project/workspace and foreign key issuance: 422.
- `/v1/models` valid keys: 200.
- Revoked key `/v1/outcomes`: 401.
- Tenant bearer memory admin route: 401.
- Own outcome writes: 201.
- Cross-tenant reads: 200 empty/unknown.
- 96 concurrent `/v1/models` requests: 200.
- No rejected mismatch/foreign key persisted in the tested DB.
- Tested responses did not expose SQL, DSN, secret, stack trace or foreign record.

Limitations:
- TestClient, not separate Uvicorn.
- No managed process restart.
- Redis/cache/restart outside scope.
- Conversation PG HTTP path not tested.
- External MCP/tool execution not tested.
- No production or legacy-key enumeration.

### 9.4 WP-TEN-02C — Redis/cache isolation and process recovery

**Status:** RUNTIME-CONFIRMED within described scope.

Environment:
- Disposable PostgreSQL 16.15.
- Redis 7.4.11.
- Separate Uvicorn process.

Results:
- No Redis/cache tenant isolation defect reproduced.
- Response cache was process-local and tenant/project keyed, not Redis-backed.
- Redis namespaces observed.
- Rate namespace not populated by bearer-only `/v1/models` test.
- Tenant C revoked: 200 before, 401 after.
- Tenant C remained 401 during Redis outage, recovery and process restart.
- Tenant A remained 200.
- Redis outage:
  - `/health/live`: 200.
  - Chat registration: 503 `rate_limit_unavailable`.
  - Tenant A models: 200.
  - Revoked Tenant C models: 401.
- Redis restart restored registration: 201.
- Signal keys persisted.

Limitation:
- Limiter persistence was not established by the test that failed to populate the rate namespace.

### 9.5 WP-TEN-02D — Redis failure, consistency and recovery

**Status:** RUNTIME-CONFIRMED within described scope.

Results:
- Cold Redis outage did not prevent Uvicorn startup.
- Health live/ready remained 200.
- Redis-dependent chat completions returned 503.
- Redis-independent `/v1/models` remained 200.
- Redis recovery restored limiter behaviour; actual completion limiter resumed 429.
- Pool max 100, timeout 5 seconds.
- Direct 100 connections plus 101st `MaxConnectionsError`; not an application-level pool saturation test.
- Actual `/v1/chat/completions` created `sabiroute:rate:v1:<lineage>`.
- 1 RPM/1 burst: first 200, second 429, `Retry-After: 60`.
- Redis container restart with same volume retained exact bucket.
- No container recreation/no-volume durability proof.
- Pre-WP-IDEM-06 idempotency was process-local with 600-second TTL; genuine Uvicorn restart lost replay header.
- Three mock provider 500s caused 30-second cooldown.
- After app restart, Redis observations hydrated but provider cooldown was absent.

### 9.6 SEC-A9 — Shared-inference control surface

**Severity:** Low
**Status:** OWNER ACTION / DESIGN DECISION

The shared-inference GET/PUT control surface requires a decision about platform-wide and tenant-level authority.

Required:
- Define read/write roles.
- Define global versus tenant-scoped settings.
- Audit mutations.
- Reject cross-tenant writes.
- Remove or disable the surface if it is not required.

---

## 10. Provider health, retry and outbound-network defects

### 10.1 SEC-A8 — Provider authentication failures

**Severity:** Medium
**Status:** DESIGN DECISION

401/403 provider failures were retried while excluded from provider-health failure classification.

Required:
- Separate authentication failures from transient failures.
- Prevent uncontrolled retry loops.
- Define cooldown and operator recovery.
- Avoid fallback that bypasses policy.
- Redact provider errors.

### 10.2 U-07 / SEC-1 / SEC-SSRF-CONNECT / SEC-A10 — SSRF and DNS rebinding

**Severity:** High
**Status:** OPEN

Required:
- Inventory every URL-taking path.
- Validate destination at connection time.
- Validate every redirect.
- Reject private, loopback, link-local, reserved and metadata destinations.
- Cover IPv4 and IPv6.
- Test DNS rebinding.
- Review proxy and environment behaviour.

The consolidated evidence does not establish a complete SSRF closure test matrix.

**Remediation implementation note (2027-01-01, additive; status remains OPEN)**

The confirmed SSRF call sites now use a centralized outbound validator and
redirect-disabled urllib transport. Webhook httpx delivery revalidates and pins
the resolved destination at connect time. Focused local regressions passed,
alongside the existing relevant webhook, OIDC, plugin, semantic, S4-D2 queue
and queue HTTP suites. Independent review remains required. Proxy/environment
rerouting, IPv6 mixed-answer handling and internal-address log leakage remain
UNVERIFIED residuals; no finding ID is closed or redefined.

**Independent-review blocker fix note (2027-01-01, additive; status remains OPEN)**

The blanket `allow_private` bypass was removed. Onboarding fetch/probe call
sites now use the default fail-closed policy, focused metadata/link-local/private
target regressions pass, public HTTPS remains accepted, and scoped mypy passes.
Focused, relevant existing, S4-D2 queue and queue HTTP suites were rerun
successfully. Independent re-review is required; U-07 remains OPEN.

**Owner acceptance cross-reference (2027-01-01):** Owner accepts the bounded
SSRF remediation fixes and the independent re-review verdict
`ACCEPTED WITH CONDITIONS` for the confirmed reproductions. U-07 remains OPEN;
the stated residual risks remain out of scope pending separate authorization.
No finding is closed or production readiness implied.

**Residual reproduction cross-reference (2027-01-01):** Local loopback
proxy stubs confirmed that the shared urllib wrapper honors proxy environment
routing on public-looking confirmed paths. Mixed public/private DNS answers
were rejected. Resolved-address log leakage remains UNCONFIRMED, and
unconfirmed HTTPX/urllib inventory sites remain unchanged or not reachable as
documented by the residual reproduction report. U-07 remains OPEN.

**Proxy-environment remediation cross-reference (2027-01-01):** The confirmed
proxy rerouting residual was bounded to the shared validated urllib opener and
pinned HTTPX webhook path. Ambient HTTP(S)/ALL_PROXY and NO_PROXY handling is
disabled for those paths; re-enabling proxy support requires separate owner
authorization and a validated proxy policy/config decision. U-07 remains OPEN
and independent re-review is required.

**Owner acceptance cross-reference — proxy environment (2027-01-01):** Owner
accepts the proxy-environment fix and the independent re-review verdict
`ACCEPTED WITH CONDITIONS` with no required changes. U-07 remains OPEN;
IPv6 mixed answers, resolved-address logging, unconfirmed HTTPX/urllib call
sites and proxy re-enablement policy remain out of scope pending separate
owner authorization. No production readiness or closure is implied.

### 10.3 SEC-A14 — CORS/browser policy

**Severity:** Low
**Status:** OPEN

Required:
- Define allowed origins.
- Define methods and headers.
- Test preflight.
- Test credentialed requests.
- Ensure CORS is not treated as authentication or authorization.

---

## 11. Durable idempotency and queue-replay defect history

This is a major defect family. Preserve the individual findings and their chronology.

### 11.1 WP-IDEM-06 — Durable idempotency implementation

**Status:** IMPLEMENTED; production activation NOT PERFORMED

Implementation included:
- PostgreSQL composite-unique durable reservations.
- Stable blind-index key parsing/HMAC identity.
- Tenant/workspace/lineage identity.
- Owner, lease and fencing generation.
- Durable execution-start marker.
- UNKNOWN and confirmed-failure states.
- 429 in-progress and 409 conflict.
- Ten-minute replay retention.
- Eligible-operation hedge exclusion.
- PostgreSQL activation/readiness gating.
- Migration `0018-wp-idem-batch-a`.

Validation:
- Full suite: 5,514 passed, 11 skipped, 2 warnings.
- PostgreSQL tests: 2 passed.
- Focused idempotency/hedge: 23 passed.
- Migration/schema: 16 passed.
- Changed-scope Ruff and mypy passed.
- Lock and diff checks passed.
- SabiCrew conformance excluded.

Owner actions before activation:
1. Provision blind-index key.
2. Stop/drain old process-local instances.
3. Externally verify no old instance accepts traffic.
4. Apply migration 0018.
5. Run `python -m sabiroute.migrate --activate-idempotency`.
6. Verify readiness.
7. Restore traffic.

**No production activation occurred.**

### 11.2 WP-IDEM-06R — Independent audit findings

Four findings:

#### IDEM-06R-01 — Queue replay bypass

**Severity:** High
**Status:** PARTIAL

Queue replay had paths that could bypass durable idempotency authority.

#### IDEM-06R-02 — Blind-index activation overwrite

**Severity:** High
**Status:** OPEN / exact closure verification required

Activation and blind-index handling required protection against unsafe overwrite.

#### IDEM-06R-03 — Readiness branch always not ready

**Severity:** High
**Status:** OPEN / exact closure verification required

The readiness path had a branch that always reported not ready.

#### IDEM-06R-04 — Status-bearing provider errors misclassified

**Severity:** High
**Status:** FIXED — VERIFY / PARTIAL

A status-bearing provider error was interpreted as confirmed failure without sufficient proof of non-execution.

Replay-specific errors were changed to unknown rather than confirmed non-execution. Later S4R-BV work strengthened ambiguous error handling.

No source implementation or tests were performed during the original WP-IDEM-06R audit; it produced findings and a remediation plan.

### 11.3 WP-IDEM-07A — Queue replay containment

**Status:** PARTIAL

Three guard layers were introduced:
1. Queue admission rejects durable operations.
2. Queue drain rejects durable/unclassified operations.
3. Direct replay rejects records not explicitly ordinary.

Added `execution_scope` column:
- Legacy/unclassified rows are NULL.
- NULL rows fail closed on drain.

Validation:
- 49 focused queue tests.
- Broader 103-test execution.
- Later audit run: 122 tests.
- Full suite: 5,517 passed, 13 skipped, 2 warnings, excluding SabiCrew conformance.

Residual:
- Legacy NULL rows could be marked FAILED by drain and leases cleared, potentially losing legitimate jobs.
- `QueueStore.enqueue()` default ordinary remained at that stage.
- Exact call sites needed audit.

### 11.4 WP-IDEM-07A-S1 — Admin replay containment

**Status:** PARTIAL

Remediation:
- New admin submissions cannot carry provider idempotency metadata into SQLite queue.
- Explicit `admin_unkeyed` scope.
- Direct/scheduled replay rejects admin key metadata.

Residual:
- Historical admin rows persisted as ordinary remain indistinguishable from ordinary completion rows.
- Such rows may still replay outside PostgreSQL authority.

Files changed:
- `api/jobs_admin.py`
- Queue jobs/store/enqueue modules.
- `commands.py`
- Tests.
- Master register.

Validation:
- Focused 151 passed.
- Full 5,539 passed, 13 skipped, 2 warnings.

Recorded repository state at that handoff:
- Branch `main`.
- HEAD `c961d9a3a70d5ab82a1c78ced8ed586f010cda33`.
- Ahead 1, behind 2.
- 59 tracked changes.
- 235 untracked paths.
- 0 staged.

S1 remained partial.

### 11.5 WP-IDEM-07A-S2 — Owner policy decisions

**Status:** OWNER POLICY APPROVED

Approved decisions:
1. Historical ordinary/admin-like rows without trustworthy origin provenance are quarantined indefinitely and not replayed.
2. Ambiguous jobs remain quarantined indefinitely pending review.
3. Replay requires an owner-approved reconciliation record tied to the exact queue ID.
4. Replay evidence must be supported by a confirmed provider outcome or verified pre-send determination.
5. Discard requires explicit owner authorization documented per queue ID.
6. Preserve immutable snapshot and quarantine reason until a signed retention/disposal policy exists.
7. Unknown interrupted outcomes never automatically replay.
8. Remove the low-level ordinary default after every caller explicitly passes scope.
9. Protect evidence storage with encryption, access controls and key custody.
10. PostgreSQL is authoritative for durable-equivalent replay; fail closed without it.

### 11.6 WP-IDEM-07A-S2/S3R — Design and independent review

**Status:** DESIGN COMPLETE; implementation evidence not implied

S2 design and handoff:
- No queue mutation.
- No source/test/schema/migration/dependency/infra/secret changes.

S3R quarantine/reconciliation review:
- No runtime, test, schema, migration, dependency, queue, infrastructure or secret changes.

S3R findings:
- Previous report overstated the actual quarantine mechanism.
- Historical ordinary rows were still replayable.
- Stranded REPLAYING rows could return to PENDING.
- NULL rows remained problematic.
- Drain could fail unknown/NULL rows.
- Purge could delete expired evidence.
- No shared eligibility predicate was established.
- No external immutable evidence store existed.

Recommendations:
- Prevent replay before historical snapshot/quarantine.
- PostgreSQL must be authoritative.
- Recheck at provider boundary.
- Unknown outcomes remain unknown.
- Use protected evidence storage.
- No automatic evidence deletion.

### 11.7 WP-IDEM-07A S4 Batch 0 — Replay prevention

**Status:** PARTIAL

Reported implementation:
- Server-derived admission origin.
- Centralized replay eligibility.
- Provider-boundary rechecks.
- Stranded-REPLAYING protection.
- Resume and purge protection.

Validation:
- Focused 119 passed.
- Broader 157 passed.
- Full 5,545 passed, 13 skipped, 2 warnings.
- Ruff, mypy, lock and diff checks passed.

Limitations:
- No PostgreSQL/Redis/live-provider evidence in that package.
- IDEM-06R-01, IDEM-07AR-01 and IDEM-07AR-02 remained partial.
- S2-F-01 through S2-F-04 remained open.

Reports:
- `SABIROUTE_WP_IDEM_07A_S4_BATCH_0_REPLAY_PREVENTION_REPORT.md`
- `SABIROUTE_WP_IDEM_07A_S4_BATCH_0_FILE_BY_FILE_HANDOFF.md`

### 11.8 S4R Batch 0 independent review

**Verdict:** PARTIAL — REMEDIATION REQUIRED

Five High findings:

| ID | Finding | Consequence |
|---|---|---|
| S4R-01 | QueueStore.enqueue defaulted ordinary; caller could forge origin | Admission provenance not trustworthy |
| S4R-02 | Ordinary replay lacked PostgreSQL authority check | Replay could bypass durable authority |
| S4R-03 | drain_one released SQLite transaction and passed synthetic PENDING copy | Stale-state and race risk |
| S4R-04 | All EngineError, including timeout/transport ambiguity, became False | Unknown provider work could be requeued |
| S4R-05 | Public BatchScheduler.run_pending accepted arbitrary executor | Replay authority bypass |

Additional findings:
- S4R-06: resume race — Medium.
- S4R-07: purge/drain race — Medium.
- S4R-08: missing PG/Redis/process/provider response-loss evidence — High assurance gap.

### 11.9 S4R-A — Trusted admission provenance

**Status:** CONTAINED FOR ADMIN REPLAY / INDEPENDENT RE-REVIEW ACCEPTED WITH CONDITIONS / OWNER FINAL ACCEPTANCE AND PERSISTED ORIGIN TRUST OPEN

Remediation:
- Removed implicit ordinary scope default from low-level `QueueStore.enqueue`.
- Generic enqueue requires explicit scope.
- Generic enqueue rejects ordinary/admin scopes.
- Added dedicated `enqueue_ordinary_completion()`.
- Added dedicated `enqueue_admin_job()`.
- Caller-supplied `admission_origin` no longer accepted.

Residual:
- Persisted `admission_origin` remains mutable plaintext SQLite data.
- Direct DB mutation can change scope and origin together.
- S4R-01 remains open for long-term persisted origin trust.
- 2026-12-30 interim containment denies all admin replay and new admin admission.
- Existing admin rows are preserved as evidence and cannot replay, resume, expire, purge-delete or lifecycle-rewrite.
- 2026-12-30 corrective package added past-TTL admin preservation through `drain_one()`, serial drain and scheduler; concurrent CLI drain preserves existing admin rows.
- Independent re-review returned **ACCEPTED WITH CONDITIONS** for the corrected containment.
- Owner final acceptance remains required.
- PostgreSQL integration and cross-process mutation evidence remain unproved.
- Real-provider response-loss evidence remains outside this package.
- Long-term persisted origin trust and independent admin authority remain open.

Changed files:
- `queue/store.py`
- `queue/enqueue.py`
- `queue/jobs.py`
- `tests/test_fs013_offline_queue.py`
- `tests/test_fs013_queue_http.py`
- `tests/test_p7_jobs_api.py`
- `tests/test_p7_scheduler_wiring.py`
- Master register

Validation:
- Focused 123 passed.
- Broader 161 passed.
- Full 5,549 passed, 13 skipped, 2 warnings.
- Ruff, mypy, lock and diff checks passed.

Reports:
- `SABIROUTE_WP_IDEM_07A_S4R_A_TRUSTED_ADMISSION_PROVENANCE_REPORT.md`
- Corresponding file-by-file handoff.

### 11.10 S4R-B — PostgreSQL replay authority

**Status:** BLOCKED pending runtime evidence

Remediation:
- Migration `0019-wp-idem-07a-s4rb`.
- Exact queue-ID binding in PostgreSQL.
- PostgreSQL replay claims.
- Final invocation fencing.
- Ordinary admission/replay fail closed without PG authority.
- Unknown outcomes remain REPLAYING.

Changed files included:
- `src/sabiroute/idempotency.py`
- `src/sabiroute/security/store.py`
- Queue store/enqueue/jobs/scheduler.
- `commands.py`
- `api/completions.py`
- Tests.
- Master register.

Validation:
- Focused 113 passed.
- Broader 164 passed.
- Full 5,552 passed, 15 skipped, 2 warnings.
- Four PostgreSQL tests skipped because no PG URL was available in that run.

Required next evidence:
- Disposable PostgreSQL.
- Multiprocess concurrency.
- Controlled provider boundary.
- Stale-worker fencing.
- Provider response-loss and unknown outcome handling.

### 11.11 S4R-BV — PostgreSQL and multiprocess verification

**Status:** PARTIAL; significant verification completed

Environment:
- Disposable PostgreSQL 17.10.
- Database `sabiroute_test_s4rbv`.
- Synthetic key.

Work:
- Verified migration 0019.
- Fixed dialect-dependent PostgreSQL insert rowcount bug.
- Removed caller-controlled replay-marker authority.
- Ordinary/admin replay accepts canonical `_replay_entry` identity.
- Arbitrary executor quarantined.
- Fixed ambiguous EngineError timeout/transport/HTTP-5xx rethrow into drain quarantine.

Six PostgreSQL tests passed:
1. Concurrent claim/stale worker.
2. Conflict/timeout/tenant scope.
3. Exact queue binding/claim/stale fencing.
4. Substitution/duplicate binding.
5. Synchronized two-process claim.
6. Migration schema/idempotence.

Concurrency evidence:
- `multiprocessing.Barrier(2)`.
- Independent OS processes.
- Independent PostgreSQL connections.
- Exactly one authorization.

Unknown outcome evidence:
- Timeout remained REPLAYING.
- Attempts remained 1.
- `provider_outcome_unknown`.
- Did not return to PENDING.

Validation:
- Focused 127 passed.
- Broader 165 passed.
- Full with PostgreSQL: 5,559 passed, 11 skipped, 2 warnings.
- Full without PostgreSQL: 5,553 passed, 17 skipped, 2 warnings.
- Ruff, mypy, `uv lock --check` and diff checks passed.

Remaining:
- Separate-process SQLite mutation race through real provider boundary.
- Process restart/recovery.
- Controlled provider response-loss.
- PostgreSQL failure during outcome persistence.
- Immutable external quarantine snapshot/storage.
- Real historical DBs.
- Production infrastructure.

Recorded handoff repository state:
- `main`
- HEAD `c961d9a3a70d5ab82a1c78ced8ed586f010cda33`
- Ahead 1, behind 2.
- 0 staged.
- 62 modified tracked.
- 249 untracked.

No Git mutation occurred.

### 11.12 S4-D1 — Recovery lifecycle

**Verdict:** PARTIAL

Implementation:
- Added read-only `RecoveryDecision` contract.
- Added `queue_recovery_decision()` for exact queue/tenant/key/fingerprint classification.
- Added `recover_execution_authorized()` for expired-lease recovery to RESERVED with new fencing.

State matrix included:
- RESERVED
- EXECUTION_AUTHORIZED
- INVOCATION_MAY_HAVE_STARTED
- PROVIDER_ACCEPTED
- UNKNOWN
- RECONCILIATION_REQUIRED
- COMPLETED
- CONFIRMED_FAILURE
- CANCELLED
- EXPIRED
- IN_PROGRESS

Validation:
- PostgreSQL/recovery suite: 15 passed.
- Broader replay/idempotency: 168 passed.
- Full with PG: 5,571 passed, 11 skipped, 2 warnings.
- Full without PG: 5,556 passed, 26 skipped, 2 warnings.
- Ruff, mypy, lock and diff checks passed.

Residual:
- Controlled provider response-loss and process termination.
- Complete actual terminal transition matrix.
- Owner reconciliation workflow.
- Immutable external evidence storage and key custody.
- No exactly-once provider guarantee.

Important distinction:
- Classifier includes EXPIRED, but synthetic classification does not prove a real PostgreSQL transition to EXPIRED.
- Owner reconciliation was proposed, not implemented.
- PostgreSQL `reconciliation_metadata` JSON is not an immutable evidence store.

Reports:
- `SABIROUTE_WP_IDEM_07A_S4_D1_RECOVERY_LIFECYCLE_REPORT.md`
- `SABIROUTE_WP_IDEM_07A_S4_D1_FILE_BY_FILE_HANDOFF.md`

---

## 12. Documentation and repository defects

### 12.1 DOC-01A–DOC-05

**Severity:** Low–Medium
**Status:** PARTIAL / OPEN

The consolidated documentation inventory included:

- 27 broken README links.
- Missing `CODE_OF_CONDUCT.md`.
- Empty `CHANGELOG.md`.
- Empty `Makefile`.
- Outdated `docs/security.md`.
- Stale `docs/local-validation.md`.
- Inconsistent MCP registration documentation.

Required work:
1. Revalidate every README link.
2. Decide whether missing referenced files should be created or references removed.
3. Populate or remove empty files intentionally.
4. Align security documentation with actual controls.
5. Align local validation instructions with actual tests and prerequisites.
6. Make MCP registration documentation match runtime behaviour.
7. Preserve historical evidence links.

### 12.2 PH-75 — Phase documentation and register drift

**Severity:** Medium
**Status:** OPEN / RECONCILIATION REQUIRED

Recorded issues:
- Incomplete Phase 78–87 register coverage.
- Stale Phase 00–77 sweep.
- Missing referenced Phase 87 evidence.
- Phase documentation drift.

The latest audit recorded a deleted `PHASE_SWEEP_00-77_STATUS.md` in the dirty working tree snapshot. This is a state observation, not an instruction to restore, delete or alter the file.

Required work:
- Reconcile phase registers.
- Identify canonical source documents.
- Verify each phase's evidence.
- Distinguish implementation completion from acceptance.
- Ensure Phase 87 references resolve to actual evidence.
- Do not mark phase acceptance from a planning document alone.

### 12.3 DOC-05 / DEP-04 — Third-party notices

**Severity:** Medium
**Status:** PARTIAL

No `NOTICE` file was found in the recorded review.

Required work:
- Inventory shipped third-party components.
- Confirm attribution requirements.
- Review plugin and package licences.
- Generate or update notices only after review.
- Align release artifacts and documentation.

---

## 13. Packaging and product-boundary defects

### 13.1 BOUNDARY-01–02 — Python wheel includes deferred modules

**Severity:** Medium
**Status:** OPEN

The wheel was found to include the broader `src/sabiroute` tree, including deferred modules and a `sabicrew` entry point.

This creates a release-boundary and packaging concern.

Required work:
- Inspect the built wheel contents.
- Define the supported distribution boundary.
- Exclude deferred or unrelated modules where appropriate.
- Review entry points.
- Add package-content tests.
- Verify that package metadata accurately represents the distribution.

This finding does not authorize inspecting or modifying SabiCrew implementation.

### 13.2 FEAT-01A–F — Docker copies full web tree

**Severity:** Medium
**Status:** OPEN

The Docker build was found to copy the full `web/` tree, including Compass and SabiChat assets.

Required work:
- Identify assets required by the supported SabiRoute image.
- Exclude deferred/unrelated assets where appropriate.
- Verify static serving paths.
- Test the final image contents.
- Document intended product boundaries.

### 13.3 Release-boundary principle

Packaging and image contents must reflect the intended product surface. Source-code presence does not automatically imply that a feature should be shipped or exposed.

---

## 14. Test and validation evidence ledger

The following numbers are historical recorded results. They must not be presented as a current run unless reproduced against the current repository state.

### 14.1 WP-00 reconstruction

- Copilot recovered December 23 historical logs.
- Only the 5,440-pass test result was verified.
- December 28 claims of 5,506 and 5,518 passes were not verified.
- Created `docs/planning/SABIROUTE_WP00_DEC_28_RUN_FILE_BY_FILE_HANDOFF.md`.
- No source, test, dependency, configuration, credential or Git changes during reconstruction.

Five high-priority issues identified:
1. orjson.
2. Project ownership.
3. SSRF.
4. CI security gates.
5. LiteLLM package/container alignment.

### 14.2 WP-02A

- Full suite: 5,507 passed, 11 skipped, 2 warnings.
- SabiCrew/harness conformance excluded.
- Focused: 93 passed.
- Provider/streaming: 124 passed.
- Broad Ruff: 3 findings.
- Mypy: 2 typing diagnostics.

### 14.3 WP-02A-B

- Full suite: 5,507 passed, 11 skipped, 2 warnings.
- Targeted suite: 124 passed.
- Targeted Ruff passed.
- Broad Ruff: 3 findings.
- Mypy: 2 diagnostics.
- `uv lock --check` passed.
- `git diff --check` passed.

### 14.4 WP-02A-C/D/E

- Candidate mock-runtime checks: 9 PASS, 2 PARTIAL.
- No live provider.
- No live SabiRoute app request.

### 14.5 Tenant ownership remediation

- Tenant/security/outcome/tool suites: 113/114 passed across recorded executions, with overlap.
- Ruff passed.
- Diff check passed.

### 14.6 WP-TEN-02B

- PostgreSQL-backed HTTP tests produced the results described in Section 9.3.
- Regression suites: 153 pass across recorded executions, with overlap.
- Separate PG test: 1 pass.

### 14.7 WP-TEN-02D

- 58 focused tests passed.
- 1 skipped.
- 47 Redis/PG opt-in tests passed.
- Targeted Ruff identified F841 at `tests/test_health.py:83`.
- Lock and diff checks passed.

### 14.8 WP-IDEM-06

- Full: 5,514 passed, 11 skipped, 2 warnings.
- PostgreSQL: 2 passed.
- Focused idempotency/hedge: 23 passed.
- Migration/schema: 16 passed.
- Changed-scope Ruff and mypy passed.
- Lock/diff passed.

### 14.9 WP-IDEM-06R

- Audit only.
- No source implementation or tests.
- Four High findings recorded.

### 14.10 WP-IDEM-07A

- Focused queue: 49 passed.
- Broader: 103 passed.
- Later audit run: 122 passed.
- Full: 5,517 passed, 13 skipped, 2 warnings.

### 14.11 WP-IDEM-07A-S1

- Focused: 151 passed.
- Full: 5,539 passed, 13 skipped, 2 warnings.

### 14.12 S4 Batch 0

- Focused: 119 passed.
- Broader: 157 passed.
- Full: 5,545 passed, 13 skipped, 2 warnings.
- Ruff, mypy, lock and diff passed.

### 14.13 S4R-A

- Focused: 123 passed.
- Broader: 161 passed.
- Full: 5,549 passed, 13 skipped, 2 warnings.
- Ruff, mypy, lock and diff passed.

### 14.14 S4R-B

- Focused: 113 passed.
- Broader: 164 passed.
- Full: 5,552 passed, 15 skipped, 2 warnings.
- Four PostgreSQL tests skipped because no PostgreSQL URL was available.

### 14.15 S4R-BV

- Six PostgreSQL tests passed.
- Focused: 127 passed.
- Broader: 165 passed.
- Full with PG: 5,559 passed, 11 skipped, 2 warnings.
- Full without PG: 5,553 passed, 17 skipped, 2 warnings.
- Ruff, mypy, lock and diff passed.

### 14.16 S4-D1

- PostgreSQL/recovery: 15 passed.
- Broader replay/idempotency: 168 passed.
- Full with PG: 5,571 passed, 11 skipped, 2 warnings.
- Full without PG: 5,556 passed, 26 skipped, 2 warnings.
- Ruff, mypy, lock and diff passed.

### 14.17 Validation interpretation

Test counts from different work packages must not be added together. They may overlap and refer to different source states.

A later full-suite count does not automatically close an earlier security finding.

The following are not equivalent:
- A test suite passing.
- A runtime integration test passing.
- A disposable PostgreSQL test passing.
- A multiprocess test passing.
- A real provider response-loss test passing.
- Production activation being completed.

---

## 15. Current unresolved defect and evidence-gap list

This is the consolidated work queue. It is not a new ID namespace.

### 15.1 Critical/high-priority work

1. **S4-D2-04 / S4R-01:** establish independent, tamper-resistant queue admission provenance. Interim admin replay/admission containment is active; long-term provenance remains open.
2. **S4R-04 / IDEM-06R-04 / S4-D2-05:** real provider response-loss evidence was captured on 2026-12-30; PostgreSQL/cross-process/real-provider other integration evidence remains open.
3. **IDEM-06R-02:** verify blind-index activation overwrite protection and exact remediation.
4. **IDEM-06R-03:** verify readiness branch remediation and activation gate.
5. **U-07 / SEC-SSRF-CONNECT:** complete outbound URL, DNS rebinding and redirect investigation.
6. **U-02 / AUTH-01–04:** complete route-by-route authorization coverage.
7. **SEC-SECRET-CI:** implement CI security scanning.
8. **SEC-A7:** harden workflow permissions and immutable action pinning.
9. **INV-01:** establish and control SabiChat registration exposure.
10. **INV-02 / INV-03:** establish default router and MCP exposure policy.
11. **TRV-2 / DEP-01A–D / DEP-05:** reconcile exact LiteLLM dependency and image evidence.
12. **TRV-3:** resolve historical secret-scan matches through owner-approved handling.

### 15.2 Medium-priority work

13. SEC-A8 provider authentication retry/cooldown policy.
14. SEC-A9 shared-inference authorization.
15. SEC-A13 immutable image references.
16. SEC-A14 CORS/browser policy.
17. S4R-06 resume race.
18. S4R-07 purge/drain race.
19. S4R-08 remaining PostgreSQL/Redis/process evidence; real provider response-loss capture is recorded.
20. DEP-03 optional MCP dependency placement.
21. DEP-04 SBOM and NOTICE review.
22. DEP-06 candidate LiteLLM Medium/static findings.
23. BOUNDARY-01–02 wheel contents.
24. FEAT-01A–F Docker web asset contents.

### 15.3 Documentation work

25. DOC-01A–DOC-05 broken links and stale documentation.
26. PH-75 phase register and evidence drift.
27. Missing `CODE_OF_CONDUCT.md`.
28. Empty `CHANGELOG.md`.
29. Empty `Makefile`.
30. Outdated `docs/security.md`.
31. Stale `docs/local-validation.md`.
32. Inconsistent MCP registration documentation.
33. Missing referenced Phase 87 evidence.
34. Third-party notice documentation.

---

## 16. Recommended investigation and remediation order

This is a proposed sequence, not an implementation authorization.

| Order | Work | Reason | Expected exit evidence |
|---:|---|---|---|
| 1 | Queue provenance and replay authority | Protects against unauthorized and duplicate provider execution | Independent provenance, exact PG authority and provider-boundary tests |
| 2 | Provider response-loss and recovery | Establishes safe unknown-outcome handling | Controlled response-loss and process interruption tests |
| 3 | SSRF and outbound connection audit | Protects network trust boundaries | Complete URL inventory, DNS and redirect tests |
| 4 | Route authorization audit | Ensures every exposed route uses canonical identity | Route matrix and negative authorization suite |
| 5 | CI and workflow security | Prevents vulnerable changes and untrusted workflow execution | Security scans and least-privilege workflow evidence |
| 6 | Default application surface | Reduces unnecessary public attack surface | Default route inventory and disabled-feature tests |
| 7 | LiteLLM package/image alignment | Establishes exact deployed artifact security | Digest, SBOM, scan and runtime evidence |
| 8 | Secret-scan disposition | Establishes actual exposure and required owner action | Redacted finding disposition |
| 9 | Provider auth cooldown and shared-inference policy | Resolves policy ambiguity | Owner decisions and tests |
| 10 | Packaging/release boundary | Prevents unintended modules/assets shipping | Wheel and image content tests |
| 11 | Documentation/phase reconciliation | Restores evidence traceability | Verified links and phase evidence mapping |

---

## 17. Mandatory coding-agent and investigation constraints

All future SabiRoute coding-agent prompts and work packages must explicitly carry these restrictions.

### 17.1 Git restrictions

Do not:
- Commit or amend.
- Stage or unstage.
- Push.
- Fetch or pull.
- Create, modify, merge or close pull requests.
- Create, delete, rename, switch or checkout branches or tags.
- Reset, rebase, cherry-pick, stash or clean.
- Modify refs, index, history or publication state.

Use read-only Git inspection only.

Work only inside the existing SabiRoute project root. Preserve all pre-existing tracked, untracked, modified, staged and deleted files.

The owner decides all Git publication and history actions.

### 17.2 SabiCrew boundary

Do not inspect, test, modify, refactor or otherwise interact with SabiCrew implementation.

If an incidental shared-boundary risk is discovered, document it without inspecting or changing SabiCrew.

The test `tests/test_harness_conformance_r2b.py` has previously been excluded as a SabiCrew/harness boundary. Preserve that boundary.

### 17.3 Secrets and credentials

- Never read, print or expose secret values.
- Do not modify `.env`, credential stores or secret material.
- Do not rotate credentials without explicit owner authorization.
- Redact all logs and reports.
- Do not include secret values in test output or evidence.

### 17.4 Protected changes

Do not modify the following without separate explicit authorization:
- `.github/**`
- `uv.lock`
- Dependencies.
- Deployment configuration.
- Migrations.
- Secrets.
- Production resources.
- Cloud/billing/FX/wallet/idempotency activation.
- Durable queue replay activation.

### 17.5 Provider and external-service boundaries

- No live or paid provider calls during ordinary investigation.
- Use controlled mocks and fault injection.
- Do not activate durable idempotency or queue replay.
- Do not use production databases or real queue data without authorization.

### 17.6 OSS v1 direction

The owner rejected the OSS v1 implementation GO.

Continue investigating and fixing defects/security issues. Do not begin OSS v1 implementation until the owner explicitly changes that decision.

---

## 18. Mandatory file-by-file run report

Every future SabiRoute coding-agent run must produce a separate Markdown report and attach it in the final response.

The report must enumerate every file directly:
- Read.
- Inspected.
- Analysed.
- Modified.
- Created.
- Renamed or moved.
- Deleted.
- Generated.
- Used for testing or validation.

For every file, include:
- Exact repository-relative path.
- Action classification.
- Purpose.
- Findings.
- Exact changes, if any.
- Relevant symbols or line ranges.
- Tests and verification tied to that file.
- Result/status.

Also include:
1. Initial repository state.
2. Final repository state.
3. Branch and HEAD.
4. Tracked/untracked/staged/unstaged/deleted state.
5. Distinction between pre-existing modifications and this run's changes.
6. Defect IDs affected.
7. Root cause and remediation.
8. Regression tests.
9. Exact commands.
10. Exit codes and results.
11. Full-suite results.
12. Skips and exclusions.
13. Ruff results.
14. Mypy results.
15. Dependency and secret-scan results.
16. Lock consistency and diff checks.
17. Unresolved risks and questions.

Do not expose secrets.

If attachment is impossible, include the complete report inline and state that no attachment was created. Never claim an attachment exists if it does not.

---

## 19. Defect closure criteria

A defect can be marked FIXED — VERIFIED only when all relevant criteria are met:

1. Root cause is understood.
2. Remediation addresses the root cause.
3. Regression test covers the original failure.
4. Test runs against the relevant implementation.
5. Integration/runtime evidence is present where needed.
6. Tested environment and source revision are recorded.
7. Related entry points have been checked for bypasses.
8. Residual risk is documented.
9. Independent review is complete where required.
10. The evidence is reproducible and attached or referenced.

A defect must remain PARTIAL, BLOCKED or EVIDENCE GAP when:
- The implementation exists but integration evidence is absent.
- A test uses mocks where actual runtime behaviour is material.
- A TestClient result is used to claim multiprocess behaviour.
- A disposable environment is used to claim production behaviour.
- A historical scan is used to claim current image security.
- A candidate image is used to claim deployed image security.
- A code path is tested but another entry point remains unverified.
- The owner decision is not recorded.

---

## 20. Current repository-state caveat

The latest recorded OSS v1 audit snapshot on 2026-12-30 reported:

- Branch: `main`.
- HEAD: `c961d9a3a70d5ab82a1c78ced8ed586f010cda33`.
- 62 modified tracked files.
- One deleted `PHASE_SWEEP_00-77_STATUS.md`.
- 251 untracked paths.
- 0 staged files.
- No tests, scans or builds were run during that audit.

This is a historical snapshot, not a verified current repository state.

The earlier S4R-BV handoff recorded a different dirty-worktree count:
- 62 modified tracked.
- 249 untracked.
- 0 staged.

The WP-IDEM-07A-S1 handoff recorded:
- 59 tracked changes.
- 235 untracked paths.
- 0 staged.

These counts belong to different points in the investigation and must not be combined or treated as current.

---

## 21. Final project position

SabiRoute has made substantial progress, particularly in:
- Server-derived tenant ownership.
- Tenant-scoped authentication.
- PostgreSQL-backed isolation testing.
- Redis outage and recovery testing.
- Durable idempotency implementation.
- PostgreSQL replay authority.
- Multiprocess replay claim fencing.
- Conservative unknown-outcome handling.
- Queue admission and replay controls.

However, substantial work remains.

The project must not claim:
- Complete security closure.
- Provider exactly-once execution.
- Production durable-idempotency activation.
- Safe automatic replay of historical ambiguous queue rows.
- Complete route-by-route authorization coverage.
- Complete SSRF closure.
- Current image security based on historical scans.
- Full CI security assurance.
- OSS v1 implementation readiness.

The current priority is to investigate and remediate the remaining defects and security findings while preserving all existing IDs, owner decisions, evidence and remediation history.

**No OSS v1 implementation GO is implied or granted by this register.**

---

## 22. Owner acceptance note — U-02 / AUTH-01-04 (2027-01-02, additive; remains OPEN)

On 2027-01-02 the owner accepted the U-02 independent re-review verdict
`ACCEPTED WITH CONDITIONS` and confirmed both conditions are closed: (a) the
conditional-route authorization note is in this canonical WP00 register
(§U-02 conditional-route authorization evidence, line 690; §U-02 SCIE
injected-state mount guard, line 709); (b) the SCIE injected-state mount guard
is in `src/sabiroute/main.py` with its regression test.

**U-02 / AUTH-01-04 remains OPEN.** This note records owner acceptance of the
two stated conditions only; it is not a finding closure, not a
production-readiness claim, and not a paid-plan-enforcement claim. PG-gated
verification and the org-archive fixture gap remain outstanding.
