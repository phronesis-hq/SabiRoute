"""SC-T7-06: ACP registry package — discovery by the standard shape.

Proof bar: a fixture ACP harness is listed in the catalogue; malformed
descriptors are refused with named reasons (never breaking discovery);
existing entry-point discovery is unchanged. No trust claim is made
(SC-T7-05 trust gating sequences after this).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from sabiroute.harness.acp import discover_acp, validate_descriptor
from sabiroute.harness.plugin import discover_plugins, folder_plugins, plugin_catalogue

GOOD = {
    "id": "fixture-acp",
    "name": "Fixture ACP Harness",
    "version": "1.2.3",
    "protocol": "acp",
    "capabilities": ["chat", "tools"],
    "command": ["fixture-acp", "--acp"],
    "description": "fixture",
}

def _folder(root: Path, name: str, *, acp: dict | None = None,
            plugin_json: dict | None = None, raw_acp: str | None = None) -> Path:
    folder = root / name
    folder.mkdir(parents=True)
    if raw_acp is not None:
        (folder / "acp.json").write_text(raw_acp, encoding="utf-8")
    elif acp is not None:
        (folder / "acp.json").write_text(json.dumps(acp), encoding="utf-8")
    if plugin_json is not None:
        (folder / "plugin.json").write_text(json.dumps(plugin_json), encoding="utf-8")
    return folder

def test_fixture_acp_harness_listed(tmp_path: Path) -> None:
    _folder(tmp_path, "fixture", acp=GOOD)
    registry = discover_acp(tmp_path)
    assert registry.ids() == ("fixture-acp",)
    entry = registry.entries["fixture-acp"]
    assert entry.capabilities == ("chat", "tools")
    assert entry.command == ("fixture-acp", "--acp")
    rows = {r.get("id"): r for r in registry.catalogue_rows()}
    assert rows["fixture-acp"]["source"] == "acp"
    assert rows["fixture-acp"]["trust"] == "ungated"

def test_acp_in_plugin_json_also_discovered(tmp_path: Path) -> None:
    _folder(tmp_path, "inplug", plugin_json={"name": "inplug", "acp": GOOD})
    registry = discover_acp(folder_plugins(tmp_path))
    # folder_plugins keys by folder name; discover reads folder paths.
    assert "fixture-acp" in registry.entries

def test_malformed_descriptors_refused_with_named_reasons(tmp_path: Path) -> None:
    bad = dict(GOOD, id="bad-one", protocol="not-acp", capabilities=[])
    del bad["command"]
    _folder(tmp_path, "bad", acp=bad)
    _folder(tmp_path, "brokenjson", raw_acp="{nope")
    registry = discover_acp(tmp_path)
    # Broken JSON is a read failure at the folder layer; either way it
    # must not appear as an accepted entry and must not raise.
    assert registry.entries == {}
    reasons = " ".join(r.reasons[0] for r in registry.refusals)
    assert "not-acp" in reasons or "command" in reasons or "capabilities" in reasons

def test_validate_descriptor_names_every_missing_field() -> None:
    with pytest.raises(ValueError) as excinfo:
        validate_descriptor({"id": "x"}, source="t")
    message = str(excinfo.value)
    for field_name in ("name", "version", "protocol", "capabilities", "command"):
        assert field_name in message

def test_duplicate_acp_id_refused(tmp_path: Path) -> None:
    _folder(tmp_path, "one", acp=GOOD)
    _folder(tmp_path, "two", acp=GOOD)
    registry = discover_acp(tmp_path)
    assert registry.ids() == ("fixture-acp",)
    assert any("duplicate" in r.reasons[0] for r in registry.refusals)

def test_catalogue_lists_acp_and_malformed_named(tmp_path: Path) -> None:
    _folder(tmp_path, "fixture", acp=GOOD,
            plugin_json={"name": "fixture", "version": "1.2.3"})
    _folder(tmp_path, "badone", acp={"id": "bad-one"})
    rows = plugin_catalogue([], root=tmp_path)
    by_folder = {r["folder"]: r for r in rows}
    good_row = by_folder["fixture"]
    assert good_row["acp"] is not None
    assert good_row["acp"]["id"] == "fixture-acp"
    bad_row = by_folder["badone"]
    assert bad_row["acp"] is None
    assert bad_row["acp_error"]
    assert "name" in bad_row["acp_error"]

def test_entry_point_discovery_unchanged(tmp_path: Path) -> None:
    _folder(tmp_path, "fixture", acp=GOOD)
    plugins = discover_plugins([])
    assert [p.name for p in plugins] == ["sabicrew"]
    # Folder ACP never registers an entry-point plugin by itself.
    rows = plugin_catalogue([], root=tmp_path)
    registered = [r for r in rows if r["registered"]]
    assert [r["name"] for r in registered] == ["sabicrew"]
