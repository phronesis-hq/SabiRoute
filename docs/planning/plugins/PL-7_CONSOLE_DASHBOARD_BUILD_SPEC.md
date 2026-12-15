# PL-7 — Console / Phase 15 Dashboard — Build Specification

Status: **Accepted (2026-12-14, owner) — Phase 15; Wave 4 hardening (PL7-T5-01 boundary)**; see the Wave 4 entry in `docs/planning/APPROVALS.md`. This spec records the contract and adds no backend scope.
this contract shipped as the Phase 15 console; residual Wave 4 hardening is gated per the APPROVALS entry above.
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


## 2. What this is

The operator dashboard: requests, routing decisions, budgets, health. **The owner is building
this now** and presents builds for verdicts under the §5 review framework in D13.

## 3. Build parameters

- Stack: **TypeScript frontend** against the existing observability API (see PL-3).
- **No new backend surface without a functional spec (FS)** — frontend-only unless an FS says otherwise.
- Human-facing verdict protocol (D13 §5): present build → checklist verdict (correctness, boundary, security, no invented cost/capability claims) → fix or accept. Nothing ships on a vibe.

## 4. Suggested layout

```
web/console/ (TS) — views: requests list/detail, routing-decision record, budgets, provider/model health
```

## 5. Security requirements

- Console is an admin surface: full gateway auth required; no unauthenticated mode shipped.
- No secrets rendered (keys shown masked only); no prompt/response bodies unless the observability API already exposes them under policy.

## 6. Acceptance tests

1. Each view renders from the existing observability API with no new endpoints. 2. Health view matches `/health` truth.
3. Routing-decision view shows the FS-002 decision record fields verbatim. 4. Unauthenticated access denied everywhere.

## 7. Dependencies and delivery sequence

- Depends on Phase 15 observability API; feeds **PL-3** dashboards and **Phase 53** readiness gate.

## 8. Definition of Done (applies to this plugin)

- [ ] Verdict checklist (§5, D13) applied per build; [ ] frontend-only boundary held;
- [ ] no secrets in UI; [ ] pytest/ruff/mypy + TS checks clean.

## 9. Master implementation prompt (for the coding agent, once authorised)

> Build ONLY {{PLUGIN}} per this spec and D13 §2. First produce a read-only recon report of the
> existing code paths named in §2. Then implement slice-by-slice, each slice behind the acceptance
> tests in §6. Hard constraints: docs/spec scope first; no new router/bypass; `uv` only; no
> hand-edits to `uv.lock`; no commit/push without owner authorisation. Report: files changed,
> test evidence (pytest/ruff/mypy), and any inconsistency found — flag it, do not silently fix
> architecture, APPROVALS status lines, or phase numbering.

## 10. Owner decision record

- Which views are v1 vs fast-follow.
- Verdict sign-off owner per view (owner presents; Strategy seat verdicts).

## 11. Tier register and agent assignment

| Tier | ID | Slice | Size | Proof gate |
|---|---|---|---:|---|
| T0 | PL7-T0-01 | Recon existing dashboard/API/telemetry sources | S | Each view has a single gateway/observability source |
| T0 | PL7-T0-02 | Freeze truth and truth-state labels | M | Missing/unknown/estimated/provider-reported distinctions are explicit |
| T1 | PL7-T1-01 | Requests list/detail view | M | Existing API contract tests pass |
| T1 | PL7-T1-02 | Routing decision view | M | FS-002 record fields render without recomputation |
| T1 | PL7-T1-03 | Budget view | M | Stored ledger data matches API |
| T1 | PL7-T1-04 | Health view | M | `/health` truth and cooldown state agree |
| T2 | PL7-T2-01 | Admin authentication gate | M | Unauthenticated access is denied |
| T2 | PL7-T2-02 | Secret/redaction UI rules | S | No unmasked keys or forbidden response bodies |
| T3 | PL7-T3-01 | Package dashboard frontend | M | Frontend-only build is reproducible |
| T4 | PL7-T4-01 | Grafana/monitor interoperability | M | Dashboards share evidence semantics |
| T5 | PL7-T5-01 | Responsive/failure/loading hardening | M | Unknown API state is honest — **shipped (Wave 4):** `tests/test_pl7_t5_honesty.py` |

## 11a. PL7-T5-01 shipped state (Wave 4)

The honesty behaviour was already implemented in `web/dashboard/dashboard.js`
(cold-start/unobserved renders `label: "unknown"`, never `"up"`; failed reads
render the unreachable panel, never a stale healthy value; not-yet-loaded is
copy-distinct from loaded-empty; responsive breakpoints at 900px/640px).
PL7-T5-01 ships as **pins, not a rebuild**: `tests/test_pl7_t5_honesty.py`
(`test_pl7_t5_01_*`) asserts the six source facts in A15 style —
cold-start guard order and fallthrough in `stateOf`, `mapCounts` null
serving/attention with no health answer, the `buildUnreachable` copy and
stale-live wiring, drawer loading-vs-empty copy, and the 900px/640px/
reduced-motion CSS rules. Each fact was break-and-restored during authoring
(test red, then byte-identical restore).

Honest limit: these are source-fact guards, **not browser-executed tests**
(no browser runs in the authoring sandbox — Chrome SIGABRTs; same limitation
`tests/test_console_v41_acceptance_a15.py` documents, with a manual checklist
in `test_pl7_t5_01_manual_checklist_is_documented`).

## 12. Verdict and implementation sequence

Present one view at a time using SHIP / SHIP-WITH-FIXES / BLOCK. Do not add a backend surface
without an Accepted FS. No aggregate is treated as truth if the underlying request record is absent.

## 13. Repository recon before implementation

- Inspect existing dashboard framework and route files.
- Enumerate existing observability API schemas.
- Confirm auth and masked-key behavior.
- Confirm routing-decision, budget and health truth sources.
- Reconcile dashboard state against gateway APIs.

## 14. UI data contract

```yaml
view:
  source_api: "/admin/..."
  fields:
    - name: "health"
      source_field: "health.status"
      truth_state: "authoritative"
  unauthenticated: "deny"
  prompt_or_response_body: false
```

Unknown, estimated and provider-reported values must not become decorative green or complete states.

## 15. Parameters and policies

- Auth: full admin authentication.
- Views: existing APIs only unless an Accepted FS adds endpoints.
- Secrets: masked or absent.
- Content: absent unless existing API policy allows it.
- Refresh: existing transport; no parallel state.
- Verdict: SHIP, SHIP-WITH-FIXES or BLOCK.

## 16. Recommended stack

- Existing dashboard TypeScript/frontend conventions.
- Existing observability APIs.
- Existing contract-test tooling.
- No backend or second datastore for a frontend-only slice.

## 17. Delivery sequence

1. Recon API and truth sources.
2. Implement one view.
3. Add contract tests.
4. Add auth/redaction tests.
5. Present verdict.
6. Fix or accept one view at a time.

## 18. Definition of Done

Requires backend contract tests, frontend build/tests, auth denial, truth-state verification,
no secret/content leakage and owner verdict evidence.

## 19. Master implementation prompt

Implement only the assigned `PL7-*` view or tier item. Reuse existing APIs and dashboard patterns.
Do not add backend state or a second truth source. Present exact evidence and corrections. Stop after
the owner verdict gate or implementation proof gate.
## Approval block (Wave 4)

Approved by: owner Date: 2026-12-14 Conditions: Wave 4 only: PL7-T5-01 responsive/failure/loading honesty over the existing admin APIs. No second truth source and no unauthenticated surface.
