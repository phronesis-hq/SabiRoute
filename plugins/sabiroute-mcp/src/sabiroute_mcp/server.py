"""Official ``mcp`` SDK stdio server, forwarding aliases to the gateway (PL-1).

The SDK owns ``initialize``, ``notifications/initialized`` and framing. This
module only serves ``tools/list`` (the two client aliases) and ``tools/call``
(alias -> gateway capability hop). Stdout carries MCP protocol only; all
logging goes to stderr and is content-free (alias, capability, outcome,
latency — never prompts, output or the key).
"""

from __future__ import annotations

import logging
import sys
import time
from typing import Any

from mcp import types
from mcp.server import Server
from mcp.server.stdio import stdio_server

from . import __version__
from .gateway import GatewayError, Settings, forward_tool
from .mapping import TOOL_DEFINITIONS, capability_for

logger = logging.getLogger("sabiroute_mcp")


def _list_tools() -> types.ListToolsResult:
    return types.ListToolsResult(
        tools=[
            types.Tool(
                name=definition["name"],
                description=definition["description"],
                input_schema=definition["inputSchema"],
            )
            for definition in TOOL_DEFINITIONS
        ]
    )


def _call_tool(settings: Settings, params: Any) -> Any:
    started = time.monotonic()
    tool_name = str(getattr(params, "name", ""))
    capability = capability_for(tool_name)
    if capability is None:
        logger.warning("tools/call tool=%r outcome=refused reason=unknown_tool", tool_name)
        # Dotted gateway names and unknown tools are refused here.
        return types.ErrorData(code=types.INVALID_PARAMS, message="unknown tool")
    arguments = getattr(params, "arguments", None) or {}
    if not isinstance(arguments, dict):
        logger.warning("tools/call tool=%s outcome=refused reason=bad_arguments", tool_name)
        return types.ErrorData(
            code=types.INVALID_PARAMS, message="arguments must be an object"
        )
    try:
        text = forward_tool(settings, capability, arguments)
    except GatewayError as exc:
        logger.info(
            "tools/call tool=%s capability=%s outcome=error code=%s latency_ms=%d",
            tool_name,
            capability,
            exc.code,
            int((time.monotonic() - started) * 1000),
        )
        return types.ErrorData(code=exc.code, message=exc.message)
    logger.info(
        "tools/call tool=%s capability=%s outcome=ok latency_ms=%d",
        tool_name,
        capability,
        int((time.monotonic() - started) * 1000),
    )
    return types.CallToolResult(content=[types.TextContent(type="text", text=text)])


def build_server(settings: Settings) -> Server:
    """Build the SDK server bound to one gateway settings object."""

    async def on_list_tools(_ctx: Any, _params: Any) -> types.ListToolsResult:
        return _list_tools()

    async def on_call_tool(_ctx: Any, params: Any) -> Any:
        return _call_tool(settings, params)

    return Server(
        name="sabiroute-mcp",
        version=__version__,
        on_list_tools=on_list_tools,
        on_call_tool=on_call_tool,
    )


async def serve(settings: Settings) -> None:
    """Run the stdio MCP loop until stdin closes."""
    logging.basicConfig(
        stream=sys.stderr,
        level=logging.INFO,
        format="%(levelname)s %(name)s %(message)s",
    )
    # Keep stderr to the plugin's own content-free lines: the HTTP stack's
    # per-request INFO lines (URL only) are noise for harness logs.
    for noisy in ("httpx2", "httpcore2"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    server = build_server(settings)
    options = server.create_initialization_options()
    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, options)
