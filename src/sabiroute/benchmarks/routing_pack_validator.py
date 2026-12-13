"""PL-14 Tier 4 (T4-02): community pack validator.

Proof gate: "Unknown pack fields fail". A community-contributed pack is
validated against the closed T0 schema *before* any run gate: unknown
fields at every level (pack, scenario, health, cost) are refused with
the stable ``CODE_SCHEMA`` code -- never silently dropped. The validator
additionally checks deployment references against a caller-supplied
registry when one is given, so a pack naming deployments SabiRoute does
not know is refused here rather than failing obscurely at replay.

Validation only: this module performs no routing and no provider
execution, and it never repairs a document -- refusal is the only
outcome besides admission.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from .routing_packs import CODE_SCHEMA, PackError, PackManifest, load_pack_document

if TYPE_CHECKING:
    from ..providers.registry import ProviderRegistry

__all__ = [
    "validate_community_pack",
    "validate_pack_deployments",
]


def validate_pack_deployments(
    manifest: PackManifest,
    registry: ProviderRegistry,
) -> None:
    """Refuse a pack naming deployments the registry does not know.

    Every deployment id a scenario references -- candidates, eligible,
    attempted, expected selection, and health preconditions -- must exist
    in the supplied registry. Capability expectations are checked against
    the closed vocabulary by the schema itself (T0).
    """
    known = {deployment.name for deployment in registry.list_deployments()}
    for scenario in manifest.scenarios:
        referenced: set[str] = set()
        referenced.update(scenario.candidate_deployments)
        referenced.update(scenario.eligible_deployments)
        referenced.update(scenario.attempted_deployments)
        for expectation in scenario.health:
            referenced.add(expectation.deployment)
        if scenario.expected_deployment:
            referenced.add(scenario.expected_deployment)
        unknown = sorted(referenced - known)
        if unknown:
            raise PackError(
                CODE_SCHEMA,
                f"Scenario {scenario.id!r} references unknown deployment(s) "
                f"{unknown}; pack refused.",
            )


def validate_community_pack(
    document: Any,
    registry: ProviderRegistry | None = None,
) -> PackManifest:
    """Validate an untrusted pack document; refuse unknown fields first.

    Load-time shape validation (``load_pack_document``) already refuses
    unknown fields at every level via the closed ``extra="forbid"``
    schema; this wrapper is the community-facing entry point that pins
    that behaviour and, when a registry is supplied, additionally refuses
    unknown deployment references. Returns the admitted manifest --
    callers still run the T2 integrity gate before any replay.
    """
    manifest = load_pack_document(document)
    if registry is not None:
        validate_pack_deployments(manifest, registry)
    return manifest
