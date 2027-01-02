# SabiRoute Master Security Register

**Document:** `SABIROUTE_MASTER_SECURITY_REGISTER.md`
**Project:** SabiRoute
**Purpose:** Canonical security findings, risk, evidence, remediation, owner decisions and verification register
**Register status:** Consolidated investigation record; not a declaration that all findings are resolved
**Last consolidated investigation date:** 2026-12-30
**Implementation direction:** Security and defect investigation/remediation continue. OSS v1 implementation remains NOT AUTHORIZED.

---

## 1. Purpose and authority

This document is the canonical security register for SabiRoute.

It consolidates security findings from:
- Security audit findings SEC-A1 through SEC-A14.
- WP-00 defect reconstruction and evidence inventory.
- Dependency and container investigations.
- Authentication and tenant-isolation investigations.
- SSRF and outbound connection investigations.
- CI, workflow and supply-chain reviews.
- Durable idempotency and queue-replay investigations.
- S4-D1, S4-D2 and S4R remediation and independent-review evidence.
- Owner decisions affecting replay, quarantine, evidence preservation and activation.

The register is intended to preserve:
1. Every established security finding ID.
2. Original finding meaning and provenance.
3. The evidence supporting the finding.
4. Remediation already performed.
5. What has and has not been verified.
6. Residual risk and unresolved design decisions.
7. The work package responsible for further investigation or remediation.

This document must not be treated as proof that a finding is fixed merely because code changed or a test passed.

### 1.1 Security register authority

The register records security findings and their security implications. The broader defect master register records the complete engineering history, including reliability, packaging, documentation, test and release defects.

Where a finding appears in both registers:
- Preserve its original canonical ID.
- Use cross-references instead of creating duplicate root-cause findings.
- Keep the security-specific status here.
- Keep the complete remediation chronology and file/test inventory in the defect master.

### 1.2 Status vocabulary

| Status | Meaning |
|---|---|
| OPEN | Finding is established and has no accepted complete remediation. |
| PARTIAL | Some mitigation or remediation exists, but material risk remains. |
| FIXED — VERIFY | A code or configuration change was made; required independent or runtime verification remains. |
| FIXED — VERIFIED | Required verification has passed within the explicitly stated scope. |
| DESIGN DECISION | The issue requires an owner-approved policy or architecture decision before implementation or closure. |
| OWNER ACTION | A decision, approval, credential operation or operational action belongs to the owner. |
| EVIDENCE GAP | Available evidence is insufficient to establish the actual behaviour or closure. |
| BLOCKED | Verification or remediation cannot safely proceed until a stated prerequisite is met. |
| ACCEPTED RISK | The owner explicitly accepts the documented residual risk. This must not be inferred from silence. |
| NOT APPLICABLE | The finding is demonstrably outside the applicable system or scope. |

### 1.3 Evidence vocabulary

| Evidence label | Meaning |
|---|---|
| SOURCE-CONFIRMED | Established through source, configuration or manifest inspection. |
| TEST-CONFIRMED | Reproduced or verified through a controlled test. |
| RUNTIME-CONFIRMED | Observed in a running, explicitly described environment. |
| SCAN-REPORTED | Reported by a scanner; applicability and exploitability may still require analysis. |
| HISTORICAL | Evidence belongs to an earlier snapshot and must not be represented as current. |
| PARTIAL | Evidence covers only part of the finding or a limited test environment. |
| NOT REPRODUCED | The stated test did not reproduce the issue within its scope; this is not proof that the issue cannot occur. |
| NOT TESTED | No relevant test or runtime validation has been performed. |

### 1.4 Severity and release impact

Severity and release impact are separate.

- **Critical:** severe compromise or systemic exposure with credible impact.
- **High:** material security or integrity risk requiring priority remediation.
- **Medium:** meaningful risk requiring remediation or an explicit control.
- **Low:** limited direct impact, but still requiring a documented decision or control.
- **Informational:** documentation, visibility or assurance gap without an established direct exploit path.

Release impact must be assessed separately. A Medium issue can still block a particular release or deployment if it violates a mandatory security control.

---

## 2. Executive security position

SabiRoute has undergone meaningful security remediation and controlled verification, particularly in tenant ownership, PostgreSQL-backed idempotency and queue replay containment.

However, the consolidated evidence does **not** establish that the entire security posture is complete.

The principal remaining security concerns are:

1. Public SabiChat registration and the exposure of product surfaces that may not belong in the core gateway.
2. Default mounting of deferred routers and MCP functionality.
3. CI security scanning and workflow hardening.
4. SSRF, DNS rebinding and redirect handling.
5. Provider authentication failure classification and retry/cooldown policy.
6. Shared-inference administrative control-surface authorization.
7. Mutable image references and container supply-chain assurance.
8. Historical credential-shaped values and secret-scan findings.
9. Durable idempotency, queue provenance, replay authority and evidence integrity.
10. Route-by-route authentication and authorization completeness.
11. CORS and browser-origin assumptions.
12. Package, licence and release-boundary issues that can create security and governance exposure.

### 2.1 Current security posture

| Area | Current position |
|---|---|
| Tenant project ownership | Significant server-side ownership remediation performed; PostgreSQL-backed HTTP isolation and Redis/cache recovery tests provide scoped evidence. |
| Tenant isolation | Strong controlled evidence exists for tested HTTP, PostgreSQL and Redis paths. External MCP/tool execution and some conversation paths remain outside the verified scope. |
| Durable idempotency | Implementation exists; activation remains gated. Do not treat code implementation as production activation. |
| Queue replay | Multiple guard layers and PostgreSQL replay authority have been implemented and tested. Historical provenance, SQLite mutation and external evidence concerns remain. |
| Unknown provider outcomes | S4R-BV evidence confirms a tested timeout remains unknown/REPLAYING rather than automatically returning to PENDING. Further response-loss and recovery testing remains. |
| CI security scanning | Missing security gates remain an established finding. |
| Workflow security | Privileged workflow permissions and third-party action pinning require remediation. |
| SSRF | Existing finding remains; complete route-by-route and network-boundary assurance is not established here. |
| Dependency/container security | Multiple historical and candidate scans exist. Results must be tied to exact image digest and package inventory. |
| Secret hygiene | Historical secret-scan matches exist; no values were exposed or rotated as part of the described investigations. |
| CORS | Documentation and testing assumptions remain incomplete. |
| OSS v1 | Implementation GO was rejected. No implementation should proceed without a new explicit owner decision. |

---

## 3. Canonical security finding index

| ID | Finding | Severity | Current status | Primary work package / cross-reference |
|---|---|---:|---|---|
| INV-01 / SEC-A1 | Public SabiChat registration | High | OPEN / verification required | SEC-A1 |
| INV-02 / SEC-A2 | Deferred routers mounted by default | Medium–High | OPEN | SEC-A2 |
| INV-03 / SEC-A3 | MCP mounted by default | Medium–High | OPEN | SEC-A3 |
| TRV-2 / DEP-01A–D / SEC-A4 / A4b | LiteLLM/orjson dependency and vulnerability findings | High historical supply-chain concern | PARTIAL / verify current image | WP-02A series |
| SEC-SECRET-CI / SEC-A5 | Missing CI security scans | High | OPEN | WP-11 |
| INV-04 / SEC-A6 | MCP plugin licence conflict | Medium | OPEN / governance remediation required | INV-04 |
| SEC-A7 | GitHub workflow permissions and third-party action pinning | Medium | OPEN | WP-11 |
| SEC-A8 | Provider authentication failures retried without appropriate cooldown | Medium | DESIGN DECISION / OPEN | WP-01 |
| SEC-A9 | Shared-inference control surface | Low | OWNER ACTION / DESIGN DECISION | WP-06 / WP-12 |
| U-07 / SEC-1 / SEC-SSRF-CONNECT / SEC-A10 | SSRF, DNS rebinding and redirect handling | High | OPEN / verification required | WP-SSRF |
| IDEM-06R-04 / SEC-A11 | Provider status-bearing errors misclassified as confirmed non-execution | High | FIXED — VERIFY / PARTIAL | WP-IDEM-06R |
| TRV-3 / SEC-A12 | Credential-shaped local values and historical secret-scan matches | High control concern | OWNER ACTION / PARTIAL | WP-00 / secret hygiene |
| SEC-A13 | Mutable container and service image tags | Medium | OPEN | WP-04 / WP-11 |
| SEC-A14 | CORS/browser security assumptions | Low | OPEN | WP-09 / WP-10 |
| S4-D2-04 | Admin scope/provenance mutation authority | High | CONTAINED / INDEPENDENT RE-REVIEW ACCEPTED WITH CONDITIONS / OWNER FINAL ACCEPTANCE AND LONG-TERM PROVENANCE OPEN | WP-IDEM-07A-S2 |
| S4-D2-05 | Real provider response-loss evidence | High | REAL PROVIDER RESPONSE-LOSS EVIDENCE CAPTURED / SELECTED PG-PROCESS INTEGRATION VERIFIED / OTHER INTEGRATION GAPS OPEN | Provider boundary |
| S4R-01 | Low-level queue admission provenance can be forged or mutated | High | CONTAINED FOR ADMIN REPLAY / INDEPENDENT RE-REVIEW ACCEPTED WITH CONDITIONS / OWNER FINAL ACCEPTANCE AND PERSISTED ORIGIN TRUST OPEN | WP-IDEM-07A-S4R-A |
| S4R-02 | Ordinary replay lacks PostgreSQL authority check | High | FIXED — VERIFY | WP-IDEM-07A-S4R-B |
| S4R-03 | Drain uses a stale/synthetic queue record after transaction release | High | FIXED — VERIFY | WP-IDEM-07A-S4R-B |
| S4R-04 | Ambiguous EngineError outcomes can be requeued | High | FIXED — VERIFY / PARTIAL | WP-IDEM-07A-S4R-B |
| S4R-05 | Public scheduler accepts arbitrary executor | High | FIXED — VERIFY | WP-IDEM-07A-S4R-B |
| S4R-06 | Resume race | Medium | PARTIAL | WP-IDEM-07A-S4R |
| S4R-07 | Purge/drain race and evidence lifecycle | Medium | PARTIAL | WP-IDEM-07A-S4R |
| S4R-08 | Missing PostgreSQL/Redis/process/provider response-loss evidence | High assurance gap | PARTIAL — SELECTED PG/MULTIPROCESS AND REDIS-SERVICE TESTS VERIFIED / COMPLETE QUEUE-RECOVERY EVIDENCE OPEN | WP-IDEM-07A-S4R |
| S4R-09 | Replay marker/authority hardening | High | FIXED — VERIFY | WP-IDEM-07A-S4R-BV |

**ID collision rule:** `INV-04` is the MCP plugin proprietary-versus-MIT licence conflict. It must not be reassigned to orjson. The historical orjson vulnerability evidence belongs under `TRV-2 / DEP-01A–D`, with SEC-A4/A4b as audit cross-references.

---

## 4. Detailed findings

### 4.1 INV-01 / SEC-A1 — Public SabiChat registration

**Severity:** High
**Status:** OPEN / current exposure verification required
**Evidence:** Source/audit finding; exact current runtime exposure not established by the available investigation summary.

**Finding**

A public SabiChat registration surface was identified. A publicly reachable registration path can create an account or access foothold beyond the intended gateway administration boundary if registration is not explicitly controlled.

**Security concerns**
- Unintended public account creation.
- Unclear relationship between SabiChat identity and SabiRoute gateway identity.
- Potential access to application surfaces not intended for public deployment.
- Risk of treating a product/demo interface as an acceptable public authentication boundary.

**Required investigation**
1. Identify every registration route and its router mounting path.
2. Establish whether registration is enabled by default.
3. Verify whether registration is available in local, self-hosted and cloud deployment profiles.
4. Verify authorization and account activation requirements.
5. Establish whether registration can create privileged or tenant-bearing identities.
6. Verify rate limiting, abuse controls and audit logging.
7. Confirm the default exposure with a controlled runtime test.

**Remediation direction**
- Registration must be disabled by default unless explicitly required.
- Public registration must not grant administrative, tenant-management or provider-control privileges.
- Account creation and activation must be explicitly authorized.
- Product-specific surfaces must not silently expand the gateway's public attack surface.

**Acceptance criteria**
- Default deployment has no unintended public registration route.
- Explicitly enabled registration has documented authorization and abuse controls.
- Tests cover disabled, enabled, unauthenticated and unauthorized cases.
- Deployment documentation accurately describes the exposure.

---

### 4.2 INV-02 / SEC-A2 — Deferred routers mounted by default

**Severity:** Medium–High
**Status:** OPEN

**Finding**

Deferred product or feature routers were identified as mounted by default. A route being present in the application can create an attack surface even if the feature is not intended for normal use.

**Security concerns**
- Unnecessary routes and handlers exposed in the default application.
- Incomplete authorization on less frequently exercised paths.
- Confusion between experimental/deferred functionality and supported gateway functionality.
- Accidental exposure through deployment profiles.

**Required investigation**
- Inventory all mounted routers and their registration conditions.
- Identify which are core, deferred, experimental or product-specific.
- Test route visibility in the default application.
- Verify that disabled features cannot be reached through alternate route paths.
- Check whether documentation and deployment configuration match actual mounting behaviour.

**Remediation direction**
- Default to mounting only supported, required surfaces.
- Require explicit configuration to mount deferred routers.
- Fail closed on invalid or contradictory feature configuration.
- Add tests that assert the default route inventory.

**Acceptance criteria**
- Default route inventory is explicit and tested.
- Deferred routers are absent unless deliberately enabled.

**Blocker-fix note (2027-01-01, additive; status remains OPEN)**

The independent-review blockers were corrected: SCIE mounting now depends only
on `deferred_features.scie`, and `context_intelligence.enabled`/SCIE combinations
fail closed rather than mounting by alias. Tenant fixtures now explicitly opt
into tenant routes; billing/shared-inference fixtures opt in where required.
A migration note records exact flags and 404 behavior. INV-02 remains OPEN
pending re-review.

**Owner acceptance note (2027-01-01, additive; status remains OPEN)**

Owner accepted the independent re-review verdict `ACCEPTED WITH CONDITIONS`.
The two initial findings (IR-INV02-01 SCIE opt-in bypass; IR-INV02-02 tenant
migration break) were fixed and verified: SCIE mounts only with
`deferred_features.scie=true` (context-only mounts no SCIE routes; missing-flag
contradictions rejected); tenant/workspace/wallet suites pass with explicit
opt-ins.

Confirmed evidence: default 52 HTTP operations; opt-in probes SCIE 74, MCP 53,
admin extensions 82, shared inference 84, tenant 80, billing 90, legal 54;
tenant suites 26/31/10 passed; U-02/deferred 507 passed; PG-gated 74 passed, 3
skipped; ruff, mypy and `git diff --check` passed.

Residual conditions accepted: top-level `SabiRouteConfig.extra="allow"` remains
permissive while nested `DeferredFeaturesSettings.extra="forbid"` is strict;
existing deployments require explicit migration opt-ins; `admin_extensions`
remains a broad bundle; static UI mounts are outside OpenAPI route counts.

INV-02 remains OPEN; no finding closure is claimed and production activation
remains unauthorized.

**Remediation note (2027-01-01, additive; status remains OPEN / independent review required)**

The default application now mounts only the core gateway route set. Deferred
SCIE, MCP, product/admin extensions, shared-inference, legal, tenant and
billing routers require explicit opt-in flags and default off. Invalid or
contradictory combinations fail validation. The pre-change default inventory
contained 115 HTTP operations; the core-only default contains 52. Existing
route-behavior suites were rerun with the relevant opt-ins. This is
implementation evidence only; INV-02 remains OPEN pending independent review.
- Feature enablement cannot bypass authentication or tenant controls.
- Documentation matches the runtime route inventory.

---

### 4.3 INV-03 / SEC-A3 — MCP mounted by default

**Severity:** Medium–High
**Status:** OPEN

**Finding**

MCP functionality was identified as mounted by default. MCP and tool-execution interfaces may expose capabilities beyond ordinary completion requests and require their own authorization, tenant, tool and network-boundary controls.

**Security concerns**
- Tool invocation through an interface not required by default deployments.
- Inconsistent authentication or authorization between HTTP completion and MCP paths.
- Potential access to external tools or resources.
- Larger attack surface in installations that do not use MCP.

**Required investigation**
1. Establish the default MCP route and server mounting behaviour.
2. Inventory MCP tools and their permission model.
3. Verify authentication, tenant identity and tool authorization.
4. Verify outbound network restrictions for tools.
5. Establish whether tool calls can access data belonging to another tenant.
6. Verify audit logging and error redaction.
7. Test disabled-by-default behaviour.

**Remediation direction**
- MCP must be opt-in where it is not a core requirement.
- Tool execution must use canonical tenant identity.
- Tool authorization must be independent of merely possessing an authenticated gateway session.
- Network and filesystem access must be constrained.

**Acceptance criteria**
- MCP is not mounted by default unless an explicit product decision requires it.
- Every enabled tool has a documented authorization policy.
- Cross-tenant tool access is denied.
- Disabled MCP paths cannot be invoked.

---

### 4.4 TRV-2 / DEP-01A–D / SEC-A4 / SEC-A4b — LiteLLM and orjson vulnerability findings

**Severity:** High historical supply-chain concern
**Status:** PARTIAL — current deployed image and dependency graph require verification

**Finding**

Historical dependency and container investigations identified orjson vulnerability findings in the LiteLLM proxy dependency graph and image. The earlier audit also identified LiteLLM package/image alignment issues.

The canonical orjson issue is `TRV-2 / DEP-01A–D`. SEC-A4/A4b are audit references, not separate duplicate defects.

**Historical evidence**

- Earlier SabiRoute dependency work removed LiteLLM proxy extras from the root dependency declaration because SabiRoute uses an HTTP LiteLLM client/provider harness rather than importing `litellm.proxy` in-process.
- LiteLLM core was retained.
- Direct dependencies including `cryptography`, `httpx2` and `mcp` were restored after collection failures.
- `uv lock` and `uv sync --locked` were run during the remediation work.
- A later inspection found `orjson-3.12.0.dist-info/METADATA` in the local virtual environment despite an earlier claim that it was absent. This may represent stale/orphan metadata and needs reconciliation.
- Historical LiteLLM image investigated: `ghcr.io/berriai/litellm:v1.103.0`.
- Recorded image digest: `sha256:bd089afdcd35b894b14a93f9743cdc8b591f82da1a38dd43a010a7b0c9de5fd7`.
- Offline Trivy scan of a manually reconstructed Docker overlay reported 253 findings: 7 Critical, 79 High, 126 Medium and 41 Low.
- The scan included 127 OS packages and 126 Python packages.
- Historical image orjson version was 3.11.6.
- Reported vulnerabilities included `CVE-2026-120506` Critical, `CVE-2026-111182` High and `CVE-2026-111189` Medium.
- `CVE-2026-111186` was not reported in that scan.
- A separate LiteLLM `CVE-2026-114612` High finding had fix guidance including 1.103.1.
- The reconstructed image scan has overlay reconstruction caveats and must not be represented as a fresh scan of a running deployment.

**Candidate investigation**

LiteLLM 1.115.1 was examined as a candidate:
- ARM64 candidate.
- CPython 3.13.18.
- `meteorjson` 3.13.0.
- orjson absent from the candidate inventory.
- SPDX SBOM recorded 332 packages.
- Trivy reported 4 Medium package findings and 0 secret findings.
- Candidate PyJWT 2.14.0 findings: `CVE-2026-101918` and `CVE-2026-102275`.
- Candidate opentelemetry-api 1.44.0 findings: `CVE-2026-114603` and `CVE-2026-126360`.
- Nine static misconfiguration findings remained for deployment review.
- Candidate mock-runtime tests: 9 PASS, 2 PARTIAL.
- No live SabiRoute app request or live provider call was made.
- Candidate is conditionally compatible, not fully integrated or approved for deployment.

**Remediation history**
- Root dependency declaration changed to avoid unnecessary LiteLLM proxy extras.
- Lockfile and direct dependencies were reconciled.
- MCP plugin manifest and a stale manifest test assertion were updated.
- Candidate image/runtime compatibility was tested in a disposable environment.
- No Compose image replacement was authorized.

**Remaining actions**
1. Reconcile the actual current lockfile, installed environment and image SBOM.
2. Scan the exact candidate image digest, not a mutable tag.
3. Reconcile image and Python package versions.
4. Review all candidate package findings.
5. Review all nine candidate static misconfiguration findings.
6. Validate the exact candidate runtime with controlled mocks.
7. Do not replace the deployed or Compose image without owner authorization.

**Acceptance criteria**
- Current dependency graph and exact image digest are known.
- SBOM is generated from the exact image being considered.
- Findings are triaged by package, version, exploitability and fix availability.
- No unresolved Critical or High finding is silently accepted.
- Candidate runtime tests cover required SabiRoute paths.
- Deployment replacement is separately authorized.

---

### 4.5 SEC-SECRET-CI / SEC-A5 — Missing CI security scans

**Severity:** High
**Status:** OPEN

**Finding**

The audit identified missing CI security scans and security gates.

**Security concerns**
- Vulnerable dependencies can enter the project without automated detection.
- Container vulnerabilities may remain undiscovered.
- Secret-shaped values can enter tracked or generated files.
- Static security regressions may not be detected before changes are accepted.

**Required controls**
- Dependency vulnerability scanning.
- Container image scanning against immutable digests.
- Secret scanning.
- Relevant static analysis/security checks.
- SBOM generation and retention where appropriate.
- Explicit failure thresholds and documented exception handling.

**Remediation direction**
- Add security scanning to CI with least-privilege workflow permissions.
- Define which scans are blocking and which are informational.
- Pin scanners and third-party actions to immutable commit SHAs.
- Ensure scan output does not disclose secret values.
- Preserve reports as evidence tied to commit and artifact digest.

**Acceptance criteria**
- CI security scans run on the relevant change and release paths.
- High/Critical findings have defined blocking or exception policy.
- Secret-scan findings are reviewed without exposing values.
- Workflow permissions are least-privilege.
- Security scan results can be traced to exact source and artifact revisions.

---

### 4.6 INV-04 / SEC-A6 — MCP plugin licence conflict

**Severity:** Medium
**Status:** OPEN / governance remediation required

**Finding**

The MCP plugin licence declaration was identified as inconsistent with the applicable proprietary-versus-MIT licensing position.

**ID integrity**

`INV-04` is reserved for this licence finding. It must not be reused for orjson.

**Security and governance relevance**
- Unclear licensing can create redistribution and compliance exposure.
- Plugin metadata may misrepresent the licence of included or derived components.
- The plugin's manifest, package metadata and repository-level licensing statements may disagree.

**Remediation direction**
- Review the plugin's actual source and third-party components.
- Establish the intended licence with the owner.
- Align package metadata, plugin manifest, notices and repository documentation.
- Do not make unsupported claims about third-party rights.

**Acceptance criteria**
- One explicit licence position is approved.
- All package and plugin metadata agree.
- Third-party notices and attribution are reviewed.
- The final state is documented and testable.

---

### 4.7 SEC-A7 — GitHub workflow permissions and third-party action pinning

**Severity:** Medium
**Status:** OPEN
**Primary work package:** WP-11

**Finding**

Privileged GitHub workflows were identified with broad permissions and third-party actions pinned by tags rather than immutable commit SHAs.

**Security concerns**
- A compromised or retagged action can execute code in CI.
- Broad workflow permissions increase the impact of compromise.
- Untrusted pull-request input may reach privileged workflow contexts.
- Tokens may have more permissions than required.

**Remediation direction**
1. Set workflow-level permissions to `contents: read` by default where possible.
2. Grant additional permissions only to jobs that require them.
3. Pin third-party actions to full immutable commit SHAs.
4. Add human-readable comments identifying the referenced release.
5. Review `pull_request_target`, release, tag and deployment workflows for untrusted input.
6. Avoid exposing secrets to untrusted code.
7. Use environment protections for deployment credentials.
8. Review artifact provenance and permissions.

**Acceptance criteria**
- Every workflow has least-privilege permissions.
- Third-party actions use full commit-SHA pins.
- Privileged workflows cannot execute untrusted code with secrets.
- Required approvals and protected environments are configured.
- CI security tests cover workflow policy where practical.

---

### 4.8 SEC-A8 — Provider authentication failures retried without appropriate cooldown

**Severity:** Medium
**Status:** DESIGN DECISION / OPEN
**Primary work package:** WP-01

**Finding**

Provider authentication failures such as HTTP 401/403 were identified as being retried while excluded from the provider-health failure classification.

**Security and reliability concerns**
- Repeated invalid authentication attempts can create unnecessary traffic.
- Provider credentials may be repeatedly exercised after revocation or expiry.
- A failing credential can create a retry storm.
- Health and routing signals may misleadingly indicate provider availability.

**Required decision**
- Determine whether authentication failures should immediately quarantine a credential/provider route.
- Distinguish invalid credentials from transient provider failures.
- Define operator notification and recovery behaviour.
- Avoid treating an authentication failure as a transient capacity or network failure.

**Remediation direction**
- Classify 401/403 separately from retryable provider failures.
- Avoid blind retries with unchanged credentials.
- Record a bounded, redacted diagnostic signal.
- Require credential correction or an explicitly approved recovery action before resuming.
- Ensure fallback does not bypass tenant/provider policy.

**Acceptance criteria**
- 401/403 behaviour is explicitly tested.
- No uncontrolled retry loop occurs.
- Health and cooldown signals reflect the failure class.
- Logs do not expose credentials or sensitive provider responses.

---

### 4.9 SEC-A9 — Shared-inference control surface

**Severity:** Low
**Status:** OWNER ACTION / DESIGN DECISION
**Primary work packages:** WP-06 / WP-12

**Finding**

A shared-inference GET/PUT control surface requires an explicit product and authorization decision.

**Questions requiring owner resolution**
- Who can read shared-inference configuration?
- Who can modify it?
- Is the configuration tenant-scoped, workspace-scoped or platform-wide?
- Can one tenant influence another tenant's routing or provider selection?
- Are changes audited and reversible?
- Is the surface required in the default deployment?

**Remediation direction**
- Establish explicit read/write roles.
- Bind configuration to canonical tenant identity where applicable.
- Protect global settings with owner-only authority.
- Audit every mutation.
- Reject cross-tenant changes.

**Acceptance criteria**
- Owner decision recorded.
- Authorization matrix implemented and tested.
- Cross-tenant access is denied.
- Mutations are auditable and attributable.

**U-02 test cross-reference (2027-01-01, additive):** Route authorization
evidence is recorded in `tests/test_u02_auth_route_authorization.py`; U-02
remains OPEN while tenant capability and conditional-route coverage continues.

**U-02 tenant-matrix evidence (2027-01-01, additive; status remains OPEN)**
The tenant/key/workspace/budget/wallet matrix passed: tenant key suite 26,
workspace suite 31, and wallet suite 10. A mock/fake reproduction confirmed
an A2A cross-key task-read gap: a second API key can retrieve a task ID submitted
by another key. No production fix or finding closure was applied.

**U-02 tenant-matrix completion evidence (2027-01-01, additive; status remains OPEN)**
The tenant/key/workspace/budget/wallet matrix is now expanded in
`tests/test_u02_auth_route_authorization.py` and existing tenant suites. A
mock/fake reproduction confirmed a cross-key A2A task-read gap: another API key
can read a submitted task ID. No finding is closed and no production fix was
applied. U-02 remains OPEN for independent review.

**U-02 completion-evidence cross-reference (2027-01-01, additive; status remains OPEN)**
The U-02 matrix now records default and opt-in route counts, tenant
foreign-key/workspace/capability cases, disabled-member and A2A cross-key task
read behavior. The A2A cross-key read was confirmed as a gap; no finding is
closed and no production fix was applied. U-02 remains OPEN for independent
review.

**U-02 A2A ownership containment (2027-01-01, additive; still OPEN)**
The confirmed A2A cross-key task-read gap was contained by binding tasks to the
authenticated API key ID at submission and returning 404 for foreign, unknown,
or ownerless task reads. Submission without a server-derived identity fails
closed. The existing admin protocol endpoint remains admin-authenticated and
aggregate-only; it does not expose task IDs or results. Focused A2A/U-02 and
related regression suites passed; independent re-review is required. U-02
remains OPEN and no production activation or finding closure is claimed.

**U-02 session and invitation state evidence (2027-01-01, additive; still OPEN)**
API regressions verified idle-session expiry at the exact idle deadline and
absolute-session expiry at the exact absolute deadline despite periodic
activity, using the injected test clock. Invitation API states verified:
expired at its exact deadline (lookup 404, accept 410), revoked (lookup and
accept 404), and accepted/already used (lookup 404, repeat accept 409). The
combined U-02/session/tenant suites passed 168 tests; Ruff passed. Isolated
mypy reported the pre-existing unused `type: ignore[attr-defined]` at
`tests/test_s1_sessions_and_roles.py:71`; the same check passed with only
`unused-ignore` disabled. The PG-gated selection returned 74 passed / 3
skipped because `SABIROUTE_TEST_PG_URL` was unset. Organisation archive
enforcement is present in the caller/login code, but no organisation archive
route or store operation exists to reach that state using the current fixture;
this remains a fixture gap, not tested behavior. U-02 remains OPEN; no
authorization defect was reproduced and no finding closure is claimed.

**2027-01-01 owner acceptance — A2A containment (additive; U-02 remains OPEN)**
The independent re-review verdict is **ACCEPTED WITH CONDITIONS**. The review
verified 55 U-02/TBR-15 tests and 27 A2A-related tests passed; Ruff, mypy and
`git diff --check` passed; no cross-key task-data disclosure path was found.
Task ownership is bound to authenticated `api_identity.key_id`; foreign,
unknown and ownerless tasks return identical 404 responses; admin protocol
status is aggregate-only. The requested PostgreSQL-gated rerun was **not run**:
`SABIROUTE_TEST_PG_URL` was empty and the prior local env file was absent. No
URL was reconstructed and no database was contacted; the earlier 74-passed,
3-skipped run without that URL does not discharge the PG condition. Accepted
residuals are per-key rather than per-tenant/project ownership, process-local
tasks lost on restart, and the unrelated U-02 route/tenant-capability matrix
remaining partial. U-02 remains OPEN; the A2A gap is fixed and independently
verified; no finding closure is claimed and production activation remains
unauthorized. PostgreSQL-gated verification remains open.

**U-02 conditional-route authorization matrix (2027-01-01, additive; still OPEN)**
Runtime route probes confirmed 52 default OpenAPI operations and the
configured SCIE/MCP/admin/shared-inference/tenant/billing/legal inventories
at 74/53/82/84/80/90/54. Supplementary harness-seat, seat-dashboard,
outcomes and playground OpenAPI inventories were 53/73/55/53; schema-hidden
aliases/assets are classified separately in the matrix. The matrix in
`docs/planning/SABIROUTE_U02_CONDITIONAL_ROUTE_AUTH_MATRIX_HANDOFF_2027-01-01.md`
records route methods, authentication, scope source and applicable capability
or mount gates. A new local regression confirmed MCP chat rejects a model
outside the authenticated key allowlist (403; no provider call); 705 combined
U-02, tenant and conditional-route tests passed. No authorization defect was
reproduced. SCIE-03's stale test fixture was aligned with the strict SCIE opt-in
without weakening assertions. U-02 remains OPEN; no closure or production
activation is claimed. PG-gated tests were not run because the authorized URL
was absent; standard mypy remains blocked by existing diagnostics.

**U-02 SCIE injected-state mount guard (2027-01-01, additive; still OPEN)**
Defense in depth at `create_app(state=...)` now requires both
`deferred_features.scie=true` and `context_intelligence.enabled=true` before
including SCIE routers. A regression verifies that an unvalidated injected
config with SCIE on/context intelligence off retains the 52-operation
inventory and exposes no SCIE paths, while the valid combination retains 74
operations. The new regression passed (1 test), the U-02 suite passed (40),
all SCIE suites passed (529), and the combined U-02/tenant/conditional
selection passed (706); Ruff passed. The focused mypy check for `main.py` and
the U-02 test passed with the pre-existing unused-ignore diagnostic excluded;
the broader strict targeted run retains existing test-annotation and
unused-ignore diagnostics. Existing config validation is unchanged. U-02
remains OPEN; no finding closure, production-readiness or production
activation is claimed.

---

### 4.10 U-07 / SEC-1 / SEC-SSRF-CONNECT / SEC-A10 — SSRF, DNS rebinding and redirects

**Severity:** High
**Status:** OPEN / evidence and route coverage required

**Finding**

The existing SSRF family covers outbound connection risks, including server-side request forgery, DNS rebinding and redirect handling.

**Security concerns**
- A user-controlled URL may reach loopback, private, link-local or metadata services.
- DNS resolution may change between validation and connection.
- Redirects may bypass the original destination check.
- IPv4/IPv6 and mixed-address responses may create validation gaps.
- Proxy and environment configuration may alter actual routing.

**Required investigation**
1. Inventory every feature that accepts or constructs a URL.
2. Identify all outbound HTTP clients and connection paths.
3. Verify scheme and port policy.
4. Resolve and validate all returned A and AAAA records.
5. Pin the validated destination through connection establishment where feasible.
6. Revalidate each redirect target.
7. Reject private, loopback, link-local, multicast, reserved and metadata-service destinations.
8. Test IPv4, IPv6, IPv4-mapped IPv6 and mixed DNS answers.
9. Verify proxy/environment behaviour.
10. Verify that errors and logs do not disclose internal addresses or sensitive headers.

**Remediation direction**
- Centralize outbound destination validation.
- Enforce connection-time destination restrictions.
- Disable redirects unless explicitly required; otherwise validate every hop.
- Use explicit allowlists for provider and tool destinations where possible.
- Avoid trusting hostname-only validation.

**Acceptance criteria**
- Every URL-taking path is inventoried.
- DNS rebinding and redirect tests pass.
- Private/internal destinations are blocked.
- IPv4 and IPv6 policies are consistent.
- Controlled tests demonstrate enforcement at the actual connection boundary.

**Evidence limitation**

The available consolidated history does not contain a complete final SSRF test matrix or a final closure report. Do not mark this family fixed without that evidence.

**Reproduction note (2027-01-01, additive; status remains OPEN)**

Local-test-double reproduction (loopback servers on 127.0.0.1, monkeypatched resolver; no external traffic) confirmed, on HEAD `c961d9a3`: urllib redirect-follow bypass at `harness/plugin_registry.py` (`fetch_index`, `fetch_index_digest`), `security/oidc.py:fetch_jwks_from`, `onboarding/live.py` (`_urllib_fetch`, `_urllib_probe`), and `context_intelligence/semantic/adapter.py`; `SemanticBackendSettings.endpoint` accepts loopback, decimal-IP, and link-local-metadata URLs with no validator; `_validate_webhooks` (`src/sabiroute/config/validation.py:127`) accepts `https://127.0.0.1`, `https://2130706433`, and `https://169.254.169.254`; httpx call sites resolve at connect time with no pinning or re-check (TOCTOU shape). `validate_provider_base_url` rejects the literal metadata IP but accepts decimal-IP equivalents. Full inventory, commands, and outputs: `docs/planning/SABIROUTE_U07_SSRF_INVESTIGATION_2027-01-01.md`. This note records evidence only; no closure.

**Remediation implementation note (2027-01-01, additive; status remains OPEN)**

A centralized outbound URL validator and redirect-disabled urllib wrapper were
added for the confirmed call sites. Webhook delivery now revalidates and pins
the resolved address for each httpx TCP connection; redirect following remains
disabled. The implementation blocks forbidden literal and resolved
loopback/private/link-local/multicast/unspecified/reserved addresses, including
decimal/octal/hex integer IP literals and IPv4-mapped IPv6 forms. Focused local
tests cover the confirmed gap classes and passed; existing webhook, OIDC,
plugin, semantic, S4-D2 queue and queue HTTP suites also passed.

This is implementation evidence only. Independent review is required before
the status can move. The proxy/environment rerouting, IPv6 mixed-answer, and
internal-address log-leakage residuals remain UNVERIFIED and are not claimed
fixed. No finding ID is closed or redefined.

**Proxy-environment remediation note (2027-01-01, additive; status remains OPEN)**

The confirmed proxy rerouting residual was remediated for the shared validated
urllib opener and the pinned HTTPX webhook path. Validated urllib calls now
build an opener with an explicit empty proxy handler; pinned HTTPX transports
and the webhook client disable ambient proxy discovery. Confirmed urllib users
therefore no longer honor `HTTP_PROXY`, `HTTPS_PROXY`, `ALL_PROXY`, or `NO_PROXY`
for validated calls. This is a deliberate behavior change: ambient proxy
support is disabled rather than guessed or approved. Re-enabling it requires
a separately authorized, validated/owner-configured proxy policy and config
decision; no proxy config default was added. Independent re-review is required.
U-07 / SEC-1 / SEC-SSRF-CONNECT / SEC-A10 remains OPEN.

**Independent-review blocker fix note (2027-01-01, additive; status remains OPEN)**

The independent-review blanket-bypass finding was corrected: the
`allow_private` bypass was removed, onboarding fetch/probe call sites now use
the default fail-closed policy, and metadata/link-local/private targets are
covered by focused regressions while public HTTPS remains accepted. The
outbound helper's tuple typing and HTTPX backend transport typing were corrected
and mypy passes for the scoped files. Focused, relevant existing, S4-D2 queue
and queue HTTP suites were rerun successfully. Independent re-review is required;
U-07 / SEC-1 / SEC-SSRF-CONNECT / SEC-A10 remains OPEN.

**Owner acceptance note (2027-01-01, additive; status remains OPEN)**

The owner accepts the bounded SSRF remediation fixes and the independent
re-review verdict `ACCEPTED WITH CONDITIONS` for the confirmed reproductions.
This acceptance does not close U-07 / SEC-1 / SEC-SSRF-CONNECT / SEC-A10 and
does not imply production readiness or closure. The accepted conditions remain:
proxy rerouting, IPv6 mixed answers, resolved-address logging, and unconfirmed
httpx/urllib call sites remain residual and out of scope pending separate
authorization. No finding ID is closed or redefined.

**Residual reproduction note (2027-01-01, additive; status remains OPEN)**

Local-test-double reproduction confirmed that the shared urllib wrapper honors
proxy environment routing: an HTTP/HTTPS proxy stub received requests for
public-looking URLs selected for confirmed onboarding/urllib paths. Mixed
public/private IPv6 DNS answers were rejected; no private-address connection
was reproduced. Reviewed outbound exception paths did not interpolate a
resolved address, but repository-wide log leakage remains UNCONFIRMED.
Unconfirmed HTTPX/urllib inventory sites remain unwired or not-reachable as
listed in `docs/planning/SABIROUTE_U07_SSRF_RESIDUAL_REPRODUCTION_2027-01-01.md`.
This evidence does not close U-07 or imply production readiness.

**Owner acceptance note — proxy-environment fix (2027-01-01, additive; status remains OPEN)**

The owner accepts the bounded proxy-environment rerouting fix and the
independent re-review verdict `ACCEPTED WITH CONDITIONS` with no required
changes. The proxy fix is limited to the shared validated urllib opener and
pinned HTTPX webhook path. U-07 / SEC-1 / SEC-SSRF-CONNECT / SEC-A10 remains
OPEN. IPv6 mixed-answer behaviour, resolved-address logging, unconfirmed
HTTPX/urllib call sites and the future proxy re-enablement policy remain out
of scope pending separate owner authorization. This acceptance does not imply
production readiness or closure.

---

### 4.11 IDEM-06R-04 / SEC-A11 — Provider status-bearing errors and unknown execution

**Severity:** High
**Status:** FIXED — VERIFY / PARTIAL
**Primary work packages:** WP-IDEM-06R, WP-IDEM-07A S4R-BV

**Finding**

A provider error with an HTTP status was previously liable to be interpreted as confirmed non-execution even when the system had not established that the provider had not accepted or started the request.

A status-bearing error does not automatically prove that the provider performed no work.

**Security/integrity impact**
- Unsafe replay can duplicate provider execution.
- Duplicate execution can cause duplicate cost or side effects.
- Incorrect terminal classification can undermine idempotency guarantees.

**Remediation history**
- WP-IDEM-06R identified the issue as IDEM-06R-04.
- Replay-specific status-bearing HTTP errors were changed to unknown rather than confirmed non-execution.
- S4R-BV further fixed ambiguous `EngineError` timeout/transport/HTTP-5xx handling so drain processing quarantines rather than returning the job to PENDING.
- Controlled evidence showed unknown timeout remained REPLAYING with one attempt and `provider_outcome_unknown`, not PENDING.

**Remaining limitations**
- Real provider response loss was not tested.
- Provider acceptance followed by lost response remains a fundamental ambiguity.
- Production recovery and failover were not exercised.
- No exactly-once guarantee can be claimed for an external provider solely from local database state.

**Acceptance criteria**
- Controlled response-loss tests exercise the actual provider boundary.
- Unknown outcomes cannot automatically return to replayable PENDING.
- Provider outcome reconciliation is explicit and auditable.
- All normal and replay execution paths use the same conservative classification policy.

---

### 4.12 TRV-3 / SEC-A12 — Credential-shaped local values and historical secret findings

**Severity:** High control concern
**Status:** PARTIAL / OWNER ACTION

**Finding**

Historical scans reported credential-shaped values in local or generated files.

Recorded historical scan locations included:
- `.env`
- `the owner's local .env backup`
- pytest cache
- `no-secret-scan.txt`

The scanner findings are pattern matches and do not establish that every match is an active credential.

**Security rules**
- Do not print or expose secret values.
- Do not assume a credential is harmless because it appears local.
- Do not rotate credentials without explicit owner authorization.
- Do not delete evidence before the owner approves the required retention/disposal policy.

**Required actions**
1. Determine whether each finding is an actual credential, placeholder, test fixture or false positive.
2. Establish whether any affected file is tracked, backed up or otherwise distributed.
3. Determine whether any value is active.
4. Obtain owner authorization before any rotation.
5. Remove or replace confirmed exposed values through an approved process.
6. Ensure future scans avoid disclosing values in logs or reports.

**Acceptance criteria**
- Every finding has a redacted disposition.
- Confirmed exposed credentials are handled through owner-approved rotation.
- No secret value appears in the report.
- Secret scanning runs in CI.

---

### 4.13 SEC-A13 — Mutable container and service image tags

**Severity:** Medium
**Status:** OPEN
**Primary work packages:** WP-04 / WP-11

**Finding**

Python, PostgreSQL and Redis image references were identified as mutable tags.

**Security concerns**
- The same deployment configuration may resolve to different images over time.
- Reproducibility and vulnerability triage become difficult.
- A tag can move to an unreviewed or compromised artifact.
- Rollback and incident investigation may be ambiguous.

**Remediation direction**
- Pin images to immutable digests.
- Record architecture and digest.
- Define an intentional update process.
- Re-scan exact candidate digests before adoption.
- Preserve SBOM and scan evidence for the exact artifact.

**Acceptance criteria**
- Security-relevant images are pinned to digests.
- Update process is documented.
- Image digest is recorded in deployment evidence.
- CI checks prevent accidental return to unpinned references.

---

### 4.14 SEC-A14 — CORS/browser security assumptions

**Severity:** Low
**Status:** OPEN
**Primary work packages:** WP-09 / WP-10

**Finding**

CORS and browser-origin behaviour were assumed rather than fully documented and tested.

**Security concerns**
- Browser access may be broader than intended.
- Credentialed cross-origin requests may be misunderstood.
- Localhost and self-hosted deployments may have different origin assumptions.
- CORS may be mistaken for authentication or authorization.

**Remediation direction**
- Document the intended browser threat model.
- Define allowed origins, methods and headers.
- Avoid wildcard credentialed access.
- Test preflight and credentialed request behaviour.
- Keep authentication and authorization independent of CORS.

**Acceptance criteria**
- Explicit origin policy exists.
- Browser-origin tests cover allowed and disallowed origins.
- Credentialed requests behave as documented.
- CORS is not used as an authorization substitute.

---

## 5. Queue, idempotency and replay security findings

This section consolidates the security implications of the WP-IDEM and S4 investigations. The full engineering chronology is in the defect master register.

### 5.1 S4-D2-04 — Admin scope/provenance mutation authority

**Severity:** High
**Status:** CONTAINED / INDEPENDENT RE-REVIEW ACCEPTED WITH CONDITIONS / OWNER FINAL ACCEPTANCE AND LONG-TERM PROVENANCE OPEN

**Finding**

A controlled test reproduced an ordinary queue row whose scope, provenance and authority fields were mutated. The mutated row could invoke the provider; the provider counter reached 1.

This is a reproduced integrity problem, not a theoretical concern.

**Security impact**
- Queue provenance can be changed after admission.
- An ordinary/admin distinction may be altered by an actor with access to the underlying mutable state.
- Replay authority can be confused with the origin of the original request.
- Provider execution can occur without trustworthy admission provenance.

**Owner decision required**
- Define independent admin provenance/evidence authority.
- Define who can change a record's classification.
- Ensure origin and authority cannot be jointly forged through mutable application-controlled fields.

**Acceptance criteria**
- A queue record's origin is not trusted solely because a mutable row claims it.
- Administrative authority is established independently.
- Mutations are owner-authorized and auditable.
- Tests attempt direct field substitution and authority escalation.

**2026-12-30 interim containment**
- Central replay eligibility rejects every `execution_scope == "admin_unkeyed"` row.
- Canonical `_replay_entry()` denies admin replay before provider execution.
- HTTP, facade, generic store, dedicated admin store and private `_enqueue()` paths reject new admin admission.
- Existing admin rows remain pending/paused/expired evidence; direct replay, serial drain, `drain_one()`, scheduler, resume, pause, cancel and purge cannot rewrite or replay them.
- Past-TTL admin rows remain pending through `drain_one()`, serial drain and scheduler; concurrent CLI drain also preserves them.
- The existing ordinary→admin authority-cleared mutation reproduction now returns false with zero provider calls.
- This is containment, not closure: independent admin provenance/evidence authority remains an owner decision.
- Independent re-review returned **ACCEPTED WITH CONDITIONS**. The three prior rejection conditions are closed:
  - past-TTL admin rows remain unchanged through `drain_one()`, serial drain, scheduler and concurrent CLI drain;
  - ordinary fake-authority timeout/reset ambiguity through `drain_one()` proves `replaying`, attempts 1, `provider_outcome_unknown`, and no second provider call;
  - HTTP resume, stale admin-object substitution, and mocked-authority unit labeling are covered honestly.
- Evidence remains source inspection, unit/mock authority tests and mocked provider behavior.
- PostgreSQL integration remains skipped because `SABIROUTE_TEST_PG_URL` is unset; 16 tests skipped.
- Cross-process mutation evidence remains unproved.
- Real-provider response-loss evidence remains outside this package.
- Owner final acceptance remains required.
- Long-term independent admin provenance and immutable evidence/key custody remain open owner decisions.
- Owner decisions A–G for long-term admission provenance, evidence storage and key custody were recorded and approved on 2026-12-31. This is a decision record only; implementation, activation, acceptance and closure remain not implemented/not accepted. The decision record applies to S4-D2-04, S4R-01 and IDEM-07AR-01.

**2026-12-31 Phase 0 implementation evidence:** Provider-agnostic signed-admission, evidence-log and WORM contracts, offline fakes, and fail-closed verification are implemented in `src/sabiroute/provenance.py`; optional verifier hooks are exercised at eligibility and `_replay_entry()` boundaries. The focused Phase 0 plus plan-named containment/response-loss suites passed **31 tests** with no skips using `env -u DATABASE_URL -u SABIROUTE_TEST_PG_URL -u SABIROUTE_TEST_REDIS_URL PYTHONDONTWRITEBYTECODE=1 ./.venv/bin/python -m pytest -q -o addopts= tests/test_s4_d2_phase0_provenance.py tests/test_s4_d2_admin_replay_containment.py tests/test_s4_d2_provider_response_loss.py`. Ruff and mypy passed on the Phase 0 module and tests. No live/external service or provider was used. This is offline Phase 0 evidence only; historical rows remain quarantined, runtime defaults and disabled controls are unchanged, and open owner acceptance/provenance status is not closed or accepted.

**2026-12-31 OWNER PHASE 0 ACCEPTANCE — S4-D2-04 / S4R-01 / IDEM-07AR-01:** The owner accepts only the offline Phase 0 contracts and tests: 14 focused tests passed; the combined Phase 0, containment and response-loss suites passed 31 tests (0 failed, 0 skipped); Ruff, mypy and `git diff --check` passed. The signer/stores remain offline fakes; there is no durable signed-record/reference persistence, production verifier wiring or real HSM/KMS/external log/WORM integration. Historical rows remain quarantined indefinitely, without backfill or provenance inference. Admin replay remains disabled; queue replay and durable-idempotency activation remain off; no production activation occurred. S4-D2-04, S4R-01 and IDEM-07AR-01 remain open/not closed; S4-D2-05 and S4R-08 are unchanged. Phase 1, Phase 2, external provisioning, dependency/schema/migration changes, activation and historical reconciliation require separate owner authorization. This acceptance does not close any finding.

### 5.2 S4R-01 — Queue admission provenance

**Severity:** High
**Status:** CONTAINED FOR ADMIN REPLAY / INDEPENDENT RE-REVIEW ACCEPTED WITH CONDITIONS / OWNER FINAL ACCEPTANCE AND PERSISTED ORIGIN TRUST OPEN

**Finding**

The earlier low-level `QueueStore.enqueue()` defaulted to ordinary scope, allowing a caller to omit an explicit scope. A remediation removed the implicit default and introduced dedicated ordinary-completion and admin-job enqueue paths.

However, persisted `admission_origin` remains a mutable plaintext SQLite field. An actor able to mutate the database may change scope and origin together.

**Remediation history**
- Removed the implicit ordinary default.
- Generic enqueue requires explicit scope.
- Generic enqueue rejects ordinary/admin scopes.
- Added `enqueue_ordinary_completion()` and `enqueue_admin_job()`.
- Caller-supplied `admission_origin` was removed.

**Residual risk**
- Persisted provenance is still mutable.
- Source-level API restrictions do not establish tamper-resistant historical provenance.
- The underlying database trust boundary remains relevant.

**2026-12-30 interim containment**
- New admin admission is rejected centrally at HTTP, facade, generic store, dedicated admin store and private `_enqueue()` boundaries.
- Admin replay is denied centrally and at the canonical provider boundary.
- Existing admin rows are preserved as evidence and cannot resume, replay, expire, purge-delete or lifecycle-rewrite.
- Long-term persisted origin trust and independent admin authority remain open.
- Independent re-review returned **ACCEPTED WITH CONDITIONS** for the corrected containment.
- Owner final acceptance remains required.
- PostgreSQL integration and cross-process mutation evidence remain unproved.
- Real-provider response-loss evidence remains outside this package.
- Long-term persisted origin trust and independent admin authority remain open.
- Owner decisions A–G for long-term admission provenance, evidence storage and key custody were recorded and approved on 2026-12-31. This is a decision record only; implementation, activation, acceptance and closure remain not implemented/not accepted. The decision record applies to S4-D2-04, S4R-01 and IDEM-07AR-01.

**Acceptance criteria**
- Provenance is established by a trusted authority outside the mutable record.
- Ordinary/admin scope cannot be forged through direct database mutation.
- Replay eligibility verifies independent evidence.

### 5.3 S4R-02 — PostgreSQL replay authority

**Severity:** High
**Status:** FIXED — VERIFY

**Finding**

Ordinary replay previously lacked a sufficiently authoritative PostgreSQL check.

**Remediation**
- Migration `0019-wp-idem-07a-s4rb`.
- Exact queue-ID binding in PostgreSQL.
- PostgreSQL replay claims and final invocation fencing.
- Ordinary/admin replay fails closed without PostgreSQL authority.
- Unknown outcomes remain REPLAYING.
- Arbitrary executors are rejected.

**Verification**
- Disposable PostgreSQL 17.10.
- Six PostgreSQL tests passed.
- Two-process concurrent claim test demonstrated one authorization.
- Exact queue binding, stale fencing and duplicate binding cases tested.

**Remaining**
- Production activation was not performed.
- Separate-process SQLite mutation through the real provider boundary remains an open investigation area.
- External provider response-loss evidence remains incomplete.

### 5.4 S4R-03 — Stale/synthetic queue record during drain

**Severity:** High
**Status:** FIXED — VERIFY

**Finding**

`drain_one()` released the SQLite transaction and passed a synthetic PENDING copy to downstream logic, creating a stale-state risk.

**Remediation**
- Added stronger PostgreSQL replay authority and exact queue binding.
- Added final invocation fencing.
- Verified stale worker and concurrent claim scenarios in disposable PostgreSQL.

**Acceptance criteria**
- Final invocation is authorized against canonical current state.
- Stale workers cannot execute after losing authority.
- The provider boundary rechecks the authoritative replay identity.

### 5.5 S4R-04 — Ambiguous errors requeued

**Severity:** High
**Status:** FIXED — VERIFY / PARTIAL

**Finding**

All `EngineError` cases, including timeout and transport ambiguity, were previously capable of being treated as a simple false outcome, allowing drain logic to return the item to PENDING.

**Remediation**
- Ambiguous timeout, transport and HTTP-5xx outcomes now cause quarantine/unknown handling rather than unsafe PENDING requeue.
- Controlled timeout evidence showed the record remained REPLAYING, attempts 1, with `provider_outcome_unknown`.

**Remaining**
- Real provider response loss is not proven.
- Failure while persisting provider outcome remains an explicit test gap.
- No exactly-once external-provider guarantee is claimed.

### 5.6 S4R-05 — Arbitrary scheduler executor

**Severity:** High
**Status:** FIXED — VERIFY

**Finding**

Public `BatchScheduler.run_pending` accepted an arbitrary executor, creating a route around the intended replay authority.

**Remediation**
- Arbitrary executor path was rejected.
- Canonical replay identity and authority are required.
- PostgreSQL replay authorization is enforced.

**Acceptance criteria**
- No public scheduler path can supply an arbitrary executor to bypass replay controls.
- All execution paths enforce canonical replay authority.

### 5.7 S4R-06 — Resume race

**Severity:** Medium
**Status:** PARTIAL

Resume and recovery concurrency remains a distinct concern. Tests must cover competing workers, stale leases, fencing and state transitions.

### 5.8 S4R-07 — Purge/drain race and evidence preservation

**Severity:** Medium
**Status:** PARTIAL

Purge and drain concurrency can affect records and evidence. Owner policy requires preserving queue snapshots and quarantine reasons until a signed retention/disposal policy exists.

### 5.9 S4R-08 — Missing runtime and process/provider evidence

**Severity:** High assurance gap
**Status:** PARTIAL — SELECTED PG/MULTIPROCESS AND REDIS-SERVICE TESTS VERIFIED / COMPLETE QUEUE-RECOVERY EVIDENCE OPEN

The engineering work has strong disposable PostgreSQL and multiprocessing evidence.

**2026-12-31 focused integration rerun:** `tests/test_wp_idem_06_postgres.py` passed **16/16** against PostgreSQL **17.10**, `127.0.0.1/sabiroute_test_s4r08`. Two child claimers synchronized on a barrier produced exactly one invocation authorization. A worker/mutator child pair verified that an independent SQLite body mutation after PG authorization was refused before the fake provider call. Process-exit cases after authorization and fake-provider acceptance left the next PG claim `in_progress`; the recovery matrix maps `UNKNOWN` to reconciliation-required. The expired `EXECUTION_AUTHORIZED` recovery case increments the fencing generation and rejects the prior fence. The PG suite uses fake provider behavior; it is not real provider acceptance evidence.

Authenticated loopback Redis runs passed **9** rate-limit/signal-persistence tests and **12** Redis control tests (**15 deselected**) on Redis **8.10.2**, database **15**. This verifies those Redis service paths only, not queue/replay authority or recovery.

The existing S4R-C report separately records a disposable-PostgreSQL stop during `complete()`, followed by `OperationalError` and an `in_progress` claim after restart. That outage probe was not rerun by this focused suite.

On 2026-12-30, an authorized non-production Groq exercise captured:
- one real request to `sabiroute-groq` / `groq/openai/gpt-oss-120b`;
- upstream HTTP 200 complete response;
- redacted response ID, `x_groq` request ID, usage and timing metadata;
- downstream response body deliberately dropped after upstream complete;
- production `LiteLLMClient` and production `_replay_entry`/`QueueStore.drain_one` classification;
- application state `replaying`, attempts 1, `provider_outcome_unknown`;
- no automatic second provider request.

This evidence used fake unit authority and temporary SQLite, not PostgreSQL authority.

The following remain:
- Complete process-exit/recovery matrix, especially recovery decisions by a second spawned worker after an unknown outcome.
- Broader PostgreSQL outage/failure variants beyond the S4R-C stop/restart probe and the connection-level termination drill recorded below.
- External immutable quarantine snapshot/storage.
- Key custody and access controls.
- Real historical database compatibility.
- Production recovery/failover evidence.
- Broader PostgreSQL authority/recovery and cross-process mutation variants.

S4-D2-05 and S4R-08 remain open. No production readiness or exactly-once claim is made.

**2026-12-31 read-only integration evidence for S4-D2-05 / S4R-08:**

- PostgreSQL 17.10 on the dedicated disposable loopback database `sabiroute_test_s4r08`: `tests/test_wp_idem_06_postgres.py` passed 16 tests, including exact queue-authority binding, stale-worker fencing, synchronized two-process claim, process-exit recovery and cross-process SQLite mutation rejection.
- A controlled `OperationalError` was injected at the real PostgreSQL authority store's `complete()` boundary after a fake provider returned acceptance. The queue remained `REPLAYING` with `provider_outcome_unknown`; PostgreSQL remained `INVOCATION_MAY_HAVE_STARTED`; the next claim was `in_progress`, recovery required reconciliation, and the provider was called once. This was method-level fault injection, not a PostgreSQL server outage.
- The Redis-gated integration selection passed 36 tests against a newly spawned disposable local Redis 8.10.2 instance, database 15. The existing auth-protected Redis service was not exercised in this run.
- Cross-process/provider behavior used only fake providers. No live provider or production resource was used; no historical queue data was targeted.

The method-level injected error in this run is not a new server-outage run. The S4R-C report separately records an actual disposable-PostgreSQL stop/restart during `complete()`, after which the operation remained `INVOCATION_MAY_HAVE_STARTED` and claim returned `in_progress`; this is limited test evidence, not a complete outage/recovery matrix. The authenticated Redis instance, full recovery/failover behavior, historical database compatibility and production behavior remain unproven. Neither finding is closed.

**2026-12-31 isolated PostgreSQL outcome-persistence outage drill — fake provider only:**

- PostgreSQL 17.10; host/database reported as `127.0.0.1/sabiroute_test_s4r08`. After the fake provider returned acceptance, a SQLAlchemy `before_cursor_execute` hook terminated the exact `PostgresIdempotencyStore.complete()` backend PID via `pg_terminate_backend`, filtered to this database and the current role. The system server was not stopped, restarted or reconfigured.
- Provider invocation count was 1 and the fake acceptance marker was true. The connection failure left the local queue `replaying`, attempts `1`, error `provider_outcome_unknown`; PostgreSQL stayed `INVOCATION_MAY_HAVE_STARTED` with its lease live. No `CONFIRMED_FAILURE` or `PENDING` transition occurred.
- The test-row lease was then expired. A separate Python worker received claim `in_progress`, recovery `reconciliation_required` / `reconcile`, no automatic replay permission; stale authorization and stale-generation completion were refused. Queue drain stayed `replaying`, direct replay returned false, and the second worker made zero provider calls.
- PostgreSQL remained reachable and `pg_postmaster_start_time()` was unchanged. The synthetic authority row and temporary SQLite queue were removed after the drill.

This verifies one connection-level outcome-write failure and one second-worker refusal path only. No checked-in automated regression currently performs this backend termination during `complete()`; the drill is one-off evidence, not persistent test coverage. The full outage/recovery matrix, external reconciliation/evidence custody, historical compatibility and production behavior remain unproven. S4-D2-05 and S4R-08 remain open; this is not exactly-once or production-readiness evidence.

**2026-12-31 checked-in regression for S4R-08 / S4-D2-05 (additive; supersedes the "no checked-in automated regression" gap note above):** `tests/test_s4r08_outcome_persistence_outage_regression.py` now encodes the scoped connection-loss outcome-persistence drill as one opt-in PostgreSQL-gated pytest test. It binds a synthetic queue row to a real authority in `sabiroute_test_s4r08`, replays through a fake provider, and terminates only that database's backends on the first statement of `PostgresIdempotencyStore.complete()` via a SQLAlchemy `before_cursor_execute` hook; the system PostgreSQL server is never stopped or reconfigured. It asserts queue `replaying` / `provider_outcome_unknown`, authority `INVOCATION_MAY_HAVE_STARTED` with no `CONFIRMED_FAILURE`, one provider call, lease expiry, second-worker recovery `reconciliation_required` / `reconcile` with zero additional provider calls, refused stale authorization and stale-generation completion, drain staying `replaying`, direct replay returning false, and cleanup of the synthetic row in teardown. It skips cleanly when `SABIROUTE_TEST_PG_URL` is unset, non-loopback, or the database is not `sabiroute_test_s4r08`. Evidence: focused test passed (exit 0, 1 passed, re-run stable); combined with `tests/test_wp_idem_06_postgres.py` and the three S4-D2 suites, 49 passed / 0 failed; the S4-D2 suites plus `tests/test_pl12_t5_idempotency.py` passed 56; skip path confirmed 1 skipped with the variable unset; ruff, mypy and `git diff --check` passed. This converts the one-off drill into persistent test coverage for that one scoped path only. The full outage/recovery matrix, external reconciliation/evidence custody, historical compatibility, authenticated Redis, production behavior and exactly-once execution remain unproven. S4-D2-05 and S4R-08 remain open; no status change, no activation, no production-readiness or exactly-once claim.

**2026-12-31 two-process recovery regression for S4R-08 / S4-D2-05 (additive):** `tests/test_s4r08_two_process_recovery_regression.py` closes the in-process-"second-worker" limitation of the entry above with real two-process recovery on `sabiroute_test_s4r08` only. Worker A (spawned OS process) binds the synthetic queue authority, replays through a fake provider, and fails the outcome write via a scoped `pg_terminate_backend` on the outcome UPDATE (statement-matched `before_cursor_execute` listener, exact backend PID); worker A then exits leaving the queue `replaying` / `provider_outcome_unknown` and the authority `INVOCATION_MAY_HAVE_STARTED`. The parent expires only the synthetic lease; worker B (a separate spawned OS process) returns `reconciliation_required` / `reconcile` with claim `in_progress`, zero provider calls, refused stale authorization and stale-generation completion, drain staying `replaying`, and direct replay false. The system PostgreSQL server was never stopped or reconfigured; synthetic rows are cleaned up in teardown; the test skips cleanly without a loopback test database. Evidence on PostgreSQL 17.10: focused run passed (exit 0, 1 passed); combined with the in-process S4R-08 regression, `tests/test_wp_idem_06_postgres.py` and the three S4-D2 suites, 50 passed / 0 failed; skip path confirmed with `SABIROUTE_TEST_PG_URL` unset (1 skipped); ruff, mypy and `git diff --check` passed. This is persistent cross-process evidence for this one scoped recovery path only; the full outage/recovery matrix, external reconciliation/evidence custody, authenticated Redis, historical compatibility, production behavior and exactly-once execution remain unproven. S4-D2-05 and S4R-08 remain open; no status change and no production-readiness or exactly-once claim.

**2026-12-31 S4R-C stop/restart probe re-run — DB-isolation equivalent, evidence only:** The authorized scope re-ran the S4R-C outage probe (prior C07 evidence: actual disposable-PostgreSQL stop during `complete()`, `OperationalError`, `in_progress` claim after restart) against the shared Homebrew PostgreSQL 17.10 at `127.0.0.1/sabiroute_test_s4r08` without touching the system server. Method: on the first statement of the outcome `complete()` UPDATE, a hook set `ALTER DATABASE sabiroute_test_s4r08 WITH allow_connections = off` (the test DB could no longer serve any connection; a fresh connection attempt during the outage window was refused) and terminated the executing backend with `pg_terminate_backend`; "restart" restored `allow_connections = on`. The fake provider was invoked once and accepted; the outcome write failed. Observed: queue `replaying` / `provider_outcome_unknown` / attempts 1; after re-enabling, the authority remained `INVOCATION_MAY_HAVE_STARTED`; the synthetic lease was expired; recovery returned `reconciliation_required` / `reconcile` with automatic replay false; claim returned `in_progress`; stale authorization was refused; direct replay returned false; drain stayed `replaying`; total provider calls 1. `pg_postmaster_start_time()` was unchanged before and after (2026-12-26T08:47:29+01:00), so the postmaster itself was never stopped — this is a database-isolation equivalent of a server stop/restart, not a true postmaster restart; that difference is a residual gap. `allow_connections` was restored (verified) and the synthetic row removed. No automated test was added (evidence-only scope); this probe is one-off. The full restart/recovery matrix, external reconciliation and production behavior remain unproven. S4-D2-05 and S4R-08 remain open.

**2026-12-31 authenticated Redis gated runs — evidence only:** The earlier 2026-12-31 Redis evidence ran against a newly spawned disposable Redis 8.10.2; the existing authenticated loopback Redis service "was not exercised". That gap is now closed for this selection: the three Redis-gated suites (`tests/test_rate_limit_redis.py` 4 passed, `tests/test_phase12_persistence_redis.py` 5 passed, `tests/test_r3_real_service_controls.py` 27 passed; combined 36 passed / 0 failed / 0 skipped, every command exit 0) ran against the authenticated loopback endpoint `127.0.0.1:6379` database **15** on Redis **8.10.2**, with the URL sourced from the owner-provided env file and never printed. Authentication was positively confirmed: `PING` via the configured URL succeeds with no `NOAUTH`, and the same endpoint refuses an unauthenticated client (`AuthenticationError`), proving the service requires auth. What this proves: rate limiting (burst/cap/isolated buckets/Retry-After), scoring-signal persistence (restart survival, TTL expiry, window loading, backend selection) and the R3 guard/redaction controls all behave identically over the authenticated service. What it does not prove: queue replay authority (Redis is not in that path), provider cooldown behavior, tenant isolation beyond the asserted per-key/per-tenant tests, multi-instance failover, or production behavior. Evidence only — no test/config/source changes; the selection remains a manual run, not CI coverage. S4-D2-05 and S4R-08 remain open.

**2026-12-31 historical-row compatibility analysis — S4-D2-04 (additive; READ-ONLY, static analysis only):** Static catalogue of legacy queue shapes against the current containment logic confirms: NULL-provenance rows, historical admin-like rows persisted as ordinary, and ambiguous rows are all rejected fail-closed by the scope/origin pair checks in `eligibility.py`/`store.py`/`scheduler.py`/`commands.py` — none is replayed, expired, purged or marked FAILED, and no backfill or provenance inference exists. Confirmed gaps: the optional `provenance_verifier` has no production wiring (so a forged valid-looking ordinary pair is only stopped by the client-mutable string check — the S4R-01 containment limitation persists), and no persisted quarantine state/reason exists despite owner policy §11.5 item 6. Reconciliation, verifier wiring, quarantine schema and retention/disposal policy are owner decisions; none implemented. Detail: `docs/planning/SABIROUTE_WP_IDEM_07A_S4_D2_04_HISTORICAL_ROW_COMPATIBILITY_HANDOFF.md`. No source/test/config changes; S4-D2-04 and S4R-01 remain open.

**2026-12-31 owner decision record — external reconciliation policy (S4R-08):** The owner decided the policy questions in `docs/planning/SABIROUTE_WP_IDEM_07A_S4R_08_EXTERNAL_RECONCILIATION_OWNER_DECISION_BRIEF.md`: Q1 Option 2 — out-of-band signed reconciliation record plus WORM evidence, digest in PostgreSQL (consistent with decisions A/B/D/E/F); Q2 terminal-only — reconciliation may only resolve/close an unknown-outcome record with documented owner evidence and does NOT enable replay or a second provider invocation; replay remains a separate, separately authorized owner action per exact queue ID, only with a confirmed provider outcome or verified pre-send determination. Fail-closed without PostgreSQL, no auto-replay, no silent conversion, no inference, no background sweeps reaffirmed. Decision record only — nothing implemented or activated; S4R-08, S4-D2-05, S4-D2-04, S4R-01 and IDEM-07AR-01 remain open.

**2026-12-31 Phase 1 verifier wiring + true postmaster restart probe (additive; owner-authorized):** The accepted Phase 0 provenance verifier is now wired into the queue drain/replay decision points (`QueueStore.drain_one`/`drain` optional verifier kwargs, enforced fail-closed; forwarded to the canonical `_replay_entry` provider boundary), with 8 new focused regression tests (8/8 passed) covering the full signature/binding matrix; no default grants authority and no-verifier behaviour is unchanged. Combined S4-D2/queue selection 103 passed; PG-gated selection 19 passed; ruff/mypy/`git diff --check` passed. Separately, a genuine Homebrew PostgreSQL 17 stop/restart during an in-flight synthetic `complete()` confirmed: outcome write failed (`OperationalError`), unknown stayed `INVOCATION_MAY_HAVE_STARTED`, stale authorization/completion refused, recovery required owner reconciliation with no automatic replay, zero provider calls. Quarantine persistence remains design-only (proposal doc; no schema applied). Durable signed-record persistence and production default-verifier wiring remain open owner decisions. Owner acceptance condition: the provenance verifier remains optional at all call sites and no production caller constructs a real verifier/signer yet — enforcement applies only when a verifier is supplied; Phase 2 (real signer/wiring) remains unauthorized. S4-D2-04, S4R-01, S4R-08 and S4-D2-05 remain open.

**2026-12-31 Phase 2 offline signer call-site wiring (additive; owner-authorized offline scope):** The production call sites now construct and supply the accepted Phase 0 provenance verifier through an OFFLINE signer wiring: new `src/sabiroute/queue/provenance_wiring.py` (`AdmissionProvenanceWiring` — offline HMAC signer + evidence log + WORM store + in-process per-row registry; `install_offline_provenance_wiring`/`current_provenance_wiring`); the admission site (`queue/enqueue.py` `maybe_queue`) signs and binds each enqueued ordinary row and refuses admission (`provenance_unavailable`) when the signer/evidence/WORM stack is unavailable; the drain site (`commands.py` `_queue`) supplies the per-row resolving verifier to `store.drain`/`drain_one`/`_replay_entry` on both serial and concurrent paths. Fail closed everywhere: absent/invalid/tampered/stale/substituted/unavailable records block the claim and are never executed; nothing falls through to the static origin/scope pair check; no new default grants authority (with no wiring installed every call site passes `None` and behaviour is byte-identical to pre-Phase-2); admin replay and queue replay remain disabled; historical rows are never backfilled and stay quarantined (`blocked`, not found). New regression `tests/test_s4_d2_04_phase2_offline_signer_wiring.py` passed **15/15**; combined S4-D2/FS-013/scheduler selection **130 passed**; PG-gated S4R-08 selection **19 passed** on `sabiroute_test_s4r08`; skip path confirmed (2 skipped with `SABIROUTE_TEST_PG_URL` unset); ruff, mypy and `git diff --check` passed. Real signer key custody (HSM/KMS), a durable signed-record/evidence store and any external service are NOT implemented or emulated and remain separately authorized Phase 2b/Phase 3 owner decisions. S4-D2-04, S4R-01, S4R-08 and S4-D2-05 statuses are unchanged and open; no activation occurred. `install_offline_provenance_wiring()` has no production call site and is never invoked at startup — enforcement is dormant unless installed; installation is an activation decision that remains unauthorized/pending owner decision.
 **2026-12-31 Provenance activation-readiness assessment (read-only; blocking gap confirmed):** Read-only assessment of installing `install_offline_provenance_wiring()` at startup (`docs/planning/SABIROUTE_WP_IDEM_07A_PROVENANCE_ACTIVATION_READINESS_ASSESSMENT.md`) confirmed two enforcement-coverage gaps: the concurrent scheduler path (`queue/scheduler.py` `_run_one` -> `store.drain_one`) supplies no provenance verifier, so the claim is gated by the static origin/scope pair check alone (execution still blocked by the executor-identity guard, verified by runtime probe: `unauthorized_executor`, executor never called); and the jobs-facade enqueue path (`queue/jobs.py` `submit` -> `enqueue_ordinary_completion`) bypasses the `maybe_queue` admission site, so those rows are never signed and can never be admitted. No path was found that executes a row without a valid signed record when the wiring is installed. Activation is NOT ready: durable signed-record/evidence/WORM stores, real signer key custody, a restart/reinstall owner and closure of the two gaps are minimum prerequisites, each requiring separate authorization. Findings S4-D2-04, S4R-01, IDEM-07AR-01, S4R-08 and S4-D2-05 statuses are unchanged and open; no activation occurred; no code change.
**2026-12-31 Phase 2 blocking-gap closure — scheduler verifier supply + jobs-facade admission signing (additive; owner-authorized):** The two enforcement-coverage gaps confirmed by the readiness assessment are now closed in code (S4-D2-04 / S4R-01 / IDEM-07AR-01): (1) `queue/scheduler.py` `_run_one` now resolves `current_provenance_wiring()` and supplies the installed per-row verifier to its `store.drain_one` call, so the concurrent scheduler path no longer claims or state-mutates a row gated only by the static origin/scope pair check; (2) `queue/jobs.py` `JobFacade.submit` now runs the same signing/binding admission hook as `queue/enqueue.py` `maybe_queue` after `enqueue_ordinary_completion` — an admission refusal releases the bound queue authority and refuses with the new `JobRefusal.PROVENANCE_UNAVAILABLE` (detail `provenance_unavailable`) instead of returning a job for an unsigned row; no new HTTP surface, `POST /admin/jobs` remains a hard 409. Fail-closed preserved: with no wiring installed both sites pass nothing and behaviour is unchanged (regression-pinned); historical rows are never backfilled; nothing falls through to the static pair check when a verifier is present. The Phase 2 handoff/register "verifier supplied on both serial and concurrent paths" claim is corrected: the scheduler's own `drain_one` supplied no verifier until this pass (the `_scheduled_replay` closure's verifier was unreachable for ordinary rows). New regression `tests/test_s4_d2_04_phase2_gap_closure.py` passed **7/7**; combined offline selection **156 passed, 2 skipped**; PG-gated selection **145 passed** on `sabiroute_test_s4r08` (loopback disposable, credentials never printed); skip path confirmed; ruff/mypy clean on the touched files; `git diff --check` clean. `install_offline_provenance_wiring()` still has no production call site and is never invoked at startup — activation remains unauthorized/pending owner decision. Findings S4-D2-04, S4R-01, IDEM-07AR-01, S4R-08 and S4-D2-05 statuses are unchanged and OPEN; no IDs redefined, no findings closed. Detail: `docs/planning/SABIROUTE_WP_IDEM_07A_PHASE2_GAP_CLOSURE_HANDOFF.md`.
**2026-12-31 owner acceptance — Phase 2 blocking-gap closure (P5) accepted (additive; record only):** The owner accepted the closure of the two enforcement-coverage gaps confirmed by the readiness assessment and fixed in the gap-closure pass (scheduler `drain_one` verifier supply; jobs-facade admission signing with `provenance_unavailable` refusal; detail: `docs/planning/SABIROUTE_WP_IDEM_07A_PHASE2_GAP_CLOSURE_HANDOFF.md`). This is an acceptance record only: findings S4-D2-04, S4R-01, IDEM-07AR-01, S4R-08 and S4-D2-05 statuses are unchanged and remain OPEN; no IDs redefined, no findings closed. Activation remains gated pending the remaining separately authorized owner decisions P1-P4/P6: durable signed-record/evidence/WORM stores, real HSM/KMS signer key custody, a startup-installation owner and restart strategy, and a retention/disposal path for blocked rows (OD-1-OD-4 open). `install_offline_provenance_wiring()` still has no production call site and is never invoked at startup; no activation occurred.
**2026-12-31 owner decision — activation prerequisites P1/P2/P3/P4-P6 DECIDED (additive; decision record only):** The owner approved the four activation-prerequisite decision clusters (`docs/planning/SABIROUTE_WP_IDEM_07A_PROVENANCE_ACTIVATION_PREREQUISITES_OWNER_DECISION_BRIEF.md`): P1 Option 2 — external signed evidence log + WORM object store canonical, local stores hold only digest/reference/key id, with Option 3's local reference cache permitted later as performance-only and never able to grant authority; P2 Option 1 — cloud KMS signing key, managed rotation, IAM-audited use, key-id rotation/revocation semantics as described, fail closed on outage; P3 Option 1 as the end state — explicit bootstrap installer behind an owner-authorized enable flag, gated on P1+P2, Option 2 dormancy remains the state until then, Option 3 (auto-install in-memory) rejected; P4/P6 OD-1–OD-4 all Option 1 — terminal `quarantined` state + fixed reason enum (label only, never authority), external signed evidence log + WORM carrier, the three additive columns + guarded single-row quarantine operation as one separate future authorization (not applied now), and accumulation accepted indefinitely until a per-ID disposal authorization exists. Four items are recorded as unresolved owner questions: where per-ID disposal authorizations live; legal-hold interaction; extension of the quarantined vocabulary to newly blocked rows; and any remaining retention detail the brief names. This is a decision record only: activation, schema/migration, infrastructure provisioning and implementation remain separately unauthorized; findings S4-D2-04, S4R-01, IDEM-07AR-01, S4R-08 and S4-D2-05 statuses are unchanged and remain OPEN; no IDs redefined, no findings closed; no code, schema or infrastructure change; no activation occurred.

**2026-12-31 OD-3 quarantine persistence — additive schema columns + guarded single-row operation (additive; owner-authorized schema/migration scope):** Under the owner's separate schema/migration authorization for OD-3 only (the consolidated prerequisites decision, OD-1–OD-4 Option 1), the SQLite `queue_entries` table gains three additive columns — `quarantine_reason`, `quarantine_snapshot_ref`, `quarantined_at` — with no DEFAULT and no backfill (existing rows keep NULLs), added both in the fresh schema and by the store's existing additive `ALTER TABLE` upgrade path; `queue_entries` has no PostgreSQL counterpart, so no PostgreSQL table changed and the authoritative PostgreSQL schema is unaffected (regression-pinned). The application state vocabulary gains the terminal `quarantined` state and the fixed reason enum (`null_scope`, `null_origin`, `pair_mismatch`, `owner_review`, `reconciliation_pending`). New `QueueStore.quarantine(queue_id, reason=, snapshot_ref=, authorized_by=)` is a guarded single-row UPDATE `WHERE state = 'pending'`: it refuses an unknown reason (`invalid_reason`), refuses without an evidence reference or authorization (`quarantine_unauthorized`), refuses a reason the row's stored shape does not match (`quarantine_not_applicable`), refuses any non-pending row (`invalid_state`) and an unknown id (`unknown_job`), and never touches scope, origin or authority fields — a label only, never authority, never replay, never provenance inference, never a sweep. `is_origin_provenance_eligible` now returns False for a `quarantined` row, so it is never expired, deleted or resumed; `is_replay_eligible` already required `pending`, so quarantine is terminal without weakening any existing check. No automatic sweeping, no new defaults or bypasses; admin replay and queue replay remain disabled; legacy rows are not backfilled. New regression `tests/test_s4_d2_04_od3_quarantine_persistence.py` passed **13** with **1** PostgreSQL skip (14 collected); existing S4-D2/queue/S4R-08 selection **196 passed, 2 skipped** with the test URL unset; PG-gated selection **33 passed** on PostgreSQL **17.10 (Homebrew)** at `127.0.0.1/sabiroute_test_s4r08` (credentials never printed); broader queue/job/provenance/schema selection **463 passed**; full offline suite **5648 passed, 31 skipped** with 2 failures confined to `tests/test_harness_conformance_r2b.py` (pinned Claude Code CLI version 2.1.347 vs installed 2.1.358 — unrelated to this change, pre-existing in this environment); ruff and mypy clean on the touched files; `git diff --check` clean. No activation: `install_offline_provenance_wiring()` still has no production call site. Findings S4-D2-04, S4R-01, IDEM-07AR-01, S4R-08 and S4-D2-05 statuses are unchanged and remain OPEN; no IDs redefined, no findings closed. Activation, P1/P2 infrastructure provisioning and any disposal path remain separately unauthorized. Detail: `docs/planning/SABIROUTE_WP_IDEM_07A_OD3_QUARANTINE_PERSISTENCE_HANDOFF.md`.
### 5.10 S4R-09 — Replay-marker authority

**Severity:** High
**Status:** FIXED — VERIFY

The S4R-BV work removed caller-controlled replay-marker authority. Ordinary/admin replay accepts canonical `_replay_entry` identity, and arbitrary executor paths are quarantined/rejected.

Verification must continue to ensure every entry point uses the same canonical authority model.

---

## 6. Owner-approved queue and replay policy

The following decisions are owner-approved and must be treated as authoritative constraints.

1. Historical ordinary/admin-like queue rows without trustworthy origin provenance must be quarantined.
2. Such historical rows must not be automatically replayed.
3. Ambiguous jobs remain quarantined indefinitely pending review.
4. No automatic transition from ambiguous quarantine to replay is permitted.
5. Replay is permitted only through an owner-approved reconciliation record tied to the exact queue ID.
6. Replay evidence must be supported by a confirmed provider outcome or verified pre-send determination.
7. Discard requires explicit owner authorization documented per queue ID.
8. Preserve an immutable snapshot and quarantine reason until a signed retention/disposal policy exists.
9. Interrupted jobs with unknown provider outcome must not automatically replay.
10. Remove the low-level ordinary default only after every caller explicitly supplies the correct scope.
11. Protected storage, encryption, access controls and key custody are required for evidence.
12. PostgreSQL is authoritative for durable-equivalent replay.
13. If replay authority cannot be established, fail closed.

These policies must not be weakened by convenience behaviour, automatic retries or cleanup jobs.

---

## 7. Durable idempotency activation security gate

Durable idempotency implementation is not equivalent to production activation.

### 7.1 Implementation evidence

WP-IDEM-06 implemented:
- PostgreSQL composite-unique durable reservations.
- Stable blind-index key parsing/HMAC identity.
- Tenant/workspace/lineage identity.
- Owner, lease and fencing generation.
- Durable execution-start marker.
- UNKNOWN and confirmed-failure states.
- 429 in-progress and 409 conflict behaviour.
- Ten-minute replay retention.
- Eligible-operation hedge exclusion.
- PostgreSQL activation/readiness gating.
- Migration `0018-wp-idem-batch-a`.

### 7.2 Activation prerequisites

The documented owner actions before activation are:

1. Provision the blind-index key.
2. Stop and drain old process-local instances.
3. Externally verify that no old instance accepts traffic.
4. Apply migration `0018`.
5. Run `python -m sabiroute.migrate --activate-idempotency`.
6. Verify readiness.
7. Restore traffic only after the above gates pass.

**No activation is authorized by this register.**

### 7.3 Residual constraints

- External provider exactly-once behaviour is not guaranteed.
- Provider response-loss reconciliation remains a distinct concern.
- Production failover and recovery evidence remains incomplete.
- Streaming, wallet, checkout, queue, MCP and tool execution require their own explicit coverage.
- IDEM-06R-01 through IDEM-06R-04 must retain their individual histories and statuses.

---

## 8. Tenant isolation and authorization evidence

### 8.1 Tenant ownership remediation

A caller-supplied `project_id` was previously accepted from admin requests and used as identity scope without sufficient server-side ownership validation.

Remediation:
- Tenant project ID derives from verified workspace ID.
- Mismatched, incomplete, archived or unavailable tenant ownership fails closed.
- Cache, memory, outcome, tool and conversation scoping use canonical identity.

Files changed in the recorded remediation:
- `src/sabiroute/api/admin.py`
- `src/sabiroute/security/auth.py`
- `src/sabiroute/security/keys.py`
- `tests/test_s2_tenant_scoped_keys.py`
- `tests/test_s3_workspace_budgets.py`
- `tests/test_s4a_entitlement_wiring.py`
- `tests/test_s3_golden_evaluation_order.py`
- `docs/routing.md`
- Master defect register and handoff report.

Recorded validation:
- Tenant/security/outcome/tool suites: 113/114 pass across recorded executions, with some overlap.
- Ruff and diff checks passed.
- No DB migration/schema, Git, container or configuration changes in that work package.
- No secrets were changed.

### 8.2 WP-TEN-02B PostgreSQL-backed HTTP verification

Environment:
- Disposable PostgreSQL 16.15.
- Synthetic three-organization/workspace/member/key dataset.
- Actual FastAPI routes and TestClient.

Recorded results:
- Login A/B/C: 200.
- Own key issuance: 201.
- Six foreign workspace budget attempts: 404.
- Mismatched project/workspace and foreign key issuance: 422.
- `/v1/models` with valid keys: 200.
- Revoked key `/v1/outcomes`: 401.
- Tenant bearer memory admin route: 401.
- Own outcome writes: 201.
- Cross-tenant reads: 200 with empty/unknown results.
- 96 concurrent `/v1/models` requests: 200.
- No rejected mismatch or foreign key persisted in the tested database.
- Tested responses did not expose SQL, DSN, secret, stack trace or foreign record data.

Limitations:
- TestClient, not a separate Uvicorn process.
- No managed process restart.
- Redis/cache/restart outside scope.
- Conversation PostgreSQL HTTP path not tested.
- External tool/MCP execution not tested.
- No production/legacy-key enumeration.

### 8.3 WP-TEN-02C Redis/cache isolation and recovery

Environment:
- Disposable PostgreSQL 16.15.
- Redis 7.4.11.
- Separate Uvicorn process.

Recorded results:
- No Redis/cache tenant isolation defect reproduced.
- Response cache was process-local, tenant/project keyed, not Redis-backed.
- Redis namespaces were observed.
- Rate namespace was not populated by the bearer-only `/v1/models` test.
- Tenant C revoked via PostgresApiKeyStore: 200 before revocation, 401 after.
- Tenant C remained 401 during Redis outage, recovery and process restart.
- Tenant A remained 200.
- Redis outage: `/health/live` 200; chat registration 503 `rate_limit_unavailable`; A models 200; revoked C models 401.
- Redis restart restored registration 201.
- Signal keys persisted.

Limitation:
- A limiter-persistence claim was not established because the rate namespace was not populated by that specific test.

### 8.4 WP-TEN-02D Redis failure, consistency and recovery

Recorded results:
- Cold Redis outage did not prevent Uvicorn startup.
- Health live/ready remained 200.
- Redis-dependent chat completions returned 503.
- Redis-independent `/v1/models` remained 200 during outage.
- Redis recovery restored limiter behaviour; the controlled completion limiter resumed 429.
- Pool maximum 100, timeout 5 seconds.
- Direct 100 connections plus 101st `MaxConnectionsError`; this was not an application-level pool saturation test.
- Actual `/v1/chat/completions` created `sabiroute:rate:v1:<lineage>`.
- With 1 RPM/1 burst: first request 200, second 429 with `Retry-After: 60`.
- Redis container restart with the same volume retained the exact bucket.
- No container recreation/no-volume durability proof.
- Actual pre-WP-IDEM-06 idempotency was process-local with 600-second TTL; a genuine Uvicorn restart lost the replay header.
- Provider cooldown: three mock 500s caused 30-second cooldown; after app restart Redis observations hydrated but cooldown was absent.

**Security conclusion:** tenant isolation and Redis outage behaviour have meaningful scoped evidence. The evidence does not establish every cache, limiter, cooldown, conversation, tool or production restart scenario.

---

## 9. CI, supply-chain and release-boundary controls

### 9.1 CI controls required

- Dependency scanning.
- Container scanning.
- Secret scanning.
- Workflow permission analysis.
- Immutable third-party action references.
- SBOM generation and artifact association.
- Explicit exception/expiry policy.
- Reproducible scan evidence.

### 9.2 Container controls required

- Immutable image digests.
- Architecture-aware image evidence.
- Exact SBOM and scanner output.
- No reliance on tag names as artifact identity.
- Explicit review of static misconfiguration findings.
- No automatic deployment replacement based solely on candidate scan results.

### 9.3 Release-boundary concerns

The following findings have security and governance implications:
- `BOUNDARY-01–02`: wheel packaging includes the full `src/sabiroute` tree, including deferred modules and a `sabicrew` entry point.
- `FEAT-01A–F`: Docker copies the full `web/` tree, including Compass and SabiChat assets.
- `DEP-03`: optional MCP dependency is in core dependencies.
- `DEP-06`: candidate LiteLLM 1.115.1 still has reported Medium findings and static misconfiguration findings.
- `DOC-05 / DEP-04`: no `NOTICE` file was found; third-party notices need review.

These are not automatically proof of exploitability. They are release-boundary, dependency, packaging and governance findings requiring explicit disposition.

---

## 10. Security verification and closure rules

A finding may be marked FIXED — VERIFIED only when:

1. The original root cause is identified.
2. The remediation addresses the root cause rather than only a symptom.
3. Relevant regression tests cover the previously vulnerable behaviour.
4. The tests run against the relevant code path.
5. Runtime or integration evidence is obtained when source-only tests are insufficient.
6. The tested environment, revision and configuration are recorded.
7. Residual limitations are documented.
8. No unresolved sibling path bypasses the control.
9. The result is independently reviewable.

A test passing is not sufficient when:
- The test uses a different execution path.
- The test uses TestClient but the risk depends on process boundaries.
- The test does not cross the provider boundary.
- The test uses mocks but the finding concerns actual provider behaviour.
- The tested image is not the image being deployed.
- The scan is historical or uses a reconstructed image.
- A security control is present but not enabled in the deployment profile.

---

## 11. Prohibited assumptions and operational constraints

The following constraints apply to all work represented by this register:

- No OSS v1 implementation without explicit owner authorization.
- No production activation of durable idempotency without the complete activation gate.
- No automatic queue replay for ambiguous or historical rows lacking provenance.
- No automatic deletion of quarantined evidence before an approved retention/disposal policy.
- No real or paid provider calls during ordinary investigation unless separately authorized.
- Use controlled mocks and fault injection for provider-boundary tests.
- No secret values in reports, logs or outputs.
- No credential rotation without explicit owner authorization.
- No changes to protected deployment configuration, migrations, dependencies, lockfiles, secrets or production resources without explicit authorization.
- No SabiCrew inspection, testing, modification or implementation interaction.
- No Git publication or history mutation without explicit authorization.

---

## 12. Priority remediation sequence

This is a security work sequence, not authorization to begin implementation.

| Priority | Work | Reason | Exit evidence |
|---:|---|---|---|
| 1 | Close queue provenance and replay authority gaps | Prevents unauthorized or duplicate provider execution | Independent provenance, PG authority and provider-boundary tests |
| 2 | Complete SSRF investigation | Outbound URL handling can cross trust boundaries | Full route inventory and DNS/redirect/IPv4/IPv6 tests |
| 3 | Complete route-by-route authentication/authorization audit | Ensures every exposed surface uses canonical identity | Route matrix and negative authorization tests |
| 4 | Harden CI security scanning and workflows | Prevents vulnerable or untrusted changes entering the project | Passing CI gates and least-privilege workflows |
| 5 | Resolve public SabiChat and default router/MCP exposure | Reduces default attack surface | Default route inventory and disabled-by-default tests |
| 6 | Reconcile exact LiteLLM image and dependency supply chain | Ensures deployed artifact matches reviewed evidence | Digest, SBOM, scans and runtime validation |
| 7 | Resolve secret-scan findings | Establishes whether historical matches represent exposure | Redacted disposition and owner-approved action |
| 8 | Resolve provider 401/403 cooldown policy | Prevents repeated invalid-auth retries | Policy decision and tests |
| 9 | Resolve shared-inference authorization | Protects platform-wide controls | Owner-approved authorization matrix |
| 10 | Resolve CORS/browser policy | Removes undocumented browser-origin assumptions | Documented and tested origin policy |

---

## 13. Security register change control

Every new security finding must:
- Receive a stable, unique ID.
- Include discovery date and source.
- Identify affected component and trust boundary.
- State severity separately from release impact.
- State evidence class and tested environment.
- Identify the root cause.
- Link to the relevant work package.
- Record remediation chronology.
- Record regression tests and exact outcomes.
- Record residual risk.
- Preserve earlier IDs and statuses.
- Cross-reference existing findings instead of duplicating root causes.

Never delete or silently overwrite historical findings. If a finding is superseded, mark it SUPERSEDED and link the successor ID.

---

## 14. Current conclusion

SabiRoute has meaningful security improvements and increasingly strong controlled evidence, particularly around tenant ownership and PostgreSQL-backed replay authorization.

The project is **not yet entitled to claim complete security closure**. Important areas remain open, partially remediated or insufficiently verified.

The correct project direction remains:
- Continue investigating and fixing defects and security issues.
- Preserve historical evidence and identifiers.
- Keep durable idempotency and queue replay behind their owner-approved gates.
- Do not proceed with OSS v1 implementation unless the owner explicitly changes that decision.

---

## 15. Owner acceptance note — U-02 / AUTH-01-04 (2027-01-02, additive; remains OPEN)

On 2027-01-02 the owner accepted the U-02 independent re-review verdict
`ACCEPTED WITH CONDITIONS` and confirmed both conditions are closed: (a) the
conditional-route authorization note is recorded in the canonical WP00 register
(`SABIROUTE_WP00_MASTER_DEFECT_REGISTER.md`, §U-02 conditional-route evidence
and §U-02 SCIE injected-state mount guard); (b) the SCIE injected-state mount
guard is in `src/sabiroute/main.py` with its regression test.

**U-02 / AUTH-01-04 remains OPEN.** This note records owner acceptance of the
two stated conditions only; it is not a finding closure, not a
production-readiness claim, and not a paid-plan-enforcement claim. PG-gated
verification and the org-archive fixture gap remain outstanding.
