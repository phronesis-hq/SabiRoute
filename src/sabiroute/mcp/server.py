"""TBR-08 — one MCP Streamable HTTP surface for v1 gateway capabilities.

There is no MCP SDK server here and no second request pipeline. A client
sees one POST endpoint, authenticates with the same key as every other v1
caller, and may invoke only the fixed capabilities below. Arguments are
closed schemas: a client cannot smuggle tool definitions, provider fields
or arbitrary routing input through MCP.

PL-1 adds the read-only ``gateway.models`` capability, which answers the
same allowlist question as ``GET /v1/models`` for the calling key.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Literal

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from ..api.completions import ChatCompletionRequest, chat_completions
from ..api.model_discovery import models_payload, refuse_admin_credential
from ..security.auth import require_client_key

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/mcp",
    tags=["mcp"],
    dependencies=[Depends(require_client_key)],
)

CAPABILITY_NAME = "gateway.chat"
MODELS_CAPABILITY_NAME = "gateway.models"


class McpCallArguments(BaseModel):
    """Closed schema: only a prompt and a gateway-facing model selector."""

    prompt: str = Field(min_length=1, max_length=100_000)
    model: str = Field(min_length=1, max_length=256)
    model_config = ConfigDict(extra="forbid")


class McpModelsArguments(BaseModel):
    """Closed schema: the models capability takes no arguments."""

    model_config = ConfigDict(extra="forbid")


TOOLS: tuple[dict[str, Any], ...] = (
    {
        "name": CAPABILITY_NAME,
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
        "name": MODELS_CAPABILITY_NAME,
        "description": "List the model names this API key may call.",
        "inputSchema": {
            "type": "object",
            "additionalProperties": False,
            "properties": {},
        },
    },
)


class McpCallParams(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    arguments: dict[str, Any] = Field(default_factory=dict)


class McpRequest(BaseModel):
    jsonrpc: Literal["2.0"]
    id: int | str
    method: Literal["tools/list", "tools/call"]
    params: McpCallParams | None = None
    model_config = ConfigDict(extra="forbid")


def _rpc_result(request_id: int | str, result: dict[str, Any]) -> JSONResponse:
    return JSONResponse(
        status_code=200,
        content={"jsonrpc": "2.0", "id": request_id, "result": result},
    )


def _rpc_error(
    request_id: int | str, code: int, message: str, *, status: int = 200
) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={
            "jsonrpc": "2.0",
            "id": request_id,
            "error": {"code": code, "message": message},
        },
    )


@router.post("")
async def streamable_http(
    body: McpRequest,
    request: Request,
) -> JSONResponse:
    """Streamable HTTP: one JSON-RPC request, one JSON-RPC response."""
    if body.method == "tools/list":
        return _rpc_result(body.id, {"tools": [dict(tool) for tool in TOOLS]})

    if body.params is None or body.params.name not in (
        CAPABILITY_NAME,
        MODELS_CAPABILITY_NAME,
    ):
        return _rpc_error(body.id, -32602, "unknown capability")

    if body.params.name == MODELS_CAPABILITY_NAME:
        try:
            McpModelsArguments.model_validate(body.params.arguments)
        except Exception:
            return _rpc_error(body.id, -32602, "invalid capability arguments")
        # Same credential-class refusal as GET /v1/models.
        refuse_admin_credential(request)
        state = request.app.state.gateway
        identity = getattr(request.state, "api_identity", None)
        payload = models_payload(state, identity)
        return _rpc_result(
            body.id,
            {"content": [{"type": "text", "text": json.dumps(payload, sort_keys=True)}]},
        )

    try:
        args = McpCallArguments.model_validate(body.params.arguments)
    except Exception:
        return _rpc_error(body.id, -32602, "invalid capability arguments")

    chat_request = ChatCompletionRequest(
        model=args.model,
        messages=[{"role": "user", "content": args.prompt}],
    )
    response = await chat_completions(chat_request, request)
    if response.status_code != 200:
        return _rpc_error(
            body.id,
            -32000,
            "gateway refused the request",
            status=response.status_code,
        )
    text = ""
    try:
        decoded = json.loads(bytes(response.body))
        text = decoded["choices"][0]["message"].get("content") or ""
    except Exception:  # pragma: no cover - malformed upstream response
        logger.warning("MCP capability returned an unreadable body")
    return _rpc_result(body.id, {"content": [{"type": "text", "text": text}]})


__all__ = [
    "CAPABILITY_NAME",
    "MODELS_CAPABILITY_NAME",
    "McpRequest",
    "TOOLS",
    "router",
]
