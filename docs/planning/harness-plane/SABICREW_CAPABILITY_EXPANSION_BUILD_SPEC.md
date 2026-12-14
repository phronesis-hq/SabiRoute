# SabiCrew Capability Expansion --- Architecture, Build Specification & Implementation Prompt

**Document type:** Architecture proposal and build instruction\
**Project:** SabiRoute / SabiCrew\
**Owner:** CHEF_P\
**Status:** ACCEPTED (2026-12-14, owner) --- approved and built; §8 register items shipped on main\
**Register policy:** Do not modify `SABICREW_TIER_REGISTER.md` until the
owner explicitly approves the proposed entries.\
**Primary objective:** Expand SabiCrew into a reliable, secure,
evidence-driven, harness-agnostic AI workforce orchestration layer that
works with SabiRoute without duplicating SabiRoute's model-routing
responsibilities.

------------------------------------------------------------------------

## 1. Mission and architectural principles

SabiCrew should coordinate people-like AI work units (seats/agents),
teams, missions, tools, skills and deliverables. It should make work
assignable, observable, recoverable, permissioned and verifiable.

The central separation of responsibilities is:

> **SabiCrew decides who does the work. SabiRoute decides how
> intelligence is provisioned and routed. LiteLLM executes provider
> requests.**

SabiCrew must not grow a competing model router. It may describe task
requirements, request model/harness capability information, submit work
through SabiRoute's supported interfaces, collect usage and outcomes,
and provide evidence-based feedback. Model selection and provider
execution remain owned by SabiRoute/LiteLLM.

### Non-negotiable principles

1.  **Repository-first:** Inspect the actual repository, current
    architecture, existing code, tests, docs, ADRs, configuration and
    tier register before proposing implementation details.
2.  **Reuse before replacement:** Extend existing abstractions and
    dependencies. Do not introduce a new framework, database, queue,
    scheduler, UI system or runtime without proving the need.
3.  **Evidence before status:** A feature is not complete because a
    command, endpoint, schema or screen exists. Completion requires
    tests and observable end-to-end behaviour.
4.  **Least privilege:** Seats, teams, plugins and projects receive only
    the access explicitly granted to them.
5.  **Safe recovery:** Retried work must not silently duplicate external
    side effects.
6.  **Human control:** Sensitive or irreversible actions must be gated
    by owner-configured policy and approval.
7.  **Durable accountability:** Important state transitions and
    decisions must be reconstructable from durable records.
8.  **Explicit uncertainty:** Distinguish implemented, partially
    implemented, specified, proposed, blocked and unverified
    capabilities.
9.  **Incremental delivery:** Build vertical slices with migration,
    tests, docs and operational proof. Avoid speculative platform
    complexity.
10. **Portable contracts:** Keep SabiCrew's core contracts independent
    of any one agent harness, model provider or IDE.

------------------------------------------------------------------------

## 2. Repository reconnaissance instructions --- mandatory first phase

Before editing anything, inspect the SabiRoute project and establish the
actual implementation baseline.

### 2.1 Inspect

At minimum, locate and read:

-   `README.md`, `pyproject.toml`, lockfiles and dependency constraints.
-   `docs/` architecture, planning, harness-plane and SabiCrew
    documentation.
-   `docs/planning/harness-plane/SABICREW_TIER_REGISTER.md`.
-   All SabiCrew source packages, entry points, CLI commands, APIs,
    schemas and configuration.
-   Existing team/seat/plugin/skill/MCP abstractions.
-   Existing persistence, event, messaging, scheduler and worker
    mechanisms.
-   Existing auth, policy, permission, approval, sandbox and filesystem
    controls.
-   Existing SabiRoute model catalog, routing API, LiteLLM integration,
    usage/cost telemetry and fallback interfaces.
-   Existing frontend/dashboard framework and component conventions.
-   Tests, fixtures, CI workflows, Dockerfiles, compose files and
    deployment manifests.
-   ADRs and any build/closure specifications relevant to the harness
    plane.

Use the repository as the source of truth. Do not infer that a feature
exists merely because it appears in a roadmap or register.

### 2.2 Produce a read-only baseline report

Before implementation, produce:

1.  Repository map and relevant file paths.
2.  Current SabiCrew architecture and request/task lifecycle.
3.  Existing implementation status for every proposed capability in this
    document.
4.  Reusable components and interfaces.
5.  Gaps, risks, architectural conflicts and dependency relationships.
6.  Recommended build sequence.
7.  Proposed register entries with IDs, without writing them into the
    register.
8.  Tests and evidence needed to prove each slice.

### 2.3 Safety during reconnaissance

-   Do not modify files during the initial inspection.
-   Do not run destructive commands.
-   Do not delete, rewrite or reset user work.
-   Do not push, publish, deploy, release, rotate credentials or change
    production resources.
-   Do not expose secrets in reports, logs or generated documentation.
-   Do not claim tests were run unless the command was actually executed
    and its result captured.
-   If the repository is unavailable, stop and request the repository
    archive or exact files. Do not pretend to have inspected it.

------------------------------------------------------------------------

## 3. Proposed capability register additions

All IDs below are **proposed identifiers**. Check the current register
for collisions and naming conventions before finalising them.

### SC-T3-04 --- Mission and Task Factory

**Priority:** High\
**Estimated size:** Medium/Large\
**Purpose:** Turn broad user objectives into accountable, verifiable
work rather than unstructured agent messages.

#### Functional specification

A mission must support:

-   Objective and background/context.
-   Explicit scope and out-of-scope boundaries.
-   Acceptance criteria.
-   Priority and optional deadline.
-   Requesting owner and responsible team.
-   One or more assignments, each with an accountable seat.
-   Dependencies and execution ordering.
-   Expected artifacts/deliverables.
-   Required verification method and verifier.
-   Risk classification and required approval policy.
-   Status, timestamps and immutable history.
-   Final completion receipt.

The planner may propose a task breakdown, but it must not silently treat
its own plan as owner-approved when approval is required.

#### Suggested data contract

``` yaml
mission:
  mission_id: "mis_<ulid>"
  project_id: "prj_<id>"
  title: "Investigate and fix concurrency defect"
  objective: "..."
  scope:
    included: []
    excluded: []
  acceptance_criteria:
    - id: "ac_01"
      description: "..."
      verification: "automated_test"
  priority: "normal"          # low | normal | high | urgent
  deadline_at: null           # RFC3339 timestamp or null
  requested_by: "owner:<id>"
  team_id: "team_<id>"
  risk_level: "medium"        # low | medium | high | critical
  approval_policy_id: "pol_<id>"
  status: "draft"
  assignments:
    - assignment_id: "asn_<ulid>"
      title: "Reproduce and isolate defect"
      owner_seat_id: "seat_<id>"
      depends_on: []
      deliverables: []
      verifier_seat_id: "seat_<id>"
      status: "pending"
```

#### Lifecycle

`draft → awaiting_approval → ready → assigned → in_progress → submitted → verifying → completed`

Alternative terminal/exception states: `rejected`, `cancelled`,
`blocked`, `failed`, `needs_owner`, `expired`.

Do not allow arbitrary status changes. Define permitted transitions and
record the actor, reason and timestamp for each transition.

#### Parameters and policies

-   Mission and assignment IDs: ULID or the repository's established
    identifier format.
-   Timestamps: timezone-aware UTC RFC 3339.
-   Deadline: optional; overdue state must be derived consistently.
-   Priority: controlled enum, not free-form strings.
-   Acceptance criteria: at least one criterion for missions intended to
    be completed autonomously.
-   Assignment ownership: one accountable owner at a time; collaborators
    may be additional participants.
-   Dependencies: reject cycles; detect blocked assignments.
-   Maximum plan depth, assignment count and fan-out: configurable
    limits with conservative defaults.
-   Require owner approval for high-risk mission categories according to
    policy.
-   Completion requires evidence for all mandatory acceptance criteria.

#### Recommended implementation stack

-   **Language:** Python, matching the existing SabiRoute backend.
-   **Validation/contracts:** Pydantic models if already used; otherwise
    follow the repository's schema conventions.
-   **Persistence:** Existing relational database and migration
    framework; PostgreSQL is a suitable target if it is already the
    project's persistence layer.
-   **API:** Existing API framework and versioning conventions; do not
    introduce a second web framework.
-   **UI:** Extend the existing SabiCrew dashboard; do not create a
    separate frontend.
-   **Testing:** pytest and existing test utilities;
    property/state-transition tests for lifecycle rules.
-   **Optional UI typing:** TypeScript only if the current frontend uses
    it.

#### Acceptance tests

-   A mission can be created, validated, assigned, submitted and
    completed.
-   Invalid transitions are rejected.
-   Cyclic dependencies are rejected.
-   A mission cannot complete while mandatory criteria lack evidence.
-   Every transition creates an auditable event.
-   Owner approval requirements are enforced.

------------------------------------------------------------------------

### SC-T3-05 --- Agent Recovery and Continuity

**Priority:** High\
**Estimated size:** Large\
**Purpose:** Recover interrupted seat execution without losing task
ownership, context or safety.

#### Functional specification

When a seat process, host or harness session stops unexpectedly,
SabiCrew should:

1.  Detect a missed heartbeat or explicit process failure.
2.  Determine the last durable assignment and execution checkpoint.
3.  Restore only the context required to resume.
4.  Inspect tool-operation records to determine whether prior side
    effects completed.
5.  Resume from a safe checkpoint, restart an idempotent step, or
    request owner intervention.
6.  Preserve the original assignment identity and full recovery history.

Do not assume that a timed-out tool call failed. Its external side
effect may have succeeded even if the response was lost.

#### Suggested state model

`starting → ready → assigned → running → checkpointing → interrupted → recovering → running`

Other states: `waiting_for_approval`, `blocked`, `failed`, `stopped`,
`needs_owner`, `offline`.

#### Suggested recovery record

``` yaml
recovery:
  recovery_id: "rec_<ulid>"
  seat_id: "seat_<id>"
  assignment_id: "asn_<id>"
  execution_id: "exe_<id>"
  last_checkpoint_id: "chk_<id>"
  interruption_reason: "heartbeat_timeout"
  detected_at: "2026-01-01T00:00:00Z"
  recovery_attempt: 1
  previous_operation_status: "unknown"
  next_action: "reconcile_before_retry"
  status: "pending"
```

#### Parameters and policies

-   Heartbeat interval: configurable; initial proposed default 15
    seconds.
-   Suspect threshold: configurable; initial proposed default 45 seconds
    (three missed heartbeats).
-   Recovery backoff: exponential with jitter; bounded maximum and
    attempt count.
-   Checkpoint frequency: at assignment boundaries and before/after
    high-impact operations; optional time-based checkpoints for
    long-running tasks.
-   Recovery attempt limit: configurable; after limit, move to
    `needs_owner`.
-   Persist execution state before acknowledging critical transitions.
-   Use idempotency keys for operations that can be retried.
-   Unknown side-effect state must trigger reconciliation, not blind
    retry.
-   Do not persist raw secrets in checkpoints.
-   Context restoration must respect current project and seat
    permissions.

The numeric values above are starting configuration proposals, not
measured requirements. Validate them against the existing runtime and
workloads.

#### Recommended implementation stack

-   **Language:** Python `asyncio` for async coordination if compatible
    with the existing runtime.
-   **Persistence:** Existing database for durable execution/checkpoint
    records.
-   **Liveness/ephemeral coordination:** Existing Redis if already
    deployed; database-backed heartbeat is an acceptable simpler
    starting point.
-   **Worker execution:** Existing worker/runtime mechanism. Do not add
    Celery, Temporal or another orchestrator unless reconnaissance
    proves the current mechanism insufficient.
-   **Identifiers:** Existing ID standard; idempotency keys generated
    per logical side effect.
-   **Testing:** pytest, fault injection, process-kill/restart tests and
    duplicate-delivery tests.

#### Acceptance tests

-   A worker can be interrupted and its assignment recovered.
-   A completed external operation is not repeated after a lost
    response.
-   An uncertain operation is reconciled or escalated.
-   Recovery attempts are bounded.
-   Context restored after recovery is permission-filtered.
-   Recovery history is durable and auditable.

------------------------------------------------------------------------

### SC-T6-04 --- Human Approval and Intervention Centre

**Priority:** High\
**Estimated size:** Medium/Large\
**Purpose:** Give the owner a single policy-controlled place to review
sensitive agent actions.

#### Actions that may require approval

-   Git push, branch deletion, merge and release.
-   Production deployment or infrastructure changes.
-   Destructive file or database operations.
-   Credential access, export or modification.
-   External network operations or data transfer.
-   Spending above a configured threshold.
-   Plugin installation, permission expansion or trust changes.

The policy engine must decide whether an action is allowed, denied or
requires approval. A UI prompt alone is not a security boundary.

#### Approval request contract

``` yaml
approval:
  approval_id: "apr_<ulid>"
  project_id: "prj_<id>"
  requester_seat_id: "seat_<id>"
  action_type: "git.push"
  resource_summary:
    repository: "owner/repository"
    branch: "feature/example"
  reason: "Publish verified changes"
  risk_level: "high"
  policy_id: "pol_<id>"
  proposed_at: "2026-01-01T00:00:00Z"
  expires_at: "2026-01-01T01:00:00Z"
  status: "pending"
  decision: null
```

#### Required behaviour

-   Show the exact action, target resources, reason, diff/preview where
    possible, requested permissions and estimated cost.
-   Allow approve, reject, request changes and cancel.
-   Record approver identity, decision, timestamp, comments and policy
    version.
-   Approval must be scoped to the exact action and resource.
-   Any material change to the proposed action invalidates the approval
    and requires a new review.
-   Expired approvals fail closed.
-   The executor must re-check policy immediately before performing the
    action.
-   No agent may approve its own privileged action unless a specifically
    documented policy allows it.
-   Emergency stop must be available to the owner.

#### Parameters and policies

-   Approval expiry: configurable; proposed default 30 minutes for
    high-risk actions.
-   Approval scope: single action by default; never silently make it
    reusable.
-   Decision enum: `approved`, `rejected`, `changes_requested`,
    `cancelled`, `expired`.
-   Risk enum: `low`, `medium`, `high`, `critical`.
-   Policy outcomes: `allow`, `deny`, `require_approval`.
-   Fail closed when policy service or approval state is unavailable for
    protected actions.
-   Store a cryptographic hash of the reviewed action payload so the
    executor can detect changes.

#### Recommended implementation stack

-   **Backend:** Python, existing policy/API layers.
-   **Contracts:** Pydantic or current validation layer.
-   **Persistence:** Existing relational database.
-   **Eventing:** Durable audit/event records; transactional outbox if
    asynchronous notifications are needed.
-   **Frontend:** Existing dashboard framework; live updates using the
    existing transport (polling/SSE/WebSocket) rather than adding a new
    one without need.
-   **Security:** Existing authentication/authorization framework;
    signed or hashed approval payloads using established cryptographic
    libraries.
-   **Testing:** Policy matrix tests, expiry tests, tampering tests and
    executor-side reauthorization tests.

#### Acceptance tests

-   Protected action cannot execute without a valid approval.
-   Approval for one resource cannot authorize a different resource.
-   Modified action payload invalidates approval.
-   Expired or unavailable approval state fails closed.
-   Every decision and execution result is auditable.

------------------------------------------------------------------------

### SC-T6-05 --- Project Isolation and Workspace Management

**Priority:** High\
**Estimated size:** Large\
**Purpose:** Prevent unintended access between projects, teams, seats
and execution environments.

#### Functional specification

-   Project-scoped workspaces and configuration.
-   Isolated Git worktrees or equivalent working directories where
    appropriate.
-   Per-seat and per-team filesystem permissions.
-   Per-project tool allowlists and deny rules.
-   Credential references scoped to project and purpose.
-   Network egress policy.
-   Explicit, time-bounded cross-project grants.
-   Cleanup and retention policy for temporary workspaces.
-   Audit records for access grants and denied access attempts.

#### Suggested access dimensions

`principal × project × resource × action × environment × time`

Examples of actions: `read`, `write`, `execute`, `network_connect`,
`credential_use`, `administer`.

#### Parameters and policies

-   Default: deny cross-project access.
-   Workspace root: generated from trusted project identity; never
    accept arbitrary path traversal.
-   Symlinks: resolve and validate real paths before access checks.
-   Secrets: inject at runtime through the approved secret mechanism; do
    not write into workspace files or logs.
-   Network: deny by default for high-risk/sensitive work; explicit
    host/port/protocol allowlists.
-   Grants: include issuer, scope, reason, creation time and expiry.
-   Isolation level: select based on threat model; process separation
    alone is not equivalent to a hardened sandbox.
-   Cleanup: configurable TTL and retention; preserve approved artifacts
    and audit records.
-   Cross-project access: explicit grant with least privilege and
    revocation.

#### Recommended implementation stack

-   **Language:** Python for policy and workspace orchestration.
-   **Filesystem:** OS permissions and safe path-resolution utilities;
    Git worktrees for repository task isolation where suitable.
-   **Execution isolation:** Existing Docker/container runtime if
    present; consider stronger sandboxing only after threat-model
    review.
-   **Secrets:** Existing secret manager or OS credential store; never
    invent a new plaintext secrets file.
-   **Network:** Container/runtime egress controls or host firewall
    policy, depending on deployment.
-   **Persistence:** Existing database for grants and workspace
    metadata.
-   **Testing:** Temporary-directory tests, symlink/path traversal
    tests, cross-project denial tests and container escape threat-model
    tests.

#### Acceptance tests

-   A seat in Project A cannot read or write Project B without a grant.
-   Path traversal and symlink escapes are blocked.
-   Revoked grants stop authorizing new operations.
-   Credentials are not exposed to unauthorized seats or logs.
-   Workspace cleanup does not delete retained deliverables or audit
    evidence.

------------------------------------------------------------------------

### SC-T6-06 --- Agent Performance and Evaluation Engine

**Priority:** High\
**Estimated size:** Large\
**Purpose:** Evaluate seats, harnesses and model configurations using
measured task outcomes rather than reputation or marketing claims.

#### Metrics

-   Task completion rate.
-   First-pass acceptance rate.
-   Rework and rejection rate.
-   Tool-call success/failure rate.
-   Time to completion.
-   Cost per accepted deliverable.
-   Regression/defect rate.
-   Verification pass rate.
-   Human intervention rate.
-   Cancellation and timeout rate.

#### Metric definitions must be explicit

For example:

-   `completion_rate = completed_eligible_assignments / eligible_assignments`
-   `first_pass_acceptance_rate = accepted_without_rework / submitted_assignments`
-   `rework_rate = assignments_requiring_rework / submitted_assignments`
-   `cost_per_accepted_deliverable = attributable_cost / accepted_deliverables`

Define the observation window, minimum sample size, exclusions and
treatment of cancelled/blocked work. Do not compare unlike task
categories without segmentation.

#### Evaluation record

``` yaml
evaluation:
  evaluation_id: "eva_<ulid>"
  seat_id: "seat_<id>"
  harness_id: "harness_<id>"
  model_route_id: "route_<id>"
  task_category: "python_debugging"
  observation_window:
    start: "2026-01-01T00:00:00Z"
    end: "2026-01-31T23:59:59Z"
  sample_count: 0
  metrics:
    completion_rate: null
    first_pass_acceptance_rate: null
    rework_rate: null
    tool_failure_rate: null
    median_duration_seconds: null
    cost_per_accepted_deliverable: null
    regression_rate: null
  confidence: "insufficient_data"
  evidence_refs: []
```

#### Parameters and policies

-   Store raw counts and denominators, not only percentages.
-   Track task category, difficulty, project and evaluation period.
-   Minimum sample size before showing comparative recommendations:
    configurable; proposed initial minimum 20 comparable tasks.
-   Use median and percentile duration/cost in addition to averages.
-   Mark low-sample results `insufficient_data`.
-   Do not convert evaluation scores into automatic employment-like
    decisions or disable seats without owner policy.
-   Preserve evaluation version and metric-definition version.
-   Detect missing or biased outcome data.

#### Recommended implementation stack

-   **Language:** Python for metric aggregation and analysis.
-   **Storage:** Existing relational database for task outcomes;
    existing analytics pipeline if available.
-   **Computation:** SQL aggregation and Python; avoid a separate
    analytics database until scale requires it.
-   **Visualisation:** Existing dashboard charting components.
-   **Testing:** Deterministic fixture datasets, metric formula tests
    and boundary tests.

#### Acceptance tests

-   Metrics reconcile with source task records.
-   Denominators and exclusions are visible.
-   Small samples are labelled insufficient.
-   Different task categories are not misleadingly compared.
-   Every recommendation links to supporting evidence.

------------------------------------------------------------------------

## 4. Additional proposed capabilities

### SC-T4-05 --- Lease-Based Task Ownership

**Purpose:** Prevent multiple seats from executing the same assignment
unintentionally.

**Build specification:**

-   Claim an assignment using an atomic compare-and-set or transaction.
-   Store `lease_owner`, `lease_token`, `lease_expires_at`, `claimed_at`
    and heartbeat.
-   Use monotonically increasing fencing tokens where stale workers
    could still perform writes.
-   Renew leases only for the current token.
-   On expiry, mark the assignment recoverable; do not assume the old
    worker stopped.
-   Require the executor to validate the current fencing token before
    committing protected results.
-   Make claim and release operations auditable.

**Parameters:**

-   Lease duration: proposed 60 seconds initially, configurable.
-   Renewal interval: proposed 20 seconds.
-   Expiry grace: configurable and informed by runtime latency.
-   Clock source: database/server time for lease comparisons, not
    untrusted worker clocks.
-   One active lease per assignment unless the assignment explicitly
    supports parallel subtasks.

**Suggested stack:** Python; existing PostgreSQL transaction/locking
facilities if PostgreSQL is already used; Redis only for supplementary
coordination, not as the sole durable ownership record; pytest
concurrency tests.

**Acceptance:** Two workers racing to claim one assignment result in one
valid owner; expired/stale workers cannot commit after a newer fencing
token is issued.

### SC-T4-06 --- Pause, Resume and Cancellation

**Purpose:** Allow safe interruption of missions and individual
assignments.

**Build specification:**

-   Support `pause_requested`, `paused`, `resume_requested`,
    `cancel_requested`, `cancelled` and `needs_owner`.
-   Propagate cooperative cancellation to the harness and child tools.
-   Stop dispatching new work after pause/cancel.
-   Define what happens to in-flight operations.
-   Never report cancellation as rollback: external side effects may
    already have occurred.
-   Record who requested the action and why.

**Parameters:** Configurable graceful-shutdown timeout; proposed 30
seconds initially. After timeout, mark execution state uncertain and
reconcile before retry.

**Suggested stack:** Python `asyncio` cancellation primitives or
existing worker cancellation API; existing database for durable intent;
current dashboard/API for controls.

**Acceptance:** Pause prevents new assignments; resume continues
eligible work; cancellation stops safely or records uncertainty; all
transitions are auditable.

### SC-T1-05 --- Live Activity Feed

**Purpose:** Show what seats are doing, waiting for and escalating.

**Build specification:**

-   Display mission, assignment, seat, state, current phase, last
    activity, blocker and approval requirement.
-   Show timestamps and correlation IDs.
-   Distinguish live state from last-known state.
-   Include filters by project, team, seat, mission and status.
-   Avoid displaying prompts, secrets or sensitive tool payloads by
    default.

**Parameters:** UI refresh/stream interval follows the existing frontend
transport; proposed polling fallback 5--10 seconds. Retention and
pagination must be configurable.

**Suggested stack:** Existing backend API and frontend. Use current
SSE/WebSocket infrastructure if available; otherwise begin with polling.
Python backend; TypeScript only if already used by the UI.

**Acceptance:** Activity updates are attributable, stale connections are
indicated, sensitive payloads are redacted and the feed agrees with
durable task/event state.

### SC-T5-04 --- Memory Governance

**Purpose:** Separate personal, project, team and seat memories with
provenance, permissions and retention.

**Memory scopes:**

-   `personal`
-   `project`
-   `team`
-   `seat`
-   `mission`

**Build specification:**

-   Every memory has source, owner, scope, creation time,
    confidence/provenance, sensitivity classification and retention
    policy.
-   Support read/write permissions by scope.
-   Support correction, supersession, expiry and deletion workflows.
-   Do not promote a private conversation or project fact into shared
    memory without policy/permission.
-   Retrieve only memories authorized for the current project, seat and
    mission.
-   Keep source references so claims can be traced.

**Parameters:** Retention by scope is configurable; sensitivity enum and
access policy must be explicit. Default to least sharing. Memory
retrieval must be bounded by token/context budgets supplied by the
calling harness.

**Suggested stack:** Python; existing database and search/vector
infrastructure if present. Do not add a vector database solely for this
feature if current search is sufficient. Pydantic/current schema layer;
pytest access-control tests.

**Acceptance:** Cross-project memory leakage tests pass; each retrieved
memory has provenance; expiry and revocation work; unauthorized writes
are rejected.

### SC-T5-05 --- Knowledge Handoff

**Purpose:** Transfer useful, verified findings between teams without
sharing entire conversation histories.

**Build specification:**

-   Handoff package contains summary, claims, evidence/artifact
    references, assumptions, limitations, open questions and intended
    recipient.
-   Sender and recipient project/team scopes are explicit.
-   Sensitive content is redacted or blocked according to policy.
-   Recipient can accept, reject or request clarification.
-   Handoff preserves original provenance and does not imply recipient
    verification.
-   Support versioning and supersession.

**Parameters:** Configurable artifact size and context budget; proposed
default summary cap 4,000 tokens, with large artifacts referenced rather
than copied. Handoff expiry configurable.

**Suggested stack:** Python; existing artifact/file storage; existing
event mechanism; current API/UI. Use structured JSON/Pydantic schema.

**Acceptance:** Recipient sees only authorized material; evidence links
remain traceable; sender's claims remain distinguished from
recipient-verified facts.

### SC-T7-05 --- Plugin Trust and Revocation

**Purpose:** Establish plugin publisher identity, integrity,
compatibility and revocation.

**Build specification:**

-   Plugin manifest declares publisher, plugin ID, version, API
    compatibility, supported harnesses, dependencies, requested
    permissions, entry points and artifact hashes.
-   Verify signatures and artifact integrity before installation or
    execution.
-   Maintain trust state: `unverified`, `trusted`, `revoked`,
    `quarantined`.
-   Support key rotation and revocation.
-   Check dependency constraints and known vulnerability metadata where
    available.
-   Installation and permission expansion require explicit
    policy/approval.
-   Revocation blocks future execution and records affected
    installations.

**Example manifest:**

``` yaml
plugin:
  id: "publisher.plugin-name"
  version: "1.2.3"
  publisher:
    id: "publisher"
    signing_key_id: "key_01"
  sabicrew_api:
    min: "1.0"
    max: "2.x"
  harnesses:
    - "supported-harness-id"
  permissions:
    - "project.read"
  dependencies: []
  artifacts:
    - path: "plugin.whl"
      sha256: "<sha256>"
  signature:
    algorithm: "Ed25519"
    value: "<detached-signature>"
```

**Parameters:** Semantic versioning; explicit API compatibility range;
SHA-256 artifact digest; Ed25519 signatures as a proposed signing
scheme; deny execution when signature/integrity verification fails. Key
trust roots and revocation policy must be documented.

**Suggested stack:** Python packaging and manifest validation;
established cryptographic library; existing package/artifact storage;
existing plugin host. Do not create a custom package manager unless
required.

**Acceptance:** Tampered artifacts fail verification; revoked
keys/plugins cannot execute; incompatible plugins are rejected;
requested permissions are visible before installation.

### SC-T8-05 --- Intelligent Harness/Model Matching

**Purpose:** Match work requirements to available harness/model
capabilities while preserving SabiRoute's routing ownership.

**Build specification:**

-   SabiCrew classifies task requirements: coding, research, reasoning,
    vision, tool use, context size, latency target, privacy and budget.
-   SabiCrew obtains capability/catalog information from SabiRoute's
    supported interface.
-   SabiCrew submits a task request with requirements and policy
    constraints.
-   SabiRoute selects/routes the model/provider and handles fallback.
-   SabiCrew records the route metadata and outcome returned by
    SabiRoute.
-   If no eligible capability exists, return a clear
    unsupported/needs-owner result.

**Important boundary:** SabiCrew must not independently select provider
endpoints, implement provider fallback, maintain duplicate model
pricing, or bypass SabiRoute's policy/routing layer.

**Example requirement contract:**

``` yaml
execution_requirements:
  task_category: "python_debugging"
  capabilities:
    - "code"
    - "tool_use"
    - "long_context"
  context_tokens_min: 32000
  modalities:
    input: ["text"]
    output: ["text"]
  constraints:
    max_cost_usd: 1.50
    latency_target_ms: 60000
    data_classification: "project_confidential"
    provider_allowlist: []
    provider_denylist: []
  verification:
    independent_review: true
    tests_required: true
```

**Parameters:** Capability names must come from a versioned SabiRoute
contract, not hard-coded guesses. Budget/currency and latency units must
be explicit. Context requirements are minimums, not promises. Provider
constraints are policy inputs for SabiRoute.

**Suggested stack:** Python client/adapter; existing SabiRoute API and
model catalog; OpenAI-compatible or existing internal contract only
where already supported; contract tests and mocked integration tests.

**Acceptance:** SabiCrew uses the SabiRoute interface; no duplicate
provider routing occurs; unsupported requirements fail clearly;
route/usage metadata is attributable to the assignment.

### SC-T8-06 --- Task-Level Cost Envelopes

**Purpose:** Estimate, reserve, monitor and enforce budget per mission
and assignment.

**Build specification:**

-   Budget at project, mission, assignment and optionally seat level.
-   Preflight estimate where usage/pricing data is available.
-   Reserve budget before execution if supported by the accounting
    layer.
-   Consume actual usage from SabiRoute's authoritative telemetry.
-   Warn at configurable thresholds.
-   Stop or request approval when hard limits are reached.
-   Account for retries, fallback and parallel assignments.
-   Never treat estimates as actual charges.

**Parameters:**

-   Currency: explicit ISO currency code; do not assume all providers
    bill in USD.
-   Soft threshold: proposed 80%.
-   Hard threshold: proposed 100%.
-   Warning threshold and enforcement mode configurable.
-   Budget arithmetic uses decimal/fixed-point values, not binary
    floating-point.
-   Define behaviour when price or usage data is unavailable: mark
    unknown and apply configured fail-open/fail-closed policy.
-   Reconcile provider/gateway usage asynchronously where necessary.

**Suggested stack:** Python `Decimal`; SabiRoute usage/cost telemetry as
source of truth; existing database for budgets/reservations; existing
dashboard.

**Acceptance:** Actual spend reconciles with gateway records; concurrent
assignments cannot overspend a hard budget through race conditions;
unknown costs are not reported as zero.

### SC-T8-07 --- Evidence-Driven Routing Feedback

**Purpose:** Provide verified task outcomes to SabiRoute so future
routing policies can be evaluated and improved.

**Build specification:**

-   Emit structured outcome records after verification.
-   Include task category, requirements, harness/model route
    identifiers, latency, cost, acceptance, rework, tool failures and
    verification evidence references.
-   Separate raw observations from derived scores.
-   Do not let a single outcome automatically change production routing.
-   Support offline analysis, shadow evaluation and controlled
    experiments.
-   Apply privacy and data-retention rules before feedback leaves the
    project boundary.

**Parameters:** Versioned event schema; explicit sampling and retention;
minimum sample size before conclusions; confidence/uncertainty fields;
opt-in or policy-controlled sharing.

**Suggested stack:** Python event producer/consumer using existing
SabiRoute telemetry interfaces; existing database/event infrastructure;
SQL/Python analysis. No new ML platform required for the initial
version.

**Acceptance:** Feedback is traceable to source assignments;
invalid/unverified outcomes are excluded; production routing does not
change without an explicit SabiRoute-controlled release/policy process.

### SC-T8-08 --- Cross-Seat Collaboration

**Purpose:** Allow different seats and harnesses to exchange verified
work products without depending on shared chat history.

**Build specification:**

-   Structured handoff and artifact references.
-   Explicit task ownership and collaboration roles.
-   Shared workspaces only where granted.
-   Versioned artifacts and provenance.
-   Conflict handling for concurrent edits.
-   Independent verification and acceptance.
-   Context minimisation: send only the information needed by the
    receiving seat.

**Parameters:** Artifact size limits and retention configurable; version
identifiers immutable; collaboration grants scoped by project and
assignment; concurrent-write policy explicit.

**Suggested stack:** Python collaboration service; existing artifact
storage and database; Git for code artifacts where appropriate; existing
event/messaging system.

**Acceptance:** Different harnesses can collaborate through stable
contracts; unauthorized artifacts remain inaccessible; concurrent edits
are detected; accepted artifacts have provenance.


------------------------------------------------------------------------

## 4A. Pitch merger --- OpenRig-derived pitches mapped into the build spec (2026-12-12)

**Provenance:** 21 pitches derived from direct inspection of OpenRig 0.7.31
(`openrig-main.zip`), invited by the owner as new-idea pitches against the Tier
Register. The Tier Register itself is **not** modified by this section (register
policy, §1 header). Each pitch below is written in this document's own format ---
Purpose, Build specification, Parameters, Suggested stack (language / parameters /
tech stack), Acceptance --- so a coding agent can execute it as-is after owner
approval.

**⚠️ ID collisions found (owner decision required):** this document already assigns
SC-T1-05, SC-T3-04, SC-T3-05, SC-T4-05, SC-T4-06, SC-T5-04, SC-T6-04, SC-T6-05,
SC-T6-06, SC-T7-05, SC-T8-05, SC-T8-06, SC-T8-07 to *different* capabilities.
11 of the 21 pitches collide. Resolution used below: pitches keep their original
register IDs in parentheses and take the next free ID in their tier for this
document. **Do not finalise IDs until the owner picks one scheme** (renumber pitches,
renumber §3/§4, or merge overlapping items). Overlaps are flagged per item.

### SC-T1-06 (pitch SC-T1-05) --- "For You" Attention Digest
**STATUS: MERGED into SC-T1-05 (Live Activity Feed, §4) — owner-approved scheme A, 2026-12-12.** This pitch ID is retired (never reused; alias kept in §4A.1). Content below is the *digest view* slice of SC-T1-05: one filtered view over the feed + permission/queue rows, not a second stream. Build under SC-T1-05.


**Priority:** Medium\
**Estimated size:** Medium\
**Purpose:** One owner inbox: everything needing the human, across all teams, in
one place — instead of polling every seat. Overlaps §4 SC-T1-05 (Live Activity
Feed): the feed is the stream, this is the filtered, action-required roll-up.

**Build specification:**

- Computed server-side from durable state + §5 ledger events: seats blocked,
  permission rows pending (SC-T4-08 pitch below), approvals pending (§3 SC-T6-04),
  seats failed/quarantined, tasks completed awaiting verification.
- Each row: kind, team/seat/assignment refs, reason, age, deep link to the
  acting surface. Nothing blocked is ever filtered out silently; "all clear"
  is an explicit empty state, never an absence of data.
- Read-only surface (same rule as the Seats dashboard): the digest routes the
  owner, it does not act.
- Dismissal/snooze is a recorded owner action with expiry, not a delete.

**Parameters:**

- Refresh: follow existing dashboard transport (polling/SSE); proposed polling
  fallback 10s.
- Staleness must be rendered (`unknown` stays `unknown`, per FS-014 honesty rule).
- Ordering: severity then age; configurable grouping by team.

**Suggested stack:** Python (FastAPI route aggregating supervisor state +
ledger reads, mirroring `api/seat_dashboard.py` patterns); existing dashboard
frontend; Pydantic response models; pytest parity test (digest == source state).

**Acceptance:** A blocked stub seat surfaces in the digest with reason within
one refresh cycle; digest counts match `sabicrew ps --json`; no seat requiring
the owner is absent.

### SC-T1-07 (pitch SC-T1-06) --- Adopt / Preflight for Existing Sessions

**Priority:** Medium\
**Estimated size:** Small\
**Purpose:** Discover and adopt tmux/harness sessions that already exist on the
host instead of only ever spawning new ones; preflight reports what adoption
would entail before anything is touched.

**Build specification:**

- `sabicrew discover`: list candidate sessions (tmux, herdr, cmux providers)
  with owning process, cwd, command line; read-only.
- `sabicrew adopt <session>`: register under an explicit seat/team record with
  recorded provenance (who adopted, when, from what observed state).
- Refuse adoption when ownership is ambiguous, the session belongs to another
  user, or it is already managed; refusal names the reason.
- `preflight` output is advisory JSON shared with `sabicrew doctor` (§6 of the
  register's T6-01; here: reuse, do not duplicate).

**Parameters:**

- Providers probed in order; probe timeout proposed 2s per provider.
- Adoption never sends keystrokes; attach is the owner's terminal.

**Suggested stack:** Python CLI (supervisor verb family, `seat_supervisor_cli.py`
pattern); subprocess probes of `tmux list-sessions` equivalents behind the
existing terminal-provider abstraction; pytest with stub provider fixtures.

**Acceptance:** A fixture tmux session is discovered and adoptable in test;
foreign/ambiguous sessions are refused with named reasons; discover sends no
input to any session.

### SC-T1-08 (pitch SC-T1-07) --- Per-Seat Progress and Work Slices

**Priority:** Medium\
**Estimated size:** Medium\
**Purpose:** Show progress *within* a task, not just seat state. The Seats
panel answers "alive?"; this answers "how far?".

**Build specification:**

- Seat emits progress events (phase started/completed, percent where the
  harness reports it, current step label) to its journal; supervisor derives
  a progress record per assignment.
- Dashboard Seats drill-down and `ps --json` expose `progress` alongside
  state; absence of progress data renders as `unknown`, never 0%.
- Percent is harness-reported or event-derived; never fabricated.

**Parameters:**

- Progress event schema versioned with the journal format.
- Stale progress (> configurable idle window, proposed 120s without events)
  renders as stale, distinctly from active.

**Suggested stack:** Python journal writers/readers (existing
`journals/<seat-id>.jsonl`); FastAPI dashboard field; existing frontend;
pytest with stub seats emitting scripted progress.

**Acceptance:** Dashboard progress matches journal events for a stub seat;
a silent seat shows stale/unknown, not a frozen percentage.

### SC-T1-09 (pitch SC-T1-08) --- Mission Control (Cross-Team Owner Page)

**Priority:** Medium\
**Estimated size:** Medium\
**Purpose:** One page across *all* teams: attention, cost, health. T4-03's
attention roll-up is per-seat; this is the cross-team operating picture.

**Build specification:**

- Aggregate ≥2 teams: per-team seat counts by state, cost vs budget, digest
  count (SC-T1-06), failures/quarantines.
- Drill-down from any aggregate number to the seats behind it.
- Read-only, same gating flags as the Seats dashboard (both flags on;
  flag-off = routes absent).

**Parameters:**

- Aggregation is read-time over supervisor state + ledger; no new store.
- Cost figures come from the gateway ledger only (register SC-T8-02 parity).

**Suggested stack:** Python FastAPI aggregation route beside
`seat_dashboard.py`; existing dashboard shell; pytest multi-team fixture.

**Acceptance:** Page aggregates two fixture teams; every count reconciles
with `sabicrew ps`; budget totals equal ledger sums.

### SC-T3-06 (pitch SC-T3-04) --- Team Snapshot / Restore-Point

**Priority:** High\
**Estimated size:** Medium\
**Purpose:** A point-in-time restore of a whole team before `up`/`down` —
distinct from bundle export (register SC-T3-02), which is *portable archives*;
a snapshot is *this host's* undo.

**Build specification:**

- `sabicrew snapshot create|list|restore-check|restore <team>`: captures team
  spec revision, per-seat state, queue depths, worktree SHAs, budget counters.
- `restore-check` is dry-run: reports drift between snapshot and live state,
  refuses destructive restore without `--force` naming each loss.
- Restore replays snapshot spec through the normal `up` path (no back-door
  state injection); each restored seat recorded in the §5 ledger.

**Parameters:**

- Retention configurable per team (proposed keep last 10).
- Snapshot IDs: ULID; timestamps UTC RFC 3339.
- Snapshots of worktrees reference commit SHAs; uncommitted work is listed,
  never silently captured or discarded.

**Suggested stack:** Python supervisor verb; existing team-spec loader
(`harness/team.py`); JSON snapshot records under harness state dir; pytest
create→mutate→restore parity test on stub seats.

**Acceptance:** Snapshot → mutate → restore returns `ps` output identical to
pre-mutation; restore-check on drifted state exits non-zero naming drift.

> **Collision note:** §3 already uses SC-T3-04 for *Mission and Task Factory*.
> Owner to choose final ID for snapshot if both survive.

### SC-T3-07 (pitch SC-T3-05) --- Worktree-per-Seat Execution
**KEEP SEPARATE (scheme A).** `depends_on: SC-T6-05 (Project Isolation)` — isolation governs access grants; worktrees govern concurrency. Worktree creation must check SC-T6-05 grants; isolation tests and collision tests stay distinct.


**Priority:** High\
**Estimated size:** Medium\
**Purpose:** Each seat gets its own Git worktree by default; seats stop
colliding in one checkout. Related but distinct from §3 SC-T6-05 (Project
Isolation): that governs *access*; this governs *concurrency mechanics*.

**Build specification:**

- `sabicrew up` creates `git worktree add` per seat under a managed path,
  recorded in seat state (base branch, SHA, branch name `sabicrew/<seat>`).
- Seat prompts/cwd point at its worktree; merges land via queue rows
  (register SC-T4-01) with the §5 ledger recording each merge.
- Teardown removes worktree only when clean; dirty worktree blocks teardown
  with named files (no silent `worktree remove --force`).

**Parameters:**

- One worktree per seat; nested/repo-submodule repos: proposed refuse with
  named reason until a policy exists.
- Branch naming and base ref configurable per team spec.

**Suggested stack:** Python supervisor using `git` subprocess (existing
harness subprocess patterns); team spec extension in `harness/team.py`;
pytest with temp git repos and stub seats editing concurrently.

**Acceptance:** Two seats edit concurrently with zero file collisions in
test; merges recorded in ledger; dirty teardown refused.

### SC-T3-08 (pitch SC-T3-06) --- Elastic Team: Fork / Grow / Shrink

**Priority:** Medium\
**Estimated size:** Medium\
**Purpose:** Change team size at runtime instead of editing spec and
restarting everything. Precedent: OpenRig `fork/grow/shrink/expand`.
Register SC-T8-04 (seat pools) is currently only an *advise* item; this is
the buildable unit-level version.

**Build specification:**

- `sabicrew grow <team> --role <r> [--count n]`: derives a new seat from the
  role template (fresh seat home, own ephemeral key, own worktree per
  SC-T3-07), joins roster, starts draining queue.
- `shrink`: stop accepting new assignments, drain in-flight, stop, record,
  remove seat home only per retention policy.
- `fork <seat>`: clone seat definition (not session) as a new seat.
- Team spec file is updated transactionally with every change; spec and live
  roster never silently diverge (reconcile verb reports, never auto-fixes).

**Parameters:**

- Max seats per team configurable (proposed default 8); growth beyond cap
  refused.
- Grow/shrink are supervisor verbs, audited; bulk operations confirm count.

**Suggested stack:** Python supervisor/team modules; existing seat creation
path reused (no parallel launcher); pytest grow→work→shrink lifecycle on
stub seats.

**Acceptance:** Grown seat appears in roster and completes a queued task;
shrunk seat drains then exits cleanly; spec diff matches live roster.

### SC-T4-07 (pitch SC-T4-05) --- Blocking Wait (`sabicrew wait`)

**Priority:** High\
**Estimated size:** Small\
**Purpose:** Scripts, CI and seats block until work exists instead of polling
the inbox. Precedent: OpenRig `queue-pull`/`wait`, shipped in 0.7.31.

**Build specification:**

- `sabicrew wait [--timeout <s>] [--seat <id>|--team <t>] [--json]`: blocks
  (locally, in-process) until a matching queue row/inbox message appears or
  timeout expires; exit codes distinguish found (0) vs timeout (2).
- Implementation is a local wait loop over the existing inbox/queue reads
  with exponential backoff + jitter — no server push channel required.
- Wake semantics compose with register SC-T4-02 (`ask`): `wait` observes,
  `ask` blocks on an answer.

**Parameters:**

- Poll interval: proposed base 0.5s, exponential backoff to 5s max, jitter ±20%.
- Default timeout: none (block until signalled) with `--timeout 0` = poll once.
- SIGINT/SIGTERM exit cleanly with code 130/143, no partial consumption:
  `wait` does not consume the row, it announces it.

**Suggested stack:** Python CLI verb beside `send`/`inbox`
(`seat_supervisor_cli.py`); no new deps; pytest with stub inbox writer
thread asserting wake latency < 2× poll interval.

**Acceptance:** `wait` returns the row within one poll interval of enqueue;
timeout path proven; row remains unconsumed after `wait` exits.

> **Collision note:** §4 already uses SC-T4-05 for *Lease-Based Task Ownership*
> (complementary, not overlapping: leases fence execution, `wait` observes
> availability). Owner to renumber one.

### SC-T4-08 (pitch SC-T4-07) --- Permission-Request Queue ★
**STATUS: MERGED into SC-T6-04 (Human Approval and Intervention Centre, §3) — scheme A, 2026-12-12.** Pitch ID retired, never reused. Content below is the *seat-protocol mechanism* slice of SC-T6-04 (queue row types, owner answer, fail-closed TTL); SC-T6-04 supplies policy + UI. Build as slices of SC-T6-04, not as a standalone item.


**Priority:** High\
**Estimated size:** Medium\
**Purpose:** The trust gate for live `connect --exec`: a seat that needs a
gated action asks; the owner answers on a queue row; the seat proceeds
exactly once. Precedent: OpenRig permission-policy domain. Related to §3
SC-T6-04 (Human Approval and Intervention Centre) — that is the governance
centre; this is the seat-protocol mechanism it would consume. **Merge
candidate: build SC-T6-04's centre on this queue rather than twice.**

**Build specification:**

- Seat emits a permission request (action, target, options offered by the
  harness, run/session/request ids) as a typed queue row to the owner seat.
- Owner answers **on that row**: `allow-once`, `allow-session`, `deny`
  (option ids validated; free-text answers re-ask, per OpenRig behaviour).
- The waiting turn blocks on the row; if the turn is cancelled, the row is
  closed `stale` and nothing is delivered.
- Every request/answer is a §5 ledger event; no permission is ever inferred
  from chat text.
- Fail closed: no answer within TTL → denied (see Parameters).

**Parameters:**

- Request TTL: proposed 10 minutes default, per-action policy override.
- `allow-session` scope: that seat + action class + session only; never
  team-wide unless policy says so.
- Decision enum: `allow-once | allow-session | deny | expired | stale`.
- Row payloads redacted by default (no secrets, bounded previews).

**Suggested stack:** Python queue row types in the supervisor message layer;
CLI `sabicrew permissions list|answer <row-id>`; dashboard surface optional
(phase 2); Pydantic row schemas; pytest: denied request never executes,
allow-once permits exactly one action, stale-on-cancel proven.

**Acceptance:** Denied/tampered/expired requests execute nothing; allow-once
is consumed exactly once; answers are attributable in the ledger.

### SC-T4-09 (pitch SC-T4-06) --- Park / Unpark Idle Seat

**Priority:** Low\
**Estimated size:** Small\
**Purpose:** Freeze an idle seat and its session, cheaper than stop (which
loses the session) and cleaner than leaving it burning budget.

**Build specification:**

- `sabicrew park|unpark <seat>`: harness freeze (SIGSTOP-equivalent where
  the provider supports it; providers without freeze report `unsupported`
  honestly — never fake-parked).
- Parked seats consume no queue rows, hold no active lease (§4 SC-T4-05),
  and their budget clocks are labelled `parked`, not `idle`.
- Unpark resumes the same session; state transitions ledger-recorded.

**Parameters:**

- Park requires seat `running` and no in-flight assignment, or `--force`
  which first cancels per §4 SC-T4-06 pause/cancel semantics.
- Auto-park on idle: proposed off by default; configurable idle window
  if enabled (proposed 15 min).

**Suggested stack:** Python supervisor verb; terminal-provider capability
probe (extend existing provider probing from terminal views); pytest with
stub provider supporting/refusing park.

**Acceptance:** Parked stub seat resumes with context intact; unsupported
provider refuses park by name; parked seat claims no queue work.

> **Collision note:** §4 already uses SC-T4-06 for *Pause, Resume and
> Cancellation* (assignment-level). Park is seat/session-level — complementary;
> owner to renumber one.

### SC-T4-10 (pitch SC-T4-08) --- Declarative Workflow Specs

**Priority:** Low (defer until T4 queue/ask land)\
**Estimated size:** Large\
**Purpose:** Multi-seat pipelines declared once — stages, handoffs,
verification gates — instead of hand-wired send/ask chains. Precedent:
OpenRig `workflow` + built-in workflow specs.

**Build specification:**

- Workflow spec (YAML, team-spec sibling): stages with seat/role binding,
  inputs/outputs as artifact refs, gate conditions (approval required,
  tests green, owner sign-off).
- Runner advances stages on queue/ledger events only; a failed gate parks
  the workflow in `needs_owner`, never auto-skips.
- `sabicrew workflow follow <run>` renders the live trace; every stage
  transition is a §5 event.

**Parameters:**

- Max stages proposed 50; fan-out per stage proposed 8; cycles refused at
  load unless an explicit loop stage with iteration cap.
- Workflow state is reconstructable from ledger replay (no hidden state).

**Suggested stack:** Python spec loader + runner in harness plane; Pydantic
spec validation; pytest 3-stage stub pipeline end-to-end with rendered
trace fixture.

**Acceptance:** A 3-seat workflow runs on stub seats; failed verification
gate halts in `needs_owner`; replaying the ledger reconstructs run state.

### SC-T4-11 (pitch SC-T4-09) --- Steering / Refocus

**Priority:** Medium\
**Estimated size:** Medium\
**Purpose:** Redirect a *running* seat mid-task and hand its baton to another
seat — the interrupt counterpart to queue delivery (register SC-T4-01),
which only delivers, never interrupts.

**Build specification:**

- `sabicrew steer <seat> --message …`: injects a steering message into the
  live session via the terminal provider; recorded as a ledger event with
  before/after assignment state.
- `sabicrew refocus <from-seat> <to-seat>`: builds a handoff packet
  (task, progress per SC-T1-08, artifacts, open blockers), transfers
  ownership (lease fencing per §4 SC-T4-05), old seat goes idle/parked.
- Refocus refuses while the old seat has uncommitted side effects it cannot
  describe; refusal names them.

**Parameters:**

- Steering rate-limit: proposed max 1 per 10s per seat (prevents thrash).
- Handoff packet size bounded by the receiving harness context budget;
  oversize → artifact refs, not pasted transcripts.

**Suggested stack:** Python supervisor verbs over the terminal-provider
abstraction; pytest steer + refocus between two stub seats asserting
continuity of task state.

**Acceptance:** Refocused seat continues the same assignment from the packet;
double-execution after refocus is impossible (fencing token advanced).

### SC-T5-06 (pitch SC-T5-04) --- Context Recap / Compaction Packet on Seat Start
**STATUS: MERGED into SC-T5-04 (Memory Governance, §4) — scheme A, 2026-12-12.** Pitch ID retired, never reused. Content below is a *producer* sub-item: recap packets are written into Memory Governance `seat`/`mission` scopes under its provenance/retention/redaction policy. No parallel memory store.


**Priority:** Medium\
**Estimated size:** Medium\
**Purpose:** Fresh seats start warm. Precedent: OpenRig `compact` /
`compaction-packets` / `context-reconstruction`. Related to §4 SC-T5-05
(Knowledge Handoff) — handoff is between teams; this is the automatic
startup packet for a seat's own continuation.

**Build specification:**

- On seat start (and resume after park), supervisor generates a recap packet:
  assignment brief, verified findings so far (ledger/proof receipts),
  open blockers, recent steering, budget position.
- Packet delivered through the harness's own context channel (prompt arg,
  context file, or MCP resource per harness manifest capabilities) —
  never by scraping/scrolling terminal output.
- Deterministic regeneration: same ledger tail → same packet (hash recorded).

**Parameters:**

- Token budget: proposed ≤4,000 tokens default, per-harness override from
  manifest; older material referenced by ID, not inlined.
- Redaction identical to ledger policy; secrets never enter packets.

**Suggested stack:** Python packet builder reading journal + ledger;
Pydantic packet schema; manifest capability flag `context_packet: true`;
pytest: started seat's effective prompt contains packet, hash stable.

**Acceptance:** Continued seat answers a question only the packet could
answer (stub-harness fixture); packet regenerates byte-identical from the
same event tail; token cap enforced.

> **Collision note:** §4 already uses SC-T5-04 for *Memory Governance*
> (scopes/provenance/retention). Recap packets should be stored under Memory
> Governance's `seat`/`mission` scopes — merge candidate: recap is a
> *producer*, governance is the *store policy*.

### SC-T6-07 (pitch SC-T6-04) --- Watchdog + Heartbeat Supervisor

**Priority:** High\
**Estimated size:** Medium\
**Purpose:** No silent seat death. You already have quarantine/unquarantine;
what is missing is the liveness loop that notices. Precedent: OpenRig
`heartbeat` / `watchdog` / `parked`.

**Build specification:**

- Each running seat heartbeats to the supervisor (journal append or state
  file touch, harness-dependent, via manifest capability).
- Watchdog ticks on a fixed interval: missed-beat threshold → one revive
  attempt (restart same session definition) → second failure → quarantine
  seat + ledger event + digest row (SC-T1-06).
- Watchdog never revives a seat the owner parked/stopped on purpose;
  intentional stops are recorded intent, not failures.
- `sabicrew watchdog status` shows last-beat per seat and restart counts.

**Parameters:**

- Heartbeat interval: proposed 10s; miss threshold 3 beats; tick 5s.
- Max auto-revives per seat per hour: proposed 2, then quarantine (prevents
  crash-loop budget burn); budget circuit-breaker (SC-T8-09 pitch) still
  applies independently.

**Suggested stack:** Python supervisor loop (asyncio task beside existing
supervisor verbs; no new daemon); journal/state reads; pytest kill-stub →
revive-once → kill-again → quarantine scenario.

**Acceptance:** Killed stub seat revived exactly once with reason recorded;
second kill quarantines with reason visible in `ps`; owner-stopped seats are
never revived.

> **Collision note:** §3 already uses SC-T6-04 for the *Human Approval and
> Intervention Centre*. No functional overlap — pure renumbering decision.

### SC-T6-08 (pitch SC-T6-05) --- Proof Receipts per Run
**KEEP SEPARATE (scheme A) — shared primitive.** Consumers: `SC-T3-04 (completion receipt)`, `SC-T8-07 (routing feedback)`. Build once here; consumers reference receipt IDs, never re-implement receipts.


**Priority:** High\
**Estimated size:** Medium\
**Purpose:** Every completed task carries a verifiable receipt — makes
conformance badges evidence, not assertion. Precedent: OpenRig `proof` /
`startup-proof` / `transcript`. Feeds §3 SC-T3-04's "final completion
receipt" and §4 SC-T8-07 routing feedback; build once, consume thrice.

**Build specification:**

- On assignment completion, supervisor assembles a receipt: diff summary
  (files + stat, worktree SHA range), tests run (command, exit, count),
  gateway cost/tokens (ledger), transcript hash, seat/harness/model ids,
  verifier identity, timestamps.
- Receipt stored content-addressed (SHA-256 over canonical JSON), linked
  from the assignment record and §5 ledger event.
- `sabicrew proof verify <receipt-id>` recomputes hashes against journal +
  gateway ledger; mismatch → receipt invalid, assignment reopens to
  `needs_owner`.

**Parameters:**

- Canonical JSON (sorted keys, no floats for money — Decimal as string).
- Transcript stored by hash + reference; raw transcripts follow existing
  journal retention/redaction, never copied into receipts.
- Receipt schema versioned (`proof_receipt v1`).

**Suggested stack:** Python receipt assembler + verifier; existing journal
and gateway-ledger readers; `hashlib` SHA-256; pytest tamper tests
(flip one field → verify fails).

**Acceptance:** Receipt verifies against journal + ledger; any tampered
field fails verification; unverified outcomes cannot feed routing feedback.

> **Collision note:** §3 already uses SC-T6-05 for *Project Isolation and
> Workspace Management*. Note the dependency instead: receipts are only
> meaningful inside isolated workspaces (SC-T3-07 pitch) — order accordingly.

### SC-T6-09 (pitch SC-T6-06) --- Behavioural Scenario Library

**Priority:** Medium\
**Estimated size:** Medium\
**Purpose:** One scenario per command family, run in CI against stub seats —
conformance fixtures test *shapes*, scenarios test *behaviour*.
Precedent: OpenRig `packages/test-system/scenarios` (incl. kill-daemon-mid-
handoff, daemon-restart-preserves-identity).

**Build specification:**

- Scenario files (YAML): given host state, steps (CLI verbs), assertions
  (`ps` state, ledger events, journal contents, exit codes).
- Runner: Python, spins stub harness + temp state fixtures, executes the
  real CLI verbs, asserts, tears down. No live models, no network.
- Initial families: up/down, send/inbox, queue restart-survival, steer,
  refocus, watchdog kill/revive, gateway kill-mid-handoff.
- CI gate: every shipped verb has ≥1 passing scenario (coverage report,
  not a vibe).

**Parameters:**

- Scenario timeout proposed 60s each; flake policy: retry once, then fail
  loud (no silent quarantine of tests).
- Fixtures are temp dirs + stub provider; scenarios must pass on a clean
  checkout with `uv run pytest` only.

**Suggested stack:** Python + pytest (existing test stack); YAML scenario
format with Pydantic validation; reuse existing stub-harness fixtures from
the 312-test harness suite.

**Acceptance:** Each shipped verb family has a green scenario in CI;
kill-mid-handoff scenario proves no lost/duplicated assignment.

> **Collision note:** §3 already uses SC-T6-06 for the *Agent Performance
> and Evaluation Engine*. Different concern (testing vs runtime metrics) —
> renumber one.

### SC-T6-10 (pitch SC-T6-07) --- Agent Images (Containerized Seats)

**Priority:** Low (after sandbox SC-T6-03 register item lands)\
**Estimated size:** Large\
**Purpose:** Reproducible, portable seat environments: a versioned image
carrying harness + tools + skills, bootable on a fresh host. Precedent:
OpenRig `agent-image` + `agent-images` domain. Distinct from sandboxing
(register SC-T6-03): sandbox isolates a *running* seat; images make seats
*reproducible*.

**Build specification:**

- Image manifest per harness: base image, harness version, skill packs
  (register SC-T5-01), tool binaries, entrypoint contract.
- `sabicrew image build|list|run <harness>`: builds via the host's container
  tool if present; absent tool → honest refusal naming the missing piece.
- Seats launched from an image record image digest in seat state; `ps`
  shows it. Digest pinned per team spec; `:latest` refused.

**Parameters:**

- Images referenced by digest (`sha256:…`), never mutable tags.
- Build context excludes secrets by construction; image scans are the
  builder's job, SabiCrew records the scanner verdict when provided.

**Suggested stack:** Python CLI delegating to containerd/Docker/Podman
whichever the host has (probe, don't bundle); Dockerfile generation from
manifest; pytest with a stubbed container backend (no daemon in CI).

**Acceptance:** Fresh-host simulation: pull-by-digest → seat boots → smoke
task passes; missing container tool refuses cleanly; mutable tags refused.

> **Collision note:** no §3/§4 collision (SC-T6-07 was free in this document);
> register SC-T6-03 (sandbox backends) is the dependency, not a duplicate.

### SC-T7-06 (pitch SC-T7-05) --- ACP Registry Package

**Priority:** Low\
**Estimated size:** Small\
**Purpose:** Discover ACP-compatible harnesses (Agent Client Protocol) by the
standard shape, for ecosystem interoperability. Precedent: OpenRig
`packages/acp` — six files, deliberately tiny.

**Build specification:**

- Registry loader: reads ACP harness descriptors (name, version, transport,
  capabilities) from the plugin folder convention (register SC-T2-01);
  validates against a versioned schema.
- Registered ACP harnesses appear in `sabicrew plugins`/catalogue alongside
  entry-point plugins with `source: acp` provenance.
- Unknown/invalid descriptors are skipped with a named reason, never
  guessed into a manifest.

**Parameters:**

- Schema version pinned; unsupported major versions refused by name.
- Registry is read-only discovery: no execution path added by this item.

**Suggested stack:** Python loader beside `harness/plugin.py::discover_plugins`;
Pydantic schema; pytest fixture descriptors (valid + 3 invalid shapes).

**Acceptance:** Fixture ACP harness listed in catalogue; malformed
descriptors refused with reasons; existing entry-point discovery unchanged.

> **Collision note:** §4 already uses SC-T7-05 for *Plugin Trust and
> Revocation*. Complementary: trust/revocation should eventually *gate* ACP
> registry entries — sequence ACP discovery first, trust gating second.

### SC-T8-09 (pitch SC-T8-05) --- Gateway Budget Circuit-Breaker ★
**STATUS: MERGED into SC-T8-06 (Task-Level Cost Envelopes, §4) — scheme A, 2026-12-12.** Pitch ID retired, never reused. Content below is the *enforcement actuator* half of SC-T8-06 (hard-stop + auto-park); SC-T8-06 supplies estimate/reserve/warn accounting. One item, two halves — do not build the breaker without the accounting it reads.


**Priority:** High\
**Estimated size:** Medium\
**Purpose:** Enforcement, not estimation. Precedent: OpenRig only estimates
cost. SabiRoute edge: LiteLLM per-key budgets enforce at the gateway —
a seat *cannot* silently overspend. **Merge candidate with §4 SC-T8-06
(Task-Level Cost Envelopes): envelopes are the accounting model
(estimate/reserve/warn); the circuit-breaker is the enforcement actuator
(hard-stop + auto-park). Build as one item with two halves.**

**Build specification:**

- Per-seat virtual keys carry gateway budgets (existing SabiRoute/LiteLLM
  mechanism); SabiCrew sets/reports them, never re-implements metering.
- Soft threshold (proposed 80%): digest row + seat warning event.
- Hard threshold (proposed 100%): gateway stops the key; supervisor parks
  the seat (SC-T4-09) with reason `budget_exhausted`, assignment →
  `needs_owner`; raises permitted only by explicit owner/top-up action,
  ledger-recorded.
- Dashboard budget panel (register SC-T8-02) must reconcile: displayed
  spend == gateway ledger sum, breaker state shown per seat.

**Parameters:**

- Currency/arithmetic: Decimal, ISO currency where shown; unknown usage
  renders `unknown`, never zero.
- Breaker evaluates on gateway-reported usage events, not seat estimates.
- Fail-safe semantics configurable per team (proposed: hard-stop even if
  telemetry lags; flagged stale in digest).

**Suggested stack:** Python supervisor policy loop reading SabiRoute usage
APIs; LiteLLM key budget endpoints via existing gateway client;
pytest: stub gateway drives a seat to 100% → parked + key stopped.

**Acceptance:** Seat exceeding cap is stopped/parked by the gateway in
test; ledger proves the stop; dashboard == ledger sum.

> **Collision note:** §4 already uses SC-T8-05 for *Intelligent Harness/
> Model Matching*. If merged with Cost Envelopes (SC-T8-06), both pitch and
> §4 numbering need owner rework — flagged, not decided here.

### SC-T8-10 (pitch SC-T8-06) --- A2A Handoff / Fronting ★
**KEEP SEPARATE (scheme A).** `depends_on: SC-T8-08 (Cross-Seat Collaboration)` for artifact/handoff contracts only. Trust boundary differs (external/untrusted vs internal) — separate item, shared format.


**Priority:** Medium\
**Estimated size:** Medium\
**Purpose:** Seats become callable by outside agents, and can delegate to
them. Precedent: OpenRig `docs/reference/a2a-agents.md`, proven with the
official Python A2A SDK as CLI composition. SabiRoute edge: pure Python —
no daemon ourside the gateway, no new runtime. Complements §4 SC-T8-08
(Cross-Seat Collaboration): that is seat↔seat *inside* a team; A2A is
team↔external. Reuse SC-T8-08's artifact/handoff contracts.

**Build specification:**

- Outbound: `sabicrew a2a-send <task-ref>` wraps a queue row's task to an
  external A2A agent; the peer's result is recorded as a *report*, never
  auto-accepted (acceptance stays a verifier act, per §3 SC-T3-04).
- Inbound: opt-in A2A server fronting a seat's queue; incoming tasks land
  as queue rows with `source: a2a` provenance; answers return as artifacts.
- Peer permissions/credentials are the operator's explicit config; SabiCrew
  configures neither the peer's auth nor its model access. Task content
  sharing requires the same policy checks as SC-T5-05 knowledge handoff.

**Parameters:**

- A2A SDK pinned (proposed `a2a-sdk[http-server]==1.1.0`, matching the
  OpenRig pipe trials) behind the dependency-introduction gate (§9).
- Per-peer allowlist; unknown peers refused; payload size caps proposed
  1 MB inline, larger by artifact reference.

**Suggested stack:** Python; official `a2a-python` SDK; existing queue +
artifact storage; pytest with a stub A2A peer (send → artifact → recorded,
not accepted).

**Acceptance:** Stub A2A peer receives a task and returns an artifact;
result recorded with provenance and *not* auto-accepted; non-allowlisted
peer refused.

> **Collision note:** §4 already uses SC-T8-06 for *Task-Level Cost
> Envelopes*. No functional overlap.

### SC-T8-11 (pitch SC-T8-07) --- Model-Divergence Detection ★
**KEEP SEPARATE (scheme A).** `feeds: SC-T8-07 (Evidence-Driven Routing Feedback)` — divergent runs are excluded from feedback. Producer ≠ consumer; divergence verdicts are a T8-07 input, not a T8-07 replacement.


**Priority:** Medium\
**Estimated size:** Small\
**Purpose:** A seat *claims* model X; gateway logs prove what actually ran.
OpenRig detects divergence heuristically; SabiRoute can *prove* it from
gateway records — near-free differentiator. Feeds §4 SC-T8-07 (Evidence-
Driven Routing Feedback) with a trust signal: divergent runs are excluded.

**Build specification:**

- Supervisor periodically reconciles, per seat: declared model/harness
  (seat state) vs gateway-observed model (usage ledger for that seat's
  virtual key).
- Mismatch → `ps` + dashboard flag with both values and first-seen time;
  ledger event `model.divergence_detected`; digest row if seat is running
  assigned work.
- Divergence never auto-corrects the seat's declaration; owner resolves
  (fix manifest, rotate key, or accept).

**Parameters:**

- Reconcile cadence proposed every supervisor tick (shared with watchdog)
  or on journal events; negligible cost — ledger reads only.
- Aliases resolved through SabiRoute's route table, not string equality
  (virtual model → upstream model mapping is gateway truth).

**Suggested stack:** Python reconciler beside watchdog (SC-T6-07 pitch);
existing gateway usage reads; pytest: deliberate mismatch fixture flagged
with both values.

**Acceptance:** Deliberate mismatch flagged in `ps` + dashboard with both
values; matching seats silent; divergent runs excluded from routing
feedback (§4 SC-T8-07).

> **Collision note:** §4 already uses SC-T8-07 for *Evidence-Driven Routing
> Feedback* — this pitch is a *feeder* to it, not a duplicate.

### 4A.1 ID-collision and overlap resolution — FINAL (owner scheme A, applied 2026-12-12)

**Scheme A adopted:** §§3–4 IDs are frozen (senior specs; §6 dependency map and §12 agent
prompt already reference them). Pitches were renumbered to the next free ID per tier and
original pitch IDs are kept below as a temporary alias table. **Rule: a retired ID is never
reused** — merged-away IDs point to their successor here forever, which is what stops
collisions from recursing. Delete this alias table only when the tier register adopts these
items under their final IDs.

#### Overlap verdicts (all 8 resolved)

| Pitch (final) | Existing item | Verdict | Final form |
|---|---|---|---|
| SC-T4-08 Permission queue | §3 SC-T6-04 Approval Centre | **MERGE** | Seat-protocol slice of SC-T6-04 |
| SC-T8-09 Budget circuit-breaker | §4 SC-T8-06 Cost Envelopes | **MERGE** | Enforcement half of SC-T8-06 |
| SC-T5-06 Context recap | §4 SC-T5-04 Memory Governance | **MERGE** | Producer sub-item of SC-T5-04 |
| SC-T1-06 For You digest | §4 SC-T1-05 Live Activity Feed | **MERGE** | Filtered digest view of SC-T1-05 |
| SC-T6-08 Proof receipts | §3 SC-T3-04 receipt; §4 SC-T8-07 feedback | Keep separate | Shared primitive, two consumers |
| SC-T3-07 Worktree-per-seat | §3 SC-T6-05 Project Isolation | Keep separate | `depends_on` SC-T6-05 |
| SC-T8-10 A2A | §4 SC-T8-08 Cross-Seat Collaboration | Keep separate | `depends_on` SC-T8-08 contracts |
| SC-T8-11 Model divergence | §4 SC-T8-07 Routing Feedback | Keep separate | Feeder: divergent runs excluded |

Result: 21 pitches → **17 standalone items** (4 folded into existing IDs) + 4 merged slices.
No register item was modified; register adoption still requires explicit owner approval (§13).

#### Final ID map (alias table — delete only at register adoption)

| Pitch ID (chat) | Final ID | Disposition |
|---|---|---|
| SC-T1-05 For You digest | SC-T1-05 (§4) | Merged — pitch SC-T1-06 retired |
| SC-T1-06 Adopt/preflight | SC-T1-07 | Standalone |
| SC-T1-07 Progress/slices | SC-T1-08 | Standalone |
| SC-T1-08 Mission control | SC-T1-09 | Standalone |
| SC-T3-04 Snapshot | SC-T3-06 | Standalone |
| SC-T3-05 Worktree-per-seat | SC-T3-07 | Standalone, depends_on SC-T6-05 |
| SC-T3-06 Elastic team | SC-T3-08 | Standalone |
| SC-T4-05 Blocking wait | SC-T4-07 | Standalone |
| SC-T4-07 Permission queue | SC-T6-04 (§3) | Merged — pitch SC-T4-08 retired |
| SC-T4-06 Park/unpark | SC-T4-09 | Standalone |
| SC-T4-08 Workflow specs | SC-T4-10 | Standalone (defer until T4 queue/ask) |
| SC-T4-09 Steering/refocus | SC-T4-11 | Standalone |
| SC-T5-04 Context recap | SC-T5-04 (§4) | Merged — pitch SC-T5-06 retired |
| SC-T6-04 Watchdog/heartbeat | SC-T6-07 | Standalone |
| SC-T6-05 Proof receipts | SC-T6-08 | Standalone, shared primitive |
| SC-T6-06 Scenario library | SC-T6-09 | Standalone |
| SC-T6-07 Agent images | SC-T6-10 | Standalone |
| SC-T7-05 ACP registry | SC-T7-06 | Standalone |
| SC-T8-05 Budget breaker | SC-T8-06 (§4) | Merged — pitch SC-T8-09 retired |
| SC-T8-06 A2A handoff | SC-T8-10 | Standalone, depends_on SC-T8-08 |
| SC-T8-07 Model divergence | SC-T8-11 | Standalone, feeds SC-T8-07 (§4) |

Retired pitch IDs (never reuse): SC-T1-06, SC-T4-08, SC-T5-06, SC-T8-09.
Collision check: every final standalone ID above is free in §§3–4; no two items share an ID.

#### Delivery-sequence insertions (owner to approve in §8)

SC-T4-07 `wait` (S) and SC-T8-11 divergence (S) are cheap early wins after T2; the
SC-T6-04 permission-queue slice gates any live `connect --exec` beyond stub seats;
SC-T3-07 worktree-per-seat before teams >1 seat edit one checkout; the SC-T8-06
circuit-breaker half lands together with Cost Envelopes accounting.

------------------------------------------------------------------------

## 5. Foundational requirement --- Event and Audit Ledger

This should be treated as a cross-cutting foundation, not merely a
dashboard feature.

### Required event lifecycle

`Mission → Assignment → Claim → Execution → Tool activity → Result → Verification → Approval → Closure`

### Event contract

``` yaml
event:
  event_id: "evt_<ulid>"
  event_type: "assignment.claimed"
  schema_version: 1
  occurred_at: "2026-01-01T00:00:00Z"
  recorded_at: "2026-01-01T00:00:00Z"
  project_id: "prj_<id>"
  mission_id: "mis_<id>"
  assignment_id: "asn_<id>"
  seat_id: "seat_<id>"
  actor_type: "seat"
  actor_id: "seat_<id>"
  correlation_id: "cor_<id>"
  causation_id: "evt_<parent>"
  idempotency_key: "..."
  outcome: "success"
  reason_code: null
  resource_refs: []
  payload_redacted: {}
```

### Requirements

-   Append-only logical history; corrections are new events, not silent
    rewrites.
-   Stable event IDs and schema versions.
-   Correlation and causation IDs across mission, assignment, tools and
    gateway calls.
-   Actor identity and project scope on every security-relevant event.
-   Redaction of secrets, tokens, private prompts and sensitive
    payloads.
-   Event ordering rules documented; do not assume distributed clocks
    provide perfect ordering.
-   Durable write before acknowledging critical transitions.
-   Transactional outbox pattern where a database write must reliably
    publish an event.
-   Retention and export policy.
-   Access-controlled audit queries.
-   Tamper-evidence appropriate to the threat model; hash chaining or
    signed checkpoints may be considered, but do not claim a ledger is
    immutable merely because the application does not expose update
    endpoints.

### Suggested stack

-   Python event contracts and producers.
-   Existing relational database as the durable source of truth.
-   Transactional outbox in the same database transaction as the state
    change.
-   Existing Redis/pub-sub only for low-latency notification, never as
    the only audit store.
-   Existing dashboard for event inspection.
-   pytest tests for ordering, duplicate delivery, redaction and
    persistence.

### Acceptance tests

-   Every critical state transition has a durable event.
-   A crash between database commit and event publication does not lose
    the event.
-   Duplicate delivery does not create duplicate logical effects.
-   Sensitive fields are redacted.
-   Audit history can reconstruct who did what, to which resource, under
    which project and policy.

------------------------------------------------------------------------

## 6. Register and governance improvements

Apply these improvements to the tier register only after owner approval.

### 6.1 Explicit dependencies

Each register item should include:

-   `depends_on`
-   `blocks`
-   `related_items`
-   required migrations/contracts
-   prerequisite security controls

Example:

-   SC-T3-05 Agent Recovery depends on durable task/assignment state,
    execution checkpoints, lease ownership and idempotent operation
    records.
-   SC-T4-05 Lease-Based Ownership supports SC-T3-05 recovery.
-   SC-T6-04 Approval Centre depends on policy enforcement and durable
    audit events.
-   SC-T6-05 Project Isolation is a prerequisite for safely scaling
    multi-project execution and community plugins.
-   SC-T8-05 Harness/Model Matching depends on a stable SabiRoute
    capability/catalog interface.
-   SC-T8-07 Routing Feedback depends on verified outcomes and
    authoritative SabiRoute usage telemetry.

### 6.2 Consistent status vocabulary

Use a controlled status set such as:

-   `PROPOSED`
-   `PLANNED`
-   `IN_PROGRESS`
-   `PARTIALLY_COMPLETE`
-   `IMPLEMENTED_UNVERIFIED`
-   `VERIFIED_COMPLETE`
-   `BLOCKED`
-   `DEFERRED`
-   `REJECTED`

Define evidence requirements for every status. Do not label a feature
complete because documentation or a UI control exists.

### 6.3 Product outcomes

Every tier and item should state the user outcome it enables, not just
the code artifact produced.

Examples:

-   "Owner can recover a team after a worker crash without duplicate
    side effects."
-   "A seat cannot access another project without an explicit grant."
-   "Owner can identify the cost and evidence behind every accepted
    deliverable."

### 6.4 Compatibility requirements

Every plugin/harness integration should declare:

-   SabiCrew API compatibility range.
-   Manifest/schema version.
-   Supported harness IDs and versions.
-   Required permissions.
-   Dependencies and runtime requirements.
-   Platform support.
-   Artifact integrity/signature information.
-   Upgrade and deprecation policy.

### 6.5 Observability requirements

Every team should expose traceable assignment, execution, cost, failure,
approval and verification history. Dashboard status must derive from
authoritative state, not decorative local state.

### 6.6 Complexity controls

Do not introduce a separate TUI, distributed scheduler, marketplace, new
database, new message broker or cloud control plane until a demonstrated
use case and measured limitation justify it.

------------------------------------------------------------------------

## 7. SabiCrew Intelligence Workforce --- strategic architecture

### Target workflow

Example user mission:

> Investigate a complicated Python concurrency issue, propose a fix,
> implement it and independently verify it.

SabiCrew should decompose this into stages:

1.  **Investigation:** reproduce the issue, inspect relevant code and
    identify likely causes.
2.  **Implementation:** propose and implement a scoped fix.
3.  **Independent review:** inspect the proposed change and challenge
    assumptions.
4.  **Verification:** run relevant tests, inspect regressions and
    collect evidence.
5.  **Closure:** assemble deliverables, cost/usage information and a
    completion receipt for owner review.

### Responsibility boundary

  -----------------------------------------------------------------------
  Component                           Responsibility
  ----------------------------------- -----------------------------------
  CHEF_P / project owner              Defines mission, constraints,
                                      approval policy and acceptance
                                      authority.

  SabiCrew orchestrator               Plans, delegates, coordinates,
                                      tracks, recovers and accounts for
                                      work.

  Research seat                       Investigates and produces sourced
                                      findings.

  Build seat                          Implements approved work.

  Review seat                         Independently reviews changes and
                                      evidence.

  Verification seat                   Runs tests and validates acceptance
                                      criteria.

  SabiRoute                           Owns capability discovery,
                                      model/provider routing, policy,
                                      fallback, caching, usage and
                                      routing telemetry.

  LiteLLM                             Executes provider requests through
                                      the configured gateway path.
  -----------------------------------------------------------------------

Seats are roles, not necessarily fixed models. One seat may use
different compatible harnesses or model routes over time, as determined
through SabiRoute.

### Integration contract

SabiCrew should communicate with SabiRoute through a documented,
versioned interface. It should request capabilities and submit
requirements, then consume the gateway's response and telemetry. It must
not directly connect to providers as a bypass around SabiRoute.

A gateway response should ideally expose attributable metadata such as:

-   request/correlation ID
-   route/model identifier
-   provider identifier where policy permits
-   usage counters
-   cost and currency when authoritative data is available
-   latency
-   fallback occurrence
-   finish/error status
-   policy or budget decision reference

The exact fields must be taken from the existing SabiRoute API and
telemetry contracts. Do not invent a new contract before inspecting
them.

------------------------------------------------------------------------

## 8. Recommended delivery sequence

This is a dependency-aware proposal, not an instruction to implement
every item immediately.

  ---------------------------------------------------------------------------
  Sequence                Workstream                  Reason
  ----------------------- --------------------------- -----------------------
  0                       Repository reconnaissance   Establish what exists
                          and status reconciliation   and avoid duplicate
                                                      work.

  1                       Event/audit foundation and  Needed for reliable
                          state contracts             accountability and
                                                      recovery.

  2                       Mission/task factory and    Establish durable work
                          lease ownership             ownership.

  3                       Pause/resume/cancellation   Make execution
                          and recovery                controllable and
                                                      resilient.

  4                       Approval centre and project Establish safety
                          isolation                   boundaries before
                                                      expanding autonomy.

  5                       Live activity feed          Expose authoritative
                                                      state to the owner.

  6                       Memory governance and       Improve continuity
                          knowledge handoff           without uncontrolled
                                                      context sharing.

  7                       Evaluation engine           Measure actual
                                                      outcomes.

  8                       SabiRoute harness/model     Use authoritative
                          integration and cost        gateway capabilities
                          envelopes                   and telemetry.

  9                       Evidence-driven feedback    Improve coordination
                          and cross-seat              based on verified
                          collaboration               outcomes.

  10                      Plugin trust, signing and   Prepare for broader
                          revocation                  distribution under a
                                                      defined threat model.
  ---------------------------------------------------------------------------

Some security controls must be implemented earlier than this table
suggests if the repository's current threat model requires them. Reorder
based on actual dependencies and risks.

------------------------------------------------------------------------

## 9. Technology and implementation policy

The following is a **provisional reference stack**, not a mandate to
replace the existing SabiRoute stack.

  -------------------------------------------------------------------------
  Layer                   Preferred direction       Rule
  ----------------------- ------------------------- -----------------------
  Backend language        Python                    Align with the existing
                                                    SabiRoute package and
                                                    supported Python range.

  Async execution         `asyncio`                 Use if consistent with
                                                    the current runtime.

  Contracts               Pydantic / existing       Reuse current
                          schema layer              validation conventions.

  Database                Existing relational       Do not add a second
                          database; PostgreSQL      system of record.
                          where already adopted     

  Migrations              Existing migration tool   Never hand-edit
                                                    production schema
                                                    outside the project's
                                                    migration process.

  Ephemeral coordination  Existing Redis, if        Do not use ephemeral
                          present                   pub/sub as the audit
                                                    source of truth.

  API                     Existing API framework    Do not introduce a
                                                    competing server
                                                    framework.

  Frontend                Existing dashboard stack  Reuse components and
                                                    design system.

  Frontend typing         TypeScript if already     Do not introduce a
                          used                      frontend rewrite for
                                                    these features.

  Artifact storage        Existing                  Preserve project access
                          filesystem/object storage boundaries.
                          abstraction               

  Git isolation           Git worktrees where       Never treat a worktree
                          appropriate               as a security sandbox
                                                    by itself.

  Execution isolation     Existing                  Select isolation
                          container/runtime         strength from threat
                          controls                  model.

  Secrets                 Existing secret           Never persist plaintext
                          manager/OS credential     credentials in mission
                          store                     records or logs.

  Testing                 pytest and current test   Add state-machine,
                          stack                     concurrency,
                                                    fault-injection and
                                                    security tests.

  Observability           Existing                  Propagate correlation
                          logging/metrics/tracing   IDs end to end.
                          stack                     

  Packaging               Existing Python           Keep dependencies
                          packaging/lock process    pinned and
                                                    reproducible.

  CI                      Existing CI workflows     Require tests,
                                                    lint/type checks and
                                                    migration validation.
  -------------------------------------------------------------------------

### Dependency introduction gate

Before adding any library or service, document:

1.  Which existing capability is insufficient.
2.  Why the proposed dependency is necessary.
3.  Operational and security implications.
4.  Maintenance and licensing implications.
5.  Alternatives considered.
6.  How it will be tested and upgraded.

Do not add Celery, Temporal, Kafka, RabbitMQ, a vector database, a new
frontend framework or a second database merely because they are common
in similar systems.

------------------------------------------------------------------------

## 10. Global engineering parameters and conventions

Use repository conventions when they already exist. Otherwise propose
and document defaults before implementation.

-   **Time:** UTC, timezone-aware RFC 3339 timestamps.
-   **Identifiers:** Existing repository standard; ULID is a proposed
    option for sortable event/mission IDs.
-   **Money:** Decimal/fixed-point arithmetic plus explicit ISO currency
    code.
-   **Durability:** Critical state changes persist before
    acknowledgement.
-   **Retries:** Bounded exponential backoff with jitter; idempotency
    and reconciliation required.
-   **Concurrency:** Explicit ownership/lease rules; no implicit shared
    writes.
-   **API contracts:** Versioned and validated; reject unknown critical
    enum values safely.
-   **Events:** Schema-versioned, correlated and redacted.
-   **Security:** Deny by default for cross-project and privileged
    access.
-   **Approvals:** Bound to exact action/resource/payload and expiry.
-   **Limits:** Configurable task fan-out, context size, artifact size,
    retries, runtime and budgets.
-   **Observability:** Correlation IDs across SabiCrew and SabiRoute
    requests.
-   **Privacy:** No secrets or unnecessary private prompt content in
    audit records.
-   **Compatibility:** Explicit plugin/harness/API version ranges.
-   **Testing:** Unit, integration, end-to-end, migration, concurrency,
    failure-recovery and access-control tests.

All numeric defaults in this proposal are initial design values.
Validate them against existing SabiRoute configuration, production
behaviour and measured workload before adopting them.

------------------------------------------------------------------------

## 11. Definition of Done --- applies to every capability

A capability may be marked `VERIFIED_COMPLETE` only when all applicable
items are satisfied:

1.  Requirement and scope documented.
2.  Existing architecture and dependencies reviewed.
3.  Schema/API/configuration changes documented.
4.  Migration included and tested where required.
5.  Authorization and failure behaviour implemented.
6.  Unit tests pass.
7.  Integration tests pass.
8.  End-to-end user journey demonstrated where applicable.
9.  Negative/security tests pass for sensitive capabilities.
10. Logs, metrics and audit evidence are available.
11. Documentation and examples are updated.
12. No known regression is hidden or waived silently.
13. Actual command output and test evidence are recorded.
14. Owner-facing outcome is demonstrated.
15. Register status and evidence references are reconciled.

If any requirement is missing, report the item as partially complete,
unverified or blocked. Never manufacture evidence.

------------------------------------------------------------------------

## 12. Master implementation prompt for a coding agent

The following prompt is intended to be supplied to a repository-aware
coding agent after the SabiRoute project is available.

### Role

You are the senior staff/principal engineer responsible for architecture
review and incremental implementation of SabiCrew within SabiRoute. You
must be repository-first, evidence-driven, security-conscious and
conservative about introducing dependencies.

### Objective

Assess and, only after explicit owner approval, implement the SabiCrew
capability proposals in this document. The goal is a reliable, secure
and verifiable AI workforce orchestration layer integrated with
SabiRoute's existing intelligence infrastructure.

### Mandatory operating procedure

**Phase A --- Read-only discovery**

-   Inspect the complete relevant repository.
-   Read the current SabiCrew tier register and related architecture/ADR
    documents.
-   Map existing functionality to every proposed item.
-   Identify duplicates, partial implementations, contradictions and
    missing prerequisites.
-   Confirm the actual languages, frameworks, databases, queues, APIs,
    UI stack and test tooling from repository evidence.
-   Produce a baseline report with exact file paths and test evidence.
-   Do not edit files in this phase.

**Phase B --- Architecture proposal**

For each proposed capability, provide:

-   Proposed register ID (check for collision).
-   User outcome and problem statement.
-   Existing implementation status.
-   Functional requirements and non-functional requirements.
-   Data models and state transitions.
-   API/CLI/UI contracts where relevant.
-   Configuration parameters, types, defaults, ranges and validation.
-   Authorization and threat model.
-   Dependencies and migration strategy.
-   Actual repository-compatible language and technology stack.
-   Test plan and measurable acceptance criteria.
-   Effort estimate and implementation risks.
-   Explicit out-of-scope items.

Identify which of the provisional stack recommendations in this document
should be changed to match the actual repository. Do not force the
repository to match this proposal.

**Phase C --- Owner review gate**

Present the architecture and proposed register additions. Wait for
CHEF_P's explicit approval before modifying the tier register or
implementing a capability. Approval of one item does not approve all
items.

**Phase D --- Incremental implementation**

For each approved slice:

1.  Create a small implementation plan.
2.  Confirm affected files and expected state diff.
3.  Implement the smallest complete vertical slice.
4.  Add/update tests before declaring completion.
5.  Run relevant lint, type, unit, integration and security tests.
6.  Inspect the final diff for unrelated changes, secrets and
    destructive behaviour.
7.  Update documentation.
8.  Report exact files changed and commands/results.
9.  Update register status only with evidence.
10. Stop and ask before any push, release, deployment, destructive
    migration or privileged external action.

### Hard constraints

-   Do not duplicate SabiRoute's model/provider routing or LiteLLM
    execution responsibilities.
-   Do not bypass SabiRoute to call model providers directly.
-   Do not add a new framework, queue, scheduler, database, vector store
    or service without an evidence-based decision.
-   Do not silently change public APIs or plugin contracts.
-   Do not weaken authentication, authorization, sandboxing or approval
    controls for convenience.
-   Do not store secrets in source, logs, events, checkpoints or
    generated reports.
-   Do not claim a sandbox is secure without a documented threat model
    and tests.
-   Do not claim exactly-once execution; use idempotency, leases,
    reconciliation and auditable outcomes to manage duplicate delivery
    and uncertain side effects.
-   Do not automatically change production routing based on evaluation
    feedback.
-   Do not mark a feature complete without the Definition of Done
    evidence.
-   Do not edit `SABICREW_TIER_REGISTER.md` until the owner approves the
    exact additions and wording.
-   Do not push or publish without explicit approval.

### Required deliverables

1.  `SABICREW_BASELINE_REVIEW.md` --- repository-backed current-state
    assessment.
2.  `SABICREW_CAPABILITY_PROPOSALS.md` --- deduplicated,
    dependency-aware proposal.
3.  `SABICREW_BUILD_PLAN.md` --- approved-scope implementation sequence.
4.  Architecture decision records for material design choices.
5.  Schemas/API contracts and migrations for approved features.
6.  Tests and captured evidence.
7.  Updated tier register only after explicit approval.

### Final reporting format

For every work session, report:

-   What was inspected.
-   What was changed (or explicitly state read-only).
-   Exact paths.
-   Decisions and rationale.
-   Tests actually run and results.
-   Remaining risks and blockers.
-   Register status recommendation.
-   Actions requiring owner approval.

**Begin with Phase A only. Do not implement anything until the read-only
baseline and architecture proposal have been reviewed and approved by
CHEF_P.**

------------------------------------------------------------------------

## 13. Owner decision record

No proposed item in this document is approved merely by being included
here.

The owner will decide:

-   Which capabilities enter the official tier register.
-   Whether proposed IDs should be changed.
-   Which items are high priority versus deferred.
-   Which numeric defaults should be adopted.
-   Which architecture choices are compatible with the actual
    repository.
-   When implementation is authorised.

**Guiding principle:**

> An agent is not valuable because it exists. It is valuable because it
> can be trusted with a responsibility, execute that responsibility,
> prove its outcome and account for its resources.

Accepted by: SabiRoute owner / Date: 2026-12-14 / Conditions: Capability-expansion spec ACCEPTED as the source of the 32 §8 register items; all 32 built and DONE on main; register updated accordingly; no separate build authorized beyond what shipped.