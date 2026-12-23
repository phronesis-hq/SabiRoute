"""PL-1 live-gateway proof: official MCP SDK stdio client against the plugin.

The plugin is installed from source in a fresh clean venv and launched over
stdio with the client key supplied only in its environment. Every call
travels plugin -> POST <gateway>/mcp on a real running SabiRoute process.

Usage:
    python pl1_live_client_check.py <sabiroute-mcp> <key-a> <gateway url>

Env: PL1_KEY_B (second tenant), PL1_BAD_KEY, PL1_ADMIN_KEY, PL1_STDERR_LOG
"""

from __future__ import annotations

import asyncio
import json
import os
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


def _errlog() -> object:
    path = os.environ.get("PL1_STDERR_LOG")
    if path:
        return open(path, "a", encoding="utf-8")
    return sys.stderr


async def _open(command: str, key: str, url: str):
    params = StdioServerParameters(
        command=command,
        args=["serve"],
        env={**os.environ, "SABIROUTE_API_KEY": key, "SABIROUTE_GATEWAY_URL": url},
    )
    return stdio_client(params, errlog=_errlog())


async def _refused(call, label: str) -> None:
    try:
        result = await call
    except Exception as exc:  # MCPError or any refusal
        print(f"{label}: refused ({type(exc).__name__})")
        return
    is_error = bool(getattr(result, "isError", False) or getattr(result, "is_error", False))
    assert is_error, f"{label}: expected refusal, got {result}"
    print(f"{label}: refused (isError)")


async def _tenant_session(command: str, url: str, key: str, own: str, other: str, label: str) -> None:
    async with await _open(command, key, url) as (read, write):
        async with ClientSession(read, write) as session:
            init = await session.initialize()
            print(f"[{label}] server: {init.server_info.name} {init.server_info.version}")
            assert init.server_info.name == "sabiroute-mcp", init.server_info
            assert init.server_info.version == "0.1.0", init.server_info

            tools = await session.list_tools()
            names = [tool.name for tool in tools.tools]
            print(f"[{label}] tools: {names}")
            assert names == ["sabiroute_chat", "sabiroute_models"], names
            assert "sabiroute_usage" not in names
            assert all(not name.startswith("gateway.") for name in names)
            by_name = {tool.name: tool for tool in tools.tools}
            chat_schema = by_name["sabiroute_chat"].input_schema
            models_schema = by_name["sabiroute_models"].input_schema
            assert chat_schema["additionalProperties"] is False
            assert set(chat_schema["properties"]) == {"prompt", "model"}
            assert set(chat_schema["required"]) == {"prompt", "model"}
            assert models_schema["additionalProperties"] is False
            assert models_schema.get("properties", {}) == {}

            models = await session.call_tool("sabiroute_models", {})
            listed_text = models.content[0].text
            print(f"[{label}] models: {listed_text}")
            ids = [item["id"] for item in json.loads(listed_text)["data"]]
            assert ids == [own], (label, ids)

            chat = await session.call_tool("sabiroute_chat", {"prompt": f"ping from {label}", "model": own})
            text = chat.content[0].text
            print(f"[{label}] chat: {text[:200]}")
            assert text == f"live provider reply to: ping from {label}", text

            await _refused(session.call_tool("gateway.chat", {"prompt": "x", "model": own}), f"[{label}] dotted gateway.chat")
            await _refused(session.call_tool("gateway.models", {}), f"[{label}] dotted gateway.models")
            await _refused(session.call_tool("sabiroute_usage", {}), f"[{label}] unknown sabiroute_usage")
            await _refused(
                session.call_tool("sabiroute_chat", {"prompt": "x", "model": own, "tenant_id": "tenant-b"}),
                f"[{label}] tenant argument",
            )
            await _refused(
                session.call_tool("sabiroute_chat", {"prompt": "x", "model": "not-allowed"}),
                f"[{label}] model outside allowlist",
            )
            # Tenant isolation: the other tenant's model is not callable.
            await _refused(
                session.call_tool("sabiroute_chat", {"prompt": "x", "model": other}),
                f"[{label}] other tenant model {other}",
            )


async def _key_refused(command: str, url: str, key: str, label: str) -> None:
    async with await _open(command, key, url) as (read, write):
        async with ClientSession(read, write) as session:
            init = await session.initialize()
            assert init.server_info.name == "sabiroute-mcp"
            await _refused(session.call_tool("sabiroute_models", {}), label)
            await _refused(session.call_tool("sabiroute_chat", {"prompt": "x", "model": "live-a"}), f"{label} chat")


async def main() -> None:
    command, key_a, url = sys.argv[1], sys.argv[2], sys.argv[3]
    key_b = os.environ["PL1_KEY_B"]

    await _tenant_session(command, url, key_a, "live-a", "live-b", "tenant-a")
    await _tenant_session(command, url, key_b, "live-b", "live-a", "tenant-b")

    if bad := os.environ.get("PL1_BAD_KEY"):
        await _key_refused(command, url, bad, "bad key")
    if admin := os.environ.get("PL1_ADMIN_KEY"):
        await _key_refused(command, url, admin, "admin key")

    print("LIVE CLIENT CHECK PASS")


if __name__ == "__main__":
    asyncio.run(main())
