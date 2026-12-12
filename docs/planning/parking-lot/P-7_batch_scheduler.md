# P-7: Unified batch scheduler

- **Status:** Accepted (2026-12-11, owner) — see `docs/planning/APPROVALS.md`
- **Date:** 2026-12-11
- **Phase:** 55 (parking lot P-7; catalog score 42)
- **Depends on:** phase 44 (FS-013 durable offline queue), phase 10 (budgets)
- **Why:** async workloads (bulk evaluation, offline distillation exports, large fan-outs) need a scheduler. Today there is no async workload, which is why this is parked. Build it only when one appears.
- **Non-goals:** no second queue; no scheduler that bypasses budgets or health; no unbounded concurrency.

## 1. Reuse, not a second queue

- The scheduler is a layer over the FS-013 SQLite queue, not a new store.
- Jobs are rows with `state`, `attempts`, `last_error_class`, `expires_at`.

## 2. Scheduling

- Bounded concurrency per tenant and globally.
- Retry only retryable failures, with the existing failure classification.
- Cancel and pause are first-class.

## 3. Acceptance

- Submit, poll, cancel, pause.
- Bounded concurrency; a test proves the cap.
- Budgets and health are enforced per job.
- No second queue store.

## 4. Owner decisions

- [ ] D-P7-A: build only when an async workload exists.
- [ ] D-P7-B: reuse the FS-013 queue, no second store.
- [ ] D-P7-C: bounded concurrency and budget enforcement.

## 5. Build slices

1. Job model over the FS-013 queue.
2. Scheduler with bounded concurrency.
3. Submit/poll/cancel/pause API.
