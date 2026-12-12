# FS-014: Seat dashboard (TUI or web)

- **Status:** Accepted (2026-12-10, owner); D-1 amended 2026-12-12 (owner) — see Amendment below
- **Date:** 2026-12-09
- **Phase:** 46 (L-7)
- **Depends on:** phase 36 (R-3 seat supervisor, merged), phase 15 (dashboard, merged)
- **Precedent:** D-08 (dashboard read-only constraint), FS-008 §2 (CLI surface)

## Why this exists

A team of seats is currently observable only through `sabiroute seat ps` and
`sabiroute seat logs`, one command at a time. With four seats that is tedious; with
eight it is unusable, and the question an operator actually asks — "which seat is
stuck, and what did it change?" — has no single answer.

The phase map leaves the surface undecided ("TUI or dashboard"). This spec makes that
call and then specifies the smaller of the two.

## Decision: extend the existing web dashboard, do not build a TUI

| Option | For | Against |
|---|---|---|
| **Web dashboard (chosen)** | The dashboard already exists (phase 15, `tools/monitor/`); it already has the "as of" / `Stale` / `unknown` discipline D-08 requires; it is reachable from another machine | Needs a browser; not usable over a bare SSH session without a tunnel |
| TUI | Works over SSH; no browser | A second rendering of the same data, with its own layout, its own tests and its own drift; duplicates the dashboard's honesty rules in a second place |

A TUI would be a second surface that must independently earn the same trust
properties. The dashboard already has them. **One surface, extended.**

## Goals

1. One read-only view of every seat: state, uptime, budget consumed, last journal
   entry, last error.
2. Drill-down from a seat to its journal, with the same `undo` explanation the CLI
   gives.
3. Honest states: `unknown` and `Stale` are rendered as themselves, never as zero or
   as a pass.

## Non-goals

- **Any mutating control.** No start, stop, restart, attach, kill or undo button.
  D-08's read-only constraint carries forward unchanged: the dashboard observes, the
  CLI acts. This is not a limitation to be lifted later without a new decision.
- A terminal UI (§Decision).
- Remote seat monitoring. Seats are local (ADR-006 is deferred); the dashboard shows
  local seats only.
- Log streaming. The dashboard shows the last N journal entries, not a live tail.

## 1. Panels

| Panel | Content | Empty state |
|---|---|---|
| Seats | one row per seat: name, role, state, uptime, budget used / budget, last activity | "No seats running" — never a blank table |
| Seat detail | selected seat: manifest, home path, permission profile, restart policy, journal count | "Seat not running" with the last known state and its timestamp |
| Journal | last 50 entries for the selected seat: time, kind, path, undoable | "No journal entries" |
| Budget | per-seat spend against the seat's budget, with the ledger's "as of" time | "No spend recorded" |
| Errors | last error per seat, with `error_class` | "No errors recorded" |

Every panel carries an "as of" timestamp and a `Stale` state, per D-08. A panel whose
data is older than its refresh interval renders `Stale` and says how old it is.

## 2. State vocabulary

Seat state is a closed set, and the dashboard renders exactly these strings:

`running`, `starting`, `stopped`, `failed`, `quarantined`, `unknown`.

- `unknown` is rendered as `unknown`, never as `stopped`. A seat whose state cannot be
  read is not a stopped seat.
- A seat that has never run has no state and is not listed. The panel says "No seats
  running" rather than inventing a row.

## 3. Data source

The dashboard reads the same sources the CLI reads — the supervisor's state file, the
journal, and the seat ledger. It does **not** query the supervisor process directly
and does not hold a socket to it: a dashboard that can block on a hung supervisor is
a dashboard that hangs.

- Reads are from files and the ledger only.
- A read that fails renders the panel `unknown` with the error class, never an empty
  panel.
- No write path exists in the server. The route table is asserted read-only in tests.

## 4. Refresh

- Default refresh: 5 seconds, configurable 2-60.
- A refresh that fails does not clear the previous data; it marks it `Stale` and
  keeps showing it with its age. Blanking a panel on a transient read failure hides
  the last known truth.

## 5. Failure behaviour

| Failure | Outcome |
|---|---|
| State file missing | Seats panel "No seats running"; not an error |
| State file malformed | Panel `unknown`, parse error shown by path |
| Journal unreadable | Journal panel `unknown`, error class shown |
| Ledger unavailable | Budget panel `unknown`, never `$0.00` |
| Supervisor hung | No effect — the dashboard never calls it |
| Any mutating request | `405`, and the attempt is logged |

## 6. Configuration

```yaml
seat_dashboard:
  enabled: false        # default off; the existing dashboard is unaffected
  refresh_s: 5
  journal_limit: 50
```

With `enabled: false` the seat panels are absent and the dashboard is exactly what
phase 15 shipped.

## 7. Rollback and flag-off behaviour

Flag off removes the seat panels; the rest of the dashboard is untouched. Removing the
feature removes one panel module and one config block. No data migration — the
dashboard stores nothing.

## 8. Acceptance tests

| # | Test | Expected |
|---|---|---|
| 1 | Three seats running | Three rows, correct states |
| 2 | No seats | "No seats running", not a blank table |
| 3 | Seat state unreadable | `unknown`, never `stopped` |
| 4 | Journal with entries | Last 50, newest first |
| 5 | Journal empty | "No journal entries" |
| 6 | Ledger unavailable | Budget panel `unknown`, never `$0.00` |
| 7 | Data older than refresh | `Stale` with age shown |
| 8 | Transient read failure | Previous data retained, marked `Stale` |
| 9 | POST to any dashboard route | `405`, attempt logged |
| 10 | Route table inspected | No mutating route exists |
| 11 | Flag off | Phase 15 dashboard unchanged |
| 12 | Full suite | No regression |

## 9. Build slice

One slice, phase 46. Estimated 5-7 days (this spec's estimate; the phase map carries
`n/e`): seat and journal panels (2), budget panel and ledger wiring (1), state
vocabulary and honesty rules (1), read-only assertion and tests (1.5).

## 10. Decisions taken in this spec (owner-overturnable)

- **D-1:** Extend the existing web dashboard; no TUI.
- **D-2:** The dashboard is read-only, with no mutating route, per D-08.
- **D-3:** `unknown` is rendered as `unknown`, never as `stopped` or `$0.00`.
- **D-4:** The dashboard reads files and the ledger, never the supervisor process.
- **D-5:** A failed refresh marks data `Stale`; it never blanks a panel.

## Approval

Accepted (2026-12-10, owner). See APPROVALS.md.

## Amendment (2026-12-10, Factory review-r2 REVISE fixes)

- **Row fields (F46-2):** each seat row carries `role`, `uptime_s` (from
  `started_at`, naive timestamps treated as UTC) and `last_activity` (newest
  journal `ts`, naive treated as UTC) alongside the ADR-005 isolation fields
  (F46-1): `isolation_detected` from `isolation.probe()` and
  `isolation_label` via `isolation_label()`, so `process` renders as
  "process (cooperative, not enforced)".
- **Freshness (F46-3/F46-4):** `_freshness` normalises naive `as_of` to UTC;
  the budget panel ages by the telemetry ledger file's mtime, so an old
  ledger renders `Stale` with its age. A malformed state file renders the
  list panel `unknown` (200), never `stopped`.
- **Mutating attempts (F46-6):** the router's route class logs a warning for
  any non-GET/HEAD/OPTIONS attempt; the method refusal itself stays FastAPI's
  405.
- **Frontend slice 46.3 (F46-5):** built as `web/dashboard/seats-panel.js`,
  a read-only panel consuming `GET /dashboard/seats`; it renders `unknown`
  honestly (never `stopped`, never a fake `$0.00`).


## Amendment (2026-12-12, owner): SSH-only TUI (SC-T1-04)

D-1 ("extend the web dashboard, do not build a TUI") is overturned for
the SSH-only case by explicit owner decision. The web dashboard remains
the primary surface (§Cover). A read-only curses TUI, `sabicrew tui`
(`harness/tui.py`), is a second *view* of the same files under the same
rules — it is not a second truth:

- **Read-only** (no mutating verb exists) and **files only** (never the
  supervisor socket), per §3/D-4.
- **Honest states** per §2/D-3 via the dashboard's own row/journal
  helpers: unknown renders unknown, stale renders Stale, empty panels
  say so inline.
- **Flag-gated** identically to the web panels: refuses
  `seat_dashboard_disabled` unless `harness_plane.enabled` and
  `seat_dashboard.enabled` are both on.
- **Deliberately not a supervisor verb**: it never spawns or queries
  the daemon; degraded posture is its normal posture.
