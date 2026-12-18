"""Daily usage aggregation semantics over the durable request ledger.

This module exists so that the definitions backing the dashboard's time series
live in exactly one place and can be tested without a database. The PostgreSQL
store implements the same definitions in SQL; the in-memory test double
implements them by calling the functions here. If the two ever disagree, the
pure functions are authoritative.

Definitions (deliberate, and each one is load-bearing for an honest chart):

``requests``
    Every row in the ledger is one *admitted* attempt. The admission row is
    written before the request is attempted, so this count includes requests
    that were later denied, failed, or never finished. It is never the number
    of successful completions.

``succeeded``
    A finalized request whose HTTP ``final_status`` is 2xx.

``failed``
    A finalized request whose ``final_status`` is present and non-2xx.

``unfinished``
    ``final_status IS NULL``. This means the request was admitted but never
    reached a finalize write: process kill, crash, cancellation or shutdown
    mid-flight. It is *not* "outcome unknown"; it is "this never completed".
    It is reported separately and is never folded into either neighbour,
    because folding it into success overstates health and folding it into
    failure invents errors.

``*_tokens``
    Independent SKIP-NULL sums. ``None`` means *every* request that day lacked
    that column, which is a real state: a provider may return no usage object,
    and a successful request then persists NULL tokens. It is reported as
    ``None``, never as ``0``, so the UI cannot render "no usage recorded" as
    "zero tokens used". ``requests_with_token_usage`` is the coverage
    denominator that makes a partial day readable.

``day``
    A calendar day in the caller-supplied IANA timezone, computed from
    ``created_at``, which is *admission* time — not completion time. A request
    admitted at 23:58 that finalises after midnight belongs to the earlier day.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from ..security.keys import RequestUsageEvent

SUCCESS_STATUS_MIN = 200
SUCCESS_STATUS_MAX = 299


class UnknownTimezoneError(ValueError):
    """Raised when a caller supplies a timezone that cannot be resolved."""


@dataclass(frozen=True, slots=True)
class DailyUsageBucket:
    """One calendar day of ledger activity, in a named timezone."""

    day: date
    requests: int
    succeeded: int
    failed: int
    unfinished: int
    prompt_tokens: int | None
    completion_tokens: int | None
    total_tokens: int | None
    requests_with_token_usage: int
    #: TE-1 (phase 65): provider-reported cache figures. NULL means unknown —
    #: a day whose rows carry no cache reporting shows None, never zero.
    cached_tokens: int | None = None
    #: prompt_tokens - cached_tokens, summed only over rows where BOTH are
    #: known and the result is non-negative. Otherwise None.
    uncached_input_tokens: int | None = None

    def as_dict(self) -> dict[str, object]:
        return {
            "day": self.day.isoformat(),
            "requests": self.requests,
            "succeeded": self.succeeded,
            "failed": self.failed,
            "unfinished": self.unfinished,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.total_tokens,
            "requests_with_token_usage": self.requests_with_token_usage,
            "cached_tokens": self.cached_tokens,
            "uncached_input_tokens": self.uncached_input_tokens,
        }


def resolve_timezone(timezone_name: str) -> ZoneInfo:
    """Resolve an IANA timezone name, refusing anything else.

    A fixed offset is deliberately rejected: "UTC+1" is not a place, and it
    silently changes meaning twice a year in the zones that observe DST.
    """
    if not timezone_name or not isinstance(timezone_name, str):
        raise UnknownTimezoneError("timezone must be a non-empty IANA name")
    try:
        return ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError as exc:
        raise UnknownTimezoneError(f"unknown timezone: {timezone_name}") from exc
    except ValueError as exc:
        raise UnknownTimezoneError(f"invalid timezone: {timezone_name}") from exc


def day_window_utc(
    *, start: date, end: date, timezone_name: str
) -> tuple[datetime, datetime]:
    """Return the UTC half-open interval covering [start, end) in ``tz``.

    Boundaries are computed from local midnight so DST transitions are handled
    by the zone database rather than by arithmetic on fixed offsets.
    """
    zone = resolve_timezone(timezone_name)
    start_local = datetime.combine(start, time.min, tzinfo=zone)
    end_local = datetime.combine(end, time.min, tzinfo=zone)
    return start_local.astimezone(UTC), end_local.astimezone(UTC)


def _sum_or_none(values: Iterable[int | None]) -> int | None:
    present = [value for value in values if value is not None]
    return sum(present) if present else None


def aggregate_daily_usage(
    events: Iterable[RequestUsageEvent],
    *,
    start: datetime,
    end: datetime,
    timezone_name: str,
) -> list[DailyUsageBucket]:
    """Aggregate ledger rows into per-day buckets for the half-open window.

    Days with no ledger rows are omitted rather than zero-filled: a missing day
    is "no data", and rendering it as ``0`` would fabricate a measurement.
    """
    zone = resolve_timezone(timezone_name)
    grouped: dict[date, list[RequestUsageEvent]] = {}

    for event in events:
        created_at = event.created_at
        if created_at.tzinfo is None:
            # Defensive: the column is tz-aware. Treat a naive value as UTC
            # rather than raising, but never silently drop the row.
            created_at = created_at.replace(tzinfo=UTC)
        if not (start <= created_at < end):
            continue
        grouped.setdefault(created_at.astimezone(zone).date(), []).append(event)

    buckets: list[DailyUsageBucket] = []
    for day in sorted(grouped):
        rows = grouped[day]
        succeeded = 0
        failed = 0
        unfinished = 0
        for event in rows:
            status = event.final_status
            if status is None:
                unfinished += 1
            elif SUCCESS_STATUS_MIN <= status <= SUCCESS_STATUS_MAX:
                succeeded += 1
            else:
                failed += 1
        # TE-1: cached vs uncached input. Uncached = prompt - cached only
        # when both are known and the result is non-negative; otherwise the
        # row contributes nothing and the day stays None when no row does.
        uncached_values: list[int] = []
        for row in rows:
            if (
                row.prompt_tokens is not None
                and row.cached_tokens is not None
                and row.prompt_tokens - row.cached_tokens >= 0
            ):
                uncached_values.append(row.prompt_tokens - row.cached_tokens)
        buckets.append(
            DailyUsageBucket(
                day=day,
                requests=len(rows),
                succeeded=succeeded,
                failed=failed,
                unfinished=unfinished,
                prompt_tokens=_sum_or_none(row.prompt_tokens for row in rows),
                completion_tokens=_sum_or_none(row.completion_tokens for row in rows),
                total_tokens=_sum_or_none(row.total_tokens for row in rows),
                requests_with_token_usage=sum(
                    1 for row in rows if row.total_tokens is not None
                ),
                cached_tokens=_sum_or_none(row.cached_tokens for row in rows),
                uncached_input_tokens=(
                    sum(uncached_values) if uncached_values else None
                ),
            )
        )
    return buckets


#: The fields Recent Requests may expose. The rule this list enforces is about
#: *content classes*, not a literal count: no prompt text, no completion text,
#: no request or response body, and no content-derived feature blobs
#: (``routing_decisions``, ``pre_routing_features``) — acceptance A13 / D-02.
#:
#: ``request_id`` is included deliberately. It is a server-generated identifier
#: carrying no client content, and the ordering below is
#: ``(created_at, request_id)`` descending — so without it the tie-break that
#: defines the order is invisible to the client. Two requests admitted in the
#: same millisecond would then project to byte-identical objects, and a
#: re-render could merge or reorder them.
#:
#: ``failure_category`` is included because CLAUDE.md §7 requires every failure
#: to be classified, and "unknown error" is not an acceptable terminal state.
RECENT_REQUEST_FIELDS: tuple[str, ...] = (
    "request_id",
    "created_at",
    "requested_alias",
    "final_deployment",
    "final_status",
    "total_tokens",
    "failure_category",
)


def recent_request_item(event: RequestUsageEvent) -> dict[str, object]:
    """Project one ledger row onto the permitted fields, identity included."""
    return {
        "request_id": event.request_id,
        "created_at": event.created_at,
        "requested_alias": event.requested_alias,
        "final_deployment": event.final_deployment,
        "final_status": event.final_status,
        "total_tokens": event.total_tokens,
        "failure_category": event.failure_category,
    }


def project_recent_requests(
    events: Iterable[RequestUsageEvent], *, limit: int
) -> list[dict[str, object]]:
    """Newest-first projection, bounded to ``limit``.

    Ordering is ``created_at`` then ``request_id``, both descending, so the
    order is stable — and reproducible by the client — when several requests
    share a timestamp. ``request_id`` is part of the projection precisely so
    that tie can be observed rather than merely relied upon.
    """
    ordered = sorted(
        events,
        key=lambda event: (event.created_at, event.request_id),
        reverse=True,
    )
    return [recent_request_item(event) for event in ordered[: max(limit, 0)]]
