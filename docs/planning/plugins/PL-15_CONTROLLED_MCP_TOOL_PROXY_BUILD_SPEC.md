# PL-15 — Controlled MCP Tool Proxy — Build Specification

**Document type:** Architecture proposal and agent build instruction\
**Status:** Accepted parameters (2026-12-13, owner) — ADR-003 threat model adopted; Tier 0; **Accepted (2026-12-14, owner) — all tiers complete (Wave 1)**\
**Canonical candidate source:** `ADDITIONAL_PLUGIN_CANDIDATES.md`\
**Suggested placement:** tool-call firewall or SabiCrew policy plane\
**Kind:** Security proxy

## 1. Mission

Control MCP tool calls made by coding agents. It authorizes, redacts, executes, audits and
terminates external tool work while preserving SabiRoute as the model-routing authority.

## 2. Non-negotiable boundaries

- Deny by default.
- Policy decisions are server-side and independently rechecked before execution.
- No agent or UI prompt is a security boundary.
- No direct provider routing.
- Reuse SabiCrew/SabiRoute policy identities; do not create a parallel permission model.
- Unknown approval or policy state fails closed for protected actions.
- No raw secret or prompt/response body in audit output unless an explicit Accepted spec allows it.
- External side effects require reconciliation semantics.

## 3. Reconnaissance

Read:

- harness-plane policy and seat specifications
- MCP and tool-call implementations
- `src/sabiroute/security/auth.py`
- `src/sabiroute/security/budgets.py`
- existing approval/permission work
- phase 40 parked tool-call firewall context

Stop if there is no Accepted threat model or FS.

## 4. Tier 0 — Threat model and contract

| ID | Item | Size | Proof gate |
|---|---|---:|---|
| PL15-T0-01 | Define assets and threat actors | L | Accepted threat model |
| PL15-T0-02 | Define tool-call request contract | M | Schema and transition rules pass |
| PL15-T0-03 | Define approval scope and expiry | M | Exact-action and exact-resource rules pass |

Request:

```yaml
tool_call:
  call_id: "tcl_<ulid>"
  principal_id: "seat:<id>"
  server: "filesystem"
  tool: "write_file"
  arguments_hash: "sha256:..."
  argument_summary:
    path: "/approved/project/file"
  risk: "high"
  status: "pending"
```

## 5. Tier 1 — Policy and allowlisting

| ID | Item | Size | Proof gate |
|---|---|---:|---|
| PL15-T1-01 | Server allowlist | M | Unknown server is denied |
| PL15-T1-02 | Tool allow/deny rules | M | Policy matrix passes |
| PL15-T1-03 | Argument validation/redaction | M | Sensitive fields never reach logs |
| PL15-T1-04 | Per-seat budget/time limit | M | Limit exceeded denies execution |

## 6. Tier 2 — Approval and execution

| ID | Item | Size | Proof gate |
|---|---|---:|---|
| PL15-T2-01 | Approval request lifecycle | M | Expiry and invalidation pass |
| PL15-T2-02 | Material-change reauthorization | M | Changed payload invalidates approval |
| PL15-T2-03 | Pre-execution policy recheck | S | Race/state changes are denied safely |
| PL15-T2-04 | Timeout and cancellation | M | External operation cannot outlive policy |

## 7. Tier 3 — Observability and recovery

| ID | Item | Size | Proof gate |
|---|---|---:|---|
| PL15-T3-01 | Audit event record | M | All allow/deny/execute outcomes are durable |
| PL15-T3-02 | Side-effect reconciliation | L | Unknown outcome is reconciled or escalated |
| PL15-T3-03 | Dry-run and deny modes | S | No side effect occurs |

## 8. Tier 4 — Ecosystem

| ID | Item | Size | Proof gate |
|---|---|---:|---|
| PL15-T4-01 | MCP stdio/HTTP interoperability | L | Reference MCP client passes |
| PL15-T4-02 | SabiCrew seat integration | L | Seat identity and policy are inherited |
| PL15-T4-03 | PL-1 boundary | M | Chat/model/usage tools are not confused with tool proxy |

## 9. Tier 5 — Hardening

| ID | Item | Size | Proof gate |
|---|---|---:|---|
| PL15-T5-01 | Prompt-injection resistance | L | Injected arguments cannot expand scope |
| PL15-T5-02 | Isolation backend decision | L | Threat model determines host/container separation |
| PL15-T5-03 | Incident and emergency-stop behavior | M | Stop prevents future execution |

## 10. Acceptance tests

- Denied tool call never executes.
- Approval cannot authorize a changed or different resource.
- Expired or unavailable policy fails closed.
- Secrets are absent from arguments and audit logs.
- Unknown side-effect state is reconciled rather than blindly retried.
- Emergency stop prevents new calls.

## 11. Owner decisions

- Accepted FS and threat model.
- Supported MCP transports.
- Whether approval belongs in existing dashboard or a dedicated surface.
- Sandbox/host isolation level.

## 12. Tool-call lifecycle

`Submitted → Policy Checked → Approval if required → Executing → Unknown/Completed/Failed → Audited`

Protected tools never execute if policy or approval state is unavailable. Material argument
changes invalidate approval. Execution is bounded and side-effect reconciliation precedes retry.

## 13. Parameters and policies

- Action scope: exact server/tool/resource/action.
- Approval expiry: owner decision.
- Budgets: existing seat/key policy.
- Argument redaction: deny unknown sensitive fields.
- Network/filesystem: explicit allowlist.
- Retry: idempotency and reconciliation required.
- Audit: actor, reason, result and payload hash.

## 14. Recommended stack

- Existing Python MCP/proxy and policy/runtime abstractions.
- Existing SabiCrew seat identity and SabiRoute budgets.
- Existing audit/event storage.
- Existing dashboard transport if approval UI is approved.
- Threat-model-selected sandbox backend.

## 15. Delivery sequence

1. Stop until threat model and FS are Accepted.
2. Recon MCP, policy and seat abstractions.
3. Freeze tool-call contract.
4. Implement allowlist and deny behavior.
5. Implement approval and recheck.
6. Implement execution/audit/reconciliation.
7. Add isolation and emergency-stop evidence.

## 16. Definition of Done

Requires threat model, Accepted FS, policy matrix, exact-scope approval, fail-closed behavior,
redaction, audit, reconciliation, runtime MCP evidence and no privilege bypass.

## 17. Master implementation prompt

Do not implement until a threat model and Accepted FS exist. When assigned, implement only the
named `PL15-*` Tier ID. Reuse existing seat/policy/audit abstractions and perform no model routing.
Add negative/security tests and reconciliation. Report exact evidence and stop after proof.

## Approval block — parameters accepted 2026-12-13

Approved by: SabiRoute owner Date: 2026-12-13.

- **Threat model:** ADR-003's threat model
  (`docs/planning/harness-plane/ADR-003_tool_call_firewall.md`, Accepted
  2026-12-08) is accepted as PL-15's threat model. **Parameters:** deny by
  default; same allow/deny vocabulary as TBR-07; fail closed when policy,
  audit write, or server resolution fails; audit durable and content-free
  (arguments never stored); one controlled MCP proxy per seat, opt-in per
  project; tool-call audit retention 30 days.
- **Scope:** Tier 0 only (PL15-T0-01..03). PL-15 remains a D13 register
  mapping onto Phase 40 / ADR-003 — no new phase, no second permission
  model, no duplicate proxy. Closure work is limited to ADR-003's own
  gaps: durable `tool_call_audit` sink, seat-up `mcp_unproxied` wiring,
  `policy_unavailable` path.
- **Not authorized:** Tiers 1–5, any scope beyond ADR-003, new transports,
  approval UI, sandbox backend. Each needs its own acceptance entry in
  `docs/planning/APPROVALS.md`.

Approved by: SabiRoute owner / Date: 2026-12-14 / Conditions: PL-15 controlled MCP tool proxy accepted in full under the ADR-003 threat model: deny-by-default, fail-closed, content-free audit; all tiers built and merged (Wave 1); any new transport remains gated behind separate acceptance.
