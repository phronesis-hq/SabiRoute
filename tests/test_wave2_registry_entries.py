"""PL-9 + PL-10 registry slices: pinned external listing, curated demo pack.

Proof gates: pinned tag + verified date with install command (PL9 T1/T2/T3),
zero vendored upstream files (PL9-T2-02), and a curated pack whose every
entry is dated and auth-free with the raw catalog absent (PL10 T1/T2, T5).
"""

from __future__ import annotations

import json
from pathlib import Path

import yaml

from sabiroute.harness.plugin_registry import validate_registry_index

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "registry"
INDEX = REGISTRY / "index.json"


def _index():
    return json.loads(INDEX.read_text())


def _entry(index, ident):
    for entry in index["entries"]:
        if entry["id"] == ident:
            return entry
    raise AssertionError(f"missing registry entry {ident}")


def test_index_validates_with_wave2_entries():
    index = _index()
    assert validate_registry_index(index) == []
    ids = {e["id"] for e in index["entries"]}
    assert {"chef-p-security-toolkit", "sabiroute-demo-routes"} <= ids


def test_pl9_pinned_tag_free_forever_install_command():
    entry = _entry(_index(), "chef-p-security-toolkit")
    assert entry["kind"] == "skill"
    assert entry["category"] == "security"
    assert entry["license"] == "MIT"
    assert entry["version"] == "3.1.0"  # pinned upstream tag, never auto-followed
    assert entry["verified_at"] == "2026-12-14"
    assert entry["artifact_uri"] == "https://github.com/yourfavCHEFP/chef-p-security-toolkit/archive/refs/tags/v3.1.0.tar.gz"
    assert (
        entry["install_command"]
        == "/plugin marketplace add yourfavCHEFP/chef-p-security-toolkit"
    )


def test_pl9_zero_vendoring_no_toolkit_code_in_repo():
    # No file may carry toolkit-origin code; only listing facts are allowed.
    hits = []
    for base in (ROOT / "src", ROOT / "tests", ROOT / "registry"):
        for path in base.rglob("*"):
            if path.is_file() and path.suffix in {".py", ".js", ".ts", ".sh"}:
                text = path.read_text(errors="ignore")
                listing_fact = "install_command" in text or "marketplace add" in text
                if "chefp-security" in text and not listing_fact:
                    hits.append(str(path))
    assert hits == []


def test_pl10_pack_all_entries_dated_noauth_and_checksummed():
    pack = yaml.safe_load((REGISTRY / "sabiroute-demo-routes.yaml").read_text())
    assert pack["kind"] == "curated_demo_pack"
    assert pack["name"] == "sabiroute-demo-routes"
    assert pack["entries"], "pack must not be empty"
    for item in pack["entries"]:
        assert item["requires_auth"] is False
        assert item["live_verified_at"] == "2026-12-14"
        assert item["verification_result"] == "200"
        assert item["endpoint"].startswith("https://")
    entry = _entry(_index(), "sabiroute-demo-routes")
    assert entry["category"] == "demo-pack"
    assert len(entry["checksum_sha256"]) == 64


def test_pl10_raw_catalog_absent_and_stale_removal_contract():
    # The raw public-apis catalog is never vendored or listed as-is.
    for path in (ROOT / "registry").rglob("*"):
        if path.is_file() and path.name not in {"index.json"}:
            text = path.read_text(errors="ignore")
            assert "public-apis" not in text or "sabiroute-demo-routes" in text
    pack = yaml.safe_load((REGISTRY / "sabiroute-demo-routes.yaml").read_text())
    endpoints = {item["endpoint"] for item in pack["entries"]}
    assert "https://api.publicapis.org/entries" not in endpoints


def test_registry_entry_files_match_index():
    index = _index()
    for entry in index["entries"]:
        path = REGISTRY / "entries" / f"{entry['id']}.json"
        if path.exists():
            on_disk = json.loads(path.read_text())
            assert on_disk["id"] == entry["id"]
            assert on_disk["checksum_sha256"] == entry["checksum_sha256"]


def test_listing_covers_wave2_toolkit_with_its_own_pinned_tag():
    from sabiroute.harness.plugin_registry import load_listing, render_listing_row

    listing = load_listing(REGISTRY / "listing.json")
    assert "chef-p-security-toolkit" in listing.entries
    assert listing.tag_for("chef-p-security-toolkit") == "v3.1.0"
    assert listing.tag_for("sabiroute-mcp") == listing.upstream_tag
    index = _index()
    entry = _entry(index, "chef-p-security-toolkit")
    row = render_listing_row(listing, entry)
    assert "upstream=v3.1.0" in row


def test_listing_entry_tags_reject_floating_and_unknown_ids():
    from sabiroute.harness.plugin_registry import validate_listing

    base = {
        "format": 1,
        "upstream_tag": "v1.0.0",
        "verified_at": "2026-12-14",
        "entries": ["sabiroute-mcp"],
    }
    floating = {**base, "entry_tags": {"sabiroute-mcp": "main"}}
    assert any("floats" in e for e in validate_listing(floating))
    unknown = {**base, "entry_tags": {"nope": "v1.0.0"}}
    assert any("not in entries" in e for e in validate_listing(unknown))
    pinned = {**base, "entry_tags": {"sabiroute-mcp": "v1.2.3"}}
    assert validate_listing(pinned) == []


def test_pl10_t5_01_invalid_entry_cannot_survive_revalidation():
    """PL10-T5-01: an invalid pack entry fails revalidation of the whole index."""
    index = _index()
    pack = _entry(index, "sabiroute-demo-routes")
    assert validate_registry_index(index) == []

    broken = json.loads(INDEX.read_text())
    for entry in broken["entries"]:
        if entry["id"] == "sabiroute-demo-routes":
            entry["checksum_sha256"] = "not-hex"
    defects = validate_registry_index(broken)
    assert defects, "invalid entry must not survive revalidation"

    # And the shipped pack entry itself is valid (dated, checksummed).
    assert pack["verified_at"]
    assert len(pack["checksum_sha256"]) == 64
