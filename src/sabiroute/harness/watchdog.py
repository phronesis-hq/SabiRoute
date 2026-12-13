"""SC-T6-07: watchdog + heartbeat supervisor — the liveness tick.

The supervisor already reacts to process exits (``_handle_exit``
delegates to the restart policy ladder) and records telemetry
observations. What was missing is the *periodic* judgement: a
seat can be silently dead (process gone but row still ``up``, or
live but no heartbeat evidence for ages) and nothing notices until
an operator looks.

This module is that judgement, as a pure function
(:func:`plan_watchdog`) over plain row dicts plus heartbeat
evidence (last-seen timestamps per seat). For every seat it
returns exactly one verdict:

- ``ok`` — live and heartbeat-fresh (or no evidence expected).
- ``missed`` — heartbeat older than the threshold: the seat is
  flagged, no action yet (evidence may be delayed).
- ``revive`` — the seat is down/killed but eligible for exactly
  one automatic revival (restart policy allows, revivals used
  < cap, stop reason is not operator-owned).
- ``quarantine`` — the revivals are exhausted (e.g. killed a
  second time after the one automatic revive): the seat goes to
  ``needs_manual_intervention`` — the watchdog never revives a
  second time and never invents progress.
- ``skip`` — deliberately not acted on: owner-stopped seats,
  parked seats, policy ``none``/``manual`` seats, and seats with
  no heartbeat evidence configured (nothing claimed either way).

``revive``/``quarantine`` respect the existing restart ladder:
``decide_restart`` (in ``supervisor.py``) already caps attempts
with backoff via ``restart_count``; the watchdog carries its own
per-row ``watchdog_revivals`` counter so the one-revive rule is
visible in the row itself, independent of the policy ladder.

Every action is ledgered by the caller (``seat.watchdog_revived``
/ ``seat.watchdog_quarantined`` events). Revival itself is the
supervisor's ``up``/``restart`` path — this module never spawns.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

DEFAULT_HEARTBEAT_STALE_S = 600.0
MAX_REVIVES = 1

#: Stop reasons that are the operator's deliberate choice. A seat
#: stopped for one of these is never revived automatically.
OWNER_STOP_REASONS = frozenset(
    {"operator_stop", "operator_down", "operator_park"}
)


class WatchdogRefused(Exception):
    """Typed refusal for watchdog operations."""

    def __init__(self, code: str, reason: str) -> None:
        super().__init__(reason)
        self.code = code
        self.reason = reason

    def as_dict(self) -> dict[str, Any]:
        return {"code": self.code, "reason": self.reason}


def _parse_ts(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    try:
        return datetime.fromisoformat(str(value))
    except ValueError:
        return None


def _field(row: Any, *names: str) -> Any:
    for name in names:
        value = row.get(name) if isinstance(row, dict) else getattr(row, name, None)
        if value is not None:
            return value
    return None


def heartbeat_age_s(
    row: Any,
    heartbeats: Any,
    *,
    now: datetime,
) -> float | None:
    """Seconds since the seat's last heartbeat evidence, or None.

    Evidence sources, in order: the explicit ``heartbeats`` map
    (seat name → last-seen iso/datetime), then the row's own
    ``last_heartbeat_at`` stamp. None means no evidence exists —
    callers must not invent a verdict from absent evidence.
    """
    raw: Any = None
    if isinstance(heartbeats, dict):
        raw = heartbeats.get(str(_field(row, "name") or ""))
    if raw is None:
        raw = _field(row, "last_heartbeat_at")
    seen = _parse_ts(raw)
    if seen is None:
        return None
    if seen.tzinfo is None and now.tzinfo is not None:
        seen = seen.replace(tzinfo=now.tzinfo)
    return max(0.0, (now - seen).total_seconds())


def plan_watchdog(
    rows: Any,
    *,
    heartbeats: Any = None,
    now: datetime,
    stale_s: float = DEFAULT_HEARTBEAT_STALE_S,
    max_revives: int = MAX_REVIVES,
) -> list[dict[str, Any]]:
    """One verdict dict per seat row, sorted by seat name.

    Each verdict: ``{seat, action, reason, revivals,
    heartbeat_age_s}`` where action is one of
    ``ok|missed|revive|quarantine|skip``.
    """
    verdicts: list[dict[str, Any]] = []
    for row in rows or []:
        name = str(_field(row, "name") or "")
        if not name:
            continue
        status = str(_field(row, "status") or "")
        policy = str(_field(row, "restart_policy") or "none")
        stop_reason = str(_field(row, "no_restart_reason") or "")
        revivals = int(_field(row, "watchdog_revivals") or 0)
        age = heartbeat_age_s(row, heartbeats, now=now)
        base = {
            "seat": name,
            "revivals": revivals,
            "heartbeat_age_s": age,
        }

        # Deliberate operator states: never auto-revived, never flagged.
        if status == "parked" or stop_reason in OWNER_STOP_REASONS:
            verdicts.append({**base, "action": "skip",
                             "reason": f"owner-controlled (status={status!r}"
                                       f" stop={stop_reason or 'none'!r})"})
            continue
        if policy in ("none", "manual"):
            verdicts.append({**base, "action": "skip",
                             "reason": f"restart policy {policy!r} delegates "
                                       "revival to the operator"})
            continue

        dead = status in ("down", "failed", "needs_manual_intervention") or (
            status == "up" and age is not None and age > stale_s
        )
        if not dead:
            age_note = f", heartbeat age {age:.0f}s" if age is not None else ""
            verdicts.append({**base, "action": "ok",
                             "reason": f"live (status={status!r}){age_note}"})
            continue

        if age is not None and status == "up" and age > stale_s:
            # Live row, stale heartbeat: flag once, act next tick
            # only if the row transitions down (the exit monitor
            # owns that path) — the watchdog does not kill here.
            verdicts.append({**base, "action": "missed",
                             "reason": f"heartbeat age {age:.0f}s exceeds "
                                       f"stale threshold {stale_s:.0f}s"})
            continue

        if revivals >= max_revives:
            verdicts.append({**base, "action": "quarantine",
                             "reason": f"revivals exhausted ({revivals} >= {max_revives}); "
                                       "seat needs manual intervention"})
            continue
        verdicts.append({**base, "action": "revive",
                         "reason": f"seat down (status={status!r}) with "
                                   f"{revivals}/{max_revives} revivals used"})
    verdicts.sort(key=lambda v: v["seat"])
    return verdicts


def apply_verdict_to_row(row: dict[str, Any], verdict: dict[str, Any]) -> None:
    """Fold a revive/quarantine verdict into the row dict, in place.

    ``revive`` increments ``watchdog_revivals`` and clears the stop
    reason/constraint the supervisor's ``up`` will re-stamp;
    ``quarantine`` moves the row to ``needs_manual_intervention``.
    Other verdicts leave the row untouched.
    """
    action = verdict.get("action")
    if action == "revive":
        row["watchdog_revivals"] = int(row.get("watchdog_revivals") or 0) + 1
        row["status"] = "up"
    elif action == "quarantine":
        row["status"] = "needs_manual_intervention"
        row["no_restart_reason"] = "watchdog_quarantine"


__all__ = [
    "DEFAULT_HEARTBEAT_STALE_S",
    "MAX_REVIVES",
    "OWNER_STOP_REASONS",
    "WatchdogRefused",
    "apply_verdict_to_row",
    "heartbeat_age_s",
    "plan_watchdog",
]
