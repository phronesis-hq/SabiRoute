# SCIE-12 self-host control-plane hooks (phase 75, Wave E)

Gate 6 boundary (AGENDA_SETTLEMENT §6): self-host first; no cloud build in
Waves A–B. The multi-user control plane is a separate later decision gated
behind the single-host build being COMPLETED. Phase 75 therefore builds the
**interface layer only** — Protocols plus self-host no-op implementations in
`src/sabiroute/context_intelligence/control_plane/` — and contains no tenant
ids, no quotas, no organisation/project policy resolution, no multi-tenant
reports, no analytics store and no control-plane admin routes beyond a
read-only status.

## Hook protocols and self-host defaults

| Slot | Protocol | Self-host default | Documented return |
|---|---|---|---|
| `policy_source` | `PolicySource.effective(platform_settings)` | `PlatformDefaultsPolicySource` | a copy of the platform settings; no other policy levels exist |
| `recovery_namespace` | `RecoveryNamespace.namespace_for(scope_id)` | `SingleNamespaceRecovery` | `None` — the single self-host namespace; the existing SCIE-05 store keeps its isolation checks and no extra storage is added |
| `quota_meter` | `QuotaMeter.check(cost)` | `AllowAllQuotaMeter` | `QuotaDecision(allowed=True, reason="self_host_unmetered")`; nothing enforced or stored |
| `analytics_sink` | `AnalyticsSink.record(event)` | `NoOpAnalyticsSink` | `None`; event discarded, no metrics store |
| `audit_trail` | `AuditTrail.append(event)` | `BoundedAuditTrail(256)` | bounded in-memory log for hook wiring only; never persisted |
| `savings_report` | `SavingsReportSource.report(events, prices, ...)` | `SelfHostSavingsReportSource` | read-only per-bucket view over `monitoring/savings_ledger.aggregate_savings`; three buckets separate, never summed (`combined_total: null`), per-bucket `provenance` (`estimate` for routing/compression, `provider_reported` for cache), unknown stays `None` |

## Read-only status route

`GET /internal/control/hooks` (`require_admin_key`): reports which hooks are
wired and whether each is the self-host default. No mutation routes, no
provider calls.

## Deferral record (spec §9 SCIE-12)

Every multi-user control-plane deliverable is **DEFERRED — requires
owner/orch-lead amendment of AGENDA §6 and a later explicit decision**:

| SCIE-12 deliverable | Status |
|---|---|
| tenant-level policy | DEFERRED — requires owner/orch-lead amendment of AGENDA §6 and a later explicit decision |
| organisation/project policy inheritance | DEFERRED — requires owner/orch-lead amendment of AGENDA §6 and a later explicit decision |
| tenant-isolated multi-user recovery storage | DEFERRED — requires owner/orch-lead amendment of AGENDA §6 and a later explicit decision |
| verified multi-tenant savings reports | DEFERRED — requires owner/orch-lead amendment of AGENDA §6 and a later explicit decision |
| provider/model/workload analytics | DEFERRED — requires owner/orch-lead amendment of AGENDA §6 and a later explicit decision |
| usage quotas and retention controls | DEFERRED — requires owner/orch-lead amendment of AGENDA §6 and a later explicit decision |
| admin audit trail for tenant operations | DEFERRED — requires owner/orch-lead amendment of AGENDA §6 and a later explicit decision |

None of these is scheduled in Wave E. The spec §9 SCIE-12 acceptance criteria
(no cross-tenant leakage, estimates vs provider-reported, policy cannot weaken
platform security, deletion/retention enforceable) become prerequisites of
that later decision, not of phase 75.

## Boundary rules

- No module outside `control_plane/` may define or import cloud-only concepts;
  the hook interfaces are the only injection points.
- Each hook is optional at the services that accept it and defaults to the
  no-op (`ControlPlaneHooks()`), so default wiring leaves every request path
  byte-identical (`ContextIntelligenceSettings.enabled=False`, `mode=OBSERVE`).
- No network access, no persistence outside the bounded in-memory audit log,
  deterministic status output.
