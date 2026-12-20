# Operation PRAXIS (OP PRAXIS)

**What it is:** the full SCIE build and its first version release.
**Authority:** [SCIE_ARCHITECTURE_AND_BUILD_SPECIFICATION.md](SCIE_ARCHITECTURE_AND_BUILD_SPECIFICATION.md).
**Starts:** owner-authorised on 2026-12-16 for the full build of phases 64–77; the earlier "only after remediation waves 0–9 are declared COMPLETED" gate is superseded (Waves A–B are COMPLETED as of 2026-12-19).

## Waves and gates

| Wave | Phases | Work packages | Gate to leave the wave |
|---|---|---|---|
| **A — Observe** | 64–66 | SCIE-01 contracts, SCIE-02 accounting + TE-1 cache columns, SCIE-03 cache intelligence + TE-2 alignment | Requests are classified and counted; provider cache usage is recorded; **no request payload changes**; baseline workload suite exists |
| **B — Safe deterministic optimization** | 67, 68, 76, 77 | SCIE-04 compression engine, SCIE-05 CCR, SCIE-13 savings ledger, SCIE-14 per-route R6.4 | Every lossy transform has a recovery object; savings are attributed per bucket; safe mode is the default |
| **C — Agent and MCP integrations** | 69, 70 | SCIE-06 Developer Output Optimizer, SCIE-07 MCP Context Optimizer | Exit codes and stderr preserved; tool contracts unchanged; benchmarked against RTK and MCP alternatives |
| **D — Retrieval intelligence** | 71–73 | SCIE-08 query-aware retrieval, SCIE-09 codebase intelligence, SCIE-10 conversation management | Every extracted span carries provenance; index freshness visible; originals retrievable |
| **E — Advanced and Cloud** | 74, 75 | SCIE-11 semantic backend, SCIE-12 self-host control-plane hooks | Disabled by default; quality gate passes before output is accepted; tenant isolation proven; self-host scope only |


## Wave status

| Wave | Phases | Status | Evidence |
|---|---|---|---|
| A — Observe | 64–66 | **COMPLETED** (2026-12-18) | #284 `7d9793c`, #285 `077a186`, #287 `119572c` |
| B — Safe deterministic optimization | 67, 68, 76, 77 | **COMPLETED** (2026-12-19) | #289 `429b422`, #290/#293 `9dd0046`, #291/#294 `bae09b1`, #292/#295 `cf1e720`; gate report PASSED on clean archive of `cf1e720` |
| C — Agent and MCP integrations | 69, 70 | **COMPLETED** (2026-12-20) | #297 `75abf3a`, #298 `dab5fc8`; gate report PASSED on clean archive of `7b7e60f` |
| D — Retrieval intelligence | 71–73 | **COMPLETED** (2026-12-20) | #303 `d020898`, #304 `d02b37e`, #305 `f3ed202`; gate report PASSED on clean archive of `f3ed202` |
| E — Advanced and Cloud | 74, 75 | **COMPLETED** (2026-12-20) | #309 `4e596f2`, #310 `3d928ed`; gate report PASSED on clean archive of `3d928ed` |

Wave B gate evidence (clean archive of `cf1e720`, `SCIE-WaveB-gate-report-main-cf1e720-orchlead-2026-12-19.md`):
every lossy transform has a recovery object; savings are attributed per bucket
(routing, cache, compression — never summed); safe mode is the default
(`enabled=False`, `mode=OBSERVE`; SAFE allows only lossless optimizers).

Wave C gate evidence (clean archive of `7b7e60f`, `SCIE-WaveC-gate-report-main-7b7e60f-orchlead-2026-12-20.md`):
exit codes and stderr preserved; tool contracts unchanged; RTK and MCP-alternative
benchmarks present and honestly labelled (`rtk_not_available`,
`mcp-compressor-approximation`); portable agent skill packs present; every lossy
output has a recovery object; savings reported per bucket; safe mode default
(`enabled=False`, `mode=OBSERVE`); `training_authorized` false.

Wave D gate evidence (clean archive of `f3ed202`, `SCIE-WaveD-gate-report-main-f3ed202-orchlead-2026-12-20.md`):
every extracted span carries provenance; index freshness visible; originals
retrievable via recovery objects; relevance evaluation vs full-context baselines
present; licenses reviewed (stdlib only, zero new runtime dependencies); every
lossy operation has a recovery object; savings per bucket visible; safe mode
default (`enabled=False`, `mode=OBSERVE`); `training_authorized` false.

Wave E gate evidence (clean archive of `3d928ed`, `SCIE-WaveE-gate-report-main-3d928ed-orchlead-2026-12-20.md`):
semantic backend protocol with optional lazy LLMLingua-2 adapter off by default;
protected classes never sent to a backend; quality gate and budgets enforced;
recovery refs mandatory; net savings with unknown=None and never summed;
self-host control-plane hooks only, no tenant/quota/org semantics.

## Non-negotiable rules

1. **No lossy transformation without a valid recovery object.** If the recovery
   store is unavailable, only proven-lossless transforms may run.
2. **`NULL` means unknown, never zero.** Applies to cache counts, prices and
   savings buckets alike.
3. **Never infer a cache hit.** Only provider-reported numbers count.
4. **Never rewrite a message at or before the last `cache_control` breakpoint.**
5. **Global compression default stays off.** Enablement is per route, owner-approved.
6. **Never enable compression on a tool-bearing route** until D8 (tool pairing) is resolved.
7. **A high compression ratio is not a release gate.** Cost per successful task is.
8. **`fail_open` means safe pass-through of the original request.** It never
   bypasses auth, security policy, tenant authorization, rate limits or provider controls.

## What "done" means for the first release

- SCIE-01..SCIE-14 built and merged to `main`.
- Waves A–E each passed their gate above.
- The savings ledger reports three separate buckets and never sums them into one figure.
- Every §12.4 release gate passes.
- The spec in this folder matches the code — no claim in it is unverified.

## What is NOT in the first release

- Rust hot paths (§10.2) — Python first, profile, then decide.
- LLMLingua-2 enabled by default — it stays opt-in and off.
- Aggressive semantic compression globally.
- Any D15 item beyond TE-1..TE-4.
