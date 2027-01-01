# SabiRoute — S4-D2-04 / S4R-01 Provenance Activation Readiness Assessment (READ-ONLY)

Date: 2026-12-31. Branch `main`, HEAD `c961d9a3a70d5ab82a1c78ced8ed586f010cda33` (unchanged by this
assessment). Scope: read-only assessment of what would happen if
`install_offline_provenance_wiring()` were installed at startup. No source, test, config, schema,
dependency or secret change was made; no activation occurred; no live or production call was made.
One throwaway probe script was run outside the repository (`/tmp/s4r08-activation-probe/`) against
a temporary SQLite store; its result is cited below as runtime evidence.

Supersedes: nothing — this is a new standalone assessment; it does not replace the Phase 2 handoff
(`SABIROUTE_WP_IDEM_07A_PHASE2_OFFLINE_SIGNER_CALL_SITE_WIRING_HANDOFF.md`), which remains the
record of the Phase 2 build. It is linked from the additive note appended to the security register
under this assessment. The user's verbatim instruction: "SabiRoute — S4-D2-04 / S4R-01 Provenance
Activation Readiness Assessment (READ-ONLY, NO CODE) … Scope: read-only assessment of what happens
if `install_offline_provenance_wiring()` were installed at startup — no changes, no activation."

**Bottom line: activation is NOT ready.** One confirmed enforcement-coverage gap (the concurrent
scheduler path), one confirmed admission-coverage gap (the jobs-facade enqueue path), and the
absence of any durable signed-record store or signer custody make startup installation unsafe today.
All findings S4-D2-04, S4R-01, IDEM-07AR-01, S4R-08, S4-D2-05 remain OPEN.

---

## 1. Call-path trace: what carries a signed record, what is refused

### 1.1 Enqueue (admission) paths

| Path | Site | With wiring installed |
|---|---|---|
| API exhaustion path: `api/completions.py:4791-4795` → `queue/enqueue.py` `maybe_queue` | Admission hook `enqueue.py:185-204` | **Signed record + evidence-log append + WORM snapshot per row.** Any admission failure (signer/evidence/WORM unavailable, conflicting append) → authority released, caller keeps its original error, refusal code `provenance_unavailable` (VERIFIED BY INSPECTION; covered by `test_admission_site_refuses_when_signer_unavailable`). |
| `JobFacade.submit` ordinary branch: `queue/jobs.py:303-311` → `store.enqueue_ordinary_completion` | **None — bypasses `maybe_queue` entirely** | **No signed record is ever created.** Rows enqueued here would classify `not_found` at every verifier-supplied drain and be blocked (fail-closed), but they are never refused with `provenance_unavailable` at enqueue and accumulate as unclaimable `pending` rows. Today this path has no HTTP surface: the only route, `POST /admin/jobs` (`api/jobs_admin.py:169-183`), returns a hard 409 for all admin jobs, and no other production caller of `JobFacade.submit` exists (VERIFIED BY INSPECTION). |
| `store.enqueue_admin_job` | `store.py` `_enqueue` raises `admin_replay_not_supported` for admin scope | Unchanged; admin enqueue remains refused. |
| Direct `store._enqueue` (tests, any embedder) | None | Same as jobs-facade: no signed record; blocked at drain under a verifier. |

### 1.2 Drain / replay paths

| Path | Verifier supplied? | With wiring installed |
|---|---|---|
| CLI serial: `commands.py:408-414` → `store.drain` → `store.drain_one` (`store.py:911-918` passes the verifier through) | Yes (`commands.py:294-299`) | Absent/invalid/tampered/stale/substituted/unavailable records block the claim (`store.py:719-726`, `735-742`); blocked rows never execute (VERIFIED BY INSPECTION + `test_cli_drain_call_site_blocks_unadmitted_row`, `test_historical_row_blocked_not_backfilled`). |
| CLI concurrent: `commands.py:378-400` → `BatchScheduler.run_pending` → `BatchScheduler._run_one` → `scheduler.py:87-91` `store.drain_one(...)` | **No — the scheduler's own `drain_one` call passes no verifier.** The verifier is supplied only inside the `_scheduled_replay` closure (`commands.py:392-397`), which the scheduler never reaches for ordinary rows because the outer `drain_one` claims the row first and then rejects the non-canonical executor. | **Confirmed gap.** With wiring installed, the outer claim is gated only by the static origin/scope pair check (`eligibility.py:56-63` with `provenance_verifier=None`), and execution is stopped solely by the executor-identity guard (`store.py:759-768`, `unauthorized_executor`). Runtime probe (VERIFIED BY RUNTIME, this assessment): an ordinary row through `BatchScheduler.run_pending` ends `state=replaying, attempts=1, last_error=unauthorized_executor`, executor never called. Net effect: no unauthorized execution (fail-closed by a different mechanism), but the row is claimed and its state mutated without provenance verification, and the closure's verifier-supplied inner `drain_one` is dead code on this path. |
| `_replay_entry` (`commands.py:521-693`) | Yes, when reached with one | Double verification: `is_replay_eligible` at `565-572` and an explicit `verifier.verify` at `581-588`, re-checked after authority claim at `686-693`. Any non-`verified` status blocks. |
| Admin replay | N/A | Still disabled at three layers: `POST /admin/jobs` 409 (`jobs_admin.py:169-183`), `_replay_entry` returns False for admin scope (`commands.py:563-564`), `_enqueue` refuses admin scope. Unchanged by wiring. |
| Scheduler pre-filter (`scheduler.py:106`) | No | Uses static `is_origin_provenance_eligible` only; same gap family as above. |

### 1.3 Refusal summary with wiring installed

- Refused with `provenance_unavailable` **at enqueue**: only rows through `maybe_queue` when the signer/evidence/WORM stack is unavailable or the append conflicts.
- Blocked **at drain** (claim refused, `blocked`/no state change): rows with missing/invalid/tampered/stale/substituted signed records on any verifier-supplied path.
- Blocked at drain by the **executor-identity guard, not by provenance**: rows on the concurrent scheduler path (gap above).
- Never refused anywhere: rows enqueued through `JobFacade.submit` or direct `_enqueue` — they simply have no record and are blocked forever (admission gap above).

## 2. What the wiring holds in memory, and restart behavior

`AdmissionProvenanceWiring` (`provenance_wiring.py:75-146`) holds, all in-process:

| Component | Contents | Lost on restart |
|---|---|---|
| `InMemorySigner` | HMAC secret (passed by the installer call), key id | Yes — secret custody does not exist |
| `InMemoryEvidenceLog` | queue_id ↔ record-digest bindings | Yes |
| `InMemoryWormStore` | digest → canonical-JSON snapshots | Yes |
| `_registry` (`dict[queue_id → (SignedAdmissionRecord, worm_ref)]`) | Per-row bindings the drain verifier resolves | Yes |

After a process restart:

1. If the wiring is **not reinstalled** (today's reality — `install_offline_provenance_wiring()` has
   no production call site and is never invoked at startup), `current_provenance_wiring()` returns
   `None`, both call sites pass `None`, and enforcement reverts silently to pre-Phase-2 behaviour
   (static origin/scope pair check). This dormancy is the accepted Phase 2 state.
2. If it **were** reinstalled fresh, every pre-existing row resolves to `not_found` and is blocked —
   evidence: `test_historical_row_blocked_not_backfilled` (report `blocked` contains the row,
   executor never called) and `test_missing_record_blocks_claim` (`attempts == 0`). Fail-closed by
   design (Phase 2 handoff §6), but it means a restart strands 100% of pending work until a durable
   store exists.

## 3. What must exist before activation is safe (NOT applied — separate authorization required)

| # | Prerequisite | Kind |
|---|---|---|
| P1 | Durable signed-admission-record store (schema + migration; carrier for `SignedAdmissionRecord`, digest, queue_id binding) | Schema/migration — separate authorization |
| P2 | Durable evidence-log and WORM-snapshot persistence (append-only, immutable) | Schema/migration + storage — separate authorization |
| P3 | Real signer key custody (HSM/KMS, rotation, revocation, recovery); the offline secret is currently passed by the installer call, not read from custody | Security infrastructure — separate authorization (Phase 2b) |
| P4 | Restart/reinstall strategy: a defined startup owner for `install_offline_provenance_wiring()` (or replacement by the durable-store verifier) so enforcement does not silently revert on restart | Owner decision |
| P5 | Close the two coverage gaps in §1 (scheduler `drain_one` verifier supply; jobs-facade admission hook) | Code change — requires fresh authorization |
| P6 | Retention path for blocked/unclaimable rows (OD-1–OD-4 from the quarantine proposal remain open) | Owner decision |

## 4. Fallthrough / bypass audit (requirement 4)

**Confirmed: no path ignores a supplied verifier.** `is_replay_eligible`
(`eligibility.py:77-84`) requires `status == "verified"` whenever a verifier is supplied; there is no
code path that downgrades a failed verification to the static check. `_replay_entry` re-verifies
twice (`commands.py:581-588`, `686-693`).

**Remaining fallthroughs / bypasses (enumerated, none grants execution authority):**

1. **Scheduler concurrent path** (`scheduler.py:87-91`): `drain_one` called with no verifier → the
   claim is gated by the static pair check alone. Execution is still blocked by the
   executor-identity guard (`unauthorized_executor`, VERIFIED BY RUNTIME). This is a
   verification-coverage gap, not an authority bypass — but it contradicts the Phase 2 handoff's
   claim that the verifier is supplied "on both serial and concurrent paths".
2. **Verifier-absent contract**: any embedder calling `store.drain`/`drain_one` directly with
   `provenance_verifier=None` gets the static check. This is the documented optional-verifier
   contract (accepted condition), not a defect — but it means enforcement exists only where a call
   site supplies the verifier.
3. **Expired-row handling** (`store.py:708-718`, `866-875`) requires no verifier; it performs no
   execution, so no authority is granted.
4. **Jobs-facade enqueue** (§1.1): creates rows that can never be admitted; fail-closed at drain but
   an availability/accumulation hazard, and it mutates nothing toward execution.

No path was found where a wired-in installation leads to a provider call for a row without a valid
signed record.

## 5. Minimum prerequisites for an activation decision, and residual risk without them

Minimum set: **P1 + P2 + P3 + P4 + P5** (durable record/evidence/WORM stores, real key custody, a
defined installation owner, and the two coverage gaps closed), with P6 (retention) resolved before
long-running operation. Until then, activation must not be authorized.

Residual risk if activation happened without them:

- Without P1/P2: every restart blocks all pending work permanently (availability), and the signed
  evidence is volatile — the audit trail disappears exactly when an incident needs it.
- Without P3: the HMAC secret lives in process memory with no rotation, revocation or custody;
  compromise of the process allows signing arbitrary admission records.
- Without P4: enforcement silently reverts to the static pair check after any restart — the worst
  outcome, because operators would believe enforcement is active.
- Without P5: the concurrent drain path and jobs-facade rows sit outside provenance enforcement
  (blocked-by-identity-guard and never-admitted respectively); coverage is incomplete and the
  handoff's coverage claims are inaccurate.

## 6. Files read (this assessment)

| File | Symbols / lines |
|---|---|
| `src/sabiroute/queue/provenance_wiring.py` | Module contract l.1-27; `_CallSiteVerifier` l.53-72; `AdmissionProvenanceWiring` l.75-146; install/current l.150-166 |
| `src/sabiroute/queue/enqueue.py` | `maybe_queue` l.67-214; admission hook l.185-204 |
| `src/sabiroute/queue/eligibility.py` | `is_origin_provenance_eligible` l.36-44; `is_replay_eligible` l.47-85 |
| `src/sabiroute/queue/store.py` | `_enqueue` l.319+; `enqueue_ordinary_completion` l.420-467; `drain_one` l.683-821 (eligibility l.719-726/735-742; executor guard l.753-768; canonical replay l.776-790); `drain` l.823-925 |
| `src/sabiroute/queue/scheduler.py` | `_run_one` l.80-96 (drain_one without verifier l.87-91); `run_pending` l.98-129 (static pre-filter l.106) |
| `src/sabiroute/queue/jobs.py` | `submit` l.181-329 (admin refusal l.208-212; ordinary enqueue l.303-311, no admission hook) |
| `src/sabiroute/commands.py` | Verifier resolution l.289-299; concurrent path l.369-406; serial drain l.407-414; `_replay_entry` l.521-693 (verifications l.565-572, 581-588, 686-693) |
| `src/sabiroute/api/completions.py` | `maybe_queue` call l.4791-4795 |
| `src/sabiroute/api/jobs_admin.py` | `submit_job` 409 l.169-183; `_facade` l.82 |
| `tests/test_s4_d2_04_phase2_offline_signer_wiring.py` | Test inventory (15 tests) used as restart/blocking evidence |
| `tests/test_p7_scheduler_wiring.py`, `tests/test_p7_scheduler.py` | Concurrent-path assertions (`failed: 3`, `sent == []`, executor-identity behaviour) |
| Phase 2 handoff `docs/planning/SABIROUTE_WP_IDEM_07A_PHASE2_OFFLINE_SIGNER_CALL_SITE_WIRING_HANDOFF.md` | §6 residual risks, §7 owner decisions |

Runtime evidence: `/tmp/s4r08-activation-probe/probe_scheduler.py` (outside the repository) —
ordinary row through `BatchScheduler.run_pending` with a non-canonical executor: `attempted=1,
failed=1`, executor never called, row `state=replaying, attempts=1, last_error=unauthorized_executor`.

## 7. Conclusion and register action

A blocking enforcement-coverage gap is **confirmed** (scheduler concurrent path claims rows without
provenance verification; jobs-facade enqueue bypasses admission). Per the brief, one narrow additive
note was appended to the security register recording the confirmed gaps; no finding was closed, no
ID redefined, no register entry rewritten. Activation remains unauthorized and pending owner
decision; the prerequisites in §3/§5 are the owner's to approve.