# P-4: Traffic distillation

- **Status:** Accepted (2026-12-11, owner) — see `docs/planning/APPROVALS.md`
- **Date:** 2026-12-11
- **Phase:** 52 (parking lot P-4; catalog score 47)
- **Depends on:** phase 13 (ML gate, closed), phase 17 (redaction), FS-011 (outcome capture)
- **Why:** a large model's outputs can teach a smaller one. The value is real, but it is ML work and the Phase 13 gate is closed. This spec builds only the capture half; training stays gated.
- **Non-goals:** no training; no labels; no timestamps or propensities invented; no capture without consent; no capture of secrets or prompt text beyond the redacted record.

## 1. Capture

- Opt-in per tenant and per route.
- Store `(redacted prompt, response, model, outcome)` pairs in the existing outcome store (FS-011), not a new one.
- Redaction per phase 17; content fields refused, not stripped.

## 2. Distillation dataset

- A read-only export: chronological split, no invented labels, no invented selection propensities.
- The export is a file, not a training run.

## 3. Gate

- `training_authorized` stays `false`. This spec does not change it.
- A future training spec must pass the Phase 13 dataset-integrity and training-readiness gates.

Slice 3 documents this gate in full: [P-4_gate.md](P-4_gate.md).

## 4. Acceptance

- Capture is opt-in and redacted.
- Export is read-only and chronological.
- No training, no labels, no gate change.
- A test proves capture is off by default.

## 5. Owner decisions

- [ ] D-P4-A: capture only; no training in this phase.
- [ ] D-P4-B: opt-in per tenant and route.
- [ ] D-P4-C: the Phase 13 gate is unchanged.

## 6. Build slices

1. Opt-in capture into the FS-011 store.
2. Read-only chronological export.
3. Documentation of the gate.
