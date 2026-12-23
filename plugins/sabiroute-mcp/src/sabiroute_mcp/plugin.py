"""Distribution entry point for the standalone SabiRoute MCP server (PL-1).

``plugin`` is the factory registered under ``sabiroute.harness_plugins``.
It is pure: importing this module loads no gateway modules, no MCP SDK and
touches no state, so host discovery stays side-effect free.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class HarnessPlugin:
    """Descriptor shape the host discovery validates (API v1)."""

    name: str
    version: str
    api_version: int
    cli_command: str
    description: str = ""


def plugin() -> HarnessPlugin:
    """Entry-point factory for the standalone ``sabiroute-mcp`` distribution."""
    from . import __version__

    return HarnessPlugin(
        name="sabiroute-mcp",
        version=__version__,
        api_version=1,
        cli_command="sabiroute-mcp",
        description="SabiRoute MCP server: stdio bridge to the gateway MCP surface",
    )
