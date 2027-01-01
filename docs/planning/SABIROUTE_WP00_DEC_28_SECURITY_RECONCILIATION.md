# SabiRoute WP-00 — 28 December 2026 Reconciliation

**Candidate:** `main` at `c961d9a3a70d5ab82a1c78ced8ed586f010cda33`
**Mode:** read-only investigation, bounded test additions, and dependency lock remediation
**SabiCrew:** excluded from implementation and from the authoritative core-SabiRoute suite

## 1. Source availability

Successfully inspected:

- `docs/planning/SABIROUTE_OSS_V1_ENGINEERING_BLUEPRINT.md`
- `docs/planning/SABIROUTE_OSS_V1_RELEASE_CHECKLIST.md`
- `docs/planning/SABIROUTE_FINDINGS_REGISTER.md`
- `docs/planning/SABIROUTE_INDEPENDENT_VALIDATION_REPORT.md`
- `docs/planning/SABIROUTE_OSS_V1_EVIDENCE_FIRST_RELEASE_INVENTORY.md`
- `OFFICIAL_SABIROUTE_ENGINEERING_TEAM_MOBILIZATION_ORDER.md`
- `docs/planning/APPROVALS.md`
- `README.md`
- Current source, tests, configuration, deployment files, and dependency manifests.

The three original Claude reports named by the assignment were not present as
separate source files in the repository or conversation content beyond the
pasted reports used for this and earlier reconciliations. This report therefore
does not claim that the missing reports were reconciled. The existing register,
independent-validation report, and evidence inventory are historical secondary
evidence and were checked against current source and runtime.

## 2. Initial and final repository state

Initial and final HEAD remained `c961d9a3a70d5ab82a1c78ced8ed586f010cda33`.
Initial branch state was `main`, tracking `origin/main` at ahead `1`, behind `2`.
The working tree contained the owner changes and untracked files listed in the
initial Git status; they were preserved.

No commit, push, pull request, branch operation, tag, ref/index modification,
reset, rebase, cherry-pick, stash, clean, secret read, credential rotation,
SabiCrew implementation edit, or protected-file edit was performed.

Files created or corrected in this reconciliation:

- `uv.lock`: transitive `filelock` upgrade through `uv`.
- `tests/test_fs011_outcomes.py`: revoked-key outcome isolation regression.
- `tests/test_g_wp05b_catalogue_adapters.py`: Polar plus/minus 300-second boundary regression.
- This report.
- Existing master defect register and integrated blueprint updated with
  28 December 2026 evidence.

## 3. Reconciled original findings

| Original ID | Precise concern | Classification | Severity | Current status |
|---|---|---|---|---|
| R-01 | 4xx client/provider failure health conflation | Confirmed defect, corrected | High | Corrected and regression-tested |
| R-02 | Missing-model 404 fallback policy | Design decision plus reliability defect | Medium | Fail-fast source behavior; owner policy/test matrix incomplete |
| R-03 | LiteLLM package/Compose version skew | Confirmed compatibility defect | Medium-High | Open; owner-approved pinning required |
| R-04 | Caller-supplied project ownership validation | Suspected tenant isolation weakness | High | Open; no project registry exists in the implementation |
| S1 | Cross-key outcome access | Confirmed defect, corrected | High | Key/project/lineage scope now enforced; revoked key test added |
| S2 | Tenant project_id isolation | Suspected weakness | High | Open until project ownership model exists |
| S3 | Client errors affecting provider health | Confirmed defect, corrected | High | Corrected |
| S4 | Missing-model 404 behavior | Confirmed reliability concern | Medium | Fail-fast; owner fallback policy decision remains |
| S5 | LiteLLM version mismatch | Confirmed defect | Medium-High | Open |
| S6 | Polar timestamp/replay freshness | Confirmed defect, corrected | High | Five-minute tolerance and signature replay coverage implemented |
| S7 | Credential rotation and penetration test status | Owner-controlled requirement | High for public exposure | External and operational; no live action performed |
| S8 | Dependency vulnerability triage | Confirmed evidence gap | Critical/High/Medium/Low | Current Trivy run completed; orjson and secrets remain |
| S9 | Fast failures improving latency score | Confirmed defect, corrected | Medium | Failed/interrupted observations excluded |
| U-01 | Outcome two-identity isolation | Confirmed defect, corrected | High/Medium | Regression-tested |
| U-02 | Admin/protocol route auth inventory | Hardening/evidence gap | Medium | Broad tests exist; route inventory remains to be closed for release |
| U-03 | Polar signature/replay/idempotency | Confirmed, corrected partially | High | Timestamp and event-id dedupe covered; live sandbox remains external |
| U-04 | Current dependency state | Confirmed evidence gap | Variable | Re-scanned and triaged |
| U-05 | Failed-request latency score contamination | Confirmed defect, corrected | Medium | Corrected |
| U-06 | Streaming failure after commitment | Confirmed contract-preserving behavior | High | No fallback after commitment; interruption evidence and usage tests exist |
| U-07 | SSRF/DNS/redirect controls | Suspected weakness/hardening requirement | High | Literal URL/metadata controls exist; connection-time DNS/rebinding/redirect proof is open |
| U-08 | Harness/MCP/subprocess/tool firewall | Optional hardening/evidence gap | Medium | Source and tests exist; hostile live boundary proof remains |
| U-09 | Persistence/startup/Redis degradation | Evidence gap | High | Unit and migration suites exist; live Redis/PG recovery remains external |
| D-01 | Phase and status documentation drift | Hardening/documentation issue | Medium | Open reconciliation work remains |
| D-02 | Empty-file/documentation claims | Historical/inaccurate documentation | Low | Current files must remain authoritative; not silently populated |
| F1 | Tenant project isolation | Suspected tenant weakness | High | Open |
| F2 | 4xx provider health | Confirmed defect, corrected | High | Corrected |
| F3 | LiteLLM version mismatch | Confirmed defect | Medium-High | Open |
| F4 | 404 fallback behavior | Confirmed reliability concern | Medium | Open owner policy |
| F5 | Admin/protocol auth enforcement | Evidence gap | High | Route tests broad but a formal route inventory is not complete |
| F6 | Rotation and penetration status | Owner-controlled requirement | High | Open |
| F7 | Documentation inconsistency | Hardening/documentation issue | Medium | Open |

## 4. Additional security findings

| # | Severity | File | Lines | Vulnerability | Confidence |
|---|----------|------|-------|---------------|------------|
| 1 | 🔴 CRITICAL | uv.lock | orjson dependency | orjson 3.12.0 is reported for CVE-2026-120506; no fixed version is reported | 10/10 |
| 2 | 🟠 HIGH | uv.lock | orjson dependency | orjson 3.12.0 is reported for CVE-2026-111182 and CVE-2026-111186 | 10/10 |
| 3 | 🟡 MEDIUM | uv.lock | orjson dependency | orjson 3.12.0 is reported for CVE-2026-111189 | 10/10 |
| 4 | 🔴 CRITICAL | .env | secret pattern | A credential-shaped HuggingFace/OpenAI pattern is present; validity unknown and not inspected | 9/10 |
| 5 | 🔴 CRITICAL | the owner's local .env backup | secret pattern | Credential-shaped HuggingFace/OpenAI patterns are present; validity unknown | 9/10 |
| 6 | 🟡 HIGH | .pytest_cache/v/cache/nodeids | Slack pattern | Stale pytest-node cache may contain a pattern; not proof of a live credential | 8/10 |
| 7 | 🔴 CRITICAL | artifacts/operation-glasshouse-g-wp05b-2026-12-23/no-secret-scan.txt | AWS pattern | Existing artifact contains AWS credential-shaped patterns; validity unknown | 9/10 |
| 8 | 🟠 HIGH | src/sabiroute/api/admin.py | create_client_api_key | Tenant project ownership is not established by a project registry | 8/10 |
| 9 | 🟠 HIGH | src/sabiroute/config/models.py | provider URL validation | DNS/rebinding/redirect reachability is not validated at connection time | 8/10 |

Continuation findings:

- `.gitignore` already protects `.env*`, `.pytest_cache/`, and local caches.
- CI has no secret or dependency vulnerability scan step.
- orjson 3.12.0 is transitive through LiteLLM 1.110.2.
- No direct orjson import was found in the installed LiteLLM source. This does
  not prove the dependency is unreachable.
- No fixed orjson release is reported; replacement was not forced.

Additional medium hardening opportunities and evidence gaps are tracked in the
master defect register rather than repeated here.

## 5. Outcome, rotation and Polar verification

Outcome isolation is present in the HTTP and direct library layers:

- API reads/writes pass `key_id`, `project_id`, and `lineage_id`.
- Requests are resolved through `_REQUEST_USAGE` ownership.
- Different lineages in the same project remain isolated.
- Rotated replacement keys share lineage and may read historical outcomes.
- Revoked keys are denied at authentication.
- A new revoked-key outcome API regression was added and passes.

Polar webhook verification now rejects missing, malformed, stale, future, and
invalid-signature events before payload normalization. Boundary tests cover
plus/minus 300 seconds and reject 301 seconds. Event-ID dedupe uses canonical
provider-prefixed payment-event keys and ledger idempotency keys. Duplicate
route tests pass, but live concurrent webhook delivery remains an external
integration requirement.

## 6. orjson and dependency provenance

Current provenance:

```text
SabiRoute -> litellm[proxy,extra_proxy] -> orjson 3.12.0
```

Evidence:

- `uv tree --invert orjson` identifies LiteLLM 1.110.2 as the immediate parent.
- orjson is not directly imported in SabiRoute source.
- LiteLLM is an execution dependency and can receive provider and proxy data.
- Trivy reports three critical/high findings plus one medium finding.
- Trivy reports no fixed orjson version for the installed package.
- Replacement/removal must preserve LiteLLM compatibility and was not forced.

This is a dependency-blocked upstream risk, not a proof that SabiRoute reaches
the vulnerable function. It is also not proof of unreachability.

## 7. Secret-scan disposition

No matched string or credential value is reproduced here.

- `.env` and `the owner's local .env backup`: credential-shaped patterns; remain protected and untracked.
- `.pytest_cache/v/cache/nodeids`: stale test-node-cache pattern; treat as artifact, not a live secret.
- named artifact: AWS credential-shaped pattern; owner must determine whether it is fixture, stale, or valid.

The repository ignore rules cover `.env*` except `.env.example`. CI secret-scanning
coverage should be measured explicitly before public release.

## 8. Test and scan evidence

| Command | Result |
|---|---|
| `./.venv/bin/python -m pytest -q --ignore=tests/test_harness_conformance_r2b.py` | 5505 passed, 11 skipped, exit 0 |
| Focused outcome/billing/security suite | 67 passed, exit 0 |
| Outcome and Polar boundary regressions | 40 passed, exit 0 |
| `uv lock --check` | exit 0 |
| `uv sync --locked --group dev` | exit 0 |
| Post-remediation Trivy FS scan | 4 orjson vulns, 7 secret patterns; exit 0 |
| Original unfiltered suite after dev packages were restored | SabiCrew pin-drift tests remain outside the SabiRoute core suite |

The first full-suite run was contaminated by removing pytest/OTel packages mid-run
with `uv sync --locked --no-dev`; that run is not a valid post-change full-suite
result. The later clean suite is a valid core-SabiRoute result excluding the
known SabiCrew conformance file.

## 9. Remaining owner decisions

- Confirm canonical project/tenant ownership semantics and project registry.
- Approve an authoritative LiteLLM pin and clean Compose/API compatibility check.
- Decide missing-model 404 fail-fast versus fallback policy.
- Verify and rotate only if the owner confirms live credential compromise.
- Decide or constrain the orjson mitigation and upstream compatibility window.
- Commission external penetration testing and credential-rotation record.
- Approve public Cloud/billing/backup/monitoring scope and evidence gates.

## 10. Recommended next bounded batch

1. Complete project ownership validation with a real project registry or explicitly
   defer project-scoped tenant keying from OSS v1.
2. Add connection-time DNS/rebinding/redirect tests and a narrowly scoped HTTP
   boundary fix.
3. Restore or align LiteLLM across package and Compose with owner approval.
4. Add live Redis/PostgreSQL migration/recovery evidence.
5. Re-run Trivy and secret scanning after credential/fixture classification.
