# SabiRoute README and docs implementation specification (D12)

Companion to `docs/design/README-DESIGN-SPEC.md` (D11). This file is the build order; D11 is the
design intent. Status: **spec, owner approval pending** for anything that changes the README's
public face. The Wave 8 slice itself is docs-only and does not change routing behaviour.

## 0. Ground rules

- Docs only. No change to `src/`, `tests/`, `config/`, `pyproject.toml` or CI.
- No history rewrite. `.mailmap` is display-only.
- No logo, icon or hero background is adopted until the owner selects one from
  `media-library/SabiRoute-Media-Library-v2.3/13-production-assets/00-brand-system/`.
- No provider count, model count, latency or cost number appears without a dated source.
- Every status word must match the phase table in `CLAUDE.md` and root `README.md`.

## 1. Build order

| Step | Change | Files | Risk |
|---|---|---|---|
| 1 | Identity hygiene | `.mailmap` (new) | None — display only |
| 2 | Quarantine Copilot-era records | 4 docs, header note each | None — additive |
| 3 | Author block | `README.md` | Low — copy only |
| 4 | Comparison doc | `docs/comparison-omniroute.md` (new) | None — additive |
| 5 | Design + implementation specs | `docs/design/*.md` (new) | None — additive |
| 6 | README restructure | `README.md` | **Medium — owner approval required** |
| 7 | Stub docs | `docs/architecture.md`, `docs/troubleshooting.md` | Low, but both are deliberately empty placeholders in the operating protocol — **do not fill until their phase opens** |
| 8 | Free Pool extraction | `README.md` → `docs/free-pool.md` | Medium — owner approval required |

Steps 1–5 are safe and are what Wave 8 delivers. Steps 6 and 8 change the public face and wait
for the owner. Step 7 is blocked by the protocol's "do not touch yet" list.

## 2. Step 6 detail — README restructure (awaiting approval)

Target order is in D11 §3. Mechanical changes:

1. Move the phase table to directly under the hero; delete the scattered "Complete / In progress"
   prose that duplicates it.
2. Add a "Proof, not promises" table: each live-verified claim with its proving command or doc.
3. Move "Known limitations" above "Free Pool".
4. Cut the Free Pool design prose to `docs/free-pool.md`; leave a 5-line summary and a link.
5. Reduce headings from 30+ emoji headings to plain `h2`s.
6. Keep the request-flow diagram and its caption.

Acceptance: rendered at 1440px and 390px; every status matches `CLAUDE.md`; no new unsourced
number.

## 3. Step 8 detail — Free Pool extraction (awaiting approval)

`docs/free-pool.md` carries the current Free Pool section verbatim plus its runtime-enforcement
subsection. The README keeps: what Free Pool is (2 sentences), current status (1 sentence),
runtime enforcement status (1 sentence), link. No claim is upgraded by the move.

## 4. Verification for this wave

```bash
uv run ruff check .
uv run mypy src
uv run pytest -q
git shortlog -sn --all   # must show one identity
```

Docs-only changes must not alter test counts. If a test count moves, the wave touched code and is
out of scope.

## 4a. D3 quarantine — what was and was not touched

Quarantined in place (header note added, 2026-12-17):

- `docs/planning/reference/02_competitor_matrix.md`
- `docs/planning/harness-plane/HARNESS_PLANE_SCOPE.md`
- `docs/planning/FS-001_agent_protocol_compatibility.md`

**Not** quarantined in place, and why:

- `docs/r6-registration-protocol-03b-r1.md`
- `docs/r6-registration-protocol-03b-r1-owner-parameter-addendum.md`

Both are **digest-pinned** by `tests/test_r6_registration_digest_conformance.py`
(`test_source_digests_are_stable_against_the_record`). Adding a header changes the recorded
SHA-256 and fails the conformance suite. The quarantine decision for these two is therefore
recorded here rather than in the files: they are historical Copilot-era process records,
retained for provenance, and their Copilot mentions describe a past planning process — not a
SabiRoute capability, dependency or authorship claim. Editing them in place requires either a
digest-record update (an owner decision) or a test change; neither belongs in a docs wave.

`.mailmap` carries the identity half of D3: `git shortlog -sn --all` collapses to one identity
(1289 commits) and no Copilot author exists on any ref of this history.

## 5. What this wave does not do

- No README restructure (step 6) and no Free Pool extraction (step 8) without owner approval.
- No logo adoption.
- No benchmark numbers beyond what `docs/benchmarking.md` already records.
- No claim that the console is complete: the Plugins page is still absent from the shipped
  console (D4), and `docs/admin-dashboard.md` must say so when it is updated.
