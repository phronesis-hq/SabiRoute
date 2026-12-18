"""SCIE-04 deterministic compression engine (phase 67).

All optimizers here are pure, deterministic implementations of the
:class:`~sabiroute.context_intelligence.contracts.Optimizer` protocol:
``JsonCompactor`` (lossless), ``LogCompactor`` (lossless),
``TerminalCompactor`` (lossless), ``ContentDeduplicator`` (lossless) and
``DiffCompactor`` (reversible-lossy; needs a recovery reference).

Any failed validation returns the original input. Nothing in this package
is wired into the request path in phase 67: enablement is phase 77 (TE-4).
"""

from __future__ import annotations

from ..contracts import LossClass, OptimizerDescriptor
from ..dispatcher import OptimizerRegistry
from .base import (
    DeterministicOptimizer,
    InvalidTransform,
    TransformOutcome,
    token_estimate_text,
)
from .content_type import detect_content_type, looks_like_json, refine_type
from .deduplicator import ENVELOPE_KEY, ContentDeduplicator, restore
from .diff_compactor import DiffCompactor
from .explanations import (
    facts_from_mapping,
    format_repeated,
    render_explanation,
    unchanged_explanation,
)
from .json_compactor import JsonCompactor
from .log_compactor import LogCompactor
from .terminal_compactor import TerminalCompactor

#: The optimizer instances of this phase, in stable registration order.
OPTIMIZERS: tuple[DeterministicOptimizer, ...] = (
    JsonCompactor(),
    LogCompactor(),
    TerminalCompactor(),
    DiffCompactor(),
    ContentDeduplicator(),
)

#: Config optimizer name -> loss-class declaration. ``dedup`` is a re-export
#: of the lossless content deduplicator under a name the optimizers block
#: knows (see ``config.KNOWN_OPTIMIZER_NAMES``).
OPTIMIZER_NAMES: dict[str, LossClass] = {
    "json": LossClass.LOSSLESS,
    "logs": LossClass.LOSSLESS,
    "terminal": LossClass.LOSSLESS,
    "diffs": LossClass.REVERSIBLE_LOSSY,
    "dedup": LossClass.LOSSLESS,
}


def build_registry() -> OptimizerRegistry:
    """A fresh registry with every phase-67 optimizer registered."""

    registry = OptimizerRegistry()
    for optimizer in OPTIMIZERS:
        registry.register(optimizer.descriptor())
    return registry


def descriptors() -> tuple[OptimizerDescriptor, ...]:
    """Every phase-67 descriptor, in registration order."""

    return tuple(optimizer.descriptor() for optimizer in OPTIMIZERS)


__all__ = [
    "ENVELOPE_KEY",
    "OPTIMIZERS",
    "OPTIMIZER_NAMES",
    "ContentDeduplicator",
    "DeterministicOptimizer",
    "DiffCompactor",
    "InvalidTransform",
    "JsonCompactor",
    "LogCompactor",
    "TerminalCompactor",
    "TransformOutcome",
    "build_registry",
    "descriptors",
    "detect_content_type",
    "facts_from_mapping",
    "format_repeated",
    "looks_like_json",
    "refine_type",
    "render_explanation",
    "restore",
    "token_estimate_text",
    "unchanged_explanation",
]
