# WP-IDEM-07A-S3 — File-by-File Handoff

## 1. Scope and result

WP-IDEM-07A-S3 was a planning-only investigation. It produced an implementation-ready quarantine architecture and batch plan without changing runtime code, tests, queue data, schemas, dependencies or infrastructure.

## 2. Initial and final repository state

- Initial/final branch: `main`.
- Initial/final HEAD: `c961d9a3a70d5ab82a1c78ced8ed586f010cda33`.
- Initial/final tracking state: `main...origin/main [ahead 1, behind 2]`.
- Initial/final staged count: 0.
- Initial S3 output targets: absent.
- Initial tracked worktree paths: 59.
- Initial untracked paths: 237.
- Final tracked worktree paths: 59.
- Final untracked paths: 239 after creating the two S3 reports.
- No Git mutation occurred.

## 3. Files inspected

| Repository-relative path | Action | Purpose/findings | Status |
|---|---|---|---|
| `docs/planning/README.md` | Inspected | Planning precedence and repository process | No change |
| `docs/planning/SABIROUTE_WP_IDEM_07A_S2_LEGACY_QUEUE_CLASSIFICATION_AND_QUARANTINE_DESIGN.md` | Inspected | Baseline S2 findings and quarantine recommendation | No change |
| `docs/planning/SABIROUTE_WP_IDEM_07A_S2_FILE_BY_FILE_HANDOFF.md` | Inspected | S2 repository and evidence limits | No change |
| `docs/planning/SABIROUTE_WP_IDEM_07A_S1_ADMIN_JOB_REPLAY_CONTAINMENT_REPORT.md` | Inspected | S1 new-admin containment and residual historical risk | No change |
| `docs/planning/SABIROUTE_WP_IDEM_07A_R_QUEUE_ISOLATION_EVIDENCE_RECONCILIATION.md` | Inspected | Original R-01 admin/NULL findings | No change |
| `docs/planning/SABIROUTE_WP_IDEM_07A_QUEUE_REPLAY_ISOLATION_IMPLEMENTATION_REPORT.md` | Inspected | Existing scope and replay implementation summary | No change |
| `src/sabiroute/queue/store.py` | Inspected | Schema, enqueue default, states, purge, drain, drain-one, recovery and replay scopes | No change |
| `src/sabiroute/queue/enqueue.py` | Inspected | Ordinary completion exhaustion writer | No change |
| `src/sabiroute/queue/jobs.py` | Inspected | Explicit facade scope, admin scope, lifecycle transitions | No change |
| `src/sabiroute/api/jobs_admin.py` | Inspected | `/admin/jobs` and lifecycle routes | No change |
| `src/sabiroute/api/completions.py` | Inspected | Exhaustion queue caller and durable refusal | No change |
| `src/sabiroute/commands.py` | Inspected | Status/purge/drain/direct replay/CLI scheduler paths | No change |
| `src/sabiroute/queue/scheduler.py` | Inspected | Concurrent pending-job selection | No change |
| `src/sabiroute/jobs/batch.py` | Inspected | Separate in-memory/PostgreSQL batch state machine | No change |
| `src/sabiroute/jobs/store.py` | Inspected | Separate `sabiroute_batch_jobs` PostgreSQL/SQLite job schema | No change |
| `src/sabiroute/jobs/worker.py` | Inspected | Batch worker submits ordinary chat pipeline body | No change |
| `src/sabiroute/main.py` | Inspected | Batch worker lifecycle wiring | No change |
| `src/sabiroute/config/models.py` | Inspected | Batch worker disabled-by-default settings | No change |
| `tests/test_fs013_offline_queue.py` | Inspected | NULL/durable/direct/replay/stranded synthetic coverage | No change; no tests run |
| `tests/test_fs013_queue_http.py` | Inspected | Ordinary HTTP queue path and queue-full behavior | No change; no tests run |
| `tests/test_p7_jobs_api.py` | Inspected | Admin and direct/scheduled replay coverage | No change; no tests run |
| `tests/test_p7_job_model.py` | Inspected | Explicit/required facade scope coverage | No change; no tests run |
| `tests/test_p7_scheduler.py` | Inspected | Scheduler behavior | No change; no tests run |
| `tests/test_p7_scheduler_wiring.py` | Inspected | CLI concurrency and replay wiring | No change; no tests run |
| `pyproject.toml` | Inspected | Validation/tool configuration context | No change |

## 4. Files created

| Repository-relative path | Action | Purpose | Status |
|---|---|---|---|
| `docs/planning/SABIROUTE_WP_IDEM_07A_S3_LEGACY_QUEUE_QUARANTINE_IMPLEMENTATION_PLAN.md` | Created | Detailed implementation plan | Validated |
| `docs/planning/SABIROUTE_WP_IDEM_07A_S3_FILE_BY_FILE_HANDOFF.md` | Created | Standalone file/accountability handoff | Validated |

No master defect register or unrelated documentation was modified.

## 5. Exact source findings

- `QueueStore` SQLite schema has `execution_scope TEXT`, with a runtime additive migration that leaves existing rows NULL.
- States are PENDING, REPLAYING, DELIVERED, FAILED, EXPIRED, PAUSED and CANCELLED.
- `QueueStore.enqueue()` defaults to `ordinary`.
- Production source use in `maybe_queue()` is explicit ordinary; `JobFacade.submit()` now requires explicit scope.
- Admin HTTP work is explicit `admin_unkeyed`; key-bearing submissions are refused.
- `drain()` and `drain_one()` can turn unknown/NULL PENDING or stranded REPLAYING rows into FAILED.
- Purge marks PENDING/REPLAYING past-TTL EXPIRED and deletes EXPIRED rows.
- Direct replay forwards ordinary keys and does not consult PostgreSQL.
- CLI serial/concurrent drains and `BatchScheduler` route through `store.drain()` or `drain_one()`.
- The separate PostgreSQL batch worker uses `sabiroute_batch_jobs` and calls `/v1/chat/completions`; it is not the historical SQLite `queue_entries` system.
- No trusted immutable origin field exists for historical SQLite ordinary rows.

## 6. Commands executed

Read-only discovery commands:

- `git status --short --branch`
- `git rev-parse --abbrev-ref HEAD`
- `git rev-parse HEAD`
- `git status --porcelain=v1`
- `git diff --cached --name-only`
- `git status --short -- <S3 targets>`
- `rg` searches for `.enqueue()`, `QueueStore`, replay, state, purge and scope symbols

Documentation validation commands:

- `git diff --check -- docs/planning/SABIROUTE_WP_IDEM_07A_S3_LEGACY_QUEUE_QUARANTINE_IMPLEMENTATION_PLAN.md docs/planning/SABIROUTE_WP_IDEM_07A_S3_FILE_BY_FILE_HANDOFF.md` — exit 0; no tracked diff/whitespace output because both targets were absent before creation.
- `git diff --no-index --check /dev/null <each S3 report>` — no whitespace errors; expected diff exit 1 was treated as an addition result, not an unexpected error.
- `rg -n '[[:blank:]]+$' <both S3 paths>` — no trailing-whitespace matches.
- Python heading/table structure count — plan: 35 headings, 59 table lines, 0 code fences; handoff: 12 headings, 31 table lines, 0 code fences.
- Python credential-shaped-value scan — exit 0; no credential-shaped values found.
- Final `git status --porcelain=v1` accounting — 59 tracked worktree paths, 239 untracked paths.
- Final `git status --short --branch` — `main...origin/main [ahead 1, behind 2]`.
- Final `git rev-parse --abbrev-ref HEAD` — `main`.
- Final `git rev-parse HEAD` — `c961d9a3a70d5ab82a1c78ced8ed586f010cda33`.
- Final S3 plan SHA-256: `7ef895ad233c3feba253fe03e99e9f92937ec455190c95dab21ba5de39de2ea0`; 538 lines; 26017 bytes.
- Final S3 handoff size after validation edits: 142 lines; 9344 bytes.
- Final staged path count: 0.

No tests were run. No application workflows, synthetic databases, queue operations or provider calls were executed.

## 7. Test and validation status

No runtime tests were run because this task is planning-only and prohibited queue/data mutation. Existing tests were inspected source-level:

- `test_fs013_offline_queue.py`: NULL/durable/direct/stranded replay synthetic coverage.
- `test_fs013_queue_http.py`: ordinary queue HTTP behavior.
- `test_p7_jobs_api.py`: admin/direct/scheduled replay.
- `test_p7_job_model.py`: explicit facade scope.
- `test_p7_scheduler.py`: scheduler behavior.
- `test_p7_scheduler_wiring.py`: concurrent CLI drain.

Validation to run in a later implementation batch is fully specified in the implementation plan.

## 8. Security and operational risks

- Historical ordinary/admin provenance cannot be established.
- `REPLAYING` does not prove provider execution.
- NULL drain and purge can rewrite or remove evidence.
- Raw queue body can contain personal/provider metadata even though current redaction exists.
- Explicit reconciliation and disposal audit must not expose payload/key data.
- PostgreSQL durable authority and provider exactly-once remain unresolved.
- A separate implementation can remove the implicit ordinary default only after every caller is explicit.

## 9. S2/S3 contradictions

No contradiction in the source evidence was found. S2's recommendation for snapshot-plus-quarantine is expanded in S3 into a separate SQLite quarantine metadata/snapshot design and a centralized replay gate.

The S2 handoff's stale statement that final SHA-256/line counts were known is not considered source truth; the S3 handoff records source-level work rather than rewriting S2 documents.

## 10. Residual blockers and owner decisions

- Real historical SQLite data was not available or inspected.
- Owner-approved reconciliation evidence format remains unresolved.
- Owner-approved retention/disposal policy remains unresolved.
- PostgreSQL authority, cross-process provider invocation and exactly-once evidence remain unresolved.
- Implementation authority for queue schema/snapshot/quarantine changes is still required.
- Migration 0018, production activation and durable provider reconciliation remain blocked.

## 11. Stop condition

S3 is complete as planning. No implementation was started.
