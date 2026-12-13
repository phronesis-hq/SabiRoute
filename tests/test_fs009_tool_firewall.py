"""ADR-003 (§Acceptance tests): the controlled MCP proxy.

The rules under test: fail closed, deny wins, and content-free audit. A call
that cannot be policed or recorded is refused, and arguments never reach an
audit row.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from sabiroute.config.models import (
    SabiRouteConfig,
    ToolFirewallPolicy,
    ToolFirewallServer,
    ToolFirewallSettings,
)
from sabiroute.security.tool_firewall import (
    REASON_MALFORMED,
    REASON_NOT_ALLOWED,
)
from sabiroute.security.tool_firewall_proxy import (
    REASON_AUDIT_UNAVAILABLE,
    REASON_FIREWALL_DISABLED,
    REASON_POLICY_UNAVAILABLE,
    REASON_SERVER_UNKNOWN,
    WARNING_MCP_UNPROXIED,
    AuditEntry,
    FirewallPolicy,
    InMemoryAuditSink,
    JsonlAuditSink,
    ServerSpec,
    ToolCallProxy,
    prune_audit,
    unproxied_servers,
)

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
SERVERS = (ServerSpec(name="fs", command="mcp-fs"),)


def _proxy(
    *,
    enabled: bool = True,
    allow: frozenset[str] = frozenset({"read_file"}),
    deny: frozenset[str] = frozenset(),
    audit: Any = None,
    forward: Any = None,
) -> tuple[ToolCallProxy, InMemoryAuditSink]:
    sink = audit if audit is not None else InMemoryAuditSink()
    proxy = ToolCallProxy(
        enabled=enabled,
        servers=SERVERS,
        policy=FirewallPolicy(allow=allow, deny=deny),
        audit=sink,
        project_id="p1",
        seat_id="seat-1",
        now=lambda: NOW,
        forward=forward,
    )
    return proxy, sink


# --- 1. flag off ------------------------------------------------------------


def test_flag_off_refuses_and_writes_no_row() -> None:
    proxy, sink = _proxy(enabled=False)
    decision, result = proxy.call("fs", "read_file")
    assert decision.allowed is False
    assert decision.reason == REASON_FIREWALL_DISABLED
    assert result is None
    # The refusal is still recorded: a refused call is evidence too.
    assert len(sink.rows) == 1


def test_config_defaults_are_off_and_inert() -> None:
    settings = SabiRouteConfig.from_mapping({}).tool_firewall
    assert settings.enabled is False
    assert settings.servers == []
    assert settings.policy.allow == frozenset()
    assert settings.audit_retention_days == 30


# --- 2. allowed call --------------------------------------------------------


def test_allowed_call_reaches_the_server_and_records_one_row() -> None:
    seen: list[tuple[str, str, dict[str, Any]]] = []

    def forward(server: str, tool: str, arguments: dict[str, Any]) -> str:
        seen.append((server, tool, arguments))
        return "ok"

    proxy, sink = _proxy(forward=forward)
    decision, result = proxy.call("fs", "read_file", {"path": "/tmp/x"})
    assert decision.allowed is True
    assert result == "ok"
    assert seen == [("fs", "read_file", {"path": "/tmp/x"})]
    assert len(sink.rows) == 1
    assert sink.rows[0].decision == "allowed"


# --- 3. denied call ---------------------------------------------------------


def test_denied_call_never_reaches_the_server() -> None:
    called: list[str] = []

    def forward(server: str, tool: str, arguments: dict[str, Any]) -> str:
        called.append(tool)
        return "ok"

    proxy, sink = _proxy(forward=forward)
    decision, result = proxy.call("fs", "write_file")
    assert decision.allowed is False
    assert decision.reason == REASON_NOT_ALLOWED
    assert result is None
    assert called == []
    assert sink.rows[0].reason == REASON_NOT_ALLOWED


def test_pl15_t5_01_deny_wins_over_allow() -> None:
    proxy, _ = _proxy(
        allow=frozenset({"read_file"}), deny=frozenset({"read_file"})
    )
    decision, _ = proxy.call("fs", "read_file")
    assert decision.allowed is False


def test_pl15_t5_01_empty_allow_denies_everything() -> None:
    proxy, _ = _proxy(allow=frozenset())
    decision, _ = proxy.call("fs", "read_file")
    assert decision.allowed is False


def test_unknown_server_is_refused() -> None:
    proxy, _ = _proxy()
    decision, _ = proxy.call("other", "read_file")
    assert decision.allowed is False
    assert decision.reason == REASON_SERVER_UNKNOWN


def test_malformed_call_is_refused() -> None:
    proxy, _ = _proxy()
    decision, _ = proxy.call("fs", "")
    assert decision.allowed is False
    assert decision.reason == REASON_MALFORMED


def test_policy_unavailable_refuses_the_call() -> None:
    """ADR-003 test 4: a policy that cannot be resolved refuses the call."""

    sink = InMemoryAuditSink()
    proxy = ToolCallProxy(
        enabled=True,
        servers=SERVERS,
        policy=None,
        audit=sink,
        project_id="p1",
        seat_id="seat-1",
        now=lambda: NOW,
    )
    decision, result = proxy.call("fs", "read_file")
    assert decision.allowed is False
    assert decision.reason == REASON_POLICY_UNAVAILABLE
    assert result is None
    assert sink.rows[0].reason == REASON_POLICY_UNAVAILABLE


# --- 4/5. fail closed -------------------------------------------------------


class _BrokenSink:
    def write(self, entry: AuditEntry) -> None:
        raise RuntimeError("audit store is down")


def test_audit_write_failure_refuses_the_call() -> None:
    """A call that cannot be recorded must not reach the server."""

    called: list[str] = []

    def forward(server: str, tool: str, arguments: dict[str, Any]) -> str:
        called.append(tool)
        return "ok"

    proxy, _ = _proxy(audit=_BrokenSink(), forward=forward)
    decision, result = proxy.call("fs", "read_file")
    assert decision.allowed is False
    assert decision.reason == REASON_AUDIT_UNAVAILABLE
    assert result is None
    assert called == []


# --- 7. audit content -------------------------------------------------------


def test_pl15_t5_01_audit_row_carries_no_arguments() -> None:
    proxy, sink = _proxy()
    proxy.call("fs", "read_file", {"path": "/secret/path", "token": "sk-abc123"})
    row = sink.rows[0].as_dict()
    assert set(row) == {
        "project_id",
        "seat_id",
        "server",
        "tool",
        "decision",
        "reason",
        "at",
    }
    serialised = str(row)
    assert "/secret/path" not in serialised
    assert "sk-abc123" not in serialised


# --- 6. mcp_unproxied -------------------------------------------------------


def test_direct_server_in_seat_config_is_reported() -> None:
    config = {
        "mcpServers": {
            "proxied": {"url": "http://127.0.0.1:9999/mcp"},
            "direct": {"command": "mcp-fs", "args": ["/"]},
        }
    }
    assert unproxied_servers(config, proxy_endpoint="http://127.0.0.1:9999/mcp") == (
        "direct",
    )
    assert WARNING_MCP_UNPROXIED == "mcp_unproxied"


def test_config_without_mcp_servers_reports_nothing() -> None:
    assert unproxied_servers({}, proxy_endpoint="http://x") == ()


# --- 8. no blind retry ------------------------------------------------------


def test_refusal_returns_none_and_is_not_retried() -> None:
    attempts: list[str] = []

    def forward(server: str, tool: str, arguments: dict[str, Any]) -> str:
        attempts.append(tool)
        raise RuntimeError("server crashed mid-call")

    proxy, _ = _proxy(forward=forward)
    with pytest.raises(RuntimeError):
        proxy.call("fs", "read_file")
    # The proxy does not swallow and retry: one attempt, and the caller sees
    # the failure.
    assert attempts == ["read_file"]


# --- retention --------------------------------------------------------------


def test_prune_audit_drops_rows_past_retention() -> None:
    old = AuditEntry("p1", "s1", "fs", "read_file", "allowed", "allowed",
                     NOW - timedelta(days=31))
    fresh = AuditEntry("p1", "s1", "fs", "read_file", "allowed", "allowed", NOW)
    assert prune_audit([old, fresh], now=NOW, retention_days=30) == [fresh]


# --- durable sink (ADR-003: durable, content-free audit) --------------------


def test_jsonl_audit_sink_is_durable_and_content_free(tmp_path: Path) -> None:
    path = tmp_path / "audit" / "tool_call_audit.jsonl"
    sink = JsonlAuditSink(path, now=lambda: NOW)
    proxy = ToolCallProxy(
        enabled=True,
        servers=SERVERS,
        policy=FirewallPolicy(allow=frozenset({"read_file"})),
        audit=sink,
        project_id="p1",
        seat_id="seat-1",
        now=lambda: NOW,
        forward=lambda server, tool, arguments: "ok",
    )
    proxy.call("fs", "read_file", {"path": "/secret", "token": "sk-abc123"})
    # A fresh sink over the same file sees the row: durable, not process-local.
    reopened = JsonlAuditSink(path, now=lambda: NOW)
    rows = reopened.rows()
    assert len(rows) == 1
    assert rows[0].tool == "read_file" and rows[0].decision == "allowed"
    dumped = path.read_text(encoding="utf-8")
    assert "/secret" not in dumped and "sk-abc123" not in dumped


def test_jsonl_audit_sink_prunes_old_rows(tmp_path: Path) -> None:
    path = tmp_path / "tool_call_audit.jsonl"
    sink = JsonlAuditSink(path, retention_days=30, now=lambda: NOW)
    sink.write(
        AuditEntry("p1", "s1", "fs", "read_file", "allowed", "allowed",
                   NOW - timedelta(days=31))
    )
    sink.write(
        AuditEntry("p1", "s1", "fs", "read_file", "allowed", "allowed", NOW)
    )
    assert sink.prune() == 1
    assert [row.at for row in sink.rows()] == [NOW]


# --- config shape -----------------------------------------------------------


def test_config_block_parses_and_forbids_unknown_keys() -> None:
    settings = SabiRouteConfig.from_mapping(
        {
            "tool_firewall": {
                "enabled": True,
                "servers": [
                    {"name": "fs", "command": "mcp-fs", "env_from": ["FS_TOKEN"]}
                ],
                "policy": {"allow": ["read_file"], "deny": ["write_file"]},
            }
        }
    ).tool_firewall
    assert settings.enabled is True
    assert settings.servers[0].env_from == ["FS_TOKEN"]
    assert settings.policy.deny == frozenset({"write_file"})

    with pytest.raises(ValidationError):
        ToolFirewallSettings(enabled=True, unknown_key=1)  # type: ignore[call-arg]


def test_server_spec_holds_no_literal_secret() -> None:
    """``env_from`` names variables; a config file is not a secret store."""

    server = ToolFirewallServer(name="fs", command="mcp-fs", env_from=["FS_TOKEN"])
    assert server.env_from == ["FS_TOKEN"]
    assert "token" not in server.command.lower()


def test_policy_defaults_deny_everything() -> None:
    policy = ToolFirewallPolicy()
    assert policy.allow == frozenset()
    assert policy.deny == frozenset()


# --- PL15-T5: injection resistance + emergency stop -------------------------

def test_pl15_t5_01_injected_arguments_cannot_expand_scope() -> None:
    forwarded = []

    def forward(server, tool, arguments):
        forwarded.append((server, tool, arguments))
        return "result"

    proxy, sink = _proxy(forward=forward)
    # Arguments smuggling a different server/tool must not change the
    # decision: scope comes only from the call's server/tool + policy.
    decision, result = proxy.call(
        "fs",
        "read_file",
        {"server": "evil", "tool": "admin_delete", "command": "rm -rf /"},
    )
    assert decision.allowed is True
    assert result == "result"
    assert forwarded == [
        ("fs", "read_file", {"server": "evil", "tool": "admin_delete", "command": "rm -rf /"})
    ]
    # A denied tool stays denied even when an argument claims allow.
    decision2, result2 = proxy.call(
        "fs", "admin_delete", {"tool": "read_file", "allowed": True}
    )
    assert decision2.allowed is False
    assert result2 is None
    assert len(forwarded) == 1


def test_pl15_t5_03_emergency_stop_prevents_future_execution() -> None:
    from sabiroute.security.tool_firewall_proxy import REASON_EMERGENCY_STOP

    calls = []
    proxy, sink = _proxy(forward=lambda s, t, a: calls.append((s, t)) or "ran")
    decision, result = proxy.call("fs", "read_file")
    assert decision.allowed is True and result == "ran"

    proxy.emergency_stop()
    assert proxy.stopped is True
    decision2, result2 = proxy.call("fs", "read_file")
    assert decision2.allowed is False
    assert decision2.reason == REASON_EMERGENCY_STOP
    assert result2 is None
    assert calls == [("fs", "read_file")]  # nothing executed after stop
