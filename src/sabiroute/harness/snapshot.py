"""SC-T3-06: team snapshot / restore-point (this host only).

A point-in-time undo of a whole team on this host, distinct from
SC-T3-02 bundle export (portable archives for another machine):
a snapshot captures the team's slice of the supervisor state
payload — seat rows, missions/tasks, leases — plus the canonical
``ps`` view at capture time, sealed with a sha256 over the
canonical JSON so tampering is detectable.

- **snapshot** records the payload slice under a name.
- **restore** puts the captured slice back: rows for the project
  replace the live ones (seats added since the snapshot are removed
  from the roster; seats removed since are reinstated as rows),
  missions/leases revert. Live processes are never touched — a
  restored row whose seat is not running shows its captured status,
  and the operator brings it up deliberately (``seat up``). Restore
  appends ``team.snapshot.restored`` ledger events instead of
  rewinding history, so the audit trail stays append-only.
- **restore-check** compares the live roster against the snapshot:
  identical ⇒ exit 0; drift ⇒ non-zero naming every drifted seat
  field, added/missing seat, and mission/lease difference.

This module is the pure core over plain dicts (payload slices and
``ps`` rows). The CLI reads/writes the store transaction and the
snapshot files under ``snapshots/<name>.json`` in the state dir.
"""

from __future__ import annotations

import copy
import hashlib
import json
from typing import Any

SNAPSHOT_FORMAT = 1

#: ``ps`` fields that are live evidence, not team state: two captures
#: of the same team differ here whenever the clock moves (or a
#: process exits, flipping the telemetry-inferred readiness), so
#: they never count as drift. The durable truth restore-check
#: compares is the row identity + config fields + ``status``.
VOLATILE_PS_FIELDS = frozenset(
    {
        "uptime_s",
        "last_activity",
        "state",
        "attention",
        "isolation_detected",
        "isolation_evidence",
    }
)


class SnapshotRefused(Exception):
    """Typed refusal for snapshot operations."""

    def __init__(self, code: str, reason: str) -> None:
        super().__init__(reason)
        self.code = code
        self.reason = reason

    def as_dict(self) -> dict[str, Any]:
        return {"code": self.code, "reason": self.reason}


def _canonical(payload: Any) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)


def digest_of(payload: Any) -> str:
    """sha256 over the canonical JSON of a payload mapping."""
    return hashlib.sha256(_canonical(payload).encode("utf-8")).hexdigest()


def capture(
    payload: Any,
    *,
    name: str,
    project: str,
    ps_rows: Any,
    taken_at: str,
) -> dict[str, Any]:
    """Build a snapshot document from a store payload slice.

    Rows are filtered to ``project``; missions/leases are captured
    whole (they carry their own ids and live beside the rows in the
    same payload — there is no per-project missions table).
    """
    if not name:
        raise SnapshotRefused("usage", "snapshot name is required")
    rows = (payload or {}).get("rows") or {}
    project_rows = {
        seat: copy.deepcopy(raw)
        for seat, raw in rows.items()
        if isinstance(raw, dict) and raw.get("project") == project
    }
    doc: dict[str, Any] = {
        "format": SNAPSHOT_FORMAT,
        "kind": "sabiroute-team-snapshot",
        "name": name,
        "project": project,
        "taken_at": taken_at,
        "rows": project_rows,
        "missions": copy.deepcopy((payload or {}).get("missions") or {}),
        "leases": copy.deepcopy((payload or {}).get("leases") or {}),
        "ps": [copy.deepcopy(r) for r in (ps_rows or [])],
    }
    doc["digest"] = digest_of(
        {k: v for k, v in doc.items() if k != "digest"}
    )
    return doc


def verify(doc: Any) -> dict[str, Any]:
    """Validate shape + digest; returns the document or refuses."""
    if not isinstance(doc, dict):
        raise SnapshotRefused("snapshot_invalid", "snapshot is not a JSON object")
    if doc.get("format") != SNAPSHOT_FORMAT:
        raise SnapshotRefused(
            "snapshot_invalid",
            f"unsupported snapshot format {doc.get('format')!r}",
        )
    if doc.get("kind") != "sabiroute-team-snapshot":
        raise SnapshotRefused(
            "snapshot_invalid",
            f"snapshot kind {doc.get('kind')!r} is not a team snapshot",
        )
    sealed = doc.get("digest")
    body = {k: v for k, v in doc.items() if k != "digest"}
    if not isinstance(sealed, str) or digest_of(body) != sealed:
        raise SnapshotRefused(
            "snapshot_digest_mismatch",
            "snapshot digest does not match its contents "
            "(tampered or truncated file)",
        )
    for key in ("rows", "missions", "leases"):
        if not isinstance(doc.get(key), dict):
            raise SnapshotRefused(
                "snapshot_invalid", f"snapshot {key} is missing or not an object"
            )
    return doc


def canonical_ps(rows: Any) -> list[dict[str, Any]]:
    """``ps`` rows minus volatile fields, sorted by seat name."""
    out = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        out.append(
            {k: v for k, v in row.items() if k not in VOLATILE_PS_FIELDS}
        )
    out.sort(key=lambda r: str(r.get("name") or ""))
    return out


def _seat_drifts(expected: dict[str, Any], actual: dict[str, Any]) -> list[str]:
    drifts: list[str] = []
    name = str(actual.get("name") or expected.get("name") or "?")
    for key in sorted(set(expected) | set(actual)):
        if key in VOLATILE_PS_FIELDS:
            continue
        if expected.get(key) != actual.get(key):
            drifts.append(
                f"seat {name!r} field {key!r}: "
                f"snapshot={expected.get(key)!r} live={actual.get(key)!r}"
            )
    return drifts


def diff_against(doc: dict[str, Any], *, live_ps: Any, live_payload: Any) -> dict[str, Any]:
    """Compare a snapshot against live state; name every drift.

    Compares the canonical ``ps`` view (volatile fields excluded),
    the missions table, and the leases table. Returns
    ``{"clean": bool, "drifts": [...]}``.
    """
    drifts: list[str] = []
    snap_by_name = {str(r.get("name")): r for r in canonical_ps(doc.get("ps"))}
    live_by_name = {str(r.get("name")): r for r in canonical_ps(live_ps)}
    for name in sorted(set(snap_by_name) | set(live_by_name)):
        if name not in live_by_name:
            drifts.append(f"seat {name!r} missing from live roster (in snapshot)")
        elif name not in snap_by_name:
            drifts.append(f"seat {name!r} live but not in snapshot")
        else:
            drifts.extend(_seat_drifts(snap_by_name[name], live_by_name[name]))

    live_missions = (live_payload or {}).get("missions") or {}
    snap_missions = doc.get("missions") or {}
    if snap_missions != live_missions:
        for mid in sorted(set(snap_missions) | set(live_missions)):
            if snap_missions.get(mid) != live_missions.get(mid):
                drifts.append(f"mission {mid!r} differs from snapshot")
    live_leases = (live_payload or {}).get("leases") or {}
    snap_leases = doc.get("leases") or {}
    if snap_leases != live_leases:
        for lid in sorted(set(snap_leases) | set(live_leases)):
            if snap_leases.get(lid) != live_leases.get(lid):
                drifts.append(f"lease {lid!r} differs from snapshot")
    return {"clean": not drifts, "drifts": drifts}


def restore_into(
    payload: dict[str, Any], doc: dict[str, Any]
) -> dict[str, Any]:
    """Mutate a live payload back to the snapshot's team slice.

    Only the project's rows are replaced (rows of other projects in
    the same state file are untouched); missions/leases revert
    wholesale. Returns a summary naming removed/reinstated seats.
    """
    verify(doc)
    project = str(doc.get("project") or "")
    rows = payload.setdefault("rows", {})
    snap_rows: dict[str, Any] = copy.deepcopy(doc.get("rows") or {})
    removed = sorted(
        name
        for name, raw in rows.items()
        if isinstance(raw, dict)
        and raw.get("project") == project
        and name not in snap_rows
    )
    reinstated = sorted(name for name in snap_rows if name not in rows)
    for name in removed:
        del rows[name]
    rows.update(snap_rows)
    payload["missions"] = copy.deepcopy(doc.get("missions") or {})
    payload["leases"] = copy.deepcopy(doc.get("leases") or {})
    return {
        "project": project,
        "removed_seats": removed,
        "reinstated_seats": reinstated,
        "restored_seats": sorted(snap_rows),
    }


__all__ = [
    "SNAPSHOT_FORMAT",
    "VOLATILE_PS_FIELDS",
    "SnapshotRefused",
    "canonical_ps",
    "capture",
    "diff_against",
    "digest_of",
    "restore_into",
    "verify",
]
