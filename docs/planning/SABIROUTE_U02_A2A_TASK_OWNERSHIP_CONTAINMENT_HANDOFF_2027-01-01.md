# U-02 / A2A Cross-Key Task-Read Containment Handoff

Date: 2027-01-01

**Disposition:** The confirmed A2A cross-key task-read gap is contained in code
and covered by local regression tests. U-02 remains **OPEN**; independent
re-review is required. No finding closure or production activation is claimed.

## Scope and implementation

`POST /a2a/tasks` now binds each task to the authenticated, server-derived
`request.state.api_identity.key_id`. The submitted JSON cannot select or
override this owner. If that identity or its key ID is missing, submission
returns 401 before inserting a task.

`GET /a2a/tasks/{task_id}` retrieves only when the caller's authenticated key
ID matches the recorded owner. Foreign, unknown, and ownerless tasks all
return 404 with the same response. The owner check occurs in the bounded,
thread-safe `TaskStore.get` lookup, before the task is moved in the LRU order.

Tasks are process-local. Existing in-memory tasks without an owner—including
objects missing the new field—are unreadable through the HTTP route and return
404; they are not assigned an inferred owner. They are not migrated or
persisted.

There is no admin task-detail route. The existing
`GET /admin/agent-protocols` endpoint is protected by the admin-key dependency
and reports aggregate task-store counts and ACP peer names only. Its intended
policy remains admin-only operational summary, not broader access to task
IDs, results, or errors; regression coverage verifies this.

No database/schema, dependency, configuration, workflow, secret, or external
provider changes were made. All execution tests use local doubles.

## File-by-file changes

| File | Change |
|---|---|
| `src/sabiroute/agent_protocols/a2a.py` | Added `A2ATask.owner_key_id`; fail-closed identity validation at submission; owner-required `TaskStore.get`; owner-scoped GET with uniform 404. |
| `tests/test_u02_auth_route_authorization.py` | Replaced the cross-key vulnerability assertion with same-key success, foreign/unknown/ownerless 404, server-derived owner binding, missing-identity rejection, and aggregate-only admin status tests. |
| `tests/test_tbr15_agent_protocols.py` | Updated direct TaskStore fixtures to include an owner and to pass it to the now owner-required lookup. This file was already dirty before this task; the change is limited to the A2A task-store tests. |
| `SabiRoute OSS v1 — Evidence-First Release Inventory Audit/SABIROUTE_MASTER_SECURITY_REGISTER.md` | Added narrow U-02 evidence; finding remains open. |
| `SabiRoute OSS v1 — Evidence-First Release Inventory Audit/SABIROUTE_WP00_MASTER_DEFECT_REGISTER.md` | Added matching U-02 evidence; finding remains open. |
| This handoff | Added this standalone implementation and verification record. |

The U-02 test and register paths were already untracked before this task; the
TBR-15 test was already modified. Those existing paths were inspected and
preserved rather than replaced wholesale. This handoff report is newly added.

## Files read

- `docs/planning/README.md` and
  `docs/planning/SABIROUTE_U02_TENANT_CAPABILITY_COMPLETION_HANDOFF_2027-01-01.md`
- `src/sabiroute/agent_protocols/a2a.py`,
  `src/sabiroute/security/auth.py`, `src/sabiroute/security/keys.py`,
  `src/sabiroute/api/agent_admin.py`, and the A2A router mount in
  `src/sabiroute/main.py`
- `tests/test_u02_auth_route_authorization.py`,
  `tests/test_tbr15_agent_protocols.py`, `tests/test_sc_t8_10_a2a.py`,
  `tests/test_p8_a2a_hook.py`, and the local test doubles in
  `tests/conftest.py`
- Both canonical registers listed above, `CLAUDE.md`, and
  `OFFICIAL_SABIROUTE_ENGINEERING_TEAM_MOBILIZATION_ORDER.md`

### Relevant symbols and locations

- `A2ATask`, `TaskStore.get`, `submit_task`, and `get_task`:
  `src/sabiroute/agent_protocols/a2a.py` lines 85–95, 117–132, 236–267,
  and 277–292.
- Ownership, privacy-equivalence, missing-identity, and admin-summary
  regressions: `tests/test_u02_auth_route_authorization.py` lines 512–581,
  583–620, and 622–662.
- Owner-aware task-store regressions:
  `tests/test_tbr15_agent_protocols.py` lines 146–179.
- Aggregate-only admin endpoint:
  `src/sabiroute/api/agent_admin.py` lines 18–27.
- Register notes: security register lines 588 onward; WP00 defect register
  lines 651 onward.

## Git state and safety

Initial inspection:

- Branch: `main`
- HEAD: `c961d9a3a70d5ab82a1c78ced8ed586f010cda33`
- Upstream: `origin/main`; status reported `ahead 1, behind 2`
- Worktree: deliberately dirty with many pre-existing tracked modifications
  and untracked paths. No staging or Git mutation was performed.
- Initial read-only command:
  `git status --short --branch && git rev-parse HEAD && git branch --show-current && git rev-parse --abbrev-ref --symbolic-full-name @{upstream} 2>/dev/null || true && git remote -v` (exit 0).

The final state check confirmed the same branch and HEAD, the existing
divergence, and the dirty worktree with only the task-scoped paths additionally
modified/added. No commit, stage, fetch, pull, checkout, branch, reset, stash,
or other Git mutation was performed.

## Commands and results

The pre-change reproduction confirmed the old behavior: the old regression
asserted that a foreign key received 200.

| Command | Exit | Result |
|---|---:|---|
| `./.venv/bin/pytest -q tests/test_u02_auth_route_authorization.py::test_a2a_task_get_cross_key_is_a_confirmed_gap` | 0 | 1 passed; pre-fix reproduction asserted cross-key 200. |
| `./.venv/bin/pytest -q tests/test_u02_auth_route_authorization.py tests/test_tbr15_agent_protocols.py` | 0 | 55 passed. |
| `./.venv/bin/pytest -q tests/test_sc_t8_10_a2a.py tests/test_p8_a2a_hook.py` | 0 | 27 passed. |
| `./.venv/bin/pytest -q tests/test_s4_d2_04_od3_quarantine_persistence.py tests/test_s4_d2_04_phase1_verifier_wiring.py tests/test_s4_d2_04_phase2_gap_closure.py tests/test_s4_d2_04_phase2_offline_signer_wiring.py tests/test_s4_d2_admin_replay_containment.py tests/test_s4_d2_phase0_provenance.py tests/test_s4_d2_provider_response_loss.py tests/test_s4r08_outcome_persistence_outage_regression.py tests/test_s4r08_two_process_recovery_regression.py` | 0 | 74 passed, 3 skipped because `SABIROUTE_TEST_PG_URL` was unset. |
| `./.venv/bin/ruff check src/sabiroute/agent_protocols/a2a.py tests/test_u02_auth_route_authorization.py tests/test_tbr15_agent_protocols.py` | 0 | All checks passed. |
| `./.venv/bin/mypy src/sabiroute/agent_protocols/a2a.py` | 0 | No issues in 1 source file. |
| `./.venv/bin/mypy --follow-imports=skip --disable-error-code=untyped-decorator tests/test_u02_auth_route_authorization.py tests/test_tbr15_agent_protocols.py` | 0 | No issues in 2 test files. |
| `git --no-pager diff --check` | 0 | No whitespace errors. |
| `git --no-pager status --short --branch` | 0 | `## main...origin/main [ahead 1, behind 2]`; pre-existing dirty paths preserved, task-scoped source/docs/tests added or modified. |
| `git rev-parse HEAD && git branch --show-current && git rev-parse --abbrev-ref --symbolic-full-name @{upstream}` | 0 | Same HEAD, `main`, upstream `origin/main`. |

All test suites above are local. The three PG-dependent cases did not run
because the test database URL was not configured; they are reported as skips,
not passes.

## Residuals and status

- U-02 remains OPEN pending independent re-review and the remaining route and
  tenant-capability matrix work.
- Task state remains in-memory and is lost on process restart; this change
  does not add persistence or cross-process reads.
- The S4-D2/S4R-08 PostgreSQL-gated coverage remains unverified in this
  environment because `SABIROUTE_TEST_PG_URL` was unset.
- No production deployment, provider call, or activation was performed.
