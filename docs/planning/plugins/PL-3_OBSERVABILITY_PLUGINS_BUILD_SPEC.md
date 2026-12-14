# PL-3 — Observability Plugins — Build Specification

Status: **Accepted 2026-12-13 (owner) — Tiers T0–T5**; see the PL-3 entry in
`docs/planning/APPROVALS.md`. Build proceeds one tier at a time on the branch
named there.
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


## 2. What this plugin is

The observability export surface: **OpenTelemetry metric/trace export**, **versioned Grafana
dashboard JSON**, and the packaged **`tools/monitor` UI** (already exists: `tools/monitor/server.py`,
`index.html`, `replay.py` — VERIFIED in D13).

## 3. Build parameters

- Export latency, success rate, tokens, and **cost only when calculable — never invent cost** (README rule).
- Grafana dashboards are static JSON, versioned with the repo; no hosted Grafana dependency for OSS.
- Stack: Python exporter; static JSON dashboards; monitor UI stays stdlib/TypeScript.
- OSS: export + dashboards. Cloud: managed history, retention, anomaly alerts (cloud plane, not this plugin's OSS scope).

## 4. Suggested layout

```
tools/monitor/            (exists — package, don't rewrite)
observability/
  otel_exporter.py        (Phase 28 hooks → OTLP)
  grafana/                (dashboard JSON per view: requests, routing decisions, budgets, health)
```

## 5. Security requirements

- Exports carry no API keys, prompts, or response bodies by default; any content-bearing field is opt-in and off by default.
- Exporter failures must never fail a request (fire-and-forget with bounded queue + drop counter).

## 6. Acceptance tests

1. OTel export emits latency/success/tokens for a synthetic request; cost field absent when not calculable.
2. Grafana JSON imports cleanly (validated against Grafana schema in CI fixture).
3. Monitor UI `replay.py` replays a recorded routing decision deterministically.

## 7. Dependencies and delivery sequence

- **Phase 28** (OTel) and **Phase 15** dashboard (PL-7).
- Export surface gates **Phase 53** production-readiness.

## 8. Definition of Done (applies to this plugin)

- [ ] OTLP export tested; [ ] dashboards versioned + import-validated; [ ] no secrets/content in default exports;
- [ ] exporter failure-isolation tested.

## 9. Master implementation prompt (for the coding agent, once authorised)

> Build ONLY {{PLUGIN}} per this spec and D13 §2. First produce a read-only recon report of the
> existing code paths named in §2. Then implement slice-by-slice, each slice behind the acceptance
> tests in §6. Hard constraints: docs/spec scope first; no new router/bypass; `uv` only; no
> hand-edits to `uv.lock`; no commit/push without owner authorisation. Report: files changed,
> test evidence (pytest/ruff/mypy), and any inconsistency found — flag it, do not silently fix
> architecture, APPROVALS status lines, or phase numbering.

## 10. Owner decision record

- Which OTLP signal set is v1 (metrics only vs metrics+traces).
- Cloud retention/alerting ownership (Phase 50/53 specs).

## 11. Tier register and agent assignment

| Tier | ID | Slice | Size | Proof gate |
|---|---|---|---:|---|
| T0 | PL3-T0-01 | Recon existing telemetry and replay surfaces | S | Actual API/event fields are listed |
| T0 | PL3-T0-02 | Freeze exported metric/trace schema | M | No secret or content fields by default |
| T1 | PL3-T1-01 | Export latency/success/tokens | M | Synthetic request emits correct OTLP data |
| T1 | PL3-T1-02 | Implement calculable-only cost field | S | Absent cost never becomes zero or invented |
| T1 | PL3-T1-03 | Package/replay existing monitor | M | Recorded decision reproduces deterministically |
| T2 | PL3-T2-01 | Enforce secret/content exclusion | S | Export fixture scan passes |
| T2 | PL3-T2-02 | Isolate exporter failures | M | Export failure cannot fail a gateway request |
| T3 | PL3-T3-01 | Add versioned Grafana JSON dashboards | M | Dashboard imports in CI fixture |
| T3 | PL3-T3-02 | Document bounded queue/drop behavior | S | Operator-visible drop counter exists |
| T4 | PL3-T4-01 | Integrate routing-decision fields | M | Views match FS-002 evidence |
| T5 | PL3-T5-01 | Load and retention hardening | L | Queue, drop, shutdown and restart behavior pass |

## 12. Single-slice agent prompt

Build one assigned tier item only. Reuse existing observability APIs and gateway state. Do not add
prompts, response bodies or cost fields by default. Do not claim success without a runtime export,
Grafana import or replay result.

## 13. Repository recon before implementation

- Inspect existing telemetry, logging, routing-decision and monitor replay implementations.
- Confirm whether OTel dependencies or hooks already exist.
- Identify every field that is authoritative, estimated or provider-reported.
- Confirm Grafana and monitor consumers.
- Inspect export failure handling and shutdown behavior.

## 14. Export contract

```yaml
metric_event:
  correlation_id: "cor_<id>"
  latency_ms: 0
  success: true
  prompt_tokens: null
  completion_tokens: null
  cost_usd: null
  cost_status: "not_calculable"
  route_decision_id: null
```

No prompts, response bodies or API keys are exported by default. An estimated or missing field
must not be rendered as measured truth.

### T0-02 schema freeze (2026-12-13)

Frozen in `src/sabiroute/monitoring/export_schema.py`:
`EXPORT_SCHEMA_VERSION = 1`, `METRIC_EVENT_FIELDS` (the eight fields above, in
contract order), `SPAN_ATTRIBUTE_NAMES` (the FS-001 M5b span attributes),
and `FORBIDDEN_FIELD_NAMES` (prompt/completion text, messages, content, body,
API key, authorization, credential, secret, caller address, client IP).
`otel.py` now imports the span set from the schema module, so the exporter and
the contract cannot drift. Pinned by `tests/test_pl3_t0_export_schema.py`
(5 tests): exact field tuples, no forbidden name in either set, and
`_attributes` dropping content and credential keys while keeping token counts.

The span set was 13 names at the freeze. T1-01 added `sabiroute.success` (14)
and T1-02 added `sabiroute.cost_status` (15). Additions are additive-only: a
name may be added without a version bump, but removing or renaming one
requires bumping `EXPORT_SCHEMA_VERSION` and recording the change here.

### T1-01 export of latency, success and tokens (2026-12-13)

The span now carries an explicit `sabiroute.success` attribute, derived from
the status in `_attributes` (below 400 is success, so 4xx and 5xx both export
`False`). `sabiroute.failed` stays the 5xx-only marker. Pinned by
`tests/test_pl3_t1_export.py` (2 tests): a synthetic 200 request exports
`success=True`, status 200, prompt/completion/total tokens 3/2/5 and a
non-negative float latency; a synthetic 503 request exports `success=False`,
`failed=True`, a failure category and a latency, with no content fields.

### T1-02 calculable-only cost (2026-12-13)

`sabiroute.cost_status` is derived in `_attributes`: `measured` when the
caller supplied `actual_cost_usd`, `not_calculable` when it did not. An absent
cost is omitted from the span rather than exported as `0`; a measured `0.0`
(a free deployment) stays `0.0` with `measured`. Pinned by
`tests/test_pl3_t1_cost.py` (3 tests): absent, measured, and measured zero.

### T1-03 monitor packaging and decision replay (2026-12-13)

Recon correction: `tools/monitor/replay.py` replays git commits onto a branch;
it does not replay routing decisions, so acceptance test 3's premise was wrong.
The decision replay now lives in `src/sabiroute/monitoring/decision_replay.py`:
`replay_decision(record)` projects a recorded `REQUEST_LOG` entry onto a fixed
field set and `render_decision(record)` renders it with sorted keys, so key
order cannot change the bytes. No clock, no randomness, no process state.

Packaging: `tools/monitor/server.py` no longer hardcodes one user's paths.
`REPO` derives from the file's own location, and `SABIROUTE_REPO`,
`SABIROUTE_MONITOR_WORKTREE` and `SABIROUTE_MONITOR_LOG` override it. Pinned by
`tests/test_pl3_t1_replay.py` (8 tests): repeatability, key-order independence,
ids/counts/status, absent cost, failed decision, no content fields, and both
path-resolution cases.

### T2-01 secret and content exclusion (2026-12-13)

`src/sabiroute/monitoring/export_guard.py` guards values, not just names: a
forbidden field name is a violation, and a credential-shaped string value is a
violation in any field. Violation text names the field only and never repeats
the value. `_attributes` drops a credential-shaped value before the span is
built, so the request path never raises. Pinned by
`tests/test_pl3_t2_export_guard.py` (5 tests): the fixture scan over a span and
a replayed decision is clean, a forbidden name is caught, a planted `sk-live`
value is caught without being echoed, and ordinary values survive.

### T2-02 exporter failure isolation (2026-12-13)

The terminal call site now goes through `_export_otel` in
`src/sabiroute/api/completions.py`, which catches `Exception` and logs, so a
third-party exporter that breaks the protocol cannot turn a successful
completion into a 500. `CancelledError` is a `BaseException` and still
propagates. Pinned by `tests/test_pl3_t2_isolation.py` (3 tests): a raising
exporter leaves a 200 intact, a missing exporter leaves a 200 intact, and a
raising exporter on the error path leaves the 503 intact.

### T3-01 versioned Grafana dashboards (2026-12-14)

Four static dashboards under `observability/grafana/` (`requests`,
`routing-decisions`, `budgets`, `health`), each `schemaVersion` 39,
`version` 1, Tempo datasource variable templated. The exporter emits OTLP
spans (not Prometheus series), so panels query span attributes with
TraceQL metrics queries (`span.sabiroute.*`); the fixture rejects any
Prometheus-style `sabiroute_*` series name and resolves every referenced
field against the frozen span set. No panel carries a forbidden field.
Pinned by `tests/test_pl3_t3_dashboards.py` (17 tests) as the CI import
fixture (the existing pytest step; no separate Grafana binary check).
Adopted from the factory T3-01 line (`cfc3038`, review-r2 closed) during
local takeover. `sabiroute.failed` (set on 5xx spans since FS-001) was
added to the frozen set at the same time.

### T3-02 bounded queue and drop behaviour (2026-12-14)

The OTel export path is synchronous and in-request by design (off by
default, never raises); the bounded queue in this system is the signals
writer (`monitoring/signals_store.py`): capacity-bounded deque, oldest
pending observation dropped and counted (`dropped_observations`) when
full, never blocking the caller. The terminal export call site now also
counts exporter failures: `Metrics.exporter_dropped_total`, served by
`/admin/metrics` and charted by the health dashboard. Pinned by
`tests/test_pl3_t3_drop_counter.py` (3 tests) and
`tests/test_pl3_t5_hardening.py`.

### T4-01 routing-decision fields (2026-12-14)

`sabiroute.route_decision_id` and `sabiroute.selection_reason` added to
the frozen span set (additive-only, schema version unchanged at 1), to
`_attributes` projection, to `_otel_fields` (decision id is the logical
`request_id`, matching FS-002 `logical_request_id`; reason read from the
attempt events), and to `replay_decision` (falls back to `request_id`).
Pinned by `tests/test_pl3_t4_decision_fields.py` (6 tests) plus the
extended T0-02 contract test.

### T5-01 load and retention hardening (2026-12-14)

`tests/test_pl3_t5_hardening.py` (4 tests) proves the signals writer
contract deterministically against an in-process fake Redis: a full queue
drops the oldest pending observation and counts it, `flush` drains to
zero pending, `close` stops the writer and later appends are ignored
without raising, observations survive a simulated restart, and stale
observations fall outside the retention window on load.

## 15. Parameters and policies

- OTLP signal set: owner decision.
- Queue: bounded and isolated from request execution.
- Export failure: drop count and log metric, never request failure.
- Cost: provider-reported or calculable evidence only.
- Retention: existing/Accepted policy only.
- Grafana: versioned static JSON, validated in CI.

## 16. Recommended stack

- Existing Python telemetry/logging and OTel dependencies if present.
- stdlib/static JSON dashboard assets.
- Existing monitor UI.
- pytest and CI schema validation.
- No hosted monitoring dependency in OSS v1.

## 17. Delivery sequence

1. Recon existing state.
2. Freeze event fields.
3. Add synthetic OTLP export.
4. Add exporter isolation.
5. Add Grafana fixture/import validation.
6. Add monitor replay conformance.
7. Add load, shutdown and retention evidence.

## 18. Definition of Done

Requires implementation, unit/integration tests, synthetic or recorded runtime export, dashboard
import/replay proof, secret/content scan, exporter-failure isolation and documentation.

## 19. Master implementation prompt

Implement only the assigned `PL3-*` Tier ID. Recon existing telemetry and replay surfaces before
editing. After approval, implement the smallest slice and run its exact proof gate. Never invent
cost/capability fields or include sensitive content by default. Report exact files, commands,
observed outputs and unresolved signal-set or cloud-retention decisions.
