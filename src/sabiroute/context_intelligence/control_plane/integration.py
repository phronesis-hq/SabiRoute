"""Optional hook notification for Wave A–D services (phase 75).

Every service that accepts ``hooks: ControlPlaneHooks | None`` gets the
self-host no-op defaults when the caller passes nothing. Notification calls
the five per-request hooks (policy source, recovery namespace, quota meter,
analytics sink, audit trail) only for observation; it never alters the
service's content, decision or metadata, and a failing custom hook is
swallowed so a request path is never broken. The savings report source is
read-only and not called per request.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .hooks import ControlPlaneHooks


def notify_hooks(
    hooks: ControlPlaneHooks,
    *,
    service: str,
    request_id: str,
    scope_id: str | None = None,
    cost: Any = None,
    platform_settings: Mapping[str, Any] | None = None,
    extra: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Invoke the observation hooks; returns what they answered (never raises)."""

    event: dict[str, Any] = {
        "service": service,
        "request_id": request_id,
        **dict(extra or {}),
    }
    answers: dict[str, Any] = {}
    try:
        answers["policy"] = dict(hooks.policy_source.effective(dict(platform_settings or {})))
    except Exception:  # noqa: BLE001 - observation never breaks the request
        answers["policy"] = None
    try:
        answers["recovery_namespace"] = hooks.recovery_namespace.namespace_for(scope_id)
    except Exception:  # noqa: BLE001
        answers["recovery_namespace"] = None
    try:
        answers["quota"] = hooks.quota_meter.check(cost)
    except Exception:  # noqa: BLE001
        answers["quota"] = None
    try:
        hooks.analytics_sink.record(event)
    except Exception:  # noqa: BLE001
        pass
    try:
        hooks.audit_trail.append(event)
    except Exception:  # noqa: BLE001
        pass
    return answers
