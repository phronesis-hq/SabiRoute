# SABIROUTE PHASE 15 — DASHBOARD UPGRADE ROADMAP

- **Date:** 2026-12-21 · Status: **proposed** (priority labels are not approval; every WP needs the owner's yes and a register row)

## Scoring used
Each WP is scored 1–5 (5 best) on developer value, operational value, reliability impact, security impact, differentiation, inversely on complexity/risk, and evidence confidence.

| WP | Title | Priority | Value | Complexity | Risk | Evidence confidence | Depends on |
|---|---|---|---|---|---|---|---|
| WP-01 | Fix `plugins` 404 poll gating | **P0** | 4 | 1 (S) | low | **high (live defect)** | — |
| WP-04 | Requests detail drawer + outcome column | **P1** | 5 | 3 (M) | low | high (payload fields documented in live `definitions`; row shape to confirm with fixture) | seeded trace fixture |
| WP-03 | Models view | **P1** | 5 | 3 (M) | low | high (reads exist; logical-model grouping needs read model) | owner OK on `[BE]` read |
| WP-02 | Navigation regroup + Routes workspace | **P1** | 4 | 3 (M) | low | high (pure UI) | — |
| WP-05 | Mobile slide-over nav | **P1** | 3 | 2 (S–M) | low | high (live 390 px capture) | — |
| WP-06 | Usage window/export parity | **P1** | 3 | 2 (S–M) | low | medium (backend window support unverified for latency/costs) | `[BE-check]` |
| WP-07 | Keys read-only budget/rate-limit | P2 | 3 | 1 (S) | low | high (GET endpoints exist) | seeded key |
| WP-08 | Provider credential/config status | P2 | 3 | 2 (S–M) | medium (secret-safe allowlist) | medium | `[BE]` read |
| WP-10 | Visual consistency pass | P2 | 3 | 2 (S–M) | low | high | after WP-02 |
| WP-09 | Latency p50/p95 + trend | P2 | 3 | 3 (M) | low | medium (tracker contents unverified) | `[BE]` |
| WP-11 | Playground/Compare depth | P3 | 3 | 3 (M) | medium (metered writes) | n/a | **owner scope decision** |

## Phasing

### Wave 1 — Make the default console honest (small, zero backend)
- **WP-01** (P0) — ~10 lines + test. Do first.
- **WP-05** (P1) — mobile menu.
- **WP-06** part A only: label the Spend window honestly + CSV.
- Exit criteria: default harness reports 0 failed reads; 18/18 a11y still pass; 390 px shows content in the first viewport.

### Wave 2 — Make routing legible (the product promise)
- **WP-04** (P1) — drawer + outcome column + CSV; seed trace fixture first.
- **WP-03** (P1) — Models view (owner OK on the read model).
- Exit criteria: a seeded request opens in the drawer showing candidates, exclusions, winner, attempts; Models groups all 14 deployments with price `—` on unknown; new a11y checks pass.

### Wave 3 — Restructure around operator questions
- **WP-02** (P1) — six groups, Routes workspace, aliases.
- **WP-10** (P2) — visual consistency (contrast, sticky headers, row focus).
- Exit criteria: all legacy hashes resolve; all 75+14 existing tests pass; screenshots dark/light/390 px captured.

### Wave 4 — Depth where the data already exists
- **WP-07** (P2), **WP-08** (P2), **WP-09** (P2).
- Exit criteria: key budget read-only row; provider credential status names-only; latency percentiles or explicit "avg only".

### Later — Owner-gated
- **WP-11** — Playground/Compare UI depth, trace → playground re-run. Needs TBR-17 / TBR-18 A7 scope review.
- **P3 future ideas** (not scheduled): saved named views, URL filter persistence across all lists, optional theme toggle, audit log view, config summary beyond provider credentials.

## Not on the roadmap
- Credential editing, config editing from the browser, role-based access, billing/checkout, active health checker, trace trees, generic uptime pages, any new write route or enabling `console.writes_enabled` / `cloud_account.enabled`, any edit to `PHASE_MAP.md` or accepted specs.

## Acceptance gates per wave (owner-checkable)
1. `pytest` for the touched test files + the 75 baseline dashboard tests pass.
2. `ruff check` and `mypy src` clean.
3. Default-config live harness: **0 failed admin reads**.
4. `phase15_a11y_tree_verify.mjs` ≥ 18/18 plus every check added for new surfaces.
5. Screenshots for all views dark, light, 1440 px and 390 px stored with the PR.
6. No protected path touched; no write flag flipped; no phase number created.
