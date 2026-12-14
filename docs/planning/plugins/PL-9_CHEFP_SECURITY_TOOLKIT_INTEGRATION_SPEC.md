# PL-9 — chef-p-security-toolkit — External Integration Specification

**Accepted (2026-12-14, owner) — EXTERNAL repository. Integration = registry listing + install guidance ONLY**; see the Wave 4 entry in `docs/planning/APPROVALS.md`.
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

- **External MIT toolkit**, its own repository and its own `chefp-security` marketplace:
  `https://github.com/yourfavCHEFP/chef-p-security-toolkit`
- **SabiRoute never forks, vendors, copies, or re-hosts it.** No code from it enters this repo.
- SabiRoute's entire integration surface is: (a) listing it in the Phase 50 registry as the
  **recommended security skill**, and (b) publishing the install command:
  `/plugin marketplace add yourfavCHEFP/chef-p-security-toolkit`

## 3. How it plugs in (the registry entry)

Phase 50 registry entry (data, not code) carries: name `chef-p-security-toolkit`, marketplace id
`chefp-security`, repo URL, license `MIT`, install command above, `version` field = upstream
release tag at verification time, `verified_date`, and category `security`.

## 4. Integration rules (binding on any coding agent)

1. **No vendoring:** do not copy files, assets, or text beyond name/URL/install-command facts.
2. **Pin by tag:** the registry records the exact upstream tag verified; updates require re-verification, never auto-follow.
3. **Free forever:** security capability stays free and is never paid. SabiRoute's paid tier must
   never bundle, gate, or take a cut of this skill (open-core rule, D13 PL-9).
4. **No credentials, no network calls** from SabiRoute into the toolkit at runtime — it is an
   agent skill the *user* installs into their IDE/agent; SabiRoute core never invokes it.
5. If the upstream repo moves/disappears, the registry entry is marked stale — never silently repointed.

## 5. Acceptance criteria (for the Phase 50 registry slice)

1. Registry entry exists with pinned tag + verified date. 2. Install command renders correctly in docs/UI.
3. Repo contains zero vendored files from the toolkit (grep/audit proof). 4. Entry states MIT + free-forever.

## 7. Dependencies and delivery sequence

- **Phase 50** registry is the integration point. No phase dependency on the toolkit's own release cycle.

## 8. Definition of Done (applies to this plugin)

- [ ] Registry entry pinned + dated; [ ] install command published; [ ] zero-vendoring audited.

## 9. Master implementation prompt (for the coding agent, once authorised)

> Build ONLY {{PLUGIN}} per this spec and D13 §2. First produce a read-only recon report of the
> existing code paths named in §2. Then implement slice-by-slice, each slice behind the acceptance
> tests in §6. Hard constraints: docs/spec scope first; no new router/bypass; `uv` only; no
> hand-edits to `uv.lock`; no commit/push without owner authorisation. Report: files changed,
> test evidence (pytest/ruff/mypy), and any inconsistency found — flag it, do not silently fix
> architecture, APPROVALS status lines, or phase numbering.

## 10. Owner decision record

- Owner acceptance of the listing itself (APPROVALS sign-off).
- Re-verification cadence for the pinned tag.

## 11. Tier register and agent assignment

| Tier | ID | Slice | Size | Proof gate |
|---|---|---|---:|---|
| T0 | PL9-T0-01 | Confirm external repository, license and release | S | Pinned tag and MIT status recorded |
| T0 | PL9-T0-02 | Define registry entry schema | S | Entry contains no secret or vendored code |
| T1 | PL9-T1-01 | Add registry/listing metadata | S | Install command renders correctly |
| T2 | PL9-T2-01 | Pin exact tag and verification date | S | Updates require re-verification |
| T2 | PL9-T2-02 | Audit zero-vendoring boundary | S | Repository contains no toolkit code/assets |
| T3 | PL9-T3-01 | Document install command and free-forever status | S | Docs and registry agree |

## 12. Registry entry contract

```yaml
name: "chef-p-security-toolkit"
kind: "external_skill"
repo: "yourfavCHEFP/chef-p-security-toolkit"
license: "MIT"
tag: "vX.Y.Z"
verified_at: "2026-12-13"
install_command: "/plugin marketplace add yourfavCHEFP/chef-p-security-toolkit"
free_forever: true
```

## 13. Repository recon

- Confirm registry schema and external-integration conventions.
- Confirm exact upstream repository and release tag.
- Verify license and install command.
- Scan the repository for vendored or referenced toolkit code.
- Confirm no runtime import path exists.

## 14. Parameters and policies

- Pin: exact verified tag.
- Update: re-verification required.
- Execution: user/agent installation only.
- Core runtime: no upstream import or network call.
- Gating: never paid.
- Staleness: mark stale, do not silently repoint.

## 15. Delivery sequence

1. Recon external metadata.
2. Add pinned registry entry.
3. Add install command and license docs.
4. Scan for vendored files.
5. Run registry validation.
6. Document re-verification cadence.

## 16. Definition of Done

Pinned entry, verified date, install command, MIT/free-forever status and zero-vendoring audit.
No implementation or runtime execution is implied.

## 17. Master implementation prompt

Implement only the assigned `PL9-*` Tier ID. Do not clone or vendor upstream code unless explicitly
authorized for read-only external review. Work only on listing metadata and documentation.

## 12. Single-slice agent prompt

Do not clone, vendor or integrate toolkit code. Work only on listing metadata, pinned verification
and installation documentation. Stop after the proof gate.

## Approval block (Wave 4)

Approved by: owner Date: 2026-12-14 Conditions: Listing only, pinned tag v3.1.0, MIT, zero vendoring. Free-forever/marketplace facts are documented in `registry/README.md`; the frozen entry schema gains no new fields.
