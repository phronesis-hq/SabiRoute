# P-1: Automatic model onboarding and capability metadata

- **Status:** Accepted (2026-12-11, owner) — see `docs/planning/APPROVALS.md`
- **Date:** 2026-12-11
- **Phase:** 50 (parking lot P-1; catalog score 55)
- **Depends on:** phase 02 (provider expansion), phase 03 (model registry), phase 11 (capability evidence)
- **Why:** Phase 02 is 3-of-14 live. Adding a deployment means hand-editing `config/config.yaml` and capability metadata. A read-only discovery pass can propose the patch, so onboarding is a review, not a hunt.
- **Non-goals:** no auto-enable; no credential creation; no routing change without owner approval; no invented capability claims.

## 1. Discovery pass

- Query each configured provider's `/models` endpoint (read-only, existing credentials).
- Diff against `config/config.yaml`: new, changed, removed.
- Emit a proposed config patch (unified diff), never apply it.

## 2. Capability metadata

- Derive from model name plus a static catalog; mark every derived field `inferred`.
- A probe (one cheap request) can confirm a capability; only then is it `verified`.
- Unknown stays `unknown`, never `true`.

## 3. Operator surface

- `sabiroute models discover` (read-only) prints the diff and the proposed patch.
- `--json` output: stable key order, no secrets.

## 4. Acceptance

- Discovery lists new/changed/removed models with evidence.
- The patch is a diff, not an apply.
- No routing change; no config write.
- Capability fields are `inferred`/`verified`/`unknown`, never invented.

## 5. Owner decisions

- [ ] D-P1-A: discovery is read-only and patch-only.
- [ ] D-P1-B: capability metadata is `inferred` until a probe confirms it.
- [ ] D-P1-C: no auto-enable; the owner applies the patch.

## 6. Build slices

1. Discovery pass and diff.
2. Capability derivation and probe.
3. CLI verb and JSON.
