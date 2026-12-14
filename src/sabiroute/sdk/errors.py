"""Typed SDK errors (PL12-T0-02, PL12-T2-01, PL12-T2-04).

The API key is never stored on an exception instance and never rendered:
messages pass through :func:`redact` so an echoed credential cannot leak
into ``repr``, logs, or test output.
"""

from __future__ import annotations


def redact(text: str, secret: str | None) -> str:
    """Remove every occurrence of ``secret`` from ``text`` (PL12-T2-01)."""
    if secret:
        return text.replace(secret, "[redacted]")
    return text


class SabiRouteError(Exception):
    """Base SDK error. Carries the gateway's typed status category."""

    status_code: int | None = None
    error_type: str | None = None
    retryable: bool = False
    retry_after_seconds: float | None = None

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        error_type: str | None = None,
        retryable: bool = False,
        retry_after_seconds: float | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        if status_code is not None:
            self.status_code = status_code
        if error_type is not None:
            self.error_type = error_type
        self.retryable = retryable
        self.retry_after_seconds = retry_after_seconds

    def __repr__(self) -> str:
        return (
            f"{type(self).__name__}(status_code={self.status_code!r}, "
            f"error_type={self.error_type!r}, message={self.message!r})"
        )


class SabiRouteAPIError(SabiRouteError):
    """A typed gateway denial or other HTTP error (PL12-T2-04)."""


class SabiRouteAuthenticationError(SabiRouteAPIError):
    """401/403 — the gateway refused the credential."""


class SabiRouteRateLimitError(SabiRouteAPIError):
    """429 — quota or rate refusal; ``retry_after_seconds`` is honoured."""


class SabiRouteTimeoutError(SabiRouteError):
    """The request exceeded its configured timeout (PL12-T5-01)."""


class SabiRouteConnectionError(SabiRouteError):
    """The gateway could not be reached (PL12-T5-01)."""


def error_for_status(
    status_code: int,
    message: str,
    error_type: str | None,
    retry_after_seconds: float | None,
) -> SabiRouteAPIError:
    """Map a gateway status to its typed error, preserving the category."""
    retryable = status_code in (408, 409, 429) or status_code >= 500
    if status_code in (401, 403):
        cls: type[SabiRouteAPIError] = SabiRouteAuthenticationError
    elif status_code == 429:
        cls = SabiRouteRateLimitError
    else:
        cls = SabiRouteAPIError
    return cls(
        message,
        status_code=status_code,
        error_type=error_type,
        retryable=retryable,
        retry_after_seconds=retry_after_seconds,
    )
