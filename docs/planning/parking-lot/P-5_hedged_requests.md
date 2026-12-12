# P-5: Hedged / speculative requests

- **Status:** Accepted (2026-12-11, owner) — see `docs/planning/APPROVALS.md`
- **Date:** 2026-12-11
- **Phase:** 53 (parking lot P-5; catalog score 48)
- **Depends on:** phase 05 (fallback), phase 06 (health), phase 10 (budgets)
- **Why:** tail latency is dominated by the slowest deployment. Sending the same request to a second deployment after a delay and taking the first answer cuts the tail, at the cost of a second call.
- **Non-goals:** no hedging of non-idempotent requests; no unbounded double-spend; no hedging by default; no hedge that bypasses health or budget.

## 1. Trigger

- Per-route flag, off by default.
- Hedge only after a configurable delay (e.g. p95 of the primary's recent latency).
- Only for idempotent requests (no tool side effects, no streaming writes).

## 2. Execution

- Send the same canonical request to a second eligible deployment.
- First successful response wins; the loser is cancelled.
- Both branches are metered; the extra cost is capped per request and per window.

## 3. Acceptance

- Hedged request returns the first response; the loser is cancelled.
- Both branches appear in the request record and the budget.
- Off by default; a test proves no hedge without the flag.
- Non-idempotent requests are never hedged.

## 4. Owner decisions

- [ ] D-P5-A: off by default, per-route flag.
- [ ] D-P5-B: idempotent requests only.
- [ ] D-P5-C: a per-request and per-window cost cap.

## 5. Build slices

1. Trigger and eligibility.
2. Parallel send, first-wins, cancel.
3. Metering and cost cap.
