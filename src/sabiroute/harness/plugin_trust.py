"""SC-T7-05: plugin trust and revocation (gates SC-T7-06 ACP listings).

SC-T7-06 discovery (``acp.py``) lists harnesses with
``trust: ungated`` — discovery sequences first, trust gating
second. This module is the gating half. A plugin earns a trust
verdict from three evidence-bearing checks, and loses it by
revocation:

- **Publisher identity** — the publisher id must be present and
  match the expected publisher pattern/record. An unknown or
  mismatched publisher refuses by name; there is no anonymous
  trust.
- **Artifact integrity** — the artifact digest must match a
  known-good digest recorded for that plugin+version (the
  SC-T7-04 publish plan digest is the natural source). A digest
  with no recorded expectation refuses ``integrity_unknown`` —
  unrecorded artifacts are never trusted on sight.
- **Compatibility** — the plugin's declared compatibility range
  must admit the host version. Incompatible refuses before any
  integrity credit counts.

Revocation is a first-class, sticky state: once revoked, a
plugin (or a specific version, or a publisher) refuses every
trust check until the revocation record is lifted by name.
Revocation wins over identity and integrity — a revoked
publisher's correctly-signed artifact is still refused.

All decisions are pure over plain rows. The CLI
(``seat trust grant|revoke|check|list``) persists trust records
and revocations under the state payload keys ``plugin_trust`` /
``plugin_revocations`` (no new DB tables) and ledgers every
decision as a ``trust.*`` event.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any


class TrustRefused(Exception):
    """Typed refusal for trust-record decisions."""

    def __init__(self, code: str, reason: str, **extra: Any) -> None:
        super().__init__(reason)
        self.code = code
        self.reason = reason
        self.extra = extra

    def as_dict(self) -> dict[str, Any]:
        return {"code": self.code, "reason": self.reason, **self.extra}

def _canonical(payload: dict[str, Any]) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")

@dataclass(frozen=True)
class TrustRecord:
    """The known-good trust evidence for one plugin version."""

    plugin_id: str
    version: str
    publisher_id: str
    artifact_sha256: str
    compat_min: str = ""
    compat_max: str = ""
    granted_at: str = ""
    checksum: str = ""

    def payload(self) -> dict[str, Any]:
        return {
            "plugin_id": self.plugin_id,
            "version": self.version,
            "publisher_id": self.publisher_id,
            "artifact_sha256": self.artifact_sha256,
            "compat_min": self.compat_min,
            "compat_max": self.compat_max,
            "granted_at": self.granted_at,
        }

    def computed_checksum(self) -> str:
        return hashlib.sha256(_canonical(self.payload())).hexdigest()

    def as_dict(self) -> dict[str, Any]:
        return {**self.payload(), "checksum": self.checksum}

def plan_trust_record(
    *,
    plugin_id: str,
    version: str,
    publisher_id: str,
    artifact_sha256: str,
    compat_min: str = "",
    compat_max: str = "",
    granted_at: str = "",
) -> TrustRecord:
    """Stamp one trust record, or refuse with a typed code.

    Refusals: ``usage`` (missing identity/version/publisher),
    ``integrity_unknown`` (no artifact digest recorded —
    unrecorded artifacts are never trusted on sight).
    """
    if not plugin_id or not version:
        raise TrustRefused(
            "usage", "a trust record requires a plugin id and version")
    if not publisher_id:
        raise TrustRefused(
            "usage", "a trust record requires a publisher identity")
    if not artifact_sha256:
        raise TrustRefused(
            "integrity_unknown",
            "no artifact digest recorded; unrecorded artifacts are "
            "never trusted on sight")
    record = TrustRecord(
        plugin_id=plugin_id, version=version, publisher_id=publisher_id,
        artifact_sha256=artifact_sha256, compat_min=compat_min,
        compat_max=compat_max, granted_at=granted_at)
    return TrustRecord(**{**record.payload(),
                          "checksum": record.computed_checksum()})

@dataclass(frozen=True)
class Revocation:
    """A sticky refusal record: plugin, version, or publisher."""

    scope: str  # "plugin" | "version" | "publisher"
    target: str
    version: str = ""
    reason: str = ""
    revoked_at: str = ""
    checksum: str = ""

    def payload(self) -> dict[str, Any]:
        return {
            "scope": self.scope, "target": self.target,
            "version": self.version, "reason": self.reason,
            "revoked_at": self.revoked_at,
        }

    def computed_checksum(self) -> str:
        return hashlib.sha256(_canonical(self.payload())).hexdigest()

    def as_dict(self) -> dict[str, Any]:
        return {**self.payload(), "checksum": self.checksum}

REVOCATION_SCOPES = ("plugin", "version", "publisher")

def plan_revocation(
    *,
    scope: str,
    target: str,
    version: str = "",
    reason: str = "",
    revoked_at: str = "",
) -> Revocation:
    """Stamp one revocation, or refuse with a typed code."""
    if scope not in REVOCATION_SCOPES:
        raise TrustRefused(
            "unknown_scope",
            f"revocation scope {scope!r} is outside {REVOCATION_SCOPES}")
    if not target:
        raise TrustRefused(
            "usage", "a revocation requires a target")
    if scope == "version" and not version:
        raise TrustRefused(
            "usage", "a version-scoped revocation requires a version")
    record = Revocation(
        scope=scope, target=target, version=version, reason=reason,
        revoked_at=revoked_at)
    return Revocation(**{**record.payload(),
                         "checksum": record.computed_checksum()})

def _version_tuple(version: str) -> tuple[int, ...]:
    parts: list[int] = []
    for chunk in str(version).split("."):
        digits = "".join(c for c in chunk if c.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts) or (0,)

def _compatible(record: TrustRecord, host_version: str) -> bool:
    host = _version_tuple(host_version)
    if record.compat_min and host < _version_tuple(record.compat_min):
        return False
    if record.compat_max and host > _version_tuple(record.compat_max):
        return False
    return True

@dataclass(frozen=True)
class TrustVerdict:
    """One gate outcome for one candidate plugin."""

    ok: bool
    code: str
    reason: str
    plugin_id: str = ""
    version: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {"ok": self.ok, "code": self.code, "reason": self.reason,
                "plugin_id": self.plugin_id, "version": self.version}

def judge_trust(
    *,
    plugin_id: str,
    version: str,
    publisher_id: str,
    artifact_sha256: str,
    host_version: str,
    records: list[TrustRecord],
    revocations: list[Revocation],
) -> TrustVerdict:
    """Gate one candidate plugin; revocation always wins.

    Order: revocation (plugin/version/publisher match) refuses
    first — a revoked publisher's perfectly-signed artifact is
    still refused. Then publisher identity must match a recorded
    record for this plugin+version; the artifact digest must
    equal that record's digest; compatibility must admit the
    host. No record at all refuses ``no_trust_record`` — unknown
    plugins stay ``ungated``, never trusted.
    """
    for rev in revocations or []:
        if rev.scope == "plugin" and rev.target == plugin_id:
            return TrustVerdict(
                False, "revoked",
                f"plugin {plugin_id!r} is revoked"
                + (f": {rev.reason}" if rev.reason else ""), plugin_id, version)
        if (rev.scope == "version" and rev.target == plugin_id
                and rev.version == version):
            return TrustVerdict(
                False, "revoked",
                f"{plugin_id!r}@{version} is revoked"
                + (f": {rev.reason}" if rev.reason else ""), plugin_id, version)
        if rev.scope == "publisher" and rev.target == publisher_id:
            return TrustVerdict(
                False, "revoked",
                f"publisher {publisher_id!r} is revoked"
                + (f": {rev.reason}" if rev.reason else ""), plugin_id, version)
    record = next(
        (r for r in records or []
         if r.plugin_id == plugin_id and r.version == version), None)
    if record is None:
        return TrustVerdict(
            False, "no_trust_record",
            f"no trust record for {plugin_id!r}@{version}; unknown "
            "plugins stay ungated, never trusted", plugin_id, version)
    if record.publisher_id != publisher_id:
        return TrustVerdict(
            False, "publisher_mismatch",
            f"recorded publisher {record.publisher_id!r} != candidate "
            f"publisher {publisher_id!r}", plugin_id, version)
    if record.artifact_sha256 != artifact_sha256:
        return TrustVerdict(
            False, "integrity_mismatch",
            f"artifact digest does not match the recorded digest for "
            f"{plugin_id!r}@{version}", plugin_id, version)
    if not _compatible(record, host_version):
        return TrustVerdict(
            False, "incompatible",
            f"{plugin_id!r}@{version} declares compatibility "
            f"[{record.compat_min or 'any'}, {record.compat_max or 'any'}]; "
            f"host {host_version!r} is outside it", plugin_id, version)
    return TrustVerdict(
        True, "ok",
        f"publisher, integrity and compatibility verified for "
        f"{plugin_id!r}@{version}", plugin_id, version)

@dataclass(frozen=True)
class TrustStore:
    """Records + revocations as one plain container (state payload)."""

    records: tuple[TrustRecord, ...] = ()
    revocations: tuple[Revocation, ...] = ()
    extra: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "records": [r.as_dict() for r in self.records],
            "revocations": [r.as_dict() for r in self.revocations],
            **self.extra,
        }

__all__ = [
    "REVOCATION_SCOPES",
    "Revocation",
    "TrustRefused",
    "TrustRecord",
    "TrustStore",
    "TrustVerdict",
    "judge_trust",
    "plan_revocation",
    "plan_trust_record",
]
