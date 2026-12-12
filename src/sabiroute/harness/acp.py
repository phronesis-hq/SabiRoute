"""SC-T7-06: ACP registry package.

Discovers ACP-compatible harnesses by the standard descriptor shape so
they are listed in the plugin catalogue alongside entry-point plugins.
Discovery sequences first (this module); trust gating (SC-T7-05) comes
later and is NOT implied here — an ACP listing carries no trust claim.

An ACP descriptor lives in a ``plugins/*/acp.json`` folder file (or an
``acp`` object in ``plugin.json``) with the standard shape::

    {
      "id": "fixture-acp",
      "name": "Fixture ACP Harness",
      "version": "1.2.3",
      "protocol": "acp",
      "capabilities": ["chat", "tools"],
      "command": ["fixture-acp", "--acp"],
      "description": "optional"
    }

Malformed descriptors never break catalogue building: they are refused
with named reasons and reported, never silently dropped or accepted.
Entry-point discovery (:func:`discover_plugins`) is untouched.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ACP_PROTOCOL = "acp"
ACP_DESCRIPTOR_NAME = "acp.json"
REQUIRED_FIELDS = ("id", "name", "version", "protocol", "capabilities", "command")

@dataclass(frozen=True)
class AcpDescriptor:
    """One validated ACP registry entry."""

    id: str
    name: str
    version: str
    protocol: str
    capabilities: tuple[str, ...]
    command: tuple[str, ...]
    description: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "version": self.version,
            "protocol": self.protocol,
            "capabilities": list(self.capabilities),
            "command": list(self.command),
            "description": self.description,
            "source": "acp",
            "trust": "ungated",  # SC-T7-05 trust gating sequences later
        }

@dataclass(frozen=True)
class AcpRefusal:
    """One malformed descriptor and why it was refused (named reasons)."""

    source: str
    reasons: tuple[str, ...]

    def as_dict(self) -> dict[str, Any]:
        return {"source": self.source, "reasons": list(self.reasons)}

def validate_descriptor(document: Any, *, source: str = "<memory>") -> AcpDescriptor:
    """Validate one descriptor document; raise ValueError listing reasons."""
    errors: list[str] = []
    if not isinstance(document, dict):
        raise ValueError(f"{source}: descriptor must be an object")
    for name in REQUIRED_FIELDS:
        if name not in document:
            errors.append(f"missing required field: {name}")
    def _text(field_name: str) -> str:
        value = document.get(field_name)
        if not isinstance(value, str) or not value.strip():
            if field_name in document:
                errors.append(f"{field_name} must be a non-empty string")
            return ""
        return value.strip()
    desc_id = _text("id")
    desc_name = _text("name")
    desc_version = _text("version")
    protocol = _text("protocol")
    if protocol and protocol != ACP_PROTOCOL:
        errors.append(f"protocol must be {ACP_PROTOCOL!r} (got {protocol!r})")
    caps_raw = document.get("capabilities")
    capabilities: tuple[str, ...] = ()
    if caps_raw is not None:
        if not isinstance(caps_raw, list) or not all(
            isinstance(c, str) and c.strip() for c in caps_raw
        ):
            errors.append("capabilities must be a list of non-empty strings")
        elif not caps_raw:
            errors.append("capabilities must not be empty")
        else:
            capabilities = tuple(c.strip() for c in caps_raw)
    cmd_raw = document.get("command")
    command: tuple[str, ...] = ()
    if cmd_raw is not None:
        if isinstance(cmd_raw, str) and cmd_raw.strip():
            command = (cmd_raw.strip(),)
        elif isinstance(cmd_raw, list) and cmd_raw and all(
            isinstance(c, str) and c.strip() for c in cmd_raw
        ):
            command = tuple(cmd_raw)
        else:
            errors.append("command must be a non-empty string or argv list")
    description_raw = document.get("description")
    description = (
        description_raw.strip()
        if isinstance(description_raw, str) and description_raw.strip()
        else None
    )
    if errors:
        raise ValueError(f"{source}: " + "; ".join(errors))
    return AcpDescriptor(
        id=desc_id, name=desc_name, version=desc_version, protocol=protocol,
        capabilities=capabilities, command=command, description=description,
    )

@dataclass
class AcpRegistry:
    """Discovered ACP entries plus every refusal (never raises)."""

    entries: dict[str, AcpDescriptor] = field(default_factory=dict)
    refusals: list[AcpRefusal] = field(default_factory=list)

    def ids(self) -> tuple[str, ...]:
        return tuple(sorted(self.entries))

    def catalogue_rows(self) -> list[dict[str, Any]]:
        rows = [self.entries[k].as_dict() for k in self.ids()]
        for refusal in self.refusals:
            rows.append({
                "id": None, "source": refusal.source,
                "error": "; ".join(refusal.reasons),
                "refused": True,
            })
        return rows

def _document_from_folder(folder: Path) -> tuple[Any, str] | None:
    """Return (document, source) for a folder's ACP descriptor, if any."""
    acp_file = folder / ACP_DESCRIPTOR_NAME
    if acp_file.is_file():
        import json

        try:
            return json.loads(acp_file.read_text(encoding="utf-8")), str(acp_file)
        except (OSError, ValueError) as exc:
            return {"__unreadable__": str(exc)}, str(acp_file)
    plugin_json = folder / "plugin.json"
    if plugin_json.is_file():
        import json

        try:
            payload = json.loads(plugin_json.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None  # folder_plugins already reports the JSON error
        if isinstance(payload, dict) and isinstance(payload.get("acp"), dict):
            return payload["acp"], f"{plugin_json}#acp"
    return None

def discover_acp(folders: Any) -> AcpRegistry:
    """Scan plugin folders for ACP descriptors (read-only, never raises).

    ``folders`` is either a root path (iterated as plugin folders) or
    the :func:`folder_plugins` mapping (folder name -> entry), in which
    case only folders whose entry carries a descriptor-shaped payload
    are considered. Duplicate ids refuse the later descriptor.
    """
    registry = AcpRegistry()
    folder_paths: list[Path] = []
    if isinstance(folders, (str, Path)):
        base = Path(folders)
        if base.is_dir():
            folder_paths = sorted(p for p in base.iterdir() if p.is_dir())
    elif isinstance(folders, dict):
        for entry in folders.values():
            if not isinstance(entry, dict):
                continue
            raw = entry.get("folder_path") or entry.get("folder")
            if raw:
                path = Path(str(raw))
                folder_paths.append(path if path.is_dir() else Path(str(raw)))
    for folder in folder_paths:
        found = _document_from_folder(folder)
        if found is None:
            continue
        document, source = found
        if isinstance(document, dict) and "__unreadable__" in document:
            registry.refusals.append(AcpRefusal(
                source=source,
                reasons=(f"{source}: unreadable descriptor: {document['__unreadable__']}",),
            ))
            continue
        try:
            descriptor = validate_descriptor(document, source=source)
        except ValueError as exc:
            registry.refusals.append(
                AcpRefusal(source=source, reasons=(str(exc),))
            )
            continue
        if descriptor.id in registry.entries:
            registry.refusals.append(AcpRefusal(
                source=source,
                reasons=(f"duplicate ACP id {descriptor.id!r}",),
            ))
            continue
        registry.entries[descriptor.id] = descriptor
    return registry

__all__ = [
    "ACP_DESCRIPTOR_NAME",
    "ACP_PROTOCOL",
    "AcpDescriptor",
    "AcpRefusal",
    "AcpRegistry",
    "discover_acp",
    "validate_descriptor",
]
