"""PL-11 Tier 0: static plugin registry contract (schema, index, pinning).

Contract only — no fetch, no install, no execution, no signing. Three
pieces, each a pure function over data:

- :func:`validate_registry_entry` / :func:`load_registry_entry` — the
  entry schema (PL11-T0-01). Required fields are exactly the PL-11 §4
  set; ``signature`` is reserved and must be ``None`` until a threat
  model is Accepted.
- :func:`build_registry_index` / :func:`validate_registry_index` — the
  deterministic index (PL11-T0-02): entries sorted by ``id``, duplicate
  ids refused, ``index_sha256`` over the canonical entry list.
- :func:`evaluate_pin` / :func:`is_stale` — pinning and staleness
  (PL11-T0-03): a pinned version must match exactly, a checksum must
  match exactly, and an entry past its verification cadence is
  disclosed as stale, never silently repointed.

Field names are reconciled with the existing content-addressed formats
rather than invented: ``id``/``kind``/``name``/``sha256`` follow
:class:`sabiroute.harness.catalog.CatalogEntry`; ``version`` and the
``index_sha256``-over-entries shape follow
:mod:`sabiroute.harness.plugin_index`; ``checksum_sha256`` is the
artifact digest the publish plan already computes per file
(:mod:`sabiroute.harness.plugin_publish`). The registry adds only the
distribution fields those formats lack: ``artifact_uri``, ``license``,
``install_command``, ``verified_at``, ``category``, ``signature``.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from .errors import ManifestLoadError, ManifestValidationError
from .model import MANIFEST_ID

REGISTRY_FORMAT = 1

#: Required entry fields, in the order PL-11 §4 lists them.
ENTRY_FIELDS: tuple[str, ...] = (
    "name",
    "id",
    "kind",
    "version",
    "artifact_uri",
    "checksum_sha256",
    "license",
    "install_command",
    "verified_at",
    "category",
    "signature",
)

#: Kinds a registry entry may declare. ``plugin`` is the PL-11 default;
#: the two FS-015 catalog kinds are accepted so one schema serves both.
KINDS: frozenset[str] = frozenset({"plugin", "mcp-server", "skill"})

#: Default verification cadence in days (PL-11 §11 leaves the cadence to
#: the owner; this is the documented default until the owner sets one).
DEFAULT_STALE_AFTER_DAYS = 180

_SEMVER = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_URL = re.compile(r"^https?://", re.IGNORECASE)
#: Secret-shaped install arguments (PL11-T2-01 pattern set, applied at
#: the schema layer so a secret-bearing entry can never validate).
_SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"(?i)\b(api[_-]?key|secret|token|password|passwd|bearer)\b\s*(?:[=:]|\s)"
    ),
    re.compile(r"\bsk-[A-Za-z0-9_-]{16,}"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
)


class RegistryError(RuntimeError):
    """The registry index document failed validation. Message names the defect."""


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _canonical(doc: Any) -> str:
    return json.dumps(doc, sort_keys=True, separators=(",", ":"))


def _parse_verified_at(value: object) -> date | None:
    """Timezone-aware ISO 8601 date or timestamp → date; None if invalid."""
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    try:
        if "T" in text or " " in text:
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                return None
            return parsed.astimezone(UTC).date()
        return date.fromisoformat(text)
    except ValueError:
        return None


def validate_registry_entry(document: object) -> list[str]:
    """Return every rule violation; empty means valid (PL11-T0-01)."""
    if not isinstance(document, Mapping):
        return ["registry entry must be a mapping"]
    errors: list[str] = []
    for key in document:
        if key not in ENTRY_FIELDS:
            errors.append(f"unknown field '{key}'")
    for key in ENTRY_FIELDS:
        if key not in document:
            errors.append(f"missing required field '{key}'")

    ident = document.get("id")
    if not isinstance(ident, str) or not MANIFEST_ID.match(ident):
        errors.append("id must match [a-z0-9][a-z0-9-]* (max 40 chars)")

    name = document.get("name")
    if not isinstance(name, str) or not name.strip():
        errors.append("name must be a non-empty string")

    kind = document.get("kind")
    if kind not in KINDS:
        errors.append(f"kind must be one of {', '.join(sorted(KINDS))}")

    version = document.get("version")
    if not isinstance(version, str) or not _SEMVER.match(version):
        errors.append("version must be semantic version MAJOR.MINOR.PATCH")

    uri = document.get("artifact_uri")
    if not isinstance(uri, str) or not _URL.match(uri):
        errors.append("artifact_uri must be an http(s) URL")

    checksum = document.get("checksum_sha256")
    if not isinstance(checksum, str) or not _SHA256.match(checksum):
        errors.append("checksum_sha256 must be 64 lowercase hex characters")

    license_ = document.get("license")
    if not isinstance(license_, str) or not license_.strip():
        errors.append("license must be a non-empty SPDX identifier")

    command = document.get("install_command")
    if not isinstance(command, str) or not command.strip():
        errors.append("install_command must be a non-empty string")
    elif any(p.search(command) for p in _SECRET_PATTERNS):
        errors.append("install_command must not contain secret-like arguments")

    if _parse_verified_at(document.get("verified_at")) is None:
        errors.append(
            "verified_at must be an ISO 8601 date or timezone-aware timestamp"
        )

    category = document.get("category")
    if not isinstance(category, str) or not category.strip():
        errors.append("category must be a non-empty string")

    if document.get("signature") is not None:
        errors.append("signature must be null (signing is deferred, PL-11 §2)")
    return errors


def load_registry_entry(path: str | Path) -> dict[str, Any]:
    """Read one JSON entry file and validate it. Raises on any defect."""
    entry_path = Path(path)
    try:
        data = entry_path.read_bytes()
    except OSError as exc:
        raise ManifestLoadError(f"{path}: cannot read registry entry: {exc}") from exc
    digest = _sha256_text(data.decode("utf-8", errors="replace"))
    try:
        document = json.loads(data)
    except ValueError as exc:
        raise ManifestLoadError(
            f"{path}: cannot parse registry entry JSON: {exc}", sha256=digest
        ) from exc
    errors = validate_registry_entry(document)
    if errors:
        raise ManifestValidationError(errors, path=str(entry_path), sha256=digest)
    return dict(document)


def build_registry_index(entries: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Deterministic index document (PL11-T0-02).

    Entries are sorted by ``id``; a duplicate id raises
    :class:`RegistryError` naming both positions. ``index_sha256`` is
    the sha256 of the canonical (sorted-key, compact) entry list, the
    same "sha256 of sha256s" shape :mod:`plugin_index` uses.
    """
    rows: list[dict[str, Any]] = []
    seen: dict[str, int] = {}
    for position, entry in enumerate(entries):
        if not isinstance(entry, Mapping):
            raise RegistryError(f"entry {position} is not a mapping")
        ident = entry.get("id")
        if not isinstance(ident, str) or not ident:
            raise RegistryError(f"entry {position} has no id")
        if ident in seen:
            raise RegistryError(
                f"duplicate registry id '{ident}' at positions "
                f"{seen[ident]} and {position}"
            )
        seen[ident] = position
        rows.append(dict(entry))
    rows.sort(key=lambda r: str(r["id"]))
    return {
        "format": REGISTRY_FORMAT,
        "entries": rows,
        "index_sha256": _sha256_text(_canonical(rows)),
    }


def validate_registry_index(doc: object) -> list[str]:
    """Return every defect in an index document; empty means valid."""
    if not isinstance(doc, Mapping):
        return ["registry index is not an object"]
    defects: list[str] = []
    if doc.get("format") != REGISTRY_FORMAT:
        defects.append(f"format must be {REGISTRY_FORMAT}, got {doc.get('format')!r}")
    entries = doc.get("entries")
    if not isinstance(entries, list):
        defects.append("entries must be a list")
        return defects
    seen: set[str] = set()
    previous: str | None = None
    for i, entry in enumerate(entries):
        for error in validate_registry_entry(entry):
            defects.append(f"entries[{i}]: {error}")
        if not isinstance(entry, Mapping):
            continue
        ident = entry.get("id")
        if isinstance(ident, str):
            if ident in seen:
                defects.append(f"duplicate registry id '{ident}'")
            seen.add(ident)
            if previous is not None and ident < previous:
                defects.append(
                    f"entries not sorted by id: '{ident}' after '{previous}'"
                )
            previous = ident
    expected = _sha256_text(
        _canonical([e for e in entries if isinstance(e, Mapping)])
    )
    if doc.get("index_sha256") != expected:
        defects.append("index_sha256 does not match entries digest (tampered or stale)")
    return defects


def render_registry_index(doc: Mapping[str, Any]) -> str:
    """Canonical on-disk text (indent 2, sorted keys, trailing newline)."""
    return json.dumps(dict(doc), indent=2, sort_keys=True) + "\n"


@dataclass(frozen=True)
class PinResult:
    """Outcome of checking one entry against a pin (PL11-T0-03)."""

    ok: bool
    reasons: tuple[str, ...]


def evaluate_pin(
    entry: Mapping[str, Any],
    *,
    pinned_version: str | None = None,
    expected_checksum: str | None = None,
) -> PinResult:
    """Refuse any pin mismatch; never repoint to a newer version.

    A pinned version must equal the entry's version exactly (no range,
    no "latest"). A supplied checksum must equal ``checksum_sha256``
    exactly. Both mismatches are reported together.
    """
    reasons: list[str] = []
    if pinned_version is not None and entry.get("version") != pinned_version:
        reasons.append(
            f"version mismatch: pinned {pinned_version!r}, "
            f"entry has {entry.get('version')!r}"
        )
    if expected_checksum is not None and entry.get("checksum_sha256") != expected_checksum:
        reasons.append("checksum mismatch: artifact does not match the pin")
    return PinResult(ok=not reasons, reasons=tuple(reasons))


def is_stale(
    entry: Mapping[str, Any],
    *,
    today: date | None = None,
    stale_after_days: int = DEFAULT_STALE_AFTER_DAYS,
) -> bool:
    """True when ``verified_at`` is older than the cadence (disclosed, not hidden)."""
    verified = _parse_verified_at(entry.get("verified_at"))
    if verified is None:
        return True
    current = today if today is not None else datetime.now(UTC).date()
    return (current - verified).days > stale_after_days


def stale_entries(
    entries: Sequence[Mapping[str, Any]],
    *,
    today: date | None = None,
    stale_after_days: int = DEFAULT_STALE_AFTER_DAYS,
) -> list[str]:
    """Ids of stale entries, sorted — the disclosure list for a caller."""
    return sorted(
        str(e.get("id"))
        for e in entries
        if is_stale(e, today=today, stale_after_days=stale_after_days)
    )


# --- PL11-T1: discovery and verification --------------------------------


class RegistryFetchError(RuntimeError):
    """The static index could not be fetched. Classified; never cached.

    ``reason`` is one of ``network``, ``http``, ``timeout`` or ``parse``
    so a caller can distinguish a provider outage from a bad index. No
    fallback to a stale copy: T5 (cache) is not authorized.
    """

    def __init__(self, message: str, *, reason: str) -> None:
        self.reason = reason
        super().__init__(message)


@dataclass(frozen=True)
class RegistryIndex:
    """A validated index plus where it came from (PL11-T1-01)."""

    document: dict[str, Any]
    source: str

    @property
    def entries(self) -> tuple[dict[str, Any], ...]:
        return tuple(self.document.get("entries", ()))

    def get(self, plugin_id: str) -> dict[str, Any]:
        """One entry by id; a missing id is an explicit refusal (T2-04)."""
        for entry in self.entries:
            if entry.get("id") == plugin_id:
                return entry
        raise RegistryError(f"unknown plugin id '{plugin_id}'")

    def query(
        self,
        *,
        id: str | None = None,
        name: str | None = None,
        category: str | None = None,
    ) -> list[dict[str, Any]]:
        return query_entries(
            self.entries, id=id, name=name, category=category
        )


def query_entries(
    entries: Iterable[Mapping[str, Any]],
    *,
    id: str | None = None,
    name: str | None = None,
    category: str | None = None,
) -> list[dict[str, Any]]:
    """Filter entries by id/name/category; results stay sorted by id (T1-02)."""
    rows = [dict(e) for e in entries]
    if id is not None:
        rows = [e for e in rows if e.get("id") == id]
    if name is not None:
        rows = [e for e in rows if e.get("name") == name]
    if category is not None:
        rows = [e for e in rows if e.get("category") == category]
    return sorted(rows, key=lambda e: str(e.get("id", "")))


def _index_from_document(document: object, *, source: str) -> RegistryIndex:
    defects = validate_registry_index(document)
    if defects:
        raise RegistryError(
            f"{source}: invalid registry index: " + "; ".join(defects)
        )
    assert isinstance(document, Mapping)
    return RegistryIndex(document=dict(document), source=source)


def load_index(path: str | Path) -> RegistryIndex:
    """Read and validate a static index from a local file (offline path)."""
    index_path = Path(path)
    try:
        data = index_path.read_bytes()
    except OSError as exc:
        raise RegistryFetchError(
            f"{index_path}: cannot read registry index: {exc}", reason="network"
        ) from exc
    try:
        document = json.loads(data)
    except ValueError as exc:
        raise RegistryFetchError(
            f"{index_path}: cannot parse registry index JSON: {exc}", reason="parse"
        ) from exc
    return _index_from_document(document, source=str(index_path))


def fetch_index(url: str, *, timeout: float = 10.0) -> RegistryIndex:
    """Fetch a static index over http(s). No cache, no retry, no execution."""
    import urllib.error
    import urllib.request

    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:  # noqa: S310
            data = response.read()
    except urllib.error.HTTPError as exc:
        raise RegistryFetchError(
            f"{url}: HTTP {exc.code} fetching registry index", reason="http"
        ) from exc
    except TimeoutError as exc:
        raise RegistryFetchError(
            f"{url}: timed out fetching registry index", reason="timeout"
        ) from exc
    except urllib.error.URLError as exc:
        raise RegistryFetchError(
            f"{url}: network failure fetching registry index: {exc.reason}",
            reason="network",
        ) from exc
    except OSError as exc:
        raise RegistryFetchError(
            f"{url}: network failure fetching registry index: {exc}", reason="network"
        ) from exc
    try:
        document = json.loads(data)
    except ValueError as exc:
        raise RegistryFetchError(
            f"{url}: cannot parse registry index JSON: {exc}", reason="parse"
        ) from exc
    return _index_from_document(document, source=url)


def read_index(source: str | Path, *, timeout: float = 10.0) -> RegistryIndex:
    """Read a static index from a local path or an http(s) URL (T1-01)."""
    text = str(source)
    if text.startswith(("http://", "https://")):
        return fetch_index(text, timeout=timeout)
    return load_index(text)


def verify_artifact(
    entry: Mapping[str, Any], artifact_path: str | Path
) -> PinResult:
    """Recompute the artifact sha256 and compare with the entry (T1-03).

    A missing file or a digest mismatch is a refusal, never a pass. The
    entry's ``checksum_sha256`` is the only accepted value.
    """
    path = Path(artifact_path)
    try:
        data = path.read_bytes()
    except OSError as exc:
        return PinResult(ok=False, reasons=(f"cannot read artifact: {exc}",))
    actual = hashlib.sha256(data).hexdigest()
    expected = entry.get("checksum_sha256")
    if actual != expected:
        return PinResult(
            ok=False,
            reasons=(
                f"checksum mismatch: artifact sha256 {actual} != "
                f"entry checksum_sha256 {expected}",
            ),
        )
    return PinResult(ok=True, reasons=())


def registry_state(
    index: RegistryIndex,
    *,
    today: date | None = None,
    stale_after_days: int = DEFAULT_STALE_AFTER_DAYS,
) -> dict[str, Any]:
    """Explicit, fail-closed state summary (T2-04).

    Duplicate ids, missing required fields and stale entries are each
    named; an empty ``defects`` list is the only "healthy" answer.
    """
    defects = validate_registry_index(index.document)
    stale = stale_entries(
        index.entries, today=today, stale_after_days=stale_after_days
    )
    return {
        "source": index.source,
        "count": len(index.entries),
        "defects": defects,
        "stale": stale,
        "ok": not defects,
    }


# --- PL11-T3: static publication ----------------------------------------


def load_entries_dir(directory: str | Path) -> list[dict[str, Any]]:
    """Load and validate every ``*.json`` entry in a directory (T3-01)."""
    base = Path(directory)
    if not base.is_dir():
        raise RegistryError(f"entries directory not found: {base}")
    entries = [load_registry_entry(path) for path in sorted(base.glob("*.json"))]
    return sorted(entries, key=lambda e: str(e["id"]))


def write_index(entries_dir: str | Path, out_path: str | Path) -> Path:
    """Build the index from an entries directory and write canonical JSON."""
    document = build_registry_index(load_entries_dir(entries_dir))
    path = Path(out_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_registry_index(document), encoding="utf-8")
    return path


