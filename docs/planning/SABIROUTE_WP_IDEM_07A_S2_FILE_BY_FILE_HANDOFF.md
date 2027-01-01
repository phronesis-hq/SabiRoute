# WP-IDEM-07A-S2 — File-by-File Handoff

## 1. Scope and verdict

WP-IDEM-07A-S2 was a read-only investigation and documentation design task for historical SQLite queue classification and quarantine. The verdict is:

**Historical `ordinary` and `NULL` queue rows are not safely classifiable from the current queue schema.**

No implementation, queue mutation, source change, test change, schema migration, dependency change or deployment change was made.

## 2. Initial and final repository state

- Initial/final branch: `main`.
- Initial/final HEAD: `c961d9a3a70d5ab82a1c78ced8ed586f010cda33`.
- Initial tracking state: `main...origin/main [ahead 1, behind 2]`.
- Initial master register status: untracked.
- Initial master register baseline: SHA-256 `81c2b08594b1c044ea27aab60f8f884225ca57ae8a9ef6c64585acd`; 143 lines; 42208 bytes.
- Initial S2 design placeholder: exactly 0 bytes, SHA-256 `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`.
- Initial S2 handoff placeholder: exactly 0 bytes, SHA-256 `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`.
- Final master register: SHA-256 `2bc2c5446c7d453ef55d2d18d2a703b5fb1e83f820b559e5634f10c99192b8d3`; 145 lines; 44543 bytes.
- Final S2 design report: SHA-256 `b0f79eba528978f22e9d614993f21e87aa7cc69f8c09f7794cdc81db33203730`; 266 lines; 21909 bytes.
- Initial staged, unstaged and untracked state was preserved. Final counts and exact statuses must be captured by the final read-only Git check.
- Final read-only Git status: `main...origin/main [ahead 1, behind 2]`, HEAD `c961d9a3a70d5ab82a1c78ced8ed586f010cda33`, 59 tracked worktree paths, 237 untracked paths, 0 staged paths.
- No staging, commit, push, fetch, pull, branch/ref operation, merge, rebase, reset, stash, clean or history rewrite occurred.

## 3. Register baseline protection

The master register was not replaced or regenerated. Its initial SHA-256 was recorded before editing. The S2 update is limited to:

- The IDEM-06R-01 additional-finding row: add S2 source findings and unresolved historical scope.
- Two new additional-finding rows: IDEM-07AR-01 and IDEM-07AR-02.

No unrelated register text was intentionally changed. The final SHA-256 and an exact scoped diff must be checked after editing.

## 4. File accounting

| Repository-relative path | Classification | Purpose/findings | Exact change or status |
|---|---|---|---|
| `docs/planning/README.md` | Inspected only | Planning precedence and evidence process | No change |
| `docs/planning/SABIROUTE_WP00_MASTER_DEFECT_REGISTER.md` | Modified surgically | Existing IDEM-06R-01 and new historical finding dispositions | Initial SHA recorded; only IDEM-06R-01 and two additional S2 rows changed |
| `docs/planning/SABIROUTE_WP_IDEM_07A_S1_ADMIN_JOB_REPLAY_CONTAINMENT_REPORT.md` | Inspected only | S1 containment and remaining historical ordinary risk | No change |
| `docs/planning/SABIROUTE_WP_IDEM_07A_QUEUE_REPLAY_ISOLATION_IMPLEMENTATION_REPORT.md` | Inspected only | Prior queue scope implementation | No change |
| `docs/planning/SABIROUTE_WP_IDEM_07A_R_QUEUE_ISOLATION_EVIDENCE_RECONCILIATION.md` | Inspected only | Pre-S1 admin bypass and legacy findings | No change |
| `docs/planning/SABIROUTE_WP_IDEM_07A_S2_LEGACY_QUEUE_CLASSIFICATION_AND_QUARANTINE_DESIGN.md` | Populated in place | Required S2 design report | Initially 0 bytes; populated; no rename/recreate |
| `docs/planning/SABIROUTE_WP_IDEM_07A_S2_FILE_BY_FILE_HANDOFF.md` | Populated in place | Required standalone handoff | Initially 0 bytes; populated; no rename/recreate |
| `src/sabiroute/queue/store.py` | Inspected only | Queue schema, state fields, additive ALTER TABLE, drain/purge/recovery implementation | No change |
| `src/sabiroute/queue/enqueue.py` | Inspected only | Ordinary completion helper writes | No change |
| `src/sabiroute/queue/jobs.py` | Inspected only | Explicit job scope and internal admin key | No change |
| `src/sabiroute/api/jobs_admin.py` | Inspected only | Admin HTTP admission and key rejection | No change |
| `src/sabiroute/api/completions.py` | Inspected only | `/v1/chat/completions` exhaustion and durable refusal | No change |
| `src/sabiroute/commands.py` | Inspected only | CLI status/purge/serial/scheduled drain and direct replay | No change |
| `src/sabiroute/queue/scheduler.py` | Inspected only | Concurrent drain scheduling | No change |
| `src/sabiroute/idempotency.py` | Inspected only | PostgreSQL operation/reconciliation schema context | No change |
| `src/sabiroute/security/store.py` | Inspected only | PostgreSQL idempotency and activation schema metadata | No change |
| `src/sabiroute/migrate.py` | Inspected only | Migration entry point and activation flag | No change |
| `tests/test_fs013_offline_queue.py` | Inspected only | NULL/durable/direct/stranded replay synthetic coverage | No change; no tests run |
| `tests/test_fs013_queue_http.py` | Inspected only | Ordinary HTTP queue capacity and admission coverage | No change; no tests run |
| `tests/test_p7_jobs_api.py` | Inspected only | Admin HTTP/direct/scheduled replay coverage | No change; no tests run |
| `tests/test_p7_job_model.py` | Inspected only | Explicit scope and facade admission coverage | No change; no tests run |
| `tests/test_p7_scheduler.py` | Inspected only | Scheduler behavior | No change; no tests run |
| `tests/test_p7_scheduler_wiring.py` | Inspected only | CLI scheduled/concurrent replay guard | No change; no tests run |
| `pyproject.toml` | Inspected only | Repository project context | No change |

## 5. Read-only Git evidence

Executed read-only commands:

- `git status --short -- [three documentation targets]`
- `git rev-parse --abbrev-ref HEAD`
- `git rev-parse HEAD`
- `sha256sum` and `wc -l -c` for the register and S2 placeholders
- `git diff -- [queue source paths]`
- `git show HEAD:[relevant queue paths] | rg ...`
- `git log -S'execution_scope' --oneline -- [queue paths]`

No mutation command was executed. Git-log history found no committed scope introduction result; the scope introduction is visible in current worktree changes relative to HEAD.

## 6. Validation performed

Because this was documentation-only and read-only:

- No application workflow, pytest, synthetic queue database or real queue operation was run.
- No provider call or live PostgreSQL/Redis integration was run.
- No secrets, queue payloads or credentials were inspected or printed.
- SabiCrew was not inspected or touched.
- `git diff --check` will be run after documentation edits.
- New Markdown files will be checked for trailing whitespace and placeholder/Malformed structure.
- The final register unrelated-content check will use SHA-256 and scoped diff, if the file remains untracked and no repository baseline exists.

## 7. Findings summary

The current queue record contains no trusted historical origin field. Historical `ordinary` rows can be legitimate completion work or historical admin/other work, and cannot be safely divided. NULL rows can represent pre-column, legacy or malformed work. `REPLAYING` has no lease owner, lease ID, expiry or generation and is not proof of provider execution or non-execution.

Current drain behavior fails closed but marks unknown/NULL PENDING and REPLAYING rows FAILED and purge can delete expired evidence. It is therefore not a safe quarantine mechanism.

Recommended safe design: immutable snapshot plus an explicit, auditable quarantine gate, no automatic replay, no automatic FAILED conversion, no purge, and owner-authorized reconciliation before recovery.

## 8. Defect dispositions

- `IDEM-07AR-01`: OPEN, historical ordinary/admin origin unprovable.
- `IDEM-07AR-02`: OPEN, legacy NULL compatibility and data-loss risk.
- `IDEM-06R-01`: PARTIALLY CLOSED, new admissions protected but historical ordinary/NULL and provider outcome remain unresolved.

The new stable IDs are S2-F-01 through S2-F-04.

## 9. Documentation drift

The register contains U-09/DB-1 text stating implementation and migration 0018 remain unstarted. This conflicts with the current repository evidence for additive 0018 and implementation, and is stale narrative. It was not reconciled in this task because it is a separate register drift scope.

## 10. Residual risks and unresolved questions

- Real historical queue data was not available or inspected.
- No provider-outcome reconciliation evidence exists.
- No owner decision on discard, retention or replay exists.
- No exact cross-process application/provider invocation count was performed.
- The low-level ordinary default remains until separately approved.
- Legacy NULL handling remains unchanged.
- Production and durable idempotency activation remain out of scope.