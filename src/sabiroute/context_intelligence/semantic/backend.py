"""SCIE-11 semantic backend protocol (phase 74, spec §9 SCIE-11).

The rest of the system depends only on this protocol; concrete backends
(LLMLingua-2, local or remote) are optional and disabled by default.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable


class BackendUnavailable(RuntimeError):
    """The configured backend cannot run (missing package/model/endpoint)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class BackendUsage:
    """Resource use reported by a backend; ``None`` means unknown."""

    input_tokens: int | None = None
    output_tokens: int | None = None
    wall_ms: float | None = None
    provider_reported_cost_micro: Any = None


@dataclass(frozen=True)
class SemanticOutput:
    """Backend result: the compressed text plus usage/cost metadata."""

    text: str
    usage: BackendUsage = field(default_factory=BackendUsage)
    metadata: Mapping[str, Any] = field(default_factory=dict)


@runtime_checkable
class SemanticBackend(Protocol):
    backend_id: str
    version: str

    def available(self) -> bool: ...

    def compress(self, text: str, options: Mapping[str, Any]) -> SemanticOutput: ...
