# SabiRoute WP-00 - Formal Engineering Remediation Programme

**Candidate:** `main` at `c961d9a3a70d5ab82a1c78ced8ed586f010cda33`
**Date:** 2026-12-28
**Mode:** read-only planning and reconciliation
**Scope:** gateway and all included code outside SabiCrew
**SabiCrew status:** explicitly excluded from implementation, testing and remediation estimates

## 1. Source reconciliation

### Repository inputs inspected

- `OFFICIAL_SABIROUTE_ENGINEERING_TEAM_MOBILIZATION_ORDER.md`
- `docs/planning/APPROVALS.md`
- `docs/planning/README.md`
- `docs/planning/SCOPE_v1.md`
- `docs/planning/PHASE_MAP.md`
- `docs/planning/SABIROUTE_OSS_V1_ENGINEERING_BLUEPRINT.md`
- `docs/planning/SABIROUTE_OSS_V1_RELEASE_CHECKLIST.md`
- `docs/planning/SABIROUTE_FINDINGS_REGISTER.md`
- `docs/planning/SABIROUTE_INDEPENDENT_VALIDATION_REPORT.md`
- `docs/planning/SABIROUTE_OSS_V1_EVIDENCE_FIRST_RELEASE_INVENTORY.md`
- `docs/planning/SABIROUTE_WP00_MASTER_DEFECT_REGISTER.md`
- `docs/planning/SABIROUTE_WP00_MASTER_CONFIG_PARAMETER_REGISTER.md`
- `README.md`
- `PHASE_SWEEP_STATUS.md`
- source, tests and deployment files identified in this programme

### Claude/report inputs

The available Claude-style inputs are:

- The architectural onboarding report.
- The evidence-baseline additions and review report.
- The independent findings already reconciled into `SABIROUTE_FINDINGS_REGISTER.md`.
- The WP-00 defect and configuration registers already present in the worktree.

The separate three original Claude investigation reports named by the assignment are not present as a complete third-party source set in the supplied session or repository search. This programme therefore does not claim that the original reports were fully reconciled. All claims derived from the reports are tracked as historical/report-only until current source or runtime evidence is produced.

## 2. Repository baseline

At initial inspection:

- Branch: `main`
- HEAD: `c961d9a3a70d5ab82a1c78ced8ed586f010cda33`
- Remote tracking: `main...origin/main [ahead 1, behind 2]`
- Tracked baseline: `PHASE_SWEEP_00-77_STATUS.md` deleted
- Staged changes: none
- Extensive pre-existing untracked owner work: planning documents, artifacts, audit logs, frontend files and generated reports
- Protected credential files and values were not read
- No test suite or application was run
- No source code, tests or configuration was changed

The WP-00 defect and parameter registers were already present and remain untouched.

## 3. Authority and precedence

For this programme:

1. The owner and explicit owner decisions are authoritative.
2. Accepted ADR/FS documents are next.
3. `APPROVALS.md` records acceptance and owner closure.
4. `SCOPE_v1.md`, `BUILD_MAP.md` and `PHASE_MAP.md` govern accepted scope and sequencing.
5. The master defect register and evidence inventory are evidence tools, not approval documents.
6. Current source and reproducible runtime evidence supersede historical report wording.

The existing source is inconsistent on product status and Phase 75:

- `PHASE_SWEEP_STATUS.md:109` calls Phase 75 a "Cloud optimization control plane" with tenant policy, tenant isolation, savings analytics and quotas.
- `docs/planning/PHASE_MAP.md:174` calls it "Self-host control-plane hooks" with read-only status and no tenant/quota/org semantics.

The Phase 75 contradiction is unresolved and is a release/documentation blocker.

## A. Master Defect Register

Evidence classes:

- **CONFIRMED:** current source establishes the behavior.
- **REPRODUCED:** an isolated run demonstrated the behavior.
- **SUSPECTED:** source or report concern requiring reproduction.
- **HISTORICAL:** report or old run only.
- **DISPROVEN:** current evidence contradicts the claim.
- **UNVERIFIED:** no source or runtime conclusion yet.

The existing master defect register contains R-01 through R-04, S1 through S9, U-01 through U-09, D-01/D-02 and additional architecture findings. This programme does not overwrite it. The rows below reconcile additional report findings and source checks.

| ID | Finding | Classification | Severity | Affected files | Impact | Required correction | Required tests | Work package |
|---|---|---|---|---|---|---|---|---|
| S1 | Outcomes routes expose records across client identities | CONFIRMED by current source; NOT REPRODUCED | High | `src/sabiroute/api/outcomes.py:122-157`, `src/sabiroute/outcomes.py:350-398`, `src/sabiroute/security/store.py:265-290` | Cross-key/cross-project outcome disclosure and supersession risk | Add server-side tenant/project ownership to read/write/query or exclude outcomes from OSS v1 | Two-key and two-project API isolation tests | WP-02 |
| S2 | Tenant key creation accepts caller-supplied `project_id`; cache, memory and tool policy consume it | CONFIRMED by current source; NOT REPRODUCED | Critical where tenancy is enabled | `src/sabiroute/api/admin.py:134,1729-1778`, `src/sabiroute/api/completions.py:572-573,624-625,2046-2064`, `src/sabiroute/security/tool_policy.py:105-106` | Project collision can cross cache/memory/tool-policy boundaries | Validate project/workspace ownership server-side; derive all scopes from verified identity | Cross-org, cross-workspace and cross-project key/cache/memory/tool tests | WP-02 |
| S3 | Every engine failure, including client 4xx, enters provider health | CONFIRMED; reproduced only in memory in the report, not in this session | High | `src/sabiroute/api/completions.py:3578-3634`, `src/sabiroute/api/completion_helpers.py:58-68`, `src/sabiroute/routing/health.py:112-132` | Three client failures can cooldown a deployment for other callers | Separate client/config/auth/cancel classifications from provider/transport/server failures | 400/401/403/404/422/429/500/timeout/cancel health matrix | WP-01 |
| S4 | Missing model and known 404 do not enter fallback | CONFIRMED | Medium-High | `src/sabiroute/api/completions.py:1952-1960,3632-3634` | Missing-model request cannot use an alternate route | Owner selects fail-fast versus alternate-deployment behavior; implement and document | Unknown model and 404 deployment matrix | WP-01 |
| S5 | LiteLLM Compose/package version mismatch | CONFIRMED | Medium-High | `pyproject.toml:31`, `docker-compose.yml:8`, `uv.lock:1610` | Compose and package can execute different compatibility surfaces | Owner approves supported pin; align package, lock and image | Clean install, compose startup and representative request | WP-04 |
| S6 | Polar webhook lacks timestamp-age validation | SUSPECTED | High when billing is enabled | `src/sabiroute/billing/providers/polar.py:144-169` | Stale/future signed delivery could be processed; event-ID dedup limits replay | Define replay window and reject stale/future events | Signature, stale, future, replay and idempotency tests | WP-07 |
| S7 | Credential rotation and external penetration testing are incomplete | HISTORICAL/OWNER ACTION | High for public/cloud exposure | `SECURITY.md:9`, `docs/research/dashboard-synthesis-2026-12-21/CONSOLIDATED_OWNER_DECISION_REGISTER.md:268` | Operational exposure without owner evidence | Rotate per incident/credential policy; commission and close pen test | Rotation record and pen-test report | WP-11 |
| S8 | Dependency vulnerability scan lacks current triage | UNVERIFIED/HISTORICAL | Unknown until scanned | `pyproject.toml`, `uv.lock`, Docker/CI manifests | Public package may contain known vulnerable dependencies | Run current local scan and establish triage workflow | `uv`/container/dependency scan with severity disposition | WP-04 |
| S9 | Fast failures may lower latency percentile and improve measured ranking | SUSPECTED | Medium | `src/sabiroute/api/completions.py:3578-3590`, `src/sabiroute/routing/scoring.py` | Benchmark or routing can rank failed fast attempts as low-latency successes | Separate outcome and latency; exclude failed attempts or model them explicitly | Controlled success/failure ranking test | WP-01 |
| RT-01 | Streaming failure after first byte ends with 502/finish status and no fallback | CONFIRMED | High | `src/sabiroute/api/completions.py:3810-3935` | Client receives 200 headers, then stream termination; no second deployment | Define and implement before/after-first-byte contract and explain final status | Disconnect, deadline, provider-interruption, pre/post-byte tests | WP-01 |
| RT-02 | Client disconnect and deadline are excluded from provider health | CONFIRMED | Medium | `src/sabiroute/api/completions.py:3864-3868` | Correctly avoids client-induced cooldown | Preserve; add explicit regression tests | Client cancellation/deadline matrix | WP-01 |
| SS-01 | SCIE-06 proof calls byte lengths "tokens" | CORRECTED AND REGRESSION-TESTED | Medium documentation integrity | `docs/scie-06-developer-output-optimizer.md`, `src/sabiroute/context_intelligence/compression/base.py:37-46`, `tests/test_oss_landing_a11y_and_scie06_evidence.py` | Public evidence overstates measured token units | Label the estimate as a conservative UTF-8 byte upper bound | 27 landing/SCIE and legal-page tests pass | WP-10 |
| SS-02 | SCIE-06 evidence table disagrees with JSON | CONFIRMED | Medium documentation integrity | `docs/scie-06-developer-output-optimizer.md:195-200`, `artifacts/scie-06-e2e-2026-12-24/e2e-evidence.json:31-32,258-267` | Readers cannot reconcile evidence | Copy exact JSON values: 6582/6582 and 6649/6649 | Artifact-to-document consistency check | WP-10 |
| SS-03 | Deleted old sweep file remains uncommitted | CONFIRMED by worktree state | Medium release integrity | `PHASE_SWEEP_00-77_STATUS.md` | A fresh clone can retain duplicate status documents | Publication owner decides commit/preserve/deletion state; do not mutate now | Clean-clone status-doc check | Owner/WS-12 |
| SS-04 | Landing-page chart label size may collapse on phone | PARTIALLY CORRECTED; BROWSER VIEWPORT NOT RUN | Medium accessibility | `web/dashboard/landing.js:58-64`, `web/dashboard/landing.css:75-87`, `tests/test_oss_landing_a11y_and_scie06_evidence.py` | 11px SVG labels may become unreadable at viewport scale | Minimum 720px topology scroll surface and 13px labels | Static regression passes; live viewport check remains | WP-09 |
| SS-05 | Landing page lacks main and skip navigation | CORRECTED AND REGRESSION-TESTED | Medium accessibility | `web/dashboard/landing.html`, `web/dashboard/landing.css`, `tests/test_oss_landing_a11y_and_scie06_evidence.py` | Screen-reader and keyboard navigation boundary was weak | Added semantic `<main>` and a focus-visible skip link | 27 landing/SCIE and legal-page tests pass | WP-09 |
| SS-06 | SCIE-06 JSON scope note is represented as a one-item list | CONFIRMED | Low | `artifacts/scie-06-e2e-2026-12-24/run_e2e.py:143-146`, `e2e-evidence.json:15-17` | Schema consumers expect text and receive array | Remove trailing comma in JSON construction | JSON schema/type test | WP-10 |
| SS-07 | SCIE-06 sweep/footer wording and stale status need reconciliation | HISTORICAL/SUSPECTED | Low-Medium documentation | `PHASE_SWEEP_STATUS.md` footer | Status provenance is misleading | Replace stale footer and reconcile duplicate reports | Documentation consistency check | WP-10 |
| PH-75 | Phase 75 has conflicting tenant/quota claims | CONFIRMED documentation conflict | Medium-High | `PHASE_SWEEP_STATUS.md:109`, `docs/planning/PHASE_MAP.md:174` | Release status and product boundary are ambiguous | Owner determines canonical definition and update status source | Acceptance decision plus docs consistency check | Owner/WS-12 |
| HAR-01 | A harness seat can name an MCP server directly, bypassing the filtering proxy | SUSPECTED/shared-boundary | Medium | `src/sabiroute/harness/supervisor.py:1555-1565` | MCP filtering could be bypassed by active harness configuration | Record in SabiCrew boundary review; do not remediate SabiCrew implementation in this programme | Separate dedicated SabiCrew test later | Excluded |
| DB-01 | Migration, restart and recovery evidence is incomplete | UNVERIFIED | High | `src/sabiroute/migrate.py`, `src/sabiroute/security/store.py`, Compose migration service | Incompatible DB or Redis failure can affect availability | Define fail/disable/recovery matrix and execute fresh restart tests | PostgreSQL, Redis and SQLite recovery tests | WP-05 |
| DB-02 | Startup incompatible schema disables stores rather than process | CONFIRMED source; NOT RUNTIME-VERIFIED | Medium | `src/sabiroute/main.py:242-262` | Database error is logged without secrets, but degraded service may accept unexpectedly | Verify readiness and route fail-open/fail-close behavior | Schema mismatch startup tests | WP-05 |
| SEC-01 | SSRF validation does not resolve DNS names | CONFIRMED source; SUSPECTED runtime risk | High where configurable URLs are accepted | `src/sabiroute/config/models.py:60-182` | Public DNS name can later resolve to private/link-local network | Resolve and pin/revalidate safely or document explicit operator trust boundary | DNS rebinding/private-resolution test | WP-03 |
| SEC-02 | Admin key is retained in browser `sessionStorage` | CONFIRMED | Medium | `web/dashboard/dashboard.js:268` | Browser theft/XSS can expose admin credential | Threat-model and decide if key storage can move to memory or HTTP-only auth model | Browser security/XSS tests | WP-09 |
| SEC-03 | Audit trails are process memory and are lost on restart | CONFIRMED | Medium | `src/sabiroute/security/audit.py:115-127`, `key_audit.py:65` | No durable compliance audit record | Define retention/durability requirement and optional durable implementation | Restart plus audit retention tests | WP-08 |
| BILL-01 | Billing/tenant flags are off; external payment evidence remains absent | CONFIRMED source/HISTORICAL evidence | High for hosted/billing release | `src/sabiroute/config/models.py:1057-1078,1191-1200`, `src/sabiroute/main.py:563-581` | Live financial correctness is not established | Keep excluded from OSS core until pre-enablement gates pass | Paystack/Polar sandbox and ledger replay tests | WP-07 |
| PRO-01 | Provider support breadth is incomplete | HISTORICAL/UNVERIFIED | High for provider claims | `docs/providers.md`, `src/sabiroute/providers/conformance_runner.py` | Unsupported providers may be advertised | Build current conformance matrix and provider account evidence | Controlled provider harness | WP-04 |
| COMP-01 | Dashboard release status, suite counts and status documents are historically inconsistent | CONFIRMED | Medium | `README.md`, `CLAUDE.md`, `PHASE_SWEEP_STATUS.md`, `docs/planning/PHASE_MAP.md` | Users receive contradictory release claims | Establish one status authority and citation rule | Documentation consistency CI check | WP-10 |

### Defect count orientation

The existing unmodified master defect register contains 36 baseline entries plus the work package and status findings in the historical documents. The source reconciliation finds many of those entries as duplicated concepts rather than independent defects. No definitive total should replace this table until each candidate has:

- a reproducible procedure,
- a current-revision source reference,
- an automated or documented reason for no automation,
- an accepted closure criterion.

## B. OSS v1 Release Requirements Register

| Requirement | Measurable pass condition | Evidence artifact | Status |
|---|---|---|---|
| One gateway request lifecycle | OpenAI, Anthropic and documented protocols pass shared auth/admission/routing/fallback/settlement tests | Targeted integration suite and execution log | PARTIALLY VERIFIED |
| Authentication | All exposed sensitive routes require the documented role/key; denial is tested | Route inventory and auth test report | NOT PROVEN |
| Tenant isolation | Cross-org/workspace/project key, cache, memory, outcome and tool-policy access is denied | Two-identity integration test report | BLOCKED |
| Outcome isolation | No key can read or modify another identity's outcome records | Outcome isolation tests | BLOCKED |
| Provider health correctness | 4xx/401/403/429 policy and provider 5xx/timeout/network policy are separate | Mock-provider health/cooldown matrix | BLOCKED |
| Streaming correctness | Before/after byte behavior, 499/502/503 and no/yes fallback are deterministic | Streaming cancellation and interruption tests | BLOCKED |
| LiteLLM compatibility | One approved package/lock/image version; clean install and representative API run | Version manifest and clean-container log | BLOCKED |
| PostgreSQL recovery | Migration, restart, incompatible schema and recovery behavior pass | Disposable PG integration log | UNVERIFIED |
| Redis recovery | Signal and rate-limit degradation/recovery do not fail closed incorrectly | Disposable Redis integration log | UNVERIFIED |
| Provider support | Every advertised provider has current conformance and live state evidence | Provider conformance matrix | UNVERIFIED |
| Billing integrity | Signature, replay, age, idempotency, FX, ledger and refund behavior are proven | Billing sandbox test report | DEFERRED/UNVERIFIED |
| SSRF/security | DNS rebinding, metadata, private and public URL cases are tested | Security test report | BLOCKED |
| Dependency security | Vulnerabilities are scanned, classified and accepted/remediated | Scan and triage artifact | UNVERIFIED |
| Container security | Application/container image is scanned and deployed without secrets | Container scan and clean install log | UNVERIFIED |
| Backup and restore | Timed restore from realistic data and migration state succeeds | Backup/restore drill record | UNVERIFIED |
| Monitoring and audit | Alerts, health, usage, error and durable audit requirements are demonstrated | Operational runbook and evidence | UNVERIFIED |
| CI | All required test/lint/type/build steps run on the canonical revision | CI run linked to candidate SHA | UNVERIFIED |
| Documentation | README, install, config, security, compatibility and status docs agree with source | Reconciled docs + link/check result | BLOCKED |
| Packaging/licensing | License, changelog/version procedure and release artifact are complete | Release checklist and artifact digest | BLOCKED |
| Owner approvals | Pen test, credential rotation, public exposure and OSS scope are explicitly recorded | Acceptance records | OWNER DECISION |

## C. Remediation Work Package Plan

### WP-01 - Routing, health and streaming correctness

- Scope: S3/S4/S9/RT-01/RT-02.
- Components: `api/completions.py`, `completion_helpers.py`, `routing/health.py`, `routing/scoring.py`.
- Prerequisites: owner decisions on 404 and stream-fallback behavior.
- Implementation: classify failures before health updates; preserve cancellation/deadline exclusions; separate failed latency from successful latency; define stream completion contract.
- Tests: unit, mock-provider, streamed-success, streamed-interruption, client-cancel and deadline matrix.
- Acceptance: 4xx does not cooldown; provider failures retain policy; no fallback promise after bytes unless implemented and documented; benchmark cannot treat failures as fast success.
- Evidence: controlled test log and two-identity-independent deployment matrix.

### WP-02 - Tenant, project, outcome and tool policy isolation

- Scope: S1/S2 and related cache/memory/tool-policy risk.
- Components: tenant identity resolution, API-key creation, cache, memory, outcomes and tool policy.
- Prerequisites: owner decision on whether project ownership is server-derived and whether outcomes ship.
- Implementation: migration/schema fields if required; server ownership checks; all read/write/cache/memory/outcome keys derive from verified identity.
- Tests: cross-org, workspace, project and key two-identity tests.
- Acceptance: no cross-identity read/write or cache/memory/tool-policy effect.
- Evidence: migration plus targeted API and database run.

### WP-03 - Security boundary hardening

- Scope: SSRF/DNS and relevant auth/admin route verification.
- Components: URL validation, HTTP clients, outbound webhooks, tool/MCP boundaries.
- Prerequisites: threat-model acceptance.
- Implementation: DNS resolution/revalidation or documented no-DNS trust boundary; route inventory and explicit auth dependencies.
- Tests: rebinding, private/public/metadata/DNS, admin/client route matrix.
- Acceptance: no untrusted name or route bypasses the approved boundary.

### WP-04 - Dependency and LiteLLM alignment

- Scope: S5/S8/PRO-01.
- Components: `pyproject.toml`, `uv.lock`, Docker/Compose, provider manifests.
- Prerequisites: owner-approved LiteLLM version and provider support list.
- Implementation: align and pin the supported engine; run dependency and image triage.
- Tests: clean install, compose startup, provider conformance matrix.
- Acceptance: one supported version across package/lock/image and no unresolved critical dependency finding.

### WP-05 - Persistence, migration and recovery

- Scope: DB-01/DB-02 and Redis/PostgreSQL recovery.
- Components: migration, key store, usage store, Redis signal store and startup.
- Prerequisites: disposal infrastructure and accepted degradation policy.
- Implementation: document and test startup, restart and recovery behavior.
- Tests: fresh PG/Redis/SQLite run, incompatible schema, stop/start and restore drill.
- Acceptance: no silent data loss or unadvertised fail-open behavior.

### WP-06 - Authentication, admin and audit security

- Scope: route inventory, key lifecycle, admin roles, audit durability and secret handling.
- Components: auth, admin API, audit, key store, dashboard.
- Implementation: complete route matrix and close default/admin gaps.
- Tests: unauthenticated/role/cross-key route tests.
- Acceptance: every sensitive route has an explicit allow/deny result and no secret appears in logs or responses.

### WP-07 - Billing, payment and webhook integrity

- Scope: S6/BILL-01.
- Components: Polar, Paystack, FX, wallet and checkout.
- Prerequisites: owner pre-enablement gate and sandbox credentials.
- Implementation: webhook age/replay policy, idempotency and replay/ledger hardening.
- Tests: signature, stale/future timestamp, duplicate event, amount/currency mismatch and refund tests.
- Acceptance: no duplicate or stale financial credit.

### WP-08 - Observability and audit durability

- Scope: SEC-03 and telemetry/audit behavior.
- Components: monitoring, metrics, webhooks, audit middleware and storage.
- Implementation: classify durable versus process-memory state and add accepted operational controls.
- Tests: restart, retention, delivery failure and alert tests.
- Acceptance: operational claims distinguish live, memory and durable evidence.

### WP-09 - Dashboard, portal and frontend correctness

- Scope: SS-04/SS-05/SEC-02 and landing/documentation UI.
- Components: landing, dashboard, portal and static serving.
- Prerequisites: legal text and public exposure decisions.
- Implementation: responsive chart, semantic main/skip link, credential storage threat-model fix if approved.
- Tests: viewport, keyboard, accessibility tree, XSS/session-storage and route-auth tests.
- Acceptance: no critical accessibility or credential-storage defect remains.

### WP-10 - Documentation and evidence integrity

- Scope: SS-01/02/06/07/COMP-01/D-01/D-02/Phase 75.
- Components: README, sweep, phase map, approvals, SCIE docs and evidence JSON.
- Implementation: reconcile terminology, exact evidence values and status authority.
- Tests: links, JSON/schema, exact value and status consistency checks.
- Acceptance: no historical run is presented as current and one status source is canonical.

### WP-11 - Operational security and external acceptance

- Scope: S7 and production release gates.
- Components: credentials, rotations, pen test, backup, monitoring and public exposure.
- Implementation: owner executes or records external controls.
- Acceptance: rotation and pen-test artifacts exist and public exposure is explicitly approved.

### WP-12 - Public scope and release authority

- Scope: Phase 75 and OSS/Cloud/SCIE/harness boundaries.
- Components: planning authority and scope registers.
- Prerequisites: owner decisions.
- Acceptance: one product boundary and status definition for each phase.

## D. Evidence and Validation Matrix

| Claim | Unit test | Integration test | Live/evidence condition |
|---|---|---|---|
| 4xx does not damage health | Health failure-category tests | Mock provider 400/401/403/404/422/429/500 matrix | Gateway + LiteLLM + mock/provider result |
| Outcome isolation | Store functions | Two API keys/projects | Two-identity database/API run |
| Tenant isolation | Identity and project resolution | Cross-org/workspace/project admin and chat | Session and API run |
| Stream fallback contract | Streaming state machine | Pre/post-byte provider interruption | Real ASGI + mock/SSE provider |
| LiteLLM alignment | Import/version test | Clean container request | One image/package/lock manifest |
| Migration recovery | Schema contract | Disposable PostgreSQL fresh/migrate/restart | Recovery log |
| Redis degradation | Signal/rate-limit unit tests | Redis stop/start | Process and request behavior log |
| Billing replay | Signature/idempotency unit tests | Polar/Paystack sandbox | No live money |
| Dependency safety | Pin/lock tests | Scan and container scan | Dated triage report |
| SSRF/DNS | Literal URL and host tests | DNS rebinding/private resolution | Controlled network test |
| Dashboard accessibility | DOM/JS/static tests | Headless viewport | Accessibility tree or screen-reader substitute |
| SCIE evidence | Unit and JSON contract tests | Captured local output | Exact JSON/document values |
| Clean install | Package metadata | Disposable container/host | Public docs-only install log |
| Backup and restore | Store/migration unit tests | Real PG/Redis restore | Timestamped restore drill |

Historical suite figures are not reuseable as proof for `c961d9a3`. The current revision must receive a fresh, scoped run.

## E. Scope and Exclusion Register

| Area | Disposition for WP-00 |
|---|---|
| Gateway/API | Included |
| OpenAI/Anthropic/OpenAI-compatible protocols | Included |
| Auth/authorization/tenancy | Included |
| Routing/health/retries/fallback/streaming | Included |
| Providers/adapters | Included |
| PostgreSQL/Redis/SQLite | Included |
| Outcomes/cache/memory/idempotency | Included |
| SCIE/context intelligence | Included, verify each feature boundary |
| Billing/wallet/Paystack/Polar/FX | Included for remediation, hosted-only enablement remains gated |
| Dashboard/admin/frontend | Included |
| Deployment/Docker/Compose/CI | Included |
| Documentation/versioning | Included |
| SabiCrew/harness implementation | Explicitly excluded |
| Harness shared-boundary dependency | Record only; no implementation or test remediation here |
| Hosted SabiRoute Cloud | Deferred from OSS shipping scope unless separately approved |
| ML routing training | Deferred; training remains blocked |
| Public billing/payment release | Deferred until owner and financial gates pass |

## F. Unresolved owner decisions

1. Is streaming fallback allowed after the first byte, or must fallback stop before/after a published boundary?
2. Is missing/404 model behavior fail-fast or alternate-deployment fallback?
3. Must tenant and outcome isolation ship before OSS distribution even while tenancy/outcomes are off by default?
4. Does `project_id` belong exclusively to an organization/workspace, and is it caller-supplied or server-generated?
5. Which LiteLLM package/lock/Docker version is the supported baseline?
6. Which status document is authoritative for Phase 75 and for OSS v1 status?
7. What are the Polar timestamp-age, Paystack replay and live-money pre-enablement rules?
8. Is public credential rotation complete and can an external penetration test be commissioned?
9. Is the dashboard legal/landing surface in scope for public OSS v1?
10. Is SabiCrew present in the distributed package only as an excluded separate plane?

## 4. Recommended sequence

1. **WP-02** and **WP-01**: owner decisions, isolation and routing behavior.
2. **WP-03** and **WP-06**: auth and security route closure.
3. **WP-04**: LiteLLM/dependency alignment.
4. **WP-05** and **WP-08**: migration, recovery and observable state.
5. **WP-07**: billing integrity only after explicit pre-enablement decisions.
6. **WP-09** and **WP-10**: frontend/accessibility and evidence reconciliation.
7. **WP-11** and **WP-12**: operational and owner release acceptance.

No implementation has been authorized by this programme. The implementation agent must receive accepted work packages and owner decisions separately.
