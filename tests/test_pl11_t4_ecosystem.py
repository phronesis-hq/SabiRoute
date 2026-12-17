"""PL-11 Tier 4: ecosystem integration.

Proof gates (PL-11 §8):
- PL11-T4-01: pinned upstream tag and verified date render.
- PL11-T4-02: raw catalog is never published.
- PL11-T4-03: shared schema conventions are proven.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from sabiroute.harness.plugin_registry import (
    ENTRY_FIELDS,
    Listing,
    RegistryError,
    RegistryIndex,
    apply_listing,
    build_registry_index,
    curate_catalog,
    load_listing,
    render_listing_row,
    validate_listing,
    validate_pack_entry,
    validate_registry_entry,
)
from sabiroute.registry_cli import EXIT_OK, run_registry_command

CHECKSUM = "a" * 64
REPO = Path(__file__).resolve().parents[1]


def _entry(**overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "name": "sabiroute-mcp",
        "id": "sabiroute-mcp",
        "kind": "plugin",
        "version": "1.0.0",
        "artifact_uri": "https://example.invalid/sabiroute-mcp-1.0.0.txt",
        "checksum_sha256": CHECKSUM,
        "license": "MIT",
        "install_command": "sabiroute plugins install sabiroute-mcp",
        "verified_at": "2026-12-13",
        "category": "agent-client",
        "signature": None,
    }
    base.update(overrides)
    return base


def _index(*entries: dict[str, object]) -> RegistryIndex:
    return RegistryIndex(document=build_registry_index(entries), source="test")


# --- T4-01: PL-9 listing ------------------------------------------------


def test_listing_renders_pinned_tag_and_verified_date() -> None:
    listing = Listing(
        upstream_tag="v1.2.3",
        verified_at="2026-12-13",
        entries=("sabiroute-mcp",),
    )
    rows = apply_listing(_index(_entry()), listing)
    assert rows[0]["upstream_tag"] == "v1.2.3"
    assert rows[0]["listing_verified_at"] == "2026-12-13"
    line = render_listing_row(listing, rows[0])
    assert "upstream=v1.2.3" in line
    assert "verified=2026-12-13" in line


def test_floating_upstream_tag_is_refused() -> None:
    document = {
        "format": 1,
        "upstream_tag": "latest",
        "verified_at": "2026-12-13",
        "entries": ["sabiroute-mcp"],
    }
    defects = validate_listing(document)
    assert any("floats" in defect for defect in defects)


def test_listing_unknown_id_is_refused() -> None:
    listing = Listing(
        upstream_tag="v1.0.0", verified_at="2026-12-13", entries=("nope",)
    )
    with pytest.raises(RegistryError):
        apply_listing(_index(_entry()), listing)


def test_committed_listing_loads_and_cli_renders(capsys) -> None:
    listing = load_listing(REPO / "registry" / "listing.json")
    assert listing.upstream_tag == "v1.0.0"
    assert listing.verified_at == "2026-12-13"
    code = run_registry_command(
        ["list", "--listing", str(REPO / "registry" / "listing.json")]
    )
    assert code == EXIT_OK
    out = capsys.readouterr().out
    # R2-P04: the placeholder entry is a fixture now, so the committed
    # listing carries only real entries. chef-p pins its own tag.
    assert "upstream=v3.1.0" in out
    assert "verified=2026-12-13" in out
    assert "sabiroute-mcp" not in out, (
        "a fixture must never render as a published listing row"
    )


# --- T4-02: PL-10 curated pack ------------------------------------------


def test_curated_pack_publishes_only_allowlisted_entries() -> None:
    raw = {
        "catalog": [
            _entry(id="sabiroute-mcp", name="sabiroute-mcp"),
            _entry(id="other-plugin", name="other-plugin"),
        ]
    }
    curated = curate_catalog(raw, allowlist=["sabiroute-mcp"])
    assert [row["id"] for row in curated] == ["sabiroute-mcp"]


def test_raw_catalog_fields_are_never_published() -> None:
    raw = {
        "catalog": [
            {
                **_entry(),
                "internal_notes": "do not publish",
                "api_key": "sk-" + "x" * 20,
                "internal_url": "https://internal.invalid",
            }
        ]
    }
    curated = curate_catalog(raw, allowlist=["sabiroute-mcp"])
    assert set(curated[0]) <= set(ENTRY_FIELDS)
    assert "internal_notes" not in curated[0]
    assert "api_key" not in curated[0]
    assert "internal_url" not in curated[0]


def test_curated_pack_missing_allowlisted_id_is_refused() -> None:
    with pytest.raises(RegistryError):
        curate_catalog({"catalog": []}, allowlist=["sabiroute-mcp"])


# --- T4-03: PL-2/PL-4 packs ---------------------------------------------


@pytest.mark.parametrize("kind", ["route-pack", "capability-pack"])
def test_pack_entries_share_the_registry_conventions(kind: str) -> None:
    entry = _entry(kind=kind)
    assert validate_registry_entry(entry) == []
    assert validate_pack_entry(entry) == []


def test_pack_entry_violation_is_caught_by_the_shared_validator() -> None:
    entry = _entry(kind="route-pack", version="1.0")
    assert any(
        "semantic version" in defect for defect in validate_pack_entry(entry)
    )


def test_non_pack_kind_is_refused_by_pack_validator() -> None:
    assert any(
        "kind must be one of" in defect
        for defect in validate_pack_entry(_entry())
    )
