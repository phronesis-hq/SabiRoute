# S4-D2-04 / S4R-01 — Phase 2 Offline Signer Call-Site Wiring: File-by-File Handoff

Date: 2026-12-31. Written under the verbatim owner instruction: "SabiRoute — S4-D2-04 / S4R-01 Phase 2 Offline Signer Call-Site Wiring … OWNER AUTHORIZATION: Phase 2 limited to an OFFLINE signer/call-site wiring. No external KMS/HSM/cloud/WORM/signed-log calls, no schema/migration/dependency changes, no activation."

Supersedes nothing; builds on `SABIROUTE_WP_IDEM_07A_PHASE1_WIRING_AND_RESTART_PROBE_HANDOFF.md` and the Phase 0 plan/brief; linked from nothing yet; sits with the other `docs/planning/` handoffs.

## 1. Git state

| | Initial | Final |
|---|---|---|
| Branch | main | main |
| HEAD | c961d9a3a70d5ab82a1c78ced8ed586f010cda33 | c961d9a3a70d5ab82a1c78ced8ed586f010cda33 |
| Git mutations | none | none (no commit/stage/push/pull/fetch/checkout/switch/branch/tag/worktree/reset/rebase/stash/clean) |
| Worktree | dirty, pre-existing (346 status lines) | dirty (348 status lines: +2 = the two new files below) |

## 2. Files read

- Both registers (S4-D2-04 / S4R-01 / IDEM-07AR-01 rows; Phase 0 acceptance, Phase 1 entries and the owner acceptance condition).
- `docs/planning/SABIROUTE_WP_IDEM_07A_PHASE1_WIRING_AND_RESTART_PROBE_HANDOFF.md`.
- `docs/planning/SABIROUTE_WP_IDEM_07A_S4_D2_04_LONG_TERM_ADMISSION_PROVENANCE_IMPLEMENTATION_PLAN.md` (Phase 2 section, test matrix, exclusions).
- `src/sabiroute/provenance.py` (full: `AdmissionRecord` l.51-142, `SignedAdmissionRecord` l.145-163, Protocols l.173-209, `InMemorySigner` l.212-266, `InMemoryEvidenceLog` l.269-312, `InMemoryWormStore` l.315-349, `OfflineAdmissionVerifier.verify` l.352-461).
- `src/sabiroute/queue/eligibility.py` (`is_replay_eligible` l.47-85 — unchanged).
- `src/sabiroute/queue/store.py` (`drain_one` l.683+, `drain` l.823+ — unchanged this run; Phase 1 plumbing reused as-is).
- `src/sabiroute/commands.py` (`_queue` l.276+, `_replay_entry` l.507+ — unchanged except the drain-site wiring below).
- `src/sabiroute/queue/enqueue.py` (`maybe_queue` l.67+).
- `tests/test_s4_d2_04_phase1_verifier_wiring.py`, `tests/test_fs013_offline_queue.py` (harness patterns), `tests/test_fs013_queue_http.py`, `tests/test_p7_scheduler_wiring.py` (CLI test patterns).
- `src/sabiroute/config/models.py` (`QueueSettings` l.945-959 — unchanged).

## 3. Files changed

| File | Change |
|---|---|
| `src/sabiroute/queue/provenance_wiring.py` (new, 166 lines) | The Phase 2 offline wiring module. `_CallSiteVerifier` (l.53-72): the object the drain call site supplies as `provenance_verifier`; resolves the signed admission record + WORM reference **per queue row** from the wiring's in-process registry and delegates to the Phase 0 `OfflineAdmissionVerifier`; a row with no binding resolves to `not_found` and blocks — never falls through to a weaker check. `AdmissionProvenanceWiring` (l.75-146): offline HMAC `InMemorySigner` + `InMemoryEvidenceLog` + `InMemoryWormStore` + registry; `admit(entry)` (l.111-132) signs `AdmissionRecord.from_entry(entry)`, appends to the evidence log, writes the immutable WORM snapshot (`record.canonical_json`, hashing to `canonical_record_digest`) and registers the binding; any unavailable component or conflicting append returns `None` (row stays unregistered → blocked at drain). `verify_entry` (l.134-140), `registry_binding` (l.142-146). Module-level `install_offline_provenance_wiring` (l.150-161) / `current_provenance_wiring` (l.164-166): installation is explicit code — **not** configuration and **not** a default. The registry is in-process only; durable signed-record persistence is a Phase 2b owner decision and is not emulated. |
| `src/sabiroute/queue/enqueue.py` (l.185-204) | Admission site. After a successful enqueue in `maybe_queue`, when wiring is installed: `wiring.admit(entry)`; on refusal the bound authority is released and the call returns `(None, "provenance_unavailable")` — fail closed, the caller keeps its original error. With no wiring installed nothing runs (byte-identical to pre-Phase-2). |
| `src/sabiroute/commands.py` (l.289-299, l.396, l.413) | Drain site. `_queue` resolves `current_provenance_wiring()` once and passes `provenance_verifier` (`_CallSiteVerifier` or `None`) to `store.drain_one` (serial-scheduler path, l.396) and `store.drain` (serial path, l.413); the store forwards it to `_replay_entry` (Phase 1 plumbing, unchanged). **Correction (2026-12-31, gap-closure pass):** the original "both serial and concurrent paths" claim was inaccurate — l.396 supplies the verifier only inside the `_scheduled_replay` closure, which the concurrent scheduler never reaches for ordinary rows (the scheduler's own `drain_one` claimed the row first and rejected the non-canonical executor). The scheduler's `drain_one` call (`queue/scheduler.py` `_run_one`) supplied no verifier until the owner-authorized gap-closure pass, which now resolves `current_provenance_wiring()` there too. See `docs/planning/SABIROUTE_WP_IDEM_07A_PHASE2_GAP_CLOSURE_HANDOFF.md`. |
| `tests/test_s4_d2_04_phase2_offline_signer_wiring.py` (new, 422 lines) | 15 focused regressions, SQLite + offline fakes only, no services: configured offline signer accepted (claim passes, retained with 1 attempt); missing record blocks; tampered signature blocks; substituted queue ID blocks; stale record binding blocks; conflicting evidence binding refuses admission (log binding never overwritten); unavailable signer / evidence log / WORM each fail closed; historical row blocked (`blocked`, executor never called, nothing backfilled or inferred); default installs nothing and grants nothing (`_INSTALLED is None` → unchanged drain); admission site binds a `maybe_queue` row (`verified`); admission site refuses with `provenance_unavailable` when the signer is unavailable; CLI drain blocks an unadmitted row (0 attempts) and claims an admitted row (1 attempt, delivery still fails closed without durable authority). |
| Both registers | One additive dated note each (Phase 2 offline signer call-site wiring); no IDs redefined, no findings closed. |

Unchanged: `provenance.py`, `eligibility.py`, `store.py`, `idempotency.py`, config, schema, migrations, dependencies, workflows, secrets. No external service is called, emulated or configured.

## 4. Fail-closed matrix (verified by the new tests)

| Condition | Result |
|---|---|
| Verified signed record + evidence + WORM | claim proceeds (delivery still gated by durable authority) |
| Missing record / no wiring binding for the row | blocked, 0 attempts |
| Tampered signature | blocked, 0 attempts |
| Record bound to a different queue ID | blocked, 0 attempts |
| Stale record content vs. binding | blocked, 0 attempts |
| Conflicting evidence-log binding | admission refused; row never registered |
| Signer / evidence log / WORM unavailable | admission refused (`provenance_unavailable`); no claim |
| Historical row (no record, no backfill) | `blocked` in drain; executor never called; nothing inferred |
| No wiring installed (default) | call sites pass `None`; behaviour identical to pre-Phase-2 |

## 5. Validation commands and results (all exit 0)

| Command | Result |
|---|---|
| `pytest tests/test_s4_d2_04_phase2_offline_signer_wiring.py` | **15 passed** |
| `pytest` new + Phase 1 + Phase 0 + admin containment + response loss + FS-013 offline + FS-013 HTTP + P7 scheduler | **130 passed** |
| PG-gated (env `set -a; . /tmp/s4r08-test-env; set +a`): outage + two-process + WP-IDEM-06 | **19 passed** |
| Skip path: same two outage files with `SABIROUTE_TEST_PG_URL` unset | **2 skipped** |
| `ruff check` (4 touched/created Python files) | passed |
| `ruff format --check` (new module + new test) | already formatted |
| `mypy` (new module + new test) | Success, no issues |
| `git diff --check` | clean |

Topology: local SQLite only for the new tests; the PG-gated suites ran against the disposable loopback database `sabiroute_test_s4r08` (credentials sourced from `/tmp/s4r08-test-env`, never printed; host/db only). No Redis, no provider, no external service touched.

## 6. Residual risks

- The registry is **in-process only**: after a process restart every row resolves to `not_found` and is blocked until durable signed-record persistence exists (Phase 2b). This is fail-closed by design, not a defect — but it means the wiring can never wrongly authorise a row it cannot see.
- The offline signer secret is passed by the installer call, not read from custody; real key custody (HSM/KMS, rotation, recovery) is Phase 2b/Phase 3.
- Admission refusal leaves an unregistered `pending` row behind in the worst case (enqueue succeeded, admit failed); such rows are permanently unclaimable under a supplied verifier — consistent with quarantine, but they accumulate until a retention path exists (OD-1–OD-4).
- `commands.py` drain output does not print a `blocked` count (pre-existing report shape left untouched to avoid changing asserted CLI output); operators must use `queue status`/the report dict.
- No activation: queue replay remains disabled by configuration; the wiring only takes effect where installation code explicitly runs.
- `install_offline_provenance_wiring()` has no production call site and is never invoked at startup — enforcement is dormant unless installed; installation is an activation decision that remains unauthorized/pending owner decision.

## 7. Owner decisions raised (NOT decided here)

1. **Phase 2b — real signer key custody** (HSM/KMS, rotation, recovery): unauthorized, not implemented or emulated.
2. **Phase 2b/3 — durable signed-record + evidence/WORM persistence** (schema/migration authorization): still pending; the in-process registry is the only carrier today.
3. **OD-1–OD-4** from the quarantine proposal remain open (state vocabulary, snapshot carrier, schema, retention/disposal).
4. **Production installation of the wiring** (which call installs it, with which secret source) remains an owner decision; this run ships the mechanism only.

S4-D2-04, S4R-01, IDEM-07AR-01, S4R-08 and S4-D2-05 remain OPEN. No finding is closed; no activation occurred.