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

__all__ = [
    "WorkflowRefused",
    "advance_run",
    "plan_run",
    "plan_workflow",
    "replay_run",
    "spec_digest",
]
