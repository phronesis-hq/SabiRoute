# ADR-007: Queue/scheduler integration for team `up` ordering and seat pools

- **Status:** Accepted (SC-T8-04 slice, 2026-12-12) — decision slice; the build it authorizes is sequenced below, not started here
- **Date:** 2026-12-12
- **Depends on:** P-7 unified batch scheduler (phase 55, slices 1–3 merged #134/#141/#154), FS-008 team runner (`harness/team.py`), SC-T8-01 seat budgets/ledger attribution
- **Supersedes:** nothing; extends ADR-004 (seat messaging and queues — the *inter-seat message* queue, a different queue)

## Context and evidence

Two execution systems exist today and they do not talk to each other:

| System | What it schedules | State |
|---|---|---|
| Seat supervisor (`harness/supervisor.py`) | Seat processes on one machine (PTY per seat, restart policy §7, `scheduler` injection seam for restart timers) | Live; `team up` starts seats in file order |
| P-7 batch scheduler (`queue/`, phase 55) | Durable offline *request* jobs over the FS-013 store: submit/poll/pause/cancel/resume, bounded concurrency (`BatchScheduler`, cap is absolute), per-job budget/health predicates, HTTP API off unless `queue.enabled` | COMPLETE slices 1–3 |

The register item asks whether team `up` ordering and seat pools should
integrate with P-7, "scaling beyond one machine's tmux". Evidence that
bounds the answer:

- `team up` plans deterministically from `sabicrew.yaml` (file order, no
  `depends_on` today) and issues keys/budgets per seat at spawn. Ordering
  is currently *positional*, not declarative.
- P-7 jobs are *requests*, not *processes*: a job body replays through
  the gateway. A seat is a long-lived harness process with a PTY, a home
  directory, and a restart policy. Submitting seat launches as P-7 jobs
  would put process lifecycle (attach, logs, restart, isolation wrap)
  inside a store designed for durable request replay.
- Pools already respect budgets in the small: per-seat `budget_usd` is
  bound to the seat key at spawn (SC-T8-01 checks it gateway-side), and
  the team file carries a `team_budget_cap`. What a pool lacks is a
  *scheduling* decision when the cap or the host cannot admit every seat
  at once — today that is an operator loop, not a system decision.

## Options

### Option A — No integration; document the boundary

Keep seat lifecycle in the supervisor, request replay in P-7. Team `up`
stays positional; pools are "as many seats as the operator starts,
bounded by per-seat and team budgets at spawn".

- **For:** zero new coupling; each system keeps the store and lifecycle
  it was designed for (FS-013 durability vs PTY process supervision).
- **Against:** no declarative ordering (`depends_on`), no admission
  scheduling when a pool exceeds host/budget capacity — the exact
  scaling pressure this item names.

### Option B — Seat launches become P-7 jobs

`team up` submits one durable job per seat; the BatchScheduler pool
bounds concurrency; job predicates carry the budget cap.

- **For:** one scheduler, durable ordering, admission for free.
- **Against:** wrong shape. The FS-013 store is replay-oriented
  (no lifecycle verbs for processes; D-P7-B facades it, does not extend
  it). PTY attach/logs/restart/isolation would have to be rebuilt inside
  job execution or proxied back to the supervisor — i.e. Option B grows
  a second supervisor inside the queue, the precise failure ADR-005
  warned against for sandboxes ("a subtly wrong scheduler is worse than
  a stated absence").

### Option C — Supervisor keeps lifecycle; P-7 supplies admission + ordering semantics (adopted)

Two seams, no store sharing:

1. **Declarative ordering in the team file.** Add `depends_on` to seat
   entries (closed field set, validated like every other §9 rule).
   `team up` plans a topological order and refuses cycles/duplicates by
   name. Ordering becomes data, not file position.
2. **Admission through a predicate, not a job.** Before each seat spawn,
   the supervisor evaluates the *same* budget predicate shape P-7 uses
   (caller-supplied, refusal named, never a silent drop): team cap +
   per-seat budget + host seat cap. A refused admission leaves the seat
   unstarted with the reason recorded — the operator (or a future pool
   reconciler) retries later. This is T8-01's `check_budget` pattern
   lifted from requests to launches.
3. **P-7 remains the request-path scheduler.** When `queue.enabled`,
   offline/replay traffic still drains through `BatchScheduler` with its
   bounded concurrency. Seats and jobs share the *budget truth*
   (seat ledger, SC-T8-01/02) but not a store, a lifecycle, or a process.
   A seat pool's aggregate budget headroom can therefore *inform* P-7
   predicates later without either system owning the other.

- **For:** ordering and admission — the two things pools actually need —
  land where the lifecycle already lives; P-7's fifty+ merged slices and
  its store stay untouched; budgets remain single-sourced in the seat
  ledger.
- **Against:** two schedulers continue to exist (process scheduler in
  the supervisor, request scheduler in P-7). Accepted explicitly: they
  schedule different nouns.

## Decision

**Option C.** The supervisor owns seat lifecycle, ordering, and
admission. P-7 owns durable request replay. They meet only at shared
budget truth (the per-seat ledger) and a shared predicate *shape*.

### Sequenced build (not in this slice)

1. `depends_on` in the team file: schema/validator rules + topological
   plan in `harness/team.py` + named refusals (cycle, unknown seat).
2. Admission predicate at `team up` spawn: team cap, per-seat budget,
   host cap — refusal recorded per seat, healthy seats still start
   (partial-up semantics decided in that slice; today `up` is
   all-or-nothing per seat and this slice does not change that).
3. Pool reconciler (only if a real pool workload appears): re-evaluate
   predicate-refused seats when budget/host state changes. Revisit
   Option B only if seat launches ever need cross-host placement —
   that is ADR-006 territory (remote hosts), which is itself deferred.

### Non-goals (explicit)

- No seat-as-job submission; no shared store between supervisor and
  FS-013.
- No cross-host placement, no autoscaling pools.
- No change to P-7 verbs, caps, or the `queue.enabled` gate.

### Consequences

- `team up` ordering becomes declarative and testable without processes.
- Admission refusals surface at launch with the same vocabulary as
  request-path budget refusals — one budget story for operators.
- The supervisor's injected `scheduler` seam stays a timer seam; it is
  not conscripted as a job scheduler.

### Verification for this slice

Decision recorded; build sequenced with named owners (team planner,
supervisor admission). Follow-up slices carry their own proof bars:
ordering cycles refused by name; admission refusal leaves the seat
unstarted with its reason recorded and zero keys issued for it.
