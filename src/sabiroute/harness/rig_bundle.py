"""SC-T3-02: portable team (rig) bundle export/import with integrity.

A bundle is a single JSON document carrying one parsed team spec plus a
sha256 integrity digest over its canonical payload:

    {"format": 1, "kind": "sabicrew-team-bundle",
     "payload": {<team spec document>}, "digest": "<sha256>"}

Export renders the spec that is already on disk (``sabicrew.yaml`` parsed
through the §9 rules); import re-parses the payload through the same
``parse_team_spec`` — so a bundle can never smuggle a team the plain file
would refuse (unknown fields, secrets, bad budgets all still refused).
Tampering with any payload byte changes the canonical digest and import
refuses ``bundle_digest_mismatch`` before parsing.

Boundary discipline (T1): plugin-owned; only stdlib + the in-package
team parser. No gateway imports.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from .team import TeamSpec, parse_team_spec

BUNDLE_FORMAT = 1
BUNDLE_KIND = "sabicrew-team-bundle"

class BundleRefused(ValueError):
    """Refused bundle operation; ``code`` names the refusal."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message

    def as_dict(self) -> dict[str, str]:
        return {"code": self.code, "message": self.message}

def _canonical(payload: Mapping[str, Any]) -> bytes:
    """Canonical JSON bytes the digest covers (sorted, compact)."""
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")

def _digest(payload: Mapping[str, Any]) -> str:
    return hashlib.sha256(_canonical(payload)).hexdigest()

@dataclass(frozen=True)
class TeamBundle:
    """A parsed bundle: the validated spec plus its integrity facts."""

    spec: TeamSpec
    payload: dict[str, Any]
    digest: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "format": BUNDLE_FORMAT,
            "kind": BUNDLE_KIND,
            "payload": self.payload,
            "digest": self.digest,
        }

    def to_json(self) -> str:
        return json.dumps(self.as_dict(), indent=2, sort_keys=True) + "\n"

def export_bundle(document: Mapping[str, Any]) -> TeamBundle:
    """Validate a team document and wrap it in a digest-sealed bundle."""
    # parse first: an invalid team never gets a digest to hide behind.
    spec = parse_team_spec(dict(document))
    payload = json.loads(json.dumps(document, default=str))
    return TeamBundle(spec=spec, payload=payload, digest=_digest(payload))

def import_bundle(text: str) -> TeamBundle:
    """Parse bundle JSON, verify integrity, then re-validate the team.

    Refusals, in order: malformed JSON, wrong format/kind, missing
    payload/digest, digest mismatch (tamper), then every §9 team rule
    via :func:`parse_team_spec` (surfaced as ``bundle_invalid_team``).
    """
    try:
        raw = json.loads(text)
    except (json.JSONDecodeError, TypeError) as exc:
        raise BundleRefused("bundle_malformed", f"bundle is not valid JSON: {exc}") from exc
    if not isinstance(raw, dict):
        raise BundleRefused("bundle_malformed", "bundle must be a JSON object")
    if raw.get("format") != BUNDLE_FORMAT or raw.get("kind") != BUNDLE_KIND:
        raise BundleRefused(
            "bundle_shape",
            f"expected format={BUNDLE_FORMAT} kind={BUNDLE_KIND!r}",
        )
    payload = raw.get("payload")
    digest = raw.get("digest")
    if not isinstance(payload, dict) or not isinstance(digest, str):
        raise BundleRefused("bundle_shape", "bundle needs object payload + string digest")
    if _digest(payload) != digest:
        raise BundleRefused(
            "bundle_digest_mismatch",
            "bundle payload digest does not match; bundle was tampered with or corrupted",
        )
    try:
        spec = parse_team_spec(payload)
    except Exception as exc:  # TeamSpecError and friends, named not leaked
        raise BundleRefused("bundle_invalid_team", str(exc)) from exc
    return TeamBundle(spec=spec, payload=payload, digest=digest)

def bundle_summary(bundle: TeamBundle) -> dict[str, Any]:
    """Operator summary: counts + digest, no payload echo."""
    return {
        "kind": BUNDLE_KIND,
        "format": BUNDLE_FORMAT,
        "digest": bundle.digest,
        "project": bundle.spec.project,
        "seat_count": len(bundle.spec.seats),
        "seats": [s.name for s in bundle.spec.seats],
    }

__all__ = [
    "BUNDLE_FORMAT",
    "BUNDLE_KIND",
    "BundleRefused",
    "TeamBundle",
    "bundle_summary",
    "export_bundle",
    "import_bundle",
]
