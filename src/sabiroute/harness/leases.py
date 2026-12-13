"""SC-T4-05: lease management for tasks and work slices.

A lease is a time-boxed claim: one holder (a seat) owns a task or a
work slice until expiry. Acquire refuses a live lease naming the
current holder and expiry; renew extends only the holder's own lease;
release frees early; an expired lease is reclaimable by anyone.
Every transition is a mission ledger event (lease.acquired /
lease.renewed / lease.released / lease.reclaimed), persisted in the
supervisor state payload beside missions — no new tables.

Clock is injected; expiry is evaluated at operation time, never by a
background thread the lease could silently lose a race to.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from .missions import MissionRefused


def _iso(value: datetime) -> str:
    return value.isoformat()

def _parse(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value
    if isinstance(value, str) and value:
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError:
            return None
        return parsed
    return None

def _now(clock: Any) -> datetime:
    value = clock() if callable(clock) else clock
    if isinstance(value, datetime):
        return value
    raise MissionRefused("clock_required", f"lease clock returned {value!r}")

def _leases_dict(payload: dict[str, Any]) -> dict[str, Any]:
    """The payload's lease table, created on first use (SC-T4-05/T4-11)."""
    leases = payload.get("leases")
    if not isinstance(leases, dict):
        leases = {}
        payload["leases"] = leases
    return leases


@dataclass(frozen=True)
class Lease:
    lease_id: str
    mission_id: str
    task_id: str
    holder: str
    acquired_at: str
    expires_at: str
    renewed_count: int = 0
    released_at: str | None = None

    @property
    def live(self) -> bool:
        return self.released_at is None

    def expired_at(self, moment: datetime) -> bool:
        if not self.live:
            return False
        expiry = _parse(self.expires_at)
        return expiry is not None and moment >= expiry

    def as_dict(self) -> dict[str, Any]:
        return {"lease_id": self.lease_id, "mission_id": self.mission_id,
                "task_id": self.task_id, "holder": self.holder,
                "acquired_at": self.acquired_at, "expires_at": self.expires_at,
                "renewed_count": self.renewed_count,
                "released_at": self.released_at,
                "state": "released" if not self.live else "live"}

class LeaseStore:
    """Leases over the MissionStore payload (same transaction seam)."""

    def __init__(self, payload_store: Any) -> None:
        self._store = payload_store

    def _leases(self, payload: dict[str, Any]) -> dict[str, Any]:
        return _leases_dict(payload)

    def _events(self, payload: dict[str, Any]) -> list[dict[str, Any]]:
        raw = payload.get("mission_events")
        if not isinstance(raw, list):
            raw = []
            payload["mission_events"] = raw
        return raw

    def _append(self, payload: dict[str, Any], event: dict[str, Any]) -> None:
        self._events(payload).append(event)

    @staticmethod
    def _task_exists(payload: dict[str, Any], mission_id: str, task_id: str) -> None:
        missions = payload.get("missions") or {}
        mission = missions.get(mission_id)
        if mission is None or task_id not in (mission.get("tasks") or {}):
            raise MissionRefused(
                "task_not_found",
                f"task {task_id!r} in mission {mission_id!r} is unknown")

    def _live_for_task(self, payload: dict[str, Any], mission_id: str,
                       task_id: str) -> Lease | None:
        for raw in self._leases(payload).values():
            lease = Lease(**{k: raw.get(k) for k in
                             ("lease_id", "mission_id", "task_id", "holder",
                              "acquired_at", "expires_at", "renewed_count",
                              "released_at")})
            if (lease.mission_id == mission_id and lease.task_id == task_id
                    and lease.live):
                return lease
        return None

    def acquire(self, mission_id: str, task_id: str, holder: str, *,
                ttl_s: float = 3600.0, clock: Any) -> Lease:
        """Claim a task; refuses a live lease naming holder + expiry."""
        if not holder:
            raise MissionRefused("usage", "lease holder (seat) is required")
        moment = _now(clock)
        with self._store.transaction() as payload:
            self._task_exists(payload, mission_id, task_id)
            existing = self._live_for_task(payload, mission_id, task_id)
            reclaimed_from: str | None = None
            if existing is not None:
                if not existing.expired_at(moment):
                    raise MissionRefused(
                        "lease_held",
                        f"task {task_id!r} is leased to {existing.holder!r} "
                        f"until {existing.expires_at}; refusing acquire by {holder!r}")
                reclaimed_from = existing.holder
                self._leases(payload)[existing.lease_id] = {
                    **existing.as_dict(), "released_at": _iso(moment)}
                self._append(payload, {
                    "mission_id": mission_id, "kind": "lease.reclaimed",
                    "task_id": task_id, "at": _iso(moment),
                    "detail": f"from={existing.holder} to={holder}"})
            lease_id = f"{mission_id}:{task_id}:{holder}:{int(moment.timestamp())}"
            lease = Lease(
                lease_id=lease_id, mission_id=mission_id, task_id=task_id,
                holder=holder, acquired_at=_iso(moment),
                expires_at=_iso(moment + timedelta(seconds=ttl_s)))
            self._leases(payload)[lease_id] = lease.as_dict()
            self._append(payload, {
                "mission_id": mission_id, "kind": "lease.acquired",
                "task_id": task_id, "at": _iso(moment),
                "detail": f"holder={holder} expires={lease.expires_at}"
                          + (f" reclaimed_from={reclaimed_from}" if reclaimed_from else "")})
            return lease

    def renew(self, lease_id: str, holder: str, *, ttl_s: float = 3600.0, clock: Any) -> Lease:
        """Extend the holder's own live lease; others refuse by name."""
        moment = _now(clock)
        with self._store.transaction() as payload:
            raw = self._leases(payload).get(lease_id)
            if raw is None:
                raise MissionRefused("lease_not_found", f"lease {lease_id!r} is unknown")
            lease = Lease(**{k: raw.get(k) for k in
                             ("lease_id", "mission_id", "task_id", "holder",
                              "acquired_at", "expires_at", "renewed_count",
                              "released_at")})
            if not lease.live:
                raise MissionRefused("lease_released", f"lease {lease_id!r} was released")
            if lease.holder != holder:
                raise MissionRefused(
                    "lease_not_holder",
                    f"lease {lease_id!r} is held by {lease.holder!r}, not {holder!r}")
            if lease.expired_at(moment):
                raise MissionRefused(
                    "lease_expired",
                    f"lease {lease_id!r} expired at {lease.expires_at}; re-acquire to reclaim")
            renewed = Lease(
                lease_id=lease.lease_id, mission_id=lease.mission_id,
                task_id=lease.task_id, holder=lease.holder,
                acquired_at=lease.acquired_at,
                expires_at=_iso(moment + timedelta(seconds=ttl_s)),
                renewed_count=lease.renewed_count + 1,
                released_at=lease.released_at)
            self._leases(payload)[lease_id] = renewed.as_dict()
            self._append(payload, {
                "mission_id": lease.mission_id, "kind": "lease.renewed",
                "task_id": renewed.task_id, "at": _iso(moment),
                "detail": f"holder={holder} expires={renewed.expires_at}"})
            return renewed

    def release(self, lease_id: str, holder: str, *, clock: Any) -> Lease:
        """Free a lease early (holder only)."""
        moment = _now(clock)
        with self._store.transaction() as payload:
            raw = self._leases(payload).get(lease_id)
            if raw is None:
                raise MissionRefused("lease_not_found", f"lease {lease_id!r} is unknown")
            lease = Lease(**{k: raw.get(k) for k in
                             ("lease_id", "mission_id", "task_id", "holder",
                              "acquired_at", "expires_at", "renewed_count",
                              "released_at")})
            if not lease.live:
                raise MissionRefused("lease_released", f"lease {lease_id!r} was already released")
            if lease.holder != holder:
                raise MissionRefused(
                    "lease_not_holder",
                    f"lease {lease_id!r} is held by {lease.holder!r}, not {holder!r}")
            released = Lease(
                lease_id=lease.lease_id, mission_id=lease.mission_id,
                task_id=lease.task_id, holder=lease.holder,
                acquired_at=lease.acquired_at, expires_at=lease.expires_at,
                renewed_count=lease.renewed_count, released_at=_iso(moment))
            self._leases(payload)[lease_id] = released.as_dict()
            self._append(payload, {
                "mission_id": lease.mission_id, "kind": "lease.released",
                "task_id": lease.task_id, "at": _iso(moment),
                "detail": f"holder={holder}"})
            return released

    def live_for_task(self, mission_id: str, task_id: str, *, clock: Any) -> Lease | None:
        moment = _now(clock)
        with self._store.transaction() as payload:
            lease = self._live_for_task(payload, mission_id, task_id)
            if lease is None or lease.expired_at(moment):
                return None
            return lease

    def list_leases(self, *, clock: Any) -> list[dict[str, Any]]:
        moment = _now(clock)
        with self._store.transaction() as payload:
            out: list[dict[str, Any]] = []
            for raw in sorted(self._leases(payload).values(),
                              key=lambda r: str(r.get("lease_id"))):
                lease = Lease(**{k: raw.get(k) for k in
                                 ("lease_id", "mission_id", "task_id", "holder",
                                  "acquired_at", "expires_at", "renewed_count",
                                  "released_at")})
                row = lease.as_dict()
                if lease.live and lease.expired_at(moment):
                    row["state"] = "expired"
                out.append(row)
            return out


__all__ = ["Lease", "LeaseStore"]
