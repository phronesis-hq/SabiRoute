"""FS-015 slice 1: bounded MCP/skills catalog loader + validator.

Mirrors the harness manifest loader contract: two sources (built-in
``catalogs/*.catalog.yaml`` then user ``harness_plane.catalog_paths``),
invalid entries quarantined with sha256 + reasons, duplicates raise.
This slice loads and validates only; it derives no proxy policy and
renders nothing (slices 2-3).
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .badges import Badge, derive_badge, load_records
from .errors import ManifestLoadError, ManifestValidationError
from .model import MANIFEST_ID

CATALOG_SUFFIXES: tuple[str, ...] = (".catalog.yaml", ".catalog.yml")
BUILTIN_CATALOG_DIR = Path(__file__).resolve().parent / "catalogs"

_KINDS = frozenset({"mcp-server", "skill"})
_TRANSPORTS = frozenset({"stdio", "http"})
_TOP = frozenset({"format", "id", "kind", "name", "maintainer", "homepage", "server", "skill"})
_SERVER = frozenset({"transport", "policy_ref"})
_SKILL = frozenset({"path_ref", "format"})
_URL = re.compile(r"^https?://", re.IGNORECASE)
# seat-relative discipline (FS-015 T4): no absolute, ~, or .. segment.
_REL = re.compile(r"^(?!/)(?!~)(?![a-zA-Z]:)(?:[A-Za-z0-9._-]+/)*[A-Za-z0-9._-]+$")


def _is_relative_safe(path: str) -> bool:
    if not _REL.match(path):
        return False
    return ".." not in path.split("/")


def validate_catalog_entry(document: object) -> list[str]:
    """Return every rule violation; empty means valid (FS-015 §1)."""
    if not isinstance(document, Mapping):
        return ["catalog entry must be a mapping"]
    errors: list[str] = []
    for key in document:
        if key not in _TOP:
            errors.append(f"unknown top-level field '{key}'")
    fmt = document.get("format")
    if not isinstance(fmt, int) or isinstance(fmt, bool) or fmt != 1:
        errors.append("format must be the integer 1")
    ident = document.get("id")
    if not isinstance(ident, str) or not MANIFEST_ID.match(ident):
        errors.append("id must match [a-z0-9][a-z0-9-]* (max 40 chars)")
    kind = document.get("kind")
    if kind not in _KINDS:
        errors.append("kind must be mcp-server or skill")
    for scalar in ("name", "maintainer"):
        value = document.get(scalar)
        if not isinstance(value, str) or not value.strip():
            errors.append(f"{scalar} must be a non-empty string")
    homepage = document.get("homepage")
    if homepage is not None and (not isinstance(homepage, str) or not _URL.match(homepage)):
        errors.append("homepage must be an http(s) URL when present")
    server = document.get("server")
    skill = document.get("skill")
    if kind == "mcp-server":
        if skill is not None:
            errors.append("skill must not be present on an mcp-server entry")
        if not isinstance(server, Mapping):
            errors.append("server must be a mapping on an mcp-server entry")
        else:
            for key in server:
                if key not in _SERVER:
                    errors.append(f"server.{key}: unknown field")
            if server.get("transport") not in _TRANSPORTS:
                errors.append("server.transport must be stdio or http")
            ref = server.get("policy_ref")
            if not isinstance(ref, str) or not ref.strip():
                errors.append("server.policy_ref must be a non-empty string")
    elif kind == "skill":
        if server is not None:
            errors.append("server must not be present on a skill entry")
        if not isinstance(skill, Mapping):
            errors.append("skill must be a mapping on a skill entry")
        else:
            for key in skill:
                if key not in _SKILL:
                    errors.append(f"skill.{key}: unknown field")
            path_ref = skill.get("path_ref")
            if not isinstance(path_ref, str) or not _is_relative_safe(path_ref):
                errors.append(
                    "skill.path_ref must be a safe seat-relative path"
                    " (no absolute, ~, or ..)"
                )
            sformat = skill.get("format")
            if not isinstance(sformat, str) or not sformat.strip():
                errors.append("skill.format must be a non-empty string")
    return errors


@dataclass(frozen=True)
class CatalogEntry:
    """One validated catalog entry plus provenance (FS-015 §1)."""

    id: str
    kind: str
    name: str
    maintainer: str
    homepage: str | None
    server_transport: str | None
    policy_ref: str | None
    skill_path_ref: str | None
    skill_format: str | None
    sha256: str
    path: str
    source: str  # "builtin" | "user"

    def as_dict(self) -> dict[str, Any]:
        """Stable-key-order rendering for slice 2 (no secrets, refs only)."""
        return {
            "id": self.id,
            "kind": self.kind,
            "name": self.name,
            "maintainer": self.maintainer,
            "homepage": self.homepage,
            "server": {"transport": self.server_transport, "policy_ref": self.policy_ref}
            if self.kind == "mcp-server"
            else None,
            "skill": {"path_ref": self.skill_path_ref, "format": self.skill_format}
            if self.kind == "skill"
            else None,
            "sha256": self.sha256,
            "source": self.source,
        }


@dataclass(frozen=True)
class RejectedCatalogEntry:
    path: str
    sha256: str
    errors: tuple[str, ...]
    source: str


@dataclass
class CatalogRegistry:
    entries: dict[str, CatalogEntry] = field(default_factory=dict)
    rejected: list[RejectedCatalogEntry] = field(default_factory=list)
    builtin_dir: str | None = None
    user_paths: tuple[str, ...] = ()

    def __len__(self) -> int:
        return len(self.entries)

    def __contains__(self, entry_id: object) -> bool:
        return entry_id in self.entries

    def get(self, entry_id: str) -> CatalogEntry | None:
        return self.entries.get(entry_id)

    def ids(self) -> tuple[str, ...]:
        return tuple(sorted(self.entries))


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_catalog_document(path: Path) -> tuple[object, str]:
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise ManifestLoadError(f"{path}: cannot read catalog entry: {exc}") from exc
    digest = _digest(data)
    try:
        document = yaml.safe_load(data)
    except yaml.YAMLError as exc:
        raise ManifestLoadError(
            f"{path}: cannot parse catalog YAML: {exc}", sha256=digest
        ) from exc
    return document, digest


def load_catalog_entry(
    path: str | Path,
    *,
    source: str = "user",
    known_policy_refs: Iterable[str] | None = None,
) -> CatalogEntry:
    """Load+validate one catalog file.

    ``known_policy_refs``: when given, an mcp-server entry naming a ref
    outside it raises ManifestValidationError (quarantined, never
    defaulted to allow — FS-015 §1). When None, slice 1 validates shape
    only; slice 2 wires the live policy set.
    """
    entry_path = Path(path)
    document, digest = read_catalog_document(entry_path)
    errors = validate_catalog_entry(document)
    assert isinstance(document, Mapping)
    if not errors and known_policy_refs is not None:
        server = document.get("server") or {}
        ref = server.get("policy_ref") if isinstance(server, Mapping) else None
        if ref is not None and ref not in set(known_policy_refs):
            errors.append(f"server.policy_ref '{ref}' does not exist in config")
    if errors:
        raise ManifestValidationError(errors, path=str(entry_path), sha256=digest)
    server_raw = document.get("server")
    skill_raw = document.get("skill")
    server_m: Mapping[str, Any] = server_raw if isinstance(server_raw, Mapping) else {}
    skill_m: Mapping[str, Any] = skill_raw if isinstance(skill_raw, Mapping) else {}
    homepage = document.get("homepage")
    return CatalogEntry(
        id=str(document["id"]),
        kind=str(document["kind"]),
        name=str(document["name"]),
        maintainer=str(document["maintainer"]),
        homepage=homepage if isinstance(homepage, str) else None,
        server_transport=str(server_m["transport"]) if server_m.get("transport") else None,
        policy_ref=str(server_m["policy_ref"]) if server_m.get("policy_ref") else None,
        skill_path_ref=str(skill_m["path_ref"]) if skill_m.get("path_ref") else None,
        skill_format=str(skill_m["format"]) if skill_m.get("format") else None,
        sha256=digest,
        path=str(entry_path),
        source=source,
    )


def _catalog_files(directory: Path) -> list[Path]:
    return sorted(
        p for p in directory.iterdir() if p.is_file() and p.name.endswith(CATALOG_SUFFIXES)
    )


def _expand_user_path(raw: str | Path) -> list[Path]:
    path = Path(raw).expanduser()
    if not path.exists():
        raise ManifestLoadError(f"catalog path does not exist: {path}")
    if path.is_dir():
        return _catalog_files(path)
    if path.is_file():
        if not path.name.endswith(CATALOG_SUFFIXES):
            raise ManifestLoadError(
                f"catalog file is not a catalog entry "
                f"({' or '.join(CATALOG_SUFFIXES)}): {path}"
            )
        return [path]
    raise ManifestLoadError(f"catalog path is neither a file nor a directory: {path}")


def load_catalog(
    catalog_paths: Iterable[str | Path] = (),
    *,
    builtin_dir: str | Path | None = None,
    known_policy_refs: Iterable[str] | None = None,
) -> CatalogRegistry:
    """Load built-in (if any) then user catalog entries.

    Invalid entries are quarantined in ``rejected``; unreadable paths and
    duplicate ids raise ``ManifestLoadError`` (same contract as
    ``load_registry``). FS-015 acceptance #3 requires the duplicate be
    *reported*: the raise names both paths and sources.
    """
    builtin_path = Path(builtin_dir) if builtin_dir is not None else BUILTIN_CATALOG_DIR
    registry = CatalogRegistry(
        builtin_dir=str(builtin_path) if builtin_path.exists() else None,
        user_paths=tuple(str(Path(p).expanduser()) for p in catalog_paths),
    )

    def _add(path: Path, *, source: str) -> None:
        try:
            entry = load_catalog_entry(path, source=source, known_policy_refs=known_policy_refs)
        except ManifestValidationError as exc:
            registry.rejected.append(
                RejectedCatalogEntry(str(path), exc.sha256 or "", exc.errors, source)
            )
            return
        except ManifestLoadError as exc:
            registry.rejected.append(
                RejectedCatalogEntry(str(path), exc.sha256 or "", (str(exc),), source)
            )
            return
        existing = registry.entries.get(entry.id)
        if existing is not None:
            raise ManifestLoadError(
                f"duplicate catalog entry id '{entry.id}': {existing.path} "
                f"({existing.source}) and {entry.path} ({source})"
            )
        registry.entries[entry.id] = entry

    if builtin_path.exists():
        for path in _catalog_files(builtin_path):
            _add(path, source="builtin")
    for raw in registry.user_paths:
        for path in _expand_user_path(raw):
            _add(path, source="user")
    return registry


# NOTE (FS-015 D-49-D, amended): the catalog is a projection only.
# It derives badges and registry display; it never derives ADR-003
# proxy policy. The firewall allowlist comes from config (tool_firewall.servers),
# never from catalog files. There is deliberately no
# derive_proxy_allowlist helper.

def build_catalog_badges(
    catalog: CatalogRegistry, *, records_dir: Path
) -> tuple[dict[str, Badge], list[Any]]:
    """Derive one FS-009 badge per catalog entry (FS-015 §3).

    Reuses :func: unchanged:
    content-addressed by the entry sha256, records keyed by entry id.
    Catalog entries carry no version pin and no tested claim, so
    verified requires a completed record whose digest matches the
    current entry bytes; a hand-edited claim in YAML earns nothing.
    User entries are always local; no record is untested.
    Returns (badges_by_id, record_problems).
    """

    by_id, problems = load_records(records_dir)
    badges: dict[str, Badge] = {}
    for entry in catalog.entries.values():
        badges[entry.id] = derive_badge(
            manifest_id=entry.id,
            name=entry.name,
            manifest_sha256=entry.sha256,
            pinned_version=None,
            claimed_tested=False,
            source=entry.source,
            records=by_id.get(entry.id, ()),
        )
    return badges, problems


def render_catalog_section(
    catalog: CatalogRegistry,
    badges: dict[str, Badge] | None = None,
) -> list[str]:
    """Text lines for the `seat registry` catalog section (FS-015 §4).

    Honest empty state: absence reads as "no catalog entries", never as
    "all tools allowed". Quarantined entries are named with reasons.
    When badges is given each entry line gains badge=<level>
    (FS-015 §3); without it lines render as in slice 2.
    """

    lines = ["CATALOG"]
    if not catalog.entries and not catalog.rejected:
        lines.append("no catalog entries")
        return lines
    for entry in sorted(catalog.entries.values(), key=lambda e: e.id):
        feeds = entry.policy_ref or "—"
        badge_suffix = ""
        if badges is not None and entry.id in badges:
            badge_suffix = f" badge={badges[entry.id].badge}"
        lines.append(
            f"{entry.id} {entry.kind} {entry.source} feeds={feeds}{badge_suffix}"
        )
    for rejected in catalog.rejected:
        lines.append(
            f"! quarantined {rejected.path} ({rejected.source}): "
            + "; ".join(rejected.errors)
        )
    return lines


def catalog_section_dict(
    catalog: CatalogRegistry,
    badges: dict[str, Badge] | None = None,
) -> dict[str, Any]:
    """Stable-key-order JSON for the catalog section (FS-015 §4 acceptance 9).

    Entries carry refs only — no commands, env values, or secrets.
    When badges is given each entry dict gains a badge key with
    the derived FS-009 badge (FS-015 §3).
    """

    def _entry_dict(entry: CatalogEntry) -> dict[str, Any]:
        rendered: dict[str, Any] = dict(entry.as_dict())
        if badges is not None and entry.id in badges:
            rendered["badge"] = badges[entry.id].as_dict()
        return rendered

    return {
        "entries": [
            _entry_dict(entry)
            for entry in sorted(catalog.entries.values(), key=lambda e: e.id)
        ],
        "rejected": [
            {
                "path": rejected.path,
                "sha256": rejected.sha256,
                "errors": list(rejected.errors),
                "source": rejected.source,
            }
            for rejected in catalog.rejected
        ],
    }


def _known_policy_refs_from(config: Any) -> frozenset[str] | None:
    """The live ADR-003 policy-block names a catalog entry may feed.

    Sourced from tool_firewall.servers[].name plus the single
    tool_firewall.policy block (named "default"). Returns None
    when the config carries no firewall block at all, in which case
    shape-only validation applies (slice-1 contract preserved).
    """

    firewall = None
    if isinstance(config, Mapping):
        firewall = config.get("tool_firewall")
    else:
        firewall = getattr(config, "tool_firewall", None)
    if firewall is None:
        return None
    if isinstance(firewall, Mapping):
        servers = firewall.get("servers") or ()
        names = {
            str(s.get("name"))
            for s in servers
            if isinstance(s, Mapping) and s.get("name")
        }
        if firewall.get("policy") is not None:
            names.add("default")
        return frozenset(names)
    servers = getattr(firewall, "servers", None) or ()
    names = {
        str(s.name)
        for s in servers
        if getattr(s, "name", None)
    }
    if getattr(firewall, "policy", None) is not None:
        names.add("default")
    return frozenset(names)


def catalog_from_config(config: Any) -> CatalogRegistry:
    """Build a catalog from ``harness_plane.catalog_paths`` (config or mapping)."""
    if config is None:
        return load_catalog()
    if isinstance(config, Mapping):
        if "harness_plane" in config:
            config = config.get("harness_plane") or {}
            if not isinstance(config, Mapping):
                raise ManifestLoadError(
                    "harness_plane must be a mapping when building a catalog"
                )
        paths = config.get("catalog_paths") or ()
    else:
        settings = getattr(config, "harness_plane", None)
        holder = settings if settings is not None else config
        if not hasattr(holder, "catalog_paths"):
            raise ManifestLoadError(
                "cannot read harness_plane.catalog_paths from "
                f"{type(config).__name__}: expected SabiRouteConfig, "
                "HarnessPlaneSettings or a mapping"
            )
        paths = holder.catalog_paths or ()
    return load_catalog(
        paths, known_policy_refs=_known_policy_refs_from(config)
    )
