"""PL13-T0-01: adapter manifest schema — valid passes, unknown fields fail.

The manifest is metadata only: parsing must never import the entrypoint or
touch the network. A malformed manifest is a configuration error.
"""

from __future__ import annotations

import pytest
import yaml

from sabiroute.providers.adapter_manifest import (
    ENGINE_API,
    AdapterManifestError,
    parse_adapter_manifest,
)


def _valid_raw() -> dict[str, object]:
    return {
        "name": "example-provider",
        "version": "1.0.0",
        "engine_api": ENGINE_API,
        "entrypoint": "example_adapter:ExampleAdapter",
        "license": "MIT",
        "supported_models": ["gpt-4o", "claude-sonnet-4-5"],
        "capability_claims": ["chat", "streaming"],
        "evidence": [{"url": "https://example.invalid/proof"}],
        "verified_at": "2026-12-13",
    }


def test_spec_example_manifest_parses() -> None:
    manifest = parse_adapter_manifest(_valid_raw())
    assert manifest.name == "example-provider"
    assert manifest.engine_api == "sabi-provider-v1"
    assert manifest.verified_at.isoformat() == "2026-12-13"
    assert [c.value for c in manifest.capability_claims] == ["chat", "streaming"]


def test_spec_yaml_shape_parses() -> None:
    raw = yaml.safe_load(
        """
name: "example-provider"
version: "1.0.0"
engine_api: "sabi-provider-v1"
entrypoint: "example_adapter:ExampleAdapter"
license: "MIT"
supported_models: []
capability_claims: []
evidence:
  - url: "https://example.invalid/proof"
verified_at: "2026-12-13"
"""
    )
    manifest = parse_adapter_manifest(raw)
    assert manifest.engine_api == ENGINE_API


def test_unknown_top_level_field_fails() -> None:
    raw = _valid_raw()
    raw["route_override"] = "always-prefer-me"
    with pytest.raises(AdapterManifestError):
        parse_adapter_manifest(raw)


def test_unknown_nested_field_fails() -> None:
    raw = _valid_raw()
    raw["evidence"] = [{"url": "https://example.invalid/x", "badge": "gold"}]
    with pytest.raises(AdapterManifestError):
        parse_adapter_manifest(raw)


@pytest.mark.parametrize(
    "field",
    ["name", "version", "engine_api", "entrypoint", "license", "verified_at"],
)
def test_missing_required_field_fails(field: str) -> None:
    raw = _valid_raw()
    del raw[field]
    with pytest.raises(AdapterManifestError):
        parse_adapter_manifest(raw)


def test_wrong_engine_api_fails() -> None:
    raw = _valid_raw()
    raw["engine_api"] = "sabi-provider-v2"
    with pytest.raises(AdapterManifestError):
        parse_adapter_manifest(raw)


@pytest.mark.parametrize(
    "entrypoint",
    ["example_adapter", ":ExampleAdapter", "example_adapter:", "mod:Class:extra", "mod:not ident!"],
)
def test_malformed_entrypoint_fails(entrypoint: str) -> None:
    raw = _valid_raw()
    raw["entrypoint"] = entrypoint
    with pytest.raises(AdapterManifestError):
        parse_adapter_manifest(raw)


def test_entrypoint_is_never_imported() -> None:
    # A module that does not exist still parses: validation is declaration-only.
    raw = _valid_raw()
    raw["entrypoint"] = "definitely_not_a_real_module_xyz:OperaAdapter"
    manifest = parse_adapter_manifest(raw)
    assert manifest.entrypoint.endswith(":OperaAdapter")


def test_unknown_capability_fails() -> None:
    raw = _valid_raw()
    raw["capability_claims"] = ["teleportation"]
    with pytest.raises(AdapterManifestError):
        parse_adapter_manifest(raw)


def test_duplicate_claims_fail() -> None:
    raw = _valid_raw()
    raw["capability_claims"] = ["chat", "chat"]
    with pytest.raises(AdapterManifestError):
        parse_adapter_manifest(raw)


def test_bad_date_fails() -> None:
    raw = _valid_raw()
    raw["verified_at"] = "13/12/2026"
    with pytest.raises(AdapterManifestError):
        parse_adapter_manifest(raw)
