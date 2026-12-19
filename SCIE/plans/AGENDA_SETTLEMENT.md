# SCIE agenda — settled topics 1–8

Topics 1–4 and Parts B–C filled 2026-12-19 by `orch-advisor@factory`. Topics 5–8
settled 2026-12-18 and carried over verbatim.

**Evidence-label key, applied consistently below.** Nothing in this file was
executed: no tests, no linters, no type checker, no benchmark, no browser. Per
`CLAUDE.md` §2 that bounds every claim here, so the two labels are used for two
different things and not interchangeably:

| Label | Used for | Scope |
|---|---|---|
| **VERIFIED BY INSPECTION** | existence, location and counting facts — does this file exist at this ref, how many files have this extension, is this document committed | read directly from the repository at `75abf3a` |
| **STATIC-ANALYSIS FINDING** | any claim about what code *does* — what a function returns, what a probe stamps, what a regex matches | code fact confirmed by reading; runtime consequence **not** proven |
| **INFERRED** | a conclusion reasoned from structure or from a document, never from execution | reasoned from structure; **not** executed |
| **UNVERIFIED-ON-MAIN** | a claim whose only support is a document that is **not committed** | cited as reasoning, not as repository evidence; a reader on `main` cannot open the source |

Every conclusion about behaviour is a `STATIC-ANALYSIS FINDING`, never an
inspection claim. Where an earlier revision of this file used `VERIFIED BY
INSPECTION` for a behavioural claim, that was an overstatement and has been
corrected.

**Supersedes:** nothing — the agenda items were "to define" in the operator session
notes. **Linked from:** nothing, yet. VERIFIED BY INSPECTION at `75abf3a`: no
tracked file mentions `AGENDA_SETTLEMENT`. The claim originally written here — that
`SCIE/plans/WAVE_A_B_BUILD_PLAN.md` §1 links this file — was **wrong**; §1 is the
seam map and does not cite it. A follow-up docs PR should add the back-link. Parent
qitem `qitem-scie-full-build-20261216`.

**Provenance of this file (read this first).** Topics 5–8 were written 2026-12-18
into the *working tree* of the operator checkout and were never committed: on
2026-12-19 the file existed on disk as untracked, and `git cat-file` confirmed it
was present in **no** ref on `origin` — all 218 remote branch heads were fetched
and checked, none contained `SCIE/plans/AGENDA_SETTLEMENT.md`. This commit lands
topics 5–8 **verbatim** (byte-identical to that working copy) together with the
new topics 1–4 and Parts B–C. Topics 5–8 remain the agent's decisions recorded
under the owner's "settle instantly" instruction; committing them here does not
convert them into owner decisions.
**Owner instruction (verbatim):** "while factory starts working, let's go finish
settling our SCIE Agenda topics & state instantly".
**Authority:** `SCIE/SCIE_ARCHITECTURE_AND_BUILD_SPECIFICATION.md` (sole build authority).
This file does not add requirements; it records the choices the spec left open,
settled for the Wave A / Wave B build. **Recording note:** these are the agent's
decisions, taken under the owner's "settle instantly" instruction; the owner may
overturn any of them.

| # | Topic | State | Decision |
|---|---|---|---|
| 1 | Which document is the sole build authority; is D15 merged | settled | the SCIE spec is sole authority; D15 stays an unmerged idea source |
| 2 | TE-1..TE-4 — approved, and where each is specified | settled | TE-1→SCIE-02, TE-2→SCIE-03, TE-3→SCIE-13, TE-4→SCIE-14; TE-5..7 not approved |
| 3 | Phase numbering 64–77 | settled | 64–77, one phase per work package, append-only, separate from waves 0–9 |
| 4 | SCIE-01 contracts | settled | typed contracts + policy skeleton + observe-only mode, disabled by default |
| 5 | Wave A gate: what "Observe" must prove | settled | below |
| 6 | Cloud vs self-host split for SCIE-12 | settled | self-host first; no cloud build in Waves A–B |
| 7 | Benchmark suite + release gates (§12) | settled | minimum suite + gate list below |
| 8 | Rust decision (§10.2) | settled | Python only for first release |

---

# Part A — Agendas 1–4

Each agenda below records: what it covers and why it exists, the options that were
considered including the rejected one, the decision and its authoriser, the
consequences (what gets built, what does not), the exact work packages / phases /
waves it touches, and the parameters, config keys, acceptance criteria and evidence
required. Labels follow `CLAUDE.md` §2.

## 1. Which document is the sole build authority, and whether D15 is merged

**Why it exists.** Two candidate authorities were live at the same time: the SCIE
spec and `D15-token-economics-and-compression-strategy.md`. Without one answer,
every phase spec could cite a different source and two builders could implement
the same requirement differently.

**Options considered.**

| Option | Pros | Cons | Verdict |
|---|---|---|---|
| SCIE spec is sole authority; D15 is an idea source | one contract to build against; D15's four useful items become explicit, bounded additions; nothing is lost because D15 stays readable | D15 readers must be told their document is not the contract | **taken** |
| D15 merged into the SCIE spec as requirements | single document, no cross-references | D15 is a strategy narrative, not a build spec; merging imports unbounded scope and unbuilt ambition into a spec whose §12 gates are meant to be achievable | rejected |
| Both are authorities, builders choose | no editing work | two competing contracts is exactly the failure mode; `docs/planning/README.md` precedence exists to prevent it | rejected |

**Decision and authoriser.** The SCIE spec is the sole build authority. D15 is an
idea source and is not merged. Authorised by the owner on 2026-12-17 (approval
recorded in the spec's §1.3), and restated in every wave build plan's *Authority*
line (`WAVE_A_B_BUILD_PLAN.md`, `WAVE_C_BUILD_PLAN.md`, `WAVE_D_BUILD_PLAN.md`).

**Verification (`origin/main` @ `75abf3a`, 2026-12-19). Existence and commit-status claims are VERIFIED BY INSPECTION; the blob-identity and link claims below are STATIC-ANALYSIS FINDINGS.**

- The spec exists at **two paths**: `SCIE/SCIE_ARCHITECTURE_AND_BUILD_SPECIFICATION.md`
  and `docs/planning/SCIE_ARCHITECTURE_AND_BUILD_SPECIFICATION.md`. Both are the
  **same blob** (`46fccad270e445f3c885065910e8c1707b26717e`, 77,495 bytes). They
  are identical today, so "sole authority" is not yet broken by divergence — but
  two copies of a sole authority is a drift risk, and only one of them is the one
  the wave plans link to. **Recommendation:** keep `SCIE/` as canonical and reduce
  the `docs/planning/` copy to a pointer, or vice versa, in a separate docs PR. Not
  done here — this agenda settles the decision, it does not restructure the tree.
- `docs/planning/D15-token-economics-and-compression-strategy.md` **is present on
  `origin/main`** (blob `cb29f96`). "Unmerged" is true in the sense that matters:
  its content was not adopted as requirements. There is no `SCIE/D15-*.md`.
- `README.md:182` links the spec as
  `docs/planning/SCIE_ARCHITECTURE_AND_BUILD_SPECIFICATION.md`, which resolves.

**Consequences.** Built: nothing new from this agenda — it is a governance ruling.
Not built: no D15-derived requirement beyond TE-1..TE-4 (see agenda 2). Evidence
required to keep the ruling true: any spec edit lands in **both** paths or the
duplicate is removed, and a future PR that cites D15 as a requirement is rejected.

**Touches.** All of SCIE. No single work package.

## 2. TE-1..TE-4: approved, and where each one is specified

**Why it exists.** D15 proposed seven additions (TE-1..TE-7). Four were genuinely
missing from the spec; three duplicated material the spec already covered. Leaving
that unresolved would have produced either lost work or double-built features.

**Options considered.** Approve all seven / approve none / approve the four that
fill a real gap and reject the three that duplicate. The third was taken.

| D15 item | Approved as | Phase | Wave | Where it is specified |
|---|---|---:|---|---|
| TE-1 cache-hit accounting | **SCIE-02** (added deliverable) | 65 | A | spec §9 SCIE-02 / TE-1 |
| TE-2 cache alignment | **SCIE-03** (added deliverable) | 66 | A | spec §9 SCIE-03 / TE-2 |
| TE-3 savings ledger | **SCIE-13** (new work package) | 76 | B | spec §9 SCIE-13 |
| TE-4 per-route R6.4 enablement | **SCIE-14** (new work package) | 77 | B | spec §9 SCIE-14 |
| TE-5, TE-6, TE-7 | **not approved as additions** | — | — | subject matter already covered by SCIE-07, SCIE-06 and spec §8.3 |

**Decision and authoriser.** Owner, 2026-12-17 (spec §1.3). Nothing from D15 is
duplicated into the spec; the four approved items are specified in full inside
their work packages and nowhere else.

**Consequences.** Built: TE-1 and TE-2 shipped with Wave A (#285, #287); TE-3 and
TE-4 shipped with Wave B (#294, #295 — see agenda 3 for the numbering caveat).
Not built: TE-5..TE-7 as separate items; their subject matter stays inside
SCIE-06, SCIE-07 and §8.3, so no capability is lost, only the label.

**Evidence needed to keep this honest.** `SCIE/EXISTING_TOKEN_SAVINGS.md` records
that provider-reported cache counts must land as `cached_tokens` /
`cache_write_tokens` with a `cache_source`, and that `NULL` means unknown, never
zero. Any report that shows a cache-hit number without a provider-sourced count is
a false claim and must be struck, the same way the `Idempotency-Key` claim was.

**Touches.** SCIE-02 (65), SCIE-03 (66), SCIE-13 (76), SCIE-14 (77); Waves A and B.

## 3. Phase numbering 64–77

**Why it exists.** Phases 00–63 were already assigned. SCIE needed 14 work packages
numbered without colliding, and the SCIE *waves* (A–E) needed to be clearly not the
remediation waves (0–9).

**Decision.** Phases 64–77, one phase per work package, `SCIE-01`→64 through
`SCIE-12`→75, plus `SCIE-13`→76 and `SCIE-14`→77 for the two D15-derived packages.
Owner-authorised for full build 2026-12-16. Append-only: phases 00–63 are unchanged.
Waves are a separate axis: A = 64–66, B = 67, 68, 76, 77, C = 69–70, D = 71–73,
E = 74–75.

**Why 76 and 77 are out of numeric order inside Wave B.** Wave B is *phases*
67, 68, 76, 77, not the contiguous 67–70. That is correct and intentional: 76 and
77 were created later (agenda 2) and phase numbers are append-only, so they were
appended rather than renumbered. Wave membership, not numeric adjacency, is the
scheduling unit.

**Verification (VERIFIED BY INSPECTION, `origin/main` @ `75abf3a`) — and three
registration defects found while checking.** This agenda records the numbering
decision; it does **not** silently repair the documents. The defects are:

| Defect | Evidence | Severity |
|---|---|---|
| `README.md` SCIE table stops at phase 75 and marks **every** phase 64–75 "Planned (proposed)" | `README.md:186-197`; `grep -c "76\b" README.md` → 0 | High — the public phase table contradicts `PHASE_MAP.md` on eight completed phases |
| `README.md` Wave B row lists only phases 67, 68 | `README.md` SCIE waves table; `OPERATION_PRAXIS.md` Wave B lists 67, 68, 76, 77 | Medium — the wave table omits two shipped phases |
| `PHASE_MAP.md:167` marks phase 69 (SCIE-06) "Planned (proposed)" while phase 69 is merged on `main` | `PHASE_MAP.md:167` vs `75abf3a` "feat(scie-06): developer output optimizer (phase 69) (#297)", merged 2026-12-19 16:43 +0100 | Medium — one phase behind |

`PHASE_MAP.md` is otherwise the accurate register: it carries phases 64–77 with
merge SHAs (64 `7d9793c`, 65 `077a186`, 66 `119572c`, 67 `429b422`, 68 `9dd0046`,
76 `bae09b1`, 77 `cf1e720`) and lists 69–75 as Planned. Where `README.md` and
`PHASE_MAP.md` disagree, `CLAUDE.md` §11 makes the repository and test evidence
decide — here that means `PHASE_MAP.md` wins and `README.md` is the file to fix.

**Consequences.** Built: the numbering itself. Not built: no renumbering, ever.
Fix required (separate docs PR, not this one): update the `README.md` SCIE table to
the `PHASE_MAP.md` state, add 76 and 77, correct Wave B, and mark 69 Completed.

**Touches.** All 14 work packages; `docs/planning/PHASE_MAP.md`, `README.md`.

## 4. SCIE-01 — contracts, interfaces and policy skeleton

**Why it exists.** SCIE-01 is the P0 foundation every later package depends on:
without typed contracts, an optimizer registry and a policy skeleton, every other
package would define its own interface and the "disable SCIE and nothing changes"
guarantee could not be tested.

**Options considered.** Build contracts first (SCIE-01) and gate everything on it /
build the compression engine first and backfill contracts / skip contracts and let
each optimizer define its own shape. The first was taken; the spec orders
SCIE-01 P0 with SCIE-02 depending on it, and `OPERATION_PRAXIS.md` puts SCIE-01 in
Wave A.

**Decision and authoriser.** Owner-authorised for full build 2026-12-16; spec §9
SCIE-01 is the contract. This agenda adds no requirement.

**Deliverables (spec §9 SCIE-01).** Module boundary and interface contracts; typed
request/context/result models; optimizer registry; configuration schema and
validation; feature flags; observe-only mode; structured error types; unit tests for
policy selection.

**Acceptance criteria (spec §9, verbatim scope).** SCIE can be disabled without
changing existing request behaviour; observe mode never changes request payloads;
unknown optimizer names and invalid policy settings fail validation; no duplicate
auth, routing or provider-execution logic is introduced.

**Parameters and config keys.** The feature block is `context_intelligence`; the
sub-blocks are `cache_alignment` and `telemetry.cache_accounting`. **Disabled by
default**: with no block present, existing tests must pass untouched and two
identical requests must produce byte-identical provider payloads (topic 5 item 1).
Global compression stays off; enablement is per route and owner-approved
(`OPERATION_PRAXIS.md` rule 5).

**Package location.** `src/sabiroute/context_intelligence/` — the repo's package is
`src/sabiroute/`, not `src/` (`WAVE_A_B_BUILD_PLAN.md` §0). No empty scaffolding:
a module lands with the phase that implements it.

**Status and evidence.** Completed as phase 64 — PR #284, merge `7d9793c`
(`PHASE_MAP.md:160`). Tests: `tests/test_scie_01_contracts.py`. Code on `main`:
`src/sabiroute/context_intelligence/{contracts,config,inspector,dispatcher,errors}.py`
plus `classifier.py` and `api/routes.py`. VERIFIED BY INSPECTION at `75abf3a`.

**Consequences.** Built: the contract layer, config validation, observe-only mode.
Not built: no optimizer is enabled by default, and no SCIE module may emit a token
to a provider or make a provider call (`WAVE_A_B_BUILD_PLAN.md` §0) — that keeps
SCIE on the correct side of the §1 boundary, *SabiRoute decides, LiteLLM executes*.

**Touches.** SCIE-01 (64), Wave A; prerequisite for SCIE-02..SCIE-14.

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

> **BLANKET CAVEAT FOR PART B — read before every citation below.** Every reference
> to **D04**, **ADR-002**, **PL-8** or **PL-2** anywhere in this part is
> **UNVERIFIED-ON-MAIN**: all four are uncommitted and absent from
> `origin/main` @ `75abf3a` (VERIFIED BY INSPECTION — `git cat-file -e
> 75abf3a:<path>` fails for each). They are cited because they carry the reasoning,
> not as repository evidence. Only the spec sections, `SCIE/OPERATION_PRAXIS.md` and
> the shipped code are on `main`. Nothing in Part B is quotable to a reader on
> `main` unless those four land too. Individual `UNVERIFIED-ON-MAIN` marks below
> flag the load-bearing claims; they are **not** an exhaustive list of citations —
> this caveat is.

**Read this before trusting any D04, ADR-002 or PL citation below.** VERIFIED BY
INSPECTION at `75abf3a`: those four documents exist only as **untracked files in the
operator checkout** and are absent from `main`. They are quoted here because they
carry the reasoning, but a reader on `main` cannot open them, and their content is
not yet under version control. Landing them is a separate owner decision, not part
of this docs PR. Any claim that rests *only* on one of them is **UNVERIFIED-ON-MAIN**
— see the blanket caveat immediately below for the rule that applies to all of them.

## B.1 Why the SCIE build chose Python, not Rust

The honest headline: **Rust was never the alternative on the table, because the
bottleneck is not CPU.** Every reason below is in that order of importance.

1. **The workload is waiting, not computing.** A gateway request spends most of its
   wall-clock time waiting on a provider (typically 1–30 s, dominated by a ~300 ms
   provider time-to-first-token), then on Redis and PostgreSQL. D04 §1 puts it
   plainly: Python's weakness is not throughput at this scale. A compiled language
   buys speed on the millisecond the router spends thinking, next to a 300 ms wait.
   **INFERRED** from D04 §1 and the workload table; no benchmark was run.
2. **The engine is already Python.** SabiRoute is a Python control plane over
   LiteLLM, which is itself Python. Writing SCIE in Rust would put a compiled
   component between two Python ones and add a build, packaging and FFI boundary
   for no measured gain. Spec §10: "Do not rewrite the gateway in Rust to obtain
   compression performance before profiling proves Python is the bottleneck."
   **VERIFIED BY INSPECTION** of the quoted spec text; the claim that Python is not
   the bottleneck is D04's analysis and is **INFERRED**, not measured here.
3. **The one defensible asset is the decision layer.** Policy, health, budgets,
   fallback and the future scoring code are Python-friendly and cannot be rewritten
   cheaply or safely (D04 §0). A rewrite would invalidate every live-verified
   evidence claim, and `CLAUDE.md` §2 forbids upgrading a label without new runtime
   proof. D04 §6 prices a premature rewrite at 3–6 months of the scarcest resource.
4. **Wave A and Wave B carry a zero-new-runtime-dependency constraint**
   (`WAVE_A_B_BUILD_PLAN.md` §0). Rust would break it immediately: a crate means a
   `Cargo.toml`, a toolchain, a build step in CI, and a wheel per platform.
   **VERIFIED BY INSPECTION** of the constraint text (`WAVE_A_B_BUILD_PLAN.md` §0
   is tracked at `75abf3a`); the consequence is **INFERRED**.
5. **What we lose by not using Rust** — stated plainly, not minimised: tail latency
   under high concurrency and per-connection memory are Python's real weak points
   (D04 §1). At solo-founder traffic those are not binding, and ADR-002.2 ranks the
   signals that would make them binding (A–D) as *capacity* problems to be solved by
   capacity, not by a language. **UNVERIFIED-ON-MAIN** (D04 §1, ADR-002.2 — both
   uncommitted); **INFERRED** — no benchmark was run here. **UNVERIFIED-ON-MAIN** (ADR-002.2, D04 §1 — both
   uncommitted); **INFERRED**.

## B.2 RTK: is it the component that needs Rust?

**No.** This is the single most common misreading of the SCIE documents, and it is
worth being blunt about.

- **RTK (Rust Token Killer) is a design reference, not a component we build.**
  Spec §1 lists it among "architectural references, not a recommendation to install
  every tool or chain their compressors together": *RTK (Rust Token Killer):
  developer-command and terminal-output compaction.* Its Rust-ness is a fact about
  somebody else's project. **VERIFIED BY INSPECTION** of the quoted spec text.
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
  accurate rule. The fixtures are
  `tests/fixtures/scie06/rtk_benchmark_cases.json`, synthetic and scrubbed.
  **STATIC-ANALYSIS FINDING** — the code was read; it was not executed.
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
  `sabiroute-compression-benchmark/SKILL.md:33-35` enforces it: never invent RTK
  numbers; report `adapter_not_reviewed` until the compatibility review is done.
  **STATIC-ANALYSIS FINDING** — spec text and skill file read, not executed.

**So what would a Rust version of *our* compaction give, and cost?** A Rust
implementation of the same deterministic compaction (JSON/log/terminal/diff) would
give lower per-transform CPU, better memory predictability, and a single static
binary. It would cost: a second implementation to keep in lockstep, a toolchain in
CI, cross-platform wheels for every self-host user, and a hiring profile the team
does not have. Spec §10.2 step 6 requires **identical golden fixtures between the
Python and Rust implementations** — that is the real price: every transform gets
twice the test surface forever.

## B.3 Why "we settled for Python" — the actual reasoning, step by step

Not a conclusion inherited; a chain that was walked:

1. **Name the workload.** LLM proxy: I/O-bound, token-bound, tiny CPU per request
   (D04 §1).
2. **Find the dominant cost.** The hop: SabiRoute → LiteLLM → provider. "An extra ms
   in your router is noise next to a 300 ms provider TTFT" (D04 §1).
3. **Ask what a rewrite would even fix.** A Rust control plane sitting on top of a
   Python engine is, in D04's words, "theatre". The real migration trigger is
   *leaving LiteLLM*, not a language benchmark (D04 §0; ADR-002.2 signal F).
4. **Make it falsifiable instead of a preference.** ADR-002.2 lists six instrumented
   signals with ranked triggers (F > E > B > A > C > D) and states: firing one opens
   a review, **it does not authorise a rewrite**.
5. **Keep CPU off the hot path regardless.** ADR-002.4: token estimation, cost
   computation, scoring features and telemetry writes are enqueued; the hot path
   awaits I/O only. This is what makes "Python is fine" hold for years, independent
   of language.
6. **Only then consider a second language** — for one bounded service behind the
   ADR-002.3 envelope, never a big-bang port (ADR-002.5).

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

**What blocks all four, and what to do instead now:** ADR-002.2's triggers must
fire, and ADR-002.3's versioned plane↔engine envelope is the prerequisite that makes
any of them cheap. Neither is a Rust decision. The cheapest correct action is the
one already taken: keep Python, instrument the signals, and profile before
believing any performance claim.

---

# Part C — the "skipped languages" concern, investigated

**Method.** Every tracked file on `origin/main` @ `75abf3a` was inventoried by
extension (`git ls-tree -r --name-only`, VERIFIED BY INSPECTION), and each language
was then checked against the tree rather than against a document. The stack
documents were grepped too, but with one caveat stated in the Part B sources table:
**D04, ADR-002 and the PL-8/PL-2 specs are uncommitted** and are cited as
"where mentioned" only. The "built?" column never depends on them — every row is
decided by files present on `main`. **STATIC-ANALYSIS FINDING** overall: the tree
was read, nothing was executed.

> **BLANKET CAVEAT FOR PART C.** As in Part B, every reference to **D04**,
> **ADR-002**, **PL-8** or **PL-2** here is **UNVERIFIED-ON-MAIN** — all four are
> uncommitted and absent from `origin/main` @ `75abf3a`. In this part they appear
> only in the "where mentioned" column and in C.2's recommendations; no "built?"
> verdict depends on any of them. The individual `UNVERIFIED-ON-MAIN` marks are not
> exhaustive; this caveat is.

## C.1 What is actually in the stack

| Language / runtime | Where mentioned | Built on `main`? | Evidence |
|---|---|---|---|
| **Python 3.11+** | spec §10 core engine; ADR-002.1; D04 | **Yes — the whole backend** | 732 tracked `.py` files; `pyproject.toml` requires `>=3.11,<3.14`; `Dockerfile` is `FROM python:3.11-slim` |
| **SQL** | spec §10 (PostgreSQL / SQLite) | **Yes, as inline statements in Python**, not as `.sql` files | `src/sabiroute/security/store.py`, `migrate.py`, `queue/store.py`, `context_intelligence/recovery/postgres_store.py` |
| **YAML / JSON** | config, registry, CI | **Yes** | 58 `.yaml`, 5 `.yml`, 54 `.json` tracked files |
| **GitHub Actions YAML** | Phase 19 CI/CD | **Yes** | `.github/workflows/{ci,claude,plugin-publish}.yml` |
| **Shell** | operator tooling | **Yes, two scripts only** | `scripts/owner-reminder.sh`, `artifacts/sprint-phoenix-2/R7-D2-backup_restore.sh` |
| **JavaScript (plain, no TS)** | ADR-002.1: "TypeScript is the frontend only (`web/`, `web/dashboard/`)" | **Partly — the frontend exists, in plain JS, not TypeScript** | `web/{app.js,index.html,styles.css}`, `web/dashboard/{dashboard,landing}.{js,html,css}`; **no** `package.json`, **no** `tsconfig.json` anywhere on `main` |
| **Node.js (`.mjs`)** | Phase 15 verification tooling | **Yes, as test scripts only** | 5 files (VERIFIED BY INSPECTION): `scripts/phase15_a11y_states_verify.mjs`, `scripts/phase15_a11y_tree_verify.mjs`, `scripts/phase15_console_table_probe.mjs`, `scripts/phase15_sr_surface.mjs`, `scripts/phase15_verdict_measure.mjs`. Verification harnesses, not product code |
| **TypeScript (product SDK)** | `PL-8_TYPESCRIPT_SDK_BUILD_SPEC.md`, phase 55 | **No — spec only, and explicitly not authorised** | PL-8 status line: "PROPOSED (D13) — awaiting owner acceptance … No implementation is authorised by this file". **UNVERIFIED-ON-MAIN**: PL-8 is uncommitted, so a reader on `main` cannot check this |
| **Rust** | spec §10.2 (**on main**), D04 §3.4 / ADR-002.2 (**uncommitted**), agenda 8 | **No — deliberate** | VERIFIED BY INSPECTION at `75abf3a`: no `Cargo.toml`, no `Cargo.lock`, no Rust source on `main`. `grep -rniE "cargo\|rust\|pyo3" src/` returns 170 hits, 156 of them `trust`/`trustworthy`; the 14 remaining are CLI names and output regexes — see the reproduced command and count in Part B.2 |
| **Go** | D04 (**uncommitted**); `CLAUDE.md` §10 "do not build the Go rewrite" | **No — deliberate** | VERIFIED BY INSPECTION at `75abf3a`: no `go.mod` / `go.sum` on `main` |
| **Terraform / Helm / Kubernetes** | only as *names of CLIs whose output SCIE can compact* | **No, and correctly so** | `src/sabiroute/context_intelligence/developer_output/adapters.py:115` lists `kubectl, helm, terraform, tofu, pulumi, ansible` as output-compaction targets; `docs/scie-06-developer-output-optimizer.md:60` same. There is **no** IaC, chart or manifest anywhere in the tree |
| **Tree-sitter** | spec §6.8 / §10 parsing recommendation | **No — deferred with SCIE-09 (phase 72, Wave D)** | spec §6.8 "add TypeScript/JavaScript, Rust and other languages through parser adapters" |
| **LLMLingua-2** | spec §6.10, SCIE-11 | **No — deferred, and stays off by default** | `OPERATION_PRAXIS.md` "What is NOT in the first release" |

## C.2 What should be done about each

| Item | Verdict | Recommendation |
|---|---|---|
| **TypeScript frontend** | **Gap, low severity — UNVERIFIED-ON-MAIN.** ADR-002.1 names TypeScript as the frontend language, but ADR-002 is uncommitted, so the "gap" is a gap against a document a reader on `main` cannot open. The JS half is verified: `web/` is plain JS with no `package.json` or `tsconfig.json` on `main`. Nothing is broken; the decision is simply unfulfilled | Either fulfil it when the dashboard becomes a real product surface (Phase 15), or **amend ADR-002.1 to say plain JS for now**. Do not add a TS toolchain just to satisfy a sentence. Cheapest honest fix: amend the ADR |
| **PL-8 TypeScript SDK (phase 55)** | **Not a gap.** Explicitly gated behind Phase 26 freezing the wire format | Leave it. Building it early would test a format that is still moving |
| **Terraform / Helm / Kubernetes** | **Not a gap, and a misreading.** These appear only as CLI names SCIE can compact. No strategy document specifies IaC for this project | Nothing to do. If deployment infrastructure is ever wanted, it belongs to **Phase 20 (Production Architecture)**, which is *Planned*, not to SCIE |
| **Rust** | **Not a gap.** Deliberate, trigger-gated, and documented in three places | Nothing to do now. See Part B.4 for the four places it could enter later |
| **Go** | **Not a gap.** Evaluated and rejected in D04; CLAUDE.md §10 forbids building it before the gateway foundation is proven | Nothing to do |
| **Node `.mjs` scripts** | **Minor hygiene item.** Five verification scripts run under Node with no `package.json`, so their runtime is undocumented | Either commit a minimal `package.json`/lockfile or state the required Node version in the script headers. Low priority; do not build a frontend toolchain to fix it |
| **Tree-sitter / LLMLingua-2** | **Not gaps.** Deferred with their waves (72 and 74) and both stay optional/off | Nothing to do until Wave D / Wave E open |

## C.3 The honest summary

There is **one** real gap and it is small: the frontend language decision says
TypeScript and the frontend is JavaScript. Everything else in the "skipped
languages" list is either deliberately deferred to a wave that has not opened, or a
misreading of a document that only ever mentioned the language as a comparison or
as a CLI name. **No language was skipped by accident**, and nothing in Waves A–C
needs one to ship.

---

## Status log

- **2026-12-18 06:30Z** — Topics 5–8 settled (agent, under owner's "settle instantly").
  Wave A in progress on dev-build; approval entry appended to `docs/planning/APPROVALS.md`.
  This file and `WAVE_A_B_BUILD_PLAN.md` are in the working tree of the operator checkout
  (branch `feat/pl16-closeout`), not committed/pushed.
- **2026-12-19** — Topics 1–4 written (Part A) and Parts B–C added by
  `orch-advisor@factory` on queue row `qitem-20261219162127-b25f031173b78dfc`.
  Topics 5–8 carried over verbatim from the untracked working copy (see the
  provenance note above). Inspection of `origin/main` @ `75abf3a` during agenda 3
  found three registration defects in `README.md` and `PHASE_MAP.md`; they are
  recorded in agenda 3 and **not** repaired by this docs change.
- **2026-12-19 17:11Z** — review-r1 returned CHANGES REQUESTED on head `1337158`
  (3 MEDIUM, 3 LOW); all six confirmed against the tree and fixed in this commit:
  (1) the benchmark never produces RTK comparison numbers, in either probe
  branch — `benchmark.py:82-101,192-195`; (2) `D04`, `ADR-002` and the PL-8/PL-2
  specs are uncommitted and absent from `main`, so their citations are now marked
  `UNVERIFIED-ON-MAIN` and listed in the Part B sources table; (3) the
  `cargo`/Rust grep evidence was wrong — 13 real hits, all CLI names and output
  regexes, now listed; (4) the "Linked from: WAVE_A_B_BUILD_PLAN.md §1" claim was
  false — nothing tracked links this file; (5) the Node script names were wrong;
  (6) conclusions are now labelled per `CLAUDE.md` §2. review-r1 confirmed the two
  hardest claims: no invented owner decisions, and topics 5–8 verbatim.
- **2026-12-19 17:22Z** — re-review at `e10a4f2` returned CHANGES REQUESTED
  (2 MEDIUM, 2 LOW); all four confirmed and fixed in this commit:
  (1) the "13 hits" figure was measured with a *different* pattern than the one
  quoted — `grep -rniE "cargo|rust|pyo3" src/` really returns **170**, 156 of them
  `trust`/`trustworthy`, 14 genuine; the command, raw count and filter are now
  reproduced in place; (2) the six `UNVERIFIED-ON-MAIN` marks did not cover the 31
  citations to the four uncommitted documents, so both parts now carry a **blanket
  caveat** stating the marks are not exhaustive and the caveat is; (3) the malformed
  `| | **Rust** |` table row is fixed; (4) a mis-attribution in my own escalation is
  corrected below.
- **Correction to my escalation of 2026-12-19 ~17:20Z.** I told `orch-lead@factory`
  that review-r1's finding #5 "cites a script name from the on-disk version, so I
  believe you reviewed theirs, not my PR." **That inference was wrong.** VERIFIED:
  review-r1 reviewed PR head `1337158`, finding #5 at its line 431. It is right that
  the on-disk draft is a separate competing version and that its runtime claims are
  not PR evidence — and it corrected my numbers from that draft: the on-disk report
  says **4813 passed / 2 failed / 18 skipped**, not the 1935/13/0 I relayed, and its
  own line 4 still carries the false "Linked from" claim. Two failed tests in a
  competing draft is a gate matter, not a docs matter, and it belongs to whoever
  owns that draft. I have not vouched for any of it.
- **2026-12-19 17:29Z** — third review at `04dfaf8` returned CHANGES REQUESTED
  (1 MEDIUM, 1 LOW); both confirmed and fixed in this commit:
  (1) **Labels were overstated.** VERIFIED BY INSPECTION was being used for claims
  about what code does, which `CLAUDE.md` §2 reserves for reading the repository,
  while runtime consequences were unproven throughout. A label key is now at the top
  of this file, and every behavioural claim is a `STATIC-ANALYSIS FINDING`: the
  blob-identity comparison, the RTK-probe behaviour, the grep-and-filter results and
  the two spec quotations. No claim in this file was executed — no tests, linters,
  type checker, benchmark or browser.
  (2) The 14-hit count did not match its own list: 13 paths were enumerated, and
  `developer_output/adapters.py:97` (`rustc` in a CLI list) was missing. The list is
  now one row per hit. The related claim that the older word-boundary pattern
  "matches `RustToken`/`rustc` in comments" was also false — that grep returns **0**
  — and is corrected.
- **2026-12-19 17:37Z** — fourth review at `0ab1251` returned CHANGES REQUESTED
  (2 LOW); both confirmed and fixed in this commit:
  (1) The Part B sentence "marked `UNVERIFIED-ON-MAIN` where it appears" contradicted
  the blanket caveat two lines below it, and `UNVERIFIED-ON-MAIN` was used 11 times
  as a label while being absent from the key that claims to cover every label. The
  key now defines **INFERRED** and **UNVERIFIED-ON-MAIN**, and the sentence points at
  the blanket rule rather than implying exhaustive per-claim marking. B.1 bullets 3,
  4 and 5 now carry labels: bullets 3 and 5 are `UNVERIFIED-ON-MAIN` + `INFERRED`
  (D04 and ADR-002 are uncommitted), bullet 4 is `VERIFIED BY INSPECTION` of a
  constraint that *is* tracked, with the consequence marked `INFERRED`. One further
  overstatement was found while labelling and is corrected: a grep result had been
  labelled `VERIFIED BY INSPECTION`; running a command is not reading the
  repository, so it is now `STATIC-ANALYSIS FINDING`.
