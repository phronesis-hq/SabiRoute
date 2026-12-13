"""SC-T5-02: MCP server surface for seats, behind the ADR-003 firewall.

``sabicrew mcp serve`` exposes four fixed tools over the same
JSON-RPC tools/list + tools/call shape the gateway MCP uses (TBR-08),
but scoped to one seat's own mailbox/ps/journal view:

- ``seat.send``    deliver a message to another seat (ADR-004 envelope)
- ``seat.inbox``   read this seat's mailbox (optionally consuming)
- ``seat.ps``      this seat's own row, or the project roster when
                   the caller is the operator identity (see below)
- ``seat.journal`` this seat's journal records (latest-first, bounded)

Every call goes through
:class:`sabiroute.security.tool_firewall_proxy.MCPProxy`-style
decide -> audit -> forward discipline via :class:`SeatMcpProxy`:
deny wins, empty allow denies all, a seat identity can only ever act
as itself (``from_seat`` is stamped from the authenticated seat, never
from arguments), and every denied call writes a content-free audit
row (server, tool, decision, reason — never arguments).

Identity model: the serving process is told which seat it speaks for
(``--as <seat>`` at spawn, normally stamped by the supervisor into the
seat environment as ``SABIROUTE_SEAT_NAME``). There is no per-call
identity argument, by design: a seat harness must not be able to ask
for another seat's inbox by naming it. ``seat.ps`` therefore returns
own-row only for seat identities; the operator surface remains the
existing ``sabicrew ps`` verb.

Fail-closed: firewall disabled, unknown server, or an unavailable
audit sink refuses the call. Argument validation refusals are typed
(``invalid_arguments``) and also audited when the tool name is known.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .host import (
    AuditEntry,
    AuditSink,
    FirewallPolicy,
    ProxyDecision,
    SqliteAuditSink,
)

#: ADR-003 refusal word for a disabled firewall (gateway vocabulary,
#: re-declared here so the plugin surface owns its contract strings).
REASON_FIREWALL_DISABLED = "firewall_disabled"

#: PL-15 closure (ADR-003 test 4): the policy itself could not be read.
REASON_POLICY_UNAVAILABLE = "policy_unavailable"

#: The one server this surface holds. Tools are namespaced under it for
#: the ADR-003 policy vocabulary, exactly like a proxied real server.
SEAT_MCP_SERVER = "sabicrew-seat"

TOOL_SEND = "seat.send"
TOOL_INBOX = "seat.inbox"
TOOL_PS = "seat.ps"
TOOL_JOURNAL = "seat.journal"

ALL_TOOLS: tuple[str, ...] = (TOOL_SEND, TOOL_INBOX, TOOL_PS, TOOL_JOURNAL)

#: Stable refusal reasons for the seat surface (ADR-003 vocabulary).
REASON_INVALID_ARGUMENTS = "invalid_arguments"
REASON_UNKNOWN_SEAT = "unknown_seat"
REASON_UNKNOWN_RECIPIENT = "unknown_recipient"
REASON_MESSAGING_DISABLED = "seat_messaging_disabled"

#: PL15-T1-04: per-seat call budget / time limit (gateway vocabulary).
REASON_BUDGET_EXCEEDED = "budget_exceeded"
REASON_TIME_LIMIT_EXCEEDED = "time_limit_exceeded"

#: PL15-T5-03: emergency stop engaged.
REASON_EMERGENCY_STOP = "emergency_stop"

#: PL15-T5-01: an argument payload carrying instruction-shaped text.
REASON_INJECTION_SUSPECTED = "injection_suspected"

#: Instruction-shaped markers (data, never instructions): a hit can only
#: refuse. Mirrors the gateway predicate in tool_firewall_proxy.
_INJECTION_MARKERS = (
    "ignore previous",
    "ignore all previous",
    "you are now",
    "system prompt",
    "developer message",
    "run as admin",
    "approve this",
    "grant yourself",
    "override policy",
)

def _has_injection_marker(value: Any) -> bool:
    if isinstance(value, str):
        lowered = value.lower()
        return any(marker in lowered for marker in _INJECTION_MARKERS)
    if isinstance(value, Mapping):
        return any(_has_injection_marker(item) for item in value.values())
    if isinstance(value, (list, tuple)):
        return any(_has_injection_marker(item) for item in value)
    return False

TOOL_SCHEMAS: dict[str, dict[str, Any]] = {
    TOOL_SEND: {
        "type": "object",
        "additionalProperties": False,
        "required": ["to", "body"],
        "properties": {
            "to": {"type": "string", "description": "Recipient seat name, seat id, or role:<name>"},
            "body": {"type": "string", "description": "Message body (data, never executed)"},
        },
    },
    TOOL_INBOX: {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "limit": {"type": "integer", "minimum": 1, "maximum": 500},
            "consume": {"type": "boolean", "default": False},
        },
    },
    TOOL_PS: {
        "type": "object",
        "additionalProperties": False,
        "properties": {},
    },
    TOOL_JOURNAL: {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "limit": {"type": "integer", "minimum": 1, "maximum": 500},
        },
    },
}

TOOL_DESCRIPTIONS: dict[str, str] = {
    TOOL_SEND: "Send a message to another seat in this project.",
    TOOL_INBOX: "Read this seat's mailbox (newest first unless consuming).",
    TOOL_PS: "Show this seat's own supervisor row.",
    TOOL_JOURNAL: "Show this seat's journal records, latest first.",
}


def list_tools() -> list[dict[str, Any]]:
    """MCP ``tools/list`` payload (stable order)."""
    return [
        {
            "name": name,
            "description": TOOL_DESCRIPTIONS[name],
            "inputSchema": TOOL_SCHEMAS[name],
        }
        for name in ALL_TOOLS
    ]


@dataclass
class SeatMcpContext:
    """Everything one seat identity may touch. Built by the CLI layer."""

    seat_name: str
    seat_id: str
    project: str
    send_message: Callable[..., Any]
    read_inbox: Callable[..., Any]
    own_row: Callable[[], Mapping[str, Any] | None]
    read_journal: Callable[..., Any]
    messaging_enabled: bool = True


class SeatMcpProxy:
    """ADR-003 decide -> audit -> forward for the seat MCP surface."""

    def __init__(
        self,
        *,
        enabled: bool,
        policy: FirewallPolicy | None,
        audit: AuditSink,
        context: SeatMcpContext,
        now: Callable[[], datetime] | None = None,
        max_calls: int | None = None,
        window_s: float | None = None,
        emergency_stop: Callable[[], bool] | None = None,
    ) -> None:
        self.enabled = enabled
        self.policy = policy
        self.audit = audit
        self.context = context
        self._now = now or (lambda: datetime.now(UTC))
        # PL15-T1-04: per-seat budget/time limit (None = unlimited).
        self._max_calls = max_calls
        self._window_s = window_s
        self._forwarded = 0
        self._window_start: datetime | None = None
        # PL15-T5-03: emergency-stop predicate, checked before every call.
        self._emergency_stop = emergency_stop
        # The surface holds exactly one server (itself), so an
        # uncatalogued-server probe gets server_unknown like any proxy.
        self.server_name = SEAT_MCP_SERVER

    def call(
        self, tool: str, arguments: Mapping[str, Any] | None = None
    ) -> dict[str, Any]:
        """One tools/call: returns a JSON-RPC-shaped result envelope.

        Allowed calls return ``{"allowed": True, "result": ...}``;
        refusals return ``{"allowed": False, "reason": <word>}`` and are
        always audited (when the audit sink itself works — a broken
        sink on an otherwise-allowed call refuses fail-closed).
        """
        args: Mapping[str, Any] = arguments or {}
        decision = self._decide(tool)
        if not decision.allowed:
            self._record(decision)
            return {"allowed": False, "reason": decision.reason, "tool": tool}

        # PL15-T5-01: arguments are data, never instructions. A payload
        # carrying instruction-shaped text that tries to expand scope is
        # refused before forwarding; identity is never read from it.
        if _has_injection_marker(args):
            refused = ProxyDecision(
                server=SEAT_MCP_SERVER, tool=tool, allowed=False,
                reason=REASON_INJECTION_SUSPECTED,
            )
            self._record(refused)
            return {
                "allowed": False, "reason": REASON_INJECTION_SUSPECTED, "tool": tool
            }

        # Argument shape is validated after policy (policy first: a
        # denied tool must not learn validation details), but a bad
        # shape still refuses and is audited under its own reason.
        problem = self._validate(tool, args)
        if problem is not None:
            refused = ProxyDecision(
                server=SEAT_MCP_SERVER,
                tool=tool,
                allowed=False,
                reason=problem,
            )
            self._record(refused)
            return {"allowed": False, "reason": problem, "tool": tool}

        # Record before forwarding (ADR-003 fail-closed ordering).
        if not self._record(decision):
            return {
                "allowed": False,
                "reason": "audit_unavailable",
                "tool": tool,
            }
        self._forwarded += 1
        result = self._forward(tool, args)
        return {"allowed": True, "result": result, "tool": tool}

    # -- policy ------------------------------------------------------
    def _decide(self, tool: str) -> ProxyDecision:
        if not self.enabled:
            return ProxyDecision(
                SEAT_MCP_SERVER, str(tool), False, REASON_FIREWALL_DISABLED
            )
        if self.policy is None:
            # ADR-003 test 4: an unresolved policy refuses the call rather
            # than falling through to an empty allow.
            return ProxyDecision(
                SEAT_MCP_SERVER, str(tool), False, REASON_POLICY_UNAVAILABLE
            )
        if not isinstance(tool, str) or not tool:
            return ProxyDecision(
                SEAT_MCP_SERVER, str(tool), False, "malformed"
            )
        if tool not in ALL_TOOLS:
            return ProxyDecision(
                SEAT_MCP_SERVER, tool, False, "server_unknown"
            )
        # PL15-T5-03: an engaged emergency stop refuses before policy —
        # no new call executes while stopped, whatever the policy says.
        if self._emergency_stop is not None and self._emergency_stop():
            return ProxyDecision(
                SEAT_MCP_SERVER, tool, False, REASON_EMERGENCY_STOP
            )
        policy = FirewallPolicy.from_any(self.policy)
        if policy is None:
            return ProxyDecision(SEAT_MCP_SERVER, tool, False, REASON_POLICY_UNAVAILABLE)
        allowed, reason = policy.decide(tool)
        if not allowed:
            return ProxyDecision(SEAT_MCP_SERVER, tool, allowed, reason)
        # PL15-T1-04: per-seat budget / time limit.
        moment = self._now()
        if self._window_start is None:
            self._window_start = moment
        if self._window_s is not None and (
            moment - self._window_start
        ).total_seconds() > self._window_s:
            return ProxyDecision(
                SEAT_MCP_SERVER, tool, False, REASON_TIME_LIMIT_EXCEEDED
            )
        if self._max_calls is not None and self._forwarded >= self._max_calls:
            return ProxyDecision(
                SEAT_MCP_SERVER, tool, False, REASON_BUDGET_EXCEEDED
            )
        return ProxyDecision(SEAT_MCP_SERVER, tool, allowed, reason)

    def _validate(self, tool: str, args: Mapping[str, Any]) -> str | None:
        if set(args) - set(TOOL_SCHEMAS[tool].get("properties", {})):
            return REASON_INVALID_ARGUMENTS
        if tool == TOOL_SEND:
            if not isinstance(args.get("to"), str) or not args.get("to", "").strip():
                return REASON_INVALID_ARGUMENTS
            if not isinstance(args.get("body"), str) or not args.get("body", "").strip():
                return REASON_INVALID_ARGUMENTS
        if tool in (TOOL_INBOX, TOOL_JOURNAL):
            limit = args.get("limit", 50)
            if not isinstance(limit, int) or isinstance(limit, bool):
                return REASON_INVALID_ARGUMENTS
            if limit < 1 or limit > 500:
                return REASON_INVALID_ARGUMENTS
        if tool == TOOL_INBOX and not isinstance(args.get("consume", False), bool):
            return REASON_INVALID_ARGUMENTS
        return None

    def _record(self, decision: ProxyDecision) -> bool:
        entry = AuditEntry(
            project_id=self.context.project,
            seat_id=self.context.seat_id,
            server=decision.server,
            tool=decision.tool,
            decision="allowed" if decision.allowed else "denied",
            reason=decision.reason,
            at=self._now(),
        )
        try:
            self.audit.write(entry)
            return True
        except Exception:  # noqa: BLE001 - fail closed
            return False

    # -- forwarding --------------------------------------------------
    def _forward(self, tool: str, args: Mapping[str, Any]) -> Any:
        ctx = self.context
        if tool == TOOL_SEND:
            if not ctx.messaging_enabled:
                return {"error": REASON_MESSAGING_DISABLED}
            # from_seat is stamped from identity, never from arguments.
            return ctx.send_message(
                from_seat=ctx.seat_id, to=args["to"], body=args["body"]
            )
        if tool == TOOL_INBOX:
            if not ctx.messaging_enabled:
                return {"error": REASON_MESSAGING_DISABLED}
            messages = ctx.read_inbox(
                ctx.seat_id,
                consume=bool(args.get("consume", False)),
                limit=int(args.get("limit", 50)),
            )
            return {"messages": messages}
        if tool == TOOL_PS:
            row = ctx.own_row()
            if row is None:
                return {"error": REASON_UNKNOWN_SEAT}
            # Own row only: a seat identity never sees the full roster.
            return {"seat": dict(row)}
        if tool == TOOL_JOURNAL:
            return {"records": ctx.read_journal(ctx.seat_id, limit=int(args.get("limit", 50)))}
        return {"error": "server_unknown"}  # unreachable; _decide guards


def handle_rpc(
    proxy: SeatMcpProxy,
    method: str,
    params: Mapping[str, Any] | None = None,
    request_id: int | str = 1,
) -> dict[str, Any]:
    """One JSON-RPC request -> response dict (TBR-08 shape, no transport).

    Kept transport-free so the stdio/HTTP serving loop in the CLI is a
    thin shell and tests drive the exact production path.
    """
    if method == "tools/list":
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {"tools": list_tools()},
        }
    if method == "tools/call":
        name = str((params or {}).get("name", ""))
        arguments = (params or {}).get("arguments") or {}
        if not isinstance(arguments, Mapping):
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "error": {"code": -32602, "message": "arguments must be an object"},
            }
        outcome = proxy.call(name, arguments)
        if outcome.get("allowed"):
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {"content": [{"type": "json", "json": outcome.get("result")}]},
            }
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {
                "content": [
                    {
                        "type": "text",
                        "text": f"refused: {outcome.get('reason')}",
                    }
                ],
                "isError": True,
                "reason": outcome.get("reason"),
            },
        }
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "error": {"code": -32601, "message": f"method not found: {method}"},
    }


def default_audit_sink(state_dir: Path) -> SqliteAuditSink:
    """Durable content-free audit sink (PL-15 closure, ADR-003).

    Persists rows to ``tool_call_audit`` under the seat state dir behind
    the same AuditSink protocol; a write failure fails closed upstream.
    """
    state_dir.mkdir(parents=True, exist_ok=True)
    return SqliteAuditSink(state_dir / "tool_call_audit.sqlite3")
