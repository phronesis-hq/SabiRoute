"""P-1 slice 2: live provider fetch and the capability probe.

Slice 1 compared an operator-fetched ``models.json`` fixture against
config. This module removes the operator from the loop for the *fetch*
and adds the part only a probe can answer: whether a model actually
accepts the request shapes the router cares about.

Honesty rules (extend slice 1's):

- A successful probe is the only thing that may label capability
  ``verified``. A failed or unattempted probe leaves ``inferred`` (name
  heuristic) or ``unknown`` — never upgraded by optimism.
- The probe sends the smallest possible real request (one token in, one
  token out) through the same provider transport shape as traffic.
  It is a spend, however small, so it runs only when the caller asks.
- The fetch honours the provider's own ``/models`` listing; ids here are
  then diffed by slice 1's ``diff_models`` unchanged.
- Transports are injected callables. Tests substitute fakes, so no test
  in this suite touches a network; production wiring supplies urllib.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from ..security.outbound import OutboundUrlError, validated_urlopen

#: Fetch transport: (url, headers) -> response body text.
FetchTransport = Callable[[str, Mapping[str, str]], str]
#: Probe transport: (url, headers, payload) -> (status, body text).
ProbeTransport = Callable[[str, Mapping[str, str], Mapping[str, Any]], tuple[int, str]]


class CapabilityLevel(StrEnum):
    """How much a capability claim is worth. Only VERIFIED is evidence."""

    UNKNOWN = "unknown"
    INFERRED = "inferred"
    VERIFIED = "verified"


@dataclass(frozen=True)
class ProbeResult:
    """The outcome of one capability probe against one model."""

    model: str
    level: CapabilityLevel
    detail: str = ""

    def as_dict(self) -> dict[str, str]:
        return {"model": self.model, "level": self.level.value, "detail": self.detail}


class ProviderError(RuntimeError):
    """A fetch or probe failure. Carries a kind, never a secret or body."""

    def __init__(self, kind: str, detail: str = "") -> None:
        super().__init__(f"{kind}: {detail}" if detail else kind)
        self.kind = kind
        self.detail = detail


def models_url(api_base: str) -> str:
    """The ``/models`` URL for an OpenAI-compatible base URL."""
    return api_base.rstrip("/") + "/models"


def chat_url(api_base: str) -> str:
    """The chat-completions URL for an OpenAI-compatible base URL."""
    return api_base.rstrip("/") + "/chat/completions"


def fetch_models(
    api_base: str,
    *,
    api_key: str | None = None,
    transport: FetchTransport | None = None,
) -> dict[str, Any]:
    """Fetch and parse a provider's ``/models`` listing.

    Raises ``ProviderError`` with a named kind on transport failure,
    non-2xx status, or a body that is not a JSON object.
    """
    headers: dict[str, str] = {"Accept": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    send = transport or _urllib_fetch
    try:
        text = send(models_url(api_base), headers)
    except ProviderError:
        raise
    except Exception as exc:  # transport raised: name it, keep no body
        raise ProviderError("fetch_failed", type(exc).__name__) from exc
    try:
        parsed = json.loads(text)
    except (TypeError, ValueError) as exc:
        raise ProviderError("invalid_listing") from exc
    if not isinstance(parsed, dict):
        raise ProviderError("invalid_listing")
    return parsed


def probe_model(
    api_base: str,
    model: str,
    *,
    api_key: str | None = None,
    transport: ProbeTransport | None = None,
    inferred: bool = False,
) -> ProbeResult:
    """Probe one model with a minimal real request.

    Success (2xx with a parseable completion body) is the only path to
    ``VERIFIED``. Any failure returns ``INFERRED`` when the caller has a
    name-based guess worth keeping, else ``UNKNOWN`` — with the failure
    named in ``detail``.
    """
    headers: dict[str, str] = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    payload: dict[str, Any] = {
        "model": model,
        "messages": [{"role": "user", "content": "ping"}],
        "max_tokens": 1,
        "temperature": 0,
    }
    send = transport or _urllib_probe
    fallback = CapabilityLevel.INFERRED if inferred else CapabilityLevel.UNKNOWN
    try:
        status, text = send(chat_url(api_base), headers, payload)
    except Exception as exc:
        return ProbeResult(model, fallback, f"probe_failed:{type(exc).__name__}")
    if not (200 <= status < 300):
        return ProbeResult(model, fallback, f"probe_http_{status}")
    try:
        parsed = json.loads(text)
    except (TypeError, ValueError):
        return ProbeResult(model, fallback, "probe_invalid_body")
    if not isinstance(parsed, dict) or "choices" not in parsed:
        return ProbeResult(model, fallback, "probe_invalid_body")
    return ProbeResult(model, CapabilityLevel.VERIFIED, "probe_ok")


def _urllib_fetch(url: str, headers: Mapping[str, str]) -> str:
    request = urllib.request.Request(url, headers=dict(headers), method="GET")
    try:
        with validated_urlopen(
            request,
            timeout=30,
            allowed_schemes=("http", "https"),
        ) as response:
            body: str = response.read().decode("utf-8")
            return body
    except OutboundUrlError as exc:
        raise ProviderError("unsafe_destination") from exc
    except urllib.error.HTTPError as exc:
        raise ProviderError(f"http_{exc.code}") from exc
    except urllib.error.URLError as exc:
        raise ProviderError("fetch_failed", type(exc.reason).__name__) from exc


def _urllib_probe(
    url: str, headers: Mapping[str, str], payload: Mapping[str, Any]
) -> tuple[int, str]:
    request = urllib.request.Request(
        url,
        data=json.dumps(dict(payload)).encode("utf-8"),
        headers=dict(headers),
        method="POST",
    )
    try:
        with validated_urlopen(
            request,
            timeout=30,
            allowed_schemes=("http", "https"),
        ) as response:
            return response.status, response.read().decode("utf-8")
    except OutboundUrlError as exc:
        raise ProviderError("unsafe_destination") from exc
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", errors="replace")


__all__ = [
    "CapabilityLevel",
    "FetchTransport",
    "ProbeResult",
    "ProbeTransport",
    "ProviderError",
    "chat_url",
    "fetch_models",
    "models_url",
    "probe_model",
]
