# WP-IDEM-07A-S3R - File-by-File Handoff

## 1. Scope and result

WP-IDEM-07A-S3R was an adversarial review and planning refinement of the S3 legacy SQLite queue quarantine plan. It created no runtime, test, schema, migration, dependency, queue, infrastructure or secret changes.

Final verdict: **READY WITH EXPLICIT BLOCKERS** for a later separately authorized S4 implementation.

## 2. Initial and final repository state

- Initial/final branch: `main`.
- Initial/final HEAD: `c961d9a3a70d5ab82a1c78ced8ed586f010cda33`.
- Initial/final upstream state: `main...origin/main [ahead 1, behind 2]`.
- Initial staged count: 0.
- Initial tracked worktree paths: 59.
- Initial untracked paths: 239.
- Initial S3R target paths: absent.
- Final staged count: 0.
- Final tracked worktree paths: 59.
- Final untracked paths: 393 by exact `git ls-files --others --exclude-standard` count; the two S3R reports are included.
- Master defect register initial/final SHA-256: `2bc2c5446c7d453ef55d2d18d2a703b5fb1e83f820b559e5634f10c99192b8d3`; 145 lines; 44543 bytes.
- S3R spec final SHA-256: `628dc2fcba208f605f2a3593c6101bbdff57a162bd7af2c8b71ffd0ece7c6a31`; 503 lines; 35770 bytes.
- No commit, branch/ref, index, push, fetch, pull, merge, rebase, reset, checkout, cherry-pick, stash, clean or history operation occurred.

## 3. Files directly inspected

| Repository-relative path | Action | Purpose/findings | Exact changes/status |
|---|---|---|---|
| `docs/planning/README.md` | Inspected | Planning precedence and approval process | No change |
| `docs/planning/SABIROUTE_WP00_MASTER_DEFECT_REGISTER.md` | Inspected; SHA/size recorded | Relevant IDEM finding rows and evidence status | No change; initial SHA `2bc2c5446c7d453ef55d2d18d2a703b5fb1e83f820b559e5634f10c99192b8d3`, 145 lines, 44543 bytes |
| `docs/planning/SABIROUTE_WP_IDEM_07A_S1_ADMIN_JOB_REPLAY_CONTAINMENT_REPORT.md` | Inspected | S1 containment, replay paths and historical residual bypass | No change |
| `docs/planning/SABIROUTE_WP_IDEM_07A_S2_LEGACY_QUEUE_CLASSIFICATION_AND_QUARANTINE_DESIGN.md` | Inspected | S2 provenance findings and snapshot/quarantine recommendation | No change |
| `docs/planning/SABIROUTE_WP_IDEM_07A_S2_FILE_BY_FILE_HANDOFF.md` | Inspected | S2 repository and evidence limits | No change |
| `docs/planning/SABIROUTE_WP_IDEM_07A_S3_LEGACY_QUEUE_QUARANTINE_IMPLEMENTATION_PLAN.md` | Inspected | S3 architecture, callsites, batches and unresolved risks | No change; source for refinement |
| `docs/planning/SABIROUTE_WP_IDEM_07A_S3_FILE_BY_FILE_HANDOFF.md` | Inspected | S3 file/evidence accounting | No change |
| `docs/planning/SABIROUTE_WP_IDEM_07A_R_QUEUE_ISOLATION_EVIDENCE_RECONCILIATION.md` | Inspected | Prior reconciliation disposition and the “permanently quarantined” contradiction | No change |
| `docs/planning/SABIROUTE_WP_IDEM_07A_QUEUE_REPLAY_ISOLATION_IMPLEMENTATION_REPORT.md` | Inspected | Prior recommended IDEM-06R-01 disposition | No change |
| `docs/planning/SABIROUTE_WP_IDEM_06R_REMEDIATION_PLAN.md` | Inspected | Durable queue replay and rollout gates | No change |
| `docs/planning/SABIROUTE_WP_IDEM_06R_IMPLEMENTATION_EVIDENCE_AUDIT.md` | Inspected | Prior implementation evidence and residual PG/provider claims | No change |
| `src/sabiroute/queue/store.py` | Inspected | Schema, NULL migration, scope constants, enqueue default, purge, drain, drain_one, REPLAYING recovery and replay eligibility | No change |
| `src/sabiroute/queue/enqueue.py` | Inspected | Ordinary completion queue writer | No change |
| `src/sabiroute/queue/jobs.py` | Inspected | Explicit facade scope, admin keyless admission and lifecycle | No change |
| `src/sabiroute/api/jobs_admin.py` | Inspected | `/admin/jobs` admission and replay metadata rejection | No change |
| `src/sabiroute/api/completions.py` | Inspected; targeted search | Durable queue refusal and `/v1/chat/completions` exhaustion path | No change |
| `src/sabiroute/queue/eligibility.py` | Inspected | Queue replay eligibility facts and refusal classes | No change |
| `src/sabiroute/commands.py` | Inspected | Purge, serial/concurrent drain and `_replay_entry()` provider-boundary path | No change |
| `src/sabiroute/queue/scheduler.py` | Inspected | PENDING selection and concurrent executor task creation | No change |
| `src/sabiroute/jobs/store.py` | Inspected | Separate PostgreSQL `sabiroute_batch_jobs` schema and key boundary | No change |
| `src/sabiroute/jobs/worker.py` | Inspected | Separate batch worker calling chat pipeline | No change |
| `src/sabiroute/idempotency.py` | Inspected; targeted search | PostgreSQL claim/store contract and resolution status | No change |
| `src/sabiroute/security/store.py` | Inspected; targeted search | Idempotency schema and activation state | No change |
| `src/sabiroute/migrate.py` | Inspected | Explicit activation command and PostgreSQL-only activation boundary | No change |
| `tests/test_fs013_offline_queue.py` | Inspected; targeted search | NULL/durable/stranded replay and purge coverage | No change; no tests run |
| `tests/test_fs013_queue_http.py` | Inspected; targeted search | Ordinary HTTP queue path and omitted scope setup | No change; no tests run |
| `tests/test_p7_jobs_api.py` | Inspected; targeted search | Admin/direct/scheduled replay coverage | No change; no tests run |
| `tests/test_p7_job_model.py` | Inspected; targeted search | Facade scope/lifecycle/retry coverage | No change; no tests run |
| `tests/test_p7_scheduler.py` | Inspected; targeted search | Scheduler behavior | No change; no tests run |
| `tests/test_p7_scheduler_wiring.py` | Inspected; targeted search | Concurrent CLI drain and admin row setup | No change; no tests run |
| `pyproject.toml` | Inspected | Project interpreter and validation context | No change |

## 4. Files created

| Repository-relative path | Action | Purpose | Final status |
|---|---|---|---|
| `docs/planning/SABIROUTE_WP_IDEM_07A_S3R_QUARANTINE_SECURITY_AND_RECONCILIATION_SPEC.md` | Created | Refined replay/outcome, snapshot, concurrency, callsite and S4 readiness specification | Pending exact Markdown validation |
| `docs/planning/SABIROUTE_WP_IDEM_07A_S3R_FILE_BY_FILE_HANDOFF.md` | Created | Standalone accountability handoff | Pending exact Markdown validation |

## 5. Exact source findings

- `QueueStore._connect()` executes an additive `ALTER TABLE` for `execution_scope` if missing; existing rows receive NULL.
- `QueueStore.enqueue()` defaults `execution_scope="ordinary"`.
- `QueueStore.REPLAYABLE_EXECUTION_SCOPES` includes ordinary and `admin_unkeyed`; durable and unknown/NULL are rejected.
- `drain()` returns stranded ordinary/admin REPLAYING rows to PENDING and can mark unknown/NULL REPLAYING rows FAILED.
- `drain_one()` performs a PENDING-to-REPLAYING UPDATE and a read-then-executor flow.
- `purge()` marks past-TTL PENDING/REPLAYING rows EXPIRED and deletes every EXPIRED row.
- `_replay_entry()` forwards `Idempotency-Key` for ordinary scope and no internal key for admin scope.
- `JobFacade.submit()` requires explicit scope and rejects key-bearing admin metadata.
- `/admin/jobs` rejects key-bearing HTTP/body/`extra_headers` metadata and creates `admin_unkeyed` jobs.
- `BatchScheduler.run_pending()` reads PENDING and submits arbitrary executors to a thread pool.
- The PostgreSQL batch worker is separate: `sabiroute_batch_jobs` plus ordinary chat pipeline calls.
- No application SQLite quarantine table or replay eligibility predicate exists in the inspected source.
- No runtime queue database, provider call or PostgreSQL integration was exercised.

## 6. Contradictions reconciled

| Earlier claim/document | Contradiction or unsupported claim | S3R treatment |
|---|---|---|
| R report: legacy ordinary rows are “permanently quarantined” | Source has no quarantine table or mechanism | Corrected: source shows historical ordinary remains replayable; no closure claim |
| S3: confirmed provider outcome can support replay | Confirmed success may require no replay due to duplicate side effects | Corrected: success is prohibited; only confirmed no-effect/pre-send-never-started is potentially eligible |
| S3: snapshot is protected by redaction | `redact_secrets()` is not encryption or complete sensitive-data removal | Corrected: protected evidence store and access-control prerequisites required |
| S3: separate table prevents replay races | No SQLite locking protocol or provider-boundary recheck is defined | Corrected: `BEGIN IMMEDIATE`, claim recheck and provider final gate required |
| S3: snapshot/quarantine batch can precede replay prevention | Active workers could race inventory | Corrected: replay prevention is new Batch 0 before inventory |
| Earlier implementation report: IDEM-06R-01 remeditated | Historical admin/ordinary bypass and PG/provider evidence remain open | Reconciled: partially closed |

## 7. Exact commands executed

Read-only discovery and repository-state commands:

- `git status --short --branch`
- `git rev-parse HEAD`
- `git rev-parse --abbrev-ref HEAD`
- `git status --porcelain=v1`
- `git diff --cached --name-only`
- `git status --short -- <S3R targets>`
- `sha256sum docs/planning/SABIROUTE_WP00_MASTER_DEFECT_REGISTER.md`
- `wc -l -c docs/planning/SABIROUTE_WP00_MASTER_DEFECT_REGISTER.md`
- targeted `rg` searches over S3/S2/S1/R/06R reports
- targeted `rg` searches over queue, API, job, command, idempotency, migration and test callsites

All Git commands were read-only. No `.env` or credential value was inspected or printed.

Documentation validation commands will be run after creation:

- `git diff --check -- <both target paths>`
- `git diff --no-index --check /dev/null <each target>` if untracked
- `rg -n '[[:blank:]]+$' <both targets>`
- Python heading/table/code-fence, credential-shaped-value and file-structure checks
- final read-only Git status and HEAD checks

No runtime tests or infrastructure operations were run.

## 8. Tests and exclusions

No tests were run because the work package is documentation-only.

Existing tests inspected:

- `tests/test_fs013_offline_queue.py`
- `tests/test_fs013_queue_http.py`
- `tests/test_p7_jobs_api.py`
- `tests/test_p7_job_model.py`
- `tests/test_p7_scheduler.py`
- `tests/test_p7_scheduler_wiring.py`

The test suites were not executed. No provider invocation was performed. No PostgreSQL or Redis integration was exercised. SabiCrew and container/deployment state were not inspected or modified.

## 9. Pre-existing modifications preserved

The initial tracked and untracked state shown in §2 was preserved. The handoff does not claim every pre-existing path unchanged beyond the S3R targets; it records that no content was modified except the two S3R documents. The master defect register was inspected, SHA/size recorded and not modified.

## 10. Residual risks and owner decisions

- historical SQLite data was not available or inspected;
- provider outcome evidence was not available;
- PostgreSQL and cross-process replay authority remains unverified;
- provider exactly-once remains unproved;
- encryption-at-rest capability and key custody are not established;
- retention/disposal policy and owner identities are unspecified;
- real backup/restore and migration behavior remain untested;
- Batch 0 replay prevention must precede snapshot/inventory deployment;
- the separate PostgreSQL batch worker remains outside S3/S4 scope pending its own work package.

S4 implementation requires a separate explicit owner authorization.
