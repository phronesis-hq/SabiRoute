# D4 — Production Technology Decision: Python vs TypeScript/Node vs Go vs Rust

**Date:** 2026-12-05 · **Author:** Chief Business Strategy Advisor · **Status:** Draft for owner review
**Predecessor:** D3 (competitive assessment) · **Evidence:** repository at HEAD `28348bd`; vendor documentation claims
tagged; no benchmarks were run by me in this session.

---

## 0. The answer in one page

**Finish Python. Ship on Python. Do not write Go, Rust or TypeScript backends for SabiRoute in 2026 or 2027.**
The only non-Python code you should write is the frontend (TypeScript, already implied by `web/`).

Your gateway is **I/O-bound, not CPU-bound**. Python's weakness is not throughput at your scale — it is tail
latency under load and per-connection memory, and neither becomes binding until you are several orders of
magnitude past the traffic a solo founder can serve. Meanwhile your *only* defensible asset is the decision layer,
which is Python-friendly ML and policy code that you cannot rewrite cheaply or safely.

The honest caveat: **a Python control plane running over LiteLLM is already a two-process hop**, and your
scalability ceiling is LiteLLM's, not yours. D3 identified LiteLLM proxy as your primary competitor. Rewriting
your side in Go while remaining an adapter over a Python engine is theatre. If you ever migrate, the event that
triggers it is *leaving LiteLLM*, not a language benchmark.

---

## 1. The workload, measured in facts rather than vibes

| Fact | Value | Source |
|---|---|---|
| Source scale | 50 Python files, ~11,700 lines | Repo inspection |
| Test suite | 663 passing, 9 env-gated skips | CLAUDE.md evidence record |
| Runtime shape | FastAPI + uvicorn on asyncio, streaming via SSE passthrough | `pyproject.toml` |
| Execution engine | LiteLLM (`[proxy,extra_proxy]`) — a **separate process/service hop** | `pyproject.toml` |
| State | Redis (rate limits, cooldown), PostgreSQL (keys, budgets) | `pyproject.toml` |
| Request profile | LLM proxy: 1–30s latency per request, token-bound, tiny CPU per request | Inherent to workload |

**What that means.** Gateway work is dominated by waiting: waiting on the provider, on Redis, on Postgres. Python's
GIL does not matter when 95%+ of wall-clock time is `await`. What *does* matter at high concurrency is (a) event-loop
responsiveness when a request does touch CPU — JSON parsing, Pydantic validation, token estimation — and (b) the
per-connection memory of the runtime. These are real, and they are the correct reasons Go wins gateway benchmarks.
They are also capacity problems that appear at **thousands of concurrent streams**, not dozens.

**The dominant cost in your stack is not any language.** It is the hop: SabiRoute → LiteLLM → provider. An extra
ms in your router is noise next to a 300ms provider TTFT. Optimising the wrong millisecond is the classic
infrastructure-founder trap.

---

## 2. Four-language comparison, against *your* requirements

Ratings are my judgement from documented behaviour and the code you have, not from benchmarks I ran.

| Requirement | Python | TS/Node | Go | Rust |
|---|---|---|---|---|
| Async I/O for long-lived streams | Good (`asyncio`, mature SSE) | Good (`undici`, SSE is well-trodden) | **Excellent** (goroutine per stream, cheap) | Excellent (tokio), hardest to write |
| Concurrent SSE connections per node | Hundreds → low thousands | Hundreds → low thousands | **Tens of thousands** | Tens of thousands |
| Streaming/SSE ecosystem fit | Good; LiteLLM is Python | Very good (AI SDK ecosystem is TS-first) | Good, manual | Manual |
| Provider SDK coverage | **Best** (every provider has Python) | Near-best (Vercel AI SDK) | Weak — mostly hand-rolled HTTP | Weak |
| Latency per in-flight request (overhead) | ~1–5 ms p50, tail spikes under GC/CPU | ~1–3 ms, predictable | **~0.1–1 ms (compiled, low alloc)** | **Lowest** |
| Memory per idle connection | Highest | Medium | **Low** | Low |
| Security surface | Wide dependency graph (LiteLLM is large) | Wide (npm) | **Narrow by construction** | Narrowest, but highest defect risk |
| Developer productivity for *you* | **Highest** (your existing skill) | High for frontend, medium for services | Medium | Low |
| Hiring (global, 2026) | Very available | Very available | Available | Scarce, expensive |
| ML / intelligent-routing integration | **Native** (numpy/sklearn/onnx) | Workable via child process/HTTP | Requires Python sidecar anyway | Requires separate training stack |
| Deployment for self-host users | Docker, familiar | Docker, familiar; also edge-native | **Single static binary — genuine self-host UX win** | Single binary |
| Contribution pool for an OSS gateway | Large | Large | Large (infra-native) | Small |
| Migration/rewrite cost from today | **Zero** | 30–50% of the service | 60–80% | 100%+ |

---

## 3. The two products, evaluated separately

### 3.1 SabiRoute Self-Host → **Python, permanently** (for this product)

The self-host buyer is a team that wants *to understand and modify* policy and routing. Reasons Python holds:

1. **The asset is auditable policy**, and your policy/routing code is readable Python with 663 tests. A rewrite
   sacrifices the only evidence-backed thing you have.
2. **Operators want to extend it.** Python is the lowest-friction language for an ML-literate operator — which is
   your stated buyer profile in D3 (teams needing self-hosted control).
3. **Competitive comparison is already Python-first** (LiteLLM, Portkey's OSS pieces, most OSS gateways). Being
   Python-native is *not* a disadvantage in this field; it is the field's lingua franca.
4. **The one real Go advantage (single static binary) is solvable without Go** — a slim Docker image plus a
   provided `docker compose` and one-command bootstrap. Fix the distribution experience, not the language.

### 3.2 SabiRoute Cloud → **Python control plane through Phase 20; revisit only after traffic exists**

Cloud is where performance actually binds. But Cloud inherits the same LiteLLM hop, so language work on your
side buys limited headroom before the engine becomes the limit. The rational Cloud plan is:

1. **Scale vertically and horizontally first.** More uvicorn workers, then more pods behind a load balancer.
   Python + asyncio scales well in this shape until CPU-heavy middleware appears.
2. **Move CPU off the hot path.** Anything expensive (token estimation, cost calculation, scoring features,
   telemetry writes) becomes a Redis queue + background worker. This is an architecture fix, not a language fix,
   and it is where you should spend the next performance budget.
3. **Only then consider a second language for a *specific service*, not the whole plane.** Candidates, in order of
   likely emergence: an **edge ingest/limit service** (Go — deterministic rate-limit and auth check before the
   Python hop), a **clickhouse-style telemetry pipeline** (Go), and a **latency hot path** if measured.

### 3.3 Where TypeScript belongs

Frontend only: `web/` and `web/dashboard/`. If the dashboard becomes a real product surface (Phase 15), a typed
React or SvelteKit app is correct and cheap. **Do not** write backend services in TS "because the AI SDK is TS-first"
— that pulls your server into npm's supply-chain risk and splits your backend hiring profile for no measured gain.

### 3.4 Where Rust belongs

Nowhere for SabiRoute in this period. It is defensible only for a component you would ship to every self-host user
and cannot afford to get wrong (e.g. a WASM policy evaluator). Not justified. Explicitly say "not now" so the
question stops recurring.

---

## 4. Your seven questions, answered directly

| # | Question | Answer |
|---|---|---|
| 1 | Complete the current Python implementation? | **Yes.** It is the product. Finish Phases 05, 07, 10 live evidence and 13's gates. |
| 2 | Release first production version in Python? | **Yes.** A Python v1 with excellent onboarding and proven fallback beats a Go v1 that does neither. |
| 3 | When to introduce another language? | Only when a **measured** signal fires (see §5), and then for **one bounded service**, not a rewrite. Realistically not before Phase 20. |
| 4 | Migrate, incremental rewrite, or polyglot? | **Polyglot, narrowly, and late.** Keep Python as the plane. If signals fire, extract one service behind a stable internal contract. Never a big-bang rewrite. |
| 5 | Measurable signals that justify migration? | See §5 — six numbers, all instrumentable in your existing telemetry. |
| 6 | Cost of premature migration? | See §6 — approximately 3–6 months of your only scarce resource: founder focus, plus loss of test parity and community contribution velocity. |
| 7 | Safest long-term architecture? | See §7 — a plane/engine split you already have, with an explicit internal service contract so any component can be replaced behind it. |

---

## 5. Trigger numbers (instrument these now, in existing telemetry)

Adopt exactly one of the below as a migration trigger. All are framed for *leveraging an existing signal*, not
building a new system.

| Signal | Where it comes from | Trigger |
|---|---|---|
| **A. p99 gateway overhead** | Route-decision timing minus provider TTFT, per request | > 50 ms sustained for 7 days at production traffic |
| **B. Event-loop lag** | asyncio loop lag monitor (`loop.time()` drift sample) | p99 > 100 ms sustained, under < 50% CPU |
| **C. Concurrency ceiling** | Max concurrent open streams before p99 degradation | Node saturates < 2,000 streams while CPU < 70% |
| **D. Memory per connection** | RSS / open connections at steady state | > 256 KB per idle stream, compounding across pods |
| **E. Cost-per-million-tokens of self-run overhead** | Infra spend ÷ requests (excluding provider cost) | Controlling this becomes your top-3 cloud cost line |
| **F. LiteLLM becomes the bottleneck** | Engine process latency/CPU | Engine constrained while your plane is idle — **this is the real migration event; it is a LiteLLM decision, not a language decision** |

**Ranking matters:** F > E > B > A > C > D. F means "your abstraction boundary moved", E means "unit economics
break", and B/A mean "your hot path needs a compiled core". A, C and D are capacity problems that a bigger pod
solves at your scale — and capacity problems must never be fixed with a rewrite.

---

## 6. What a premature migration would cost you

| Cost | Estimate | Why |
|---|---|---|
| Time | 3–6 months for a competent one-person rewrite to parity | 50 files, 663 tests, and the subtle parts (health, budgets, fallback) are the hard ones |
| Evidence loss | All live-verified evidence invalidated; every phase re-proven | Your CLAUDE.md evidence standard forbids upgrading without new runtime proof |
| ML continuity | Phase 13's Python feature pipeline would need a bridge or a port | You lose the scheduled-scorer path |
| Community | Contributors see a rewrite and assume instability | OSS adoption dies when the tree churns |
| Competitive | 3–6 months of no onboarding improvements while LiteLLM/Portkey ship | D3 §6 falsifier 3 gets closer to reality every month you spend on language |
| Opportunity cost | The single largest one | Every month is a month you are not talking to a buyer |

**The rule to hold:** *you may not start a language migration in the same quarter you are not yet winning retention
on a shipped product.* Rewrites are what founders do instead of selling.

---

## 7. The safest long-term architecture

```
Client
  │
  ▼
[ Plane — Python, FastAPI, asyncio ]
  Auth/Policy → Classification → Capability Filter → Health Filter
  → Routing Engine → Fallback → (Telemetry enqueue)
  │
  │  ← stable internal contract: POST /execute (engine-agnostic payload)
  ▼
[ Engine — LiteLLM today; replaceable component ]
  │
  ▼  Provider
```

**Two decisions make this safe, and neither requires a language change:**

1. **Formalise the plane↔engine boundary as a contract you own.** Today it is a live coupling to LiteLLM's shapes.
   Define the request/response/stream envelope yourself, and adapt. When the engine changes — LiteLLM becomes a
   bottleneck or a commercial threat (D3) — you swap the engine behind *your* contract, in whatever language is
   right then. This is the highest-leverage technical decision currently available to you.
2. **Keep CPU work off the hot path now.** Token estimation, cost computation, telemetry writes, scoring features
   → queued workers. This is what buys you the Python headroom that makes the language question moot for years.

If you do these two things, Python remains correct through Phase 20 and beyond, and any future polyglot addition
is a **service extraction**, not a rewrite. If you do neither, Go at launch would not save you: your bottleneck
would still be the engine hop and the hot-path CPU work, just in a language that is harder for your community to
extend.

---

## 8. Open decisions that need your call before D2

1. **Adopt §7.1 (own the engine contract) as a Phase 05/07 prerequisite?** My recommendation: yes — it is small
   now and enormous later.
2. **Accept "Python through Phase 20" as a written architectural decision (ADR)?** My recommendation: yes, and
   record the six triggers so the decision can be falsified rather than re-litigated.
3. **Frontend: commit to TypeScript for `web/` when Phase 15 opens?** My recommendation: yes, and only there.

---

## 9. What this deliverable does not prove

No benchmark was executed. The ratings in §2 are from documented runtime behaviour and the repository's structure,
not from a load test. The honest next step if you want proof is a **cheap, local load test** of the current gateway
(1, 100, 1,000 concurrent SSE streams, mock provider) — that would convert §5's signals A–D from inference into
measurement within a day, and it is worth doing before you write any line of Go.

**Next deliverable: D1 — SabiRoute business assessment.**
