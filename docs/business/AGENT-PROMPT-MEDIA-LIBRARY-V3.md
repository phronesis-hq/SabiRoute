# AGENT PROMPT — Media Library v3.0 Rebuild (brand system + logo + production assets)

Audience: Codex / design-engineering agent. Owner: CHEF_P.
Input: `SabiRoute-Media-Library-v2.3.zip`. Output: `SabiRoute-Media-Library-v3.0/`
with a full brand system. This is the logo the owner will use for years — production
grade, minimalistic, insightful, in the OpenRouter register (single geometric glyph,
reads at 16 px, no clip-art, no gradients-in-mark).

## Part 0 — Defects in v2.3 (fix all, not just these)

| Defect | Fix |
|---|---|
| Only folder `13-production-assets` exists; the numbered structure (00–12) is missing entirely | Rebuild the full structure below |
| No logo, wordmark, favicon, banner, or OG image anywhere in the library | Part 2 deliverables |
| All 4 "GIFs" are single 512×512 PNG frames wrapped as .gif — not animations | Part 4 animation spec |
| `.DS_Store` files committed in 4 places | Delete; add `.gitignore` with macOS/OS junk rules |
| No README/manifest, no versioning, no naming convention | Part 5 |
| No source files (everything is flat exports) | Every raster export must ship with its editable SVG/source |

## Part 1 — Target structure

```
SabiRoute-Media-Library-v3.0/
  README.md                    # manifest: what each folder is, naming rules, version
  .gitignore                   # .DS_Store, Thumbs.db, etc.
  00-brand/
    logo/                      # master marks (Part 2)
    palette/                   # color tokens as .json + .css variables
    typography.md              # font stack, weights, usage
    brand.md                   # clear space, min sizes, do/don't
  01-wordmark/                 # horizontal + stacked lockups, light/dark
  02-icons/                    # favicon set, app icons, monochrome variants
  03-social/                   # OG image, GitHub social preview, X/LinkedIn banners
  04-github-readme/            # badges kit, demo GIFs referenced by README
  05-architecture-visuals/     # diagrams as SVG (responsibility boundary, routing flow)
  06-screenshots/              # dashboard/CLI shots, retina, framed
  07-press-kit/                # zip-ready bundle: logos + one-pager
  08-motion-and-gifs/          # real animations + frames/ sources
  09-og-and-embed/             # if 03 doesn't cover everything
  13-production-assets/        # keep existing folder, cleaned, with a README
```

## Part 2 — The logo (highest priority; owner reviews before anything else ships)

Concept brief (owner-supplied inspiration: a robot/chat glyph with a query mark, and a
"harness routing" wire bundle — many labeled wires converging into one routed trunk):

**The mark is convergence.** N inputs entering from the left, one routed path exiting
right — many providers, one endpoint. That is literally the product, readable as an
abstract glyph with zero explanation. It must also survive as a pure favicon (Part 2's
16 px test is the acceptance gate).

Hard specs:

| Parameter | Value |
|---|---|
| Grid | 24×24 unit grid; geometry on whole/half units |
| Style | Monoline geometric; single stroke weight throughout the mark |
| Stroke | 2 units at 24 px grid (reads ~1.5–2 px at 32 px favicon); round caps + round joins |
| Corners | Rounded, radius = half stroke width, except the exit path may terminate flat |
| Elements | Exactly 3–5 input lines converging into 1 trunk; no circles/dots as decoration; the query/robot motifs are NOT used — they date fast and read as "chatbot", not "router" |
| Color in mark | Monochrome primary; duotone allowed only where the trunk differs in one accent color |
| Gradients | Never inside the mark. Gradients allowed only in social/banner backgrounds |
| Optical balance | Mark centered in square with ≥ 2 units padding on the 24 grid |

Deliverables (all as editable SVG + exported PNG):

| Asset | Dimensions | Notes |
|---|---|---|
| `logo-mark.svg` master | viewBox 24×24 | The source of truth |
| `logo-mark-512.png` | 512×512 | App icon source |
| Favicon set | 16, 32, 48, 64, 180, 192, 512 px | 16 px legibility = acceptance gate |
| `logo-mark-mono-black/white.svg` | same | One-color variants |
| `logo-wordmark.svg` | horizontal lockup, cap-height = 8 grid units | "SabiRoute" — see typography note |
| `logo-lockup-stacked.svg` | vertical lockup | For avatars/square contexts |

Wordmark: geometric-humanist sans (Inter, Geist, or similar open license — name the
license in brand.md). Weight 600. No custom letterforms in v1; the mark carries the
identity.

Direction control for the owner: generate 3 distinct concept variants (A: pure line
convergence, B: convergence with a single node/junction at the merge point, C: negative-
space trunk between converging lines), export each as SVG, and STOP for owner selection
before producing the full asset set. Do not fan out 40 files on an unapproved concept.

## Part 3 — Brand system

| Token | Spec |
|---|---|
| Primary dark | Near-black `#0A0A0B` (backgrounds where the mark is white) |
| Mark light | `#FFFFFF` on dark; `#0A0A0B` on light |
| Accent | One accent only — owner picks from 3 proposed (suggest: a warm amber or a Nigerian-green-adjacent teal; both fit the beachhead story). Store as `--sr-accent` |
| Gradients (backgrounds only) | Subtle diagonal, ≤ 2 stops, low contrast — inspired by the owner's mood images |
| Clear space | ≥ mark height on all sides |
| Min size | Mark 16 px; lockup 96 px wide |

## Part 4 — Motion assets (replace the fake GIFs)

| Parameter | Value |
|---|---|
| Canvas | ≤ 600 px wide (GitHub-friendly) |
| Frames | 24–36 frames, 8–12 fps, seamless loop |
| File size | ≤ 1.5 MB per GIF; also ship the SVG/Lottie source + frame PNGs |
| Content | (1) route-flow: pulses entering left, one routed pulse exits right; (2) provider-network: fan-in to trunk; (3) bounded-fallback: primary path fails, one bounded retry exits; (4) observability-pulse: metric ticks. Reuse the v2.3 frame PNGs as reference compositions only |
| Method | Build frames programmatically (e.g. Python/Pillow or canvas in Node), assemble with `gifski` or `ffmpeg` palettegen — no single-frame .gif masquerading as motion |

## Part 5 — Hygiene, manifest, and acceptance

1. `README.md` manifest at library root: folder purpose, naming rule
   `sabiroute-<asset>-<variant>-<dims>.<ext>`, version log (v2.3 → v3.0 with defect
   fixes listed).
2. `.gitignore`: `.DS_Store`, `Thumbs.db`, `*.swp`.
3. No file over 1.5 MB; no raster without a paired SVG source (except screenshots).
4. Verification script (`scripts/verify-library.py` or shell): asserts folder structure,
   required asset list with exact dimensions, GIF frame count ≥ 24 and size ≤ 1.5 MB,
   no `.DS_Store`, every SVG parses. Agent runs it and pastes output.
5. Owner review gates: (a) logo concept variants first, (b) full asset set second.
   Do not overwrite v2.3 — deliver v3.0 alongside it.

Stop at each gate and report.