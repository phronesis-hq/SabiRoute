"""HTTP forwarder from the stdio bridge to the gateway's ``/mcp`` surface.

Reuses ``httpx2``, the HTTP client the official ``mcp`` SDK already depends
on (BE-PL1-08), instead of adding a second HTTP dependency. Secrets are sent
only in the Authorization header and never logged.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Any

import httpx2

logger = logging.getLogger("sabiroute_mcp")

DEFAULT_GATEWAY_URL = "http://127.0.0.1:8000"
DEFAULT_TIMEOUT_S = 120.0
MAX_RESPONSE_BYTES = 1024 * 1024


class ConfigError(RuntimeError):
    """Fatal configuration problem; message names the variable, never its value."""


class GatewayError(Exception):
    """Gateway refusal or transport failure, as a JSON-RPC error code/message."""

    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class Settings:
    gateway_url: str
    api_key: str
    timeout_s: float


def load_settings(env: Any) -> Settings:
    """Read environment settings; never echo the key in any message."""
    api_key = (env.get("SABIROUTE_API_KEY") or "").strip()
    if not api_key:
        raise ConfigError("SABIROUTE_API_KEY is required")
    gateway_url = (env.get("SABIROUTE_GATEWAY_URL") or DEFAULT_GATEWAY_URL).strip()
    raw_timeout = (env.get("SABIROUTE_MCP_TIMEOUT_S") or "").strip()
    timeout_s = DEFAULT_TIMEOUT_S
    if raw_timeout:
        try:
            timeout_s = float(raw_timeout)
        except ValueError:
            raise ConfigError("SABIROUTE_MCP_TIMEOUT_S must be a number") from None
        if not timeout_s > 0:
            raise ConfigError("SABIROUTE_MCP_TIMEOUT_S must be positive")
    return Settings(gateway_url=gateway_url, api_key=api_key, timeout_s=timeout_s)


def _content_text(result: dict[str, Any]) -> str:
    content = result.get("content")
    if isinstance(content, list):
        for item in content:
            if isinstance(item, dict) and item.get("type") == "text":
                text = item.get("text")
                if isinstance(text, str):
                    return text
    return ""


def forward_tool(
    settings: Settings, capability: str, arguments: dict[str, Any]
) -> str:
    """Call one gateway capability over ``POST /mcp`` and return its text."""
    url = settings.gateway_url.rstrip("/") + "/mcp"
    body = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": capability, "arguments": arguments},
    }
    headers = {"Authorization": f"Bearer {settings.api_key}"}
    try:
        with httpx2.Client(timeout=settings.timeout_s) as client:
            response = client.post(url, json=body, headers=headers)
    except Exception:  # noqa: BLE001 - any transport fault fails closed, no detail leak
        raise GatewayError(-32000, "gateway unreachable") from None
    if len(response.content) > MAX_RESPONSE_BYTES:
        raise GatewayError(-32000, "gateway response too large")
    if response.status_code != 200:
        raise GatewayError(
            -32000, f"gateway refused the request (status {response.status_code})"
        )
    try:
        payload = response.json()
    except (ValueError, json.JSONDecodeError):
        raise GatewayError(-32000, "gateway returned an unreadable response") from None
    if not isinstance(payload, dict):
        raise GatewayError(-32000, "gateway returned an unreadable response")
    error = payload.get("error")
    if isinstance(error, dict):
        code = error.get("code")
        message = error.get("message")
        raise GatewayError(
            code if isinstance(code, int) else -32000,
            message if isinstance(message, str) else "gateway refused the request",
        )
    result = payload.get("result")
    return _content_text(result if isinstance(result, dict) else {})
