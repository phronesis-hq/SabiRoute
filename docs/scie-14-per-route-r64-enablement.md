# SCIE-14 — Per-route R6.4 enablement (phase 77)

**Status:** implemented on `feat/scie-14-r64-routes` (stacked on SCIE-13).
**Work package:** SCIE-14, TE-4 per-route R6.4 enablement, approved 2026-12-17.
**Spec:** `SCIE/SCIE_ARCHITECTURE_AND_BUILD_SPECIFICATION.md` §SCIE-14;
`SCIE/plans/WAVE_A_B_BUILD_PLAN.md` phase 77.

R6.4 (whole-message compression) was already built and dark. This phase adds the
**per-route enable path** over the existing `optimization.policy.routes` schema
(no schema change), records the measured delta in the SCIE-13 savings ledger,
confirms the preview endpoint reports honestly, and documents the risk.

## The rule set

- **Global default stays off.** `optimization.policy.enabled` defaults to
  `false`. Nothing compresses until an owner adds a per-route override.
- **Enablement is per route and owner-approved.** A route is a routing-policy
  name. The override is applied by `resolve_optimization_policy`, the same
  resolver the request path and the preview endpoint both call.
- **Tool-bearing routes are refused until D8.** A request that carries tool
  definitions (`tools` parameter) or tool-call history (an assistant message
  with `tool_calls`, a `tool`/`function` message, `tool_call_id`,
  `function_call`) is bypassed with the named reason
  **`tool_bearing_route`** and sent untouched. Detection is structural: a field
  counts when its key is present, not when its value is truthy — `tools: []`,
  `tools: {}`, `tool_calls: []`, `function_call: {}` and an empty `tool_call_id`
  are all refused exactly as populated values are (a false positive only leaves
  the request untouched). The preview schema types `tools` as any JSON value,
  the same range the request path accepts through extras. Tool pairing is not resolved
  until D8; this is a refusal, not a failure — nothing degrades.
- **The transform is resolved per attempt route.** An attempt runs under the
  routing policy `choose_deployment` was called with (`policy_name=policy.name`,
  candidates resolved once for it); the effective optimization policy is
  resolved from that route name and the transform is cached per route, so a
  logical request transforms once per route it reaches (I3). A fallback attempt
  that ever lands on another route (reported in `RouteDecision.metadata["policy"]`)
  sends that route's own transform and its own memory-injected copy — a route
  whose effective policy is disabled receives byte-identical input and records
  no delta — and the `transform` record follows the attempt that served.
- **Fail closed on unmeasurable requests.** Where `estimate_input_tokens`
  cannot measure the request (multimodal, non-text, custom shapes) compression
  is skipped and the original is sent. The pipeline already did this; it is
  kept.
- **Preview is the decision surface.** `POST /admin/transform/preview` runs the
  same pipeline as the request path, so for the same input and route the
  `messages_preview` it shows are the messages the provider receives.

## Enabling a route

```yaml
optimization:
  policy:
    enabled: false
    strategy: whole_message_removal
    max_ratio: 0.50
    latency_budget_ms: 150
  routes:
    long-context-summarise:
      enabled: true
      max_ratio: 0.40
```

- `routes` is a mapping of routing-policy name → `{enabled, strategy, max_ratio}`.
  Keys outside that set are rejected at startup (`extra="forbid"`), and an
  invalid policy is a startup failure, not a runtime degrade.
- A route not listed in `routes` keeps the global policy.
- Rollback is removing (or setting `enabled: false` on) the route override.

## Inspecting before and after enabling

| Surface | What it answers |
|---|---|
| `GET /admin/transform/policy` | Global `policy`, configured `routes` overrides, and the `effective` policy each configured route receives. |
| `POST /admin/transform/preview` `{messages, route, tools?}` | Under the policy that route resolves: `bypassed`, `bypass_reason`, `fallback_reason`, message counts, `tokens` before/after/saved (null when unmeasurable, never zero), `messages_preview` — byte-for-byte what the provider would get. Optional `enabled`/`max_ratio` override the preview only; nothing is written to `state.optimization`. `tools` is any JSON value, as the request extras are; presence, not truthiness, decides. |
| `GET /admin/usage/savings` (`compression_savings`) | What the enabled route actually saved, priced at the served deployment's input rate (SCIE-13 ledger, read-only). |

`bypass_reason` values a customer will see: `policy_disabled` (no policy for
this route), `tool_bearing_route` (refused until D8), `not_bypassed` (the
pipeline ran; `messages.changed` says whether anything was removed).

## How the delta is recorded (SCIE-13)

When, and only when, the transform actually changed the message list, the
usage row's last `routing_decisions` entry carries a `transform` object:

```json
{
  "engine": "scie-04",
  "tokens_saved": 1234,
  "policy_version": 1,
  "strategy": "whole_message_removal",
  "original_count": 5,
  "effective_count": 2
}
```

- `tokens_saved` is measured by `measure_transform_tokens` on the content view
  (`cache_control` breakpoint metadata stripped) — the same helper the preview
  reports `tokens.saved` from, so the preview figure and the ledger figure
  cannot disagree.
- The entry rides the existing routing-decision entry (never a new one), so
  feature/outcome parity in `validate_usage_event_finalization` is unchanged.
  Scalars only; no message text.
- Untouched outcomes (disabled, refused, nothing removable) add no entry. The
  ledger reads the absence of a record as `0` / `no_transform`; a refused or
  no-op request therefore never taints a key's `compression_savings` bucket
  with an unknown delta.
- `tokens_saved: null` is written only if the transform changed the messages
  and the estimator still declined; the ledger reports that as null (unknown
  delta), never as zero.

## Risk register

| Risk | Why it matters | Mitigation in this build |
|---|---|---|
| A constraint buried in a removed older message is deleted with it. | Whole-message removal is lossy by design. | Protected set: system messages, the last user message, the last assistant message, and every message up to and including the last `cache_control` breakpoint. The ceiling is a ratio (`max_ratio`), and the request must reach it or the original is sent — no partial compression. |
| Tool call / tool result pairing breaks. | A dangling tool call or orphaned result is a provider-side 400 or wrong behaviour. | Tool-bearing requests are refused outright with `tool_bearing_route` until D8 (tool pairing) is resolved. `compress` also treats tool spans as atomic, but the refusal is the boundary that depends on. |
| Compression rewrites a cached prefix. | Turns the next cache read into a cache write, making compression more expensive. | TE-2 prefix immutability guard: compression may remove only messages after the last `cache_control` breakpoint; a violation fails to the original. |
| Unmeasurable requests get guessed. | Wrong savings and a promise the estimator cannot keep. | Estimator fail-closed is kept: multimodal/custom shapes skip compression; preview and ledger report null rather than infer. |
| Silent enablement / misconfiguration. | A mistyped policy hiding behind a working service. | Global default off; invalid config is a startup failure; preview reports the resolved policy (`policy.route`, `enabled`, `max_ratio`) with the exact messages; `GET /admin/transform/policy` lists overrides and effective policies. |
| Latency / byte regressions. | A slow or expanding transform must never reach the provider. | I2 byte budget, I9 fail-to-original, latency ceiling (`latency_budget_ms`); the transform runs once per route per logical request (I3). |
| Tool-bearing traffic accidentally compressed after an estimator change. | Today the estimator happens to fail closed on `tool_calls` (non-scalar message values); that is an accident, not a guarantee. | The refusal does not rely on the estimator: `request_is_tool_bearing` checks the `tools` parameter and message history directly, before freezing or counting, and by key presence rather than truthiness. |
| A fallback attempt runs under another route's policy. | Per-route enablement would not govern the serving route and a disabled route would receive compressed bytes. | The transform is resolved and cached per attempt route (`transform_for_route`); an attempt on a route with a different or disabled policy sends that route's own output (byte-identical when disabled) and the recorded delta follows the served attempt (`test_finding_1_*`). |

## What changed in the code

- `request_transform/bypass.py` — `BypassReason.TOOL_BEARING_ROUTE`.
- `request_transform/pipeline.py` — `request_is_tool_bearing` (structural presence: key present, value irrelevant), `count_message_tokens`,
  `measure_transform_tokens`, `transform_usage_record`; `run(..., tools=None)` refuses
  tool-bearing requests after the bypass check (so a disabled policy still reports
  `policy_disabled`).
- `request_transform/preview.py` — accepts `tools` and `route`, uses the shared
  measurement, reports the resolved policy, documents `tool_bearing_route`.
- `api/completions.py` — passes `tools` from the request extras, computes the
  transform per attempt route (cached per route, so once for the normal single-route
  case), rebuilds the memory injection per base list, attaches the served attempt's
  record to the last routing decision.
- `api/admin.py` — preview accepts `route`/`tools` (`tools` is `Any`, matching the request extras) and resolves the route policy
  through `resolve_optimization_policy`; `/transform/policy` adds `effective`.
- `tests/test_scie_14_r64_routes.py` — the four acceptance criteria, including a
  property test enumerating inputs across size, tool scenario and cache
  breakpoints; `tests/test_r6_request_transform.py` E3 now asserts the named
  refusal for the tool-exchange corpus (the pinned bytes sent to the provider are
  unchanged); review-r1 regression tests (`test_finding_1_*`, `test_finding_2_*`):
enabled-route-to-disabled-fallback byte identity, per-route transform for an
enabled fallback, and falsy-but-present tool metadata end to end and in preview.

## Evidence

Run from the worktree:

```bash
uv run --offline pytest tests/test_scie_14_r64_routes.py tests/test_r6_request_transform.py tests/test_scie_13_savings_ledger.py -q
uv run --offline pytest -q --ignore=tests/test_harness_conformance_r2b.py
uv run --offline ruff check src tests
uv run --offline mypy src
```
