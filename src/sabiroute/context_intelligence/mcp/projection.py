"""Safe projection of MCP tool responses (§6.6).

Rules:

* only allowlisted top-level fields survive when an allowlist is configured;
  everything else is omitted and named in the metadata;
* size limits: ``max_fields`` caps a projected list, ``max_chars`` caps the
  serialised size of ``{"content", "metadata"}`` keeping fields whole (a
  list is shrunk from its tail, never cut mid-value);
* pagination: a list payload is paged with ``cursor``/``page_size``;
  ``next_cursor`` is opaque (base64 ``cursor:<offset>``) and is only set
  when more items follow;
* omission is always flagged: ``truncated``, ``omitted`` (field names),
  ``omitted_items``, ``total``, ``next_cursor`` and a ``summary`` line;
* every projection that omits anything stores the complete original in the
  SCIE-05 recovery store and returns a ``recovery_ref`` (service layer).
  Lossless projections (nothing omitted) need no recovery object.
"""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass, field
from typing import Any

__all__ = [
    "DEFAULT_MAX_CHARS",
    "DEFAULT_PAGE_SIZE",
    "ProjectionResult",
    "ResponseProjectionPolicy",
    "decode_cursor",
    "encode_cursor",
    "project_response",
    "truncation_metadata",
]

DEFAULT_PAGE_SIZE = 50
DEFAULT_MAX_CHARS = 24_000


@dataclass(frozen=True)
class ResponseProjectionPolicy:
    """Per-tool projection policy (declared config, never inferred)."""

    allow_fields: tuple[str, ...] | None = None
    max_fields: int | None = None
    max_chars: int = DEFAULT_MAX_CHARS

    @classmethod
    def from_mapping(cls, data: Any) -> ResponseProjectionPolicy:
        if isinstance(data, cls):
            return data
        data = data or {}
        allow = data.get("allow_fields")
        return cls(
            allow_fields=tuple(allow) if allow is not None else None,
            max_fields=int(data["max_fields"]) if data.get("max_fields") is not None else None,
            max_chars=int(data.get("max_chars") or DEFAULT_MAX_CHARS),
        )


def truncation_metadata(
    *,
    omitted: list[str] | None = None,
    omitted_items: int = 0,
    total: int | None = None,
    next_cursor: str | None = None,
    truncated: bool = False,
) -> dict[str, Any]:
    """The §6.6 metadata block carried by every projected response."""

    return {
        "omitted": list(omitted or []),
        "omitted_items": omitted_items,
        "next_cursor": next_cursor,
        "total": total,
        "truncated": bool(truncated),
    }


def encode_cursor(offset: int) -> str:
    return base64.urlsafe_b64encode(f"cursor:{offset}".encode()).decode().rstrip("=")


def decode_cursor(cursor: str | None) -> int:
    if not cursor:
        return 0
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode()
        prefix, value = raw.split(":", 1)
        if prefix != "cursor":
            raise ValueError(cursor)
        offset = int(value)
        if offset < 0:
            raise ValueError(cursor)
        return offset
    except Exception as exc:  # noqa: BLE001 - malformed cursor is caller error
        raise ValueError(f"invalid cursor: {cursor!r}") from exc


@dataclass
class ProjectionResult:
    content: dict[str, Any]
    metadata: dict[str, Any] = field(default_factory=dict)
    omitted_data: bool = False


def _size(projected: dict[str, Any], metadata: dict[str, Any]) -> int:
    return len(json.dumps({"content": projected, "metadata": metadata}, ensure_ascii=False))


def _list_field(content: dict[str, Any], policy: ResponseProjectionPolicy) -> str | None:
    """The top-level list to page: ``items`` or the single list field that
    the allowlist accepts."""

    if "items" in content and isinstance(content["items"], list):
        return "items"
    lists = [k for k, v in content.items() if isinstance(v, list)]
    if len(lists) == 1 and (policy.allow_fields is None or lists[0] in policy.allow_fields):
        return lists[0]
    return None


def project_response(
    content: Any,
    policy: ResponseProjectionPolicy,
    *,
    cursor: str | None = None,
    page_size: int = DEFAULT_PAGE_SIZE,
) -> ProjectionResult:
    """Project ``content`` under ``policy``. ``omitted_data`` says whether
    the caller must store the original for recovery."""

    if page_size < 1:
        raise ValueError("page_size must be >= 1")
    offset = decode_cursor(cursor)
    if isinstance(content, dict):
        data = dict(content)
    elif isinstance(content, list):
        data = {"items": content}
    else:
        data = {"value": content}

    projected: dict[str, Any] = {}
    omitted_fields: list[str] = []
    for key, value in data.items():
        if policy.allow_fields is not None and key not in policy.allow_fields:
            omitted_fields.append(key)
        else:
            projected[key] = value

    omitted_items = 0
    total: int | None = None
    next_cursor: str | None = None
    list_key = _list_field(projected, policy)
    if list_key is not None:
        items = list(projected[list_key])
        total = len(items)
        if offset > total:
            raise ValueError(f"invalid cursor: {cursor!r}")
        limit = len(items) - offset if policy.max_fields is None else policy.max_fields
        limit = max(0, min(limit, page_size))
        page = items[offset : offset + limit]
        end = offset + len(page)
        projected[list_key] = page
        omitted_items = total - len(page)
        next_cursor = encode_cursor(end) if end < total else None

    metadata = truncation_metadata(
        omitted=omitted_fields,
        omitted_items=omitted_items,
        total=total,
        next_cursor=next_cursor,
        truncated=bool(omitted_fields or omitted_items),
    )

    if not metadata["truncated"] and (
        not policy.max_chars or _size(projected, metadata) <= policy.max_chars
    ):
        # Lossless: nothing omitted and within budget; no recovery object.
        return ProjectionResult(content=projected, metadata=metadata, omitted_data=False)

    base_omitted = list(omitted_fields)
    base_list = list(projected.get(list_key, [])) if list_key is not None else None
    page_omitted = omitted_items
    size_dropped: list[str] = []
    key = list_key if base_list is not None else None

    def _page_dropped() -> int:
        return (
            len(base_list) - len(projected.get(list_key or "", [])) if base_list is not None else 0
        )

    def _refresh() -> None:
        # Counts are always for the payload the caller receives (this page),
        # never inflated by the offset of earlier pages.
        metadata["omitted"] = base_omitted + size_dropped
        metadata["omitted_items"] = page_omitted + _page_dropped()
        metadata["truncated"] = bool(metadata["omitted"] or metadata["omitted_items"])
        if base_list is not None and key is not None:
            # Cursor follows the items actually shown; if the size pass
            # emptied this page there is no deliverable next page (the
            # original is in the recovery object).
            kept = len(projected.get(key, []))
            metadata["next_cursor"] = (
                encode_cursor(offset + kept) if kept > 0 and offset + kept < (total or 0) else None
            )
        metadata.pop("summary", None)
        if metadata["truncated"]:
            metadata["summary"] = (
                f"{len(metadata['omitted'])} field(s) and {metadata['omitted_items']} item(s) "
                "omitted; original available via recovery_ref"
            )

    # Size limit: keep fields whole; shrink the list tail first, then drop
    # trailing fields, always flagging exactly what was left out. The
    # summary is added before measuring so the budget includes it.
    _refresh()
    if policy.max_chars:
        while _size(projected, metadata) > policy.max_chars:
            if key is not None and projected.get(key):
                projected[key] = projected[key][:-1]
                _refresh()
                continue
            candidates = [k for k in projected if k != key]
            if not candidates or len(projected) == 1:
                # Never drop the last remaining field: pass through instead.
                break
            victim = candidates[-1]
            del projected[victim]
            size_dropped.append(victim)
            _refresh()
        if _size(projected, metadata) > policy.max_chars:
            # The limit cannot be met without cutting a value (one oversized
            # scalar left). Only a projection that restricted nothing may fall
            # back to the untouched original (nothing was omitted, so no
            # recovery object). When an allowlist, paging or size pass already
            # omitted something, keep that projected result — never widen it
            # back to the original — flag the budget miss, and let the service
            # store the original for recovery.
            lossy = bool(base_omitted or size_dropped or page_omitted or _page_dropped())
            if not lossy:
                fallback = truncation_metadata(total=total)
                fallback["size_limit_exceeded"] = True
                return ProjectionResult(content=data, metadata=fallback, omitted_data=False)
            _refresh()
            metadata["size_limit_exceeded"] = True
            metadata["truncated"] = True
            return ProjectionResult(content=projected, metadata=metadata, omitted_data=True)
    _refresh()
    if not metadata["truncated"]:
        # Nothing was omitted (budget already met): no recovery object.
        return ProjectionResult(content=projected, metadata=metadata, omitted_data=False)
    return ProjectionResult(content=projected, metadata=metadata, omitted_data=True)
