# D15 — Token Economics & Compression Strategy

**Status:** Strategy + build spec. **Proposed** — nothing here is authorized to build until the
owner signs the phase entries in `docs/planning/APPROVALS.md`.
**Date:** 2026-12-16
**Author:** Strategy & Architecture Advisor
**Evidence basis:** repository inspection 2026-12-16 (`src/sabiroute/request_transform/`,
`src/sabiroute/security/store.py`, `src/sabiroute/config/validation.py`,
`src/sabiroute/api/completions.py`, `docs/r6-*.md`), plus the external tool survey supplied by
the owner. External tool claims are **UNVERIFIED** — vendor/community sourced, not measured here.

---

## 0. The one-paragraph answer

SabiRoute is a **gateway**, not an agent harness. Most of the token-saving ecosystem is
agent-side tooling that sits between a coding agent and the model; SabiRoute sits between the
client and the provider. Only four levers are genuinely gateway-shaped, and only one of them is
compression. Because SabiRoute Cloud was decided at **at-cost pass-through with no token markup**
(D02 §9), token savings are the *customer's* money, not SabiRoute's revenue — so the product
must sell **provable, non-lossy savings** first and treat lossy compression as a late, opt-in,
per-route feature. Build four things in core, adopt three as plugins/skills, reject eight.

---

## 1. What already exists (do not rebuild)

| Component | State | Evidence |
|---|---|---|
| `request_transform/` package — 13 modules, 1,017 lines | Implemented, ships **dark** | VERIFIED BY INSPECTION |
| Whole-message removal compression (R6.4) | Implemented, 70 tests | `tests/test_r6_request_transform.py` |
| `OptimizationPolicy` — `enabled=False`, `strategy="none"`, `max_ratio` 0.25–1.0, `latency_budget_ms=150`, `byte_budget_ratio=1.25` | Implemented, frozen at startup | `config/validation.py:216` |
| Per-route policy override | Implemented | `resolve_optimization_policy` `config/validation.py:295` |
| Transform wired once per logical request, outside the attempt loop (I3) | Implemented | `api/completions.py:2512` |
| Preview endpoint — "what would compression do" without enabling it | Implemented | `request_transform/preview.py`, `api/admin.py:36` |
| `cache_control` breakpoint protection inside compression | Implemented | `request_transform/compression.py` |
| `cache_control` translation across protocols | Implemented | `protocols/anthropic_messages.py`, `translator.py`, `projection.py` |
| **Cache-hit accounting** (`cached_tokens`, cache read/write) | **ABSENT** | `security/store.py:80-81` stores only `prompt_tokens`/`completion_tokens` |
| R6.2 RTK-style state optimisation | Designed, **not implemented** | `docs/r6-architecture-decision-pack.md:448`; D4/D6/D8 OPEN/BLOCKED |
| R6.3 Caveman-style simplification | Designed, **not implemented** | D5 preservation boundaries OPEN |

**Consequence:** the compression engine is already built and safely dark. The gap is not
compression — it is **measurement** and **cache discipline**.

---

## 2. The strategic constraint that sets the order

D02 §9 accepted: managed upstream, **at-cost credit pass-through, no token markup**.

Therefore:

- A token saved is a **customer** saving. SabiRoute earns nothing extra from it.
- Compression's business value is **retention and differentiation**, not margin.
- Compression's business **risk** is a broken request — which costs trust and support time.
- The correct product is therefore: **prove the saving, never gamble the request.**

This inverts the industry default. Most tools lead with aggressive compression. SabiRoute should
lead with **cache alignment + provable accounting**, and let lossy compression be a per-route
opt-in the customer can preview before enabling.

---

## 3. Verdict table — every tool in the survey

| Tool / technique | Verdict | Home | Reason |
|---|---|---|---|
| Provider prompt caching & cache alignment | **BUILD (core)** | TE-2 | Deterministic, non-lossy, up to 90% off cached input. The single largest real saving |
| Cache-hit accounting / `ccusage`-class auditing | **BUILD (core)** | TE-1 | Absent today. You cannot sell or defend a saving you do not measure |
| Savings ledger (per key/route, attributed) | **BUILD (core)** | TE-3 | The differentiator: OpenRouter sells liquidity, nobody sells *provable* savings |
| R6.4 whole-message removal | **ENABLE (core, flag)** | TE-4 | Already built and tested. Needs measurement + per-route opt-in, not new code |
| Semantic routing to cheaper models | **ALREADY THE PRODUCT** | Phases 11–13 | The largest token lever of all. Do not duplicate; finish Phase 02 breadth |
| Server-side MCP / tool-output schema pruning | **BUILD (plugin)** | PL-15 | 80–90% on MCP payloads, but lossy and contract-bound. Must not be silent core behaviour |
| TOON compact serialization | **PLUGIN OPTION** | PL-15 | Belongs in the tool/MCP layer, not the gateway |
| RTK-style command-output filtering | **PLUGIN / SEAT TOOL** | TE-6 | Agent-side filter. R6.2 designed but D4/D6/D8 OPEN/BLOCKED — do not force into core |
| Caveman-style prose simplification | **DEFER** | R6.3 | Lossy prose rewriting; preservation boundaries unresolved. Lowest value, highest semantic risk |
| Headroom (compress-cache-retrieve) | **STUDY, DON'T SHIP** | R6.2/R6.3 design input | Its reversibility pattern is the right model for any lossy stage |
| Repomix / Aider repo map / Graphify / Context Mode | **ADOPT AS SKILLS** | TE-7 | Agent-side context engines. Zero-vendoring adoption, PL-9/PL-10 pattern |
| Ponytail (lazy-senior output discipline) | **ADOPT AS SKILL** | TE-7 | A prompt/skill, not infrastructure. Free |
| Token Optimizer (alexgreensh) | **PARTIAL — covered** | TE-1/TE-3 | Its dashboard is what TE-1/TE-3 build natively |
| LLMLingua / LLMLingua-2 | **REJECT for gateway** | — | Needs a local BERT encoder on the hot path — violates ADR-002 "keep CPU work off the hot path". Offline/batch only, if ever |
| OmniGlyph (text→image) | **REJECT** | — | Vision encoders hallucinate small characters and punctuation; adds latency; breaks caching |
| Soft prompts / learned gist tokens | **REJECT** | — | Requires white-box weights; breaks on model upgrade; impossible on closed APIs |
| Aggressive mid-sentence token pruning | **REJECT** | — | Dropping one token breaks code, JSON, diffs, legal text |
| Self-decompressing cipher / shorthand prompts | **REJECT** | — | Encoding/decoding costs more than it saves and degrades reasoning |
| Stacking multiple lossy compressors | **FORBIDDEN** | — | Each stage gambles a dropped line was unimportant. Write this into the product as a hard rule |

---

## 4. Build specs

### TE-1 — Cache-hit accounting (core)

**Goal:** every request records what the provider actually charged for cache, so savings are
provable and attributable.

**Schema (additive, nullable — no backfill, no rewrite):**

| Column | Type | Notes |
|---|---|---|
| `cached_tokens` | `Integer NULL` | Provider-reported cache **read** tokens |
| `cache_write_tokens` | `Integer NULL` | Provider-reported cache **creation** tokens |
| `cache_source` | `String(16) NULL` | `anthropic` \| `openai` \| `google` \| `none` \| `unknown` |

**Rules:**

- `NULL` means **unknown**, never zero. Same rule the cost table already follows.
- A provider that reports no cache fields yields `cache_source="none"` and `NULL` counts.
- Never infer cache hits from latency or from prompt equality. Only provider-reported numbers count.
- Streaming and non-streaming paths both populate it; a stream that ends without usage leaves `NULL`.

**Parameters:**

```yaml
telemetry:
  cache_accounting:
    enabled: true          # default true once shipped
    sources: [anthropic, openai, google]
```

**Acceptance (proof gate):**

1. A request against a provider that reports cache fields stores non-null `cached_tokens`.
2. A provider that reports nothing stores `NULL` + `cache_source="none"` — asserted, not assumed.
3. `/admin/usage/daily` and the per-key usage view expose cached vs uncached input.
4. Migration is additive; existing rows read back unchanged.
5. Tests: 6 minimum (populated, absent, streaming, non-streaming, mixed, migration round-trip).

**Tech:** SQLAlchemy Core additive migration, Pydantic response models, existing `store_executor`
path. No new dependency.

---

### TE-2 — Cache alignment (core)

**Goal:** make the provider's cache actually hit, deterministically, without touching content.

**What it does:**

1. **Stable prefix ordering** — system prompt → tool schemas → static RAG/context → conversation.
   Order is canonicalised, not re-sorted per request.
2. **Breakpoint placement** — emit `cache_control` at the end of each stable block, never inside
   a volatile one.
3. **Prefix immutability guard** — refuse to let any transform (including R6.4) rewrite a message
   at or before the last breakpoint. `compression.py` already protects these indices; TE-2 makes
   the rule **enforced and observable**, not just respected by one module.
4. **Drift detection** — if the computed prefix digest changes between two requests on the same
   key/route, record `cache_prefix_drift` with the reason (tool schema changed, system prompt
   changed, ordering changed).

**Parameters:**

```yaml
cache_alignment:
  enabled: true
  order: [system, tools, context, conversation]   # canonical, not configurable per request
  breakpoints: per_stable_block                    # per_stable_block | single | off
  min_prefix_tokens: 1024                          # below this, caching is not worth a breakpoint
  drift_detection: true
```

**Rules:**

- Alignment **never** changes message content, only order and breakpoint metadata.
- If a request cannot be aligned safely (multimodal, unknown shape), it passes through untouched
  and is labelled `aligned: false` with a reason.
- Alignment runs **before** compression, so compression sees the protected prefix.
- Alignment must be idempotent: aligning an aligned request is a no-op.

**Acceptance:**

1. Two identical requests on the same key produce the same prefix digest.
2. Changing a tool schema changes the digest and records `cache_prefix_drift` with reason.
3. A request with `cache_control` already present is not re-ordered destructively.
4. Compression never removes a message at or before the last breakpoint (property test).
5. Alignment adds < 2 ms p50 on a 20-message request (measured, not claimed).
6. Tests: 8 minimum (idempotence, drift, multimodal bypass, breakpoint placement, ordering
   stability, interaction with R6.4, disabled pass-through, latency).

**Tech:** pure Python over the existing message list; no new dependency; runs inside the existing
`request_transform` pipeline seam at `api/completions.py:2512`.

---

### TE-3 — Savings ledger (core)

**Goal:** answer "what did SabiRoute save this key this month, and how?" with three separate,
non-overlapping numbers.

**Attribution model — three buckets, never summed into one misleading figure:**

| Bucket | Meaning | Source |
|---|---|---|
| `routing_savings` | Cheaper model chosen than the requested/default one | Existing routing decision + price table |
| `cache_savings` | Cached input billed at the cache rate instead of full rate | TE-1 columns + price table |
| `compression_savings` | Tokens removed by R6.4, priced at the model actually used | Transform record + price table |

**Rules:**

- Each bucket is computed from its own evidence. No bucket is estimated from another.
- If the price for a model is unknown, that bucket reports `null` for that request — never zero.
- The ledger is **read-only** and derived; it stores no new source of truth beyond TE-1's columns.
- Per-request detail is retained only as long as the existing usage retention policy allows.

**Parameters:**

```yaml
savings_ledger:
  enabled: true
  buckets: [routing, cache, compression]
  unknown_price: null        # never 0
```

**Acceptance:**

1. A request routed to a cheaper model shows `routing_savings > 0` and the two others `0`/`null`.
2. A cache hit shows `cache_savings > 0` computed from provider-reported tokens.
3. A compressed request shows `compression_savings` matching the transform record's token delta.
4. Unknown price yields `null`, asserted.
5. `/admin/usage/savings` (new, admin-auth, read-only) returns per-key totals + per-bucket.
6. Tests: 7 minimum.

**Tech:** SQL aggregate over existing usage rows + price table; FastAPI read-only route; no new
dependency.

---

### TE-4 — Enable R6.4 behind a per-route flag (core, config only)

**Goal:** turn the already-built compressor on for routes where it is safe, with measurement.

**Not new code.** Work is: (a) confirm the preview endpoint reports honestly, (b) add the
per-route enable path, (c) record `compression_savings` into TE-3, (d) document the risk.

**Parameters (existing schema, no change needed):**

```yaml
optimization:
  policy:
    enabled: false          # stays false globally
    strategy: whole_message_removal
    max_ratio: 0.50
    latency_budget_ms: 150
  routes:
    long-context-summarise:
      enabled: true
      max_ratio: 0.40
```

**Rules:**

- Global default stays **off**. Enablement is per route, owner-approved.
- Never enable on a route that carries tool calls until D8 (tool pairing) is resolved.
- Never enable where `estimate_input_tokens` fails closed — the pipeline already skips; keep it.
- The preview endpoint must be the way a customer decides, not a guess.

**Acceptance:**

1. Disabled policy returns byte-identical messages (existing test, re-asserted).
2. Enabled route compresses and records the delta in TE-3.
3. Tool-bearing route refuses compression with a named reason.
4. Preview output matches actual transform output for the same input (property test).

---

### TE-5 — MCP / tool-output pruning (plugin, PL-15)

**Goal:** cut 80–90% of MCP payload tokens **outside** the gateway core.

**Why a plugin:** it is lossy, it needs a per-tool contract, and it must be visible to the
customer. Silent core rewriting of tool results would violate "SabiRoute decides, LiteLLM
executes" and make failures unattributable.

**Shape:** a controlled MCP tool proxy that (a) declares which fields each tool returns,
(b) strips undeclared fields server-side, (c) optionally emits TOON for structured arrays,
(d) logs bytes-in/bytes-out per tool, (e) fails open to the raw payload.

**Parameters:**

```yaml
mcp_pruning:
  enabled: false
  mode: allowlist            # allowlist | denylist | off
  tools:
    search_issues:
      keep: [id, title, state, assignee]
      drop_unknown: true
  serialization: json        # json | toon
  fail_mode: open            # open = raw payload on any error
```

**Acceptance:** declared fields preserved exactly; undeclared dropped; unknown tool passes
through; every prune logged with byte counts; zero network calls added.

---

### TE-6 — RTK-style command-output filtering (plugin / seat tool)

**Goal:** shrink noisy command output **before** it enters a seat's context.

**Why not core:** it is an agent-side filter. R6.2 is designed but D4 (cache isolation), D6
(retrieval strategy) and D8 (tool pairing) are OPEN/BLOCKED. Forcing it into the gateway now
would ship an unresolved design.

**Shape:** a SabiCrew seat tool wrapper that filters command output by declared pattern, keeps
the raw output retrievable (Headroom's reversibility lesson), and records bytes saved.

**Acceptance:** filtered output is a strict subset of raw; raw is retrievable by reference;
filtering never alters exit codes or stderr; savings recorded per invocation.

---

### TE-7 — External skills adoption (zero-vendoring)

Adopt, do not vendor — same rule as PL-9/PL-10.

| Skill | Use | Rule |
|---|---|---|
| Repomix / Aider repo map / Graphify | Codebase context for seats | Pinned tag, install command only, no source copied |
| Ponytail | Output-discipline prompt for seats | Skill text only |
| Headroom | **Design reference only** | Not installed; its reversibility pattern informs R6.2/R6.3 |

---

## 5. Tech stack

| Layer | Choice | Note |
|---|---|---|
| Language | Python 3.11 | ADR-002: Python through Phase 20 |
| Web | FastAPI (existing) | New routes are read-only admin routes |
| ORM | SQLAlchemy Core (existing) | Additive migrations only |
| Validation | Pydantic v2 (existing) | Frozen config models |
| Store | PostgreSQL (existing) | TE-1 columns; no new tables |
| Cache/signals | Redis (existing) | Prefix digests may be cached with TTL |
| Tests | pytest (existing) | Property tests for idempotence and prefix immutability |
| Lint/type | ruff + mypy (existing) | Must stay clean |
| Deps | **uv only** | No new runtime dependency for TE-1..TE-4 |
| Frontend | TypeScript (existing dashboard) | Savings view only; no new framework |

**Dependency rule:** TE-1 through TE-4 add **zero** runtime dependencies. If a proposal needs
one, it belongs in a plugin, not core.

---

## 6. Phase placement

| Item | Phase | Gate |
|---|---|---|
| TE-1 cache accounting | New phase **56** (proposed) | Owner signs APPROVALS |
| TE-2 cache alignment | Phase **56** | After TE-1 lands |
| TE-3 savings ledger | Phase **56** | After TE-1 + TE-2 |
| TE-4 enable R6.4 per route | Phase **56** | After TE-3 proves the baseline |
| TE-5 MCP pruning | **PL-15** | Plugin spec + owner sign |
| TE-6 RTK seat filter | **R6.2** | D4/D6/D8 resolved first |
| TE-7 skills | **PL-9/PL-10 pattern** | Registry listing only |

Phases 00–20 are untouched. Phase 56 is additive and does not renumber anything.

---

## 7. What NOT to build (write this into the product)

1. **No stacked lossy compressors.** One lossy stage maximum, ever. Chaining them is the
   documented failure mode.
2. **No compression inside a cached prefix.** It converts a cache read into a cache write and
   makes the request *more* expensive.
3. **No model-assisted rewriting on the hot path.** ADR-002 forbids CPU work there.
4. **No inferred cache hits.** Only provider-reported numbers.
5. **No silent tool-result rewriting in core.** That is PL-15's job, with a contract.
6. **No "tokens saved" number that mixes buckets.** Three numbers, three evidences.

---

## 8. Business framing (for D02/D09/D13 consistency)

- **Self-Host:** cache alignment + savings ledger are free, MIT, in the router. They make the
  gateway visibly cheaper to run than a naive proxy.
- **Cloud:** the savings ledger is the retention feature. A customer who can see "this key saved
  $41 last month" does not churn to a cheaper-looking competitor.
- **Never** sell compression as a paid capability. It is a quality-of-operation feature, and
  gating it would break the open-core line (D02 §4).

---

## 9. Open questions for the owner

1. Sign Phase 56 (TE-1..TE-4) or fold into an existing phase?
2. TE-1 retention: keep per-request cache columns for the existing usage window, or aggregate
   daily only?
3. TE-2: enable alignment by default for all routes, or opt-in per route like compression?
4. TE-5: is PL-15 the right home, or should MCP pruning wait for Phase 54 (MCP server)?
5. TE-6: does RTK filtering belong to SabiCrew seats only, or also to the SabiChat surface?

---

## 10. Status block

```
CURRENT GATE: owner approval — nothing here is authorized to build
CURRENT PHASE: proposed Phase 56 (TE-1..TE-4); PL-15 (TE-5); R6.2 (TE-6)
PROVEN: request_transform exists, ships dark, 70 tests; cache accounting absent
UNPROVEN: external tool claims (vendor-sourced); all savings figures
BLOCKED BY: owner sign-off; R6.2 D4/D6/D8 for TE-6
NEXT: owner answers §9, then TE-1 build spec is ready to hand to an agent
```
