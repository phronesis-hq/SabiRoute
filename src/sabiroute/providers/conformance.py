"""PL-13 T0-02 — adapter conformance matrix (operations + error classes).

Freezes *what conformance must name*, not how an adapter is loaded or run.
Every row is derived from an existing, already-enforced contract so the
matrix cannot drift from the code it describes:

* Operations are exactly the ``EngineClient`` protocol surface
  (``providers/protocol.py``: ``chat_completion``,
  ``start_chat_completion_stream``) plus the streaming lifetime the
  conformance run must exercise (``events`` / ``aclose`` on the stream
  object). No operation may be added here without a protocol change.
* Error classes are the categories the gateway already assigns in
  ``api/completions.py::_error_category`` — ``timeout``, ``transport``,
  ``auth``, ``rate_limit``, ``server``, ``client`` — each tied to the
  engine-error signal that produces it (``LiteLLMClientError.status_code``
  / ``timed_out``) and to its retry/cooldown disposition.
* Forbidden capabilities name the spec section 2 boundaries verbatim:
  an adapter never routes, scores, overrides health, or bypasses policy,
  budget, or capability eligibility.

A conformance run that does not name every row is incomplete by
construction. This module executes nothing and imports no adapter code.
Callers: later conformance tier (PL13-T2-*) and
``tests/test_pl13_conformance_matrix.py``.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum


class EngineOperation(StrEnum):
    """The complete call surface an adapter-backed engine may expose."""

    CHAT_COMPLETION = "chat_completion"
    START_CHAT_COMPLETION_STREAM = "start_chat_completion_stream"
    STREAM_EVENTS = "stream.events"
    STREAM_CLOSE = "stream.aclose"


class ErrorClass(StrEnum):
    """Failure classes an adapter must preserve, never collapse.

    Values match ``api/completions.py::_error_category`` exactly, so a
    conformance verdict and a live routing trace speak the same words.
    """

    TIMEOUT = "timeout"
    TRANSPORT = "transport"
    AUTH = "auth"
    RATE_LIMIT = "rate_limit"
    SERVER = "server"
    CLIENT = "client"


@dataclass(frozen=True, slots=True)
class OperationRequirement:
    operation: EngineOperation
    requirement: str


@dataclass(frozen=True, slots=True)
class ErrorClassRequirement:
    error_class: ErrorClass
    #: The engine-error signal that must produce this class.
    signal: str
    #: Retry disposition, mirroring completions.py: retryable iff the
    #: status is absent, >= 500, or in RETRYABLE_STATUS_CODES.
    retryable: bool
    #: The adapter must never reclassify this into a different class;
    #: a provider failure stays a provider/LiteLLM failure, and a config
    #: defect stays a configuration error (CLAUDE.md section 7).
    classification_note: str


REQUIRED_OPERATIONS: tuple[OperationRequirement, ...] = (
    OperationRequirement(
        EngineOperation.CHAT_COMPLETION,
        "One non-streaming completion for a SabiRoute-made RouteDecision; "
        "returns the provider body as a dict; raises the normalized engine "
        "error before returning on HTTP failure.",
    ),
    OperationRequirement(
        EngineOperation.START_CHAT_COMPLETION_STREAM,
        "Open an SSE stream for a SabiRoute-made RouteDecision, raising the "
        "normalized engine error before returning on HTTP failure.",
    ),
    OperationRequirement(
        EngineOperation.STREAM_EVENTS,
        "Yield complete SSE event frames byte-for-byte, preserving event data; "
        "a mid-stream failure must surface as its named error class, not a "
        "truncated success.",
    ),
    OperationRequirement(
        EngineOperation.STREAM_CLOSE,
        "Release the response and underlying client; closing twice is safe.",
    ),
)

REQUIRED_ERROR_CLASSES: tuple[ErrorClassRequirement, ...] = (
    ErrorClassRequirement(
        ErrorClass.TIMEOUT,
        "engine error timed_out=True, status_code=None",
        True,
        "Timeout class; counted against deployment health by the gateway, "
        "never reported as a provider-success or an unknown error.",
    ),
    ErrorClassRequirement(
        ErrorClass.TRANSPORT,
        "engine error status_code=None, timed_out=False (network failure)",
        True,
        "Network/transport class; distinct from timeout so operators can "
        "tell a dead gateway from a slow provider.",
    ),
    ErrorClassRequirement(
        ErrorClass.AUTH,
        "status_code in {401, 403}",
        True,  # completions.py RETRYABLE_STATUS_CODES = {401, 403, 429}
        "Authentication-failure / account-credit class; a bad credential is "
        "a configuration-or-account problem, not a provider outage. The "
        "gateway currently classifies 401/403 as retryable (failover to "
        "another deployment), though never as proof the credential is good.",
    ),
    ErrorClassRequirement(
        ErrorClass.RATE_LIMIT,
        "status_code == 429",
        True,
        "Rate-limit class; honors Retry-After and cooldown; never collapsed "
        "into a generic server error.",
    ),
    ErrorClassRequirement(
        ErrorClass.SERVER,
        "status_code >= 500",
        True,
        "Provider-unavailable / server class; activates fallback and, after "
        "the health threshold, cooldown — deterministically, by SabiRoute.",
    ),
    ErrorClassRequirement(
        ErrorClass.CLIENT,
        "any other status_code (4xx)",
        False,
        "Client class; the request itself is at fault. The adapter must not "
        "retry it or mark the deployment unhealthy for it beyond the "
        "gateway's own policy.",
    ),
)

#: Behaviors an adapter is forbidden from exhibiting. Naming them in the
#: matrix is what makes a conformance run able to *fail* on them.
FORBIDDEN_BEHAVIOURS: tuple[str, ...] = (
    "route or re-route a request (no deployment selection)",
    "score deployments or influence selection order",
    "override, bypass, or reset health eligibility or cooldown",
    "bypass capability eligibility, policy, budget, or rate limits",
    "call a provider directly outside the EngineClient/LiteLLM boundary",
    "load, import, or execute community code implicitly",
    "read, log, serialize, or persist provider credentials",
    "perform a network call during manifest/capability validation",
    "reclassify a failure (provider failure must stay provider, LiteLLM, "
    "or configuration failure per CLAUDE.md section 7)",
    "retry a non-retryable failure class",
)

#: Failure classes outside the engine boundary that the matrix also names,
#: so no failure can fall through as "unknown error" (CLAUDE.md section 7).
BOUNDARY_FAILURE_CLASSES: tuple[str, ...] = (
    "configuration",  # malformed manifest / wrong engine_api (T0-01)
    "plugin",  # adapter violated a forbidden behaviour above
    "sabiroute",  # SabiRoute-side defect, e.g. a boundary-import violation
)


def conformance_gaps(
    *,
    operations: Iterable[object],
    error_classes: Iterable[object],
) -> tuple[str, ...]:
    """Return the required names a candidate conformance record omits.

    ``operations`` and ``error_classes`` are iterables of names (strings or
    the enums above). An empty result means every required operation and
    error class is named — the T0-02 proof gate.
    """
    named_ops = {str(op) for op in operations}
    named_errs = {str(err) for err in error_classes}
    gaps = [
        f"missing operation: {req.operation.value}"
        for req in REQUIRED_OPERATIONS
        if req.operation.value not in named_ops
    ]
    gaps += [
        f"missing error class: {req.error_class.value}"
        for req in REQUIRED_ERROR_CLASSES
        if req.error_class.value not in named_errs
    ]
    return tuple(gaps)


__all__ = [
    "BOUNDARY_FAILURE_CLASSES",
    "FORBIDDEN_BEHAVIOURS",
    "REQUIRED_ERROR_CLASSES",
    "REQUIRED_OPERATIONS",
    "EngineOperation",
    "ErrorClass",
    "ErrorClassRequirement",
    "OperationRequirement",
    "conformance_gaps",
]
