"""PL-13 T3-01..03 + T5-03 — pack layout, registry entry, badge, supply chain.

Distribution surface for a provider adapter pack. Everything here is
derived, never hand-written (the FS-009 badge rule, applied to packs):

* **T3-01 pack layout** — :func:`render_pack_layout` emits the canonical
  file set for a pack (manifest, entrypoint module stub contract, README
  pointer). The layout is a pure function of a validated
  ``AdapterManifest``; rendering writes nothing to disk.
* **T3-02 registry entry** — :func:`render_registry_entry` pins the
  manifest sha256 into a registry-shaped mapping. Pinning is what makes
  a later edit unable to inherit an earlier verdict.
* **T3-03 badge** — :func:`derive_pack_badge` earns ``verified`` only
  from a passing :class:`ConformanceReport` whose manifest digest
  matches the registry pin. A failed/absent report derives
  ``untested``/``failed``; there is no parameter to hand-write a badge.
* **T5-03 supply chain** — :func:`checksum_manifest` (sha256 over the
  canonical manifest JSON) and :func:`verify_pin` (tag + checksum must
  match the pinned pair) give the artifact-checksum half. The
  dependency-audit half is exercised in tests against the pack's own
  declared dependency list (empty by default: packs import only the
  host's engine contract).

Nothing here imports adapter code or touches the network. Callers:
``tests/test_pl13_adapter_pack.py``.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from .adapter_manifest import AdapterManifest
from .conformance_runner import ConformanceReport

#: Engine-contract tag a pack is released against (mirrors ENGINE_API).
RELEASE_TAG = "sabi-provider-v1"


class PackBadge(StrEnum):
    VERIFIED = "verified"
    FAILED = "failed"
    UNTESTED = "untested"


@dataclass(frozen=True, slots=True)
class RegistryEntry:
    """Pinned registry rendering of one pack manifest."""

    name: str
    version: str
    engine_api: str
    manifest_sha256: str
    entrypoint: str
    supported_models: tuple[str, ...]

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "version": self.version,
            "engine_api": self.engine_api,
            "manifest_sha256": self.manifest_sha256,
            "entrypoint": self.entrypoint,
            "supported_models": list(self.supported_models),
        }


def _canonical_json(manifest: AdapterManifest) -> str:
    return json.dumps(manifest.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))


def checksum_manifest(manifest: AdapterManifest) -> str:
    """T5-03: sha256 over the canonical manifest JSON."""
    return hashlib.sha256(_canonical_json(manifest).encode("utf-8")).hexdigest()


def render_pack_layout(manifest: AdapterManifest) -> tuple[str, ...]:
    """T3-01: the canonical pack file set for this manifest."""
    module = manifest.entrypoint.partition(":")[0]
    pkg = module.split(".")[0]
    return (
        "adapter-manifest.yaml",
        f"{pkg}/__init__.py",
        f"{pkg}/{module.rsplit('.', 1)[-1]}.py",
        "README.md",
        "LICENSE",
    )


def render_registry_entry(manifest: AdapterManifest) -> RegistryEntry:
    """T3-02: pinned registry entry (digest computed, never supplied)."""
    return RegistryEntry(
        name=manifest.name,
        version=manifest.version,
        engine_api=manifest.engine_api,
        manifest_sha256=checksum_manifest(manifest),
        entrypoint=manifest.entrypoint,
        supported_models=manifest.supported_models,
    )


def verify_pin(manifest: AdapterManifest, *, expected_tag: str, expected_sha256: str) -> bool:
    """T5-03: tag and checksum must both match the pinned pair."""
    return (
        expected_tag == RELEASE_TAG
        and manifest.engine_api == expected_tag
        and checksum_manifest(manifest) == expected_sha256
    )


def derive_pack_badge(
    report: ConformanceReport | None,
    *,
    entry: RegistryEntry,
    manifest: AdapterManifest,
) -> PackBadge:
    """T3-03: badge derived from a conformance run, never hand-written."""
    if report is None or report.adapter_name != entry.name:
        return PackBadge.UNTESTED
    if checksum_manifest(manifest) != entry.manifest_sha256:
        return PackBadge.UNTESTED  # manifest edited after the run: no inheritance
    return PackBadge.VERIFIED if report.passed else PackBadge.FAILED


def audit_pack_dependencies(
    declared: tuple[str, ...] | list[str],
    *,
    allowed: frozenset[str] = frozenset(),
) -> tuple[str, ...]:
    """T5-03 dependency audit: return declared deps outside ``allowed``.

    A pack imports only the host's engine contract, so the default
    allowlist is empty and any declared third-party dependency is a
    finding. Pure function: no network, no resolution, no install.
    """
    return tuple(sorted({dep for dep in declared if dep not in allowed}))


__all__ = [
    "RELEASE_TAG",
    "PackBadge",
    "RegistryEntry",
    "audit_pack_dependencies",
    "checksum_manifest",
    "derive_pack_badge",
    "render_pack_layout",
    "render_registry_entry",
    "verify_pin",
]
