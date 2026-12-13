"""ADR-003: the controlled MCP proxy — policy, audit and fail-closed routing.

TBR-07 decides whether a tool call reaches the *client* on the response path.
That is a filter on what the gateway hands back, not a boundary around what a
seat can do: a seat's harness can call any MCP server its own config names, and
the gateway never sees those calls.

This module is the boundary. One proxy per seat holds the real server
connections; the seat's rendered config names only the proxy. Every call is
decided here, recorded here, and refused here when either step cannot happen.

Three rules, in order of precedence:

1. **Fail closed.** A call that cannot be policed or cannot be recorded is
   refused. A tool call that cannot be audited is a tool call that did not
   happen.
2. **Deny wins.** A name in both ``allow`` and ``deny`` is denied. An empty
   ``allow`` denies everything, matching TBR-07's deny-by-default.
3. **Content-free.** Server name, tool name, decision and a stable reason word
   are recorded. Arguments never are.

The reason words are TBR-07's, so an operator learns one vocabulary for two
enforcement points.
"""

from __future__ import annotations

import json
import os
import threading
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol

from .tool_firewall import (
    REASON_ALLOWED,
    REASON_MALFORMED,
    REASON_NOT_ALLOWED,
)

#: ADR-003 reasons beyond TBR-07's three. Stable words, never free text.
REASON_SERVER_UNKNOWN = "server_unknown"
REASON_AUDIT_UNAVAILABLE = "audit_unavailable"
REASON_FIREWALL_DISABLED = "firewall_disabled"
#: PL-15 closure (ADR-003 test 4): the policy itself could not be read.
REASON_POLICY_UNAVAILABLE = "policy_unavailable"
REASON_EMERGENCY_STOP = "emergency_stop"

#: The gate warning a seat carries when its config names a server directly.
WARNING_MCP_UNPROXIED = "mcp_unproxied"


@dataclass(frozen=True, slots=True)
class ProxyDecision:
    """One call's terminal decision at the proxy."""

    server: str
    tool: str
    allowed: bool
    reason: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "server": self.server,
            "tool": self.tool,
            "allowed": self.allowed,
            "reason": self.reason,
        }


@dataclass(frozen=True, slots=True)
class AuditEntry:
    """One durable, content-free audit row. Arguments are never stored."""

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
    """Where audit rows go. A sink that raises makes the call fail closed."""

    def write(self, entry: AuditEntry) -> None: ...


@dataclass
class InMemoryAuditSink:
    """A bounded in-memory sink for tests and for a proxy with no database."""

    rows: list[AuditEntry] = field(default_factory=list)
    maxlen: int = 10_000

    def write(self, entry: AuditEntry) -> None:
        self.rows.append(entry)
        if len(self.rows) > self.maxlen:
            del self.rows[: len(self.rows) - self.maxlen]


class SqliteAuditSink:
    """Durable content-free audit sink (ADR-003 test 2/3/5; PL-15 closure).

    Persists one row per decision to a ``tool_call_audit`` table in a
    sqlite database under the seat state dir. Arguments are never a
    column. A write failure raises, and the proxy fails closed on it.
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
class JsonlAuditSink:
    """Durable, content-free audit sink: one JSON line per row, append-only.

    ADR-003 requires durable audit rows. The seat store is a JSON file
    (``SupervisorStore``), not SQL, so the durable equivalent of the
    proposed ``tool_call_audit`` table is an append-only JSONL file. Rows
    are content-free by construction (``AuditEntry.as_dict``), and a write
    that raises makes the proxy fail closed.
    """

    def __init__(
        self,
        path: Path,
        *,
        retention_days: int = 30,
        now: Callable[[], datetime] | None = None,
    ) -> None:
        self.path = Path(path)
        self.retention_days = retention_days
        self._now = now or (lambda: datetime.now(UTC))
        self._lock = threading.Lock()
        self._last_prune: datetime | None = None

    def write(self, entry: AuditEntry) -> None:
        line = json.dumps(entry.as_dict(), sort_keys=True)
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(line + "\n")
                handle.flush()
                os.fsync(handle.fileno())
        # Retention is enforced here because nothing else runs on a
        # schedule for a long-lived seat MCP surface.
        self.prune_if_due()

    def rows(self) -> list[AuditEntry]:
        if not self.path.exists():
            return []
        out: list[AuditEntry] = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                raw = json.loads(line)
            except ValueError:
                continue
            try:
                out.append(
                    AuditEntry(
                        project_id=str(raw["project_id"]),
                        seat_id=str(raw["seat_id"]),
                        server=str(raw["server"]),
                        tool=str(raw["tool"]),
                        decision=str(raw["decision"]),
                        reason=str(raw["reason"]),
                        at=datetime.fromisoformat(str(raw["at"])),
                    )
                )
            except (KeyError, ValueError):
                continue
        return out

    def prune_if_due(self, *, interval: timedelta = timedelta(days=1)) -> int:
        """Prune at most once per ``interval``; returns rows removed.

        ADR-003 open question 3 sets a retention window, so something must
        actually enforce it. The seat MCP surface is long-lived and has no
        scheduler, so the sink prunes itself on the first write of each
        interval. A failed prune never fails the write: the row being
        written is already durable, and the next write retries.
        """

        now = self._now()
        with self._lock:
            if self._last_prune is not None and now - self._last_prune < interval:
                return 0
            self._last_prune = now
        try:
            return self.prune()
        except OSError:
            return 0

    def prune(self) -> int:
        """Drop rows older than the retention window; returns rows removed."""

        rows = self.rows()
        kept = prune_audit(rows, now=self._now(), retention_days=self.retention_days)
        removed = len(rows) - len(kept)
        if removed:
            with self._lock:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                tmp = self.path.with_suffix(self.path.suffix + ".tmp")
                tmp.write_text(
                    "".join(
                        json.dumps(row.as_dict(), sort_keys=True) + "\n"
                        for row in kept
                    ),
                    encoding="utf-8",
                )
                os.replace(tmp, self.path)
        return removed


@dataclass(frozen=True, slots=True)
class ServerSpec:
    """One real MCP server the proxy holds."""

    name: str
    command: str
    args: tuple[str, ...] = ()
    env_from: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class FirewallPolicy:
    """The allow/deny sets, in TBR-07's vocabulary."""

    allow: frozenset[str] = frozenset()
    deny: frozenset[str] = frozenset()

    def decide(self, tool: str) -> tuple[bool, str]:
        """Deny wins; an empty allow denies everything."""

        if tool in self.deny:
            return False, REASON_NOT_ALLOWED
        if tool not in self.allow:
            return False, REASON_NOT_ALLOWED
        return True, REASON_ALLOWED

    @classmethod
    def from_any(cls, policy: Any) -> FirewallPolicy | None:
        """Copy fields off any gateway-shaped policy (duck-typed).

        Returns None when the policy cannot be read — the caller refuses
        with ``policy_unavailable`` rather than guessing (ADR-003 test 4).
        """
        if isinstance(policy, cls):
            return policy
        try:
            allow = frozenset(policy.allow)
            deny = frozenset(policy.deny)
        except Exception:  # noqa: BLE001 - unreadable policy fails closed
            return None
        if not all(isinstance(item, str) for item in allow | deny):
            return None
        return cls(allow=allow, deny=deny)


class ToolCallProxy:
    """The proxy core: decide, record, then (only then) forward.

    The transport is injected as ``forward``, so this class holds the policy
    and audit behaviour without owning a subprocess. A caller that cannot
    supply a working ``forward`` still gets correct refusals.
    """

    def __init__(
        self,
        *,
        enabled: bool,
        servers: Iterable[ServerSpec],
        policy: FirewallPolicy | None,
        audit: AuditSink,
        project_id: str,
        seat_id: str,
        now: Callable[[], datetime] | None = None,
        forward: Callable[[str, str, Mapping[str, Any]], Any] | None = None,
    ) -> None:
        self.enabled = enabled
        self.servers = {server.name: server for server in servers}
        self.policy = policy
        self.audit = audit
        self.project_id = project_id
        self.seat_id = seat_id
        self._now = now or (lambda: datetime.now(UTC))
        self._forward = forward
        self._stopped = False

    def emergency_stop(self) -> None:
        """PL15-T5-03: permanently refuse every future call.

        Irreversible by design: restarting the proxy (or process) is the
        only way back, which is the point of an emergency stop.
        """
        self._stopped = True

    @property
    def stopped(self) -> bool:
        return self._stopped

    def call(
        self, server: str, tool: str, arguments: Mapping[str, Any] | None = None
    ) -> tuple[ProxyDecision, Any]:
        """Decide, record, forward. Returns the decision and the result.

        The result is ``None`` for every refusal. A refusal is never retried
        blindly: the caller sees the reason and decides.
        """

        decision = self._decide(server, tool)
        if not decision.allowed:
            self._record(decision)
            return decision, None

        # Record before forwarding: a call that cannot be audited must not
        # reach the server. This is the fail-closed ordering.
        if not self._record(decision):
            refused = ProxyDecision(
                server=server,
                tool=tool,
                allowed=False,
                reason=REASON_AUDIT_UNAVAILABLE,
            )
            return refused, None

        if self._forward is None:
            return decision, None
        return decision, self._forward(server, tool, arguments or {})

    def _decide(self, server: str, tool: str) -> ProxyDecision:
        if self._stopped:
            return ProxyDecision(server, tool, False, REASON_EMERGENCY_STOP)
        if not self.enabled:
            return ProxyDecision(server, tool, False, REASON_FIREWALL_DISABLED)
        if self.policy is None:
            # ADR-003 test 4: a policy that cannot be resolved refuses the
            # call rather than falling through to an empty allow.
            return ProxyDecision(
                str(server), str(tool), False, REASON_POLICY_UNAVAILABLE
            )
        if not isinstance(server, str) or not server:
            return ProxyDecision(str(server), str(tool), False, REASON_MALFORMED)
        if not isinstance(tool, str) or not tool:
            return ProxyDecision(server, str(tool), False, REASON_MALFORMED)
        if server not in self.servers:
            return ProxyDecision(server, tool, False, REASON_SERVER_UNKNOWN)
        policy = FirewallPolicy.from_any(self.policy)
        if policy is None:
            return ProxyDecision(server, tool, False, REASON_POLICY_UNAVAILABLE)
        allowed, reason = policy.decide(tool)
        return ProxyDecision(server, tool, allowed, reason)

    def _record(self, decision: ProxyDecision) -> bool:
        """Write one audit row. Returns False when the write failed."""

        entry = AuditEntry(
            project_id=self.project_id,
            seat_id=self.seat_id,
            server=decision.server,
            tool=decision.tool,
            decision="allowed" if decision.allowed else "denied",
            reason=decision.reason,
            at=self._now(),
        )
        try:
            self.audit.write(entry)
        except Exception:  # noqa: BLE001 - a failed write must fail closed
            return False
        return True


def stdio_forwarder(
    servers: Iterable[ServerSpec],
    *,
    timeout_s: float = 30.0,
) -> Callable[[str, str, Mapping[str, Any]], Any]:
    """A real MCP transport: one stdio JSON-RPC round trip per call.

    The proxy decides and records first; only an allowed call reaches this
    function. The server process is started per call and torn down after,
    so a refused call never spawns anything and no state leaks between
    calls. ``env_from`` names environment variables to pass through; a
    missing one is simply not forwarded, never an error.
    """

    specs = {server.name: server for server in servers}

    def forward(server: str, tool: str, arguments: Mapping[str, Any]) -> Any:
        import subprocess

        spec = specs[server]
        env = {
            name: os.environ[name] for name in spec.env_from if name in os.environ
        }
        request = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": tool, "arguments": dict(arguments)},
        }
        proc = subprocess.run(
            [spec.command, *spec.args],
            input=json.dumps(request) + "\n",
            capture_output=True,
            text=True,
            env={**os.environ, **env},
            timeout=timeout_s,
            check=False,
        )
        for line in proc.stdout.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                payload = json.loads(line)
            except ValueError:
                continue
            if isinstance(payload, Mapping) and payload.get("id") == 1:
                return payload.get("result", payload.get("error"))
        return {"error": "no_response", "returncode": proc.returncode}

    return forward

def resolve_policy(settings: Any) -> FirewallPolicy | None:
    """Build the proxy policy from ``tool_firewall`` settings.

    ``None`` means the policy could not be resolved, and every call is then
    refused with ``policy_unavailable`` (ADR-003 test 4). That is reachable
    from a real config: a ``tool_firewall`` block whose ``policy`` is absent
    or not a mapping resolves to ``None`` rather than to an empty allow,
    which would silently deny everything under the wrong reason word.
    """

    if settings is None:
        return None
    policy_obj = getattr(settings, "policy", None)
    if policy_obj is None:
        return None
    if isinstance(policy_obj, Mapping):
        allow = policy_obj.get("allow", ())
        deny = policy_obj.get("deny", ())
    else:
        # A pydantic ``ToolFirewallPolicy`` (the real config shape).
        allow = getattr(policy_obj, "allow", None)
        deny = getattr(policy_obj, "deny", None)
    if not isinstance(allow, (frozenset, set, list, tuple)):
        return None
    if not isinstance(deny, (frozenset, set, list, tuple)):
        return None
    return FirewallPolicy(
        allow=frozenset(str(item) for item in allow),
        deny=frozenset(str(item) for item in deny),
    )

def unproxied_servers(
    rendered_config: Mapping[str, Any], *, proxy_endpoint: str
) -> tuple[str, ...]:
    """Names of MCP servers a seat config points at directly (ADR-003).

    A seat whose config names a server the proxy does not hold is a
    configuration the proxy cannot protect. It is reported as
    ``mcp_unproxied`` at ``up`` time rather than silently proceeding.
    """

    servers = rendered_config.get("mcpServers")
    if not isinstance(servers, Mapping):
        return ()
    direct: list[str] = []
    for name, spec in servers.items():
        if not isinstance(spec, Mapping):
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


def prune_audit(
    rows: Sequence[AuditEntry], *, now: datetime, retention_days: int
) -> list[AuditEntry]:
    """Drop rows older than the retention window (ADR-003 open question 3)."""

    cutoff = now - timedelta(days=retention_days)
    return [row for row in rows if row.at >= cutoff]
