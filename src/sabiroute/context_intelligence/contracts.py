"""Core contracts (spec §3.3).

Optimizer input is treated as immutable: an optimizer never mutates the
request or context object, it returns a new :class:`OptimizationResult`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Protocol


class LossClass(StrEnum):
    """What the transform does to the information it touches (§3.3)."""

    LOSSLESS = "lossless"
    REVERSIBLE_LOSSY = "reversible_lossy"
    IRREVERSIBLE_LOSSY = "irreversible_lossy"


class FailurePolicy(StrEnum):
    """What the pipeline does when the optimizer fails mid-run."""

    SKIP = "skip"  # drop the transform, pass original content through
    FAIL_CLOSED = "fail_closed"  # refuse the request


@dataclass(frozen=True)
class OptimizationContext:
    """Everything an optimizer is allowed to know about the request."""

    tenant_id: str | None
    request_id: str
    provider: str | None
    model: str | None
    workload: str
    query: str | None
    token_budget: int | None
    cache_sensitive: bool
    content_type: str
    sensitivity: str = "normal"
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class OptimizerDescriptor:
    """The production declaration an optimizer makes about itself (§3.3).

    ``recovery_compatibility_version`` is the version of the stored recovery
    object this optimizer reads and writes; a mismatch means the optimizer
    must refuse, not reinterpret (§6.5).
    """

    name: str
    version: str
    loss_class: LossClass
    deterministic: bool
    max_execution_time_ms: int
    max_input_bytes: int
    supported_content_types: frozenset[str]
    failure_policy: FailurePolicy = FailurePolicy.SKIP
    #: Names of optimizers whose effects would conflict if stacked together.
    conflicts_with: frozenset[str] = frozenset()
    recovery_compatibility_version: str | None = None


@dataclass
class OptimizationResult:
    """The outcome of one optimizer run; ``content`` is a new object."""

    content: Any
    applied: bool
    optimizer: str
    strategy: str
    original_token_estimate: int
    optimized_token_estimate: int
    recovery_ref: str | None = None
    reversible: bool = True
    #: Version of the recovery-object format written, when recovery exists.
    recovery_object_version: str | None = None
    #: Human-readable explanation of what changed (spec §3.3).
    change_explanation: str | None = None
    warnings: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


class Optimizer(Protocol):
    """The small common interface (§3.3). Implementations are stateless."""

    name: str

    def descriptor(self) -> OptimizerDescriptor: ...

    def supports(self, context: OptimizationContext, content: Any) -> bool: ...

    async def optimize(
        self, context: OptimizationContext, content: Any
    ) -> OptimizationResult: ...
