# SabiRoute OSS v1 --- Deployment and Release Master Plan

**Document ID:** `SABIROUTE-OSS-V1-DEPLOYMENT-MASTER-PLAN`\
**Version:** 1.0\
**Date:** 30 December 2026\
**Status:** Planning baseline --- not an implementation authorization\
**Product:** SabiRoute Self-Hosted Community\
**Repository:** `github.com/yourfavCHEFP/SabiRoute`\
**Audit candidate reference:** `main` /
`c961d9a3a70d5ab82a1c78ced8ed586f010cda33`

------------------------------------------------------------------------

## Document control and controlling decision

This document consolidates the OSS v1 Evidence-First Release Inventory,
the 30 December 2026 OSS scope/release-readiness audit, the
comprehensive defect/security investigation and file-by-file handoff
material, the WP-00 Master Defect Register material, historical phase
evidence, and the owner's latest direction.

It defines the intended OSS v1 product, supported scope, deployment
target, packaging questions, route contract, release gates, evidence
requirements and future work-package sequence. It does not claim that
the current repository is release-ready or that deployment has occurred.

**Controlling owner direction:** an earlier audit in `Info.md`
recommended a conditional start to bounded OSS v1 implementation. The
owner subsequently gave a later, explicit instruction: **do not proceed
with OSS v1 implementation; continue investigating and fixing SabiRoute
defects and security issues first.** That later instruction supersedes
the older conditional-go recommendation.

Therefore: - This is a planning and preservation document only. - It
does not authorize source, route, package, dependency, workflow,
deployment or Git changes. - It does not authorize a release candidate,
public exposure, tag or publication. - Owner-gated decisions remain open
until explicitly decided. - Historical test and scan results must not be
represented as fresh release-candidate evidence. - The WP-00 Master
Defect Register remains the canonical defect record; this document does
not replace or close findings.

## Current verdict

  -----------------------------------------------------------------------
  Area                                Status
  ----------------------------------- -----------------------------------
  Product proposition                 Identifiable and coherent

  Intended OSS v1 scope               Defined at planning level

  Current release boundary            Not reconciled

  Default route exposure              Not acceptable as presently
                                      evidenced

  Wheel/container boundary            Owner decision required

  Clean installation and deployment   Not established for a release
  proof                               candidate

  LiteLLM package/proxy alignment     Open

  Current proxy image vulnerability   Open
  disposition

  Authentication and budgets          Partial / historical evidence

  Routing and fallback                Partial / historical evidence

  Security and supply-chain gate      Not met

  Documentation/evidence bundle       Not release-grade

  Release-candidate readiness         **NO-GO**

  Public release/public exposure      **NOT AUTHORIZED**

  OSS v1 implementation               **NOT AUTHORIZED by latest owner
                                      direction**
  -----------------------------------------------------------------------

------------------------------------------------------------------------

# 1. Product definition

## 1.1 Product proposition

The first OSS release should establish one dependable proposition:

> A self-hosted, MIT-licensed AI gateway that authenticates requests,
> enforces budgets, selects eligible providers, routes OpenAI-compatible
> requests, handles bounded fallback, and gives operators trustworthy
> visibility.

Product identity:

> **SabiRoute decides. LiteLLM executes. Evidence guides the path.**

SabiRoute owns policy, capability and health eligibility, deterministic
route selection, bounded fallback decisions, usage/cost provenance and
operator-facing evidence. LiteLLM is the current provider-execution
engine.

## 1.2 Strategy alignment

-   **Topic 6:** Self-Hosted Community is the open-source foundation;
    Cloud and Enterprise are separate experiences on the shared
    platform.
-   **Topic 7:** Open-Source Core + Commercial Services, MIT Everywhere,
    governed contributions and protected branding.
-   **Topic 8:** SabiRoute owns routing intelligence and the
    customer-facing aggregation layer; LiteLLM executes provider
    requests. Routing remains policy-first and commercially neutral.

These strategy statements do not authorize Cloud, payment processing,
billing or public release.

## 1.3 What v1 must prove

A self-hosting operator must be able to:

1.  Install using reproducible, documented steps.
2.  Configure provider credentials without exposing them to clients.
3.  Issue, rotate and revoke SabiRoute client keys.
4.  Protect operator routes with separate admin authentication.
5.  Enforce per-key budgets and rate limits on the real request path.
6.  Discover only models available to the authenticated key.
7.  Apply policy and capability constraints before provider selection.
8.  Filter unhealthy or cooling-down deployments.
9.  Perform bounded, evidence-backed fallback.
10. Inspect usage, latency, errors, routing decisions and cost
    provenance.
11. Upgrade and recover using documented procedures.
12. Operate without Cloud, SabiChat, Compass, SabiCrew, billing, FX,
    Free Pool, ML training, durable queue replay or optional
    intelligence features.

## 1.4 Claims that must not be made

Do not claim: - all configured providers/model aliases are live and
verified; - learned or ML routing is a production capability; - external
exactly-once provider execution; - durable queue replay or durable
idempotency guarantees; - Cloud, Compass, SabiChat, SabiCrew, billing,
wallet, FX or Free Pool availability; - verified RTK comparative
savings; - universal provider capability coverage; - production/public
readiness from historical local Compose evidence alone.

------------------------------------------------------------------------

# 2. Scope classification

The categories below describe the intended supported product surface.
They do not establish implementation completeness or safety merely
because a feature is configured off.

## 2.1 MUST-SHIP

  -------------------------------------------------------------------------------
  Area                    Required capability           Release condition
  ----------------------- ----------------------------- -------------------------
  Gateway                 Startup, typed configuration, Clean install and RC
                          provider adapter and request  tests
                          lifecycle

  API                     OpenAI-compatible             Contract and error-path
                          `POST /v1/chat/completions`   tests

  Discovery               `GET /v1/models`              Correct key-specific
                                                        catalogue

  Authentication          Client key and separate admin Invalid, revoked and
                          authentication                cross-role denial tests

  Key lifecycle           Issuance, rotation,           Plaintext returned once;
                          revocation                    persistence verified

  Budgets                 Per-key spend limits and      Actual request-path
                          usage accounting              enforcement

  Rate limits             Per-key request limits        Actual request-path and
                                                        outage tests

  Routing                 Policy-first deterministic    Eligibility order and
                          route selection               constraints verified

  Capabilities            Capability-aware selection;   No inferred unsupported
                          unknown remains unknown       capability

  Health                  Provider health and cooldown  Controlled
                          filtering                     failure/recovery tests

  Fallback                Bounded retry/fallback        No unsafe retry of
                                                        ambiguous/non-retryable
                                                        operations

  Persistence             Required PostgreSQL-backed    Fresh, repeat and upgrade
                          state and migrations          migration proof

  Telemetry               Request, usage, latency and   Provenance and privacy
                          error visibility              verified

  Decision evidence       Explainable routing records   No secret leakage

  Cost provenance         Actual, estimated and unknown Unknown remains
                          distinction                   null/unknown

  Dashboard               Read-only operator view over  Exact asset and
                          protected admin APIs          access-control tests

  Deployment              Dockerfile, Compose topology  Clean build and Compose
                          and health checks             verification

  Documentation           Quickstart, deployment,       Links and commands
                          configuration, security and   verified
                          troubleshooting

  Verification            Tests, CI and release         Fresh full matrix on
                          evidence                      exact candidate
  -------------------------------------------------------------------------------

## 2.2 OPTIONAL / OPT-IN

Optional capabilities must be genuinely default-off and absent from the
default route set unless explicitly approved:

-   Anthropic Messages (`/v1/messages`) and OpenAI Responses
    (`/v1/responses`);
-   A2A, MCP and standalone MCP plugin;
-   SCIE and its fourteen modules;
-   memory features;
-   OpenTelemetry;
-   advanced/semantic caching;
-   local-model fallback;
-   playground and protocol diagnostics;
-   selected developer tools;
-   synthetic benchmarks and shadow evaluation;
-   Grafana dashboard definitions;
-   optional agent protocol integrations.

**Default-off is not equivalent to absent.** A mounted, reachable route
is part of the attack surface even if unused by the quickstart.

## 2.3 DEFER

Outside the supported OSS v1 product promise:

-   Compass customer console;
-   Cloud account plane and workspace governance;
-   SabiChat registration, auth, conversations and UI;
-   billing, checkout, wallet, FX and payment webhooks;
-   Free Pool;
-   Enterprise controls, SSO and compliance;
-   SabiCrew harness, seats, supervisor and remote hosts;
-   ML training, traffic distillation and learned routing;
-   outcome capture and future training workflows;
-   durable offline jobs, batch scheduling and queue replay;
-   advanced asynchronous execution;
-   Cloud legal/pricing publication surfaces.

Deferred functionality must not remain accidentally reachable through
the default application.

## 2.4 EXCLUDE from public release archive

Do not package: - `.git/`; - `.env`, `the owner's local .env backup` or real
credentials; - `__pycache__/`, `*.pyc`, `.DS_Store`; - local diagnostic
logs; - `docs/business.zip` and internal business archives; -
`.claude/`, `.mcp.json` and local agent state; - internal
monitoring/replay UI; - unreviewed `reports/` and `artifacts/`; -
internal audit/review and competitor research directories; - internal
approval and phase-tracking registers unless approved; - SCIE planning
agendas/internal build plans; - fixed-fixture
`web/dashboard/landing.html`, `landing.css`, `landing.js`; -
maintainer-only workflows unless separately reviewed and approved.

Every public path still requires ownership, licensing, secret and
publication review.

------------------------------------------------------------------------

# 3. Architecture and deployment target

## 3.1 Intended request path

``` text
Client
  -> SabiRoute API
  -> Client authentication
  -> Policy and request classification
  -> Capability eligibility
  -> Provider health/cooldown eligibility
  -> Deterministic routing engine
  -> Bounded fallback controller
  -> LiteLLM provider-execution proxy
  -> Configured provider
  -> Response + usage + decision evidence
```

SabiRoute owns the routing decision. LiteLLM executes the provider
request. The release must preserve this boundary.

## 3.2 Runtime services

  -----------------------------------------------------------------------
  Service                 Responsibility          Intended treatment
  ----------------------- ----------------------- -----------------------
  SabiRoute API           Auth, policy, routing,  Required
                          fallback, telemetry and
                          admin API

  LiteLLM proxy           Provider execution      Required in current
                                                  architecture;
                                                  version/digest
                                                  unresolved

  PostgreSQL              Durable key, usage and  Required for documented
                          required app state      production-like
                                                  topology

  Redis                   Rate-limit and selected Required where selected
                          shared ephemeral state  configuration depends
                                                  on it; outage behavior
                                                  explicit

  Operator dashboard      Read-only view over     Required if included in
                          authenticated admin     supported surface
                          APIs
  -----------------------------------------------------------------------

Final topology must be based on a clean Compose deployment. Historical
Compose proof is insufficient for RC approval.

## 3.3 Trust boundaries

-   Client requests authenticate with SabiRoute client keys.
-   Operator routes require the SabiRoute admin credential or explicitly
    approved operator identity.
-   Provider credentials remain server-side.
-   LiteLLM's internal credential is not a client credential.
-   PostgreSQL and Redis must not be unnecessarily published.
-   LiteLLM is not safe merely because the observed Compose port was
    loopback-bound.
-   Operator-configurable outbound URLs require connection-time SSRF,
    DNS-rebinding and redirect protection.
-   CORS policy must be documented; absence of CORS middleware is not
    access control.
-   Health responses must disclose no secrets or sensitive topology.

## 3.4 Required deployment behavior

Prove fresh installation, explicit/repeatable migration, accurate
readiness, useful liveness, fail-closed dependency behavior, documented
Redis outage behavior, safe restart/shutdown, absence of excluded
routes, read-only dashboard behavior and no dependency on durable
idempotency activation or queue replay.

------------------------------------------------------------------------

# 4. Default API and route contract

The target route set below is a proposal. Every route still requires
route-by-route authentication verification.

## 4.1 Proposed MUST-SHIP routes

  -----------------------------------------------------------------------------------
  Route                               Purpose                 Access
  ----------------------------------- ----------------------- -----------------------
  `GET /health`                       Minimal health summary  Public, non-sensitive

  `GET /health/live`                  Liveness                Public, minimal

  `GET /health/ready`                 Readiness               Public/internal,
                                                              non-sensitive

  `POST /v1/chat/completions`         Primary inference       Valid client key

  `GET /v1/models`                    Model discovery         Valid client key;
                                                              key-filtered

  `GET /admin/health`                 Operator health         Admin auth

  `GET /admin/metrics`                Metrics                 Admin auth

  `GET /admin/latency`                Latency                 Admin auth

  `GET /admin/errors`                 Error visibility        Admin auth

  `GET /admin/usage`                  Usage visibility        Admin auth

  `/admin/api-keys` lifecycle routes  Key management          Admin auth

  `/admin/api-keys/{id}/budget`       Budget control          Admin auth

  `/admin/api-keys/{id}/rate-limit`   Rate-limit control      Admin auth

  `/admin/capabilities`,              Routing evidence        Admin auth
  `/admin/decisions`

  `/admin/cost/reconciliation`        Cost provenance         Admin auth

  `/admin/dashboard`                  Operator dashboard      Admin auth; read-only
                                                              UI
  -----------------------------------------------------------------------------------

The route audit must identify any additional mutation endpoints. A
read-only dashboard does not make the entire admin API read-only.

## 4.2 Excluded/default-absent surfaces

  -------------------------------------------------------------------------
  Surface                   Intended treatment      Existing audit
                                                    observation / required
                                                    outcome
  ------------------------- ----------------------- -----------------------
  SabiChat                  Exclude                 `chat_router` found
  registration/auth                                 mounted
                                                    unconditionally;
                                                    registration lacked
                                                    router-level auth.
                                                    Default route must be
                                                    absent and return 404.

  SabiChat                  Exclude                 Remove from default
  conversations/quota                               mount set; test absent.

  SCIE routers              Defer/optional          Several found mounted
                                                    unconditionally; gate
                                                    or physically exclude.

  Memory routers            Defer/optional          Memory/proposal routers
                                                    found mounted; inspect
                                                    each route and gate.

  MCP `/mcp`                Defer/optional          Found mounted by
                                                    default; client-key
                                                    auth alone does not
                                                    prove firewall safety.

  A2A/harness               Exclude/defer           Must not be in default
                                                    route set.

  Tenant/org/workspace      Exclude                 Cloud account plane
                                                    only.

  Wallet/checkout/payment   Exclude                 Cloud/billing only; no
  webhooks                                          enablement.

  `/portal` and Compass     Exclude                 Customer console, not
  assets                                            operator dashboard.

  SabiChat `/app` assets    Exclude                 Separate product
                                                    surface.

  Legal/pricing pages       Exclude pending         Do not publish
                            approval                unapproved material.

  Shared-inference GET/PUT  Owner decision          Admin-authenticated;
                                                    decide use and scope.

  Gateway restart/shutdown  Owner decision          High-impact operations;
                                                    not default operator
                                                    workflow without
                                                    explicit approval.

  Outcomes API              Owner                   Ownership correction
                            decision/default-off    does not itself approve
                                                    inclusion.

  Queue/durable replay      Exclude                 Not a v1 promise;
                                                    activation/replay
                                                    remain prohibited.
  -------------------------------------------------------------------------

## 4.3 Route contract tests

The release suite must enumerate every registered route/method, assert
the exact approved default set, assert excluded routes return 404,
verify authentication on every protected route, test client/admin
credential separation, verify static mounts do not expose
Compass/SabiChat, and prove optional flags do not silently enable
excluded routes.

------------------------------------------------------------------------

# 5. Source, wheel, container and archive boundary

## 5.1 Core source candidates

Subject to import/artifact analysis:

-   `src/sabiroute/main.py`, `gateway.py`;
-   `src/sabiroute/api/completions.py`, `api/health.py`;
-   core `providers/`, `routing/`, `security/`, `config/`;
-   `capabilities.py`, `policy.py`, `migrate.py`;
-   core `monitoring/`;
-   `decisions.py`, `evidence.py`, `cost.py`, `quotas.py`;
-   required admin API modules only;
-   `config/routes/`, `config/policies/`, reviewed `config/config.yaml`;
-   verified operator dashboard assets only;
-   maintained tests and selected verification scripts;
-   core operational documentation.

## 5.2 Optional source candidates

-   `src/sabiroute/context_intelligence/`
-   `src/sabiroute/request_transform/`
-   `src/sabiroute/memory/`
-   advanced cache modules
-   `protocols/messages.py`, `protocols/responses.py`
-   `agent_protocols/`, `mcp/`
-   `api/playground.py`
-   OpenTelemetry
-   `observability/grafana/`
-   `benchmarks/routing/`

## 5.3 Deferred source candidates

-   `web/compass/`, `api/portal.py`;
-   tenant admin, tenant budget and tenant wallet modules;
-   `billing/`, `cloud/`, `payments/`, `legal/`, `freepool/`;
-   `chat/`, SabiChat API/UI;
-   `harness/` and seat CLIs;
-   `jobs/`, `queue/`, `outcomes.py`;
-   ML training/distillation modules;
-   `plugins/sabicrew/`.

SabiCrew implementation is a separate-project boundary. The paths above
are a release-boundary classification, not permission to inspect
SabiCrew implementation.

## 5.4 Current packaging conflict

The 30 December audit observed: - `pyproject.toml` wheel target
`packages = ["src/sabiroute"]`, packaging the whole package tree; - main
project scripts include `sabiroute` and `sabicrew`; - Dockerfile copies
`src/`, `config/` and `web/`; - the copied web tree includes operator
dashboard, Compass and SabiChat assets; - `mcp` is a core dependency
although MCP is intended to be optional.

Documentation-only exclusion does not remove deferred modules from the
wheel/image.

## 5.5 Owner decision: packaging

**Option A --- MIT monorepo release:** ship integrated source under the
repository MIT model, but strictly define supported v1 surfaces, gate
excluded routes, exclude unapproved plugins/assets from release archive
and document unsupported capabilities.

**Option B --- Narrow gateway distribution:** physically exclude Cloud,
SabiChat, SabiCrew, billing, payments and other deferred modules from
wheel/container, with a minimal import graph and explicit distribution
boundary.

The earlier audit preferred Option B as a long-term architecture but
required measurement first. This plan does not choose for the owner.

Required evidence: actual core import graph, runtime imports exercised
by request path, built wheel contents, built container contents,
entry-point/plugin metadata, dependency graph, tests proving core works
without deferred packages, and exact modules that cannot yet be
separated.

No packaging refactor or exclusion is authorized here.

------------------------------------------------------------------------

# 6. Provider support and routing policy

## 6.1 Provider support statement

> SabiRoute supports configured and tested provider integrations,
> subject to the customer's own credentials, provider availability and
> model capabilities.

Phase 02 recorded six of fourteen aliases returning real completions on
23 November 2026. Eight were blocked or unverified; six required
funding. This is historical evidence, not a current provider matrix.

## 6.2 Routing requirements

-   Apply customer constraints and policy before provider selection.
-   Base capability eligibility on evidence; unknown stays unknown.
-   Filter health/cooldown deterministically.
-   Make route selection explainable.
-   Bound fallback by explicit policy.
-   Do not retry non-retryable failures.
-   Do not replay interrupted streams unsafely.
-   Distinguish actual, estimated and unknown cost.
-   Tie usage and telemetry to the same request identity.
-   Never claim success when provider outcome is ambiguous.

## 6.3 Provider failure policy --- owner decision required

The audit observed 401/403/429 in the retryable status set, 404
excluded, and auth failures excluded from provider-health failure
classification. Persistent invalid provider credentials may therefore
cause repeated retry/fallback behavior.

An engineering agent must not invent the policy. Owner decisions are
required for:

  -----------------------------------------------------------------------
  Condition                           Decision required
  ----------------------------------- -----------------------------------
  404                                 Fail fast, or fallback only for a
                                      defined missing deployment/model
                                      condition

  429                                 Retry/cooldown behavior, respecting
                                      provider retry hints and bounds

  Persistent 401/403                  Fail-fast, alert, cooldown or
                                      another explicit behavior

  400/422                             Confirm non-retryable behavior

  Timeout/transport                   Define ambiguous outcome and safe
                                      fallback boundary

  Stream interruption                 Define whether retry is prohibited
                                      after invocation may have begun
  -----------------------------------------------------------------------

Then create a deterministic matrix with unit and request-path tests.

------------------------------------------------------------------------

# 7. Authentication, budgets, persistence and dashboard

## 7.1 Credential classes

  -----------------------------------------------------------------------
  Credential              Purpose                 Must never be treated
                                                  as
  ----------------------- ----------------------- -----------------------
  SabiRoute client key    Application inference   Admin/provider
                          auth                    credential

  SabiRoute admin         Operator API auth       Client API key
  credential

  Provider credentials    SabiRoute/LiteLLM       Client-visible value
                          provider auth

  LiteLLM internal        SabiRoute-to-LiteLLM    Client key/dashboard
  credential              auth                    token
  -----------------------------------------------------------------------

## 7.2 Required tests

-   Missing/invalid/revoked client key fails closed.
-   Admin key cannot be used as client key.
-   Client key cannot access admin routes.
-   Plaintext key returned only at creation/rotation and not recoverable
    from storage.
-   Rotation and revocation work across restart.
-   Model allowlists enforced before provider execution.
-   Every admin route has explicit auth.
-   Cross-tenant behavior is not claimed unless tenant surfaces are
    included and verified.

## 7.3 Budgets and rate limits

-   Budget enforcement occurs on actual inference path before configured
    limit is exceeded.
-   Usage accounting distinguishes known and unknown cost.
-   Rate limit is tested on actual request path.
-   Redis persistence and outage behavior are documented.
-   Restart behavior is tested.
-   Redis-independent routes remain independent only where explicitly
    designed.
-   Free Pool allowance is not confused with API-key quota.

## 7.4 Dashboard boundary

The operator dashboard is distinct from Compass.

-   Candidate: `web/dashboard/index.html` and verified dashboard assets.
-   Candidate route: `/admin/dashboard`.
-   Dashboard should be read-only; underlying admin endpoints still
    require authentication.
-   `web/dashboard/landing.html`, `landing.css`, `landing.js` are
    fixed-fixture demo assets, not live provider dashboard; exclude from
    core dashboard.
-   Compass (`web/compass/`, `/portal`) is deferred.

Operation Lantern's later owner sign-off recorded 211 targeted tests,
accessibility 26/26, table probe 12/12, visible focus and no CSP/console
events. This is historical dashboard evidence, not a substitute for
fresh RC browser/accessibility verification.

------------------------------------------------------------------------

# 8. SCIE and optional extension policy

SCIE is substantial work but must not become mandatory for OSS v1.
Phases 64--77 remain optional.

Preserve these rules: - SCIE root disabled by default. - `mode=OBSERVE`
safe default. - No lossy transformation without valid recovery object. -
No compression inside protected cached prefix. - No compression on
tool-bearing routes until required tool-pairing decision is resolved. -
No inferred cache hits. - No combined savings number across separate
savings buckets. - Unknown price remains unknown/null. -
`training_authorized` remains false. - No verified RTK comparison claim:
recorded benchmark says RTK unavailable and has no RTK
binary/version/path or measured comparison. - SCIE-07 uses an
approximation benchmark, not verified third-party comparator. - Phase 75
is self-host control-plane hooks, not full Cloud tenant/quota/org
governance.

------------------------------------------------------------------------

# 9. Plugins and licensing

## 9.1 MCP plugin

The audit observed `plugins/sabiroute-mcp/pyproject.toml` declaring:

``` toml
license = { text = "Proprietary" }
```

This conflicts with root MIT and MIT Everywhere strategy. Do not
represent the plugin as an MIT OSS v1 component until the owner resolves
licensing and metadata.

The audit also recorded registry inconsistency: `plugins/index.json`
says `sabiroute-mcp` is not registered while `plugins/README.md` says it
is. Reconcile before plugin publication.

## 9.2 SabiCrew plugin

Exclude `plugins/sabicrew/`. Do not inspect or modify its implementation
as part of SabiRoute work.

## 9.3 Third-party notices

No `NOTICE` file was found in the cited audit. Review bundled notices
and transitive licence obligations before publication.

------------------------------------------------------------------------

# 10. Phase 00--87 disposition

This is a scope map, not a claim that all phases are complete or freshly
verified.

## 10.1 Phases 00--20 --- Gateway foundation

  -----------------------------------------------------------------------------
                         Phase Focus / recorded state     OSS v1
  ---------------------------- -------------------------- ---------------------
                            00 Architecture/environment   MUST-SHIP
                               --- Complete

                            01 Basic LiteLLM gateway ---  MUST-SHIP
                               Complete

                            02 Provider expansion --- in  MUST-SHIP, verified
                               progress; historical 6/14  scope only
                               live

                            03 Model registry ---         MUST-SHIP
                               Complete

                            04 Virtual models/policies    MUST-SHIP
                               --- Complete

                            05 Fallback --- historical    MUST-SHIP; repeat
                               OpenAI 429 → NVIDIA NIM    proof

                            06 Health/cooldown            MUST-SHIP; repeat
                                                          proof

                            07 Observability              MUST-SHIP

                            08 PostgreSQL                 MUST-SHIP

                            09 Authentication/API keys    MUST-SHIP

                            10 Budgets/rate limits        MUST-SHIP

                            11 Capability-aware           MUST-SHIP; unknown
                               deterministic routing      remains unknown

                            12 Measured deterministic     MUST-SHIP
                               scoring

                            13 ML-assisted routing ---    DEFER
                               blocked

                            14 Benchmarking ---           OPTIONAL; no
                               comparison degenerate      competitive claims

                            15 Admin dashboard --- later  MUST-SHIP; fresh RC
                               owner sign-off             verification

                            16 Tailscale posture recorded DEFER
                               3/5

                            17 Security hardening ---     MUST-SHIP subject to
                               owner actions remain       security gate

                            18 Testing/regression         MUST-SHIP

                            19 CI/CD                      MUST-SHIP; security
                                                          controls incomplete

                            20 Historical local Compose   OPTIONAL path; no
                               proof                      public production
                                                          claim
  -----------------------------------------------------------------------------

## 10.2 Phases 21--48 --- Compatibility, evidence and SabiCrew

  ------------------------------------------------------------------------------
                         Phase Focus / recorded state      OSS v1
  ---------------------------- --------------------------- ---------------------
                            21 Supply-chain/CI hygiene --- MUST-SHIP; current
                               implemented                 security gate
                                                           incomplete

                            22 Protocol discovery spike    EXCLUDE

                            23 Capability                  MUST-SHIP
                               evidence/route-decision
                               record

                            24 Cost provenance/budget      MUST-SHIP
                               reconciliation

                            25 Failure                     MUST-SHIP
                               drills/circuit-breaker
                               state

                            26 Agent-protocol              OPTIONAL
                               compatibility

                            27 Config-as-code/setup CLI    OPTIONAL; narrow
                                                           scope

                            28 Prompt-cache                OPTIONAL; OTel off
                               passthrough/OpenTelemetry

                            29 Harness discovery spike     EXCLUDE

                            30 SabiCrew harness manifest   DEFER

                            31 SabiCrew seats              DEFER

                            32 Claude Code/Codex manifests DEFER

                            33 Memory trust boundary       OPTIONAL, default-off

                            34 Memory lifecycle            OPTIONAL, default-off

                            35 Cross-client memory MVP     OPTIONAL, opt-in

                            36 SabiCrew                    DEFER
                               supervisor/isolated
                               homes/undo

                            37 SabiCrew team spec/shared   DEFER
                               memory

                            38 SabiCrew OpenRig            DEFER
                               interoperability

                            39 SabiCrew registry/badges    DEFER

                            40 Controlled MCP tool         OPTIONAL,
                               firewall                    default-off; security
                                                           proof required

                            41 Local-model fallback        OPTIONAL,
                                                           default-off;
                                                           streaming limitation
                                                           remains

                            42 Outcome capture             DEFER; training
                                                           blocked

                            43 Shadow evaluation/synthetic OPTIONAL, default-off
                               harness

                            44 Durable offline queue       DEFER; replay
                                                           unsupported

                            45 SabiCrew messaging/queues   DEFER

                            46 SabiCrew seat dashboard     DEFER

                            47 Sandboxed execution         DEFER
                               platforms

                            48 Remote seat hosts           DEFER
  ------------------------------------------------------------------------------

## 10.3 Phases 49--63 --- Advanced features, Cloud and plugins

  ----------------------------------------------------------------------------------
                         Phase Focus / recorded state  OSS v1
  ---------------------------- ----------------------- -----------------------------
                            49 MCP/skills registry     DEFER

                            50 Automatic model         DEFER
                               onboarding/capability
                               metadata

                            51 Semantic caching        OPTIONAL, default-off

                            52 Traffic distillation    DEFER;
                                                       `training_authorized=False`

                            53 Hedged/speculative      DEFER, default-off
                               requests

                            54 Tenant                  DEFER
                               RBAC/SSO/compliance

                            55 Unified batch scheduler DEFER; queue default-off

                            56 Credits/reseller        EXCLUDE
                               margins/A2A payments

                            57 EngineClient contract   MUST-SHIP

                            58 Cloud account plane     DEFER

                            59 Billing/checkout        DEFER

                            60 Free Pool abuse         DEFER
                               controls

                            61 Production-readiness    OPTIONAL operator/release
                               gate                    tooling

                            62 MCP server/capability   OWNER-DECISION; PL-1
                               packs                   accepted, PL-4 owner-held

                            63 Route packs/TypeScript  OWNER-DECISION; PL-2/PL-8
                               client                  owner-held
  ----------------------------------------------------------------------------------

## 10.4 Phases 64--77 --- SCIE

    Phase Focus                                   OSS v1
  ------- --------------------------------------- ----------
       64 SCIE-01 contracts                       OPTIONAL
       65 SCIE-02 token accounting                OPTIONAL
       66 SCIE-03 prompt-cache intelligence       OPTIONAL
       67 SCIE-04 deterministic compression       OPTIONAL
       68 SCIE-05 CCR/recovery                    OPTIONAL
       69 SCIE-06 developer output                OPTIONAL
       70 SCIE-07 MCP context optimizer           OPTIONAL
       71 SCIE-08 query-aware retrieval           OPTIONAL
       72 SCIE-09 codebase intelligence           OPTIONAL
       73 SCIE-10 conversation context            OPTIONAL
       74 SCIE-11 semantic compression backend    OPTIONAL
       75 SCIE-12 self-host control-plane hooks   OPTIONAL
       76 SCIE-13 savings ledger                  OPTIONAL
       77 SCIE-14 per-route R6.4                  OPTIONAL

All fourteen were recorded as completed across SCIE Waves A--E. Optional
classification reflects default-off/advanced nature, not a
recommendation to delete them.

## 10.5 Phases 78--87 --- Compass and Glasshouse

  ------------------------------------------------------------------------
                         Phase Focus / recorded      OSS v1
                               state
  ---------------------------- --------------------- ---------------------
                            78 Compass customer      DEFER
                               webapp foundation

                            79 Compass               DEFER
                               auth/invitations

                            80 Tenant-scoped API     DEFER
                               keys

                            81 Compass               DEFER
                               Overview/Activity

                            82 Workspace budgets --- DEFER
                               DONE_WITH_CONCERNS

                            83 Compass Keys ---      DEFER
                               owner closure
                               recorded

                            84 Wallet/checkout       DEFER

                            85 Legal/pricing pages   DEFER
                               --- publication held

                            86 Compass customer      DEFER
                               budgets --- owner
                               closure recorded

                            87 Dual-gateway FX       DEFER
                               checkout ---
                               implementation
                               closure recorded;
                               §11.4 open
  ------------------------------------------------------------------------

### Phase 87 / Operation Glasshouse

Preserve for a later Cloud release, but do not enable for OSS v1. The
recorded architecture includes Paystack for Nigeria, Polar
internationally, USD internal wallet accounting, explicit presentment
currency, server-side provider selection, locked FX quotes, append-only
ledger and idempotent provider events. It prohibits geographic automatic
provider failover and hidden repricing at webhook verification.

The owner direction recorded in the evidence is NGN-only for currently
launch-approved Paystack currency. Other Paystack currencies remain
disabled pending entitlement evidence.

The §11.4 pre-enablement gate remains OPEN. Outstanding items include
merchant currency entitlements, Polar sandbox proof for zero-decimal
amounts and partial refunds, production pack/product/currency-route
configuration, legal/pricing/receipt approvals, sandbox credentials,
product IDs and owner-supplied legal/business values.

The recorded 109 focused tests and 5,440 passed / 11 skipped / 0 failed
full-suite result (excluding `tests/test_harness_conformance_r2b.py`)
are historical. They do not establish live billing or OSS v1 readiness.

------------------------------------------------------------------------

# 11. Known OSS release blockers and defect cross-references

This section is an OSS v1 view of known issues, not a replacement for
the full WP-00 Master Defect Register. Preserve original IDs and history
there.

## 11.1 Default application exposure

  -------------------------------------------------------------------------
  Finding                 Evidence/status         Required outcome
  ----------------------- ----------------------- -------------------------
  `SEC-A1` / `INV-01` --- Source-confirmed: chat  Route absent from default
  SabiChat registration   router mounted          app; route-set test
                          unconditionally;        proves 404
                          registration lacked
                          router-level auth;
                          store created when
                          database URL exists

  `SEC-A2` / `INV-02` --- Source-confirmed: SCIE, Gate or physically
  deferred routers        memory and other        exclude; test exact
                          deferred routers        default route set
                          mounted by default

  `SEC-A3` / `INV-03` --- Source-confirmed: MCP   Default-off/absent
  MCP mounted             router mounted;         pending
                          client-key auth         hostile-input/firewall
                          observed, firewall not  verification
                          fully verified

  `SEC-A9` --- shared     Admin GET/PUT surface   Owner decision on v1
  inference                                       inclusion

  `U-02` ---              Open/unverified         Complete
  route-by-route auth                             route/method/dependency
                                                  inventory
  -------------------------------------------------------------------------

## 11.2 Dependency and supply chain

  ------------------------------------------------------------------------------------
  Finding                 Evidence/status                Required outcome
  ----------------------- ------------------------------ -----------------------------
  `R-03` / `S5` ---       Confirmed: Python package/lock Owner-approved
  LiteLLM skew            1.110.2 vs Compose proxy       version/digest; clean install
                          1.103.0                        and runtime parity

  `TRV-2` / `TRV-2-A/B`   Historical/current-container   Current exact-image scan and
  --- orjson              evidence in register: exact    approved remediation; do not
                          1.103.0 image recorded with    call historical findings
                          orjson 3.11.6 and affected     fresh
                          advisories

  `SEC-A5` / `INV-05` /   Source-confirmed in audit      Owner-authorized
  `SEC-SECRET-CI` --- CI                                 secret/dependency/container
  scans absent                                           scanning

  `SEC-A7` / `INV-07` --- Configuration concern:         Least privilege, immutable
  workflow                write-capable and tag-pinned   pins, decide maintainer
  permissions/pinning     workflows                      workflow exclusion

  `SEC-A13` --- mutable   Source-confirmed               Owner-approved digest pins or
  image tags                                             explicit narrow exception

  `S8` / `U-04` ---       Historical/incomplete scan     Fresh scan and triage
  dependency              status
  vulnerability state

  `NOTICE`                No NOTICE file found in audit  Third-party licence/notice
                                                         review
  ------------------------------------------------------------------------------------

LiteLLM 1.115.1 candidate evidence from prior offline work is promising
but is not an approved version choice or final SabiRoute integration
proof. No lockfile or Compose pin may be changed without explicit
authorization.

## 11.3 Reliability and routing

  --------------------------------------------------------------------------
  Finding                 Evidence/status         Required outcome
  ----------------------- ----------------------- --------------------------
  `R-02` / `S4` --- 404   Confirmed policy gap    Owner decision and
  fallback policy                                 deterministic matrix

  `SEC-A8` / `INV-07` --- Source-confirmed        Owner policy for
  401/403 retry/cooldown  concern                 fail-fast, alert and
                                                  cooldown

  429 policy              Owner decision required Define bounded retry and
                                                  cooldown

  `SEC-A10` ---           Evidence gap/static     Connection-time DNS,
  SSRF/DNS/redirect       concern                 rebinding,
                                                  redirect/private-address
                                                  tests

  Provider matrix         Historical 6/14 aliases Current evidence-dated
                                                  provider matrix
  --------------------------------------------------------------------------

## 11.4 Plugin/licensing

  -----------------------------------------------------------------------
  Finding                 Evidence/status         Required outcome
  ----------------------- ----------------------- -----------------------
  `SEC-A6` / `INV-06` --- Proprietary metadata    Exclude until owner
  MCP plugin licence      conflicts with root MIT resolves
                          strategy                licence/registry

  Plugin registry         `plugins/index.json`    Reconcile before
  mismatch                and `plugins/README.md` publishing plugin
                          disagree                metadata
  -----------------------------------------------------------------------

## 11.5 Durable idempotency and queue replay

Durable idempotency and queue replay are outside the OSS v1 API promise
and must remain inactive.

Keep open and visible: - `IDEM-06R-02` --- activation namespace
overwrite; - `IDEM-06R-03` --- durable readiness branch issue; -
`IDEM-06R-04` --- status-bearing provider errors can be misclassified as
confirmed failure despite ambiguous execution; - S4R-C and S4-D1
recovery lifecycle remains partial; - cross-process SQLite-row mutation,
restart/recovery, provider response-loss, PostgreSQL failure during
outcome persistence and immutable external evidence remain
incomplete/evidence gaps.

Historical queue rows without trustworthy origin provenance remain
quarantined under the owner's approved decisions. Ambiguous jobs must
not automatically replay or be discarded. Replay requires an
owner-approved reconciliation record tied to exact queue ID and
supported by verified provider outcome or pre-send determination.
Discard requires explicit owner approval per queue ID. Preserve
snapshots/reasons until signed retention/disposal policy exists.

Do not close these findings because v1 excludes the feature. Exclusion
is not remediation. Verify the default v1 deployment does not activate
durable idempotency and cannot execute unsupported replay.

## 11.6 Credential-shaped local values

`SEC-A12` and related historical scan findings remain owner actions.
Pattern detections are not proof of live compromise. The owner must
privately determine validity and arrange rotation if required. Do not
copy values into reports/prompts. No agent may rotate credentials
without explicit authorization.

## 11.7 CORS

`SEC-A14` is a policy/documentation issue. State whether browser
cross-origin access is supported and test it. Absence of CORS middleware
is not authentication or network access control.

## 11.8 Previously corrected findings

The consolidated evidence records these as corrected/regression-tested
with scope limits: - `R-01` / `S3`: client/auth failures no longer
contaminate provider-health classification. - `R-04` / `S2`: tenant
project scope derives from workspace ownership; historical disposable
PG/Redis/HTTP/process evidence exists, but not every
conversation/tool/MCP boundary. - `S1` / `U-01`: outcome ownership
corrected and regression-tested; Outcomes inclusion is a separate owner
decision. - `S6`: Polar timestamp-age validation corrected; billing
remains out of v1. - `TRV-1`: semver ReDoS recorded corrected after lock
update. - `R-09`: fast-failure latency telemetry issue recorded
corrected.

Do not silently change statuses. Fresh RC tests remain necessary where
included code is relevant.

------------------------------------------------------------------------

# 12. Documentation and evidence reconciliation

## 12.1 Public documentation candidates

-   `README.md`
-   `docs/deployment.md`
-   `docs/security.md`
-   `docs/routing.md`
-   `docs/capabilities.md`
-   `docs/limits-and-usage.md`
-   `docs/admin-dashboard.md`
-   `docs/local-validation.md`
-   `docs/benchmarking.md`
-   `CONTRIBUTING.md`
-   `SECURITY.md`
-   `LICENSE`
-   `CHANGELOG.md`
-   `CODE_OF_CONDUCT.md`

Each must describe the actual supported v1 surface, not every module in
the repository.

## 12.2 Known documentation defects

The audit recorded: - 27 broken relative README links; -
`CODE_OF_CONDUCT.md` missing although referenced; - empty
`CHANGELOG.md`; - empty `Makefile`, not a usable install/test
interface; - `docs/security.md` stale about whether Compose defines a
SabiRoute application container; - `docs/local-validation.md` has an
older expected test baseline and commit reference; - `plugins/README.md`
conflicts with `plugins/index.json`; - some media-library assets
referenced by README absent from supplied snapshot; - `PHASE_MAP.md`
does not provide complete Phase 78--87 register; -
`PHASE_SWEEP_STATUS.md` predates Phase 87 and later owner closures; -
Phase 87 evidence directory referenced by approvals absent from supplied
archive; - SCIE Wave A--E gate evidence files not all present; - Phase
69 labels drift; RTK unavailable and no verified local end-to-end run
recorded; - Phase 75 must not be described as full Cloud
tenant/quota/org control plane.

## 12.3 Publication rules

-   Restore only approved public assets or remove broken references.
-   Remove internal paths and confidential evidence from public docs.
-   Label historical results with original date/environment.
-   Link only to evidence present and approved for publication.
-   Never include secrets, DSNs, tokens or private customer data.
-   Never copy historical test totals into a new RC report as current.
-   Separate public quickstart docs from internal phase/approval
    tracking.
-   Publish limitations and unsupported features.
-   Distinguish source inspection, unit tests, isolated integration,
    live provider proof and owner approval.

------------------------------------------------------------------------

# 13. Evidence standard

  -------------------------------------------------------------------------
  Evidence class          Meaning                   Permitted claim
  ----------------------- ------------------------- -----------------------
  SOURCE-CONFIRMED        Current source            Source contains
                          demonstrates              observed path
                          structure/behavior

  UNIT/API TESTED         Test passed under stated  Tested behavior under
                          conditions                those conditions

  ISOLATED INTEGRATION    Disposable                Behavior in that
  VERIFIED                PG/Redis/process setup    controlled environment
                          passed

  HISTORICAL              Existing report/register  Historical result only
                          result not rerun

  LIVE PROVIDER VERIFIED  Owner-authorized provider That path worked at
                          request completed         that time

  OWNER-ACCEPTED          Owner accepted a          Decision accepted, not
                          specified decision/risk   system safety

  PARTIAL                 Implementation/evidence   Partial only
                          incomplete

  EVIDENCE GAP            Required proof missing    No positive claim

  INFERRED                Reasoned from structure,  Hypothesis/inference
                          not executed              only

  NOT RUN                 No execution occurred     Must not be described
                                                    as passed
  -------------------------------------------------------------------------

A source fix is not complete operational verification. A default-off
flag does not prove route absence. A unit test does not prove clean
installation. Historical provider success does not prove current
availability.

------------------------------------------------------------------------

# 14. Proposed future work-package sequence

**This sequence is not active authorization.** The current priority
remains broader SabiRoute defect/security investigation and remediation.

  ------------------------------------------------------------------------------------------------------------------
  WP             Name                     Intended mode         Deliverable                         Gate
  -------------- ------------------------ --------------------- ----------------------------------- ----------------
  WP-A           Candidate hygiene/change Read-only             Classification of every             Fresh baseline
                 ownership                                      modified/untracked/staged/deleted   required
                                                                path

  WP-C           Import and packaging     Read-only first;      Import graph, wheel/container       Owner approval
                 boundary                 artifact builds only  contents, dependency boundary       before
                                          if authorized                                             builds/changes

  WP-B           Route                    Inventory/test design Route/method/auth matrix and        Owner decision
                 inventory/default-app    first                 proposed default route set          before gating
                 contract

  WP-H           Documentation/evidence   Read-only             Public docs gaps and WP-01--WP-12   Owner approval
                 reconciliation           diff/reconciliation   crosswalk                           before edits
                                          first

  WP-D           LiteLLM alignment        Decision/evidence     Approved version/digest, scan and   Explicit owner
                                          first                 runtime parity                      authorization

  WP-E           Provider-failure policy  Owner decision first  404/429/401/403 policy and tests    Owner decision

  WP-F           CI/supply-chain security Review first          Workflow/scanning/pinning plan      Explicit
                                                                                                    approval for
                                                                                                    `.github/**`

  WP-G           Tenant/Outcomes          Scope decision first  Two-identity/cross-project evidence Owner decision
                 verification                                   if included

  WP-I           RC verification          Final isolated        Full RC evidence bundle and gate    Only after prior
                                          verification          report                              gates; separate
                                                                                                    authorization
  ------------------------------------------------------------------------------------------------------------------

### WP-A --- Candidate hygiene

The 30 December audit recorded 62 modified tracked files, one deleted
tracked file and 251 untracked paths. A later investigation snapshot in
`Info.md` recorded 63 tracked/deleted paths and 261 untracked paths.
These are historical observations, not today's baseline.

When authorized, refresh the repository and classify each path: -
required for OSS v1; - unrelated existing project work; - security
remediation; - documentation/evidence; - generated/temporary; - unknown
ownership / owner review.

Preserve all existing work. Never infer permission to clean, reset, move
or delete files.

### WP-C --- Import/package measurement

Measure the actual core import graph and inspect built wheel/container
contents. Do not decide Option A/B from config alone. No packaging
changes, dependency removals or entry-point changes are authorized here.

### WP-B --- Route inventory

Enumerate every route, method, router, mount condition, auth dependency
and side effect. Record current vs proposed v1 state separately. Obtain
owner decisions before changing exposure.

### WP-H --- Documentation

Reconcile original WP-01--WP-12 inventory with WP-00 master register.
Preserve all original identifiers and cross-reference duplicates. Do not
assume WP-00 alone proves the twelve packages have been reconciled.

### WP-D --- LiteLLM alignment

Owner approves authoritative version and image digest after candidate
verification. Only then may an authorized task align dependency, lock
and Compose image and verify clean install, build, scan and mock
compatibility.

### WP-E --- Provider policy

Record owner decisions for 404, 429 and persistent 401/403 before
implementation/testing changes.

### WP-F --- CI and supply chain

Review workflow inclusion, permissions, action pinning,
secret/dependency/container scans. `.github/**` is protected and must
not change without explicit approval.

### WP-G --- Tenant and Outcomes

Do not assume tenant or Outcomes is in v1. If included, require
two-identity, cross-project and route-level verification against
disposable infrastructure.

### WP-I --- Release candidate

Only after scope, packaging, route, dependency, security and
documentation gates are satisfied.

------------------------------------------------------------------------

# 15. Release gates

These gates define future RC evidence. They are **not currently met**.

## Gate A --- Installation and deployment

-   [ ] Fresh checkout installs with approved lock using
    `uv sync --frozen` or approved equivalent.
-   [ ] Python 3.11, 3.12 and 3.13 verified.
-   [ ] `.env.example` contains placeholders only.
-   [ ] Mock quickstart requires no paid provider credentials.
-   [ ] PostgreSQL and Redis setup reproducible.
-   [ ] Fresh migration succeeds; repeat migration safe.
-   [ ] `/health`, `/health/live`, `/health/ready` behave correctly.
-   [ ] Docker image builds from approved locked dependency set.
-   [ ] Compose starts intended topology.
-   [ ] LiteLLM package/proxy version and digest alignment resolved.
-   [ ] Upgrade/rollback documented and verified.
-   [ ] No optional/deferred route mounted by default.

## Gate B --- Authentication and budgets

-   [ ] Missing client key returns 401.
-   [ ] Invalid and revoked keys fail closed.
-   [ ] Admin key cannot be used as client key.
-   [ ] Client key cannot access admin routes.
-   [ ] Plaintext API key returned once only.
-   [ ] Rotation/revocation work across restart.
-   [ ] Model allowlists enforced before provider execution.
-   [ ] Rate limits enforced on actual request path.
-   [ ] Budgets reject before configured limit is exceeded.
-   [ ] Budget/rate persistence verified across restart.
-   [ ] Redis outage behavior explicit and tested.
-   [ ] Secrets absent from logs, responses and dashboard assets.

## Gate C --- Routing and fallback

-   [ ] OpenAI-compatible contract passes.
-   [ ] `/v1/models` returns correct key-specific catalogue.
-   [ ] Unknown capabilities remain unknown.
-   [ ] Customer constraints precede provider selection.
-   [ ] Health/cooldown filtering works.
-   [ ] Fallback is bounded.
-   [ ] 400/404/401/403/429/5xx/timeout behavior follows owner policy.
-   [ ] Non-retryable failures do not trigger fallback.
-   [ ] Interrupted streams are not replayed unsafely.
-   [ ] Duplicate-charge/ambiguous-outcome risks handled honestly.
-   [ ] Routing evidence inspectable.
-   [ ] Cost provenance distinguishes actual/estimated/unknown.

## Gate D --- Live provider proof

Only after minimum security preflight and explicit owner
authorization: - \[ \] Owner-authorized spend cap recorded. - \[ \] At
least one provider completion succeeds on exact RC. - \[ \] At least one
controlled provider failure exercised. - \[ \] Fallback and cooldown
verified. - \[ \] Usage and telemetry correspond to same request IDs. -
\[ \] Provider credentials absent from report. - \[ \] Provider/model
list labelled by evidence, not configuration alone.

Controlled mocks/fault injection are preferred for engineering
correctness. This plan does not authorize real/paid provider calls.

## Gate E --- Security, CI and documentation

-   [ ] Fresh full pytest suite passes with pinned test dependencies.
-   [ ] Every skip listed and explained.
-   [ ] Ruff and mypy pass.
-   [ ] JavaScript syntax/build checks pass.
-   [ ] Docker build and Compose validation pass.
-   [ ] Dashboard accessibility checks pass.
-   [ ] Current dependency/image scans triaged.
-   [ ] Secret scan has no unreviewed findings.
-   [ ] SSRF/DNS/redirect behavior verified.
-   [ ] Route-by-route auth audit complete.
-   [ ] No unapproved credentials/generated logs/local artifacts.
-   [ ] All public README links resolve.
-   [ ] Code of Conduct reference resolves.
-   [ ] `docs/security.md` matches deployment.
-   [ ] Changelog populated.
-   [ ] MIT/plugin metadata reconciled.
-   [ ] Workflows have appropriate permissions and immutable action
    pins.
-   [ ] OSS scope/deferred features clearly documented.
-   [ ] Limitations/evidence provenance published.
-   [ ] Exact wheel/image/archive contents inventoried.

## Gate F --- Owner release authorization

-   [ ] Source boundary approved.
-   [ ] Packaging Option A or B approved.
-   [ ] Default route contract approved.
-   [ ] LiteLLM version/digest approved.
-   [ ] Provider-failure policy approved.
-   [ ] Security findings/residual risks reviewed.
-   [ ] Version and release notes approved.
-   [ ] Evidence bundle reviewed.
-   [ ] Public claims reviewed.
-   [ ] RC explicitly approved.
-   [ ] Tagging/publication separately authorized.

No earlier gate implies Gate F approval.

------------------------------------------------------------------------

# 16. Deployment documentation requirements

The public deployment guide must include:

1.  Supported OS, architecture and Python versions.
2.  Prerequisites/resource expectations.
3.  Locked installation steps.
4.  `.env.example` variable descriptions without values.
5.  PostgreSQL/Redis setup.
6.  LiteLLM proxy configuration/version identity.
7.  Provider credential setup and safe handling.
8.  Mock-provider quickstart.
9.  API-key creation and first authenticated request.
10. Admin authentication/dashboard access.
11. Budget/rate-limit setup.
12. Model catalogue and route configuration.
13. Health/readiness semantics.
14. Logs, telemetry and cost interpretation.
15. Upgrade/migration procedure.
16. Backup/restore for required persistent state.
17. Failure/recovery behavior.
18. Security hardening/network exposure guidance.
19. Evidence-dated supported provider matrix.
20. Unsupported/deferred features.
21. Troubleshooting.
22. Uninstall/data disposal.

Do not advertise `install.sh` or `docs/install.sh` as an end-user
installer unless their behavior is changed and verified; the audit found
they copy planning documents rather than install the product.

------------------------------------------------------------------------

# 17. Owner decisions required before future implementation

Recommendations are not owner decisions.

  ----------------------------------------------------------------------------
  ID                      Decision                Required owner outcome
  ----------------------- ----------------------- ----------------------------
  OD-01                   Packaging boundary      Choose monorepo or narrow
                                                  gateway after WP-C evidence

  OD-02                   LiteLLM package/image   Approve tested version and
                                                  immutable digest

  OD-03                   Tenant/project scope    Exclude or include with
                                                  runtime evidence

  OD-04                   Outcomes API            Exclude or include after
                                                  two-identity verification

  OD-05                   404 policy              Fail-fast or defined
                                                  alternate-deployment
                                                  fallback

  OD-06                   429 policy              Define retry, health and
                                                  cooldown

  OD-07                   Persistent 401/403      Define fail-fast, alert and
                                                  cooldown

  OD-08                   SabiChat                Exclude from default app

  OD-09                   MCP and SCIE            Decide source retention;
                                                  default routes absent

  OD-10                   MCP plugin licence      Resolve Proprietary vs MIT
                                                  and registry state

  OD-11                   Shared inference        Keep, rename or exclude
                                                  admin GET/PUT

  OD-12                   Lifecycle endpoints     Decide restart/shutdown
                                                  inclusion

  OD-13                   Durable idempotency     Keep inactive/outside v1
                                                  promise

  OD-14                   Queue evidence          Preserve
                                                  quarantine/reconciliation;
                                                  no auto replay/discard

  OD-15                   Protocol compatibility  Promise only verified OpenAI
                                                  endpoints

  OD-16                   Workflow publication    Decide maintainer workflow
                                                  exclusion/hardening

  OD-17                   Security risk           Do not accept critical proxy
                                                  vulnerability or unresolved
                                                  SSRF for schedule

  OD-18                   CORS                    Document browser
                                                  cross-origin policy

  OD-19                   Version/release notes   Approve version, changelog
                                                  and limitations

  OD-20                   Publication             Separately authorize tag and
                                                  publication
  ----------------------------------------------------------------------------

------------------------------------------------------------------------

# 18. Non-negotiable execution boundaries

Any future coding-agent prompt or implementation authorization must
preserve these restrictions unless the owner explicitly changes them.

## 18.1 Git/repository

-   No commits, amendments or commit creation.
-   No staging/unstaging.
-   No pushes, fetches or pulls.
-   No PR creation/modification/merge/close.
-   No branch create/delete/rename/switch/checkout.
-   No tags.
-   No reset, rebase, cherry-pick, stash, clean or other Git mutation.
-   No modification of refs, index, history or publication state.
-   Read-only Git commands only.
-   Work only inside existing SabiRoute project root.
-   Preserve all tracked/untracked/modified/staged/deleted files.
-   Refresh current state before work; historical counts are not a
    current baseline.
-   Owner personally decides commits, PRs, pushes, merges, publication
    and Git actions.

## 18.2 SabiCrew

-   Do not inspect, test, modify, refactor or otherwise interact with
    SabiCrew implementation.
-   Document shared-boundary risks only if incidentally discovered.

## 18.3 Secrets

-   Never read, print, copy, transmit or expose secret values.
-   Do not inspect `.env`, `the owner's local .env backup` or credential-bearing files.
-   Do not rotate/revoke/change credentials without explicit
    authorization.
-   Use synthetic credentials for tests.
-   Reports contain only safe metadata/redacted evidence.

## 18.4 Production and paid services

-   No production deployment, migration or database mutation.
-   No public exposure.
-   No live/paid provider calls without separate authorization and spend
    cap.
-   Use controlled mocks/fault injection.
-   No Cloud, billing, FX, wallet, checkout or Free Pool enablement.

## 18.5 Durable idempotency and queue

-   Do not activate durable idempotency.
-   Do not replay, delete, migrate or alter historical queue records.
-   Do not enable queue/scheduler execution.
-   Do not automatically retry ambiguous provider outcomes.
-   Preserve quarantine evidence and owner-approved reconciliation
    rules.
-   Do not claim exactly-once external provider execution.

## 18.6 Protected files and decisions

-   Do not modify `.github/**` without explicit authorization.
-   Do not modify `uv.lock`, dependencies, deployment config,
    migrations, secrets or production resources without explicit
    authorization.
-   Do not choose LiteLLM version/digest without owner approval.
-   Do not alter provider-failure policy without owner decision.
-   Do not silently narrow wheel/container boundary.
-   Do not enable deferred routes/features.

## 18.7 Mandatory file-by-file handoff

Every future SabiRoute coding-agent run must create and attach a
standalone Markdown report. It must:

-   account for every file
    inspected/read/analyzed/modified/created/renamed/deleted/generated/tested;
-   distinguish inspected-only, modified, created, renamed/moved,
    deleted and generated/tested;
-   state exact repository-relative paths;
-   explain purpose, findings and exact changes without reproducing
    entire files;
-   cite relevant line ranges/symbols;
-   map defect IDs to affected files, root cause, remediation, tests,
    evidence and residual risk;
-   list exact commands/results for tests, lint, type checks, scans,
    lock consistency and diff checks;
-   list exit codes, skips and exclusions;
-   distinguish current-run changes from pre-existing changes;
-   record initial/final branch, HEAD, working tree, staged, unstaged,
    untracked and deleted state;
-   never expose secrets;
-   use run-specific report filename;
-   never claim a nonexistent attachment.

If attachment creation fails, provide the full report inline and state
that the attachment could not be created.

------------------------------------------------------------------------

# 19. Release evidence bundle

A future RC must have one evidence bundle containing:

1.  Approved scope and owner-decision register.
2.  Current repository baseline and file ownership inventory.
3.  Import-boundary and package-artifact report.
4.  Route/method/auth inventory and default route-set test.
5.  Dependency manifest and lock report.
6.  LiteLLM image digest, SBOM and current vulnerability scan.
7.  Secret scan and triage.
8.  SSRF/outbound-connection verification.
9.  Authentication, key lifecycle, budget and rate-limit results.
10. Routing/fallback/provider-failure matrix.
11. PostgreSQL/Redis integration results.
12. Dashboard browser/accessibility report.
13. Clean install and quickstart transcript.
14. Docker build and Compose validation.
15. Upgrade/rollback evidence.
16. Full test/lint/type/frontend results.
17. Public documentation link-check report.
18. Wheel/image/source archive content manifests.
19. Known limitations and accepted residual risks.
20. Final owner release approval.

Every result must identify the exact candidate and timestamp.

------------------------------------------------------------------------

# 20. Historical evidence ledger

These results are historical records and must not be copied into a
future RC report as current outcomes.

  ----------------------------------------------------------------------------------
  Evidence                Recorded result                 Limitation
  ----------------------- ------------------------------- --------------------------
  Phase 02                6/14 aliases returned real      Not current universal
                          completions on 23 Nov 2026      coverage

  Phase 05                OpenAI 429 → NVIDIA NIM         Historical single path
                          fallback, \~2.48s

  Phase 06                Three failures triggered        Historical controlled
                          cooldown                        evidence

  Phase 07                Admin                           Current behavior must be
                          metrics/latency/usage/errors    rerun

  Phase 15                211 targeted tests;             Fresh RC browser checks
                          accessibility 26/26; table      required
                          probe 12/12; owner sign-off

  Phase 17                Credential rotation and         Not completed security
                          external penetration test       gate
                          remained owner actions

  Phase 20                Historical local Compose proof  Not
                                                          clean-install/deployment
                                                          proof

  Phase 87                5,440 passed, 11 skipped, 0     Historical, not complete
                          failed, excluding harness       RC run
                          conformance test

  WP-TEN-02B/02C/02D      Disposable                      Not managed production
                          PostgreSQL/Redis/HTTP/process   readiness
                          evidence

  WP-IDEM-06/S4R-BV       Durable reservation/fencing and Activation unauthorized;
                          two-process claim tests         queue not v1 promise

  S4-D1                   Recovery classifier/lifecycle   Real transitions and
                          partial evidence                immutable evidence remain
                                                          open

  WP-02A-B                Historical LiteLLM 1.103.0      Rerun exact candidate
                          image inventory/scan            image scan

  WP-02A-E                LiteLLM 1.115.1 candidate mock  Not approved final runtime
                          compatibility
  ----------------------------------------------------------------------------------

------------------------------------------------------------------------

# 21. Final decision framework

A future release decision must answer four separate questions:

1.  **Scope approval:** Is the product boundary clear and
    owner-approved?
2.  **Implementation completion:** Are approved source, packaging,
    route, security and documentation tasks complete?
3.  **Release-candidate readiness:** Has the exact candidate passed
    clean install, tests, scans, build and deployment verification?
4.  **Public release authorization:** Has the owner separately approved
    version, evidence, residual risks, tag and publication?

Approval of one does not imply the next.

## Current decision

-   Self-Hosted Community remains the intended OSS v1 product.
-   The inventory and deployment target are documented here.
-   Current candidate is not release-ready.
-   Public release and public exposure are not authorized.
-   OSS v1 implementation is not authorized by the latest owner
    direction.
-   Current priority remains broader SabiRoute defect and security
    investigation/remediation.
-   WP-00 Master Defect Register and cross-referenced work-package
    history remain the canonical defect record.
-   No finding is closed by this planning document.
-   This document makes no code, configuration, dependency, route,
    workflow, deployment or Git change.

**Bottom line:** preserve the OSS v1 target and evidence, but do not let
this plan displace the current priority of investigating and fixing
SabiRoute defects and security issues. When the owner later reopens OSS
v1 implementation, resume from the evidence-first sequence and prove
every release gate against the exact candidate.

------------------------------------------------------------------------

# Appendix A --- Source basis and reconciliation notes

This plan was consolidated from: 1. The owner's OSS v1 inventory and
verdict text supplied in the 30 December 2026 conversation. 2. Uploaded
`Info.md` (250,896 bytes; 2,895 lines), containing the 30 December OSS
v1 scope/release-readiness audit, comprehensive defect/security
investigation, file-by-file handoffs, WP-00 Master Defect Register
material, historical evidence and the full pasted OSS inventory/verdict.
3. Relevant SabiRoute decisions and work-package history available in
this conversation.

Reconciliation: - The earlier `CONDITIONAL GO` for bounded OSS
implementation is superseded by the owner's later explicit instruction
not to proceed with OSS v1 implementation at this time. - The 62
modified/251 untracked and later 63 tracked/deleted/261 untracked counts
are historical snapshots, not today's baseline. - The 30 December audit
states it did not run full tests, lint, type checks, Docker build,
Compose render, clean install, scans or provider calls. - `INV-04` is
collided in source material: one summary uses it for orjson, while the
master register uses it for MCP plugin licence conflict. Preserve
master-register meaning; keep orjson under `TRV-2` / `TRV-2-A/B`,
cross-referenced to SEC-A4/A4b. - `SEC-A1`--`SEC-A14` should be
cross-referenced to existing WP-00 IDs where appropriate; avoid
duplicate root-cause records. - Default-route exposure findings are
source-confirmed in the 30 December audit; complete route-by-route auth
remains open. - Durable idempotency/queue replay have meaningful
implementation and disposable test evidence but remain inactive, outside
v1 promises and not production-proven. - Historical queue quarantine and
owner reconciliation decisions remain controlling. - No SabiCrew
implementation inspection/modification is authorized. - No credentials
or secret values belong in this document.

## Appendix B --- Release gate snapshot

  -------------------------------------------------------------------------
  Gate                      Current status          Reason
  ------------------------- ----------------------- -----------------------
  A ---                     NOT MET                 No fresh RC clean
  Installation/deployment                           install, build and
                                                    Compose proof

  B ---                     PARTIAL                 Historical disposable
  Authentication/budgets                            evidence; current
                                                    route/security
                                                    verification incomplete

  C --- Routing/fallback    PARTIAL                 Historical evidence;
                                                    policy decisions and
                                                    current controlled
                                                    verification incomplete

  D --- Live provider proof NOT MET for RC          No current candidate
                                                    proof
                                                    authorized/performed

  E --- Security/CI/docs    NOT MET                 Scanning, route
                                                    exposure, licence,
                                                    workflows and
                                                    documentation gaps

  F --- Owner authorization NOT MET                 No RC or public release
                                                    approval
  -------------------------------------------------------------------------

This snapshot is a planning assessment from supplied evidence, not live
repository verification.
