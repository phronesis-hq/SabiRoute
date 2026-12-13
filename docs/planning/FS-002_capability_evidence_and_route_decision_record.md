# FS-002: Capability evidence and route-decision record

- **Status:** Accepted (2026-12-13, owner) — see `APPROVALS.md`. Accepted with the safe defaults for Q1–Q5 below; Phase 23 implementation already present in tree (`src/sabiroute/evidence.py`, `src/sabiroute/decisions.py`).
- **Date / owner:** 2 December 2026 / SabiRoute owner
- **Phase:** 23 in `PHASE_MAP.md` (prepared 30 Nov 2026, itself **Proposed and unsigned** — the number is provisional until the owner signs that map). Existing phases touched: 02 (provider expansion / evidence), 07 (observability), 11 (capability-aware deterministic routing), 12 (measured deterministic scoring), 14 (benchmark harness), 15 (admin dashboard, read-only consumer). Phases 00–20 are not renumbered.
- **Base commit:** `fd78413cdf58f9f0b64765a3b1c4c904b895d727` (`git rev-parse HEAD` in the main checkout, 2026-12-02). The working tree has tracked modifications to `docs/capabilities.md` and `docs/planning/APPROVALS.md` from other work; every evidence line below was read from the committed tree, and this spec touches neither file. **Part 2's preflight requires a clean tracked tree** (`prompts/02_sliceA_evidence.md:41`), so code start needs a separate worktree or a clean checkout.
- **Scope source:** `SCOPE_v1.md` features 1 (capability evidence and provider-contract registry) and 4 (explainable route-decision record), which its scope table says ship together. Catalog effort: 4 + 4 ideal days; `PHASE_MAP.md` phase 23: 8.
- **Dependencies:** phase 21 (S0, supply-chain/CI hygiene) per `PHASE_MAP.md`, before code. FS-003 (phase 24) and FS-004 (phase 25) both depend on this.

## User and task

A developer running coding agents through SabiRoute (D-01) asks two questions: "is this deployment actually known to do what I asked for?" and "why did this request go to this deployment?" Today the first is answered by a static config declaration with no provenance and no expiry, and the second exists only as a JSON blob embedded in the usage row. The task is to make both first-class and checkable: capability claims carry source, evidence and expiry, and a route decision is a versioned, queryable record linked to the attempts it caused.

## Problem and verified evidence

**[Verified, repository at `fd78413`, read 2026-12-02]**

- Request classification is deterministic and heuristic-free: `src/sabiroute/capabilities.py:82` `classify_request` derives request type, streaming, tool, structured-output, multimodal and vision requirements from request shape plus the caller's explicit type. No model is consulted.
- **Legacy behaviour matters:** with no `explicit_type`, `classify_request` requires *no* capabilities (`capabilities.py:94-98`; requirements appear only when `explicit_type is not None`, plus policy requirements). Ordinary chat passes the capability filter for every configured deployment.
- A capability declaration is three-state, not boolean: `capabilities.py:27` `CapabilityDeclaration = bool | Literal["unknown"]`; `DeploymentCapabilities` (`capabilities.py:36-59`) holds `supported`/`unsupported` frozensets, rejects overlap (`:43-47`), and derives `unknown = required - supported - unsupported` (`:49-55`). Unknown is first-class today.
- The router filters capabilities → already-attempted → health, and records why each candidate was excluded, using reason strings `unsupported:<capability>` and `unknown:<capability>` (`src/sabiroute/routing/router.py:177-231`, reasons at `:200-208`).
- The selected route carries a structured explanation: `router.py:16-35` `RouteExplanation` (candidate / capability-eligible / capability-excluded / unhealthy / eligible deployments, ranked candidates, candidate scores, scoring policy version and weights, scoring fallback reason, `scoring_as_of`, selected deployment, `selection_reason`); `router.py:37-46` `RouteDecision`.
- Three routing failures are typed and distinguishable: `router.py:61-70` `NoCapableDeploymentError`, `NoHealthyDeploymentError`, `NoRemainingDeploymentError`.
- **Capability provenance does not exist.** `src/sabiroute/providers/base.py:51` declares `capabilities: DeploymentCapabilities` on the deployment config object; nothing records source URI, evidence hash, verification time, expiry, runtime version or test id (`grep -n "verified_at\|expires_at\|evidence" src/sabiroute/capabilities.py src/sabiroute/providers/base.py` → no capability-provenance hit).
- **Decision records are embedded, not queryable.** Each attempt builds a rich event via `src/sabiroute/api/completions.py:2069` `_routing_attempt_event` (candidates, capability-eligible, eligible, capability-excluded with reasons, unhealthy, scoring policy version, scores, latency, usage, cost, failure category, HTTP status) and appends it to a per-request list (`completions.py:1627`, `:1680`, `:1709`, `:1740`, `:1889`, `:1967`). The list is persisted as a **JSON column**: `src/sabiroute/security/store.py:83` `Column("routing_decisions", JSON, nullable=False, default=list)` on `sabiroute_request_usage` (`store.py:65`). There is no normalized decision table, no index on deployment or reason code, no decision-version field.
- The decision is made before execution and the attempt is linked in-process: `completions.py:1425` `choose_deployment`, `:1547` `attempted.append`, `:1437-1439` `scoring_as_of` threaded through.
- Migration mechanism to reuse: `store.py:105` `_SCHEMA_VERSIONS`, `store.py:153` `SCHEMA_MIGRATIONS`, additive DDL via `ALTER TABLE … ADD COLUMN IF NOT EXISTS` (`store.py:186-224`); schema groups `core`/`full` (`store.py:283-292`).
- Tests that constrain this work exist: `tests/test_capabilities.py`, `tests/test_capabilities_classification.py`, `tests/test_config_capability_declarations.py`, `tests/test_router.py`, `tests/test_router_and_health_guards.py`, `tests/test_admin_lineage_http.py`, `tests/test_accounting_lineage.py` `[Verified by file presence; not run for this document]`.

**[Per the planning catalog, not re-verified]** The catalog's premise that "only a subset of deployments had runtime evidence" comes from the repository README at the 2026-11-22 snapshot; `[Unverified]` today. This spec must not rest on it — the probe-free baseline below measures current coverage instead.

## Goals and non-goals

**Goals**

1. Every capability claim used at request time carries provenance: source, evidence reference and hash, verification time, expiry, runtime version, test id.
2. Expired, missing, conflicting or absent evidence never grants eligibility; unknown stays unknown and is named in the decision record.
3. A route decision is a first-class, versioned, queryable record: candidates, exclusions with reason codes, selection, policy and scoring versions, and the attempts it produced.
4. The record is replayable: stored policy version + evidence set + scoring inputs reproduce the same selection in a test.
5. Read-only toward providers: no probe calls in this phase.

**Non-goals (explicit)**

- No automatic capability discovery or model onboarding (parked at catalog score 55; `PHASE_MAP.md` P-1).
- No probe execution. A controlled probe needs a separate authorisation with per-provider allowlist and spend cap (catalog §1).
- No new routing policy, no learned scoring, no change to `deterministic-v1` when evidence is complete.
- No memory or protocol work (ADR-001, FS-001).
- No dashboard wiring; phase 15 may consume these endpoints later under its own row.

## Novelty and prior art

Capability-evidence *provenance with expiry* is not claimed as novel. The bounded, falsifiable claim is narrower: SabiRoute keeps a deterministic, replayable decision record, refuses eligibility on unknown/expired/conflicting evidence, and publishes the record as evidence. Competitor behaviour was not re-measured for this document `[Unverified]`; catalog §1/§4 competitor notes remain background, not proof.

## Design

### Part 1 — Capability evidence layer

- The config declaration remains the operator's intent (`supported` / `unsupported` / implicit unknown).
- An evidence row adds *who said so, when, from where, until when*: `source` (`config` | `test` | `provider-doc` | `probe`), `evidence_uri`, `evidence_sha256`, `verified_at`, `expires_at`, `runtime_version`, `test_id`.
- Request-time rule, in order: a required capability is eligible only if the declaration supports it **and** a non-expired `verified` evidence row exists. Expiry or absence yields `unknown` — never `false`, never `true`. The existing reason vocabulary already separates these (`unsupported:` vs `unknown:` at `router.py:200-208`).
- Conflict rule: two rows disagreeing on `(deployment, capability)` resolve to `unknown`, reason `evidence_conflict`, both evidence ids recorded. Never silent last-write-wins.
- `expires_at IS NULL` means "no expiry declared": `unknown` for request-time eligibility of explicitly required capabilities. A `config` declaration is evidence of intent, not of runtime capability, and the record names which it used.
- Legacy chat (no explicit type → no required capabilities) is unchanged. This spec adds evidence, not requirements.

### Part 2 — Decision record

- Keep the JSON `routing_decisions` column as the transport (no dual-write risk, no behaviour change) **and** write normalized rows for queryability: one decision row per logical request, one event row per attempt.
- Decision row: `logical_request_id`, `decision_version`, `request_type`, `policy_id`, `policy_version`, `scoring_policy_version`, `scoring_as_of`, `classifier_source`, `requirements_json_redacted`, `candidates_json_redacted`, `selected_deployment`, `selection_reason`, `created_at`.
- Event row: `decision_id`, `deployment_id`, `action` (`considered` | `excluded` | `selected` | `attempted` | `failed` | `succeeded`), `reason_code` (existing vocabulary plus `evidence_expired`, `evidence_missing`, `evidence_conflict`), `evidence_ref`, `ordinal`.
- Idempotency: `(logical_request_id, attempt, action)` unique; a duplicate event is a no-op.
- Fail-soft: if the normalized write fails the response is unaffected and the JSON column still holds the record; the gap increments a metric, never a 5xx. A debugging surface must not be able to fail the traffic it observes.

## Data model and API/config

Additive and nullable only; nothing dropped, renamed or retyped.

| Change | Detail | Defaults / nullability |
|---|---|---|
| New `sabiroute_deployment_capability` | `deployment_id`, `capability`, `status`, `source`, `evidence_uri`, `evidence_sha256`, `verified_at`, `expires_at`, `runtime_version`, `test_id`, `created_at` | all provenance nullable; `status NOT NULL`; unique `(deployment_id, capability, evidence_sha256)` |
| Index | `(deployment_id, capability, status, expires_at)` | — |
| New `sabiroute_route_decision` | as designed above | `decision_version NOT NULL DEFAULT 1` |
| New `sabiroute_decision_event` | as designed above | `ordinal NOT NULL`; unique `(decision_id, ordinal)` and `(logical_request_id, attempt, action)` |
| Indexes | decision `(logical_request_id)` unique, `(policy_id, created_at)`; event `(deployment_id, created_at)` | — |
| Migration | one revision appended to `SCHEMA_MIGRATIONS` (`store.py:153`); tables created `IF NOT EXISTS`; no destructive DDL | reversible by dropping the three tables; existing data untouched |
| Config | optional per-deployment `evidence` block; absence = config-only, today's behaviour | absent = unchanged |

**API (admin-only, read-only):**

- `GET /admin/capabilities` — declared value and evidence status (`verified` / `unknown` / `expired` / `conflict`) with source and timestamps.
- `GET /admin/decisions/{logical_request_id}` — decision plus ordered events, redacted.
- `GET /admin/decisions?deployment=&reason_code=&since=&until=` — bounded, paginated, redacted.
- No mutating endpoint, no public endpoint, no new response header carrying evidence.

**Defaults:** evidence loading off unless configured; normalized decision write on (it is the point); retention 30 days for decision rows (configurable).

## Security, privacy, licenses

- Evidence rows store URIs and hashes — never credentials, never prompt text; test artifacts sanitized.
- `candidates_json_redacted` holds deployment identity and reason codes, not prompt or user content; raw prompt capture stays off (existing rule).
- Admin reads derive identity from the authenticated principal (D-03); endpoints live with the rest of `/admin/*`.
- Reason codes are a closed vocabulary; unknown provider strings map to `unknown` and are never stored raw or executed.
- Reuse the existing PostgreSQL/SQLAlchemy stack; no new runtime dependency. LiteLLM stays at 1.110.2 and is not the decision source (`completions.py:1425` is SabiRoute-owned), so no LiteLLM extension point is needed. No code from LiteLLM `enterprise/`; no competitor code; schema written clean-room from SabiRoute requirements.

## Acceptance tests

| Layer | Test |
|---|---|
| Unit | Evidence matrix: supported+valid, unsupported, unknown, expired, missing, conflicting → expected status and reason code; legacy chat unchanged |
| Unit | Event ordering, ordinal monotonicity, duplicate-write idempotency |
| Contract | Migration on empty and populated databases; additive/nullable columns; schema-version written once |
| Integration | A real request writes one decision and N events; JSON column and normalized rows agree |
| Negative/security | Non-admin rejected; evidence URI containing credentials rejected at load; no prompt text in either representation |
| Regression | `test_router.py`, `test_capabilities*.py`, `test_config_capability_declarations.py`, `test_admin_lineage_http.py`, `test_accounting_lineage.py` stay green; `deterministic-v1` selection unchanged with complete evidence |
| Replay | From a stored decision row, re-run selection with the recorded policy version and evidence set; assert the same deployment |

## Benchmarks

- **Fixtures:** versioned capability matrix (deployments × capabilities × evidence states) and a frozen request set covering chat, coding-agent, streaming, tool use, structured output.
- **Baseline:** unchanged `deterministic-v1` on the same fixtures, Phase 14 harness.
- **Metrics:** added decision latency p50/p95 from lookup + normalized write; false-eligibility count (eligible with expired/missing/conflicting evidence — must be 0); record completeness ratio; bytes per 1,000 requests.
- **Environment:** one named machine, commit, config and fixture hash published; variance reported. Synthetic only (D-06). Anything not reproducible is published `[Unverified]`, never rounded into a claim.

## Failure modes and rollback

| Failure | Behaviour | Rollback |
|---|---|---|
| Evidence table unreachable | No evidence → `unknown`; required capabilities denied with `evidence_missing`; legacy chat unaffected | Flag off → behaviour equals today |
| Conflicting evidence | `unknown` + `evidence_conflict`, both ids named | Remove a row, or flag off |
| Normalized write fails | Traffic unaffected; JSON column keeps the record; metric increments | Flag off stops normalized writes |
| Migration fails | Creation is `IF NOT EXISTS` and idempotent; no existing table touched | Drop the three tables |
| Storage growth | Retention default 30 days; redaction bounds row size | Lower retention |

## Dependencies and sequencing

Phase 21 (S0) before code (`PHASE_MAP.md`). Consumes existing Phase 02 evidence, Phase 11 classifier/filter, Phase 12 scoring, Phase 07 observability, Phase 14 harness. FS-003 (24) and FS-004 (25) depend on this; FS-004 uses the decision record for drill evidence.

## Estimate

**8 ideal builder-days** (catalog 4 + 4; `PHASE_MAP.md` 8), a planning figure, not a promise.

Assumptions: no provider probing; evidence supplied by config and test artifacts during the phase; one engineer familiar with the codebase; disposable PostgreSQL; no LiteLLM change. If the owner folds a controlled probe into this phase, add 2–3 days and a spend cap — not recommended.

## Open questions (owner, safe default)

| ID | Question | Safe default |
|---|---|---|
| Q1 | Who may write capability evidence — any admin, or only a CI artifact import? | Admin credential, recorded on the row; no self-service |
| Q2 | Evidence expiry when `expires_at` is null | `unknown` for explicitly required capabilities; never verified |
| Q3 | Decision retention | 30 days, configurable |
| Q4 | Does config-declared support count as evidence for legacy chat? | Legacy chat unchanged; config alone never upgrades `unknown` for explicitly required capabilities |
| Q5 | Wire `GET /admin/decisions` into the phase 15 dashboard now? | No — endpoint exists; dashboard wiring is a separate row |

## Approval

Approved by: SabiRoute owner Date: 2026-12-13 Conditions: Accepted with safe defaults Q1 (admin credential only, recorded on row), Q2 (null expiry never verified), Q3 (30-day decision retention, configurable), Q4 (config alone never upgrades unknown for explicitly required capabilities), Q5 (dashboard wiring deferred). Recorded retrospectively against the in-tree Phase 23 implementation.
