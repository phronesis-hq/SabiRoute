"""SabiRoute MCP server standalone distribution (PL-1).

A stdio MCP server built on the official ``mcp`` Python SDK that forwards
two client-safe tools to a running SabiRoute gateway's ``/mcp`` surface:
``sabiroute_chat`` -> ``gateway.chat`` and ``sabiroute_models`` ->
``gateway.models``. It is a transport bridge, not a router and not the
PL-15 controlled MCP tool proxy.
"""

from __future__ import annotations

__all__ = ["__version__"]

__version__ = "0.1.0"
