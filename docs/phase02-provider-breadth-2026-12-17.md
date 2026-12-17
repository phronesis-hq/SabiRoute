# Phase 02 provider breadth — per-alias measurement, 2026-12-17

Remediation Wave 7, QA-01. The owner approved provider funding on 2026-12-17,
so the breadth question was re-measured against the live providers instead of
being carried as blocked.

## Method

`scripts/probe_provider_aliases.py` was run once against every alias declared
in `config/config.yaml`. Each alias received one real chat completion. The
probe records the outcome, the wall-clock latency, the HTTP status and a
truncated error class. No credential value is recorded here or in the probe
output.

## Result — 6 of 14 aliases live

| Alias | Outcome | Latency | Status | Reason |
|---|---|---|---|---|
| sabiroute-groq | live | 791 ms | 200 | — |
| sabiroute-cloudflare | live | 514 ms | 200 | — |
| sabiroute-openrouter | live | 8295 ms | 200 | — |
| sabiroute-nvidia | live | 684 ms | 200 | — |
| sabiroute-cohere | live | 803 ms | 200 | — |
| sabiroute-pollinations | live | 607 ms | 200 | — |
| sabiroute-openai | unreachable | 960 ms | 429 | account has no credits remaining |
| sabiroute-gemini | unreachable | 5441 ms | 503 | model unavailable, provider high demand |
| sabiroute-together | unreachable | 929 ms | 401 | invalid API key |
| sabiroute-deepinfra | unreachable | 1172 ms | 402 | account needs a positive balance |
| sabiroute-kimi | unreachable | 933 ms | 429 | account rate or credit limit reached |
| sabiroute-minimax | unreachable | 1332 ms | 402 | insufficient balance |
| sabiroute-huggingface | unreachable | 2020 ms | 402 | pre-paid credits required |
| sabiroute-cerebras | unreachable | 431 ms | 402 | payment required |

An alias that returned an error is recorded as unreachable with the reason it
gave. None of the eight is recorded as live.

## What this does and does not establish

It establishes that six aliases answer a real request today, and that the
other eight are blocked by account state rather than by SabiRoute code. It
does not establish sustained throughput, and it does not price the calls: the
probe records latency, not spend. Per-token prices are declared in
`config/config.yaml` and are exercised by the Phase 14 benchmark record.

The eight unreachable aliases need an account action (credits, a valid key, or
a balance) before they can be measured again. That is an owner-side step, not
a code change.
