"""SC-T3-05 (checkpoints slice): execution checkpoints + idempotent ops.

The recovery row depends on *execution checkpoints* and
*idempotent operation records*: a resumed seat must be able to
prove "this operation already applied at journal seq N" so it
never double-applies work after an interruption — without
losing ownership (leases, SC-T4-05) or safety (unknown evidence
never reads as applied).

This slice is the checkpoint/operation core over the existing
seams:

- Journal records carry ``op_id`` + ``operation`` fields
  (``Journal.record`` assigns ``seq``; callers stamp the op);
- :func:`plan_checkpoint` shapes a checkpoint record binding
  (seat, mission, task, op_id, journal seq, payload digest);
- :func:`scan_operations` folds a journal into an operation
  index: ``applied`` (op_id → latest seq), ``duplicates``
  (op_ids seen more than once — the double-apply attempts a
  resumed seat must skip), and ``unsequenced`` (records with no
  seq — claimed position is refused, never invented);
- :func:`plan_apply` is the idempotency gate: an op already
  applied refuses ``already_applied`` naming the seq (skip,
  don't re-run); a fresh op plans ``apply``; malformed op ids
  refuse ``bad_op_id``;
- :func:`record_checkpoint` appends the checkpoint journal
  record through the mission-store transaction seam ledgering
  ``checkpoint.recorded`` — re-recording the same op refuses
  ``already_applied`` instead of appending a copy.

No new tables: checkpoints live as journal records + ledger
events over the existing payload. Process restart stays with
the supervisor (first slice owns the decision; this slice owns
the "already done" proof).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from typing import Any


class CheckpointRefused(Exception):
    """Typed checkpoint refusal (code + human reason)."""

    def __init__(self, code: str, reason: str) -> None:
        super().__init__(reason)
        self.code = code
        self.reason = reason

    def as_dict(self) -> dict[str, Any]:
        return {"code": self.code, "reason": self.reason}

def _digest(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

def _valid_op_id(op_id: Any) -> str:
    text = str(op_id or "").strip()
    if not text or any(ch.isspace() for ch in text):
        raise CheckpointRefused(
            "bad_op_id",
            f"operation id {op_id!r} is empty or contains whitespace; "
            "idempotent operations need a stable, exact id")
    return text

def plan_checkpoint(
    *,
    seat: str,
    mission_id: str,
    task_id: str,
    op_id: str,
    seq: int,
    payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Shape a checkpoint record binding an applied operation.

    ``seq`` is the journal sequence the operation landed at —
    the fact a resumed seat checks before re-applying.
    """
    op = _valid_op_id(op_id)
    if not isinstance(seq, int) or isinstance(seq, bool) or seq < 1:
        raise CheckpointRefused(
            "bad_seq",
            f"journal seq {seq!r} is not a positive integer; "
            "positions are never invented")
    body = {
        "seat": str(seat or ""),
        "mission_id": str(mission_id or ""),
        "task_id": str(task_id or ""),
        "op_id": op,
        "seq": seq,
        "payload_digest": _digest(payload or {}),
    }
    return {**body, "checkpoint_id": _digest(body)}

def scan_operations(records: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Fold journal records into an operation index (pure).

    - ``applied``: op_id → latest seq it landed at;
    - ``duplicates``: op_ids recorded more than once, with all
      their seqs (double-apply attempts a resumed seat skips);
    - ``unsequenced``: count of op-bearing records with no
      usable seq — their position is unknown, never assumed.
    """
    applied: dict[str, int] = {}
    sightings: dict[str, list[int]] = {}
    unsequenced = 0
    for record in records or []:
        if not isinstance(record, dict):
            continue
        op_id = str(record.get("op_id") or "").strip()
        if not op_id:
            continue
        seq = record.get("seq")
        if not isinstance(seq, int) or isinstance(seq, bool):
            unsequenced += 1
            continue
        sightings.setdefault(op_id, []).append(seq)
        if seq > applied.get(op_id, 0):
            applied[op_id] = seq
    duplicates = {
        op_id: sorted(seqs)
        for op_id, seqs in sorted(sightings.items()) if len(seqs) > 1
    }
    return {
        "applied": applied,
        "duplicates": duplicates,
        "unsequenced": unsequenced,
        "operations": len(applied),
    }

def plan_apply(op_id: str, index: dict[str, Any]) -> dict[str, Any]:
    """Idempotency gate: already-applied ops refuse by name."""
    op = _valid_op_id(op_id)
    applied = index.get("applied") if isinstance(index, dict) else None
    if isinstance(applied, dict) and op in applied:
        return {
            "action": "skip",
            "op_id": op,
            "seq": applied[op],
            "reason": f"operation {op!r} already applied at journal "
                      f"seq {applied[op]}; refusing to double-apply",
        }
    return {"action": "apply", "op_id": op, "seq": None,
            "reason": f"operation {op!r} not yet applied"}

def record_checkpoint(
    payload_store: Any,
    checkpoint: dict[str, Any],
    *,
    clock: Any,
) -> dict[str, Any]:
    """Ledger a checkpoint through the mission transaction seam.

    Re-recording the same op refuses ``already_applied`` naming
    the first seq — the ledger never carries a copy.
    """
    from .missions import MissionStore, _now_iso

    op_id = _valid_op_id(checkpoint.get("op_id"))
    with payload_store.transaction() as payload:
        events = payload.get("mission_events")
        if not isinstance(events, list):
            events = []
            payload["mission_events"] = events
        for event in events:
            if (isinstance(event, dict)
                    and event.get("kind") == "checkpoint.recorded"
                    and str(event.get("detail") or "").startswith(f"op_id={op_id} ")):
                raise CheckpointRefused(
                    "already_applied",
                    f"operation {op_id!r} already checkpointed; "
                    "re-recording refused (idempotent operations "
                    "record once)")
        stamp = _now_iso(clock)
        events.append({
            "mission_id": str(checkpoint.get("mission_id") or ""),
            "kind": "checkpoint.recorded",
            "task_id": str(checkpoint.get("task_id") or ""),
            "at": stamp,
            "detail": f"op_id={op_id} seat={checkpoint.get('seat')} "
                      f"seq={checkpoint.get('seq')} "
                      f"checkpoint_id={checkpoint.get('checkpoint_id')}",
        })
        # Touch the mission store seam so payload shape stays canonical.
        _ = MissionStore(payload_store)
    return {**checkpoint, "recorded_at": stamp}

__all__ = [
    "CheckpointRefused",
    "plan_apply",
    "plan_checkpoint",
    "record_checkpoint",
    "scan_operations",
]
