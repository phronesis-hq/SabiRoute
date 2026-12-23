"""Client tool aliases and their closed schemas (PL-1 spec §6).

Clients only ever see the underscore aliases. The dotted gateway capability
names stay internal to the plugin <-> gateway hop.
"""

from __future__ import annotations

from typing import Any

ALIASES: dict[str, str] = {
    "sabiroute_chat": "gateway.chat",
    "sabiroute_models": "gateway.models",
}

TOOL_DEFINITIONS: tuple[dict[str, Any], ...] = (
    {
        "name": "sabiroute_chat",
        "description": "Send a prompt through SabiRoute's v1 gateway.",
        "inputSchema": {
            "type": "object",
            "additionalProperties": False,
            "required": ["prompt", "model"],
            "properties": {
                "prompt": {"type": "string"},
                "model": {"type": "string"},
            },
        },
    },
    {
        "name": "sabiroute_models",
        "description": "List the model names this SabiRoute API key may call.",
        "inputSchema": {
            "type": "object",
            "additionalProperties": False,
            "properties": {},
        },
    },
)


def capability_for(tool_name: str) -> str | None:
    """Gateway capability for a client tool alias, or None when unknown."""
    return ALIASES.get(tool_name)
