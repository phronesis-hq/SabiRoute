"""Structured SCIE error types (spec §3.3 "structured validation errors").

Every error carries a stable ``code`` so callers can branch on it without
parsing message text. Messages never embed request content or secrets.
"""

from __future__ import annotations

CODE_INVALID_POLICY = "scie_invalid_policy"
CODE_OPTIMIZER_UNAVAILABLE = "scie_optimizer_unavailable"
CODE_UNSUPPORTED_CONTENT = "scie_unsupported_content"
CODE_BUDGET_EXCEEDED = "scie_budget_exceeded"
CODE_RECOVERY_UNAVAILABLE = "scie_recovery_unavailable"


class ScieError(Exception):
    """Base class for every structured SCIE failure."""

    code: str = "scie_error"

    def __init__(self, message: str, *, detail: dict[str, object] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.detail = detail or {}


class InvalidPolicy(ScieError):
    """Policy or configuration settings were rejected."""

    code = CODE_INVALID_POLICY


class OptimizerUnavailable(ScieError):
    """A configured optimizer name is unknown, or its version is not registered."""

    code = CODE_OPTIMIZER_UNAVAILABLE


class UnsupportedContent(ScieError):
    """The content segment is not eligible for the requested transform."""

    code = CODE_UNSUPPORTED_CONTENT


class BudgetExceeded(ScieError):
    """A time or size budget was hit; the transform must not continue."""

    code = CODE_BUDGET_EXCEEDED


class RecoveryUnavailable(ScieError):
    """A lossy transform cannot run because no recovery object is available."""

    code = CODE_RECOVERY_UNAVAILABLE
