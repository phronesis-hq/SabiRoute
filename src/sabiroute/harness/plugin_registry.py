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
from dataclasses import dataclass, field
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
#: ``route-pack`` (PL-2) and ``capability-pack`` (PL-4) join under the
#: same conventions at PL11-T4-03.
KINDS: frozenset[str] = frozenset(
    {"plugin", "mcp-server", "skill", "route-pack", "capability-pack"}
)

#: The PL-2/PL-4 pack kinds, validated by :func:`validate_pack_entry`.
PACK_KINDS: frozenset[str] = frozenset({"route-pack", "capability-pack"})

#: Default verification cadence in days (PL-11 §11 leaves the cadence to
#: the owner; this is the documented default until the owner sets one).
DEFAULT_STALE_AFTER_DAYS = 180

_SEMVER = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_URL = re.compile(r"^https?://", re.IGNORECASE)

#: SEC-01: the index is fetched over https only. A plaintext fetch lets a
#: network attacker rewrite both the entries and the ``index_sha256`` that
#: is supposed to protect them, so http is refused before any socket opens.
_HTTPS_URL = re.compile(r"^https://", re.IGNORECASE)

#: SEC-01: hard cap on the index body. The committed index is a few KiB;
#: an unbounded ``read()`` lets a hostile or broken origin stream until the
#: process runs out of memory.
MAX_INDEX_BYTES = 1_048_576

#: SEC-01: out-of-band digest file published beside the index. The digest
#: inside the index cannot authenticate itself; this one is fetched from a
#: separate location and compared against the recomputed entries digest.
INDEX_DIGEST_SUFFIX = ".sha256"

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

    errors.extend(validate_signature(document.get("signature")))
    return errors


#: SEC-01: the only signature algorithm the registry accepts. Ed25519 over
#: the canonical entry (every field except ``signature``) is what
#: :func:`sign_entry` produces and :func:`verify_entry_signature` checks.
SIGNATURE_ALGORITHM = "ed25519"

#: SEC-01: the key id the committed entries are signed with. The public key
#: is published out of band (``registry/keys/<key_id>.pub``); the private
#: key never enters the repository.
DEFAULT_SIGNING_KEY_ID = "sabiroute-registry-2026"

_SIGNATURE_FIELDS: frozenset[str] = frozenset({"alg", "key_id", "sig"})


def validate_signature(signature: object) -> list[str]:
    """Return every defect in an entry ``signature``; empty means valid.

    ``None`` is still accepted: an unsigned entry is a disclosed state, not
    a silent one — :func:`verify_entry_signature` refuses it when a key is
    supplied. A present signature must be exactly ``{alg, key_id, sig}``
    with ``alg == "ed25519"`` and a 128-hex-character (64-byte) signature.
    """
    if signature is None:
        return []
    if not isinstance(signature, Mapping):
        return ["signature must be null or an object {alg, key_id, sig}"]
    errors: list[str] = []
    extra = set(signature) - _SIGNATURE_FIELDS
    if extra:
        errors.append(
            "signature has unknown fields: " + ", ".join(sorted(map(str, extra)))
        )
    if signature.get("alg") != SIGNATURE_ALGORITHM:
        errors.append(f"signature.alg must be '{SIGNATURE_ALGORITHM}'")
    key_id = signature.get("key_id")
    if not isinstance(key_id, str) or not key_id.strip():
        errors.append("signature.key_id must be a non-empty string")
    sig = signature.get("sig")
    if not isinstance(sig, str) or not re.fullmatch(r"[0-9a-f]{128}", sig):
        errors.append("signature.sig must be 128 lowercase hex characters")
    return errors


def signing_payload(entry: Mapping[str, Any]) -> bytes:
    """Canonical bytes a signature covers: the entry minus ``signature``."""
    body = {key: value for key, value in entry.items() if key != "signature"}
    return _canonical(body).encode("utf-8")


def sign_entry(
    entry: Mapping[str, Any], *, private_key: Any, key_id: str = DEFAULT_SIGNING_KEY_ID
) -> dict[str, Any]:
    """Return a copy of ``entry`` carrying an Ed25519 signature (SEC-01).

    ``private_key`` is an ``ed25519.Ed25519PrivateKey``. The signature is
    over :func:`signing_payload`, so it covers every other field including
    ``checksum_sha256`` and ``artifact_uri``.
    """
    signature = private_key.sign(signing_payload(entry))
    signed = dict(entry)
    signed["signature"] = {
        "alg": SIGNATURE_ALGORITHM,
        "key_id": key_id,
        "sig": signature.hex(),
    }
    return signed


def verify_entry_signature(
    entry: Mapping[str, Any], *, public_key: Any
) -> PinResult:
    """Check one entry's signature against ``public_key`` (SEC-01).

    A missing or malformed signature is a refusal, never a pass: an entry
    that claims to be signed but is not must not be treated as trusted.
    """
    signature = entry.get("signature")
    defects = validate_signature(signature)
    if defects:
        return PinResult(ok=False, reasons=tuple(defects))
    if signature is None:
        return PinResult(ok=False, reasons=("entry is unsigned",))
    assert isinstance(signature, Mapping)
    from cryptography.exceptions import InvalidSignature

    try:
        public_key.verify(
            bytes.fromhex(str(signature["sig"])), signing_payload(entry)
        )
    except InvalidSignature:
        return PinResult(ok=False, reasons=("signature does not verify",))
    return PinResult(ok=True, reasons=())


def verify_index_signatures(
    index: RegistryIndex, *, public_key: Any, require_signed: bool = True
) -> PinResult:
    """Check every entry's signature; any unsigned or bad entry refuses (SEC-01)."""
    reasons: list[str] = []
    for entry in index.entries:
        if not isinstance(entry, Mapping):
            continue
        ident = str(entry.get("id"))
        if entry.get("signature") is None and not require_signed:
            continue
        result = verify_entry_signature(entry, public_key=public_key)
        if not result.ok:
            reasons.extend(f"{ident}: {reason}" for reason in result.reasons)
    return PinResult(ok=not reasons, reasons=tuple(reasons))


def load_public_key(path: str | Path) -> Any:
    """Load an Ed25519 public key from a PEM file (SEC-01)."""
    from cryptography.hazmat.primitives.serialization import load_pem_public_key

    key = load_pem_public_key(Path(path).read_bytes())
    if not hasattr(key, "verify"):
        raise RegistryError(f"{path}: not a public key")
    return key


def load_private_key(path: str | Path) -> Any:
    """Load an Ed25519 private key from a PEM file (SEC-01, signing only)."""
    from cryptography.hazmat.primitives.serialization import load_pem_private_key

    return load_pem_private_key(Path(path).read_bytes(), password=None)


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

    ``reason`` is one of ``network``, ``http``, ``timeout``, ``parse``,
    ``insecure`` (SEC-01: not https) or ``too_large`` (SEC-01: over the
    body cap), so a caller can distinguish a provider outage from a bad
    index. No fallback to a stale copy: T5 (cache) is not authorized.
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


def _read_capped(response: Any, url: str, *, limit: int = MAX_INDEX_BYTES) -> bytes:
    """Read at most ``limit`` bytes; a longer body is a refusal (SEC-01)."""
    headers = getattr(response, "headers", None)
    declared = headers.get("Content-Length") if headers is not None else None
    if declared is not None:
        try:
            too_big = int(declared) > limit
        except ValueError:
            too_big = False
        if too_big:
            raise RegistryFetchError(
                f"{url}: index body declares {declared} bytes, over the "
                f"{limit}-byte cap",
                reason="too_large",
            )
    data: bytes = response.read(limit + 1)
    if len(data) > limit:
        raise RegistryFetchError(
            f"{url}: index body exceeds the {limit}-byte cap", reason="too_large"
        )
    return data


def fetch_index(url: str, *, timeout: float = 10.0) -> RegistryIndex:
    """Fetch a static index over https. No cache, no retry, no execution.

    SEC-01: https only — a plaintext index can be rewritten in flight,
    digest included — and the body is capped at :data:`MAX_INDEX_BYTES`.
    """
    import urllib.error

    from ..security.outbound import OutboundUrlError, validated_urlopen

    if not _HTTPS_URL.match(url):
        raise RegistryFetchError(
            f"{url}: registry index must be fetched over https", reason="insecure"
        )
    try:
        from urllib.request import Request

        with validated_urlopen(
            Request(url, method="GET"), timeout=timeout
        ) as response:
            data = _read_capped(response, url)
    except OutboundUrlError as exc:
        raise RegistryFetchError(
            f"{url}: registry index destination is unsafe", reason="insecure"
        ) from exc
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


def fetch_index_digest(url: str, *, timeout: float = 10.0) -> str:
    """Fetch the out-of-band index digest published beside the index (SEC-01).

    The digest inside the index cannot authenticate itself: whoever rewrites
    the entries rewrites ``index_sha256`` with them. This one is fetched from
    a separate location (``<index-url>.sha256``) and compared against the
    recomputed entries digest by :func:`verify_index_digest`.
    """
    import urllib.error

    from ..security.outbound import OutboundUrlError, validated_urlopen

    if not _HTTPS_URL.match(url):
        raise RegistryFetchError(
            f"{url}: index digest must be fetched over https", reason="insecure"
        )
    try:
        from urllib.request import Request

        with validated_urlopen(
            Request(url, method="GET"), timeout=timeout
        ) as response:
            data = _read_capped(response, url, limit=4096)
    except OutboundUrlError as exc:
        raise RegistryFetchError(
            f"{url}: registry index digest destination is unsafe", reason="insecure"
        ) from exc
    except urllib.error.HTTPError as exc:
        raise RegistryFetchError(
            f"{url}: HTTP {exc.code} fetching index digest", reason="http"
        ) from exc
    except (TimeoutError, urllib.error.URLError, OSError) as exc:
        raise RegistryFetchError(
            f"{url}: network failure fetching index digest: {exc}", reason="network"
        ) from exc
    text = data.decode("utf-8", errors="replace").strip()
    token = text.split()[0] if text else ""
    if not _SHA256.match(token):
        raise RegistryFetchError(
            f"{url}: index digest file does not start with a sha256", reason="parse"
        )
    return token


def verify_index_digest(index: RegistryIndex, expected: str) -> PinResult:
    """Compare the recomputed entries digest with the out-of-band one (SEC-01)."""
    actual = _sha256_text(
        _canonical([e for e in index.entries if isinstance(e, Mapping)])
    )
    if actual != expected:
        return PinResult(
            ok=False,
            reasons=(
                "index digest mismatch: entries digest "
                f"{actual} != published digest {expected}",
            ),
        )
    return PinResult(ok=True, reasons=())


def render_index_digest(index: RegistryIndex) -> str:
    """The ``.sha256`` file body for one index (``<digest>  index.json``)."""
    digest = _sha256_text(
        _canonical([e for e in index.entries if isinstance(e, Mapping)])
    )
    return f"{digest}  index.json\n"


def read_index(
    source: str | Path,
    *,
    timeout: float = 10.0,
    digest_source: str | Path | None = None,
) -> RegistryIndex:
    """Read a static index from a local path or an https URL (T1-01).

    SEC-01: an http URL is refused by :func:`fetch_index`. When
    ``digest_source`` is given, the index is also checked against the
    out-of-band digest published there, and a mismatch is a refusal.
    """
    text = str(source)
    if text.startswith(("http://", "https://")):
        index = fetch_index(text, timeout=timeout)
    else:
        index = load_index(text)
    if digest_source is not None:
        digest_text = str(digest_source)
        if digest_text.startswith(("http://", "https://")):
            expected = fetch_index_digest(digest_text, timeout=timeout)
        else:
            try:
                raw = Path(digest_text).read_text(encoding="utf-8").strip()
            except OSError as exc:
                raise RegistryFetchError(
                    f"{digest_text}: cannot read index digest: {exc}",
                    reason="network",
                ) from exc
            expected = raw.split()[0] if raw else ""
            if not _SHA256.match(expected):
                raise RegistryFetchError(
                    f"{digest_text}: index digest file does not start with a sha256",
                    reason="parse",
                )
        result = verify_index_digest(index, expected)
        if not result.ok:
            raise RegistryError(f"{text}: " + "; ".join(result.reasons))
    return index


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
    """Build the index from an entries directory and write canonical JSON.

    SEC-01: the out-of-band digest (``<out_path>.sha256``) is written beside
    the index in the same call, so the two can never drift apart.
    """
    document = build_registry_index(load_entries_dir(entries_dir))
    path = Path(out_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_registry_index(document), encoding="utf-8")
    index = RegistryIndex(document=document, source=str(path))
    Path(str(path) + INDEX_DIGEST_SUFFIX).write_text(
        render_index_digest(index), encoding="utf-8"
    )
    return path


# --- PL11-T4: ecosystem integration -------------------------------------

LISTING_FORMAT = 1
REVOCATION_FORMAT = 1
CACHE_FORMAT = 1

#: Tags that float and therefore cannot pin an upstream artifact (T4-01).
_FLOATING_TAGS: frozenset[str] = frozenset(
    {"latest", "main", "master", "head", "trunk", "dev", "nightly", "stable"}
)


@dataclass(frozen=True)
class Listing:
    """A PL-9 external listing: one pinned upstream tag plus its date (T4-01)."""

    upstream_tag: str
    verified_at: str
    entries: tuple[str, ...]
    entry_tags: Mapping[str, str] = field(default_factory=dict)

    def tag_for(self, entry_id: str) -> str:
        """Pinned upstream tag for one entry (per-entry tag wins)."""
        return self.entry_tags.get(entry_id, self.upstream_tag)


def validate_listing(document: object) -> list[str]:
    """Return every defect in a listing document; empty means valid (T4-01)."""
    if not isinstance(document, Mapping):
        return ["listing must be a mapping"]
    errors: list[str] = []
    allowed = {"format", "upstream_tag", "verified_at", "entries", "entry_tags"}
    for key in document:
        if key not in allowed:
            errors.append(f"unknown listing field '{key}'")
    if document.get("format") != LISTING_FORMAT:
        errors.append(f"listing format must be {LISTING_FORMAT}")
    tag = document.get("upstream_tag")
    if not isinstance(tag, str) or not tag.strip():
        errors.append("upstream_tag must be a non-empty pinned tag")
    elif tag.strip().lower() in _FLOATING_TAGS:
        errors.append(
            f"upstream_tag '{tag}' floats; pin an exact tag or commit sha"
        )
    if _parse_verified_at(document.get("verified_at")) is None:
        errors.append(
            "verified_at must be an ISO 8601 date or timezone-aware timestamp"
        )
    entries = document.get("entries")
    if not isinstance(entries, list) or not entries:
        errors.append("entries must be a non-empty list of plugin ids")
    else:
        seen: set[str] = set()
        for i, ident in enumerate(entries):
            if not isinstance(ident, str) or not MANIFEST_ID.match(ident):
                errors.append(f"entries[{i}] must be a plugin id")
            elif ident in seen:
                errors.append(f"duplicate listing id '{ident}'")
            else:
                seen.add(ident)
    entry_tags = document.get("entry_tags")
    if entry_tags is not None:
        if not isinstance(entry_tags, Mapping):
            errors.append("entry_tags must be a mapping of entry id to pinned tag")
        else:
            known = (
                {e for e in entries if isinstance(e, str)}
                if isinstance(entries, list)
                else set()
            )
            for ident, tag in entry_tags.items():
                if ident not in known:
                    errors.append(f"entry_tags id '{ident}' is not in entries")
                elif not isinstance(tag, str) or not tag.strip():
                    errors.append(f"entry_tags['{ident}'] must be a non-empty pinned tag")
                elif tag.strip().lower() in _FLOATING_TAGS:
                    errors.append(
                        f"entry_tags['{ident}'] '{tag}' floats; pin an exact tag or commit sha"
                    )
    return errors


def load_listing(path: str | Path) -> Listing:
    """Read and validate a listing document. Raises on any defect."""
    listing_path = Path(path)
    try:
        data = listing_path.read_bytes()
    except OSError as exc:
        raise ManifestLoadError(f"{path}: cannot read listing: {exc}") from exc
    try:
        document = json.loads(data)
    except ValueError as exc:
        raise ManifestLoadError(f"{path}: cannot parse listing JSON: {exc}") from exc
    errors = validate_listing(document)
    if errors:
        raise ManifestValidationError(errors, path=str(listing_path))
    assert isinstance(document, Mapping)
    return Listing(
        upstream_tag=str(document["upstream_tag"]),
        verified_at=str(document["verified_at"]),
        entries=tuple(str(e) for e in document["entries"]),
        entry_tags=dict(document.get("entry_tags") or {}),
    )


def render_listing_row(listing: Listing, entry: Mapping[str, Any]) -> str:
    """One listing row: the pinned upstream tag and verified date render (T4-01)."""
    return (
        f"{entry.get('id')} {entry.get('version')} "
        f"upstream={listing.tag_for(str(entry.get('id')))} verified={listing.verified_at}"
    )


def apply_listing(index: RegistryIndex, listing: Listing) -> list[dict[str, Any]]:
    """Attach the pinned tag and verified date to each listed entry (T4-01).

    An id the index does not carry is an explicit refusal, never a
    silently dropped row.
    """
    rows: list[dict[str, Any]] = []
    for ident in listing.entries:
        row = dict(index.get(ident))
        row["upstream_tag"] = listing.tag_for(ident)
        row["listing_verified_at"] = listing.verified_at
        rows.append(row)
    return rows


def curate_catalog(
    raw_catalog: object, *, allowlist: Sequence[str]
) -> list[dict[str, Any]]:
    """PL-10 curated pack: publish only allowlisted entries (T4-02).

    The raw catalog is untrusted input. Only ids named in ``allowlist``
    are emitted, and each emitted row is projected to exactly
    :data:`ENTRY_FIELDS` — every raw-only field (notes, credentials,
    internal URLs) is dropped, so the raw catalog is never published.
    An allowlisted id missing from the catalog is a refusal.
    """
    if not isinstance(raw_catalog, Mapping):
        raise RegistryError("raw catalog must be a mapping")
    catalog = raw_catalog.get("catalog")
    if not isinstance(catalog, list):
        raise RegistryError("raw catalog must contain a 'catalog' list")
    allowed = set(allowlist)
    curated: list[dict[str, Any]] = []
    seen: set[str] = set()
    for position, candidate in enumerate(catalog):
        if not isinstance(candidate, Mapping):
            raise RegistryError(f"catalog[{position}] is not a mapping")
        ident = candidate.get("id")
        if not isinstance(ident, str):
            raise RegistryError(f"catalog[{position}] has no id")
        if ident not in allowed:
            continue
        if ident in seen:
            raise RegistryError(f"duplicate curated id '{ident}'")
        seen.add(ident)
        row = {key: candidate[key] for key in ENTRY_FIELDS if key in candidate}
        defects = validate_registry_entry(row)
        if defects:
            raise RegistryError(
                f"curated entry '{ident}' is invalid: " + "; ".join(defects)
            )
        curated.append(row)
    missing = allowed - seen
    if missing:
        raise RegistryError(
            f"allowlisted ids missing from catalog: {', '.join(sorted(missing))}"
        )
    return sorted(curated, key=lambda e: str(e["id"]))


def validate_pack_entry(document: object) -> list[str]:
    """PL-2/PL-4 pack entries under the shared registry conventions (T4-03).

    A pack entry is a registry entry whose ``kind`` is one of
    :data:`PACK_KINDS`; every other rule (id pattern, semver, sha256,
    verified date, null signature, no secret-like install arguments) is
    the same validator, which is the proof that the conventions are
    shared rather than duplicated.
    """
    errors = validate_registry_entry(document)
    if isinstance(document, Mapping):
        kind = document.get("kind")
        if kind not in PACK_KINDS:
            errors.append(
                f"kind must be one of {', '.join(sorted(PACK_KINDS))}"
            )
    return errors


# --- PL11-T5: production hardening --------------------------------------

#: Default cache lifetime in seconds (one day) until the owner sets one.
DEFAULT_CACHE_MAX_AGE_SECONDS = 86_400


@dataclass(frozen=True)
class CachedIndex:
    """A validated index plus whether it came from the offline cache (T5-01)."""

    index: RegistryIndex
    from_cache: bool
    fetched_at: datetime
    stale: bool


def write_cache(
    index: RegistryIndex, cache_path: str | Path, *, now: datetime | None = None
) -> Path:
    """Persist a verified index with its fetch time (T5-01)."""
    moment = now if now is not None else datetime.now(UTC)
    path = Path(cache_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    document = {
        "format": CACHE_FORMAT,
        "fetched_at": moment.astimezone(UTC).isoformat(),
        "index": index.document,
    }
    path.write_text(
        json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return path


def read_cache(
    cache_path: str | Path,
) -> tuple[RegistryIndex, datetime] | None:
    """Read a cache file; ``None`` for missing, malformed or invalid caches."""
    path = Path(cache_path)
    try:
        data = path.read_bytes()
    except OSError:
        return None
    try:
        document = json.loads(data)
    except ValueError:
        return None
    if not isinstance(document, Mapping) or document.get("format") != CACHE_FORMAT:
        return None
    fetched = document.get("fetched_at")
    if not isinstance(fetched, str):
        return None
    try:
        moment = datetime.fromisoformat(fetched.replace("Z", "+00:00"))
    except ValueError:
        return None
    if moment.tzinfo is None:
        return None
    try:
        index = _index_from_document(document.get("index"), source=str(path))
    except RegistryError:
        return None
    return index, moment.astimezone(UTC)


def read_index_cached(
    source: str | Path,
    *,
    cache_path: str | Path,
    max_age_seconds: int = DEFAULT_CACHE_MAX_AGE_SECONDS,
    now: datetime | None = None,
    timeout: float = 10.0,
) -> CachedIndex:
    """Fetch, else fall back to a *fresh* cache; a stale cache is refused (T5-01).

    A stale cache never silently replaces a verified index: when the
    fetch fails and the cache is older than ``max_age_seconds``, this
    raises :class:`RegistryFetchError` with ``reason="stale_cache"``
    instead of returning it.
    """
    moment = now if now is not None else datetime.now(UTC)
    try:
        index = read_index(source, timeout=timeout)
    except RegistryFetchError as exc:
        cached = read_cache(cache_path)
        if cached is None:
            raise
        cached_index, fetched_at = cached
        age = (moment - fetched_at).total_seconds()
        if age > max_age_seconds:
            raise RegistryFetchError(
                f"{source}: fetch failed ({exc.reason}) and the cached index "
                f"is stale ({int(age)}s > {max_age_seconds}s); refusing to "
                "serve it",
                reason="stale_cache",
            ) from exc
        return CachedIndex(
            index=cached_index, from_cache=True, fetched_at=fetched_at, stale=False
        )
    write_cache(index, cache_path, now=moment)
    return CachedIndex(
        index=index, from_cache=False, fetched_at=moment, stale=False
    )


def refresh_due(
    cache_path: str | Path,
    *,
    min_interval_seconds: int,
    now: datetime | None = None,
) -> bool:
    """Bounded refresh: True only when the cache is older than the interval (T5-01)."""
    cached = read_cache(cache_path)
    if cached is None:
        return True
    _, fetched_at = cached
    moment = now if now is not None else datetime.now(UTC)
    return (moment - fetched_at).total_seconds() >= min_interval_seconds


@dataclass(frozen=True)
class Revocation:
    """One explicit removal record (T5-03)."""

    id: str
    reason: str
    revoked_at: str


def validate_revocation(document: object) -> list[str]:
    """Return every defect in a revocation document; empty means valid (T5-03)."""
    if not isinstance(document, Mapping):
        return ["revocation document must be a mapping"]
    errors: list[str] = []
    for key in document:
        if key not in {"format", "revocations"}:
            errors.append(f"unknown revocation field '{key}'")
    if document.get("format") != REVOCATION_FORMAT:
        errors.append(f"revocation format must be {REVOCATION_FORMAT}")
    rows = document.get("revocations")
    if not isinstance(rows, list):
        errors.append("revocations must be a list")
        return errors
    seen: set[str] = set()
    for i, row in enumerate(rows):
        if not isinstance(row, Mapping):
            errors.append(f"revocations[{i}] is not a mapping")
            continue
        for key in row:
            if key not in {"id", "reason", "revoked_at"}:
                errors.append(f"revocations[{i}]: unknown field '{key}'")
        ident = row.get("id")
        if not isinstance(ident, str) or not MANIFEST_ID.match(ident):
            errors.append(f"revocations[{i}]: id must be a plugin id")
        elif ident in seen:
            errors.append(f"revocations[{i}]: duplicate id '{ident}'")
        else:
            seen.add(ident)
        reason = row.get("reason")
        if not isinstance(reason, str) or not reason.strip():
            errors.append(f"revocations[{i}]: reason must be a non-empty string")
        if _parse_verified_at(row.get("revoked_at")) is None:
            errors.append(
                f"revocations[{i}]: revoked_at must be an ISO 8601 date"
            )
    return errors


def load_revocations(path: str | Path) -> tuple[Revocation, ...]:
    """Read and validate a revocation document. Raises on any defect."""
    revocation_path = Path(path)
    try:
        data = revocation_path.read_bytes()
    except OSError as exc:
        raise ManifestLoadError(f"{path}: cannot read revocations: {exc}") from exc
    try:
        document = json.loads(data)
    except ValueError as exc:
        raise ManifestLoadError(
            f"{path}: cannot parse revocations JSON: {exc}"
        ) from exc
    errors = validate_revocation(document)
    if errors:
        raise ManifestValidationError(errors, path=str(revocation_path))
    assert isinstance(document, Mapping)
    return tuple(
        Revocation(
            id=str(row["id"]),
            reason=str(row["reason"]),
            revoked_at=str(row["revoked_at"]),
        )
        for row in document["revocations"]
    )


def apply_revocations(
    index: RegistryIndex, revocations: Sequence[Revocation]
) -> tuple[RegistryIndex, tuple[str, ...]]:
    """Remove revoked ids and return the removed ids (T5-03).

    A revocation naming an id the index does not carry is a refusal,
    never a silent no-op, so a typo cannot leave a plugin published.
    """
    revoked = {r.id for r in revocations}
    present = {str(e.get("id")) for e in index.entries}
    unknown = revoked - present
    if unknown:
        raise RegistryError(
            f"revocation names unknown ids: {', '.join(sorted(unknown))}"
        )
    kept = [dict(e) for e in index.entries if e.get("id") not in revoked]
    document = build_registry_index(kept)
    return RegistryIndex(document=document, source=index.source), tuple(sorted(revoked))


