# WP-IDEM-07A-S4R-C — Cross-Process Recovery Verification Report

## 1. Executive verdict

**PARTIAL**

S4R-C established real cross-process SQLite mutation, process termination, provider-invocation and PostgreSQL-outage evidence. It did not establish a complete restart/recovery state matrix or real provider response-loss reconciliation.

Verified:

- A separate process mutating the exact queue payload after PG authorization is rejected before provider invocation.
- A forged ordinary-to-admin scope/provenance mutation cannot bypass PG authority.
- Provider idempotency key substitution is rejected by the PG blind-index binding.
- Provider success requires confirmed durable completion.
- A process exiting after final authorization cannot be reclaimed for a second invocation.
- A process exiting after the provider mock records invocation leaves PG `INVOCATION_MAY_HAVE_STARTED`; restart cannot reclaim.
- An actual PostgreSQL outage during `complete()` raises `OperationalError`; restart leaves the operation `INVOCATION_MAY_HAVE_STARTED`.
- Unknown timeout outcomes remain `REPLAYING`.
- Arbitrary executors cannot spoof canonical replay authority.

Not verified:

- Complete restart matrix across RESERVED/CLAIMED/INVOCATION/UNKNOWN/RECONCILIATION_REQUIRED.
- Real provider response loss or accepted-but-response-lost external evidence.
- Real provider process termination.
- Immutable external evidence snapshot/reconciliation storage.
- Real historical queue database.
- Exactly-once external provider execution.

## 2. Repository and environment baseline

- Branch: `main`
- HEAD: `c961d9a3a70d5ab82a1c78ced8ed586f010cda33`
- Initial upstream: `main...origin/main [ahead 1, behind 2]`
- Initial staged count: 0
- Initial tracked modified count: 62
- Initial untracked count: 251
- Master defect register initial SHA-256: `0a926c7f68f52a616018c17f3c82f2f41d5c8cb59c304ed5799e7624d799cc3a`
- Existing dirty/untracked state preserved.
- No Git mutation occurred.

Disposable PostgreSQL:

- PostgreSQL 17.10 (Homebrew)
- Loopback `127.0.0.1:55432`
- Dedicated UTF-8 database `sabiroute_test_s4rbv`
- Synthetic blind-index key
- Migration 0019 applied through `ensure_schema(..., groups="full")`

## 3. Cross-process SQLite mutation

Test:

`test_disposable_postgres_cross_process_mutation_is_rejected`

Process A:

- Bound exact queue ID to PG authority.
- Enqueued ordinary completion.
- Entered `_replay_entry()` and paused after final PG invocation authorization.

Process B:

- Opened independent SQLite connection.
- Mutated `body` and `body_sha256` to a different payload/fingerprint.

Process A:

- Reread exact SQLite row.
- Compared body hash, authority fields, idempotency key and scope.
- Rejected replay.
- Provider mock invocation counter remained zero.

Observed result:

- Replay false.
- Provider calls zero.
- Mutated row remained in SQLite.
- PG authority remained valid for the original queue ID/fingerprint.

Residual limitation:

- The tested mutation was payload/body hash. Separate scope, state and authority-reference mutations have unit coverage but not a complete independent-process matrix.

## 4. Final provider-boundary enforcement

The canonical replay boundary is `_replay_entry()` in [commands.py](/Users/airm2/My%20ML%20Hub/SabiRoute/src/sabiroute/commands.py:506).

The queue store accepts only canonical `_replay_entry` function identity for ordinary/admin replay. A caller-supplied marker cannot authorize an arbitrary executor.

The final boundary:

1. Rereads exact SQLite row.
2. Verifies body hash.
3. Verifies canonical request fingerprint.
4. Claims exact PG queue authority.
5. Final-fences exact queue, tenant, lineage, key ID, operation class and fingerprint.
6. Rereads exact SQLite row after PG authorization.
7. Compares scope, queue ID, body hash, authority operation/owner/lease/generation/fingerprint and idempotency key.
8. Only then constructs the provider engine and invokes LiteLLM.

The ordinary-to-admin scope/provenance mutation test confirmed provider counter zero.

## 5. Provider idempotency key binding

`claim_queue_authority()` now accepts `client_key` and compares it against the PG stored blind index.

Test:

`test_disposable_postgres_queue_key_substitution_is_rejected`

- Original queue key: `original-idempotency-key`
- Substituted replay key: `substituted-idempotency-key`
- Result: `authority_conflict`

This closes the provider-facing idempotency key substitution path.

## 6. Durable completion and outcome persistence

`_replay_entry()` now requires `authority_store.complete()` to return true before reporting provider success.

The large-response `complete()` branch now checks `rowcount == 1`.

Actual PG outage probe:

1. Bound/claimed/authorized a queue operation.
2. Stopped disposable PostgreSQL.
3. Called `complete()` for the provider outcome.
4. Observed `OperationalError`.
5. Restarted PostgreSQL.
6. `claim_queue_authority()` returned `in_progress`, state `INVOCATION_MAY_HAVE_STARTED`.

Result:

- No automatic replay permission was created.
- The operation remained unresolved.
- Reconciliation is still required.

## 7. Process termination and restart

### After final authorization

Test:

`test_disposable_postgres_process_exit_after_authorization_is_not_reclaimable`

- Independent process claims and final-authorizes exact queue.
- Process exits.
- Parent restart `claim_queue_authority()` returns `in_progress`.

### After provider mock invocation

Test:

`test_disposable_postgres_process_exit_after_provider_acceptance_is_unresolved`

- Independent process enters `_replay_entry()`.
- Provider mock writes invocation marker.
- Process exits immediately.
- Parent restart `claim_queue_authority()` returns `in_progress`.

Result:

- No automatic second invocation permission.
- PG state remains `INVOCATION_MAY_HAVE_STARTED`.
- SQLite queue remains stranded/REPLAYING or unresolved according to the process path.

## 8. Provider outcome ambiguity

Controlled timeout:

- `LiteLLMClientError(timed_out=True)`
- `_replay_entry()` raises `ProviderOutcomeUnknown`.
- `drain_one()` preserves `REPLAYING`.
- `last_error_class` is `provider_outcome_unknown`.
- No PENDING retry.

Generic exceptions are also converted to `ProviderOutcomeUnknown`.

Real provider response-loss, accepted-but-response-lost and external provider reconciliation remain unproved.

## 9. Adversarial matrix

| ID | Scenario | Result | Evidence |
|---|---|---|---|
| C01 | Separate-process payload mutation after authorization | Rejected, zero provider calls | Disposable PG + independent process |
| C02 | Scope/provenance mutation to admin | Rejected | Synthetic provider-counter test |
| C03 | Idempotency key substitution | Rejected | Disposable PG blind-index test |
| C04 | Stale completion fence | Rejected | Disposable PG stale-owner completion test |
| C05 | Process exit after final authorization | No reclaim | Independent process test |
| C06 | Process exit after provider mock invocation | No reclaim | Independent process test |
| C07 | PG outage during outcome persistence | OperationalError; restart in_progress | Actual PG stop/restart probe |
| C08 | Timeout/response-loss | Unknown/quarantined | Controlled timeout test |
| C09 | Complete restart state matrix | Not complete | Evidence gap |
| C10 | Real external provider response loss | Not proven | No real provider |

## 10. Suite reconciliation

Focused replay:

- 129 passed

Broader replay/idempotency:

- 167 passed

Disposable PG:

- 11 passed

Full with disposable PG:

- 5566 passed
- 11 skipped
- 2 warnings

Full without PG:

- 5555 passed
- 22 skipped
- 2 warnings

The full-with-PG and full-without-PG runs were current after the process-recovery tests.

The 22 no-PG skips are:

- 11 Redis/contract skips
- 11 PostgreSQL tests

Warnings:

- `sabiroute.migrate` runpy warning
- Starlette per-request cookie deprecation

## 11. Static validation

- Relevant Ruff: passed.
- Relevant mypy: passed.
- `uv lock --check`: passed.
- `git diff --check`: passed.

## 12. Defect dispositions

- S4-C-01: FIXED — VERIFY
- S4-C-02: FIXED — VERIFY
- S4-C-03: FIXED — VERIFY
- S4-C-04: FIXED — VERIFY
- S4-C-05: FIXED — VERIFY
- S4-C-06: FIXED — VERIFY
- S4-C-07: PARTIAL
- S4-C-08: PARTIAL
- S4-C-09: EVIDENCE GAP
- S4-C-10: FIXED — VERIFY

## 13. Remaining blockers

- Complete restart/recovery matrix.
- Real provider response-loss and process termination.
- PG outcome-persistence failure injection with a real provider acceptance record.
- Immutable external evidence/reconciliation storage.
- Real historical queue database.
- Production activation.

## 14. Final limits

S4-C establishes real cross-process mutation rejection, process-exit no-reclaim and actual PG-outage unresolved behavior. It does not prove exactly-once external execution or production replay safety.
