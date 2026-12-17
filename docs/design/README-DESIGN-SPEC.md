# SabiRoute README and docs design specification (D11)

Status: **spec, owner approval pending**. Nothing here is integrated. The logo, icon and
hero background in `media-library/SabiRoute-Media-Library-v2.3/` are `VALIDATED` exports
that need owner selection before use (see `INTEGRATION-GUIDE.md`); this spec names them but
does not adopt them.

## 1. What the README is for

One reader, in order of likelihood:

1. **An engineer evaluating the gateway.** They want, in 30 seconds: what it does, what is
   proven, what is not, and how to run it.
2. **An ML reviewer.** They want to see the routing problem, the evidence, and the limits of
   the benchmark.
3. **The owner, later.** They want the roadmap and the status vocabulary to stay honest.

The README currently serves all three by stacking 780 lines. The spec below keeps the content
and changes the order, the density and the claims.

## 2. Visual system

Tokens are taken from the repo's own brand sheet
(`media-library/SabiRoute-Media-Library-v2.3/13-production-assets/00-brand-system/brand-colour-typography-and-logo-usage.svg`)
and the hero diagram, so the README stops fighting the diagrams it already embeds.

| Role | Token | Hex | Used for |
|---|---|---|---|
| Hero band | Deep Navy | `#050B18` | GitHub renders the reader's theme; do not set a dark page. Use for the hero band only. |
| Surface | Surface | `#111827` | Code blocks, status tables |
| Primary | Electric Blue | `#2563EB` | Links, the routing arrow in diagrams |
| Accent | Cyan | `#06B6D4` | "Measured" / live evidence markers |
| Accent 2 | Violet | `#8B5CF6` | "Planned" markers only |
| Success | Green | `#10B981` | `Complete`, `Live-verified` |
| Warning | Amber | `#F59E0B` | `In progress`, `Blocked` |
| Text | Ink | `#0F172A` light / `#F8FAFC` dark | Body |
| Muted | Muted | `#64748B` | Captions, "not measured" notes |

Rules:

- **Colour never carries status alone.** Every status word is also written (`Complete`,
  `Blocked`). The green/amber/violet is reinforcement, not the signal.
- **One accent per section.** The hero uses Electric Blue; evidence tables use Cyan for the
  measured column only.
- **No gradient text, no glow, no emoji-as-heading.** The current README uses 30+ emoji in
  headings. Replace with plain headings; keep at most one emoji per top-level section if the
  owner wants warmth.

Typography: GitHub renders its own fonts. The spec therefore constrains *structure*, not
faces: one `h1`, one `h2` per section, `h3` for sub-topics, monospace only for commands and
IDs, and a 3-line maximum for any blockquote.

## 3. README structure (target order)

| # | Section | Length | Content |
|---|---|---|---|
| 1 | Title + one-line definition + hero | 5 lines | "SabiRoute is a local-first AI gateway that decides which model deployment serves each request, and why." Hero SVG below. |
| 2 | **Status at a glance** | 1 table | Phase 00–20 with the status vocabulary and the evidence date. Replaces the current scattered "Complete/In progress" prose. |
| 3 | **Proof, not promises** | 1 table | The claims that are live-verified, each with the command or doc that proves it. |
| 4 | What it is not | 5 bullets | Not a proxy fork, not a provider, not an ML router yet, not production-ready, not an assistant product. |
| 5 | The problem | 10 lines | Keep the current framing; it is the best paragraph in the file. |
| 6 | Request flow | diagram | `readme-request-flow.svg` with a 3-line caption. |
| 7 | Getting started | code | Keep; add the version and the Python floor. |
| 8 | Benchmark and comparison | 15 lines | D10 summary, link to `docs/benchmarking.md` and `docs/comparison-omniroute.md`. |
| 9 | Known limitations | keep | Move above Free Pool; limitations before features. |
| 10 | Roadmap | table | Phase table only; prose moves to `docs/`. |
| 11 | Contributing, security, license | keep | Trim the branch-history paragraph to one line. |
| 12 | Author | 3 lines | See §5. |

Free Pool (currently 70 lines of design prose inside the README) moves to
`docs/free-pool.md` and leaves a 5-line summary plus a link.

## 4. Docs set

| Doc | Change |
|---|---|
| `docs/architecture.md` | Currently a stub. Write the pipeline, the boundary ("SabiRoute decides, LiteLLM executes"), and the data stores. |
| `docs/troubleshooting.md` | Currently a stub. Write the failure taxonomy from the operating protocol and the three most common setup errors. |
| `docs/admin-dashboard.md` | Add the Wave 1 console states (per-endpoint health, credential form) and the Plugins page when it lands. |
| `docs/benchmarking.md` | Add the D10 comparison section or link the new comparison doc. |
| `docs/comparison-omniroute.md` | New. D10 content, method and limits. |
| `docs/planning/reference/02_competitor_matrix.md` | Quarantine note (D3) at the top: historical, not a current claim. |
| `docs/r6-*.md`, `docs/planning/harness-plane/HARNESS_PLANE_SCOPE.md`, `docs/planning/FS-001_*.md` | Quarantine note: Copilot-era process records, retained for history, not product claims. |

Every doc gets a one-line header: what it is, the date it was last verified, and the evidence
basis. That is the only metadata the repo needs.

## 5. Author block

Current block names a GitHub handle, an X handle and a LinkedIn profile. Keep the GitHub
handle and the project name; drop the social links from the README (they belong in the GitHub
profile). Replace the "dosu — machine learning / AI engineering journey" line with a plain
statement of who maintains the project. No tool or assistant is named as an author.

## 6. Acceptance

- Rendered README preview reviewed at 1440px and 390px.
- Every status word in the status table matches the phase table in `CLAUDE.md` and the
  evidence date.
- No logo or icon appears until the owner selects one.
- No provider count, model count or benchmark number appears without a dated source.
