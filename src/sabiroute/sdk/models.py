"""Typed wire models for the frozen SabiRoute contract (PL12-T0-01)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


def _get_str(payload: dict[str, Any], key: str) -> str | None:
    value = payload.get(key)
    return value if isinstance(value, str) else None


def _first(payload: dict[str, Any]) -> dict[str, Any]:
    choices = payload.get("choices")
    if isinstance(choices, list) and choices and isinstance(choices[0], dict):
        return choices[0]
    return {}


@dataclass(frozen=True)
class Model:
    id: str
    object: str = "model"
    owned_by: str | None = None


@dataclass(frozen=True)
class ChatCompletion:
    """A ``/v1/chat/completions`` response, fields verbatim from the wire."""

    id: str | None
    model: str | None
    content: str | None
    finish_reason: str | None
    usage: dict[str, Any] | None
    raw: dict[str, Any]

    @classmethod
    def from_wire(cls, payload: dict[str, Any]) -> ChatCompletion:
        first = _first(payload)
        message = first.get("message")
        if not isinstance(message, dict):
            message = {}
        usage = payload.get("usage")
        return cls(
            id=_get_str(payload, "id"),
            model=_get_str(payload, "model"),
            content=_get_str(message, "content"),
            finish_reason=_get_str(first, "finish_reason"),
            usage=usage if isinstance(usage, dict) else None,
            raw=payload,
        )


@dataclass(frozen=True)
class ChatCompletionChunk:
    """One streamed ``chat.completion.chunk`` delta."""

    content: str | None
    finish_reason: str | None
    raw: dict[str, Any]

    @classmethod
    def from_wire(cls, payload: dict[str, Any]) -> ChatCompletionChunk:
        first = _first(payload)
        delta = first.get("delta")
        if not isinstance(delta, dict):
            delta = {}
        return cls(
            content=_get_str(delta, "content"),
            finish_reason=_get_str(first, "finish_reason"),
            raw=payload,
        )


@dataclass(frozen=True)
class QuotaUsage:
    """Typed view over ``/admin/usage`` totals (PL12-T1-04)."""

    totals: dict[str, Any]
    raw: dict[str, Any]

    @classmethod
    def from_wire(cls, payload: dict[str, Any]) -> QuotaUsage:
        totals = payload.get("totals")
        return cls(
            totals=totals if isinstance(totals, dict) else {},
            raw=payload,
        )
