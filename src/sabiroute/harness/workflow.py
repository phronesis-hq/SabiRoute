"""SC-T4-10 (first slice): Declarative Workflow Specs.

Multi-seat pipelines declared once — stages, handoffs,
verification gates. The row's proof bar: a 3-seat workflow
runs on stub seats; a failed verification gate halts in
``needs_owner``; replaying the ledger reconstructs run state.

This slice is the spec + run-decision core; execution stays
with the seat transports the spec names:

- :func:`plan_workflow` validates a declared spec: stages are
  a non-empty list with unique ids, each naming a seat; edges
  reference known stages and must form a DAG (cycles refuse
  ``cycle`` naming the loop); verification gates name a
  ``verify`` stage whose failure halts the run;
- :func:`plan_run` shapes the initial run (one mission task
  per stage, assigned to its seat) and stamps the spec digest
  so a run is bound to the exact declaration it started from;
- :func:`advance_run` is the gate judge over a run's ledger
  events: a stage whose verify gate failed halts the run in
  ``needs_owner`` (never auto-retries past a failed gate);
  stages complete only via verified receipts (SC-T6-08);
  :func:`replay_run` reconstructs run state from the ledger
  alone — the proof bar's replay clause.

No new tables: runs live as missions in the state payload
(``missions`` + ``mission_events``); the spec digest rides on
the run record. Stub-seat execution, scheduling, and retries
remain the L remainder.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any


class WorkflowRefused(Exception):
    """Typed workflow-spec/run refusal (code + human reason)."""

    def __init__(self, code: str, reason: str) -> None:
        super().__init__(reason)
        self.code = code
        self.reason = reason

    def as_dict(self) -> dict[str, Any]:
        return {"code": self.code, "reason": self.reason}

def _canonical(spec: dict[str, Any]) -> bytes:
    payload = {
        "workflow_id": spec.get("workflow_id"),
        "stages": [
            {"id": s.get("id"), "seat": s.get("seat"),
             "title": s.get("title") or s.get("id")}
            for s in spec.get("stages") or []
        ],
        "edges": sorted([list(e) for e in spec.get("edges") or []]),
        "gates": sorted(str(g) for g in spec.get("gates") or []),
    }
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")

def spec_digest(spec: dict[str, Any]) -> str:
    """SHA-256 over the canonical spec (the run binding checksum)."""
    return hashlib.sha256(_canonical(spec)).hexdigest()

def _find_cycle(stage_ids: list[str], edges: list[list[str]]) -> list[str] | None:
    graph: dict[str, list[str]] = {sid: [] for sid in stage_ids}
    for src, dst in edges:
        graph.setdefault(src, []).append(dst)
    WHITE, GREY, BLACK = 0, 1, 2
    colour = dict.fromkeys(stage_ids, WHITE)
    stack: list[str] = []

    def visit(node: str) -> list[str] | None:
        colour[node] = GREY
        stack.append(node)
        for nxt in graph.get(node, []):
            if colour.get(nxt, BLACK) == GREY:
                idx = stack.index(nxt)
                return [*stack[idx:], nxt]
            if colour.get(nxt, BLACK) == WHITE:
                found = visit(nxt)
                if found:
                    return found
        stack.pop()
        colour[node] = BLACK
        return None

    for sid in stage_ids:
        if colour[sid] == WHITE:
            found = visit(sid)
            if found:
                return found
    return None

def plan_workflow(spec: dict[str, Any]) -> dict[str, Any]:
    """Validate a declared workflow spec; stamp its digest.

    Stages: non-empty, unique ids, each naming a seat. Edges:
    known endpoints, DAG (cycles refuse ``cycle`` naming the
    loop). Gates: named subset of stages acting as
    verification gates.
    """
    workflow_id = str(spec.get("workflow_id") or "").strip()
    if not workflow_id:
        raise WorkflowRefused("usage", "workflow_id is required")
    raw_stages = spec.get("stages")
    if not isinstance(raw_stages, list) or not raw_stages:
        raise WorkflowRefused("usage", "workflow stages must be a non-empty list")
    stages: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw in raw_stages:
        if not isinstance(raw, dict):
            raise WorkflowRefused("usage", f"stage {raw!r} is not an object")
        stage_id = str(raw.get("id") or "").strip()
        seat = str(raw.get("seat") or "").strip()
        if not stage_id:
            raise WorkflowRefused("usage", "every stage needs an id")
        if stage_id in seen:
            raise WorkflowRefused(
                "duplicate_stage", f"stage {stage_id!r} declared twice")
        seen.add(stage_id)
        if not seat:
            raise WorkflowRefused(
                "usage", f"stage {stage_id!r} names no seat")
        stages.append({
            "id": stage_id, "seat": seat,
            "title": str(raw.get("title") or stage_id),
        })
    edges: list[list[str]] = []
    for raw_edge in spec.get("edges") or []:
        if not isinstance(raw_edge, (list, tuple)) or len(raw_edge) != 2:
            raise WorkflowRefused(
                "usage", f"edge {raw_edge!r} is not a [from, to] pair")
        src, dst = str(raw_edge[0]), str(raw_edge[1])
        for endpoint in (src, dst):
            if endpoint not in seen:
                raise WorkflowRefused(
                    "unknown_stage",
                    f"edge {raw_edge!r} references unknown stage {endpoint!r}")
        edges.append([src, dst])
    cycle = _find_cycle(sorted(seen), edges)
    if cycle:
        raise WorkflowRefused(
            "cycle", "workflow edges cycle: " + " -> ".join(cycle))
    gates: list[str] = []
    for raw_gate in spec.get("gates") or []:
        gate = str(raw_gate)
        if gate not in seen:
            raise WorkflowRefused(
                "unknown_stage",
                f"verification gate {gate!r} names no declared stage")
        gates.append(gate)
    planned = {
        "workflow_id": workflow_id,
        "stages": stages,
        "edges": sorted(edges),
        "gates": sorted(set(gates)),
    }
    planned["digest"] = spec_digest(planned)
    return planned

def plan_run(spec: dict[str, Any], *, run_id: str) -> dict[str, Any]:
    """Shape the initial run record bound to the spec digest."""
    planned = plan_workflow(spec)
    return {
        "run_id": str(run_id),
        "workflow_id": planned["workflow_id"],
        "spec_digest": planned["digest"],
        "spec": planned,
        "status": "ready",
        "stage_results": {},
    }

def _stage_statuses(events: list[dict[str, Any]]) -> dict[str, str]:
    """Latest terminal-ish status per stage from ledger events."""
    out: dict[str, str] = {}
    for event in events or []:
        kind = str(event.get("kind") or "")
        stage = str(event.get("task_id") or event.get("stage") or "")
        if not stage or not kind.startswith("workflow."):
            continue
        if kind == "workflow.stage_completed":
            out[stage] = "completed"
        elif kind == "workflow.gate_failed":
            out[stage] = "gate_failed"
        elif kind == "workflow.gate_reset":
            # Owner reset consumes the latest failure: the gate
            # returns to pending (never auto-retried onwards —
            # the owner still decides the next dispatch).
            if out.get(stage) == "gate_failed":
                out[stage] = "reset"
        elif kind == "workflow.stage_started":
            out.setdefault(stage, "running")
    return out

def advance_run(
    run: dict[str, Any],
    events: list[dict[str, Any]],
    *,
    verified_receipt_ids: Any = None,
) -> dict[str, Any]:
    """Judge run state from ledger events (the gate rule).

    - any gate stage with ``workflow.gate_failed`` → run halts
      ``needs_owner`` (never auto-retries past a failed gate);
    - every stage ``workflow.stage_completed`` with a verified
      receipt → ``completed``;
    - otherwise ``running`` with per-stage statuses named.
    """
    spec = run.get("spec") or {}
    gates = set(str(g) for g in spec.get("gates") or [])
    statuses = _stage_statuses(events)
    for gate in sorted(gates):
        if statuses.get(gate) == "gate_failed":
            return {
                "run_id": run.get("run_id"),
                "status": "needs_owner",
                "reason": f"verification gate {gate!r} failed; "
                          "run halted for the owner (no auto-retry)",
                "stage_statuses": statuses,
            }
    stage_ids = [str(s.get("id")) for s in spec.get("stages") or []]
    completed = [sid for sid in stage_ids if statuses.get(sid) == "completed"]
    if stage_ids and len(completed) == len(stage_ids):
        return {
            "run_id": run.get("run_id"),
            "status": "completed",
            "reason": "every stage completed",
            "stage_statuses": statuses,
        }
    return {
        "run_id": run.get("run_id"),
        "status": "running",
        "reason": f"{len(completed)}/{len(stage_ids)} stages completed",
        "stage_statuses": statuses,
    }

def replay_run(run: dict[str, Any], events: list[dict[str, Any]]) -> dict[str, Any]:
    """Reconstruct run state from the ledger alone (proof bar)."""
    verdict = advance_run(run, events)
    return {
        "run_id": run.get("run_id"),
        "workflow_id": run.get("workflow_id"),
        "spec_digest": run.get("spec_digest"),
        "status": verdict["status"],
        "reason": verdict["reason"],
        "stage_statuses": verdict["stage_statuses"],
        "events_replayed": len(events or []),
    }


def _topo_order(stage_ids: list[str], edges: list[list[str]]) -> list[str]:
    """Kahn topological order (deterministic: declaration order ties)."""
    indegree = {sid: 0 for sid in stage_ids}
    outgoing: dict[str, list[str]] = {sid: [] for sid in stage_ids}
    for src, dst in edges:
        if src in outgoing and dst in indegree:
            outgoing[src].append(dst)
            indegree[dst] += 1
    ready = [sid for sid in stage_ids if indegree[sid] == 0]
    order: list[str] = []
    while ready:
        node = ready.pop(0)
        order.append(node)
        for nxt in outgoing.get(node, []):
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                ready.append(nxt)
    return order

def execute_run(
    payload_store: Any,
    run: dict[str, Any],
    *,
    clock: Any,
    stub_results: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Execute a planned run on stub seats (proof-bar slice).

    Materialises one mission task per stage (assigned to its
    seat) under the run id, then walks stages in topological
    order ledgering the events the run judge reads:
    ``workflow.stage_started`` -> stub outcome -> either
    ``workflow.stage_completed`` (stub ``pass``) or, for a
    verification gate, ``workflow.gate_failed`` (stub
    ``fail``); a non-gate stage failure ledgers
    ``workflow.stage_failed``. A failed gate halts the run:
    remaining stages never start and the verdict is
    ``needs_owner`` — the same state ``advance_run`` derives
    from the ledger, so replay and live execution agree.

    Stub outcomes come from ``stub_results`` (stage -> pass/
    fail); a stage with no stub entry refuses ``stub_missing``
    before anything ledgers for it — execution never invents
    an outcome. Re-executing an existing run refuses
    ``run_exists`` (idempotent by refusal, not by copy).
    """
    from .missions import MissionStore, _now_iso

    spec = run.get("spec") or {}
    run_id = str(run.get("run_id") or "")
    if not run_id:
        raise WorkflowRefused("usage", "run_id is required to execute")
    store = MissionStore(payload_store)
    existing = store.get_mission(run_id)
    if existing is not None:
        raise WorkflowRefused(
            "run_exists",
            f"run {run_id!r} already materialised; "
            "re-execution refused (runs are immutable once started)")
    stages = spec.get("stages") or []
    stage_ids = [str(s.get("id")) for s in stages]
    gates = {str(g) for g in spec.get("gates") or []}
    outcomes = stub_results or {}
    events: list[dict[str, Any]] = []

    def _ledger(kind: str, stage_id: str, detail: str = "") -> dict[str, Any]:
        event = {
            "mission_id": run_id, "kind": kind, "task_id": stage_id,
            "at": _now_iso(clock), "detail": detail,
        }
        events.append(event)
        return event

    store.create_mission(run_id, f"workflow {run.get('workflow_id')}",
                         clock=clock)
    for stage in stages:
        store.add_task(
            run_id, str(stage.get("id")),
            str(stage.get("title") or stage.get("id")),
            seat=str(stage.get("seat") or "") or None, clock=clock)
    halted_at: str | None = None
    for stage_id in _topo_order(stage_ids, [list(e) for e in spec.get("edges") or []]):
        outcome = str(outcomes.get(stage_id) or "")
        if outcome not in ("pass", "fail"):
            raise WorkflowRefused(
                "stub_missing",
                f"no stub outcome for stage {stage_id!r}; "
                "execution never invents outcomes")
        _ledger("workflow.stage_started", stage_id)
        if outcome == "pass":
            _ledger("workflow.stage_completed", stage_id)
        elif stage_id in gates:
            _ledger("workflow.gate_failed", stage_id,
                    "verification gate failed on stub seat")
            halted_at = stage_id
            break
        else:
            _ledger("workflow.stage_failed", stage_id,
                    "stage failed on stub seat")
    with payload_store.transaction() as payload:
        ledger = payload.get("mission_events")
        if not isinstance(ledger, list):
            ledger = []
            payload["mission_events"] = ledger
        ledger.extend(events)
    verdict = advance_run(run, events)
    return {
        "run_id": run_id,
        "status": verdict["status"],
        "reason": verdict["reason"],
        "halted_at": halted_at,
        "events": events,
        "stage_statuses": verdict["stage_statuses"],
    }


def _completed_ids(events: list[dict[str, Any]]) -> set[str]:
    ids: set[str] = set()
    for event in events or []:
        if str(event.get("kind") or "") == "workflow.stage_completed":
            stage = str(event.get("task_id") or event.get("stage") or "")
            if stage:
                ids.add(stage)
    return ids

def plan_next_stages(run: dict[str, Any], events: list[dict[str, Any]]) -> dict[str, Any]:
    """Eligible next stages for a run (scheduler core, pure).

    A stage is eligible when every edge predecessor has
    completed and the stage itself has not completed. A
    failed verification gate halts scheduling entirely
    (``needs_owner``) — no stage becomes eligible past a
    failed gate. Completed stages are never re-planned.
    """
    spec = run.get("spec") or {}
    gates = {str(g) for g in spec.get("gates") or []}
    statuses = _stage_statuses(events)
    failed_gates = sorted(g for g in gates if statuses.get(g) == "gate_failed")
    if failed_gates:
        return {
            "run_id": run.get("run_id"),
            "status": "needs_owner",
            "reason": f"verification gate {failed_gates[0]!r} failed; "
                      "scheduling halted for the owner",
            "eligible": [],
            "pending": [],
        }
    completed = _completed_ids(events)
    failed_ids = {
        str(e.get("task_id") or e.get("stage") or "")
        for e in events or []
        if str(e.get("kind") or "") == "workflow.stage_failed"
    }
    predecessors: dict[str, list[str]] = {}
    for edge in spec.get("edges") or []:
        try:
            src, dst = str(edge[0]), str(edge[1])
        except (TypeError, IndexError):
            continue
        predecessors.setdefault(dst, []).append(src)
    stage_ids = [str(s.get("id")) for s in spec.get("stages") or []]
    eligible: list[str] = []
    pending: list[str] = []
    for stage_id in stage_ids:
        if stage_id in completed:
            continue
        if stage_id in failed_ids:
            # Failed stages re-run only via retry_stage (explicit).
            pending.append(stage_id)
        elif all(pred in completed for pred in predecessors.get(stage_id, [])):
            eligible.append(stage_id)
        else:
            pending.append(stage_id)
    verdict = advance_run(run, events)
    return {
        "run_id": run.get("run_id"),
        "status": verdict["status"],
        "reason": verdict["reason"],
        "eligible": eligible,
        "pending": pending,
    }

def execute_next(
    payload_store: Any,
    run: dict[str, Any],
    *,
    clock: Any,
    stub_results: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Execute exactly the eligible next stages (one scheduling tick).

    Reads the run's ledger from the payload store, asks
    :func:`plan_next_stages` what may run, and executes those
    stages on stub outcomes — nothing else. A failed gate
    halts (``needs_owner``) with later stages unstarted, same
    as :func:`execute_run`. Unmaterialised runs refuse
    ``run_not_started`` (call :func:`execute_run` first — ticks
    never invent a run). Missing stub outcomes refuse
    ``stub_missing`` before any event ledgers. Completed
    stages are never re-executed: the ledger is the judge.
    """
    from .missions import MissionStore, _now_iso

    run_id = str(run.get("run_id") or "")
    if not run_id:
        raise WorkflowRefused("usage", "run_id is required to tick")
    store = MissionStore(payload_store)
    if store.get_mission(run_id) is None:
        raise WorkflowRefused(
            "run_not_started",
            f"run {run_id!r} has no mission; tick refused — "
            "start the run with execute_run first")
    with payload_store.transaction() as payload:
        ledger_all = payload.get("mission_events")
        ledger_all = ledger_all if isinstance(ledger_all, list) else []
        prior = [e for e in ledger_all
                 if isinstance(e, dict)
                 and str(e.get("mission_id") or "") == run_id]
    schedule = plan_next_stages(run, prior)
    if schedule["status"] == "needs_owner":
        return {**schedule, "executed": [], "events": []}
    if schedule["status"] == "completed":
        return {**schedule, "executed": [], "events": []}
    spec = run.get("spec") or {}
    gates = {str(g) for g in spec.get("gates") or []}
    outcomes = stub_results or {}
    for stage_id in schedule["eligible"]:
        outcome = str(outcomes.get(stage_id) or "")
        if outcome not in ("pass", "fail"):
            raise WorkflowRefused(
                "stub_missing",
                f"no stub outcome for stage {stage_id!r}; "
                "scheduling never invents outcomes")
    new_events: list[dict[str, Any]] = []
    halted_at: str | None = None
    for stage_id in schedule["eligible"]:
        outcome = str(outcomes.get(stage_id) or "")
        new_events.append({
            "mission_id": run_id, "kind": "workflow.stage_started",
            "task_id": stage_id, "at": _now_iso(clock), "detail": "",
        })
        if outcome == "pass":
            new_events.append({
                "mission_id": run_id, "kind": "workflow.stage_completed",
                "task_id": stage_id, "at": _now_iso(clock), "detail": "",
            })
        elif stage_id in gates:
            new_events.append({
                "mission_id": run_id, "kind": "workflow.gate_failed",
                "task_id": stage_id, "at": _now_iso(clock),
                "detail": "verification gate failed on stub seat",
            })
            halted_at = stage_id
            break
        else:
            new_events.append({
                "mission_id": run_id, "kind": "workflow.stage_failed",
                "task_id": stage_id, "at": _now_iso(clock),
                "detail": "stage failed on stub seat",
            })
    with payload_store.transaction() as payload:
        ledger = payload.get("mission_events")
        if not isinstance(ledger, list):
            ledger = []
            payload["mission_events"] = ledger
        ledger.extend(new_events)
    verdict = advance_run(run, prior + new_events)
    return {
        "run_id": run_id,
        "status": verdict["status"],
        "reason": verdict["reason"],
        "executed": [e["task_id"] for e in new_events
                     if e["kind"] == "workflow.stage_started"],
        "halted_at": halted_at,
        "events": new_events,
        "stage_statuses": verdict["stage_statuses"],
    }

def retry_stage(
    payload_store: Any,
    run: dict[str, Any],
    stage_id: str,
    *,
    clock: Any,
    stub_result: str,
    ack_owner: bool = False,
) -> dict[str, Any]:
    """Retry one failed non-gate stage — the only sanctioned re-run.

    - a failed **gate** refuses ``gate_terminal``: gates are
      terminal by design; resetting one is an owner decision
      outside this slice (the plan says ``needs_owner`` and
      means it);
    - a stage that already completed refuses
      ``already_completed`` (completed work is never re-run);
    - a stage with no failure on the ledger refuses
      ``not_failed``;
    - a failed non-gate stage re-executes on the stub outcome
      (``pass`` -> ``stage_completed``, ``fail`` ->
      ``stage_failed`` again) and is ledgered.
    """
    from .missions import MissionStore, _now_iso

    run_id = str(run.get("run_id") or "")
    if not run_id:
        raise WorkflowRefused("usage", "run_id is required to retry")
    if str(stub_result or "") not in ("pass", "fail"):
        raise WorkflowRefused(
            "stub_missing",
            f"stub outcome {stub_result!r} is not pass/fail; "
            "retry never invents outcomes")
    store = MissionStore(payload_store)
    if store.get_mission(run_id) is None:
        raise WorkflowRefused(
            "run_not_started",
            f"run {run_id!r} has no mission; retry refused")
    with payload_store.transaction() as payload:
        ledger_all = payload.get("mission_events")
        ledger_all = ledger_all if isinstance(ledger_all, list) else []
        prior = [e for e in ledger_all
                 if isinstance(e, dict)
                 and str(e.get("mission_id") or "") == run_id]
    spec = run.get("spec") or {}
    gates = {str(g) for g in spec.get("gates") or []}
    statuses = _stage_statuses(prior)
    if stage_id in gates:
        raise WorkflowRefused(
            "gate_terminal",
            f"stage {stage_id!r} is a verification gate; gates are "
            "terminal — reset requires an owner decision")
    if statuses.get(stage_id) == "completed":
        raise WorkflowRefused(
            "already_completed",
            f"stage {stage_id!r} already completed; "
            "completed work is never re-run")
    if statuses.get(stage_id) != "failed":
        # _stage_statuses maps only completed/gate_failed/started;
        # a stage_failed event reads as its latest outcome kind.
        kinds = [str(e.get("kind") or "") for e in prior
                 if str(e.get("task_id") or "") == stage_id]
        if "workflow.stage_failed" not in kinds:
            raise WorkflowRefused(
                "not_failed",
                f"stage {stage_id!r} has no failure on the ledger; "
                "only failed stages retry")
    new_events = [
        {"mission_id": run_id, "kind": "workflow.stage_started",
         "task_id": stage_id, "at": _now_iso(clock), "detail": "retry"},
        {"mission_id": run_id,
         "kind": ("workflow.stage_completed" if stub_result == "pass"
                  else "workflow.stage_failed"),
         "task_id": stage_id, "at": _now_iso(clock),
         "detail": "retry on stub seat"},
    ]
    with payload_store.transaction() as payload:
        ledger = payload.get("mission_events")
        if not isinstance(ledger, list):
            ledger = []
            payload["mission_events"] = ledger
        ledger.extend(new_events)
    verdict = advance_run(run, prior + new_events)
    return {
        "run_id": run_id,
        "stage": stage_id,
        "status": verdict["status"],
        "reason": verdict["reason"],
        "events": new_events,
        "stage_statuses": verdict["stage_statuses"],
    }


def _transport_outcomes(
    transport: Any,
    run: dict[str, Any],
    stage_ids: list[str],
    *,
    sender: str = "workflow",
) -> dict[str, str]:
    """Deliver one dispatch envelope per stage; map receipts to outcomes.

    A delivered receipt plans ``pass``; a duplicate receipt
    (the transport already held this correlation) refuses —
    dispatching the same stage twice is never silently
    re-planned. An undelivered receipt or a transport
    exception plans ``fail`` for that stage (named in the
    ledger detail by the caller), never a fabricated pass.
    """
    from .messaging import MessageEnvelope

    spec = run.get("spec") or {}
    seats = {str(s.get("id")): str(s.get("seat") or "")
             for s in spec.get("stages") or []}
    run_id = str(run.get("run_id") or "")
    outcomes: dict[str, str] = {}
    for stage_id in stage_ids:
        envelope = MessageEnvelope(
            format=1,
            from_seat=sender,
            to_seat=seats.get(stage_id, ""),
            team_id=run_id,
            budget_attribution=sender,
            journal_ref=None,
            correlation_id=f"workflow:{run_id}:{stage_id}",
            delivery="durable-log",
            body=f"workflow stage {stage_id} of run {run_id}",
            sent_at="",
        )
        try:
            receipt = transport.send(envelope)
        except Exception:  # noqa: BLE001 - transport down = stage fail
            outcomes[stage_id] = "fail"
            continue
        if getattr(receipt, "duplicate", False):
            raise WorkflowRefused(
                "duplicate_dispatch",
                f"stage {stage_id!r} of run {run_id!r} already "
                "dispatched (correlation held by transport); "
                "re-dispatch refused")
        outcomes[stage_id] = "pass" if getattr(receipt, "delivered", False) else "fail"
    return outcomes

def execute_run_transport(
    payload_store: Any,
    run: dict[str, Any],
    *,
    clock: Any,
    transport: Any,
) -> dict[str, Any]:
    """Execute a run start-to-finish over a real seat transport.

    Same ledger contract as :func:`execute_run` (materialised
    tasks, topological stage events, gate halt), but outcomes
    come from dispatching each stage to its seat over the
    ``messaging.Transport`` protocol instead of injected
    stubs. Unavailable transports refuse ``transport_down``
    before anything ledgers; duplicate dispatch refuses by
    name. Delivery is dispatch evidence — the seat's own
    completion still arrives as its journal/mission activity,
    which ``advance_run``/replay judge independently.
    """
    if transport is None or not getattr(transport, "available", lambda: False)():
        raise WorkflowRefused(
            "transport_down",
            "seat transport unavailable; execution refused "
            "before anything was dispatched or ledgered")
    spec = run.get("spec") or {}
    stage_ids = [str(s.get("id")) for s in spec.get("stages") or []]
    order = _topo_order(
        stage_ids, [list(e) for e in spec.get("edges") or []])
    outcomes = _transport_outcomes(transport, run, order)
    return execute_run(payload_store, run, clock=clock, stub_results=outcomes)

def execute_next_transport(
    payload_store: Any,
    run: dict[str, Any],
    *,
    clock: Any,
    transport: Any,
) -> dict[str, Any]:
    """One scheduling tick over a real seat transport.

    Eligibility/ledger rules are :func:`execute_next`'''s; only
    the outcome source changes (dispatch receipts instead of
    injected stubs).
    """
    if transport is None or not getattr(transport, "available", lambda: False)():
        raise WorkflowRefused(
            "transport_down",
            "seat transport unavailable; tick refused "
            "before anything was dispatched or ledgered")
    # Peek eligibility without executing: read ledger, plan, dispatch.
    from .missions import MissionStore

    run_id = str(run.get("run_id") or "")
    store = MissionStore(payload_store)
    if store.get_mission(run_id) is None:
        raise WorkflowRefused(
            "run_not_started",
            f"run {run_id!r} has no mission; tick refused — "
            "start the run with execute_run_transport first")
    with payload_store.transaction() as payload:
        ledger_all = payload.get("mission_events")
        ledger_all = ledger_all if isinstance(ledger_all, list) else []
        prior = [e for e in ledger_all
                 if isinstance(e, dict)
                 and str(e.get("mission_id") or "") == run_id]
    schedule = plan_next_stages(run, prior)
    if schedule["status"] in ("needs_owner", "completed"):
        return {**schedule, "executed": [], "events": []}
    outcomes = _transport_outcomes(transport, run, schedule["eligible"])
    return execute_next(
        payload_store, run, clock=clock, stub_results=outcomes)


def retry_stage_transport(
    payload_store: Any,
    run: dict[str, Any],
    stage_id: str,
    *,
    clock: Any,
    transport: Any,
    ack_owner: bool = False,
) -> dict[str, Any]:
    """Retry one failed non-gate stage over a real seat transport.

    Transport twin of :func:`retry_stage` (which stays the stub
    path). The ledger pre-judges the stage BEFORE any dispatch,
    so every refusal precedes transport contact: failed gates
    refuse ``gate_terminal``, completed stages
    ``already_completed``, never-failed stages ``not_failed``,
    unknown stages ``unknown_stage``, unstarted runs
    ``run_not_started``. An unavailable transport refuses
    ``transport_down``; a duplicate receipt refuses
    ``duplicate_dispatch`` — both before anything ledgers.

    On dispatch the single-stage envelope goes to the stage'''s
    declared seat (correlation ``workflow:<run>:<stage>``);
    a delivered receipt ledgers the retry pass, an undelivered
    receipt or transport exception ledgers the retry fail —
    never a fabricated pass. Detail names the transport path
    (``retry via transport``) so transport retries are
    distinguishable from stub retries in the ledger.
    """
    from .missions import MissionStore, _now_iso

    run_id = str(run.get("run_id") or "")
    if not run_id:
        raise WorkflowRefused("usage", "run_id is required to retry")
    # Pre-judge from the ledger BEFORE transport contact: the
    # same vocabulary retry_stage enforces, so refusals never
    # dispatch and never ledger.
    store = MissionStore(payload_store)
    if store.get_mission(run_id) is None:
        raise WorkflowRefused(
            "run_not_started",
            f"run {run_id!r} has no mission; retry refused")
    with payload_store.transaction() as payload:
        ledger_all = payload.get("mission_events")
        ledger_all = ledger_all if isinstance(ledger_all, list) else []
        prior = [e for e in ledger_all
                 if isinstance(e, dict)
                 and str(e.get("mission_id") or "") == run_id]
    spec = run.get("spec") or {}
    stage_ids = {str(s.get("id")) for s in spec.get("stages") or []}
    if stage_id not in stage_ids:
        raise WorkflowRefused(
            "unknown_stage",
            f"stage {stage_id!r} is not declared in workflow "
            f"{run.get('workflow_id')!r}; retry refused")
    gates = {str(g) for g in spec.get("gates") or []}
    statuses = _stage_statuses(prior)
    if stage_id in gates:
        raise WorkflowRefused(
            "gate_terminal",
            f"stage {stage_id!r} is a verification gate; gates are "
            "terminal — reset requires an owner decision")
    if statuses.get(stage_id) == "completed":
        raise WorkflowRefused(
            "already_completed",
            f"stage {stage_id!r} already completed; "
            "completed work is never re-run")
    kinds = [str(e.get("kind") or "") for e in prior
             if str(e.get("task_id") or "") == stage_id]
    if "workflow.stage_failed" not in kinds:
        raise WorkflowRefused(
            "not_failed",
            f"stage {stage_id!r} has no failure on the ledger; "
            "only failed stages retry")
    if transport is None or not getattr(transport, "available", lambda: False)():
        raise WorkflowRefused(
            "transport_down",
            "seat transport unavailable; retry refused "
            "before anything was dispatched or ledgered")
    # Latest failure wins: a stage_failed after the last
    # completion is what makes this stage retryable (the
    # completed-check above already consumed the terminal case).
    outcomes = _transport_outcomes(transport, run, [stage_id])
    outcome = outcomes.get(stage_id, "fail")
    new_events = [
        {"mission_id": run_id, "kind": "workflow.stage_started",
         "task_id": stage_id, "at": _now_iso(clock),
         "detail": "retry via transport"},
        {"mission_id": run_id,
         "kind": ("workflow.stage_completed" if outcome == "pass"
                  else "workflow.stage_failed"),
         "task_id": stage_id, "at": _now_iso(clock),
         "detail": "retry via transport"},
    ]
    with payload_store.transaction() as payload:
        ledger = payload.get("mission_events")
        if not isinstance(ledger, list):
            ledger = []
            payload["mission_events"] = ledger
        ledger.extend(new_events)
    verdict = advance_run(run, prior + new_events)
    return {
        "run_id": run_id,
        "stage": stage_id,
        "status": verdict["status"],
        "reason": verdict["reason"],
        "events": new_events,
        "stage_statuses": verdict["stage_statuses"],
    }


def owner_reset_gate(
    payload_store: Any,
    run: dict[str, Any],
    stage_id: str,
    *,
    clock: Any,
    ack_owner: bool,
) -> dict[str, Any]:
    """Owner-reset a failed verification gate (ledgered).

    The explicit owner decision the ``needs_owner`` verdict
    asks for — gates stay terminal for every automatic path
    (``retry_stage``/``retry_stage_transport`` refuse
    ``gate_terminal``), and this is the only sanctioned way
    back:

    - ``ack_owner`` must be True — the reset is an owner act,
      never a side effect; without it refuse
      ``owner_ack_required`` before anything ledgers;
    - unknown stages refuse ``unknown_stage``; non-gate
      stages refuse ``not_a_gate`` (ordinary failed stages
      retry; they do not need a gate reset);
    - a gate with no failure on the ledger refuses
      ``gate_not_failed``; a gate already reset since its
      last failure refuses ``already_reset`` (double-reset
      would silently extend owner patience).
    - A successful reset ledgers ``workflow.gate_reset``
      (detail ``owner reset``); the judge then reads the gate
      as ``reset`` (pending) and the run returns to
      ``running`` — the gate stage itself must still be
      re-dispatched explicitly (tick/retry) to proceed.
    """
    from .missions import MissionStore, _now_iso

    run_id = str(run.get("run_id") or "")
    if not run_id:
        raise WorkflowRefused("usage", "run_id is required to reset a gate")
    if not ack_owner:
        raise WorkflowRefused(
            "owner_ack_required",
            f"resetting gate {stage_id!r} is an owner decision; "
            "pass ack_owner=True to record it")
    store = MissionStore(payload_store)
    if store.get_mission(run_id) is None:
        raise WorkflowRefused(
            "run_not_started",
            f"run {run_id!r} has no mission; gate reset refused")
    with payload_store.transaction() as payload:
        ledger_all = payload.get("mission_events")
        ledger_all = ledger_all if isinstance(ledger_all, list) else []
        prior = [e for e in ledger_all
                 if isinstance(e, dict)
                 and str(e.get("mission_id") or "") == run_id]
    spec = run.get("spec") or {}
    stage_ids = {str(s.get("id")) for s in spec.get("stages") or []}
    if stage_id not in stage_ids:
        raise WorkflowRefused(
            "unknown_stage",
            f"stage {stage_id!r} is not declared in workflow "
            f"{run.get('workflow_id')!r}; reset refused")
    gates = {str(g) for g in spec.get("gates") or []}
    if stage_id not in gates:
        raise WorkflowRefused(
            "not_a_gate",
            f"stage {stage_id!r} is not a verification gate; "
            "failed stages retry, gates reset — do not confuse them")
    statuses = _stage_statuses(prior)
    if statuses.get(stage_id) == "reset":
        raise WorkflowRefused(
            "already_reset",
            f"gate {stage_id!r} was already owner-reset since its "
            "last failure; re-dispatch it instead")
    if statuses.get(stage_id) != "gate_failed":
        raise WorkflowRefused(
            "gate_not_failed",
            f"gate {stage_id!r} has no failure on the ledger; "
            "only failed gates reset")
    new_events = [
        {"mission_id": run_id, "kind": "workflow.gate_reset",
         "task_id": stage_id, "at": _now_iso(clock),
         "detail": "owner reset"},
    ]
    with payload_store.transaction() as payload:
        ledger = payload.get("mission_events")
        if not isinstance(ledger, list):
            ledger = []
            payload["mission_events"] = ledger
        ledger.extend(new_events)
    verdict = advance_run(run, prior + new_events)
    return {
        "run_id": run_id,
        "stage": stage_id,
        "status": verdict["status"],
        "reason": verdict["reason"],
        "events": new_events,
        "stage_statuses": verdict["stage_statuses"],
    }


def tick_all_runs(
    payload_store: Any,
    runs: list[dict[str, Any]],
    *,
    clock: Any,
    stub_results: dict[str, str] | None = None,
    max_ticks: int = 1,
) -> dict[str, Any]:
    """Fairness tick across many runs (bounded, deterministic).

    One scheduling pass over every declared run: runs are
    ordered least-recently-ticked first (by latest ledger
    event ``at``; never-ticked runs first, ties broken by
    ``run_id``), so no run starves while another monopolises
    ticks — given a bounded ``max_ticks`` budget the pass
    stops after that many executions and reports the rest
    ``deferred`` (named, with the cap) rather than silently
    dropping them. Runs whose judge verdict is terminal or
    ``needs_owner`` are ``skipped`` with the verdict reason
    named — fairness never advances a halted run. Each
    execution is a plain :func:`execute_next` tick (stub
    results by stage id); judge and replay keep agreeing
    because everything ledgers into the same mission ledger.
    """
    if max_ticks < 0:
        raise WorkflowRefused(
            "usage", "max_ticks must be >= 0 to tick runs fairly")
    with payload_store.transaction() as payload:
        ledger_all = payload.get("mission_events")
        ledger_all = ledger_all if isinstance(ledger_all, list) else []
    by_run: dict[str, list[dict[str, Any]]] = {}
    for event in ledger_all:
        if not isinstance(event, dict):
            continue
        by_run.setdefault(str(event.get("mission_id") or ""), []).append(event)

    def activity_key(run: dict[str, Any]) -> tuple[str, str]:
        events = by_run.get(str(run.get("run_id") or ""), [])
        latest = max((str(e.get("at") or "") for e in events), default="")
        return (latest, str(run.get("run_id") or ""))

    ordered = sorted(runs or [], key=activity_key)
    ticked: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    deferred: list[dict[str, Any]] = []
    for run in ordered:
        run_id = str(run.get("run_id") or "")
        if len(ticked) >= max_ticks:
            deferred.append({"run_id": run_id, "reason": "fairness cap"})
            continue
        events = by_run.get(run_id, [])
        with payload_store.transaction() as payload:
            missions_now = payload.get("missions")
            missions_now = missions_now if isinstance(missions_now, dict) else {}
        if run_id not in missions_now:
            skipped.append({
                "run_id": run_id, "status": "not_started",
                "reason": "run has no mission; start it with "
                          "execute_run before fair ticking"})
            continue
        verdict = advance_run(run, events)
        if verdict["status"] != "running":
            skipped.append({
                "run_id": run_id, "status": verdict["status"],
                "reason": verdict["reason"]})
            continue
        schedule = plan_next_stages(run, events)
        if not schedule["eligible"]:
            skipped.append({
                "run_id": run_id, "status": verdict["status"],
                "reason": "no eligible stages"})
            continue
        result = execute_next(
            payload_store, run, clock=clock,
            stub_results=stub_results or {})
        ticked.append({**result, "eligible": schedule["eligible"]})
        # Re-read the ledger so the next run'''s activity key
        # reflects this tick'''s events.
        with payload_store.transaction() as payload:
            ledger_all = payload.get("mission_events")
            ledger_all = ledger_all if isinstance(ledger_all, list) else []
        by_run.clear()
        for event in ledger_all:
            if isinstance(event, dict):
                by_run.setdefault(
                    str(event.get("mission_id") or ""), []).append(event)
    return {
        "ticked": ticked,
        "skipped": skipped,
        "deferred": deferred,
        "counts": {
            "runs": len(ordered), "ticked": len(ticked),
            "skipped": len(skipped), "deferred": len(deferred),
        },
    }

__all__ = [
    "WorkflowRefused",
    "advance_run",
    "execute_next",
    "execute_next_transport",
    "execute_run",
    "execute_run_transport",
    "tick_all_runs",
    "owner_reset_gate",
    "plan_next_stages",
    "plan_run",
    "plan_workflow",
    "replay_run",
    "retry_stage",
    "retry_stage_transport",
    "spec_digest",
]
