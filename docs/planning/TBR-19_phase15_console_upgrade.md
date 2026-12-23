# TBR-19: Phase 15 console upgrade (Waves 1–4)

- **Status:** **Accepted (2026-12-21, owner)** for the direction and this
  append-only register row. **Each wave still needs its own accepted scope spec
  before any code is written.**
- **Register row:** TBR-19, created append-only on 2026-12-21. It replaces
  nothing. TBR-14 (key-lifecycle console) stands unchanged, and the Phase
  20 → 58 → 59 sequence is unchanged.
- **Basis:** the owner's Phase 15 mission of 2026-12-21 (dashboard competitor
  reverse engineering, product synthesis and implementation) and the owner's
  approval of the direction recorded in `APPROVALS.md` under TBR-19.
- **Spec set:** `docs/planning/SABIROUTE_PHASE15_*.md` (research, audit,
  comparison, gap analysis, product vision, design spec, implementation
  blueprint, roadmap, owner approval brief, final report).
- **Evidence:** `artifacts/phase15-upgrade-2026-12-21/` (25 screenshots, live
  harness report, a11y tree report, capture script).

## Why this slice exists

The Phase 15 investigation found one live defect and one structural gap.

1. **P0 defect (shipped, accepted Phase 15 UI):** the console polls
   `/dashboard/plugins` unconditionally, but the route mounts only while
   `seat_dashboard.enabled` is on. On default flags every view shows "Poll
   failing", "1 of 22 admin reads failed", and the overview's "need attention"
   count is blanked. `seats` was already gated against the same flag (DSH-05);
   `plugins` was not.
2. **Structural gap:** the request log already records `candidates`,
   `attempts` and `capability_excluded` (server-stamped definitions,
   `content: None`), but the console shows none of it per request. Routing is
   spread across five views, navigation carries build labels ("Tier A"), and
   below 900 px the whole rail stacks above the content.

The upgrade keeps what is strong: read-only posture, absent-not-disabled
writes, unobserved ≠ healthy, unknown price = `—`, as-of on stale values,
vanilla JS with no build step, and the 18/18 accessibility bar.

## Owner decisions (2026-12-21)

| # | Decision | Ruling |
|---|---|---|
| D1 | Register slice for Waves 1–4 | **Yes** — TBR-19 created; each wave needs its own accepted scope spec before work |
| D2 | WP-01 as immediate corrective fix | **Yes** — under Phase 15; no write routes, no flag changes, no backend change |
| D3 | Logical-model grouping | **Yes** — backend read `GET /admin/models` |
| D4 | Provider credential status | **Yes** — `GET /admin/config/summary`, allowlist-only (env-var names + set/empty), subject to security review |
| D5 | Latency percentiles | **Only if** the existing tracker stores samples; otherwise keep "avg only" and defer |
| D6 | Playground/Compare depth, trace → playground re-run | **Deferred** to a separate scope review under TBR-17 / TBR-18 A7 |
| D7 | Deliverables destination | `docs/planning/` (spec) and `artifacts/phase15-upgrade-2026-12-21/` (evidence), moved once WP-01 was done; stay on `main`; no commit, merge, rebase or push without a separate owner instruction |

## Corrective fix — WP-01 (done under Phase 15)

Frontend-only change in `web/dashboard/dashboard.js`: one shared gate
`gatedViewOff(id)` covers `seats` and `plugins` against
`seat_dashboard_enabled`, applied to the rail, the poll loop, hash routing and
the Plugins view's off-state message. No endpoint, flag or backend change.
Pinned by `tests/test_rem_wave1_console_trust.py`
(`test_tbr19_wp01_plugins_use_the_seat_dashboard_gate`; DSH-05 updated to the
shared gate).

## Waves

| Wave | Work packages | Scope |
|---|---|---|
| 1 — Make the default console honest | WP-01 (done), WP-05 mobile slide-over nav, WP-06 part A (honest Spend window label + CSV) | small, zero backend |
| 2 — Make routing legible | WP-04 request-detail drawer + Outcome column + CSV (seed trace fixture first), WP-03 Models view (with D3 read) | the product promise |
| 3 — Restructure around operator questions | WP-02 navigation regroup into operator-question groups with Routes workspace and alias hashes, WP-10 visual consistency | pure UI + CSS |
| 4 — Depth where the data already exists | WP-07 read-only key budget/rate-limit numbers, WP-08 provider credential status (D4 allowlist), WP-09 latency percentiles only if D5 holds | small reads |

**Not in this slice:** WP-11 (deferred by D6), and everything the roadmap
lists as not-on-the-roadmap: credential editing, config editing from the
browser, RBAC, billing, active health checker, trace trees, generic uptime
pages, any new write route, enabling `console.writes_enabled` or
`cloud_account.enabled`, any edit to `PHASE_MAP.md` or accepted specs, any new
phase number.

## Acceptance gates per wave

1. `pytest` for the touched test files plus the dashboard baseline passes.
2. `ruff check` and `mypy src` clean.
3. Default-config live harness: **0 failed admin reads**.
4. `scripts/phase15_a11y_tree_verify.mjs` ≥ 18/18 plus checks added for new
   surfaces.
5. Screenshots of all views (dark, light, 1440 px, 390 px) stored with the
   change.
6. No protected path touched; no write flag flipped; no phase number created.
