"""Plugin-owned host contract for the SabiCrew harness plane.

The harness implementation consumes only the frozen contract types defined
here. These are deliberately *not* re-exports of gateway types: when the
plugin is physically extracted, only the gateway-side adapters (in
``seat_cli``) change. Inside the plugin, seat keys, budgets, rate limits,
capability resolutions and plane settings are plain values with the same
validation the gateway applies, so a fake issuer or checker in a test
satisfies the contract without importing gateway internals.

The one sanctioned gateway reachability left in this module is the lazy
``seat_cli`` dispatch in :func:`run_seat_cli` (the plugin's command
surface), kept lazy because ``seat_cli`` itself imports this package.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Protocol

__all__ = [
    "AuditEntry",
    "LedgerWriter",
    "OutcomeRecorder",
    "record_feedback_via_host",
    "AuditSink",
    "CapabilityChecker",
    "CapabilityResolution",
    "FirewallPolicy",
    "HarnessPlaneView",
    "InMemoryAuditSink",
    "SqliteAuditSink",
    "unproxied_servers",
    "ProxyDecision",
    "SeatKeyBudget",
    "SeatKeyRateLimit",
    "SeatKeyRecord",
    "run_seat_cli",
]

# SC-T5-02 (ADR-003): plugin-owned firewall contract types for the
# seat MCP surface. These mirror the gateway proxy vocabulary by value
# (same reason words, same decide semantics) but are NOT aliases: the
# gateway adapters in seat_cli convert at the boundary, exactly like
# SeatKeyBudget above. The plugin therefore imports cleanly with zero
# gateway modules loaded (see test_sabicrew_plugin).

REASON_ALLOWED = "allowed"
REASON_NOT_ALLOWED = "tool_not_allowed"
REASON_FIREWALL_DISABLED = "firewall_disabled"
REASON_SERVER_UNKNOWN = "server_unknown"


class FirewallPolicy:
    """ADR-003 policy vocabulary: deny wins; empty allow denies all."""

    def __init__(
        self,
        *,
        allow: frozenset[str] = frozenset(),
        deny: frozenset[str] = frozenset(),
    ) -> None:
        self.allow = frozenset(allow)
        self.deny = frozenset(deny)

    def decide(self, tool: str) -> tuple[bool, str]:
        if tool in self.deny:
            return False, REASON_NOT_ALLOWED
        if tool not in self.allow:
            return False, REASON_NOT_ALLOWED
        return True, REASON_ALLOWED

    @classmethod
    def from_any(cls, policy: Any) -> FirewallPolicy | None:
        """Copy fields off any gateway-shaped policy (duck-typed).

        Returns None when the policy cannot be read — the caller refuses
        with ``policy_unavailable`` rather than guessing (ADR-003 test 4;
        PL-15 closure). An unreadable policy is never fabricated into an
        empty one, which would silently deny-or-allow by accident.
        """
        if isinstance(policy, cls):
            return policy
        if policy is None:
            return None
        try:
            allow = frozenset(policy.allow)
            deny = frozenset(policy.deny)
        except Exception:  # noqa: BLE001 - unreadable policy fails closed
            return None
        if not all(isinstance(item, str) for item in allow | deny):
            return None
        return cls(allow=allow, deny=deny)


@dataclass(frozen=True, slots=True)
class ProxyDecision:
    """One ADR-003 decide() outcome (content-free by construction)."""

    server: str
    tool: str
    allowed: bool
    reason: str


@dataclass(frozen=True, slots=True)
class AuditEntry:
    """One content-free ADR-003 audit row (no arguments, ever)."""

    project_id: str
    seat_id: str
    server: str
    tool: str
    decision: str
    reason: str
    at: datetime

    def as_dict(self) -> dict[str, Any]:
        return {
            "project_id": self.project_id,
            "seat_id": self.seat_id,
            "server": self.server,
            "tool": self.tool,
            "decision": self.decision,
            "reason": self.reason,
            "at": self.at.isoformat(),
        }


class AuditSink(Protocol):
    """Write one content-free audit row; raise to fail closed."""

    def write(self, entry: AuditEntry) -> None: ...


class InMemoryAuditSink:
    """Process-local audit sink (gateway wiring persists rows)."""

    def __init__(self) -> None:
        self.rows: list[AuditEntry] = []

    def write(self, entry: AuditEntry) -> None:
        self.rows.append(entry)

class SqliteAuditSink:
    """Durable content-free audit sink (PL-15 closure, ADR-003).

    Plugin-owned twin of the gateway proxy sink: same table shape, host
    AuditEntry rows. Arguments are never a column; a write failure raises
    so the caller fails closed.
    """

    SCHEMA = (
        "CREATE TABLE IF NOT EXISTS tool_call_audit ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "project_id TEXT NOT NULL, seat_id TEXT NOT NULL, "
        "server TEXT NOT NULL, tool TEXT NOT NULL, "
        "decision TEXT NOT NULL, reason TEXT NOT NULL, at TEXT NOT NULL)"
    )

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)

    def write(self, entry: AuditEntry) -> None:
        import sqlite3

        conn = sqlite3.connect(str(self.db_path))
        try:
            conn.execute(self.SCHEMA)
            conn.execute(
                "INSERT INTO tool_call_audit"
                " (project_id, seat_id, server, tool, decision, reason, at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    entry.project_id,
                    entry.seat_id,
                    entry.server,
                    entry.tool,
                    entry.decision,
                    entry.reason,
                    entry.at.isoformat(),
                ),
            )
            conn.commit()
        finally:
            conn.close()

    def rows(self) -> list[AuditEntry]:
        import sqlite3

        if not self.db_path.exists():
            return []
        conn = sqlite3.connect(str(self.db_path))
        try:
            try:
                cursor = conn.execute(
                    "SELECT project_id, seat_id, server, tool, decision, reason, at"
                    " FROM tool_call_audit ORDER BY id"
                )
                fetched = cursor.fetchall()
            except sqlite3.OperationalError:
                return []
        finally:
            conn.close()
        return [
            AuditEntry(
                project_id=str(r[0]),
                seat_id=str(r[1]),
                server=str(r[2]),
                tool=str(r[3]),
                decision=str(r[4]),
                reason=str(r[5]),
                at=datetime.fromisoformat(str(r[6])),
            )
            for r in fetched
        ]


def unproxied_servers(
    rendered_config: Any, *, proxy_endpoint: str
) -> tuple[str, ...]:
    """Names of MCP servers a seat config points at directly (ADR-003).

    Facade seam: the scan logic lives here (plugin-owned) so render.py
    never imports the gateway proxy. A server the proxy does not hold
    is reported as ``mcp_unproxied`` at seat-up, not silently proceeded.
    """
    if not isinstance(rendered_config, dict):
        return ()
    servers = rendered_config.get("mcpServers")
    if not isinstance(servers, dict):
        return ()
    direct: list[str] = []
    for name, spec in servers.items():
        if not isinstance(spec, dict):
            direct.append(str(name))
            continue
        url = spec.get("url")
        command = spec.get("command")
        if isinstance(url, str) and url == proxy_endpoint:
            continue
        if isinstance(command, str) and command == proxy_endpoint:
            continue
        direct.append(str(name))
    return tuple(sorted(direct))


@dataclass(frozen=True, slots=True)
class SeatKeyRecord:
    """Persistable, non-secret seat-key metadata (plugin contract view)."""

    key_id: str
    key_hash: str
    project_id: str
    name: str
    created_at: datetime
    revoked_at: datetime | None = None
    metadata: dict[str, Any] | None = None
    lineage_id: str | None = None
    allowed_models: tuple[str, ...] | None = None


@dataclass(frozen=True, slots=True)
class SeatKeyRateLimit:
    """Per-key token-bucket refill rate and maximum burst, in requests."""

    requests_per_minute: int
    burst_capacity: int

    def __post_init__(self) -> None:
        if self.requests_per_minute < 1 or self.burst_capacity < 1:
            raise ValueError("Rate limits and burst capacity must be positive integers.")


@dataclass(frozen=True, slots=True)
class SeatKeyBudget:
    """Optional per-key daily and monthly token/USD ceilings."""

    daily_tokens: int | None = None
    monthly_tokens: int | None = None
    daily_cost_usd: Decimal | None = None
    monthly_cost_usd: Decimal | None = None

    def __post_init__(self) -> None:
        if all(
            value is None
            for value in (
                self.daily_tokens,
                self.monthly_tokens,
                self.daily_cost_usd,
                self.monthly_cost_usd,
            )
        ):
            raise ValueError("At least one budget limit must be configured.")
        if any(
            value is not None and value < 1
            for value in (self.daily_tokens, self.monthly_tokens)
        ):
            raise ValueError("Token budgets must be positive integers.")
        if any(
            value is not None and value <= 0
            for value in (self.daily_cost_usd, self.monthly_cost_usd)
        ):
            raise ValueError("Monetary budgets must be positive.")


@dataclass(frozen=True, slots=True)
class CapabilityResolution:
    """Request-time answer for one (deployment, capability) pair."""

    deployment_id: str
    capability: str
    status: str
    reason_code: str
    evidence_id: str | None = None
    conflicting_evidence_ids: tuple[str, ...] = ()

    @property
    def grants_eligibility(self) -> bool:
        """True only for a verified row from an eligible source."""
        return self.status == "verified"

    @classmethod
    def from_any(cls, resolution: Any) -> CapabilityResolution:
        """Copy the contract fields off any resolution-shaped object.

        Gateway-side checkers return their own resolution type; the plugin
        never imports it, so the adapter crosses the boundary by fields.
        """
        if isinstance(resolution, cls):
            return resolution
        return cls(
            deployment_id=str(resolution.deployment_id),
            capability=str(resolution.capability),
            status=str(resolution.status),
            reason_code=str(resolution.reason_code),
            evidence_id=resolution.evidence_id,
            conflicting_evidence_ids=tuple(resolution.conflicting_evidence_ids or ()),
        )


class CapabilityChecker(Protocol):
    """Resolve one (deployment, capability) pair to a contract resolution."""

    def resolve(
        self,
        deployment_id: str,
        capability: str,
        *,
        now: datetime | None = None,
    ) -> CapabilityResolution: ...


@dataclass(frozen=True, slots=True)
class HarnessPlaneView:
    """Plugin-owned projection of the gateway's harness-plane settings.

    Carries only the knobs the plugin reads. Built from the gateway's
    settings object by :meth:`from_settings` (duck-typed, so this module
    never imports the gateway config model).
    """

    enabled: bool = False
    registry_paths: tuple[str, ...] = ()
    catalog_paths: tuple[str, ...] = ()
    seat_key_ttl_seconds: int = 43200
    max_seats_per_project: int = 8
    restart_cap: int = 3
    ready_idle_window_s: int = 30
    ready_blocked_refusals: int = 3
    ready_timeout_s: int = 60
    journal_retention_days: int = 30
    team_budget_cap_usd: str | None = None

    @classmethod
    def from_settings(cls, settings: Any) -> HarnessPlaneView:
        if isinstance(settings, cls):
            return settings
        return cls(
            enabled=bool(getattr(settings, "enabled", False)),
            registry_paths=tuple(getattr(settings, "registry_paths", ()) or ()),
            catalog_paths=tuple(getattr(settings, "catalog_paths", ()) or ()),
            seat_key_ttl_seconds=int(getattr(settings, "seat_key_ttl_seconds", 43200)),
            max_seats_per_project=int(getattr(settings, "max_seats_per_project", 8)),
            restart_cap=int(getattr(settings, "restart_cap", 3)),
            ready_idle_window_s=int(getattr(settings, "ready_idle_window_s", 30)),
            ready_blocked_refusals=int(getattr(settings, "ready_blocked_refusals", 3)),
            ready_timeout_s=int(getattr(settings, "ready_timeout_s", 60)),
            journal_retention_days=int(getattr(settings, "journal_retention_days", 30)),
            team_budget_cap_usd=getattr(settings, "team_budget_cap_usd", None),
        )



# SC-T8-01: plugin-owned credit-ledger write contract. The gateway's
# CreditLedger (sabiroute.credits) satisfies this protocol structurally;
# the plugin never imports it (see test_harness_couples_to_host_only_
# through_facade). Amounts are micro-USD ints; kind is the gateway's
# EntryKind *value* ("spend"), converted by value at the adapter seam.

LEDGER_KIND_SPEND = "spend"

class LedgerWriter(Protocol):
    """Append one entry to a tenant-keyed credit ledger."""

    def append(
        self,
        *,
        tenant_id: str,
        kind: Any,
        amount_micro_usd: int,
        reference: str | None = None,
        note: str | None = None,
        supersedes: str | None = None,
        now: datetime | None = None,
    ) -> Any: ...

class OutcomeRecorder(Protocol):
    """Record one feedback outcome through the host's outcome plane.

    The harness plane never reaches into gateway outcome storage
    directly (facade rule, SC-T8-07): the host adapter injects this,
    and the one sanctioned delegate below is the physical extraction
    seam. Returns (outcome_id, error_kind) — error_kind None on success.
    """

    def record_feedback(
        self, *, logical_request_id: str, source: str, outcome: str,
        error_class: str | None, user_signal: str | None,
        recorded_at: datetime | None,
    ) -> tuple[str | None, str | None]: ...

def record_feedback_via_host(
    engine: Any,
    recorder: OutcomeRecorder | None = None, *, logical_request_id: str,
    source: str, outcome: str, error_class: str | None,
    user_signal: str | None, recorded_at: datetime | None,
) -> tuple[str | None, str | None]:
    """Injected recorder wins; else the sanctioned gateway delegate.

    The lazy ``outcomes`` import lives ONLY here (physical extraction
    severs host.py), mirroring run_seat_cli/load_harness_plane_config.
    """
    if recorder is not None:
        return recorder.record_feedback(
            logical_request_id=logical_request_id, source=source,
            outcome=outcome, error_class=error_class,
            user_signal=user_signal, recorded_at=recorded_at,
        )
    from .. import outcomes as _outcomes

    payload: dict[str, Any] = {
        "logical_request_id": logical_request_id,
        "source": source,
        "outcome": outcome,
        "error_class": error_class,
        "user_signal": user_signal,
    }
    if recorded_at is not None:
        payload["recorded_at"] = recorded_at.isoformat()
    try:
        _status, row = _outcomes.record(engine, payload=payload)
    except _outcomes.OutcomeError as exc:
        return None, getattr(exc, "kind", "outcome_refused")
    return str(row.get("outcome_id")), None

def default_seat_state_dir() -> Path:
    """Default seat state dir, plugin-owned (FS-014/TUI share the CLI path).

    Mirrors seat_cli._default_state_dir exactly (the CLI wires the same
    override at its boundary): SABIROUTE_SEAT_STATE_DIR wins, else
    $XDG_STATE_HOME/sabiroute/harness, else ~/.local/state/sabiroute/harness.
    Defined here so harness modules never import the gateway seat_cli
    (facade rule); seat_cli keeps its own copy for the connect path.
    """
    import os

    override = (os.environ.get("SABIROUTE_SEAT_STATE_DIR") or "").strip()
    if override:
        return Path(override).expanduser()
    xdg = (os.environ.get("XDG_STATE_HOME") or "").strip()
    base = Path(xdg).expanduser() if xdg else Path.home() / ".local" / "state"
    return base / "sabiroute" / "harness"


def load_harness_plane_config(config_path: str | None = None) -> Any | None:
    """Load the gateway config for harness-plane settings (facade seam).

    The plugin-owned callers (TUI gate) need harness_plane +
    seat_dashboard flags without importing config.loader at module scope;
    host.py is the one sanctioned lazy-import seam (cf. run_seat_cli).
    Returns None on any load failure (caller refuses fail-closed).
    """
    try:
        from ..config.loader import load_config

        return load_config(Path(config_path) if config_path else None)
    except Exception:  # noqa: BLE001 - fail closed; caller renders the refusal
        return None


def run_seat_cli(argv: Sequence[str] | None = None) -> int:
    """Run the host ``seat`` CLI handler.

    This is the plugin's command surface. The import is lazy: ``seat_cli``
    itself imports this package, so a module-level import would cycle.
    Keeping the single gateway reachability point here means physical
    extraction severs only this module.
    """
    from ..seat_cli import run

    return run(argv)


class OutboundUrlError(ValueError):
    """Host-facade signal that an outbound request failed SSRF validation."""


def fetch_validated_url(request: Any, *, timeout: float) -> Any:
    """Open an outbound request through the host's SSRF safeguards."""
    from ..security.outbound import OutboundUrlError as _OutboundUrlError
    from ..security.outbound import validated_urlopen as _validated_urlopen

    try:
        return _validated_urlopen(request, timeout=timeout)
    except _OutboundUrlError as exc:
        raise OutboundUrlError(str(exc)) from exc
