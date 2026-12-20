# AGENT PROMPT — README Production-Ready Upgrade (v2026-12-08)

Audience: Codex / coding agent working in the SabiRoute repo.
Owner: CHEF_P. This is an instruction file, not a change authorization for code —
it authorizes README.md (and the referenced repo files it names) only.

## Hard constraints (from CLAUDE.md §10 and owner rules)

1. `uv` only. Never edit `uv.lock`.
2. Never commit secrets, tokens, or personal credentials.
3. Branch `feat/sabiroute-routing-foundation` is DIVERGED from origin. Do not merge,
   rebase, or push. Local commits only.
4. Do not change application code, tests, or CI to make the README's claims pass.
   If a claim fails verification, the claim gets fixed or removed — not the code.
5. Documentation-only scope. No phase gates are touched.

## Step 1 — Fact audit (do this before writing a single new line)

Every factual claim in the current README.md (701 lines) must be re-verified against the
repo. For each: confirm, correct, or delete. Verification method in the right column.

| Claim class | Verify with |
|---|---|
| Test counts ("663 tests pass, 9 env-gated skips") | Run `uv run pytest -q` fresh; publish the actual number |
| Commit hashes (`71271fc`, phase-13.1) | `git log --oneline` / `git show <hash>` |
| Phase statuses (00–12 Implemented, 13 In progress, 14–20 Planned, 21–48 Proposed) | Cross-check `docs/planning/PHASE_MAP.md` and APPROVALS.md line by line |
| File paths (`src/sabiroute/gateway.py`, `cache/response_cache.py`, migration ledger) | `ls` / grep each one |
| API endpoints, ports, health route (`/admin/health`) | Run the app locally per docs/deployment.md and curl each |
| Python support matrix (3.11–3.14) | `pyproject.toml` classifiers + actual CI matrix |
| Schema ledger versions (`0001-usage-source`, `0002-sabichat-backend`) | Migration directory listing |
| Docker instructions | Build and run the Dockerfile on a clean shell; paste-verified |
| Quickstart (`uv sync`, `uv run ...`, first request) | Execute end-to-end from zero; time it |

Rule: any claim you cannot verify in one hour is deleted, not softened.

## Step 2 — Structural rewrite

Target: README ≤ 250 lines. Everything deeper moves to `docs/` and is linked.

New structure, in order:

1. **Hero** (≤ 30 lines): logo (from the media-library v3 work), one-line tagline,
   badge row (CI status, license MIT, Python 3.11–3.14, no-token-markup/at-cost note
   only if Cloud facts are settled — otherwise omit), one animated demo GIF ≤ 1.5 MB,
   three sentences: what it is, what it is not (not a proxy shim; control plane owns
   routing/policy/audit), who runs it (self-hosted teams).
2. **Quickstart** — two paths only: Docker (3 commands) and `uv` from source (5
   commands). Both paste-verified in Step 1. First successful request shown with its
   actual response body.
3. **How routing works** — one diagram (the responsibility-boundary text block is good;
   keep it, tighten to ≤ 15 lines), one paragraph on deterministic-first + audit trail.
   No phase vocabulary in the hero-level text.
4. **Documentation map** — table: what you want → where it lives (docs/deployment.md,
   docs/planning/PHASE_MAP.md, the ML readiness doc, known limitations doc, security).
5. **Status at a glance** — 5-row table max (foundation: proven/in-progress, ML: gated,
   dashboard: owner-built, cloud: proposed, license: MIT). Full phase tables move to
   `docs/planning/README-EXTRACT.md` (new file) — the current README's phase tables,
   ML readiness block, and Known-limitations list all move there verbatim after the
   Step-1 audit, with a link from the README.
6. **Community block** — Code of Conduct and Contributing as single paragraphs linking
   to the actual files; remove the duplicated CoC sections.

Formatting rules: delete decorative emojis (keep none, or at most section-level
🏗️/🚀 — owner's call at review); no nested >4-level TOC (GitHub generates one — the
current hand-maintained TOC will drift and must go); every heading sentence case;
anchor links only to headings that exist.

## Step 3 — Missing production sections (create if absent)

| File | Content |
|---|---|
| `LICENSE` | MIT, owner name — verify it exists; add license badge |
| `SECURITY.md` | Reporting address, supported versions, response expectation |
| `CONTRIBUTING.md` | Dev setup (uv), test command, ruff/mypy gates, DCO or simple PR rules |
| `CODE_OF_CONDUCT.md` | Single canonical copy; README links to it |
| `.github/workflows/ci.yml` | Only if missing; must actually run `uv run pytest` + ruff + mypy |

## Step 4 — Acceptance checklist (agent must self-verify, then report)

- [ ] Zero unverifiable claims remain (Step-1 audit log attached as a comment in the PR/commit message)
- [ ] README ≤ 250 lines; every linked doc exists
- [ ] Quickstart executed end-to-end from a clean clone; output pasted
- [ ] No secrets, no personal infra hostnames, no unpublished phase approvals claimed
- [ ] `git diff --check` clean; no `uv.lock` changes; branch untouched beyond local commits
- [ ] Handoff note to owner: what changed, what was deleted, what needs owner sign-off
      (e.g., tagline, whether "at-cost Cloud" is mentioned pre-launch)

Stop after Step 4 and report. Do not start the media-library work in the same commit.