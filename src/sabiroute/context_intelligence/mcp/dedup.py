"""Content-addressed full-schema catalog with safe deduplication (§6.6).

Full schemas are fetched lazily, one tool at a time (or explicitly in a
batch). Each distinct canonical schema is stored once under
``schema_id = "sch_" + sha256(canonical_json)[:32]``; identical definitions
on two tools or two servers therefore share one stored copy and both tools
point at the same ``schema_id``. A reference is *safe* because the id is a
hash of the exact bytes: two tools share it only when their schemas are
byte-identical, and retrieval returns a copy of those exact bytes.

Integrity: :meth:`SchemaCatalog.get` re-hashes what it returns and refuses
on mismatch. Version tracking: each catalog entry carries the schema hash,
plus the tool's declared version, and the owning :class:`ToolIndex` entry is
invalidated whenever the hash changes.
"""

from __future__ import annotations

import copy
import hashlib
import json
from typing import Any

from .index import canonical_schema, declared_tools, schema_hash

__all__ = ["SchemaCatalog", "schema_id_for"]


def schema_id_for(canonical: str) -> str:
    return "sch_" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:32]


class SchemaCatalog:
    """Full schemas keyed by content id, with per-tool bindings."""

    def __init__(self) -> None:
        self._schemas: dict[str, dict[str, Any]] = {}
        self._hashes: dict[str, str] = {}
        #: (server, name) -> {"schema_id", "schema_hash", "version"}
        self._bindings: dict[tuple[str, str], dict[str, Any]] = {}

    def put(self, tool: dict[str, Any]) -> str:
        """Store a declared tool's full schema; returns its ``schema_id``."""

        schema = tool.get("inputSchema") or {"type": "object", "properties": {}}
        canonical = canonical_schema(schema)
        sid = schema_id_for(canonical)
        if sid not in self._schemas:
            self._schemas[sid] = json.loads(canonical)
            self._hashes[sid] = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        version = tool.get("version") or tool.get("schema_version")
        # Per-binding contract metadata: the full declared description stays
        # with the tool, so two tools that share a schema never share (or
        # lose) each other's description.
        self._bindings[(str(tool.get("server") or ""), str(tool["name"]))] = {
            "schema_id": sid,
            "schema_hash": schema_hash(schema),
            "version": str(version) if version is not None else None,
            "description": str(tool.get("description") or ""),
        }
        # A changed tool's previous schema copy is pruned once unreferenced.
        self.prune()
        return sid

    def bind_tools(self, payload: Any, *, server: str | None = None) -> None:
        """Index every declared tool's full schema from one payload."""

        for tool in declared_tools(payload, server=server):
            self.put(tool)

    def unbind(self, server: str, name: str) -> None:
        """A removed tool loses its binding; the shared schema stays for
        other tools that still reference it and is pruned when unreferenced."""

        self._bindings.pop((server, name), None)
        self.prune()

    def prune(self) -> int:
        referenced = {b["schema_id"] for b in self._bindings.values()}
        stale = [sid for sid in self._schemas if sid not in referenced]
        for sid in stale:
            self._schemas.pop(sid, None)
            self._hashes.pop(sid, None)
        return len(stale)

    def get(self, schema_id: str) -> dict[str, Any] | None:
        schema = self._schemas.get(schema_id)
        if schema is None:
            return None
        canonical = canonical_schema(schema)
        if hashlib.sha256(canonical.encode("utf-8")).hexdigest() != self._hashes.get(schema_id):
            raise ValueError(f"schema integrity check failed for {schema_id}")
        return copy.deepcopy(schema)

    def schema_for(self, server: str, name: str) -> tuple[str, dict[str, Any]] | None:
        binding = self._bindings.get((server, name))
        if binding is None:
            return None
        schema = self.get(binding["schema_id"])
        if schema is None:
            return None
        return binding["schema_id"], schema

    def binding(self, server: str, name: str) -> dict[str, Any] | None:
        return self._bindings.get((server, name))

    def stats(self) -> dict[str, int]:
        refs = len(self._bindings)
        return {
            "schemas": len(self._schemas),
            "bindings": refs,
            # Stored copies saved by sharing: never negative.
            "deduplicated": max(0, refs - len(self._schemas)),
        }
