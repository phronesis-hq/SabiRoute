# PL-10 — public-apis Skill — External Integration Specification

**Accepted (2026-12-14, owner) — EXTERNAL repository. SabiRoute lists a curated demo-route pack, NEVER the raw catalog**; see the Wave 4 entry in `docs/planning/APPROVALS.md`.
Source of record: `docs/business/D13-plugin-skill-blueprint-and-phase-register.md` §2 (this file
expands that register entry into an agent-buildable spec; D13 remains canonical if they differ).


## 1. Mission and architectural principles

SabiRoute decides, LiteLLM executes. This plugin is a **client or extension of the gateway** —
never a parallel router. It must not bypass authentication, budgets, capability/health
eligibility, or Free Chat allowlists.

Non-negotiables (from D13 §1, fixed tech-stack standard):
- Backend Python `>=3.11,<3.14` only; frontend TypeScript only; Go/Rust only on a measured trigger.
- `uv` only; never hand-edit `uv.lock`.
- Execution only through LiteLLM behind the SabiRoute-owned engine contract (`providers/base.py`).
- PostgreSQL for keys/usage/budgets, Redis for rate buckets/fast state — via SabiRoute, not directly.
- OpenAI-compatible on the wire; Anthropic Messages / Responses arrive in Phase 26.
- Tests: pytest + ruff + mypy clean; health endpoint unchanged.
- Licensing: capability = MIT (router, policy, telemetry, Free Pool); paid only for operation
  (hosted plane, fleet policy, SSO/SCIM, audit export, support).


## 2. What this is (and is not)

- **External MIT skill**: `https://github.com/yourfavCHEFP/public-apis-skill` — never forked or
  vendored into SabiRoute core.
- It is a catalog of no-auth HTTPS endpoints. The raw catalog is **weak-entry dilution** and must
  never be listed as-is in any SabiRoute registry (D13 PL-10).

## 3. Two sanctioned uses

**Internal (available now, no registry listing):** build agents use it to find no-auth HTTPS
endpoints for QuickStart demo routes, D04c load-test traffic, and Free Pool candidate routes —
zero credits, zero keys. Internal use only; nothing is published from this.

**Phase 50 decision point:** list it **only** as a curated **"SabiRoute demo route pack"**:
- Each endpoint **live-verified at pack-build time** and labeled with its verification date.
- Dead/unverifiable endpoints excluded, not annotated.
- The pack is SabiRoute-authored data (endpoint + purpose + verified date) — still no vendored skill files.

## 4. Integration rules (binding)

1. **No vendoring** of the skill or its catalog files into this repo.
2. **Live-verify or exclude:** an endpoint enters the pack only after a successful live check recorded with its date.
3. **Free forever:** this capability is never gated or paid (open-core rule).
4. Demo/Free-Pool candidate endpoints get re-verified on a cadence (dead routes removed) — a stale pack is worse than none.
5. No endpoint requiring a key/credit is ever presented as "no-auth".

## 5. Acceptance criteria

1. Internal-use note in agent docs (this file serves). 2. (Phase 50) Demo pack: every entry live-verified + dated.
3. Zero vendored files (audit proof). 4. Removal process documented and tested once.

## 7. Dependencies and delivery sequence

- Internal use: none. Phase 50 decision point: registry listing as demo-route pack only.

## 8. Definition of Done (applies to this plugin)

- [ ] Live-verification script/procedure defined; [ ] pack entries all dated; [ ] zero-vendoring audited.

## 9. Master implementation prompt (for the coding agent, once authorised)

> Build ONLY {{PLUGIN}} per this spec and D13 §2. First produce a read-only recon report of the
> existing code paths named in §2. Then implement slice-by-slice, each slice behind the acceptance
> tests in §6. Hard constraints: docs/spec scope first; no new router/bypass; `uv` only; no
> hand-edits to `uv.lock`; no commit/push without owner authorisation. Report: files changed,
> test evidence (pytest/ruff/mypy), and any inconsistency found — flag it, do not silently fix
> architecture, APPROVALS status lines, or phase numbering.

## 10. Owner decision record

- Owner acceptance of the Phase 50 listing + re-verification cadence.
- Which endpoints make the first curated pack (QuickStart needs first).

## 11. Tier register and agent assignment

| Tier | ID | Slice | Size | Proof gate |
|---|---|---|---:|---|
| T0 | PL10-T0-01 | Confirm external repository/license boundary | S | No vendor/copy boundary is violated |
| T0 | PL10-T0-02 | Define live-verification and dated-pack contract | M | Every entry requires source, date and result |
| T1 | PL10-T1-01 | Internal no-auth endpoint discovery use | S | Agent process uses only live/no-key endpoints |
| T1 | PL10-T1-02 | Curated demo pack schema | M | Raw catalog cannot be listed |
| T2 | PL10-T2-01 | Live-verification procedure | M | Verified endpoint produces recorded evidence |
| T2 | PL10-T2-02 | Dead/stale endpoint removal | S | Stale entry is removed or disclosed |
| T3 | PL10-T3-01 | Phase 50 registry listing | M | Curated pack only; no raw catalog |
| T4 | PL10-T4-01 | Re-verification cadence and automation | M | Evidence remains current |
| T5 | PL10-T5-01 | Removal/rollback hardening | S | Invalid entry cannot survive revalidation — **shipped (Wave 4):** `test_pl10_t5_01_invalid_entry_cannot_survive_revalidation` |

## 12. Curated pack contract

```yaml
name: "sabiroute-demo-routes"
kind: "curated_demo_pack"
schema_version: 1
entries:
  - endpoint: "https://..."
    purpose: "QuickStart"
    requires_auth: false
    live_verified_at: "2026-12-13"
    verification_result: "200"
```

## 13. Repository recon

- Confirm external skill boundary and license.
- Confirm no raw catalog is vendored.
- Inspect demo/free-pool candidate conventions.
- Locate live-verification tooling, if any.
- Confirm registry schema and removal policy.

## 14. Parameters and policies

- Verification: live and dated.
- Credentials: none.
- Removal: stale or unreachable entries are removed.
- Raw catalog: never published.
- Cadence: explicit and owner-approved.
- Free: never paid-gated.

## 15. Delivery sequence

1. Recon external skill and repository conventions.
2. Define pack and verification contract.
3. Add one live-verified reference entry.
4. Add exclusion/removal tests.
5. Add registry listing only after Phase 50 approval.
6. Add re-verification cadence.

## 16. Definition of Done

All entries live-verified and dated, raw catalog absent, removal process tested and registry
metadata approved. No live provider key or credit is required.

## 17. Master implementation prompt

Implement only the assigned `PL10-*` Tier ID. Never vendor or publish the raw catalog. Internal
discovery is read-only. Curated publication requires live evidence and an Accepted Phase 50 scope.

## 12. Single-slice agent prompt

Do not vendor the skill or raw catalog. Internal use may discover no-auth endpoints, but publication
requires live verification and a dated SabiRoute-authored pack. Stop after the proof gate.

## Approval block (Wave 4)

Approved by: owner Date: 2026-12-14 Conditions: Curated, live-verified, dated pack only. Re-verification cadence (180 days, aligned with the registry stale window) and the removal procedure are documented in `registry/README.md`.
