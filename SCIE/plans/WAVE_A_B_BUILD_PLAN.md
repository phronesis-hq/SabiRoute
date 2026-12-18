# SCIE Wave A + Wave B — build plan (Operation PRAXIS)

**Authority:** `SCIE/SCIE_ARCHITECTURE_AND_BUILD_SPECIFICATION.md` (sole build authority).
D15 is an idea source only; TE-1..TE-4 are already in the spec and approved.
**Base:** `main` at `773fa73` (remediation waves 0–8 COMPLETED).
**Scope of this plan:** Wave A = phases 64–66 (SCIE-01, SCIE-02+TE-1, SCIE-03+TE-2).
Wave B = phases 67, 68, 76, 77 (SCIE-04, SCIE-05, SCIE-13, SCIE-14).
**Supersedes:** nothing — no prior Wave A/B build plan exists; the closed
`feat/scie-full-build` branch carried docs only. Linked from parent qitem
`qitem-scie-full-build-20261216`.
**Owner instruction (verbatim):** "okay, let's use the next hour to plan and spec
wave A & wave B and we mobilize factory to go to work while i go take a little nap !"

## 0. Standing constraints (every phase)

- `uv` only; ruff + mypy clean; full suite green at each merge (current baseline
  4465 passed / 2 pre-existing Claude Code pin-drift failures / 20 skipped).
- Zero new runtime dependencies for Wave A and Wave B. Pure Python over the
  existing message list and existing tables.
- `training_authorized` stays false. No secrets in reports. `main` is source of truth.
- No new auth, routing or provider-execution logic. No new module may emit a token
  to a provider or make a provider call.
- **NULL means unknown, never zero.** Never infer a cache hit from a hash, latency
  or prompt equality. Only provider-reported numbers count.
- No lossy transformation without a valid recovery object (§6.5, rule 1).
- Global compression default stays off; enablement per route, owner-approved.
- Never enable compression on a tool-bearing route until D8 is resolved.
- Do not create empty scaffolding: a module lands with the phase that implements it
  (§3.2 of the spec).
- Package location: the repo's package is `src/sabiroute/` (not `src/`), so the
  new package is **`src/sabiroute/context_intelligence/`** (spec §3.2 adapted).

## 1. Seam map (verified against `main@773fa73`)

| Seam | Where | What lands there |
|---|---|---|
| Usage row model | `src/sabiroute/security/keys.py` `RequestUsageEvent` | TE-1 fields: `cached_tokens`, `cache_write_tokens`, `cache_source` |
| Usage table migration | `src/sabiroute/security/store.py` `_migrate_usage_columns` (line 424) — additive per-column `ALTER TABLE`, keyed to column first appearance | TE-1 columns, no backfill |
| Event row mapping | `src/sabiroute/security/store.py` `_usage_values` / `_usage_from_row` | TE-1 round-trip; legacy rows keep NULL counts, `cache_source` unknown |
| Producer of usage | `src/sabiroute/api/completions.py` ~line 1008 (`RequestUsageEvent(...)`), `usage_source` at :1951 | populate cache fields from provider usage on both stream and non-stream |
| Daily aggregation | `src/sabiroute/monitoring/usage_series.py` `aggregate_daily_usage`, `DailyUsageBucket` | cached vs uncached input on `/admin/usage/daily` (skip-NULL semantics) |
| Per-key usage view | `src/sabiroute/api/admin.py` `client_usage_events` (line 1591) | expose cached/uncached input per key |
| Transform seam | `src/sabiroute/api/completions.py:2509` `run_transform(...)` → `src/sabiroute/request_transform/pipeline.py:run` | SCIE observe hook, TE-2 alignment runs **before** compression |
| Preview | `src/sabiroute/request_transform/preview.py:preview` | SCIE-14: preview output must equal actual transform output |
| Token estimator | `src/sabiroute/security/budgets.py:estimate_input_tokens` (raises `UnsupportedBudgetRequest` on multimodal) | SCIE-02 estimator interface wraps this; SCIE-14 keeps fail-closed |
| Config models | `src/sabiroute/config/models.py` (Pydantic v2, `extra="forbid"` for strict blocks) | `context_intelligence` + `cache_alignment` + `savings_ledger` blocks |
| Price / cost | `src/sabiroute/cost.py` `known_cost` / `unknown_cost` / `resolve_actual_cost`, `actual_cost_usd`, `price_version` | SCIE-13 bucket pricing, `null` when price unknown |
| Optimization policy | `src/sabiroute/config/validation.py` `OptimizationPolicy` | SCIE-14 per-route enable uses this, unchanged schema |

## 2. Wave A — Observe (phases 64–66)

Gate to leave: requests are classified and counted; provider cache usage is
recorded; **no request payload changes**; baseline workload suite exists.

### Phase 64 — SCIE-01 Contracts, interfaces and policy skeleton

Branch: `feat/scie-01-contracts` · PR into `main` once review-r1 approves.

Deliverables (spec §9 SCIE-01):
- `src/sabiroute/context_intelligence/` package with:
  - `contracts.py`: `OptimizationContext`, `OptimizationResult`, `Optimizer`
    protocol (spec §3.3) plus the production fields the spec requires: versioned
    optimizer id, deterministic flag, loss-class declaration
    (`lossless | reversible_lossy | irreversible_lossy`), max execution-time
    budget, max input-size budget, supported content types, failure policy,
    structured validation error, explanation of what changed, recovery-object
    compatibility/version field.
  - `config.py`: Pydantic v2 models for the `context_intelligence` root block
    (§4.2), `mode` enum `observe|safe|balanced|aggressive`, `fail_open`,
    `budgets`, `token_accounting`, `cache`, `recovery`, `safety`, `optimizers`.
    Validation rejects unknown modes, negative limits, invalid TTLs, unknown
    optimizer names and incompatible settings. Opt-in block: absent block =
    disabled, **behaviour identical to today**.
  - `policy.py`: `PolicyEngine` selecting zero or one primary lossy
    transform per content segment; most-restrictive-wins when tenant/user policy
    conflicts with org policy (§4.3). Selection is a pure function, unit-tested
    without I/O.
  - `dispatcher.py`: registry of optimizers keyed by `(name, version)`; unknown
    name fails validation at config load, never at request time.
  - `errors.py`: structured error types (`InvalidPolicy`, `OptimizerUnavailable`,
    `UnsupportedContent`, `BudgetExceeded`, `RecoveryUnavailable`).
  - `inspector.py` + `classifier.py`: request inspection (content type, size,
    sensitivity, cache-sensitivity) — observe-only in this phase; must not
    mutate. Inspector must be side-effect-free and bounded by
    `max_inspection_ms`.
  - `api/routes.py`: `GET /internal/context/policies` (admin auth) returning the
    effective policy; other §14 endpoints land with the phase that owns them.

Acceptance (verbatim from spec, plus tests):
- SCIE disabled ⇒ existing request behaviour unchanged (byte-identical messages
  on the request path, existing tests untouched and passing).
- Observe mode never changes request payloads — property test over a corpus.
- Unknown optimizer names and invalid policy settings fail validation.
- No duplicate auth, routing or provider-execution logic introduced.
- Unit tests for policy selection: mode precedence, most-restrictive-wins,
  at-most-one-lossy rule, lossless stacking allowed only when non-conflicting.
- Minimum: 12 tests.

Seam: package only; no wire into `completions.py` yet beyond reading the flag
(if any wiring is needed, it must be a no-op when the block is absent).

### Phase 65 — SCIE-02 Token accounting and baseline benchmark harness + TE-1

Branch: `feat/scie-02-accounting` · depends on 64.

Deliverables (SCIE-02):
- `context_intelligence/token_accounting.py`: `TokenEstimator` interface;
  provider/model tokenizer selection where available (use only tokenizer libs
  already in the dependency tree — **no new dependency**; if none, fall back);
  conservative fallback estimator (wrap `estimate_input_tokens`, fail-closed
  behaviour preserved); provider-reported usage parser (`usage.prompt_tokens`,
  `usage.completion_tokens`, Anthropic `cache_read_input_tokens` /
  `cache_creation_input_tokens`, OpenAI `prompt_tokens_details.cached_tokens`,
  Google `cachedContentTokenCount` when present — each parser unit-tested with
  recorded provider payloads; missing field ⇒ `None`, never `0`).
- `context_intelligence/telemetry/cost_model.py`: versioned pricing profile
  interface (reads existing price table / `price_version`; pricing profile is
  versioned and unknown price returns `None`).
- Benchmark dataset format (`benchmarks/scie/` JSONL, no secrets — scrubber
  asserted by test) and a replay runner that replays baseline requests without
  credentials, reporting **latency and task quality alongside token counts**
  (spec §12: token reduction alone is not a benchmark result).

TE-1 (approved 2026-12-17 — schema additive, nullable, no backfill):
- Columns on the durable usage table (`_REQUEST_USAGE` in `security/store.py`):
  `cached_tokens INTEGER NULL`, `cache_write_tokens INTEGER NULL`,
  `cache_source VARCHAR(16) NULL` (`anthropic|openai|google|none|unknown`).
- Added through `_migrate_usage_columns` with the existing additive-per-column
  pattern; existing rows read back unchanged.
- `RequestUsageEvent` gains the three fields (defaults `None` / `"unknown"`).
- Population at the `RequestUsageEvent(...)` construction in
  `api/completions.py` (~:1008) on **both** streaming and non-streaming paths.
  A provider that reports no cache fields ⇒ `cache_source="none"`, counts NULL.
  A stream that ends without usage ⇒ NULL. Never inferred.
- Aggregation: `/admin/usage/daily` and the per-key usage view expose cached vs
  uncached input. Uncached = `prompt_tokens - cached_tokens` only when both are
  known; otherwise `None` (never negative, never fabricated).
- Config: `telemetry.cache_accounting: {enabled: true, sources: [anthropic, openai, google]}`
  added to the config models (opt-in block; absent = off).

Acceptance (TE-1 proof gate):
1. Provider that reports cache fields ⇒ non-null `cached_tokens` stored.
2. Provider that reports nothing ⇒ NULL counts + `cache_source="none"`, asserted.
3. `/admin/usage/daily` and per-key view expose cached vs uncached input.
4. Migration additive; existing rows read back unchanged.
5. TE-1 tests minimum 6: populated, absent, streaming, non-streaming, mixed,
   migration round-trip.

Plus SCIE-02 acceptance: estimated and provider-reported tokens stored
separately; missing usage fields = unknown not fabricated; pricing profiles
versioned; baseline replay requires no secrets; benchmark output includes
latency and quality.

### Phase 66 — SCIE-03 Prompt-cache intelligence + TE-2

Branch: `feat/scie-03-cache-intelligence` · depends on 65.

Deliverables (SCIE-03):
- `context_intelligence/cache/provider_profiles.py`: per-provider cache
  capability profile (min cacheable prefix, breakpoint support, usage field
  names) for anthropic, openai, google, others = unknown profile.
- `context_intelligence/cache/prefix.py`: stable prefix representation and
  canonical ordering rules.
- Cache-control preservation tests (existing `cache_control` metadata survives
  SCIE processing untouched when alignment is off).
- Cache-aware optimization decision in `policy.py` (prefer cache reuse over
  small savings).
- Provider/model-specific tests.

TE-2 (approved 2026-12-17):
- `context_intelligence/cache/cache_policy.py` + `prefix.py`:
  1. Stable prefix ordering `system → tools → static context → conversation`,
     canonicalised, not re-sorted per request.
  2. Breakpoint placement: `cache_control` at end of each stable block, never
     inside a volatile one.
  3. Prefix immutability guard: refuse any transform (including R6.4) that
     would rewrite a message at or before the last breakpoint. Enforced and
     observable — not just respected by `compression.py`. Expose
     `protected_prefix_end(messages) -> int` used by the pipeline and by R6.4.
  4. Drift detection: computed prefix digest per (key, route); change ⇒ record
     `cache_prefix_drift` with reason (tool schema changed / system prompt
     changed / ordering changed).
- Config block `cache_alignment` per spec (enabled, order, breakpoints,
  min_prefix_tokens, drift_detection).
- Rules: alignment **never** changes message content, only order + breakpoint
  metadata; unsafe shapes (multimodal, unknown) pass through untouched,
  labelled `aligned: false` with a reason; alignment runs **before** compression
  in `request_transform/pipeline.py`; idempotent.

Acceptance (TE-2):
1. Two identical requests on same key ⇒ same prefix digest.
2. Tool schema change ⇒ digest changes + `cache_prefix_drift` with reason.
3. Request with `cache_control` already present is not destructively re-ordered.
4. Compression never removes a message at or before the last breakpoint
   (property test).
5. Alignment adds < 2 ms p50 on a 20-message request (measured, reported as a
   measurement with method, not a claim).
6. TE-2 tests minimum 8: idempotence, drift, multimodal bypass, breakpoint
   placement, ordering stability, interaction with R6.4, disabled pass-through,
   latency.

## 3. Wave B — Safe deterministic optimization (phases 67, 68, 76, 77)

Gate to leave: every lossy transform has a recovery object; savings are
attributed per bucket; safe mode is the default.

### Phase 67 — SCIE-04 Deterministic compression engine

Branch: `feat/scie-04-compression` · depends on 64, 65.
- `context_intelligence/compression/`: `base.py` (Optimizer implementation of
  the contract), `content_type.py` detection,
  `json_compactor.py` (lossless: preserve key order, `remove_null_fields=false`,
  `remove_empty_fields=false`), `log_compactor.py` (dedupe repeated lines,
  preserve first + last occurrence, timestamps, error causes),
  `terminal_compactor.py` (summarize known commands, **preserve exit code and
  stderr verbatim**, preserve failing test names and identifiers),
  `diff_compactor.py` (preserve hunks, file paths, line numbers; summaries
  never masquerade as exact diffs — output is labelled),
  `deduplicator.py` (lossless), `explanations.py` (what changed).
- Every optimizer declares deterministic (all four compactors are
  deterministic), loss class (json/log/terminal/dedup lossless; diff is
  reversible-lossy and requires a recovery object), budgets, failure policy.
- Any failed validation returns the original input.
- Deterministic fixtures for every optimizer; property tests.

Acceptance (SCIE-04): spec-acceptance list verified, plus tests for
exit codes / failing test names / timestamps / identifiers preserved, JSON
semantics preserved (`json.loads(before) == json.loads(after)` for lossless).

### Phase 68 — SCIE-05 CCR and recovery infrastructure

Branch: `feat/scie-05-ccr` · depends on 67.
- `context_intelligence/recovery/`: `store.py` (interface, local dev backend,
  production adapter using existing Postgres/Redis — no new dependency),
  `integrity.py` (cryptographic content hash — sha256 from `hashlib`),
  `references.py` (opaque random refs, `secrets.token_urlsafe`, unguessable),
  `retention.py` (TTL + deletion worker/interface; default 86400 s, max
  604800 s), encryption at rest (use the repo's existing secret/key
  management; audit events on store/retrieve/delete).
- Tenant-scoped authorization: retrieval for a different tenant is a 403-class
  rejection recorded as an audit event.
- **Storage failure prevents lossy transformation** (fail-to-original;
  `recovery.require_recovery_for_lossy: true`). Recovery may be disabled only
  for transforms declared lossless.
- Raw content is never emitted in ordinary telemetry.
- Config `recovery` block per §4.2.

Acceptance (SCIE-05): stored object retrieve + hash-verify; cross-tenant
rejected; expired ref rejected; storage failure ⇒ no lossy transform; lossless
allowed with recovery disabled; no raw content in telemetry/logs (asserted by
scan).

### Phase 76 — SCIE-13 Savings ledger

Branch: `feat/scie-13-savings-ledger` · depends on 65 (TE-1), 66 (TE-2), 67.
- Three buckets, **never summed into one figure**:
  - `routing_savings` — cheaper model chosen than requested/default; from the
    existing routing decision + price table.
  - `cache_savings` — cached input billed at cache rate vs full rate; from
    TE-1 columns + price table.
  - `compression_savings` — tokens removed by R6.4, priced at the model used;
    from the transform record + price table.
- Each bucket computed from its own evidence; no bucket estimated from another.
- Unknown model price ⇒ that bucket `null` for that request, never zero.
- Read-only and derived; stores no new source of truth beyond TE-1's columns;
  per-request detail kept only within existing usage retention.
- `GET /admin/usage/savings` — new, admin-auth, read-only; per-key totals +
  per-bucket breakdown. Follow the existing admin route conventions
  (`api/admin.py`, `usage_series` half-open `[from, to)` window).
- Config `savings_ledger` block (enabled, buckets, `unknown_price: null`).

Acceptance: the 6 spec items, 7 tests minimum (routing>0 others 0/null; cache
hit cache>0 from provider-reported tokens; compressed request compression
matches transform record delta; unknown price ⇒ null asserted; endpoint shape).

### Phase 77 — SCIE-14 Per-route R6.4 enablement

Branch: `feat/scie-14-r64-routes` · depends on 76.
- **Not new code.** (a) confirm the preview endpoint reports honestly;
  (b) add per-route enable path over the existing `optimization.policy.routes`
  schema (no schema change); (c) record `compression_savings` into SCIE-13;
  (d) document the risk.
- Global default stays **off**; enablement per route, owner-approved.
- Never enable on a tool-bearing route until D8; refuse with a **named reason**.
- Never enable where `estimate_input_tokens` fails closed — the pipeline already
  skips; keep it.
- Preview in `request_transform/preview.py` is the decision surface for a
  customer and must match actual transform output for the same input.

Acceptance: disabled policy ⇒ byte-identical messages (re-assert existing test);
enabled route compresses and records delta in SCIE-13; tool-bearing route
refused with named reason; preview output == actual transform output (property
test).

## 4. Wave sequencing and dispatch

| Order | Phase | Package | Depends on | Parallel with |
|---|---|---|---|---|
| 1 | 64 | SCIE-01 | — | — |
| 2 | 65 | SCIE-02 + TE-1 | 64 | — |
| 3 | 66 | SCIE-03 + TE-2 | 65 | — |
| 4 | 67 | SCIE-04 | 64, 65 | — |
| 5 | 68 | SCIE-05 | 67 | 76 (after 65, 66, 67) |
| 6 | 76 | SCIE-13 | 65, 66, 67 | 68 |
| 7 | 77 | SCIE-14 | 76 | — |

Wave A ends at the Wave A gate (all three merged, observe-only verified).
Wave B starts only after the Wave A gate report is accepted.

## 5. Review and merge discipline

- Primary reviewer: **review-r1** (codex, `gpt-6.2-astra`) — never the seat
  that wrote the code. review-r2 (claude-code) is secondary and must not be the
  author either (dev-build and dev-design are Claude Code).
- Each phase merges to `main` only after: ruff + mypy clean, full suite green
  (baseline 4465p/2f/20s), phase acceptance evidence recorded in the PR body,
  reviewer approval.
- Per-phase evidence: test counts, ruff/mypy output, commit SHA, PR number.
- Update `docs/planning/PHASE_MAP.md` (64–77 → Completed) and `SCIE/` docs
  status as each phase merges.
- Do not stop before all 7 phases above are declared COMPLETED with evidence.
