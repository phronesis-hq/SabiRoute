"""SC-T7-02: marketplace index generator/validator for ``plugins/``.

The index (``plugins/index.json``) is the checked-in, machine-readable
catalogue a marketplace/registry fetch would serve: every folder plugin
with its version, API version, cli command, readme path, registration
state, and a content sha256 over its ``plugin.json``. It is *generated*
from :func:`sabiroute.harness.plugin.plugin_catalogue` (never hand
edited), and integrity is content-addressing, matching FS-015/FS-009:
any drift between the folder and the index changes the digest and
``--check`` fails.

Signed/checked shape: the doc carries ``index_sha256`` over the
canonical JSON of its entries (sha256 of sha256s — cheap tamper
evidence; a real signature scheme is T7-04 publish territory).

Usage::

    sabiroute plugins index [--write|--check] [--json]

``--check`` exits 0 only when the on-disk index is byte-identical to
a regeneration (drift = 1, missing = 1 with a regenerate hint).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

INDEX_FILENAME = "index.json"
INDEX_FORMAT = 1

#: Entry keys, in stable order as written to disk (sort_keys anyway).
ENTRY_KEYS = (
    "name",
    "version",
    "api_version",
    "cli_command",
    "description",
    "registered",
    "readme",
    "folder",
    "plugin_json_sha256",
)


class PluginIndexError(RuntimeError):
    """The index document failed validation. Message names the defect."""


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _canonical(doc: Mapping[str, Any]) -> str:
    return json.dumps(doc, indent=2, sort_keys=True) + "\n"


def build_entries(
    catalogue: Sequence[Mapping[str, Any]],
    *,
    root: Path,
    sha256_of: Callable[[Path], str] = lambda p: _sha256_text(p.read_text(encoding="utf-8")),
) -> list[dict[str, Any]]:
    """Project catalogue rows onto index entries (+ plugin.json digest)."""
    entries: list[dict[str, Any]] = []
    for row in sorted(catalogue, key=lambda r: str(r.get("name", ""))):
        name = str(row.get("name", ""))
        folder_rel = str(row.get("folder", ""))
        base = root / folder_rel if folder_rel else root / name
        plugin_json = base / "plugin.json"
        digest = sha256_of(plugin_json) if plugin_json.is_file() else ""
        entries.append(
            {
                "name": name,
                "version": str(row.get("version") or ""),
                "api_version": row.get("api_version"),
                "cli_command": str(row.get("cli_command") or ""),
                "description": str(row.get("description") or ""),
                "registered": bool(row.get("registered")),
                "readme": str(row.get("readme") or ""),
                "folder": folder_rel,
                "plugin_json_sha256": digest,
            }
        )
    return entries


def _entries_digest(entries: list[dict[str, Any]]) -> str:
    canonical = json.dumps(entries, sort_keys=True, separators=(",", ":"))
    return _sha256_text(canonical)


def build_index(
    catalogue: Sequence[Mapping[str, Any]], *, root: Path
) -> dict[str, Any]:
    """The full index document for a catalogue (pure apart from reads)."""
    entries = build_entries(catalogue, root=root)
    return {
        "format": INDEX_FORMAT,
        "generated_by": "sabiroute plugins index --write (SC-T7-02)",
        "plugins": entries,
        "index_sha256": _entries_digest(entries),
    }


def render_index(doc: Mapping[str, Any]) -> str:
    """Canonical on-disk text (indent 2, sorted keys, trailing newline)."""
    return _canonical(dict(doc))


def validate_index(doc: Any, *, root: Path) -> list[str]:
    """Return a list of defect strings (empty = valid and current).

    Checks: shape/format, required entry keys, digest self-consistency
    (``index_sha256`` matches the entries), and per-entry plugin.json
    digests against the files on disk. Drift of any kind is a defect.
    """
    defects: list[str] = []
    if not isinstance(doc, dict):
        return ["index is not a JSON object"]
    if doc.get("format") != INDEX_FORMAT:
        defects.append(f"format must be {INDEX_FORMAT}, got {doc.get('format')!r}")
    entries = doc.get("plugins")
    if not isinstance(entries, list):
        defects.append("plugins must be a list")
        return defects
    seen: set[str] = set()
    for i, entry in enumerate(entries):
        if not isinstance(entry, dict):
            defects.append(f"plugins[{i}] is not an object")
            continue
        for key in ENTRY_KEYS:
            if key not in entry:
                defects.append(f"plugins[{i}] missing key {key!r}")
        name = str(entry.get("name", ""))
        if not name:
            defects.append(f"plugins[{i}] has empty name")
            continue
        if name in seen:
            defects.append(f"duplicate plugin name {name!r}")
        seen.add(name)
        if not str(entry.get("version", "")).strip():
            defects.append(f"{name}: empty version")
        api = entry.get("api_version")
        if api is not None and not isinstance(api, int):
            defects.append(f"{name}: api_version must be int or null, got {api!r}")
        folder_rel = str(entry.get("folder", ""))
        base = root / folder_rel if folder_rel else root / name
        plugin_json = base / "plugin.json"
        recorded = str(entry.get("plugin_json_sha256", ""))
        if plugin_json.is_file():
            actual = _sha256_text(plugin_json.read_text(encoding="utf-8"))
            if recorded and recorded != actual:
                defects.append(f"{name}: plugin.json digest drift (recorded != on-disk)")
        elif recorded:
            defects.append(f"{name}: plugin.json recorded but file missing at {plugin_json}")
    if doc.get("index_sha256") != _entries_digest([e for e in entries if isinstance(e, dict)]):
        defects.append("index_sha256 does not match entries digest (tampered or stale)")
    return defects


def check_index(
    root: Path, *, catalogue: list[Mapping[str, Any]] | None = None
) -> tuple[bool, list[str]]:
    """(ok, defects): regenerated index must match the on-disk bytes."""
    from .plugin import plugin_catalogue

    path = root / INDEX_FILENAME
    if not path.is_file():
        return False, [f"index missing at {path}; run: sabiroute plugins index --write"]
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return False, [f"{path}: unreadable: {exc}"]
    defects = validate_index(doc, root=root)
    rows: Sequence[Mapping[str, Any]] = (
        catalogue if catalogue is not None else plugin_catalogue()
    )
    expected = render_index(build_index(rows, root=root))
    if path.read_text(encoding="utf-8") != expected:
        defects.append("index is stale vs plugins/ folder (regenerate with --write)")
    return (not defects), defects


def write_index(
    root: Path, *, catalogue: list[Mapping[str, Any]] | None = None
) -> Path:
    """Generate and write ``plugins/index.json``. Returns the path."""
    from .plugin import plugin_catalogue

    rows = catalogue if catalogue is not None else plugin_catalogue()
    doc = build_index(rows, root=root)
    path = root / INDEX_FILENAME
    path.write_text(render_index(doc), encoding="utf-8")
    return path
