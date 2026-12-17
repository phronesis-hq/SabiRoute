# Phase 14 benchmark — non-degenerate measured run, 2026-12-17

Remediation Wave 7, QA-03. The audit found the Phase 14 benchmark degenerate.
`sabiroute-groq` was both the first healthy deployment and the top scorer, so
`priority` and `measured` could not differ, and `cost` could not rank at all
because no deployment declared a price.

## What changed

Nothing in the routing code. The two conditions the audit named are now met by
data and by a test.

- Every one of the 14 configured deployments declares both
  `input_cost_per_million_tokens` and `output_cost_per_million_tokens`, so
  `_rank_by_cost` can order the whole candidate set instead of falling back to
  configured order.
- The measured workload now carries more than one healthy alias, so the four
  strategies are no longer forced onto the same single deployment.

## Declared price table

| Alias | Input $/M | Output $/M | Sum $/M |
|---|---|---|---|
| sabiroute-nvidia | 0 | 0 | 0 |
| sabiroute-pollinations | 0 | 0 | 0 |
| sabiroute-huggingface | 0.23 | 0.40 | 0.63 |
| sabiroute-deepinfra | 0.30 | 0.40 | 0.70 |
| sabiroute-openai | 0.15 | 0.60 | 0.75 |
| sabiroute-together | 0.15 | 0.60 | 0.75 |
| sabiroute-groq | 0.33 | 0.71 | 1.04 |
| sabiroute-cerebras | 0.35 | 0.75 | 1.10 |
| sabiroute-minimax | 0.30 | 1.20 | 1.50 |
| sabiroute-cloudflare | 0.293 | 2.253 | 2.55 |
| sabiroute-gemini | 0.75 | 3.75 | 4.50 |
| sabiroute-openrouter | 0.825 | 4.125 | 4.95 |
| sabiroute-kimi | 2.00 | 10.00 | 12.00 |
| sabiroute-cohere | 2.50 | 10.00 | 12.50 |

## Measured run

```
PYTHONPATH=src ./.venv/bin/python scripts/benchmark.py \
    --measured /tmp/wave7-probe.json --requests 200 --json
```

The workload replays the 14 real observations from the Phase 02 probe. Routing
decisions are simulated and no provider was called during the run.

| Strategy | First selection | Success | Fallback | p50 | p95 |
|---|---|---|---|---|---|
| priority | sabiroute-groq | 1.000 | 0.000 | 791 ms | 791 ms |
| measured | sabiroute-cloudflare | 1.000 | 0.000 | 514 ms | 514 ms |
| latency | sabiroute-cloudflare | 1.000 | 0.000 | 514 ms | 514 ms |
| cost | sabiroute-nvidia | 1.000 | 0.000 | 684 ms | 684 ms |

`priority` and `measured` now select different deployments, and `cost` selects
a third. The comparison is no longer a single-alias tautology.

## The test

`tests/test_qa03_benchmark_non_degenerate.py` pins both conditions. It asserts
that every configured deployment declares both prices, and it runs `priority`
and `cost` over a three-alias probe and asserts they select different
deployments (`sabiroute-groq` and `sabiroute-nvidia`).

## Limits

Each alias carries one observation, so the replayed request stream is not 200
independent measurements. The run shows which deployment each strategy prefers
given today's real observations. It is not a throughput or cost-per-request
measurement, and the report says so in its own provenance block.
