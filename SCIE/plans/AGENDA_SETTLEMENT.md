# SCIE agenda — settled topics 1–8, with the language decisions explained

**Supersedes:** the 2026-12-18 draft of this file that carried topics 5–8 only, and the two parallel 2026-12-19 drafts reconciled into this document. Parent qitem `qitem-scie-full-build-20261216`.
**Linked from:** nothing yet. VERIFIED BY INSPECTION at `75abf3a`: no tracked file mentions `AGENDA_SETTLEMENT`; `SCIE/plans/WAVE_A_B_BUILD_PLAN.md` §1 is the seam map and does not cite it. A follow-up docs PR should add the back-link.
**Authority:** `SCIE/SCIE_ARCHITECTURE_AND_BUILD_SPECIFICATION.md` (sole build authority). The same 77,495-byte blob (`46fccad270e445f3c885065910e8c1707b26717e`) also sits at `docs/planning/SCIE_ARCHITECTURE_AND_BUILD_SPECIFICATION.md` on `main` (VERIFIED BY INSPECTION at `75abf3a`).
**Owner instruction (2026-12-18, verbatim, topics 5–8):** "while factory starts working, let's go finish settling our SCIE Agenda topics & state instantly".
**Owner instruction (2026-12-16, verbatim, topics 1–4, recorded in `docs/planning/APPROVALS.md`):** "So make this the SabiRoute_SCIE_Architecture_and_Build_Specification into new phases in README.md and make them into a new waves that is not part of the current wave 0-9 . So let's plan and we will dispatch the SCIE full build to factory and make sure we build all in the coming 24 hours".

**Provenance of this file.** Topics 5–8 were written 2026-12-18 into the working tree of the operator checkout and were never committed. On 2026-12-19 the file existed on disk as untracked, and `git cat-file` confirmed it was present in no ref on `origin` (all 218 remote branch heads were fetched and checked). During 2026-12-19 two drafts of the expanded file existed: the PR #299 draft (`orch-advisor@factory`, with the review fixes) and the operator-checkout working copy (with the runtime evidence pass). Neither was committed elsewhere. This document reconciles their unique content and preserves topics 5–8 verbatim (the block below is byte-identical in both drafts). Committing the file here does not convert the agent-settled topics 5–8 or the language decision (topic 8) into owner decisions; the owner may overturn them.

**Recording note (2026-12-19):** Topics 5–8 were settled 2026-12-18 by the agent under the owner's "settle instantly" instruction. Topics 1–4 were recorded as "done" in the operator-session agenda and are written out in full here from the spec (§1.3, §9, §17, §19), `SCIE/README.md`, `SCIE/EXISTING_TOKEN_SAVINGS.md`, and the approvals records (2026-12-16 owner acceptance; 2026-12-17 D15 additions). The original wording of the 2026-12-16 operator-session discussion is not recorded in the repository; the rationale below is drawn from the spec, approvals and merged code and is not a quotation. This file does not add requirements; it records choices and their evidence. The owner may overturn any of them.

**Evidence-label key (`CLAUDE.md` §2).** The agenda analysis below was not executed: no tests, linters, type checker, benchmark or browser run was performed for those sections. The one separate runtime pass is reported in the Status log and is labelled there.

| Label | Used for | Scope |
|---|---|---|
| **VERIFIED BY INSPECTION** | existence, location and counting facts — does this file exist at this ref, how many files have this extension, is this document committed | read directly from the repository at `75abf3a` |
| **VERIFIED BY RUNTIME** | observed executing, with command output | none was independently run for PR #299; the evidence pass in the Status log is reported and is marked **UNVERIFIED-ON-MAIN** here |
| **STATIC-ANALYSIS FINDING** | any claim about what code *does* — what a function returns, what a probe stamps, what a regex matches | code fact confirmed by reading; runtime consequence **not** proven |
| **INFERRED** | reasoning or cost/benefit conclusion drawn from cited documents | not measured or executed |
| **UNVERIFIED-ON-MAIN** | a claim whose only support is a document that is **not committed** (or a reported run not re-performed for this PR) | cited as reasoning; a reader on `main` cannot open the source |

Facts are checked against `origin/main` @ `75abf3a` (2026-12-19) unless another commit is named. In Parts B and C, citations to uncommitted D04, ADR-002, PL-8, PL-2 or the product strategy spec are **UNVERIFIED-ON-MAIN**; the blanket caveat in each part is authoritative and individual marks are not exhaustive.

## Agenda index

| # | Topic | State | Decision recorded here |
|---|---|---|---|
| 1 | Spec is sole authority, D15 unmerged | done | SCIE spec is the only build authority; D15 stays an unmerged idea source; only owner-approved items enter the build |
| 2 | TE-1..TE-4 approved and specified | done | four D15 items folded into the spec on 2026-12-17: TE-1 (§65), TE-2 (§66), TE-3 (§76), TE-4 (§77); TE-5..TE-7 not approved |
| 3 | Phase numbering 64–77 | done | append-only phases 64–77, SCIE Waves A–E separate from remediation waves 0–9 |
| 4 | SCIE-01 contracts — the first build step | done | SCIE-01 builds first (phase 64) because it changes no request behaviour; built and merged as #284 `7d9793c` |
| 5 | Wave A gate: what "Observe" must prove | settled | §5 below |
| 6 | Cloud vs self-host split for SCIE-12 | settled | self-host first; no cloud build in Waves A–B |
| 7 | Benchmark suite + release gates (§12) | settled | minimum suite + gate list below |
| 8 | Rust decision (§10.2) | settled | Python only for first release; see §8 and Part B |

**Wave/phase map used throughout (spec §19):**

| Wave | Phases | Work packages |
|---|---|---|
| A — Observe | 64–66 | SCIE-01 (64), SCIE-02 + TE-1 (65), SCIE-03 + TE-2 (66) |
| B — Safe deterministic optimization | 67, 68, 76, 77 | SCIE-04 (67), SCIE-05 (68), SCIE-13 + TE-3 (76), SCIE-14 + TE-4 (77) |
| C — Agent and MCP integrations | 69, 70 | SCIE-06 (69), SCIE-07 (70) |
| D — Retrieval intelligence | 71–73 | SCIE-08 (71), SCIE-09 (72), SCIE-10 (73) |
| E — Advanced and Cloud | 74, 75 | SCIE-11 (74), SCIE-12 (75) |

---

# Part A — Agendas 1–4 in full

## 1. Spec is sole authority, D15 unmerged

### What the agenda covers
This agenda settled two related questions: which document is the build authority for SCIE, and what status `D15-token-economics-and-compression-strategy.md` has.

### Why it exists
Two documents described token-saving work at the same time:

- `SCIE/SCIE_ARCHITECTURE_AND_BUILD_SPECIFICATION.md` — the engineering specification: architecture, work packages SCIE-01..SCIE-14, parameters, stack, plugin/skill decisions, phase map.
- `docs/planning/D15-token-economics-and-compression-strategy.md` — a business strategy memo (present on `origin/main` at `75abf3a`, blob `cb29f96`) that proposes token-economics mechanisms using TE-1..TE-7 labels and is not a specification. An untracked copy also exists at `docs/business/D15-token-economics-and-compression-strategy.md` in the operator working tree.

Without a ruling, the two could diverge (D15 describes mechanisms the spec does not specify, and the spec is the document the build and gates are written against). `SCIE/EXISTING_TOKEN_SAVINGS.md` already showed that planning prose had previously made false claims (the "Idempotency-Key dedupe" claim, and the "compression engine is already built" half-truth), so a single authority mattered.

**Verified state of D15 (VERIFIED BY INSPECTION at `75abf3a`):** `docs/planning/D15-token-economics-and-compression-strategy.md` **is present on `origin/main`** (blob `cb29f96954b1bf3fdf8bea07f3c588e47407d9f2`). "Unmerged" is true in the sense that matters: its content was not adopted as requirements and there is no `SCIE/D15-*.md`. The `docs/business/` path is an untracked working-tree copy. It is an idea source, not a spec.

### Options considered

| Option | What it would mean | Pros | Cons | Verdict |
|---|---|---|---|---|
| A. Merge D15 and treat it as co-authority | Put D15 on `main` beside the spec and let its items enter the build | Captures every idea in one place | Two authorities; D15 contains unspecced items (TE-5..TE-7 and non-TE material) and format that is not agent-buildable; contradicts the 2026-12-16 approval condition | Rejected |
| B. Fold all D15 TE items into the build | Adopt TE-1..TE-7 at once | Maximum scope | Not owner-approved; TE-5..TE-7 duplicate subjects already owned by SCIE-07, SCIE-06 and §8.3; would grow scope without specifications | Rejected |
| C. Spec is sole authority; approved D15 items are specified inside the spec; D15 stays an unmerged idea source | One authority; only owner-approved, fully specified items are built; D15 kept for reference | Clear authority; every built item has a spec section and an approval; matches the 2026-12-16 condition | D15 must remain visible to the owner outside git without being a build input | **Chosen** |
| D. Discard D15 entirely | Delete or ignore D15 | Removes a competing document | Loses the four items the owner did approve (TE-1..TE-4) and the idea source | Rejected |

### Decision and authority
- **Decision:** `SCIE/SCIE_ARCHITECTURE_AND_BUILD_SPECIFICATION.md` is the **sole build authority** for SCIE. D15 is an **idea source** and stays **unmerged**. An item from D15 enters the build only after its own owner approval and only after it is written into the spec itself.
- **Authority:** the owner's 2026-12-16 acceptance (`docs/planning/APPROVALS.md`, "SCIE — SabiRoute Context Intelligence Engine, phases 64–77"): *"D15 is a separate idea source, not part of this spec; any D15 item requires its own owner approval before it enters the build."* The spec header and §1.3 say the same. `SCIE/README.md` repeats the rule.
- **Recorded in the spec:** §1.3 lists the four approved D15 items (TE-1..TE-4) and says "They are specified in full inside the work packages below, and nowhere else." TE-5, TE-6 and TE-7 are explicitly **not** approved as additions; their subject matter is already covered by SCIE-07 (MCP Context Optimizer), SCIE-06 (Developer Output Optimizer) and §8.3 (agent skills).

### Concrete consequences
**Gets built**
- Work packages SCIE-01..SCIE-14 as written in the spec, with the four TE items inside the packages listed in Agenda 2.
- Every acceptance criterion is the one written in the spec §9; the spec's parameters (§4.2, TE-1, TE-2, SCIE-13, SCIE-14) are the config keys.

**Does NOT get built (and why)**
- D15's unapproved items (TE-5..TE-7 and any other D15 proposal) — no owner approval, and the subjects are already owned by SCIE-07 / SCIE-06 / §8.3.
- Any compression strategy outside §6's ten — the spec alone decides what exists (`SCIE/EXISTING_TOKEN_SAVINGS.md` shows none of §6 was built before SCIE).
- D15 is not adopted as requirements — it stays an unmerged idea source unless the owner decides otherwise.

### Cross-references
- **Work packages:** SCIE-01..SCIE-14 (the whole set); explicitly the four TE items in SCIE-02, SCIE-03, SCIE-13, SCIE-14.
- **Phases:** 64–77; TE items on 65, 66, 76, 77.
- **Waves:** A–E.
- **Related documents:** `SCIE/README.md` (authority table), `SCIE/EXISTING_TOKEN_SAVINGS.md` (verified state; the "Idempotency-Key" false claim), `SCIE/OPERATION_PRAXIS.md` ("done" definition: spec matches code).

### Parameters, keys, acceptance, evidence
- **Parameters / config keys:** none of its own; the authority rule applies to every key specified in the spec (for example `context_intelligence.*`, `telemetry.cache_accounting.*`, `cache_alignment.*`, `savings_ledger.*`, `optimization.*`).
- **Acceptance / evidence needed:**
  - `docs/planning/APPROVALS.md` carries the 2026-12-16 SCIE acceptance with the D15 condition (present).
  - The spec §1.3 lists exactly TE-1..TE-4 as approved and TE-5..TE-7 as not approved (present).
  - `docs/planning/D15-token-economics-and-compression-strategy.md` is on `origin/main` at `75abf3a` (blob `cb29f96`); it is not adopted as requirements (VERIFIED BY INSPECTION).
  - No build module cites D15 as a requirement — spec sections are the only cited authority (VERIFIED BY INSPECTION at `75abf3a`).
  - The spec exists at two paths with the same blob (`46fccad270e445f3c885065910e8c1707b26717e`); `README.md` links the `docs/planning/` copy (VERIFIED BY INSPECTION at `75abf3a`). Keeping both copies identical, or reducing one to a pointer, is a separate docs decision.
- **Gates still open:** the root `README.md` SCIE phase table still marks phases 64–75 `Planned (proposed)` and links `docs/planning/SCIE_ARCHITECTURE_AND_BUILD_SPECIFICATION.md`; `PHASE_MAP.md` marks 64–68, 76, 77 `Completed` but 69 `Planned (proposed)` although 69 is merged. A docs alignment PR is still owed (see Agenda 3).
- **Status today (2026-12-19, on `origin/main` @ `75abf3a`):** the spec is on `main`; the four approved TE items are merged (see Agenda 2); D15 is on `main` as an unadopted idea source.

*Evidence: the spec, approvals, README/D15 blobs and the absence of D15 citations in `src/` are VERIFIED BY INSPECTION at `75abf3a`; the rationale is INFERRED from those records.*

---

## 2. TE-1..TE-4 approved and specified

### What the agenda covers
The four D15 items the owner approved on 2026-12-17, each written into the spec as either an added deliverable or a new work package, with parameters, columns, routes and acceptance tests.

### Why it exists
`SCIE/EXISTING_TOKEN_SAVINGS.md` verified that before SCIE there was **no** token accounting for provider cache charges and no attributed savings reporting, while §5 of the spec asked for cache-aware policy with no mechanism to make a cache actually hit. D15 proposed four concrete mechanisms that filled those gaps. Each was approved individually on 2026-12-17 and folded into the spec §1.3 and the work packages below.

### The four items, their parameters and acceptance

| Item | Spec home | Phase / wave | Goal | Parameters / config keys | Acceptance criteria (spec §9) |
|---|---|---|---|---|---|
| **TE-1** cache-hit accounting | SCIE-02 added deliverable | **65** / A | Record what the provider actually charged for cache, so savings are provable | YAML block `telemetry.cache_accounting` with `enabled: true` and `sources: [anthropic, openai, google]`; additive nullable columns `cached_tokens Integer NULL`, `cache_write_tokens Integer NULL`, `cache_source String(16) NULL` (`anthropic \| openai \| google \| none \| unknown`) | 1. provider that reports cache fields stores non-null `cached_tokens`; 2. provider reporting nothing stores `NULL` + `cache_source="none"` (asserted); 3. `/admin/usage/daily` and per-key view expose cached vs uncached input; 4. migration additive, old rows read back unchanged; 5. ≥6 tests (populated, absent, streaming, non-streaming, mixed, migration round-trip) |
| **TE-2** cache alignment | SCIE-03 added deliverable | **66** / A | Make the provider cache reliably hit without touching content | `cache_alignment` block: `enabled: true`, `order: [system, tools, context, conversation]`, `breakpoints: per_stable_block`, `min_prefix_tokens: 1024`, `drift_detection: true` | 1. identical requests → same prefix digest; 2. changed tool schema → digest changes and `cache_prefix_drift` reason recorded; 3. existing `cache_control` not destructively re-ordered; 4. compression never removes at/before last breakpoint (property test); 5. < 2 ms p50 on a 20-message request (measured); 6. ≥8 tests |
| **TE-3** savings ledger | SCIE-13 (new work package) | **76** / B | Answer "what did SabiRoute save this key this month, and how?" as three separate buckets | `savings_ledger` block: `enabled: true`, `buckets: [routing, cache, compression]`, `unknown_price: null`; read-only route `GET /admin/usage/savings` | 1. cheaper-model request → `routing_savings > 0`, other two `0`/`null`; 2. cache hit → `cache_savings > 0` from provider-reported tokens; 3. compressed request → `compression_savings` matches transform record token delta; 4. unknown price → `null` (asserted); 5. `/admin/usage/savings` returns per-key totals + per-bucket; 6. ≥7 tests |
| **TE-4** per-route R6.4 enablement | SCIE-14 (new work package) | **77** / B | Turn the already-built R6.4 whole-message removal on per route with measurement | Existing schema, no change: `optimization.policy` `{enabled: false, strategy: whole_message_removal, max_ratio: 0.50, latency_budget_ms: 150}` and `optimization.routes.<route>` `{enabled: true, max_ratio: 0.40}` | 1. disabled policy returns byte-identical messages; 2. enabled route compresses and records the delta in SCIE-13; 3. tool-bearing route refuses compression with a named reason; 4. preview output matches actual transform (property test) |

Rules that bind all four: `NULL` means unknown, never zero; never infer a cache hit from latency or prompt equality; global compression default stays off and enablement is per route, owner-approved; never compress a tool-bearing route until D8 (tool pairing) is resolved; every lossy transform needs a valid recovery object (`SCIE-05`).

### Options considered

| Option | Pros | Cons | Verdict |
|---|---|---|---|
| A. Adopt TE-1..TE-4 as new standalone work packages/phases | Visible as separate items | Would renumber or extend the phase map; TE-1/TE-2 are parts of accounting and cache intelligence that already owned those deliverables | Rejected for TE-1/TE-2; taken for TE-3/TE-4, which had no home |
| B. Attach TE-1 to SCIE-02 (phase 65) and TE-2 to SCIE-03 (phase 66) as added deliverables; create new packages SCIE-13 (phase 76) for TE-3 and SCIE-14 (phase 77) for TE-4 | No renumbering; dependencies line up (TE-1 ← SCIE-02, TE-2 ← SCIE-03, TE-3 ← TE-1/TE-2/SCIE-04, TE-4 ← TE-3); each stays with the package already responsible for the mechanism | Phase numbers 76 and 77 sit in Wave B out of numeric order (they were appended after 64–75 existed) | **Chosen** |
| C. Approve all D15 TE items (TE-1..TE-7) | One approval pass | TE-5..TE-7 duplicate SCIE-07, SCIE-06 and §8.3; not specified in the spec | Rejected — TE-5..TE-7 explicitly not approved |
| D. Defer all four until after the first release | Smaller first release | No cache accounting, no alignment, no savings evidence; the whole "measure before compress" order of SCIE would fail | Rejected — approved 2026-12-17 and built |

### Decision and authority
- **Decision (VERIFIED BY INSPECTION of spec §1.3 and `SCIE/README.md`):** approve TE-1..TE-4 as specified in the spec §1.3 and the TE sections; TE-1 is an added deliverable of phase 65, TE-2 of phase 66, TE-3 is new work package SCIE-13 (phase 76), TE-4 is new work package SCIE-14 (phase 77). TE-5..TE-7 are not approved.
- **Authority:** owner approval 2026-12-17, recorded in the spec §1.3 ("Owner-approved D15 additions ... approved by the owner on 2026-12-17") and in the spec header; `SCIE/README.md` carries the same four-row table.
- **Recorded build state on `main` (VERIFIED BY INSPECTION at `75abf3a`, 2026-12-19):** phase 65 `077a186` (#285), phase 66 `119572c` (#287), phase 76 `bae09b1` (#291/#294), phase 77 `cf1e720` (#292/#295); `PHASE_MAP.md` marks all four Completed; Wave B gate report PASS on clean archive of `cf1e720` (`docs/planning/APPROVALS.md` "SCIE Wave B — ... COMPLETED (2026-12-19)").

### Concrete consequences
**Gets built**
- New additive SQL columns and `/admin/usage/daily` + per-key cached/uncached view (TE-1).
- Cache-alignment module in `context_intelligence/cache/`, provider profiles, prefix immutability guard and drift registry (TE-2).
- `monitoring/savings_ledger.py` with three separate buckets (`routing_savings`, `cache_savings`, `compression_savings`), never summed, plus `GET /admin/usage/savings` (TE-3).
- Per-route enablement of the existing `request_transform` R6.4 pipeline, recording `compression_savings` into SCIE-13 (TE-4). No new compressor is written for TE-4.

**Does NOT get built (and why)**
- TE-5..TE-7 as separate items — not approved; their ground is SCIE-07, SCIE-06 and §8.3.
- A single combined "tokens saved" figure — forbidden (ledger rule 9 in topic 7).
- Any default-on compression or cache rewriting — rules above; `ContextIntelligenceSettings.enabled=False`, `mode=OBSERVE` defaults.
- A TE-4 compressor — R6.4 already exists (built, dark); only enablement/measurement is added.

### Cross-references
- **Work packages:** SCIE-02 (TE-1), SCIE-03 (TE-2), SCIE-13 (TE-3), SCIE-14 (TE-4); dependencies SCIE-01 (contracts), SCIE-04 (deterministic engine), SCIE-05 (recovery), existing `request_transform` R6.4.
- **Phases:** 65, 66 (Wave A); 76, 77 (Wave B).
- **Waves:** A and B. Later waves consume the ledger: SCIE-06 / SCIE-07 (Wave C) record savings per bucket, SCIE-08..10 (Wave D) and SCIE-11 (Wave E) feed evidence into it.
- **Evidence files:** `tests/test_scie_02_accounting.py` (17 test functions), `tests/test_scie_03_cache_alignment.py` (38), `tests/test_scie_13_savings_ledger.py` (14), `tests/test_scie_14_r64_routes.py` (14) on `main` at `75abf3a` (VERIFIED BY INSPECTION).

### Gates still open
- Waves C, D, E not declared; phase 70 not merged at `75abf3a` (PR #298 open at the time of writing); the global compression default stays off and any per-route enablement is owner-approved.
- Tool-bearing route refusal remains until D8 is resolved.
- The docs table drift noted in Agenda 1/3 (README still lists 64–75 `Planned (proposed)` and its Wave B row lists only 67, 68, missing 76, 77).

*Evidence: parameters and acceptance criteria are VERIFIED BY INSPECTION of spec §9; build state and test-file counts are VERIFIED BY INSPECTION at `75abf3a`; suite results are relayed from the Wave A/B gate reports in the status log, not re-run for this PR.*

---

## 3. Phase numbering 64–77

### What the agenda covers
How SCIE is added to the existing 00–63 roadmap — which phase numbers it uses and how waves are defined.

### Why it exists
The repository already had phases 00–63 and remediation waves 0–9. SCIE needed an unambiguous, additive placement so existing phase references, evidence and gates were not disturbed (CLAUDE.md: "Do not renumber Phases 00–20").

### Options considered

| Option | What it would mean | Pros | Cons | Verdict |
|---|---|---|---|---|
| A. Renumber/reflow 00–63 to insert SCIE | Insert SCIE in place | Keeps numbers ordered by sequence | Breaks every existing phase reference, evidence record and gate; CLAUDE.md forbids renumbering 00–20 | Rejected |
| B. Append phases 64–77 and define SCIE Waves A–E separate from remediation waves 0–9 | SCIE takes new numbers; wave names separate | Existing 00–63 untouched; additive; matches the 2026-12-16 owner wording "into new waves that is not part of the current wave 0-9" | Two numbering systems coexist (remediation waves 0–9 and SCIE waves A–E); phases 76/77 sit in Wave B out of numeric order | **Chosen** |
| C. Put SCIE inside the existing remediation waves 0–9 | No new wave scheme | One wave scheme | Contradicts the owner's "not part of the current wave 0-9" instruction | Rejected |
| D. Use a separate document with no phase numbers | No roadmap rows | No number conflicts | Breaks the repository's phase-based tracking and gates | Rejected |

### Decision and authority
- **Decision:** SCIE occupies **phases 64–77** append-only; phases 00–63 are unchanged. SCIE **Waves A–E** are separate from remediation waves 0–9. Mapping (spec §19):

| Phase | Work package | Wave | Priority |
|---:|---|---|---|
| 64 | SCIE-01 Contracts, interfaces and policy skeleton | A | P0 |
| 65 | SCIE-02 Token accounting and baseline benchmark harness (TE-1) | A | P0 |
| 66 | SCIE-03 Prompt-cache intelligence (TE-2) | A | P0 |
| 67 | SCIE-04 Deterministic compression engine | B | P0 |
| 68 | SCIE-05 CCR and recovery infrastructure | B | P0 |
| 69 | SCIE-06 Developer Output Optimizer | C | P1 |
| 70 | SCIE-07 MCP Context Optimizer | C | P1 |
| 71 | SCIE-08 Query-aware context retrieval | D | P1 |
| 72 | SCIE-09 Codebase intelligence | D | P1/P2 |
| 73 | SCIE-10 Conversation context management | D | P2 |
| 74 | SCIE-11 Semantic compression backend | E | P2 |
| 75 | SCIE-12 Cloud optimization control plane | E | P2 |
| 76 | SCIE-13 Savings ledger (TE-3) | B | P0 |
| 77 | SCIE-14 Per-route R6.4 enablement (TE-4) | B | P0 |

  Wave order: **A → B → C → D → E**. Phases 76 and 77 belong to **Wave B** even though their numbers are higher than 69–75: they were appended by the 2026-12-17 TE approval and are dependencies of the savings/enablement work that Wave B gates.
- **Authority:** owner instruction 2026-12-16 (quoted in the header) and the acceptance entry in `docs/planning/APPROVALS.md`: "Phase numbers 64–77 assigned append-only; phases 00–63 unchanged. SCIE Waves A–E defined as separate from remediation waves 0–9." Spec §19 ("Phase and wave mapping (repository numbering, 2026-12-16)").

### Concrete consequences
**Gets built / recorded**
- Append-only rows in the spec §19, `docs/planning/PHASE_MAP.md` ("SCIE phases 64–77 (accepted 2026-12-16, owner; append-only)"), `docs/planning/APPROVALS.md`, and the root `README.md` SCIE table + waves table.
- Wave gates per `SCIE/OPERATION_PRAXIS.md`: A = observe only, B = recovery + per-bucket savings + safe default, C = exit codes/stderr/tool contracts preserved + RTK/MCP benchmarks, D = provenance/freshness/retrievability, E = off-by-default + quality gate + tenant isolation.
- Wave B declared COMPLETED 2026-12-19 on `cf1e720` (phases 67, 68, 76, 77) (VERIFIED BY INSPECTION of `PHASE_MAP.md` and `APPROVALS.md`).

**Does NOT get built (and why)**
- No changes to phases 00–63, no renumbering, no merging of the remediation waves 0–9 and SCIE waves.
- SCIE waves are not sub-waves of remediation waves 0–9.

### Cross-references
- All SCIE-01..SCIE-14; phases 64–77; Waves A–E (mapping table above).
- Documents: spec §19, `SCIE/README.md` "Phase map", `SCIE/OPERATION_PRAXIS.md` "Waves and gates", `docs/planning/PHASE_MAP.md`, root `README.md` "Phases 64–77" and "SCIE waves A–E", `docs/planning/APPROVALS.md`.

### Gates still open (documentation drift, VERIFIED BY INSPECTION on `origin/main` @ `75abf3a`, 2026-12-19)
- Root `README.md` phases 64–75 are all still **`Planned (proposed)`** (its SCIE table stops at phase 75; `grep -c "76\b" README.md` returns 0) and its "SCIE waves A–E" table lists Wave B as phases `67, 68` only (missing 76, 77); it also links `docs/planning/SCIE_ARCHITECTURE_AND_BUILD_SPECIFICATION.md`.
- `docs/planning/PHASE_MAP.md` marks 64–68, 76, 77 `Completed` but marks **69 `Planned (proposed)`** although phase 69 merged as `75abf3a` (#297 on 2026-12-19).
- `SCIE/OPERATION_PRAXIS.md` still says SCIE "Starts: only after remediation waves 0–9 are declared COMPLETED", while the 2026-12-16 owner acceptance authorised the full build directly; the waves have in fact been built.
- These are docs-only disagreements; they should be fixed in a docs PR that updates root `README.md`, `PHASE_MAP.md`, `SCIE/OPERATION_PRAXIS.md`, and the approvals block together. `PHASE_MAP.md` carries the merge SHAs and matches the merged commits; `README.md` is the table to correct.

---

## 4. SCIE-01 contracts — the first build step

### What the agenda covers
What SCIE-01 is, whether it can be built before the remediation waves 0–9 finish, and what the first code change of SCIE is allowed to contain.

### Why it exists
The spec's original §17 checklist ended with an instruction to implement **SCIE-01 only** and "Wait for owner approval before making code changes". The operator put the question to the owner: SCIE-01 is contracts, interfaces and policy skeleton — typed models, optimizer registry, config schema, observe-only mode, structured errors — and "it is the only thing that can be built before waves 0–9 finish, because it changes no request behaviour." The choice was: start SCIE-01 now in parallel, or hold it until the last two remediation waves are COMPLETED.

### Options considered

| Option | What it would mean | Pros | Cons | Verdict |
|---|---|---|---|---|
| A. Start SCIE-01 now, in parallel with remediation waves 0–9 | Build only the contracts/config/policy skeleton/observe-only inspector | Changes no request behaviour; unblocks every later SCIE package; no new auth/routing/provider logic; disabled when the config block is absent | Touches the tree during remediation; needs its own switch-off proof | **Chosen** |
| B. Hold SCIE-01 until the last two remediation waves are COMPLETED | Wait for waves 0–9 | Avoids parallel work in the tree | Delays the one piece that cannot conflict; no technical benefit since SCIE-01 is inert by default | Rejected |
| C. Build all of SCIE now | Implement phases 64–77 immediately | Fastest to the end state | At the time the sequencing said "SCIE does not start until remediation waves 0–9 are declared COMPLETED"; later the owner's 2026-12-16 instruction authorised the full build of phases 64–77 directly ("build all in the coming 24 hours") | Rejected at the time; superseded 2026-12-16 by the owner's full-build authorisation |
| D. Fold contracts into existing `request_transform`/`preview` modules instead of a new package | No new package | Fewer packages | Contracts would inherit transform coupling; "no duplicate auth, routing or provider execution logic" and module-boundary rules were the point of SCIE-01 | Rejected |

### Decision and authority
- **Decision:** SCIE-01 is the **first build step** and is **phase 64** (Wave A). It may be built in parallel with remediation waves 0–9 because it changes no request behaviour. Its scope is fixed to: module boundary and interface contracts; typed request/context/result models; optimizer registry; configuration schema and validation; feature flags; observe-only mode; structured error types; unit tests for policy selection. It does **not** implement compression algorithms, alter provider request behaviour, add dependencies, modify routing, or change production defaults.
- **Authority:** operator agenda item 4 ("SCIE-01 contracts — the first build step"); spec §9 SCIE-01; the owner's 2026-12-16 instruction (quoted above) superseding the §17 "SCIE-01 only, wait for owner approval" gate for the full build.

### Spec deliverables and acceptance (SCIE-01, spec §9)
Deliverables: module boundary and interface contracts; typed request/context/result models; optimizer registry; configuration schema and validation; feature flags; observe-only mode; structured error types; unit tests for policy selection.
Acceptance criteria:
1. SCIE can be disabled without changing existing request behaviour.
2. Observe mode never changes request payloads.
3. Unknown optimizer names and invalid policy settings fail validation.
4. No duplicate auth, routing or provider execution logic is introduced.

### What actually shipped (VERIFIED BY INSPECTION at `75abf3a`)
- **Merge:** `7d9793c` (#284), "feat(scie-01): SCIE contracts, config, policy skeleton (phase 64)" — package `src/sabiroute/context_intelligence/` with `contracts.py`, `config.py`, `policy.py`, `dispatcher.py`, `errors.py`, `inspector.py`, `classifier.py`, `api/routes.py` (`GET /internal/context/policies`, admin auth, no new auth logic).
- **Defaults in code** (`context_intelligence/config.py`, `ContextIntelligenceSettings`): `enabled: bool = False`, `mode: ScieMode = OBSERVE`, `fail_open: bool = True`; `extra="forbid"`, frozen. Sub-blocks and keys:
  - `budgets`: `max_inspection_ms=25`, `max_optimization_ms=150`, `max_request_bytes=8_388_608`, `max_recovery_object_bytes=33_554_432`, `minimum_expected_token_savings=64`, `minimum_expected_cost_savings_ratio=0.02`
  - `token_accounting`: `estimator=provider_tokenizer_when_available`, `fallback_estimator=conservative`, `record_estimates=true`, `prefer_provider_reported_usage=true`
  - `cache`: `preserve_stable_prefix=true`, `allow_prefix_mutation=false`, `prefer_cache_reuse_over_small_savings=true`, `provider_specific_controls=true`, `record_cache_read_tokens=true`, `record_cache_write_tokens=true`
  - `recovery`: `enabled=true`, `backend=local`, `encrypt_at_rest=true`, `default_ttl_seconds=86400`, `max_ttl_seconds=604800`, `require_recovery_for_lossy=true`, `tenant_isolation=strict`
  - `safety`: protects code, json, secrets, system instructions, tool schemas, legal/policy text; `reject_unknown_content_type_for_lossy=true`
  - `optimizers.<name>`: `enabled`, `mode`/`loss_class`, per-optimizer settings; unknown names fail at config load, never at request time.
- **Tests:** `tests/test_scie_01_contracts.py` contains 38 test functions on `main` (VERIFIED BY INSPECTION; spec minimum 12; commit message records 22 initially). Covers config validation, dispatcher, mode precedence, most-restrictive-wins, at-most-one-lossy per segment, non-conflicting lossless stacking, observe no-mutation property, endpoint auth + shape.
- **Evidence level:** implemented + tests + merged + gate-verified in the Wave A/B reports; not a live provider call (by design: observe mode touches no payload). The code/defaults/test-count/merge facts are VERIFIED BY INSPECTION at `75abf3a`; the suite result is relayed from those gate reports, not re-run for this PR.

### Concrete consequences
**Gets built**
- New package `src/sabiroute/context_intelligence/` with contracts, config, policy, dispatcher, observe-only inspector, structured errors, admin read-only route.
- A config block that is inert when absent: `context_intelligence` absent = disabled = behaviour identical to before.
- A registry keyed by `(name, version)` so later work packages (SCIE-02..14) register without changing the engine.

**Does NOT get built in SCIE-01 (and why)**
- Compression algorithms (SCIE-04, phase 67), recovery store (SCIE-05, phase 68), token accounting (SCIE-02), cache alignment (SCIE-03) — those are later packages.
- Any rewrite of auth, routing or provider execution — acceptance criterion 4.
- Any new runtime dependency — zero new runtime deps rule.
- Any change to provider request payloads in observe mode — acceptance criterion 2.

### Cross-references
- **Unblocks:** every later package; explicitly SCIE-07 (phase 70) lists SCIE-01 in its dependencies; SCIE-02/03 directly depend on it; SCIE-06 depends on SCIE-04/05.
- **Phases:** 64 (phase 64 is this package; the same package family continues to 65–77).
- **Waves:** A (64–66) is where SCIE-01 sits; its contracts are reused by B–E.
- **Evidence:** `tests/test_scie_01_contracts.py`, `PHASE_MAP.md` row 64, `docs/planning/APPROVALS.md` SCIE acceptance, spec §9 SCIE-01, spec §4.2/§4.3.

### Gates still open
- Wave C (phase 70 pending), Wave D (71–73), Wave E (74–75) gates.
- Docs: `README.md` still marks phase 64 `Planned (proposed)` (see Agenda 3).

---

## 5. Wave A gate — what "Observe" must prove

Wave A is COMPLETED when all of these hold on `main`, with evidence:

1. **SCIE disabled is inert.** With no `context_intelligence` / `cache_alignment` /
   `telemetry.cache_accounting` config block, existing tests pass untouched and two
   identical requests produce byte-identical provider payloads.
2. **Observe never modifies.** Observe-mode run over the baseline corpus leaves
   `messages` byte-identical (property test); only telemetry is written.
3. **Cache usage is recorded, not guessed.** TE-1: provider-reported cache counts
   land in `cached_tokens` / `cache_write_tokens` with `cache_source`; provider
   reporting nothing ⇒ counts NULL, `cache_source="none"`; stream-without-usage ⇒ NULL;
   migration is additive and old rows read back unchanged; `/admin/usage/daily` and
   the per-key view expose cached vs uncached (uncached only when both known).
4. **Cache alignment is safe.** TE-2: digest stable for identical requests; schema
   change ⇒ digest change + `cache_prefix_drift` reason; existing `cache_control`
   untouched; `protected_prefix_end(messages)` refuses any transform at/before the
   last breakpoint; multimodal bypass `aligned:false`; idempotent; p50 < 2 ms measured.
5. **Baseline suite exists.** `benchmarks/scie/` JSONL format + replay runner, no
   credentials needed, scrubbed of secrets, and it reports latency + task quality,
   not only token counts.
6. **Evidence is on `main`.** Phases 64, 65, 66 merged via PRs; `PHASE_MAP.md`
   marks 64–66 Completed; ruff + mypy clean; full suite green; zero new runtime deps.
7. **Gate report** posted to `orch-lead@factory`; only then is Wave B unblocked.

What the gate does **not** require: any compression, any savings number, any provider
live call, or any change to request payloads.

## 6. Cloud vs self-host split for SCIE-12

- **Self-host:** everything in Waves A–E runs in the existing single-tenant
  SabiRoute process: contracts, accounting, cache alignment, deterministic
  compression, CCR (local store), savings ledger, per-route R6.4, agent/MCP
  optimizers, retrieval, semantic backend. Nothing depends on SabiRoute Cloud.
- **Cloud-only (deferred, not built now):** tenant-level policy and
  organisation/project inheritance, tenant-isolated recovery storage and quotas,
  verified multi-tenant savings reports, provider/model/workload analytics, admin
  audit trail — i.e. only the multi-user control plane of SCIE-12.
- **Boundary rule:** no Wave A–E module may import a cloud-only concept (tenant id,
  quota, org policy). Where a hook is needed (recovery store backend, policy source)
  it is an interface with a self-host implementation only. The cloud control plane
  is a separate later decision, gated behind the single-host build being COMPLETED.
- **Effect on Waves A–B:** none — SCIE-12 is phase 75 (Wave E).

## 7. Benchmark suite + release gates (§12)

- **Suite location:** `benchmarks/scie/` — JSONL records, one workload per line,
  replayed by the runner in `benchmarks/scie/` with a fake or recorded provider so CI
  needs no credentials. Workload groups = spec §12.1 items 1–10; each record carries
  `workload_id`, `content_type`, `expected_task_check`, `expected_recovery`
  (optional), and content. Secrets are scrubbed before commit (asserted by test).
- **Metrics to report** (spec §12.2), per workload and per comparison in §12.3:
  original/optimized/cached/cache-write tokens, net cost savings (with overhead),
  task success, evidence recall, recovery success, p50/p95 added latency, failure
  rate. A metric whose input is NULL is reported as unknown, never 0.
- **Release gate list (adopted from §12.4, plus the two SCIE-wide rules):**
  1. no correctness regression on exact-content transform tests;
  2. 100 % tenant-isolation and recovery-authorization tests pass (for self-host:
     100 % of the store's isolation/authorization tests);
  3. no lossy transformation without a valid recovery object;
  4. no cache-control metadata regression;
  5. p95 added latency within the configured optimizer budget;
  6. semantic compression meets a predeclared task-quality threshold (Wave E only);
  7. reported net savings include compression inference and infrastructure overhead;
  8. every optimizer can be disabled immediately by config flag;
  9. (SCIE rule) the savings ledger never sums its three buckets into one figure;
  10. (SCIE rule) a high compression ratio is not a release gate by itself.
- **Per-wave gate application:** Wave A uses §5 above; Wave B applies gates 1, 3, 4,
  5, 8, 9, 10 on the deterministic paths; gate 6 is not applicable before Wave E.

## 8. Rust decision (§10.2)

- **Decision:** Python only for the first SCIE release. No Rust crate, no PyO3
  bindings, no local Rust service in Waves A–E.
- **Revisit trigger (not yet met):** measured Python hot-path cost that makes the p95
  optimizer budget (§7 gate 5) fail on the baseline suite, with one named hot path and
  its profile. Then: golden fixtures identical between Python and Rust (§10.2 step 6).
- **Effect:** zero new runtime dependencies for all waves, as already required.

---

# Part B — the no-Rust / Python decision, explained for a reader who knows nothing about Rust

Sources for everything below, split by whether they are in the repository this
commit lands on:

| Source | In `75abf3a`? | What it is used for here |
|---|---|---|
| `SCIE/SCIE_ARCHITECTURE_AND_BUILD_SPECIFICATION.md` §10, §10.2 | **Yes** (VERIFIED BY INSPECTION) | the stack table and the Rust sequence |
| `SCIE/OPERATION_PRAXIS.md` | **Yes** (VERIFIED BY INSPECTION) | "what is NOT in the first release" |
| shipped code on `origin/main` @ `75abf3a` | **Yes** (VERIFIED BY INSPECTION) | what RTK actually is in our tree |
| `docs/business/D04-production-technology-decision.md` | **No — uncommitted** | business analysis quoted in B.1, B.3, B.4 |
| `docs/planning/ADR-002_performance_language_and_engine_boundary.md` | **No — uncommitted** | the trigger table quoted in B.1, B.3, B.4 |
| `docs/planning/plugins/PL-8_TYPESCRIPT_SDK_BUILD_SPEC.md`, `PL-2_ROUTE_PACKS_BUILD_SPEC.md` | **No — uncommitted** | the "Go/Rust only on a measured trigger" stack rule in B.4 |
| `docs/business/D13-plugin-skill-blueprint-and-phase-register.md` | **Yes** (VERIFIED BY INSPECTION) | the D13 frontend/TypeScript and PL-8/PL-2 register entries |
| `SabiRoute_Product_Strategy_AND_Build_Spec_2026-12-18.md` | **No — uncommitted** | the cloud Helm/Terraform row in Part C |

> **BLANKET CAVEAT FOR PART B — read before every citation below.** Every reference
> to **D04**, **ADR-002**, **PL-8**, **PL-2** or the product strategy spec anywhere in this part is
> **UNVERIFIED-ON-MAIN**: all five are uncommitted and absent from
> `origin/main` @ `75abf3a` (VERIFIED BY INSPECTION — `git cat-file -e
> 75abf3a:<path>` fails for each). They are cited because they carry the reasoning,
> not as repository evidence. Only the spec sections, `SCIE/OPERATION_PRAXIS.md` and
> the shipped code are on `main`. Nothing in Part B is quotable to a reader on
> `main` unless those five land too. Individual `UNVERIFIED-ON-MAIN` marks below
> flag the load-bearing claims; they are **not** an exhaustive list of citations —
> this caveat is.

**Read this before trusting any D04, ADR-002, PL or strategy citation below.** VERIFIED BY
INSPECTION at `75abf3a`: `docs/business/D04-production-technology-decision.md`,
`docs/planning/ADR-002_performance_language_and_engine_boundary.md`,
`docs/planning/plugins/PL-8_TYPESCRIPT_SDK_BUILD_SPEC.md`,
`docs/planning/plugins/PL-2_ROUTE_PACKS_BUILD_SPEC.md` and
`SabiRoute_Product_Strategy_AND_Build_Spec_2026-12-18.md` exist only as **untracked files in the
operator checkout** and are absent from `main`. They are quoted here because they
carry the reasoning, but a reader on `main` cannot open them, and their content is
not yet under version control. Landing them is a separate owner decision, not part
of this docs PR. Individual `UNVERIFIED-ON-MAIN` marks below flag load-bearing claims; they are not exhaustive — the blanket caveat above is. `docs/business/D13-plugin-skill-blueprint-and-phase-register.md` is on `main`.

## B.1 Why the SCIE build chose Python, not Rust

The honest headline: **Rust was never the alternative on the table, because the
bottleneck is not CPU.** Every reason below is in that order of importance.

1. **The workload is waiting, not computing.** A gateway request spends most of its
   wall-clock time waiting on a provider (typically 1–30 s, dominated by a ~300 ms
   provider time-to-first-token), then on Redis and PostgreSQL. D04 §1 puts it
   plainly: Python's weakness is not throughput at this scale. A compiled language
   buys speed on the millisecond the router spends thinking, next to a 300 ms wait.
   **INFERRED** from D04 §1 (**UNVERIFIED-ON-MAIN**: D04 uncommitted) and the workload table; no benchmark was run.
2. **The engine is already Python.** SabiRoute is a Python control plane over
   LiteLLM, which is itself Python. Writing SCIE in Rust would put a compiled
   component between two Python ones and add a build, packaging and FFI boundary
   for no measured gain. Spec §10: "Do not rewrite the gateway in Rust to obtain
   compression performance before profiling proves Python is the bottleneck."
   **VERIFIED BY INSPECTION** of the quoted spec text; the claim that Python is not the bottleneck is D04's analysis and is **INFERRED**, not measured here.
3. **The one defensible asset is the decision layer.** Policy, health, budgets,
   fallback and the future scoring code are Python-friendly and cannot be rewritten
   cheaply or safely (D04 §0, **UNVERIFIED-ON-MAIN**). A rewrite would invalidate every live-verified
   evidence claim, and `CLAUDE.md` §2 forbids upgrading a label without new runtime
   proof. D04 §6 (**UNVERIFIED-ON-MAIN**) prices a premature rewrite at 3–6 months of the scarcest resource. **INFERRED** from D04 (§0, §6, uncommitted).
4. **Wave A and Wave B carry a zero-new-runtime-dependency constraint**
   (`WAVE_A_B_BUILD_PLAN.md` §0, VERIFIED BY INSPECTION). Rust would break it immediately: a crate means a
   `Cargo.toml`, a toolchain, a build step in CI, and a wheel per platform. **INFERRED** from the tracked constraint.
5. **What we lose by not using Rust** — stated plainly, not minimised: tail latency
   under high concurrency and per-connection memory are Python's real weak points
   (D04 §1, **UNVERIFIED-ON-MAIN**). At solo-founder traffic those are not binding, and ADR-002.2 (**UNVERIFIED-ON-MAIN**) ranks the
   signals that would make them binding (A–D) as *capacity* problems to be solved by
   capacity, not by a language. **INFERRED** from D04 §1 and ADR-002.2 (both uncommitted).

**Development speed and maintainability (VERIFIED BY INSPECTION at `75abf3a`).** The repository is 732 Python files and 376 Python test files on `main`; config validation, auth, routing, telemetry, CI (ruff, mypy, pytest) and the agent seats are all Python-based. A Rust core would add a second toolchain (cargo, maturin/wheels), a second set of golden fixtures (spec §10.2 step 6), a second security/supply-chain review and a smaller contributor pool.

**Python versus Rust trade-offs (INFERRED; no language benchmark was run on this host).**

| Dimension | Python (chosen) | Rust (not now) |
|---|---|---|
| CPU per transformation | Slower for tight string/JSON loops; GC pauses possible | Fast, predictable, low allocation |
| Tail latency under load | Needs CPU off the hot path (ADR-002.4; ADR uncommitted, **UNVERIFIED-ON-MAIN**) | Better raw ceiling |
| Memory per idle connection | Highest | Lower |
| Streaming/SSE concurrency | Hundreds to low thousands per node | Tens of thousands |
| Self-host deployment | Docker image + `docker compose` | Single static binary |
| Defect safety | Runtime errors; mitigated by mypy strict + tests | Compile-time memory safety; more unsafe/FFI risk at the boundary |

**STATIC-ANALYSIS FINDING / INFERRED:** no benchmark or profile on this host shows the Python optimizer missing its p95 budget; the revisit trigger in §8 has not fired.

## B.2 RTK: is it the component that needs Rust?

**No.** This is the single most common misreading of the SCIE documents, and it is
worth being blunt about.

- **RTK (Rust Token Killer) is a design reference, not a component we build.**
  Spec §1 lists it among "architectural references, not a recommendation to install
  every tool or chain their compressors together": *RTK (Rust Token Killer):
  developer-command and terminal-output compaction.* Its Rust-ness is a fact about
  somebody else's project. **VERIFIED BY INSPECTION.**
- **What we actually built is a Python compaction library plus a benchmark that
  only *probes for the presence* of an `rtk` binary. It never produces RTK
  comparison numbers, whether or not the binary is installed.**
  VERIFIED BY INSPECTION at `75abf3a`, `src/sabiroute/context_intelligence/
  developer_output/benchmark.py`: `rtk_probe()` (lines 82-101) runs
  `[path, "--version"]` and returns only `available`, `path` and `version`. At
  lines 192-195 the result is stamped `comparison = "adapter_not_reviewed"` when
  `rtk` is available and `"rtk_not_available"` when it is not — **in both cases a
  status string, never a measured number.** An earlier revision of this section
  claimed the report "records comparison numbers" when `rtk` is on PATH. That was
  wrong and is corrected here; the module docstring at lines 14-17 states the
  accurate rule. The recorded report `docs/benchmarks/scie-06-rtk-comparison.json`
  has `rtk: {available: false, path: null, version: null, comparison: rtk_not_available}`
  (the binary is absent on the build host; no RTK numbers were invented). The
  fixtures are `tests/fixtures/scie06/rtk_benchmark_cases.json`, synthetic and scrubbed.
  **STATIC-ANALYSIS FINDING** — the code was read; it was not executed.
- **Phase 69 is pure Python (VERIFIED BY INSPECTION at `75abf3a`).** `src/sabiroute/context_intelligence/developer_output/` contains `adapters.py`, `benchmark.py`, `contract.py`, `fields.py`, `redaction.py`, `service.py` and `summarizer.py`, reusing the SCIE-04 deterministic compactors for git, tests, build, packages, linters and containers. No RTK adapter ships because the license/API review is not complete (`docs/scie-06-developer-output-optimizer.md:203-208`).
- **There is no Rust dependency, and every `cargo`/Rust-shaped hit in `src/` is
  either the word "trust" or a command name the compaction adapters recognise —
  none is a Rust toolchain.** **STATIC-ANALYSIS FINDING** at `75abf3a` (the grep
  commands were run, but nothing under test was executed). Exact command
  and its real output, so this is checkable rather than asserted:

  ```
  $ grep -rniE "cargo|rust|pyo3" src/ | wc -l     -> 170
  $ grep -rniE "cargo|rust|pyo3" src/ | grep -ciE "trust"  -> 156   ("trusted", "trustworthy")
  $ grep -rniE "cargo|rust|pyo3" src/ | grep -cviE "trust" -> 14    (the only candidates)
  ```

  Those 14 are output-parsing or adapter-registry entries. The complete list, one
  per hit, so it can be checked against the command above — paths under
  `src/sabiroute/`:

  | # | File:line | What it is |
  |---|---|---|
  | 1 | `context_intelligence/developer_output/summarizer.py:47` | `# Rust panic / assertion` diagnostic comment |
  | 2 | `context_intelligence/developer_output/fields.py:53` | `_CARGO_FAILED` regex |
  | 3 | `context_intelligence/developer_output/fields.py:73` | `_CARGO_FAILED` referenced |
  | 4 | `context_intelligence/developer_output/adapters.py:7` | docstring naming `cargo` |
  | 5 | `context_intelligence/developer_output/adapters.py:9` | docstring naming `cargo` |
  | 6 | `context_intelligence/developer_output/adapters.py:12` | docstring naming `cargo` |
  | 7 | `context_intelligence/developer_output/adapters.py:60` | `"cargo": frozenset({"test", ...})` |
  | 8 | `context_intelligence/developer_output/adapters.py:74` | `"cargo": frozenset({"build", ...})` |
  | 9 | `context_intelligence/developer_output/adapters.py:88` | CLI list containing `cargo` |
  | 10 | `context_intelligence/developer_output/adapters.py:97` | CLI list containing `rustc` |
  | 11 | `context_intelligence/compression/terminal_compactor.py:16` | docstring naming `cargo` |
  | 12 | `context_intelligence/compression/terminal_compactor.py:23` | docstring naming `cargo` |
  | 13 | `context_intelligence/compression/terminal_compactor.py:83` | `cargo` test-runner regex |
  | 14 | `context_intelligence/compression/terminal_compactor.py:250` | `return "cargo"` |

  None is a Rust toolchain, a Rust source file or a Rust build dependency.
  **STATIC-ANALYSIS FINDING.**

  Three earlier revisions of this bullet were wrong and are corrected here. The
  first said the only such hits were the word "trusted". The second said there were
  "13 hits" and attributed that to a word-boundary pattern
  (`cargo|\brust\b|pyo3`); that number is in fact what the *same* pattern returns
  once `trust` hits are filtered out (14 minus the one `rustc` hit that the
  word-boundary form does not match), and the second revision also claimed that
  pattern "matches `RustToken`/`rustc` in comments", which is false —
  **STATIC-ANALYSIS FINDING**, `grep -rniE "cargo|\brust\b|pyo3" src/ | grep -cviE "trust" |
  grep -icE "rusttoken|rustc"` returns **0**. The third revision fixed the count but
  listed only 13 of the 14 hits, omitting `adapters.py:97`. The pattern quoted here
  returns **170**, of which 156 are `trust`/`trustworthy`. The conclusion was never
  in doubt — no `Cargo.toml`, no `Cargo.lock`, no PyO3, no Rust source on `main` —
  but each revision was corrected only after being checked, because a count that
  cannot be reproduced, or a list that does not match its own count, is not
  evidence.
- **The spec keeps an RTK-compatible adapter as optional and gated.** SCIE-06 lists
  "Optional RTK-compatible adapter, subject to license/API review"; spec §7's
  candidate table marks RTK "Optional CLI and integration/reference" with the
  caution "Not a universal terminal-output gateway optimizer". The skill pack
  `src/sabiroute/harness/skill_packs/sabiroute-compression-benchmark/SKILL.md:33-35` enforces it: never invent RTK
  numbers; report `adapter_not_reviewed` until the compatibility review is done. **STATIC-ANALYSIS FINDING** — spec text and skill file read, not executed.

**So what would a Rust version of *our* compaction give, and cost?** A Rust
implementation of the same deterministic compaction (JSON/log/terminal/diff) would
give lower per-transform CPU, better memory predictability, and a single static
binary. It would cost: a second implementation to keep in lockstep, a toolchain in
CI, cross-platform wheels for every self-host user, and a hiring profile the team
does not have. Spec §10.2 step 6 requires **identical golden fixtures between the
Python and Rust implementations** — that is the real price: every transform gets
twice the test surface forever. **INFERRED** from spec §10.2 step 6 and the cited cost/benefit comparison.

**If SabiRoute used a Rust RTK (the real binary or a Rust re-implementation), what would it give and cost?**

| Gives | Cost |
|---|---|
| Faster parsing/compaction of very large terminal output | A Rust toolchain and cross-platform release binaries to build, ship and keep in parity |
| Single small static binary for users | License review of RTK's terms; supply-chain review of its dependencies |
| Memory safety in the parser (fuzzed input is attacker-controlled text) | A second implementation to keep in golden-fixture parity with the Python optimizer (§10.2 step 6) |
| Lower memory for huge outputs | Contradicts "zero new runtime dependencies" and "do not require users to install RTK" unless strictly optional |
| — | Hiring/contribution: contributors are Python-first; Rust is a scarce skill (D04; uncommitted, **UNVERIFIED-ON-MAIN**) |

**Verdict:** RTK is a reference and benchmark target, not a required Rust component. An optional RTK-compatible adapter would call an external binary only if its interface and license permit it, and would stay optional and disabled by default. **INFERRED** from spec §9 SCIE-06 and the built code.

## B.3 Why "we settled for Python" — the actual reasoning, step by step

Not a conclusion inherited; a chain that was walked. **INFERRED** from D04 and ADR-002 (both uncommitted, **UNVERIFIED-ON-MAIN**) plus the on-main spec and code; not measured here.

1. **Name the workload.** LLM proxy: I/O-bound, token-bound, tiny CPU per request
   (D04 §1, **UNVERIFIED-ON-MAIN**).
2. **Find the dominant cost.** The hop: SabiRoute → LiteLLM → provider. "An extra ms
   in your router is noise next to a 300 ms provider TTFT" (D04 §1, **UNVERIFIED-ON-MAIN**).
3. **Ask what a rewrite would even fix.** A Rust control plane sitting on top of a
   Python engine is, in D04's words, "theatre". The real migration trigger is
   *leaving LiteLLM*, not a language benchmark (D04 §0; ADR-002.2 signal F — both **UNVERIFIED-ON-MAIN**).
4. **Make it falsifiable instead of a preference.** ADR-002.2 (**UNVERIFIED-ON-MAIN**)
   lists six instrumented signals with ranked triggers (F > E > B > A > C > D) and
   states: firing one opens a review, **it does not authorise a rewrite**.
5. **Keep CPU off the hot path regardless.** ADR-002.4 (**UNVERIFIED-ON-MAIN**):
   token estimation, cost computation, scoring features and telemetry writes are
   enqueued; the hot path awaits I/O only. This is what makes "Python is fine" hold
   for years, independent of language.
6. **Only then consider a second language** — for one bounded service behind the
   ADR-002.3 envelope, never a big-bang port (ADR-002.5, both **UNVERIFIED-ON-MAIN**).

**If the real reason is simpler than it looks, here it is:** the reason is simpler.
Python was chosen because the codebase is already Python, the engine is Python, and
no measurement has ever shown Python to be the bottleneck. Everything else above is
the discipline that keeps that answer from being a guess. **INFERRED** from D04 §0
and §1, which state this directly.

## B.4 Where Rust could be added later, without rewriting anything

| Boundary | How | Cost |
|---|---|---|
| **Hot-path accelerator behind an optimizer contract** | Spec §10.2: implement the contract in Python first, benchmark, name one or two proven hot paths, then reimplement *only those* in Rust behind PyO3 or a local service | Lowest. Needs identical golden fixtures (§10.2 step 6) — double test surface |
| **Optional sidecar / local service** | A separate process reached over a local interface; SCIE keeps a Python fallback when it is absent | Medium. Process supervision, packaging, failure mode design |
| **Plugin boundary** | D13's fixed stack rule already permits "Go/Rust only on a measured trigger" (`PL-8_TYPESCRIPT_SDK_BUILD_SPEC.md:16`, `PL-2_ROUTE_PACKS_BUILD_SPEC.md:16`) — **UNVERIFIED-ON-MAIN**: both PL specs are uncommitted | Low architecturally; the trigger must exist first |
| **WASM policy evaluator** | D04 §3.4's one defensible Rust case: something shipped to every self-host user that cannot be gotten wrong — **UNVERIFIED-ON-MAIN**: D04 is uncommitted | High for today; not justified |

A fifth path is **full service extraction** (ADR-002.5, uncommitted — **UNVERIFIED-ON-MAIN**): if a recorded trigger fires, extract one bounded service behind the versioned envelope; highest cost and never a big-bang rewrite.

**What blocks all four, and what to do instead now (INFERRED from ADR-002.2/002.3, both uncommitted and UNVERIFIED-ON-MAIN):** ADR-002.2's triggers must
fire, and ADR-002.3's versioned plane↔engine envelope is the prerequisite that makes
any of them cheap (both **UNVERIFIED-ON-MAIN**: ADR-002 is uncommitted). Neither is a Rust decision. The cheapest correct action is the
one already taken: keep Python, instrument the signals, and profile before
believing any performance claim.

---

# Part C — "Skipped languages" concern: every language / runtime / tool in the stack

**Method.** Every tracked file on `origin/main` @ `75abf3a` was inventoried by extension (`git ls-tree -r --name-only`, VERIFIED BY INSPECTION), and each language was checked against the tree rather than against a document. Stack documents were also checked, with one caveat: `docs/business/D04-production-technology-decision.md`, `docs/planning/ADR-002_performance_language_and_engine_boundary.md`, `docs/planning/plugins/PL-8_TYPESCRIPT_SDK_BUILD_SPEC.md`, `docs/planning/plugins/PL-2_ROUTE_PACKS_BUILD_SPEC.md` and `SabiRoute_Product_Strategy_AND_Build_Spec_2026-12-18.md` are **uncommitted** (UNVERIFIED-ON-MAIN) and are cited as "where mentioned" only. `docs/business/D13-plugin-skill-blueprint-and-phase-register.md` is on `main` (VERIFIED BY INSPECTION). The "built on main" column never depends on uncommitted documents; it is decided by files present on `main`. **STATIC-ANALYSIS FINDING** overall: the tree was read, nothing was executed for this scan.

*Scan sources on main: `SCIE/SCIE_ARCHITECTURE_AND_BUILD_SPECIFICATION.md`, `SCIE/OPERATION_PRAXIS.md`, `docs/planning/PHASE_MAP.md`, `docs/planning/APPROVALS.md`, `docs/business/D13-plugin-skill-blueprint-and-phase-register.md`, `CLAUDE.md`, the root `README.md`, and the `origin/main` tree at `75abf3a`; uncommitted sources are named inline and marked **UNVERIFIED-ON-MAIN**.*

> **BLANKET CAVEAT FOR PART C.** As in Part B, every reference to **D04**,
> **ADR-002**, **PL-8**, **PL-2** or the product strategy spec here is **UNVERIFIED-ON-MAIN** — all five are
> uncommitted and absent from `origin/main` @ `75abf3a`. In this part they appear
> only in the "where mentioned" column and in C.2's recommendations; no "built?"
> verdict depends on any of them. The individual `UNVERIFIED-ON-MAIN` marks are not
> exhaustive; this caveat is.

## C1. What the scan found (and whether it is built, deferred, or dropped)

| Language / runtime / tool | Where it appears | Built on `main`? | State | What it would be for |
|---|---|---|---|---|
| **Python 3.11–3.13** | spec §10 "Core engine"; every package; `pyproject.toml requires-python = ">=3.11,<3.14"` | **Yes** — 732 `.py` files, 376 test files | Built | The gateway and all of SCIE |
| **JavaScript (plain)** | `web/app.js`, `web/dashboard/{dashboard,landing}.js`, `web/*.html`, `web/*.css` | **Yes** | Built; Phase 15 dashboard verified in a browser | Frontend console |
| **Node.js (`.mjs`)** | `scripts/phase15_*.mjs` — 5 files (VERIFIED BY INSPECTION at `75abf3a`): `scripts/phase15_a11y_states_verify.mjs`, `scripts/phase15_a11y_tree_verify.mjs`, `scripts/phase15_console_table_probe.mjs`, `scripts/phase15_sr_surface.mjs`, `scripts/phase15_verdict_measure.mjs` | **Yes** (dev-only scripts) | Tooling only; not a runtime dependency of the server | Browser/a11y verification scripts |
| **TypeScript** | D13 §1 on `main` ("frontend TypeScript only"); ADR-002.1, D04 §3.3 and planning specs PL-10/PL-7/PL-4/PL-3 (**UNVERIFIED-ON-MAIN** — uncommitted) | **No** — no `.ts`/`.tsx`, no `package.json`, no `tsconfig` on `main` (VERIFIED BY INSPECTION) | Deferred / not started; **drift**: the actual frontend is vanilla JS, not TypeScript | Typed frontend and TS client SDK |
| **TypeScript client SDK (`sabiroute-ts`, PL-8)** | D13 §2 (PL-8) on `main`; `docs/planning/plugins/PL-8_TYPESCRIPT_SDK_BUILD_SPEC.md` is uncommitted (**UNVERIFIED-ON-MAIN**); Phase 55/63 "owner parallel" | **No** | Spec only (PROPOSED per uncommitted PL-8); hard gate: Phase 26 wire-format freeze | A zero-dependency typed client for the OpenAI-compatible API |
| **Rust (RTK reference)** | spec §1, §7 candidate tools, §9 SCIE-06 (on `main`); `docs/benchmarks/scie-06-rtk-comparison.json` records `rtk: {available: false, comparison: rtk_not_available}` (VERIFIED BY INSPECTION at `75abf3a`) | **No** (RTK absent on build host; the probe never produces RTK numbers even when present — see Part B.2) | Deferred/optional; no adapter (license/API review not complete) | Reference for terminal-output compaction; optional adapter |
| **Rust (optional engine)** | spec §10 stack table and §10.2 Rust decision (on `main`); D04/ADR-002 mentions uncommitted (**UNVERIFIED-ON-MAIN**) | **No** | Deferred — revisit trigger recorded (Part B / §8) | Accelerator for a measured hot path |
| **Rust (as an indexing target language)** | spec §6.8: "add TypeScript/JavaScript, Rust and other languages through parser adapters" | **N/A** | Not a SabiRoute implementation language — a language the code parser would understand | SCIE-09 codebase intelligence (phase 72) |
| **Go** | D13 on `main` ("Go/Rust only on a measured trigger"); D04/ADR-002 are uncommitted (**UNVERIFIED-ON-MAIN**); `CLAUDE.md` §10 forbids the Go rewrite. **Not in the SCIE spec.** | **No** | Never by preference; trigger-only (edge rate-limit/ingest service, telemetry pipeline) | A future bounded service if trigger E/F fires |
| **Tree-sitter** | spec §6.8 "Suggested technologies"; §10 stack table "Parsing — Tree-sitter for code multi-language parsing" | **No** (phase 72 planned, Wave D) | Planned dependency for SCIE-09; requires license review before it lands | Multi-language syntax parsing for codebase intelligence |
| **Python `ast`** (stdlib) | spec §6.8 "Python AST for Python-specific semantic details" | **No** yet (phase 72) | Planned first parser (zero new dependency) | Python symbol/index extraction |
| **SQLite / PostgreSQL** | spec §6.8 "SQLite or PostgreSQL for symbol metadata"; existing PostgreSQL stack | PostgreSQL **yes** (existing); SQLite **no** | Existing Postgres; SQLite optional for small/local deployments | Symbol metadata storage |
| **LLMLingua-2** (Python + PyTorch model) | spec §6.10, §9 SCIE-11, §8.2 plugin 4, §10 stack ("Optional semantic backend"), §16 "Defer"; Phase 74 (Wave E) | **No** | Deferred; optional backend, disabled by default, explicitly "not in first release" (`OPERATION_PRAXIS`) | Optional semantic compression |
| **TOON** | spec §7 candidate tools — "Optional serialization adapter" | **No** | Deferred (optional, only if a tokenizer/model benefits are measured) | Compact serialization of repetitive tabular data |
| **WASM** | D04 §3.4 only ("a WASM policy evaluator" as a hypothetical Rust component) — **UNVERIFIED-ON-MAIN** (D04 uncommitted); not in the SCIE spec | **No** | Not planned; rejected as "not justified" | — |
| **Bash / POSIX sh** | `scripts/owner-reminder.sh`, `artifacts/.../*.sh` | **Yes** | Ops/dev scripts only | Owner reminders / drills |
| **YAML** | config (`config/*.yaml`), route/plugin packs, `docker-compose.yml`, `.github` workflows | **Yes** | Existing config/data format (not a programming language) | Configuration and policy-as-code |
| **Helm / Terraform (HCL) / GitHub Actions** | `SabiRoute_Product_Strategy_AND_Build_Spec_2026-12-18.md` cloud region item (Helm values, Terraform resources `sabiroute_provider`, `sabiroute_route`, `sabiroute_key`) — **UNVERIFIED-ON-MAIN** (strategy spec uncommitted); GitHub Actions present in `.github/workflows` | **No** | Future / cloud-only; not SCIE, not in the first release | Cloud deployment and IaC |
| **Prometheus / Alertmanager / Grafana** | strategy spec Tier P0 observability (Prometheus rules, Grafana board) — **UNVERIFIED-ON-MAIN** (strategy spec uncommitted); existing monitoring docs | Partly (existing monitoring stack; no new Grafana board in this release) | Tools, not languages; optional | Observability |
| **MCP (JSON-RPC)** | spec §6.6, SCIE-07 (phase 70) | Phase 70 not merged on `main` at `75abf3a` (`context_intelligence/mcp/` absent; PR #298 open at the time of writing) — VERIFIED BY INSPECTION | In progress (Wave C); protocol, implemented in Python | MCP tool index/projection |
| **Playwright** | `scripts/phase15_*.mjs` (Node); Phase 15 a11y checks | **Yes** (dev-only) | Tooling only | Browser verification |

**Counts on `main` at `75abf3a` (VERIFIED BY INSPECTION; `git ls-tree -r --name-only 75abf3a`):** extensions present include `py` (732), `md` (410), `png` (659), `svg` (134), `jpg` (128), `yaml` (58), `yml` (5), `json` (54), `html` (6), `mjs` (5), `js` (3), `css` (3), `sh` (2), plus data formats — **no `.ts`/`.tsx`, `.rs`, `.go`, `Cargo.toml`, `go.mod`, `package.json` or `tsconfig`**. (The local operator checkout on `feat/pl16-closeout` has the same absence; the SCIE code exists only on `main`/other branches.)

## C2. What to do about each skipped item — recommendation

| Skipped item | Do we need it? | Can we ship without it? | Gap? | Recommendation |
|---|---|---|---|---|
| **TypeScript frontend** | Not for SCIE. The dashboard is plain JS and works (Phase 15 browser-verified in the separate evidence report, PR #300; not re-run for this PR) | **Yes** | Documentation gap: D13 (on `main`) and ADR-002 (uncommitted, **UNVERIFIED-ON-MAIN**) say "TypeScript only" while `web/` is plain JS (VERIFIED BY INSPECTION at `75abf3a`) | Either (a) record in ADR/D13 that the current console is plain JS and TS applies to new frontend surfaces, or (b) schedule a TS conversion when the console becomes a real product surface. Do not block SCIE on it. Cheapest honest fix: amend the ADR/D13 wording. |
| **TypeScript SDK (PL-8)** | Later, for external users | **Yes** | No gap for the core product; it is a client convenience (PL-8 details **UNVERIFIED-ON-MAIN**: PL-8 uncommitted) | Leave to the owner-parallel phase 63 (gated on Phase 26 wire-format freeze). No action now. |
| **Rust (RTK / optional engine)** | No | **Yes** | No gap: Python equivalent built (SCIE-06) and optional RTK adapter is gated on license/API review | Keep the revisit trigger (§8). Do not port; add the optional RTK adapter only after a license/API review. |
| **Go** | No | **Yes** | No gap; not even in the SCIE spec | No action; `CLAUDE.md` §10 and the ADR-002 triggers (uncommitted, **UNVERIFIED-ON-MAIN**) govern. |
| **Tree-sitter** | Only if SCIE-09 must index non-Python languages | **Yes** — start with Python `ast` (stdlib, zero dependency) | Potential gap at phase 72 if non-Python codebase support is required in the first iteration | At phase 72: ship the Python `ast` parser first; add tree-sitter as an optional adapter only when a user needs another language and license review passes. |
| **LLMLingua-2** | Optional advanced capability (Wave E) | **Yes** — `OPERATION_PRAXIS` explicitly lists it as not in the first release | No gap for first release; quality/latency risk if rushed | Keep it opt-in, off by default, phase 74; require a predeclared quality gate before it may ever be enabled (release gate 6). |
| **TOON** | Optional | **Yes** | No gap | Skip unless a measured tokenizer/model benefit shows up. |
| **WASM** | No | **Yes** | No gap | Skip; D04 (uncommitted, **UNVERIFIED-ON-MAIN**) already called it not justified. |
| **Helm / Terraform / GitHub Actions (cloud tier)** | Only for the cloud deployment item in the uncommitted product strategy spec (**UNVERIFIED-ON-MAIN**) | **Yes** for the local-first gateway and SCIE | No gap for OP PRAXIS; future gap when cloud region is built | Defer to the cloud phase; the strategy spec marks them as cloud-only. |
| **Python `ast` / SQLite for SCIE-09** | Python AST: yes at phase 72. SQLite: only for local index | **Yes** | No gap until phase 72 | Use the stdlib parser; store index metadata in the existing PostgreSQL (or SQLite only if a local single-file index is required). |
| **Playwright/Node `.mjs` scripts** | No (dev tooling) | **Yes** | Minor CI gap: `docs/admin-dashboard.md` says CI does not run `node --check` on dashboard.js (VERIFIED BY INSPECTION); five .mjs verification scripts have no `package.json` | Optional: add the syntax check to CI; not a product gap. |

**Summary (STATIC-ANALYSIS FINDING):** no skipped language is blocking the first release. The one real gap is **documentation drift** — D13 (on `main`) and the uncommitted ADR-002 say "TypeScript frontend only" while the shipped frontend is vanilla JavaScript, and the README/PHASE_MAP status tables lag the merges — which should be corrected in a docs PR rather than "filled" with new code. Everything else (Rust, Go, TS SDK, Tree-sitter, LLMLingua-2, TOON, WASM, Helm/Terraform) is deliberately deferred behind a stated trigger or phase, not dropped by accident.

---

## Status log

- **2026-12-18 06:30Z** — Topics 5–8 settled (agent, under the owner's "settle instantly" instruction).
  Wave A in progress on dev-build; approval entry appended to `docs/planning/APPROVALS.md`.
  This file and `WAVE_A_B_BUILD_PLAN.md` were in the working tree of the operator checkout
  (branch `feat/pl16-closeout`), not committed or pushed.
- **2026-12-19** — Topics 1–4 written out (Part A) and Parts B–C added by
  `orch-advisor@factory` on queue row `qitem-20261219162127-b25f031173b78dfc`, and an
  operator-checkout working copy added the runtime evidence pass. Verified against
  `origin/main` @ `75abf3a` (phase 69 merged; phases 64–68, 76, 77 merged; phases 70–75
  not yet). Findings: README phase table and PHASE_MAP lag the merges (README shows 64–75
  `Planned (proposed)`; PHASE_MAP shows 69 `Planned (proposed)`); D15 is on `main` at
  `docs/planning/D15-token-economics-and-compression-strategy.md` as an unadopted idea
  source (an earlier draft wrongly said absent); frontend is plain JS although D13 (on
  main) and the uncommitted ADR-002 say TypeScript.
- **2026-12-19 (same day, evidence pass)** — On a clean snapshot of `origin/main` @ `75abf3a` the full
  pytest suite returned **4813 passed / 2 failed / 18 skipped in 192 s** (both failures are
  `tests/test_harness_conformance_r2b.py` pin-drift: installed harness 2.1.350 vs pinned 2.1.347;
  17 of 18 skips are `SABIROUTE_TEST_PG_URL` / `SABIROUTE_TEST_REDIS_URL` not set, 1 is
  "awaiting authorised ledger instantiation"). SCIE test files: 01 (38), 02 (17), 03 (38), 04 (46),
  05 (33), 06 (44), 13 (14), 14 (14) = 244 test functions. Phase 15 dashboard was live-tested on
  this host: a real `sabiroute.main:app` process on 127.0.0.1:8765 with a freshly generated
  `SABIROUTE_ADMIN_KEY`, driven in headless Chrome (Playwright) — key prompt present, wrong key
  → 401 on every admin read with zero deployment rows, correct key → 200 on `/admin/health`,
  `/admin/metrics`, `/admin/latency`, `/admin/errors`, `/admin/usage` and all panels populated
  (19/19 checks). Evidence: `reports/PHASE_SWEEP_00-70_STATUS.md` and
  `reports/evidence/phase15-live-2026-12-19/` (not part of PR #299; PR #300 is open at the
  time of writing). **UNVERIFIED-ON-MAIN in this PR** — reported by a separate evidence
  pass and not re-run for PR #299.
- **2026-12-19 (review rounds r1–r4)** — review-r1 returned findings on successive heads
  (`1337158`, `e10a4f2`, `04dfaf8`, `0ab1251`, `895614a`); fixes confirmed against the tree
  include: (1) the benchmark never produces RTK comparison numbers, in either probe branch —
  `benchmark.py:82-101,192-195`; (2) `D04`, `ADR-002` and the PL-8/PL-2 specs are
  uncommitted and absent from `main`, so their citations are marked `UNVERIFIED-ON-MAIN`
  with a blanket caveat in Parts B/C and a sources table; (3) the `cargo`/Rust grep evidence
  was corrected to the reproducible result — `grep -rniE "cargo|rust|pyo3" src/` returns
  170 hits, 156 `trust` hits, 14 non-trust hits, all 14 listed in B.2; (4) the "Linked from:
  WAVE_A_B_BUILD_PLAN.md §1" claim was false and is corrected; (5) the Node script names
  are the five tracked `scripts/phase15_*` `.mjs` files; (6) behavioural and cost/benefit
  conclusions carry `CLAUDE.md` §2 labels.
- **2026-12-19 (reconciliation, parent `895614a`)** — Two parallel uncommitted drafts of
  this expanded file existed: PR #299 (`orch-advisor@factory`, with the review fixes) and
  the operator-checkout working copy (515 lines, with a separate runtime evidence pass).
  This commit lands the working copy's unique fuller Agendas 1–4 and Part B/C prose into
  the PR #299 canonical version, retaining every review fix and the source/label
  discipline. The separate runtime evidence pass is referenced in the Status log above
  and left in its own evidence PR (#300); it is not claimed as PR #299 evidence. Topics
  5–8 remain byte-identical to both drafts. Not merged; owner merges.
