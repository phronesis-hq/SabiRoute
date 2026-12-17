# Phase 07 tracker persistence decision (QA-04)

Status: decided 2026-12-17. Owner-approved scope: remediation wave 4.

## The finding

`UsageTracker` (`src/sabiroute/monitoring/usage.py:19`) and `ErrorTracker`
(`src/sabiroute/monitoring/errors.py:16`) keep their records in a list held by
the process. `GET /admin/usage` reads `usage.totals()` (`src/sabiroute/api/admin.py:505`)
and `GET /admin/errors` reads `errors.counts()` (`src/sabiroute/api/admin.py:436`),
so both counters reset to zero on restart.

## Decision

The trackers stay process-local. No new persistence is added to them.

The durable record of the same facts already exists: `RequestUsageEvent`
(`src/sabiroute/security/keys.py:112`) is written per request by
`create_usage_event` / `finalize_usage_event` (`src/sabiroute/security/store.py:1777`,
`:1821`) and carries `final_status`, `failure_category`, token counts and the
per-attempt `routing_decisions` list. It is read back by `list_recent_usage`
(`:1933`), `aggregate_daily_usage` (`:1868`) and `list_usage_events` (`:1844`).

Two admin surfaces already answer from that ledger and therefore survive a
restart:

| Surface | Source | Survives restart |
| --- | --- | --- |
| `GET /admin/usage` | in-memory `UsageTracker` | no |
| `GET /admin/errors` | in-memory `ErrorTracker` | no |
| `GET /admin/usage/daily` | `_REQUEST_USAGE` ledger | yes |
| `GET /admin/requests/recent` | `_REQUEST_USAGE` ledger | yes |

## Why not persist the trackers

Persisting them would create a second, independently written copy of numbers
the ledger already holds, and the two could disagree after a partial write.
The ledger is written once per request inside the same finalisation that
decides the response, so it is the authoritative record. A counter that is
explicitly process-lifetime is honest. A counter that is persisted separately
and drifts is not.

## Consequence for operators

`/admin/usage` and `/admin/errors` are live-process counters. For a window
that spans a restart, use `/admin/usage/daily` and `/admin/requests/recent`.
The `definitions` block on `/admin/usage` states that the window filters the
records this process holds.

## Evidence

`tests/test_rem_wave4_qa04_failure_drill.py` drives a real provider failure
through the gateway and asserts the category (`server`) reaches both the
in-memory counter and the durable ledger row, so failure categorisation is
exercised live rather than only in unit tests.
