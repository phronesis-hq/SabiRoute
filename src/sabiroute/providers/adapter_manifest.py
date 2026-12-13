"""PL-13 T0-01 — provider adapter pack manifest schema (frozen for T0).

This module validates adapter *metadata only*. It performs no discovery,
no import of entrypoints, and no network call (spec section 2: "No adapter
network call occurs during capability metadata validation"). Loading is a
later tier (PL13-T1-01) and must remain explicit and fail-closed.

The schema mirrors the worked example in
``docs/planning/plugins/PL-13_PROVIDER_ADAPTER_PACKS_BUILD_SPEC.md`` section 4,
tightened in the ways that example leaves implicit:

* ``extra="forbid"`` everywhere — an unknown field fails validation, so a
  manifest can never smuggle a routing/health/budget override past the
  contract by adding a key the validator does not know about.
* ``engine_api`` must match ``ENGINE_API`` exactly. A pack built against a
  different engine contract version is rejected here, never negotiated.
* ``entrypoint`` is validated as a ``module:Class`` declaration string only;
  it is never imported by this module.
* ``capability_claims`` uses the existing ``Capability`` vocabulary, so a
  claim cannot name a capability SabiRoute routing does not know.
* ``verified_at`` is a real calendar date, not free text.

Unknown or malformed manifests raise ``AdapterManifestError`` — classified
as a *configuration error* (CLAUDE.md section 7), never a provider failure.
Callers (later tiers): the PL-13 conformance runner and tests
``tests/test_pl13_adapter_manifest.py`` / ``tests/test_pl13_conformance_matrix.py``.
"""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from ..capabilities import Capability

#: The only engine API version this schema accepts. Frozen by PL13-T0-01;
#: a bump is a new conformance decision, not a manifest edit.
ENGINE_API = "sabi-provider-v1"

_NAME_MAX = 128
_ENTRYPOINT_MAX = 256


class AdapterManifestError(ValueError):
    """A manifest is structurally unfit. Configuration-error class."""


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class EvidenceEntry(_StrictModel):
    """One evidence pointer backing a capability claim."""

    url: str = Field(min_length=1, max_length=2048)

    @field_validator("url")
    @classmethod
    def _url_is_http(cls, value: str) -> str:
        if not value.startswith(("https://", "http://")):
            raise AdapterManifestError(f"evidence url must be http(s): {value!r}")
        return value


class AdapterManifest(_StrictModel):
    """A provider adapter pack manifest. Metadata only; executes nothing."""

    name: str = Field(min_length=1, max_length=_NAME_MAX)
    version: str = Field(min_length=1, max_length=64)
    engine_api: Literal["sabi-provider-v1"]
    entrypoint: str = Field(min_length=1, max_length=_ENTRYPOINT_MAX)
    license: str = Field(min_length=1, max_length=128)
    supported_models: tuple[str, ...] = ()
    capability_claims: tuple[Capability, ...] = ()
    evidence: tuple[EvidenceEntry, ...] = ()
    verified_at: date

    @field_validator("name")
    @classmethod
    def _name_is_clean(cls, value: str) -> str:
        stripped = value.strip()
        if stripped != value or not stripped:
            raise AdapterManifestError("manifest name must be non-blank and unpadded")
        return value

    @field_validator("entrypoint")
    @classmethod
    def _entrypoint_shape(cls, value: str) -> str:
        # Declaration only: "module.path:ClassName". Never imported here.
        module, sep, attr = value.partition(":")
        if not sep or not module.strip() or not attr.strip() or ":" in attr:
            raise AdapterManifestError(
                f"entrypoint must be 'module:Class', got {value!r}"
            )
        if not all(part.isidentifier() for part in module.split(".")):
            raise AdapterManifestError(
                f"entrypoint module is not dotted identifiers: {value!r}"
            )
        if not attr.isidentifier():
            raise AdapterManifestError(
                f"entrypoint attribute is not an identifier: {value!r}"
            )
        return value

    @field_validator("supported_models", "capability_claims")
    @classmethod
    def _no_duplicates(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if len(set(value)) != len(value):
            raise AdapterManifestError("manifest lists contain duplicates")
        return value


def parse_adapter_manifest(raw: dict[str, object]) -> AdapterManifest:
    """Validate a raw manifest mapping, failing closed on any defect.

    Raises:
        AdapterManifestError: unknown field, wrong ``engine_api``, malformed
            entrypoint, unknown capability, or any other schema violation.
            Pydantic's ``ValidationError`` is translated so callers handle
            exactly one configuration-error type.
    """
    try:
        return AdapterManifest.model_validate(raw)
    except ValidationError as exc:
        raise AdapterManifestError(f"invalid adapter manifest: {exc}") from exc


__all__ = [
    "ENGINE_API",
    "AdapterManifest",
    "AdapterManifestError",
    "EvidenceEntry",
    "parse_adapter_manifest",
]
