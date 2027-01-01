# SabiRoute — S4-D2-04 / S4R-01 Phase 2 Blocking-Gap Closure Handoff

**Date:** 2026-12-31
**Scope:** Owner-authorized fix of the two blocking gaps confirmed in
`docs/planning/SABIROUTE_WP_IDEM_07A_PROVENANCE_ACTIVATION_READINESS_ASSESSMENT.md`:
(1) the scheduler concurrent drain path supplied no provenance verifier; (2) the
jobs-facade ordinary-completion enqueue bypassed the `maybe_queue` admission
hook. **No activation:** `install_offline_provenance_wiring()` still has no
production call site and is never invoked at startup. No schema/migration/
dependency/workflow/secret changes. No Git mutation of any kind.

## 1. Git state

| | Initial | Final |
|---|---|---|
| Branch | `main` | `main` (unchanged) |
| HEAD | `c961d9a3a70d5ab82a1c78ced8ed586f010cda33` | `c961d9a3a70d5ab82a1c78ced8ed586f010cda33` (unchanged) |
| `git status --porcelain` lines | 350 (deliberately dirty) | 352 (+2: the new untracked test file and this handoff document) |
| `git diff --check` | clean | clean (exit 0) |

All pre-existing tracked/untracked changes preserved; no staging, commit,
branch, stash or checkout operations performed.

## 2. Files read (evidence base)

| File | Read for |
|---|---|
| `docs/planning/SABIROUTE_WP_IDEM_07A_PROVENANCE_ACTIVATION_READINESS_ASSESSMENT.md` | Gap definitions (§1 lines 39-43, §6 P5) |
| `docs/planning/SABIROUTE_WP_IDEM_07A_PHASE2_OFFLINE_SIGNER_CALL_SITE_WIRING_HANDOFF.md` | Phase 2 claims to correct |
| `src/sabiroute/queue/scheduler.py` | `_run_one` drain call without verifier |
| `src/sabiroute/queue/jobs.py` | `JobFacade.submit` ordinary branch bypassing admission |
| `src/sabiroute/queue/enqueue.py` | The `maybe_queue` admission hook to mirror (l.185-204) |
| `src/sabiroute/queue/provenance_wiring.py` | `AdmissionProvenanceWiring.admit` / `call_site_verifier` / `current_provenance_wiring` |
| `src/sabiroute/queue/store.py` | `drain_one` verifier kwargs (l.719-742), executor-identity guard (l.759-768) |
| `src/sabiroute/commands.py` | CLI drain-site verifier resolution (l.289-299), `_scheduled_replay` closure (l.386-400) |
| `src/sabiroute/api/jobs_admin.py` | `_REFUSAL_STATUS` mapping (l.39-44), `POST /admin/jobs` 409 (unchanged) |
| `tests/test_s4_d2_04_phase2_offline_signer_wiring.py` | Harness patterns (`_enqueue_row`, `_wiring`, `_FakePostgresAuthority`, tamper/replace idioms) |
| `tests/test_p7_scheduler_wiring.py` | Executor-identity guard test patterns (`_authorized_executor`) |
| Both registers | Append points for the additive notes |

## 3. Files changed

| File | Change |
|---|---|
| `src/sabiroute/queue/scheduler.py` (143 → 155 lines) | Gap 1. New import `from .provenance_wiring import current_provenance_wiring` (l.25). In `_run_one` (now l.81-110), the ordinary/admin_unkeyed `store.drain_one` call (l.94-104) resolves `current_provenance_wiring()` per row and passes `provenance_verifier=_wiring.call_site_verifier` when installed, else `None` — identical to the CLI drain site. With no wiring installed the argument is `None` and behaviour is byte-identical to before. |
| `src/sabiroute/queue/jobs.py` (355 → 388 lines) | Gap 2. One additive `JobRefusal` member `PROVENANCE_UNAVAILABLE = "provenance_unavailable"` (l.103). In `submit`'s ordinary branch, after a successful `enqueue_ordinary_completion` (l.304-312) and before the job is returned (l.331-355): when wiring is installed, `wiring.admit(entry)` runs — the same signing/binding hook as `maybe_queue`. On admission refusal the bound queue authority is released (guarded, fail-silent like the existing `QueueError` release) and `SubmitResult(refusal=JobRefusal.PROVENANCE_UNAVAILABLE, detail="provenance_unavailable")` is returned instead of a job for an unsigned row. With no wiring installed nothing runs. `POST /admin/jobs` remains a hard 409; no new HTTP surface (`jobs_admin.py` untouched; `_REFUSAL_STATUS.get(reason, 503)` covers the new member as 503). |
| `tests/test_s4_d2_04_phase2_gap_closure.py` (new, 250 lines) | 7 focused regressions, SQLite + offline fakes only (see §4). |
| `docs/planning/SABIROUTE_WP_IDEM_07A_PHASE2_OFFLINE_SIGNER_CALL_SITE_WIRING_HANDOFF.md` | Corrected the "both serial and concurrent paths" claim (line 35): appended an inline correction stating the scheduler's own `drain_one` supplied no verifier until this pass. |
| `SabiRoute OSS v1 — Evidence-First Release Inventory Audit/SABIROUTE_MASTER_SECURITY_REGISTER.md` | One additive dated note appended after the readiness-assessment note (now line 973). No IDs redefined, no findings closed. |
| `SabiRoute OSS v1 — Evidence-First Release Inventory Audit/SABIROUTE_WP00_MASTER_DEFECT_REGISTER.md` | One additive dated note appended after the Phase 2 note (now line 256). No IDs redefined, no findings closed. |

Unchanged: `provenance_wiring.py`, `enqueue.py`, `store.py`, `eligibility.py`,
`commands.py`, `provenance.py`, `api/jobs_admin.py`, config, schema,
migrations, dependencies, workflows, secrets. No external service called,
emulated or configured.

## 4. New regressions (`tests/test_s4_d2_04_phase2_gap_closure.py`, 7/7 passed)

| Test | Pins |
|---|---|
| `test_scheduler_blocks_unadmitted_row_when_wiring_installed` | Scheduler path: row with no signed record stays `pending`, 0 attempts, executor never called. |
| `test_scheduler_claims_admitted_row_when_wiring_installed` | Accepted case: admitted row passes the scheduler's provenance gate and is claimed (1 attempt); execution itself stays behind the unchanged executor-identity guard. |
| `test_scheduler_blocks_tampered_record` | Tampered signature on the scheduler path blocks: `pending`, 0 attempts, executor never called. |
| `test_scheduler_without_wiring_is_unchanged` | No wiring installed: scheduler supplies `None`, static pair-check behaviour unchanged (no new default grant, no new refusal). |
| `test_jobs_facade_submit_signs_and_binds` | Facade ordinary submit signs and binds: registry binding exists, `verify_entry(...).status == "verified"`. |
| `test_jobs_facade_submit_refuses_when_signer_unavailable` | Unavailable signer: refusal `PROVENANCE_UNAVAILABLE` / detail `provenance_unavailable`, no job, authority released once, leftover row `not_found` and never bound. |
| `test_jobs_facade_submit_without_wiring_is_unchanged` | No wiring installed: submit accepted exactly as before Phase 2. |

## 5. Validation commands and results

| Command (all exit 0) | Result |
|---|---|
| `pytest tests/test_s4_d2_04_phase2_gap_closure.py` | **7 passed** |
| `pytest` new + Phase 2 (15) + Phase 1 + Phase 0 + admin containment + response loss + FS-013 offline + FS-013 HTTP + P7 scheduler wiring + P7 job model + S4R-08 outage + S4R-08 two-process (offline) | **156 passed, 2 skipped** (skips: `SABIROUTE_TEST_PG_URL` unset — skip path confirmed) |
| PG-gated selection (env `source /tmp/s4r08-test-env`, loopback disposable `sabiroute_test_s4r08`; all 9 files referencing `SABIROUTE_TEST_PG_URL`): S4R-08 outage + two-process + WP-IDEM-06 + FS-003 + R3 + S0 + shared inference + TBR-06 + user quotas | **145 passed** |
| `ruff check src/sabiroute/queue/scheduler.py src/sabiroute/queue/jobs.py tests/test_s4_d2_04_phase2_gap_closure.py` | All checks passed |
| `mypy src/sabiroute/queue/scheduler.py src/sabiroute/queue/jobs.py` | Success, no issues |
| `git diff --check` | clean |

Note: a project-wide `ruff check .` / `mypy .` reports pre-existing errors in
untouched dirty-worktree files (`tests/test_health.py` F841,
`src/sabiroute/outcomes.py` arg-type, `artifacts/stub_server.py`); none are in
files touched by this pass, and the pre-existing state was preserved, not
worsened. Credentials from `/tmp/s4r08-test-env` were never printed; Redis was
not touched.

## 6. Fail-closed matrix after closure (wiring installed)

| Condition | Scheduler concurrent path | Jobs-facade submit |
|---|---|---|
| Verified signed record | claim proceeds (execution still gated by durable authority + executor-identity guard) | job returned; row bound and `verified` |
| Missing / not-admitted record | blocked before claim: `pending`, 0 attempts | n/a — row refused at admission |
| Tampered signature / stale binding / substituted queue ID | blocked, 0 attempts (Phase 2 verifier semantics, now reachable on this path) | n/a |
| Signer / evidence log / WORM unavailable | admission never happened → `not_found` → blocked | refused `provenance_unavailable`; authority released |
| No wiring installed (default) | `provenance_verifier=None`; unchanged pre-Phase-2 behaviour | unchanged: accepted, no signing |

No path falls through to the static origin/scope pair check when a verifier is
present (`eligibility.py` requires `status == "verified"` whenever a verifier
is supplied — unchanged).

## 7. Residual risks

- The wiring registry remains **in-process only**: after a restart every row
  resolves to `not_found` and blocks (fail-closed by design). Durable
  signed-record/evidence/WORM persistence (P1/P2), real signer key custody
  (P3), a startup-installation owner and restart strategy (P4), and a
  retention path for blocked rows (P6, OD-1–OD-4 open) remain separately
  authorized prerequisites before any activation decision.
- The scheduler's executor-identity guard (`unauthorized_executor`) still stops
  execution of scheduler-path rows after a successful claim; that guard is
  unchanged and is not a provenance control.
- On admission refusal at the facade, the enqueued row is left in the store
  unbound (never claimable while the verifier is supplied) — same residual as
  the `maybe_queue` hook; no delete API exists.
- `JobRefusal.PROVENANCE_UNAVAILABLE` maps to HTTP 503 via the existing
  `_REFUSAL_STATUS.get(reason, 503)` default; no admin HTTP surface changed.
- S4-D2-04, S4R-01, IDEM-07AR-01, S4R-08 and S4-D2-05 remain **OPEN**; this
  pass closes coverage gaps only, no findings, and performs no activation.

**Owner acceptance (2026-12-31):** the P5 gap closure recorded here is
accepted (record only; findings unchanged and OPEN). Activation remains gated
pending the remaining separately authorized owner decisions P1–P4/P6: durable
signed-record/evidence/WORM stores, real HSM/KMS signer key custody, a
startup-installation owner and restart strategy, and a retention/disposal path
for blocked rows (OD-1–OD-4 open). `install_offline_provenance_wiring()` still
has no production call site; no activation occurred.