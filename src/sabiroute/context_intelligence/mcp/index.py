"""Compact derived MCP tool index (spec §6.6, §9 SCIE-07).

A server declares its tools the way MCP ``tools/list`` does::

    {"server": {"name": "atlas", "version": "1.4"},   # optional wrapper
     "tools": [
       {"name": "search", "description": "...",
        "inputSchema": {"type": "object",
                        "properties": {"q": {"type": "string",
                                             "description": "..."}},
                        "required": ["q"]}},
       {"name": "fetch", "inputSchema": {...}, "schema_version": "2"}]}

:func:`declared_tools` accepts that shape (or a bare list of tools, or an
MCP ``{"result": {"tools": [...]}}`` envelope). The index stores, per tool:
name, short description (first sentence, the full text stays in the schema
and is never altered), parameter names, required fields, enum values,
version and a schema hash. **The contract fields are copied, not rewritten**:
names, required fields, enum values and the exact schema bytes are the
caller-visible contract. Only the *index's* one-line description is a
truncated preview (flagged with ``description_truncated``); the complete
declared description is always retrievable with the schema.

Identity is ``(server, name)``. Re-declaring a tool with a different schema
hash invalidates the stored entry (state ``changed``) and replaces it; a
tool absent from a later declaration becomes ``removed``; a tool that comes
back is re-added. Callers read ``version``/``schema_hash`` to detect drift.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any

__all__ = ["SHORT_DESCRIPTION_CHARS", "ToolIndex", "ToolRecord", "declared_tools"]

SHORT_DESCRIPTION_CHARS = 160

_SENTENCE_END = re.compile(r"(?<=[.!?])\s")


def canonical_schema(schema: Any) -> str:
    """Byte-stable JSON for a declared schema (exact contract bytes)."""

    return json.dumps(schema, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def schema_hash(schema: Any) -> str:
    return hashlib.sha256(canonical_schema(schema).encode("utf-8")).hexdigest()


def short_description(text: str, limit: int = SHORT_DESCRIPTION_CHARS) -> tuple[str, bool]:
    """First sentence (or prefix) of a description + whether it was cut.

    The full description is never modified or lost: it lives in the schema.
    """

    text = " ".join(str(text or "").split())
    first = _SENTENCE_END.split(text, maxsplit=1)[0] if text else ""
    if len(first) <= limit:
        return first, len(first) < len(text)
    return first[: limit - 1].rstrip() + "…", True


def declared_tools(payload: Any, *, server: str | None = None) -> list[dict[str, Any]]:
    """Normalise a declared ``tools/list`` payload into tool dicts."""

    data = payload
    if isinstance(data, dict) and isinstance(data.get("result"), dict):
        data = data["result"]
    default_server = server
    if isinstance(data, dict) and isinstance(data.get("server"), dict):
        default_server = str(data["server"].get("name") or server or "")
        data = data.get("tools", [])
    elif isinstance(data, dict):
        data = data.get("tools", [])
    if not isinstance(data, list):
        raise ValueError("declared tools payload must contain a 'tools' list")
    out: list[dict[str, Any]] = []
    for entry in data:
        if not isinstance(entry, dict) or not isinstance(entry.get("name"), str):
            raise ValueError("each declared tool needs a string 'name'")
        tool = dict(entry)
        tool["server"] = str(entry.get("server") or default_server or "")
        out.append(tool)
    return out


@dataclass
class ToolRecord:
    """One compact index entry. Contract fields are verbatim copies."""

    server: str
    name: str
    version: str | None
    schema_hash: str
    short_description: str
    description_truncated: bool
    parameters: tuple[str, ...]
    required: tuple[str, ...]
    enums: dict[str, list[Any]]
    state: str = "active"

    def as_index_entry(self) -> dict[str, Any]:
        return {
            "server": self.server,
            "name": self.name,
            "version": self.version,
            "schema_hash": self.schema_hash,
            "state": self.state,
            "description": self.short_description,
            "description_truncated": self.description_truncated,
            "parameters": list(self.parameters),
            "required": list(self.required),
            "enums": {key: list(values) for key, values in self.enums.items()},
        }


def _enums(schema: dict[str, Any]) -> dict[str, list[Any]]:
    enums: dict[str, list[Any]] = {}
    for prop, spec in (schema.get("properties") or {}).items():
        if not isinstance(spec, dict):
            continue
        values = spec.get("enum")
        if values is None and isinstance(spec.get("items"), dict):
            values = spec["items"].get("enum")
        if isinstance(values, list):
            enums[prop] = list(values)
        elif isinstance(spec.get("properties"), dict):
            # Nested object: enum values addressed by dotted path, so a
            # nested enum is never silently dropped from the index.
            nested = _enums(spec)
            for sub, sub_values in nested.items():
                enums[f"{prop}.{sub}"] = sub_values
    return enums


def _record(server: str, tool: dict[str, Any]) -> ToolRecord:
    schema = tool.get("inputSchema") or {"type": "object", "properties": {}}
    properties = schema.get("properties") if isinstance(schema, dict) else {}
    params = tuple(properties) if isinstance(properties, dict) else ()
    required = tuple(
        r for r in (tool.get("required") or schema.get("required") or []) if isinstance(r, str)
    )
    short, cut = short_description(str(tool.get("description") or ""))
    version = tool.get("version") or tool.get("schema_version")
    return ToolRecord(
        server=server,
        name=str(tool["name"]),
        version=str(version) if version is not None else None,
        schema_hash=schema_hash(schema),
        short_description=short,
        description_truncated=cut,
        parameters=params,
        required=required,
        enums=_enums(schema) if isinstance(schema, dict) else {},
    )


@dataclass
class ToolIndex:
    """Index of the tools currently declared by connected servers."""

    records: dict[tuple[str, str], ToolRecord] = field(default_factory=dict)
    #: Last update's change set: {"changed": [...], "removed": [...]}.
    last_changes: dict[str, list[str]] = field(
        default_factory=lambda: {"added": [], "changed": [], "removed": []}
    )

    @staticmethod
    def _key(server: str, name: str) -> str:
        return f"{server}/{name}" if server else name

    def update(self, payload: Any, *, server: str | None = None) -> dict[str, list[str]]:
        """Apply a declared tools/list payload for one server.

        Returns the change set. Any tool of that server not present in the
        payload is marked ``removed`` — its stored entry is invalidated.
        """

        tools = declared_tools(payload, server=server)
        servers = {t["server"] for t in tools}
        if isinstance(payload, dict) and isinstance(payload.get("server"), dict):
            servers.add(str(payload["server"].get("name") or server or ""))
        elif server is not None:
            servers.add(server)
        if not tools and server is None:
            # Empty bare list with no server scope: cannot know which
            # server's tools went away; change nothing.
            return {"added": [], "changed": [], "removed": []}
        changes: dict[str, list[str]] = {"added": [], "changed": [], "removed": []}
        # A tool already marked removed is reported once; declaring the same
        # contract again is not a second change.
        explicit = server is not None or (
            isinstance(payload, dict) and isinstance(payload.get("server"), dict)
        )
        if not explicit:
            # Bare list: every server that declared through the index is in scope.
            servers |= {s for s, _ in self.records}
        seen: set[tuple[str, str]] = set()
        for tool in tools:
            record = _record(tool["server"], tool)
            key = (record.server, record.name)
            seen.add(key)
            previous = self.records.get(key)
            if previous is None:
                changes["added"].append(self._key(*key))
            elif previous.schema_hash != record.schema_hash:
                changes["changed"].append(self._key(*key))
            else:
                # Same contract: keep the record (and its state) as is.
                continue
            self.records[key] = record
        for key in list(self.records):
            if key[0] in servers and key not in seen and self.records[key].state != "removed":
                changes["removed"].append(self._key(*key))
                self.records[key].state = "removed"
        self.last_changes = changes
        return changes

    def compact(self) -> list[dict[str, Any]]:
        """The index as sent to a model by default: names + short text."""

        return [
            rec.as_index_entry()
            for rec in sorted(self.records.values(), key=lambda r: (r.server, r.name))
            if rec.state != "removed"
        ]

    def lookup(self, server: str, name: str) -> ToolRecord | None:
        record = self.records.get((server, name))
        if record is None or record.state == "removed":
            return None
        return record
