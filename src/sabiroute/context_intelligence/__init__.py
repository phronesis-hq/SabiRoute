"""SCIE — SabiRoute Context Intelligence Engine (SCIE-01, phase 64).

Contracts, configuration schema, policy engine, optimizer registry and an
observe-only inspector. This package never touches the request path in phase
64: with the ``context_intelligence`` config block absent the whole package is
disabled and existing behaviour is byte-identical (spec §4.2, §9 SCIE-01).
"""

from .contracts import (
    FailurePolicy,
    LossClass,
    OptimizationContext,
    OptimizationResult,
    Optimizer,
    OptimizerDescriptor,
)
from .errors import (
    BudgetExceeded,
    InvalidPolicy,
    OptimizerUnavailable,
    RecoveryUnavailable,
    ScieError,
    UnsupportedContent,
)

__all__ = [
    "BudgetExceeded",
    "FailurePolicy",
    "InvalidPolicy",
    "LossClass",
    "OptimizationContext",
    "OptimizationResult",
    "Optimizer",
    "OptimizerDescriptor",
    "OptimizerUnavailable",
    "RecoveryUnavailable",
    "ScieError",
    "UnsupportedContent",
]
