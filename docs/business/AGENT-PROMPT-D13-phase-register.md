# Agent prompt — register phases 21–55 and the D13 plugin blueprint (paste-ready)

You are the Build Agent on SabiRoute, branch `feat/sabiroute-routing-foundation`. Your task is a
documentation-only registration pass. Read `docs/business/D13-plugin-skill-blueprint-and-phase-register.md`
first; it is the source of truth for this pass.

## Hard rules

- Append-only. Never edit, renumber, or change status of phases 00–20. Never invent statuses;
  copy them from the approvals files.
- Do not edit: `.env`, `uv.lock`, `.github/**`, `.mcp.json`, `.claude/**`, `.playwright-cli/**`,
  `brag-output/**`, `reports/provider_verification.json`, `docs/planning/APPROVALS.md`.
- Do not commit, push, or open a PR. Produce a unified diff and stop. The owner signs.
- Preserve all pre-existing modified tracked files untouched.
- Run `uv run ruff check .`, `uv run mypy src tests`, `uv run pytest -q` before reporting (docs
  pass only changes, but confirm nothing broke).

## Steps

1. `README.md` — Engineering roadmap table: append rows for phases 21–48 exactly as listed in
   `docs/planning/PHASE_MAP.md`, status `Planned (proposed)`, then rows 49–55 from D13 §3.3,
   status `Proposed (D13) — awaiting owner acceptance`. Add one paragraph linking
   `docs/business/D13-plugin-skill-blueprint-and-phase-register.md` and the plugin register (PL-1..PL-8).
2. `docs/planning/BUILD_MAP.md` — append section "Phases 21–55" with the dependency order from
   D13 §3 and PHASE_MAP (21→23→24→27→53 as the launch slice; 26 before 54/55; 49 before 50/51/52).
3. `docs/architecture-decision-record.md` — append addendum "Phases 21–55 (Proposed)" pointing to
   D13, PHASE_MAP, ADR-001, ADR-002. No changes to existing records.
4. `docs/planning/README.md` — add D13 and PHASE_MAP rows to the index/status board notes.
5. Do NOT assign phase numbers 49–55 in any approvals file; D13 marks them awaiting owner
   acceptance. Leave `APPROVALS.md` and every status line alone.
6. Report: list of files touched, unified diffs, test results, and any inconsistency found
   between PHASE_MAP.md and D13 (do not silently resolve it — flag it).