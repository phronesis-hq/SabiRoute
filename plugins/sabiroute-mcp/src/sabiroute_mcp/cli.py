"""Command line for the standalone ``sabiroute-mcp`` distribution (PL-1 §10).

``--version``, ``serve`` (stdio) and ``print-config`` (prints a snippet only;
never writes files).
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from collections.abc import Sequence

from . import __version__
from .gateway import ConfigError, load_settings

_USAGE = """usage: sabiroute-mcp <command>

commands:
  serve           run the stdio MCP server (MCP client launch command)
  print-config    print a client configuration snippet (never writes files)
  --version       print the package version
"""

_PRINT_CONFIG_HARNESSES = ("claude-code", "codex", "cursor")


def _snippet(harness: str) -> str:
    if harness in ("claude-code", "cursor"):
        document = {
            "mcpServers": {
                "sabiroute": {"command": "sabiroute-mcp", "args": ["serve"]}
            }
        }
        return json.dumps(document, indent=2)
    return 'mcp_servers.sabiroute = { command = "sabiroute-mcp", args = ["serve"] }\n'


def _print_config(args: Sequence[str]) -> int:
    if len(args) != 1 or args[0] not in _PRINT_CONFIG_HARNESSES:
        print(
            "usage: sabiroute-mcp print-config <claude-code|codex|cursor>",
            file=sys.stderr,
        )
        return 2
    sys.stdout.write(_snippet(args[0]))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args in (["--version"], ["-V"]):
        print(f"sabiroute-mcp {__version__}")
        return 0
    if not args or args[0] in ("-h", "--help", "help"):
        sys.stdout.write(_USAGE)
        return 0
    command, rest = args[0], args[1:]
    if command == "print-config":
        return _print_config(rest)
    if command == "serve":
        if rest:
            print("usage: sabiroute-mcp serve", file=sys.stderr)
            return 2
        try:
            settings = load_settings(os.environ)
        except ConfigError as exc:
            print(f"sabiroute-mcp: {exc}", file=sys.stderr)
            return 2
        from .server import serve

        asyncio.run(serve(settings))
        return 0
    print(_USAGE, file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
