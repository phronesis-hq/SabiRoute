# D4a — Local Load-Test Harness Spec (grounding triggers A–D of ADR-002)

**Date:** 2026-12-05 · **Status:** Draft spec — implementation is a Dev slice, not a business deliverable
**Purpose:** Convert ADR-002's performance triggers from inference into measurement. **No live provider spend.**
Honours `SCOPE_v1.md` D-06 (synthetic tests by default). It proves *your plane's* overhead only; it cannot prove
provider latency and must never be presented as a provider benchmark.

---

## What it measures

| Metric | Definition | Feeds |
|---|---|---|
| Gateway overhead p50/p99 | `(full request duration) − (mock provider delay)` per request | Trigger A |
| Event-loop lag p99 | Drift between scheduled `asyncio.sleep(0.01)` and actual wake time, sampled every 10 ms | Trigger B |
| Peak concurrent streams sustained | Highest open SSE streams with overhead p99 within 2× baseline | Trigger C |
| Resident memory per idle stream | `(RSS at N streams − RSS at 0 streams) / N` | Trigger D |
| Error/failure count | Non-streamable failures, truncations, unlabeled errors | Failure-classification hygiene |

**Out of scope:** CPU profiling of LiteLLM internals, TLS overhead from real clients, multi-node scaling,
provider failover (that is Phase 05's live failure injection).

## Topology

```
Load generator (python, asyncio + httpx)
   │   N concurrent, each streamed end-to-end
   ▼
SabiRoute (uvicorn, 1 worker unless otherwise stated)  ← the plane under test
   │
   ▼
Mock engine / provider  ◄── fixed configurable delay (e.g. 300 ms TTFT, then 20 tokens × 10 ms)
```

The mock must run **outside** SabiRoute so its cost is not counted as plane overhead. The mock must be
**streaming**, not a buffered response, or the whole test measures the wrong thing.

## Concurrency ladder and run shape

| Rung | Concurrent streams | Ticks | Pass criteria |
|---|---|---|---|
| 1 | 1 (warm-up, discarded) | 1 | — |
| 2 | 1 (recorded) | 50 requests | Baseline for A |
| 3 | 10 | 200 requests | Overhead p99 ≤ 2× baseline |
| 4 | 100 | 200 requests | Overhead p99 ≤ 2× baseline |
| 5 | 500 | 200 requests | No unlabelled failures; lag recorded |
| 6 | 1,000 | 200 requests | Record only, no pass/fail — this is the measurement |
| 7 | Until failure | Step +500 | Record the first rung where p99 degrades > 3× |

Each rung: 30 s warm-up then 120 s measurement (adjust if too slow). Repeat each rung **three times** and report
median and spread. One run is not a measurement.

## Recording the result as evidence

Per `CLAUDE.md` §2, the run produces a file under `artifacts/` with:
- commit SHA, Python version, CPU/RAM of the host, uvicorn worker count;
- mock delay and tokens per response;
- a table of rung → p50, p99, peak RSS, error count, event-loop lag p99;
- a one-line conclusion, labelled **VERIFIED BY RUNTIME**.

Nothing goes into README or marketing claims from this file. Per ADR-002, it exists to answer *"do we have a
performance problem yet?"* — not to advertise a number.

## Implementation notes (for the Dev seat, not executed here)

- Generator: single Python file (`scripts/loadtest_stream.py`), `-I`, no repo imports — mock and generator both
  isolated from `src/`.
- The mock provider: `scripts/mock_provider.py` (Starlette/uvicorn, localhost, port configurable).
- Do **not** add a load-test dependency to `pyproject.toml` before checking `uv.lock` impact; `httpx` is already
  a dependency and is sufficient.
- Do not change routing behaviour to make numbers look better. If a change is needed, it is a separate slice with
  its own tests.

## Status update 2026-12-05 — implemented, with one correction to this spec

| Item | State |
|---|---|
| `scripts/mock_provider.py` | **Implemented.** Stdlib only, no repo imports. Verified at runtime: streaming returns 5 SSE frames ending `data: [DONE]`; buffered returns usage; TTFT honoured (74.7 ms against a 50 ms configured delay under cold start); `/health` reachable |
| `scripts/loadtest_stream.py` | **Implemented, not yet executed here** (needs `httpx` + a running SabiRoute instance). Compiles clean |
| Trigger **B** removed from this harness | **Correction to §"What it measures".** Event-loop lag is not observable from the client process. The client can only measure its own loop. B needs an in-process sampler inside SabiRoute (a small slice in `monitoring/`, with a test). Measuring B here would have produced a confidently wrong number |

`SABIROUTE_MOCK_TTFT_MS` must match the `--ttft-ms` given to the mock, or the overhead column is meaningless. That is
the single most likely way to produce a wrong result with this harness.

## Acceptance for the slice

1. Runs in **under 10 minutes** on a developer laptop for rungs 1–5 (rungs 6–7 optional/long).
2. Zero calls leave localhost.
3. Produces a committed evidence artefact with all four triggers A–D recorded.
4. Environment-gated skip when the mock provider is not running (consistent with the nine existing skips).
