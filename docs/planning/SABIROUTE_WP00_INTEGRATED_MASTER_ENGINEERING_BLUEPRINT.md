# SabiRoute Integrated Master Engineering Blueprint

**Candidate:** `main` at `c961d9a3a70d5ab82a1c78ced8ed586f010cda33`
**Date:** 2026-12-28
**Mode:** investigation, remediation and implementation handoff

## 1. Architecture and current state

### 1.1 Critical request flow

```text
Client
  -> OpenAI/Anthropic/Responses protocol adapter
  -> Authentication and API-key identity
  -> Authorisation, budgets, rate limits and tool policy
  -> Capability filter
  -> Health filter
  -> Routing policy and measured scoring
  -> Bounded fallback
  -> LiteLLM execution
  -> Provider
  -> Settlement, telemetry, outcome and audit projection
```

SabiRoute owns authentication, policy, request classification, capability and
health eligibility, routing, deterministic fallback, budgets, rate limits,
governance and telemetry. LiteLLM owns provider transport and execution.

### 1.2 Trust boundaries

- API-key identity is `key_id + project_id + organisation/workspace/owner metadata`.
- Outcome, cache, memory and tool policy scope must derive from authenticated identity.
- Admin credentials are separate from client credentials.
- Provider credentials are environment/deployment configuration.
- PostgreSQL is durable account/usage/outcome state.
- Redis is optional/recoverable signal and rate-limit state.
- SQLite is supported only for explicitly supported integration/test/edge deployment modes.
- SabiCrew is outside this programme.

### 1.3 Persistence and state

- `sabiroute_request_usage`: one usage record per logical request, including key/project ownership.
- `sabiroute_route_decision`: normalized route decision records.
- `sabiroute_outcomes`: append-only outcome metadata.
- API-key, budget and wallet stores: PostgreSQL/SQLite-backed by the security store.
- Health cooldown: process-local plus Redis signals for observations; cooldown itself is deliberately not hydrated as durable health state.
- Audit, idempotency and in-memory cache state: contracts depend on implementation-specific persistence.

## 2. Finding reconciliation

### 2.1 Evidence status summary

| Family | Primary work packages | Findings investigated | Status |
|---|---|---:|---|
| A Routing/health/retry/streaming | WP-01 | 9 | Mostly source-tested; live streaming/provider matrix incomplete |
| B Tenant/outcomes/tools | WP-02 | 5 | S1 reproduced/corrected; S2 and tool-policy live matrix partially verified |
| C Security | WP-03/WP-06/WP-09 | 4 | SSRF/DNS and browser/audit controls remain open |
| D Dependencies/providers | WP-04 | 4 | LiteLLM skew and provider breadth remain open |
| E Persistence/recovery/concurrency | WP-05 | 5 | Migration suites pass; Redis recovery requires a live URL |
| F Billing/payment | WP-07 | 3 | External replay and sandbox evidence remain blocked |
| G Dashboard/docs/evidence | WP-09/WP-10 | 9 | Landing/SCIE fixes corrected; status drift remains |
| H ML/feature/owner/SabiCrew | WP-11/WP-12 | 4 | Owner/external items remain blocked |

### 2.2 Family A

| ID | Classification | Result | Acceptance |
|---|---|---|---|
| S3 | Confirmed defect, corrected | Client/auth/cancel/deadline failures no longer register provider health | 61 focused routing tests plus health matrix |
| S4 | Design decision required | 404 and missing-model behavior are currently fail-fast/undefined, no owner-approved fallback policy | owner decision plus 404/provider matrix |
| S9 | Confirmed defect, corrected | Failed attempts no longer contribute latency samples | success/failure ranking test plus admin latency test |
| RT-01 | Confirmed contract-preserving behavior | No fallback after stream commitment; provider interruption is terminal | stream interruption and usage tests |
| RT-02 | Confirmed, corrected contract | Cancellation/deadline excluded from provider health | cancellation/deadline matrix |
| Retry layering | Confirmed, corrected | LiteLLM deployment retry values set to zero in SabiRoute-owned configs | all deployment entries assert zero |
| Cooldown behavior | Partially verified | threshold/cooldown implementation exists; boundary/concurrency matrix incomplete | threshold, reset, expiry and concurrent request tests |
| Health persistence | Evidence gap | observations are Redis-restored; cooldown state is process-local | restart/multi-worker Redis test |
| Measured routing | Suspected/partially verified | weights and freshness exist; complete ranking matrix incomplete | success/failure/stale/minimum-sample ranking test |

### 2.3 Family B

| ID | Classification | Result | Acceptance |
|---|---|---|---|
| S1 | Confirmed defect, corrected | Outcome reads/writes/lists/queries/aggregates now scope to matching key/project usage ownership | 23 outcome tests plus cross-key two-key test |
| S2 | Suspected/partially verified | Existing tenant-key tests cover foreign tenant objects; caller-chosen project/cache/memory boundary needs final reproduction | cross-org/project/cache/memory matrix |
| Tool-policy fail-open | Partially verified | no policy means unrestricted; an empty allowlist denies; read/config failures deny | missing/empty/malformed/store-unavailable tests |
| MCP boundary | Evidence gap/shared boundary | MCP/tool firewall tests exist; hostile live boundary unproven | dedicated security matrix; SabiCrew work excluded |
| Tenant identity consistency | Suspected | key identity is used for cache/memory/tool policy, but outcome now joins usage ownership | end-to-end cross-identity trace |

### 2.4 Family C

| ID | Classification | Result | Acceptance |
|---|---|---|---|
| SEC-01 | Confirmed source gap / suspected defect | Literal link-local/private/metadata checks exist, but DNS resolution, rebinding and redirects are not connection-time validated | public/private/metadata/rebinding/IPv6/redirect tests |
| SEC-02 | Confirmed design limitation | Dashboard/admin credential is browser-session state | threat model and approved storage decision |
| SEC-03 | Confirmed design limitation | audit state is process-local and restart-limited | restart and optional durable implementation |
| Auth/admin policy | Suspected/partially verified | key/auth role suites pass; route inventory remains incomplete | method/path/role/unauthenticated/expired/malformed matrix |

### 2.5 Family D

| ID | Classification | Result | Acceptance |
|---|---|---|---|
| S5 LiteLLM mismatch | Confirmed defect | Compose is older than package; owner-approved pin required | clean install, lock and representative request |
| S8 vulnerability scan | Evidence gap | no fresh current scan in this run | dependency and container scan with disposition |
| PRO-01 provider breadth | Evidence gap | conformance/probe files exist; full live account matrix absent | current provider matrix and dates |
| Credential lifecycle | Owner-controlled/partially verified | validation/redaction exist; rotation evidence is operational | owner rotation record and redaction test |

### 2.6 Family E

| ID | Classification | Result | Acceptance |
|---|---|---|---|
| DB-01 | Evidence gap | migration/store suites pass locally; live Redis/PG recovery was not performed | PostgreSQL/Redis restart and connection-loss drill |
| DB-02 | Confirmed source behavior / not runtime-verified | incompatible schema logs and disables stores rather than process | readiness and route fail-close test |
| Process-local state | Partially verified | inventory and contracts exist; Redis restart test is environment-gated | state inventory and restart matrix |
| Migration behavior | Confirmed/partially verified | migration suites pass; advisory-lock/partial-failure live proof absent | disposable PG and SQLite migration drill |
| Concurrency/idempotency | Suspected/partially verified | suites exist, but race/concurrent-credit matrix is incomplete | duplicate request/webhook/concurrency tests |

### 2.7 Family F

| ID | Classification | Result | Acceptance |
|---|---|---|---|
| S6 Polar replay | Suspected | signature/idempotency code exists; timestamp-age/replay policy requires proof | stale/future/replay/idempotency tests |
| BILL-01 | Evidence gap | billing unit/route tests exist; sandbox/live evidence absent | no external payment claim without sandbox evidence |
| Paystack/Polar architecture | Confirmed design requirement | preserve Paystack Nigeria/NGN and Polar international/USD/FX quote rules | webhook, refund, ledger, rounding and replay suites |

### 2.8 Family G

| ID | Classification | Result | Acceptance |
|---|---|---|---|
| SS-01 | Corrected | SCIE-06 table now labels conservative UTF-8 byte upper bounds | evidence/document regression |
| SS-02 | Partially verified | exact evidence values require document/source consistency check | JSON/document consistency test |
| SS-04 | Corrected source behavior, live browser unverified | topology has a 720px scroll surface and 13px labels | browser/mobile viewport evidence |
| SS-05 | Corrected | skip link and semantic main added | accessibility test |
| SS-06 | Suspected source defect | JSON `scope_note` requires verification that the value is a string | JSON schema test |
| SS-07 | Evidence gap | stale status/footer text remains to reconcile | documentation consistency CI |
| PH-75 | Design conflict | Cloud control plane vs self-host hooks remain contradictory | owner decision |
| COMP-01 | Evidence gap | README/status docs require reconciliation against current SHA | source/status consistency check |
| Missing evidence | Evidence gap | backup, restore, clean machine and live evidence absent | dated evidence artifacts |

### 2.9 Family H

| ID | Classification | Result | Acceptance |
|---|---|---|---|
| ML/training | Blocked | `training_authorized=false`; no ML training or labels created | owner-authorized chronological dataset audit |
| Default-off features | Evidence gap | feature implementations exist but need separate correctness evidence | gated feature test matrix |
| Pentest/rotation | Owner-controlled | do not execute or imply completion | signed records and evidence |
| SabiCrew shared boundary | Excluded | only shared interfaces may be recorded | no implementation or test changes |

## 3. Work-package implementation plans

### WP-01 Routing, health, retry and streaming

- **Completed:** client/error health filtering; failed latency exclusion; LiteLLM retry suppression; post-byte stream contract preservation.
- **Remaining:** 404 policy, cooldown concurrency, complete measured-ranking and provider failure matrix.
- **Owner decision:** 404 fallback and post-byte fallback policy.
- **Primary files:** `api/completions.py`, `routing/health.py`, `routing/scoring.py`, config YAML files.

### WP-02 Tenant isolation, outcomes and tool policy

- **Completed:** outcome cross-key read/write/list/query/aggregate isolation by authenticated key and project.
- **Remaining:** project ownership trace, cache/memory, conversation, outcome usage, and tool-policy cross-tenant tests.
- **Acceptance:** no key can read, write or supersede another key's request/outcome.

### WP-03 Security boundaries

- Scope: DNS/rebinding, redirects, IPv4/IPv6, SSRF, MCP proxy and tool execution.
- Implementation: connection-time DNS validation or explicit operator-trust boundary, redirect revalidation and private/metadata tests.
- Blocker: threat-model decision and HTTP client integration.

### WP-04 Dependencies and providers

- Scope: LiteLLM pin, lock, image, provider conformance, credential lifecycle.
- Implementation: owner-approved supported version; current package/container scan; provider matrix.
- Blocker: owner pin and external credentials.

### WP-05 Persistence, recovery, migrations and concurrency

- Scope: PostgreSQL, Redis, SQLite, startup, migration, idempotency.
- Implementation: define fail-closed/readiness behavior and run disposable recovery/drill suites.
- Blocker: disposable services and database credentials.

### WP-06 Authentication, admin and audit

- Scope: client/admin auth, roles, OIDC, route inventory, key lifecycle and audit durability.
- Implementation: route-by-route dependency matrix and audit durability contract.
- Blocker: owner choice for process-local vs durable audit.

### WP-07 Billing and payment integrity

- Scope: Polar, Paystack, FX, ledger, refunds and idempotency.
- Implementation: replay/FX/rounding tests and shared accounting boundaries.
- Blocker: sandbox credentials and owner-approved financial rules.

### WP-08 Observability and audit

- Scope: telemetry, metrics, error categorisation, audit retention and monitoring.
- Implementation: durable or explicitly documented process-local contracts.
- Blocker: storage and retention decision.

### WP-09 Dashboard and frontend

- **Completed:** skip link, main landmark, topology scroll surface and static accessibility regressions.
- **Remaining:** live browser/mobile/keyboard evidence, session credential threat model.

### WP-10 Documentation and evidence

- **Completed:** SCIE-06 terminology correction and document/regression reconciliation.
- **Remaining:** status drift, Phase 75 authority, README/phase inventory and evidence citations.

### WP-11 Operational security and external acceptance

- Scope: scans, pen test, credential rotation, backup/restore and public deployment.
- Owner-controlled only; no operational credential or exposure action in this assignment.

### WP-12 Public scope and OSS v1 readiness

- Scope: release gate, compatibility claims, license, packaging, migration and owner approval.
- Blocker: unresolved tenant, SSRF, LiteLLM, billing, provider, recovery and public-exposure decisions.

## 2026-12-28 reconciliation

### Evidence resolved in this run

- `5506` tests passed and `11` skipped under the explicit SabiCrew exclusion.
- Outcome suites and billing/security focused suites pass: `67` tests passed.
- New outcome and Polar boundary regressions pass: `40` tests passed.
- `uv lock --check` passes.
- `uv sync --locked --group dev` passes.
- A clean dependency upgrade remediated `filelock 4.2.12` to `4.7.0`.
- Post-remediation Trivy reports no `filelock` or `semver` findings.

### The earlier code-4 and full-suite discrepancy

The first full-suite run collected `5534` tests and exited `1` with `16 failed,
5507 passed, 11 skipped`. The failures were explained by an environment
interference: `uv sync --locked --no-dev` removed pytest and OTel development
packages while the suite was running. The focused harness pin-drift failures
were also separate SabiCrew `2.1.358` versus `2.1.347` evidence.

After restoring dev dependencies and excluding only
`tests/test_harness_conformance_r2b.py`, the suite exited `0` with
`5506 passed, 11 skipped, 2 warnings`. This is not a full-suite result for
SabiCrew conformance.

### 2026-12-28 continuation

- `.gitignore` already protects `.env*`, `.pytest_cache/`, `.venv/`, and local
  cache directories; no credential value was read or modified.
- CI currently has no Gitleaks, Trivy, or dependency-vulnerability step.
- orjson provenance is `SabiRoute -> LiteLLM 1.110.2 -> orjson 3.12.0`.
- No direct orjson import was found in the installed LiteLLM Python source, but
  this is not evidence that the package or provider execution path cannot reach
  a serialization/normalization call.
- Trivy reports no fixed orjson release; incompatible replacement is deferred.
- Project ownership cannot be safely remediated without a project registry and
  accepted tenant/project semantics.

### Confirmed unresolved dependencies

- `orjson 3.12.0`: current LiteLLM transitive dependency; no fixed version is
  reported by Trivy. It remains an unresolved upstream-blocked dependency risk.
- Secret patterns: owner-controlled disposition is required for `.env`,
  `.env.backup`, pytest cache and the one named artifact.
- Tenant project ownership: no project registry exists in the inspected
  implementation, so a project-ownership rule would require a product decision
  and schema/API design rather than an invented key-creation check.
- SSRF/DNS/redirect: literal provider URL checks exist; connection-time DNS,
  rebinding and redirect policy remain external-hardening work.
- Live PostgreSQL/Redis, public browser/deployment, provider, billing, backup
  and penetration evidence remain unperformed.

## 4. Execution sequence

1. WP-01 policy decisions and complete provider/cooldown matrix.
2. WP-02 outcome/S2/project/tool-policy isolation.
3. WP-06 authentication/admin route inventory.
4. WP-03 SSRF/DNS/redirect hardening.
5. WP-05 persistence/recovery/concurrency.
6. WP-08 audit/telemetry durability.
7. WP-04 dependency/provider pin and conformance.
8. WP-07 billing integrity.
9. WP-09 live browser/accessibility verification.
10. WP-10/12 release documentation and scope decisions.
11. WP-11 owner-operated external controls.

Shared-file conflicts require one primary writer: outcome code, route decision code and API completion code must be batched separately rather than in parallel.

## 5. Configuration blueprint

The master configuration register remains [SABIROUTE_WP00_MASTER_CONFIG_PARAMETER_REGISTER.md](/Users/airm2/My%20ML%20Hub/SabiRoute/docs/planning/SABIROUTE_WP00_MASTER_CONFIG_PARAMETER_REGISTER.md). The source disposition addendum remains [SABIROUTE_WP00_CONFIGURATION_DISPOSITION_ADDENDUM.md](/Users/airm2/My%20ML%20Hub/SabiRoute/docs/planning/SABIROUTE_WP00_CONFIGURATION_DISPOSITION_ADDENDUM.md).

Critical unresolved settings:

- `litellm` package and Docker image versions.
- `SABIROUTE_REQUEST_DEADLINE_SECONDS`.
- `SABIROUTE_ALLOW_NON_LOOPBACK_BIND`.
- `context_intelligence.*`.
- `outcomes.enabled`.
- `billing.enabled`, Paystack/Polar credentials and FX source settings.
- `SABIROUTE_ADMIN_AUDIT`.
- tool-policy and project allowlists.
- Redis/PostgreSQL connection and readiness settings.

Secret values must remain unread and unreported. This blueprint records names and source-safe disposition only.

## 6. Verification plan

- Focused unit suites for each changed module.
- Cross-key and cross-project API tests.
- Mock-provider 400/401/403/404/422/429/500/timeout/cancel matrix.
- Pre-header/post-header stream interruption tests.
- PostgreSQL and Redis integration/recovery tests.
- Migration/rollback and incompatible-schema startup tests.
- Billing replay, stale timestamp and idempotency tests.
- SSRF rebinding/private/public/redirect/IPv6 tests.
- Dependency and container scans.
- Clean install/Compose startup.
- Browser mobile/keyboard/a11y evidence.
- Backup/restore and concurrent request drills.
- Full suite only after environment-specific gates are reported separately.

## 7. Current verified evidence

- Final full suite: 5518 passed, 11 skipped, 2 failures.
- Both remaining failures are excluded SabiCrew/Claude harness pin drift:
  - installed Claude Code binary reports `2.1.358`;
  - harness pin expects `2.1.347`.
- The initial broad run identified four failures. Two stale SabiRoute assertions
  were corrected and disappeared on rerun:
  - admin latency now excludes failed primary deployment;
  - adapter auth failures now leave health unregistered.
- Revalidation after correction: 43 tests passed across admin, adapter and outcome suites.
- Security review: no high-confidence exploitable vulnerability found in the reviewed current surfaces.
- Outcome key-lineage hardening: 25 outcome tests passed, including same-project key isolation and post-rotation access.
- Polar timestamp replay hardening: 31 adapter/route billing tests passed.
- Core security/key/header suites: 86 tests passed.
- Dependency remediation: 2026-12-28 Trivy initially found semver 3.1.2 (CVE-2026-140095), orjson 3.12.0 (CVE-2026-120506/CVE-2026-111182/CVE-2026-111186), and seven secret detections.
- `uv lock --upgrade-package semver` resolved semver 3.1.2 -> 3.2.2; the lock diff is limited to semver package metadata.
- `uv sync --locked` installed semver 3.2.2.
- Post-remediation Trivy: semver resolved; orjson and seven secret detections remain.
- orjson has no fixed version in Trivy; source search found no direct SabiRoute import. It remains a LiteLLM transitive dependency and requires upstream/exposure monitoring.
- Outcome isolation: 23 outcome tests passed including a two-key cross-access test.
- Tenant/auth/tool suites: 37 passed.
- Persistence/migration suites: 20 passed, 5 Redis tests skipped.
- `git diff --check` passed.
- The complete run was not rerun after correcting the two stale assertions.

## 8. Outstanding owner decisions

- 404 and missing-model fallback behavior.
- Post-byte streaming fallback behavior.
- LiteLLM supported package/image version.
- Durable audit requirement.
- Outcome enablement policy.
- Polar replay/timestamp policy.
- Billing FX and hosted pre-enablement.
- Phase 75 canonical scope.
- Public exposure and pentest/rotation operational work.
- ML training authorization remains false.
