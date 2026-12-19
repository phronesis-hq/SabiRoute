---
name: sabiroute-compression-benchmark
description: Run repeatable SCIE compression benchmarks and record token, latency and correctness evidence per workload.
---

# Sabiroute compression benchmark

Use this skill when measuring SCIE compression. Token reduction alone is not a result:
a benchmark only counts when every correctness check passes.

## Gateway optimizers (SCIE-04, phases 67+)

- `scripts/scie_benchmark.py --manifest <manifest.json>` optimizes each
  fixture in the manifest (`content_type`, `input`, `optimizer`) and writes
  `{optimizer, content_type, changed, input_chars, output_chars,
  reduction_ratio, message}` per fixture.
- Run every comparison class from spec §12.3: baseline (no optimization),
  observe-only, lossless deterministic, reversible-lossy, semantic (only
  when enabled), and hybrid.
- Compare against the recorded output with the same Python version and the
  same manifest; report the manifest path and commit SHA with the numbers.

## Developer output (SCIE-06, phase 69)

- Fixtures: `tests/fixtures/scie06/rtk_benchmark_cases.json` (recorded,
  scrubbed; the one `ghp_…` value is a fake sentinel).
- Runner: `sabiroute.context_intelligence.developer_output.benchmark.run_benchmark`
  reports baseline/optimized tokens, wall-clock (median of repeats) and
  correctness checks per fixture.
- Recorded result: `docs/benchmarks/scie-06-rtk-comparison.json`.
  Regenerate it only from a clean archive of `origin/main` and update the test
  `test_recorded_rtk_benchmark_matches_fresh_run` with it.
- RTK: never invent RTK numbers. If `rtk` is not on PATH the report says
  `rtk.available: false`; when present the comparison stays
  `adapter_not_reviewed` until the RTK compatibility review is done.

## MCP context optimizer (SCIE-07, phase 70)

- Benchmark against MCP compression alternatives using the recorded scrubbed
  fixtures in the repo; record the numbers and the correctness checks (tool
  contracts unchanged) in `docs/benchmarks/`.

## Reporting

- State the shape of the workload set (models, workloads, content types),
  the token estimator used, and the wall-clock method.
- Report provider-reported cache usage separately from estimates; include
  compression inference and infrastructure overhead in net savings.
