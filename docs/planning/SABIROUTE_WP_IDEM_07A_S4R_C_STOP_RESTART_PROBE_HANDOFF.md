# S4R-C stop/restart probe re-run — file-by-file handoff (2026-12-31, evidence only)

Authorized scope: re-run the S4R-C PostgreSQL server stop/restart probe cited as prior evidence
for S4R-08 / S4-D2-05. Evidence only — no source/test/config/schema/migration/dependency/workflow/
secret changes, no live provider, no production resources, no other database, no activation.
Supersedes nothing; linked from nothing yet; sits with the other `docs/planning/` handoffs.

## Git state

| | Initial | Final |
|---|---|---|
| Branch | `main` | `main` |
| HEAD | `c961d9a3a70d5ab82a1c78ced8ed586f010cda33` | `c961d9a3a70d5ab82a1c78ced8ed586f010cda33` (unchanged) |
| Worktree | deliberately dirty | same, plus the files below |

No Git mutation of any kind was performed. All pre-existing changes and untracked files preserved.

## Baseline: prior S4R-C evidence

- Source: `docs/planning/SABIROUTE_WP_IDEM_07A_S4R_C_CROSS_PROCESS_RECOVERY_VERIFICATION_REPORT.md`
  §6 / row C07: bound/claimed/authorized a queue operation → stopped the disposable PostgreSQL →
  `complete()` raised `OperationalError` → restarted → `claim_queue_authority()` returned
  `in_progress`, state `INVOCATION_MAY_HAVE_STARTED`; no automatic replay permission; operation
  remained unresolved; reconciliation still required. Version: PostgreSQL 17.10 (Homebrew),
  loopback; topology: a disposable PostgreSQL instance that was actually stopped and restarted.
- Register citations: master security register §5.9 ("not rerun by this focused suite");
  defect register 2026-12-31 entries ("That fault was not repeated").
- The probe was one-off with no automated test — still true after this re-run.

## Method used this run (equivalent, not identical)

The shared Homebrew server may not be stopped or restarted without owner approval, so the probe
used the authorized DB-isolation equivalent:

1. On the first statement of the outcome `complete()` UPDATE (statement-matched
   `before_cursor_execute` hook, gated on fake-provider acceptance):
   a. `ALTER DATABASE sabiroute_test_s4r08 WITH allow_connections = off` from a maintenance
      connection to the `postgres` database — the test DB could no longer serve any connection;
   b. `pg_terminate_backend(<executing backend pid>)` on that same backend — the operation's
      connection could not survive or reconnect.
2. A fresh connection attempt to the test DB during the outage window was **refused**
   (psycopg `OperationalError` at connect time), proving isolation equivalent to the DB being down.
3. "Restart": `ALTER DATABASE sabiroute_test_s4r08 WITH allow_connections = on`. Service returned.

## Observed results (single inline run, exit 0)

| Phase | Observation |
|---|---|
| Before failure | bind `bound`; provider invoked 1×, accepted |
| During failure | fault hook `attempted/isolated/terminated` all true; fresh connection refused; outcome write failed |
| After failure | queue `replaying`, `last_error_class` `provider_outcome_unknown`, attempts 1 |
| After "restart" | authority state `INVOCATION_MAY_HAVE_STARTED` (unchanged); `pg_postmaster_start_time()` identical before/after (`2026-12-26T08:47:29+01:00`) — postmaster never stopped |
| Lease expiry | synthetic row's lease expired only |
| Stale-worker fencing | stale authorization refused (`false`) |
| Second-worker recovery | `reconciliation_required` / action `reconcile`; claim `in_progress`; automatic replay `false` |
| Replay behavior | direct replay `false`; drain again `replaying`; total provider calls **1** (no automatic replay, outcome stayed unknown and reconciliation-required) |
| Cleanup | `allow_connections` restored and independently verified (`datallowconn = true`); synthetic authority row deleted; SQLite queue under a temp dir |

Three authoring iterations failed before the successful run (probe-side only, no product defect):
(a) the hook was registered on the parent store's engine while `drain_one` built its own store —
fixed with the same module substitution the accepted tests use; (b) the maintenance URL was built
by string append, producing an invalid path — fixed with `urlparse`/`urlunparse`; (c) isolation
alone does not terminate active sessions (that run observed `delivered`, method rejected, row
wiped by cleanup); the final method adds the backend termination.

## Environment

- PostgreSQL **17.10** (Homebrew), loopback `127.0.0.1`, database **`sabiroute_test_s4r08`** only.
- Topology: shared Homebrew server (never stopped/restarted/reconfigured) + one synthetic queue
  row + temporary SQLite queue; fake provider only; zero live/paid calls; credentials only via
  `/tmp/s4r08-test-env`, never printed; Redis not involved.

## Files read

- `docs/planning/SABIROUTE_WP_IDEM_07A_S4R_C_CROSS_PROCESS_RECOVERY_VERIFICATION_REPORT.md` (§6, C07).
- `docs/planning/SABIROUTE_OSS_V1_SCOPE_AND_RELEASE_READINESS_AUDIT_2026-12-30.md` (S4R-C rows).
- Both registers (S4R-08 / S4-D2-05 sections and prior S4R-C citations).
- Previously studied code (unchanged, not modified): `src/sabiroute/commands.py`,
  `src/sabiroute/idempotency.py`, `src/sabiroute/queue/store.py`, the two S4R-08 test files.

## Files changed (no code)

1. **`SabiRoute OSS v1 — Evidence-First Release Inventory Audit/SABIROUTE_MASTER_SECURITY_REGISTER.md`** —
   one dated additive entry in §5.9 after the two-process regression entry. Statuses unchanged.
2. **`SabiRoute OSS v1 — Evidence-First Release Inventory Audit/SABIROUTE_WP00_MASTER_DEFECT_REGISTER.md`** —
   one dated additive entry after the two-process regression entry. S4R-08 row unchanged.
3. **`docs/planning/SABIROUTE_WP_IDEM_07A_S4R_C_STOP_RESTART_PROBE_HANDOFF.md`** — this file.

## Commands and exit codes

| Command | Result | Exit |
|---|---|---|
| Probe run 1 (hook on wrong engine) | AssertionError; bound row later wiped by cleanup | 1 |
| Probe run 2 (invalid maintenance URL) | OperationalError at maintenance connect; no fault fired | 1 |
| Probe run 3 (isolation only, active session survived) | observed `delivered` — method rejected, row wiped by cleanup | 0 |
| Probe run 4 (isolate + terminate; final method) | full observations above | 0 |
| Verification query (`datallowconn`) | `True` | 0 |

## Residual risks / gaps

- **Not a true postmaster restart**: `pg_postmaster_start_time()` unchanged. The prior S4R-C C07
  evidence stopped and restarted an actual disposable server; this run proves the same SabiRoute
  outcomes under DB-level isolation, not under postmaster restart. A genuine restart probe would
  need a disposable server instance or owner approval to restart the shared server — not done.
- One-off evidence: no automated test exists or was added (evidence-only scope); the probe is not
  repeatable from the checked-in suite without re-authorizing.
- The isolation window was seconds; behavior under a longer outage, during lease transitions, or
  across the full state matrix (RESERVED/CLAIMED/UNKNOWN/RECONCILIATION_REQUIRED) is unproven.
- External reconciliation/evidence custody, historical compatibility, authenticated Redis, and
  production behavior remain unproven. Not exactly-once evidence.
- S4R-08 and S4-D2-05 remain OPEN; no status change, no activation, no production-readiness claim.

## Next step

None authorized beyond this. A true postmaster stop/restart probe (disposable server or owner
approval to restart the shared one) remains a separate owner authorization.