# SabiRoute WP-00 - Evidence, Validation and Scope Matrix

**Candidate:** `main` at `c961d9a3a70d5ab82a1c78ced8ed586f010cda33`
**Date:** 2026-12-28
**Mode:** planning only

## 1. Evidence standards

- Source existence is not runtime proof.
- A passing unit test is not provider or deployment proof.
- Historical suite counts are not current evidence.
- A source-only suspected vulnerability is not confirmed exploitation.
- Default-off is not an exclusion and does not remove a security review obligation.
- An owner acceptance is separate from implementation, test execution and live validation.

## 2. Existing evidence to date

| Area | Existing evidence | Revision/date | Reproducible now | Limitation |
|---|---|---|---|---|
| Gateway/routing source | Source plus test files | Various; source candidate `c961d9a3` | Tests exist, no current run | No suite result |
| Health/cooldown | `tests/test_health.py`, source logic | Historical/current source | Source reproducible; runtime not run | 4xx behavior needs controlled provider input |
| Tenant isolation | `tests/test_s2_tenant_scoped_keys.py` | Existing; candidate likely | Test file exists | No cross-project collision test identified |
| Outcomes | `tests/test_fs011_outcomes.py` | Existing | Test file exists | No two-key isolation test identified |
| Streaming/cancel | `tests/test_completions_cancellation.py`, `test_completions_cancellation_matrix.py` | Existing | Test files exist | No current run |
| Redis/PostgreSQL | Redis/PostgreSQL test files | Existing | Environment-dependent | Services unset in this session |
| Migration/recovery | `tests/test_deployment_migration_contract.py`, `test_recovery_shutdown.py` | Existing | Disposable environment required | No fresh run |
| Billing | Checkout and route test files | Existing | Test files exist | No sandbox/live money proof |
| SCIE-06 | Local JSON evidence | 2026-12-24; HEAD `0c101c56` | Artifact exists | Not current candidate; local developer tool |
| Dashboard | Browser/static/a11y artifacts | Historical | Static and test files exist | No fresh candidate verification |
| LiteLLM | Package/Compose source | Current candidate | Source confirms mismatch | Runtime not checked |
| Dependency vulnerability | No current triage artifact supplied | Historical/stale risk | Not run | Current state unknown |

## 3. Required evidence by finding family

| Finding family | Exact reproduction or proof | Closure evidence |
|---|---|---|
| S1 outcome isolation | Issue key A and key B, seed separate logical requests, call read/write/query and inspect aggregate/export | 200/403/404 matrix, database row ownership and test log |
| S2 tenant/project isolation | Tenant A creates key, tenant B supplies/guesses tenant A project, cache/memory/tool policy are probed | Cross-org, cross-workspace and cross-project test log |
| S3 4xx health | Mock provider returns 400/401/403/404/422/429/500/timeout in turn | Failure counts, cooldown state and routing result |
| S4 missing model | Unknown model, known model plus missing route/deployment, and provider 404 | HTTP status and fallback decision log |
| S5 LiteLLM | Clean install with chosen package/lock/image | Identical version/digest and successful chat request |
| S6 Polar replay | Signed stale/future/replay events with same event ID | Accepted/rejected state and one ledger credit |
| S7 credentials/pen test | Owner-issued records | Rotation log and signed pen-test/closure report |
| S8 dependency scan | Current package/container scan | Dated SARIF/JSON plus severity owner disposition |
| S9 failed latency | Controlled same-size success/failure benchmark | Rankings and outcome-separated latency records |
| RT-01 streaming | Provider interrupts before, at and after first byte | Final status, bytes, fallback attempts and usage |
| RT-02 cancellation/deadline | Client abort and deadline before provider completion | 499/503, health unchanged and cleanup complete |
| DB-01 recovery | Fresh migration, restart, stop, incompatible schema and restore | State-before/after and readiness status |
| SEC-01 SSRF/DNS | Public, private, loopback, metadata and rebinding DNS cases | Refused/allowed decision log |
| SEC-02 dashboard credential | XSS-adjacent browser storage threat model | Storage decision or exploit test |
| SEC-03 audit durability | Generate audit rows, restart and read | In-memory-only or durable contract evidence |
| BILL-01 billing | Paystack/Polar sandbox signatures and amounts | Ledger idempotency and mismatch report |
| SS-01 to SS-07 | Render, inspect JSON and reconcile docs | Exact value/schema/a11y and status checks |
| PRO-01 provider support | Run conformance/harness for each claimed provider | Provider matrix with account/currency/credential state |

## 4. Test and environment inventory

Required test classes:

- source/static unit tests;
- mock-provider integration tests;
- ASGI streaming tests;
- PostgreSQL integration tests;
- Redis integration tests;
- SQLite tests where SQLite is supported;
- cross-key/cross-tenant security tests;
- replay/idempotency billing tests;
- clean-install/container tests;
- dependency and container scans;
- browser and accessibility tests;
- backup and restore drills;
- concurrency/race tests;
- provider-controlled live tests;
- penetration test when public exposure is approved.

Environment requirements:

- Python 3.11-3.13 in `.venv`;
- `uv` for dependency operations;
- disposable PostgreSQL;
- disposable Redis;
- disposable mock provider;
- Docker/Compose daemon;
- provider credentials only in explicit, spend-capped operator environment;
- Polar/Paystack sandbox credentials only when owner authorizes;
- no `.env` values may be printed or committed.

## 5. Scope register

| Function | Status | Owner decision needed |
|---|---|---|
| Gateway request lifecycle | Included in OSS v1 | None beyond compatibility matrix |
| OpenAI/Anthropic protocol interfaces | Included if compatibility claims are retained | Supported versions and clients |
| Tenant/organization plane | Included if enabled or distributed | Default-off does not remove isolation decision |
| Outcome capture | Included only if isolation gates pass | Whether it ships default-off or excluded |
| Caching/memory | Included optional functionality | Security scope and default policy |
| SCIE/context intelligence | Optional/deferred by feature | Whether each feature ships in distribution |
| SabiCrew/harness | Excluded from WP-00 | Separate active remediation |
| Billing/wallet | Included optional; not OSS core | Explicit hosted/pre-enablement gate |
| Hosted cloud | Deferred | Public operational approval |
| Shared inference/Free Pool | Deferred | Provider terms and hosted infrastructure |
| ML routing/training | Deferred/blocked | Training authorization |
| Dashboard/portal | Included surface | Accessibility and public exposure |
| Protocol adapters | Optional and independently gated | Client/provider conformance |

## 6. SabiCrew exclusion boundary

SabiCrew implementation is not included in this remediation programme. The programme records only shared-boundary risks that could affect gateway security or routing:

- direct MCP server naming in a harness seat;
- tenant/project identity use;
- gateway auth key and provider credential handling;
- tool-proxy and subprocess boundaries.

These entries are handoff references for SabiCrew's dedicated remediation, not a SabiCrew implementation scope.
