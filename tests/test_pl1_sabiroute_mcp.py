"""PL-1: standalone ``sabiroute-mcp`` plugin unit and SDK-integration tests."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from sabiroute.mcp.server import TOOLS as GATEWAY_TOOLS
from sabiroute.mcp.server import McpCallArguments, McpModelsArguments

REPO = Path(__file__).resolve().parents[1]
PLUGIN = REPO / "plugins" / "sabiroute-mcp"
SRC = PLUGIN / "src"

if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from sabiroute_mcp import __version__, mapping  # noqa: E402
from sabiroute_mcp.gateway import (  # noqa: E402
    ConfigError,
    GatewayError,
    Settings,
    forward_tool,
    load_settings,
)
from sabiroute_mcp.server import _call_tool, _list_tools  # noqa: E402

# --------------------------------------------------------------------------- #
# Unit: alias map and schemas
# --------------------------------------------------------------------------- #


def test_alias_map_is_exactly_the_two_closed_tools() -> None:
    assert mapping.ALIASES == {
        "sabiroute_chat": "gateway.chat",
        "sabiroute_models": "gateway.models",
    }
    assert set(mapping.ALIASES) == {"sabiroute_chat", "sabiroute_models"}
    assert all(not name.startswith("gateway.") for name in mapping.ALIASES)


def test_dotted_and_unknown_names_have_no_capability() -> None:
    for name in ("gateway.chat", "gateway.models", "sabiroute_usage", "", "nope"):
        assert mapping.capability_for(name) is None


def test_tool_list_schema_equals_gateway_capability_schema() -> None:
    listed = _list_tools()
    gateway_by_name = {tool["name"]: tool for tool in GATEWAY_TOOLS}
    assert [tool.name for tool in listed.tools] == ["sabiroute_chat", "sabiroute_models"]
    for tool in listed.tools:
        capability = mapping.ALIASES[tool.name]
        assert tool.input_schema == gateway_by_name[capability]["inputSchema"]
        assert tool.input_schema["additionalProperties"] is False


def test_gateway_argument_models_reject_tenant_and_extra_fields() -> None:
    with pytest.raises(ValidationError):
        McpCallArguments(prompt="x", model="m", tenant_id="t")
    with pytest.raises(ValidationError):
        McpModelsArguments(tenant_id="t")
    with pytest.raises(ValidationError):
        McpCallArguments(prompt="", model="m")


# --------------------------------------------------------------------------- #
# Unit: forwarding
# --------------------------------------------------------------------------- #


class _FakeResponse:
    def __init__(self, status: int, body: Any, raw: bytes | None = None) -> None:
        self.status_code = status
        self._body = body
        self.content = raw if raw is not None else json.dumps(body).encode()
        self.text = self.content.decode("utf-8", "replace")

    def json(self) -> Any:
        return self._body


class _FakeClient:
    def __init__(self, response: Any) -> None:
        self._response = response
        self.calls: list[tuple[str, dict, dict]] = []

    def __enter__(self) -> _FakeClient:
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def post(self, url: str, json: dict | None = None, headers: dict | None = None) -> Any:
        self.calls.append((url, json or {}, headers or {}))
        if isinstance(self._response, Exception):
            raise self._response
        return self._response


def _ok(text: str) -> _FakeResponse:
    result = {"content": [{"type": "text", "text": text}]}
    return _FakeResponse(200, {"jsonrpc": "2.0", "id": 1, "result": result})


def _settings() -> Settings:
    return Settings(gateway_url="http://127.0.0.1:8000", api_key="sk-client-secret", timeout_s=5.0)


def test_forward_maps_arguments_unchanged_under_dotted_capability(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _FakeClient(_ok("hello"))
    monkeypatch.setattr("sabiroute_mcp.gateway.httpx2.Client", lambda **kw: fake)
    out = forward_tool(_settings(), "gateway.chat", {"prompt": "hi", "model": "demo"})
    assert out == "hello"
    url, body, headers = fake.calls[0]
    assert url == "http://127.0.0.1:8000/mcp"
    assert body == {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": "gateway.chat", "arguments": {"prompt": "hi", "model": "demo"}},
    }
    assert headers == {"Authorization": "Bearer sk-client-secret"}


def test_non_200_becomes_minus_32000_with_status_not_upstream_body(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _FakeClient(_FakeResponse(403, {"detail": "SECRET upstream body"}))
    monkeypatch.setattr("sabiroute_mcp.gateway.httpx2.Client", lambda **kw: fake)
    with pytest.raises(GatewayError) as excinfo:
        forward_tool(_settings(), "gateway.chat", {"prompt": "hi", "model": "x"})
    assert excinfo.value.code == -32000
    assert "403" in excinfo.value.message
    assert "SECRET" not in excinfo.value.message


def test_unreachable_gateway_and_size_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "sabiroute_mcp.gateway.httpx2.Client",
        lambda **kw: _FakeClient(ConnectionError("boom")),
    )
    with pytest.raises(GatewayError) as excinfo:
        forward_tool(_settings(), "gateway.models", {})
    assert excinfo.value.code == -32000
    oversized = _FakeResponse(200, {}, raw=b"x" * (1024 * 1024 + 1))
    monkeypatch.setattr(
        "sabiroute_mcp.gateway.httpx2.Client",
        lambda **kw: _FakeClient(oversized),
    )
    with pytest.raises(GatewayError) as excinfo:
        forward_tool(_settings(), "gateway.models", {})
    assert "too large" in excinfo.value.message


def test_timeout_is_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}

    def _factory(**kw: Any) -> _FakeClient:
        seen.update(kw)
        return _FakeClient(_ok("ok"))

    monkeypatch.setattr("sabiroute_mcp.gateway.httpx2.Client", _factory)
    forward_tool(Settings("http://127.0.0.1:8000", "k", 7.5), "gateway.models", {})
    assert seen["timeout"] == 7.5


def test_call_tool_dotted_name_refused_as_invalid_params(monkeypatch: pytest.MonkeyPatch) -> None:
    called = []
    monkeypatch.setattr(
        "sabiroute_mcp.server.forward_tool",
        lambda *a, **k: called.append((a, k)) or "x",
    )

    class _Params:
        def __init__(self, name: str, arguments: Any) -> None:
            self.name = name
            self.arguments = arguments

    for name in ("gateway.chat", "gateway.models", "unknown"):
        result = _call_tool(_settings(), _Params(name, {"prompt": "x", "model": "m"}))
        assert getattr(result, "code", None) == -32602
    assert called == []


def test_call_tool_alias_forwards_and_returns_text(monkeypatch: pytest.MonkeyPatch) -> None:
    seen = []

    def _forward(settings: Settings, capability: str, arguments: dict) -> str:
        seen.append((capability, arguments))
        return "answer"

    monkeypatch.setattr("sabiroute_mcp.server.forward_tool", _forward)

    class _Params:
        def __init__(self, name: str, arguments: dict) -> None:
            self.name = name
            self.arguments = arguments

    result = _call_tool(_settings(), _Params("sabiroute_chat", {"prompt": "p", "model": "m"}))
    assert result.content[0].text == "answer"
    assert seen == [("gateway.chat", {"prompt": "p", "model": "m"})]
    result = _call_tool(_settings(), _Params("sabiroute_models", {}))
    assert result.content[0].text == "answer"
    assert seen[-1] == ("gateway.models", {})


# --------------------------------------------------------------------------- #
# Unit: configuration, CLI, packaging
# --------------------------------------------------------------------------- #


def test_missing_key_names_variable_not_value() -> None:
    with pytest.raises(ConfigError) as excinfo:
        load_settings({})
    assert "SABIROUTE_API_KEY" in str(excinfo.value)
    with pytest.raises(ConfigError) as excinfo:
        load_settings({"SABIROUTE_API_KEY": "sk-very-secret", "SABIROUTE_MCP_TIMEOUT_S": "abc"})
    assert "sk-very-secret" not in str(excinfo.value)


def test_settings_defaults() -> None:
    settings = load_settings({"SABIROUTE_API_KEY": "k"})
    assert settings.gateway_url == "http://127.0.0.1:8000"
    assert settings.timeout_s == 120.0


def _cli(*args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    base = {k: v for k, v in os.environ.items() if not k.startswith("SABIROUTE_")}
    base["PYTHONPATH"] = str(SRC)
    if env:
        base.update(env)
    return subprocess.run(
        [sys.executable, "-m", "sabiroute_mcp.cli", *args],
        capture_output=True,
        text=True,
        env=base,
        timeout=30,
    )


def test_cli_version_and_print_config_stdout_only() -> None:
    assert _cli("--version").stdout.strip() == f"sabiroute-mcp {__version__}"
    for harness in ("claude-code", "cursor"):
        out = _cli("print-config", harness)
        assert out.returncode == 0
        doc = json.loads(out.stdout)
        assert doc["mcpServers"]["sabiroute"] == {"command": "sabiroute-mcp", "args": ["serve"]}
    codex = _cli("print-config", "codex")
    assert codex.returncode == 0
    assert 'mcp_servers.sabiroute = { command = "sabiroute-mcp", args = ["serve"] }' in codex.stdout
    assert _cli("print-config", "unknown").returncode == 2


def test_cli_serve_without_key_exits_2_naming_variable() -> None:
    env = {k: v for k, v in os.environ.items() if not k.startswith("SABIROUTE_")}
    env["PYTHONPATH"] = str(SRC)
    proc = subprocess.run(
        [sys.executable, "-m", "sabiroute_mcp.cli", "serve"],
        capture_output=True,
        text=True,
        env=env,
        timeout=30,
    )
    assert proc.returncode == 2
    assert "SABIROUTE_API_KEY" in proc.stderr
    assert proc.stdout == ""


def test_packaging_manifest_matches_index_shape() -> None:
    manifest = json.loads((PLUGIN / "plugin.json").read_text())
    assert manifest == {
        "name": "sabiroute-mcp",
        "version": __version__,
        "description": "SabiRoute MCP server: stdio bridge to the gateway MCP surface",
        "cli_command": "sabiroute-mcp",
        "api_version": 1,
    }
    project = tomllib.loads((PLUGIN / "pyproject.toml").read_text())
    meta = project["project"]
    assert meta["name"] == "sabiroute-mcp"
    assert meta["version"] == __version__
    assert meta["requires-python"] == ">=3.11,<3.14"
    assert meta["dependencies"] == ["mcp>=2.4,<3", "httpx2>=2.13.1"]
    assert meta["scripts"] == {"sabiroute-mcp": "sabiroute_mcp.cli:main"}
    assert meta["entry-points"]["sabiroute.harness_plugins"] == {
        "sabiroute-mcp": "sabiroute_mcp.plugin:plugin"
    }
    build = project["build-system"]
    assert build["build-backend"] == "hatchling.build"


def test_entry_point_factory_is_side_effect_free() -> None:
    code = (
        f"import sys; sys.path.insert(0, {str(SRC)!r});"
        "import sabiroute_mcp.plugin as p; d = p.plugin();"
        "assert d.name == 'sabiroute-mcp' and d.api_version == 1;"
        "assert d.cli_command == 'sabiroute-mcp';"
        "assert 'mcp' not in sys.modules and 'httpx2' not in sys.modules; print('ok')"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == "ok"


def test_key_never_logged_by_server(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    class _Params:
        name = "sabiroute_chat"
        arguments = {"prompt": "TOPSECRET_PROMPT", "model": "m"}

    def _boom(settings: Settings, capability: str, arguments: dict) -> str:
        raise GatewayError(-32000, "gateway unreachable")

    monkeypatch.setattr("sabiroute_mcp.server.forward_tool", _boom)
    with caplog.at_level("DEBUG", logger="sabiroute_mcp"):
        _call_tool(_settings(), _Params())
    text = "\n".join(record.getMessage() for record in caplog.records)
    assert "TOPSECRET_PROMPT" not in text
    assert "sk-client-secret" not in text
    assert "sabiroute_chat" in text
