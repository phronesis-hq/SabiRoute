"""Remediation Wave 2 — plugin discovery (R2-P01, P02, P03, P04).

Each test names the finding it pins. The behavioural tests exercise the
real repo tree; the JS tests are source-fact guards in the repo's existing
style.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
DASHBOARD_DIR = REPO / "web" / "dashboard"
REGISTRY = REPO / "registry"


def read(name: str) -> str:
    return (DASHBOARD_DIR / name).read_text(encoding="utf-8")


def _strip_function(js: str, name: str) -> str:
    marker = "function " + name + "("
    start = js.find(marker)
    if start == -1:
        return ""
    brace = js.find("{", start)
    if brace == -1:
        return ""
    depth = 0
    for i in range(brace, len(js)):
        if js[i] == "{":
            depth += 1
        elif js[i] == "}":
            depth -= 1
            if depth == 0:
                return js[brace : i + 1]
    return ""


# ---------- R2-P02: the roots are pinned and fail loud ----------


def test_r2p02_roots_resolve_to_this_tree():
    from sabiroute.harness.repo_roots import plugins_root, registry_root

    assert plugins_root() == REPO / "plugins"
    assert registry_root() == REPO / "registry"


def test_r2p02_env_var_pins_the_root(tmp_path, monkeypatch):
    from sabiroute.harness.repo_roots import registry_root

    pinned = tmp_path / "elsewhere"
    pinned.mkdir()
    (pinned / "index.json").write_text('{"entries": []}', encoding="utf-8")
    monkeypatch.setenv("SABIROUTE_REGISTRY_ROOT", str(pinned))
    assert registry_root() == pinned


def test_r2p02_a_root_without_its_marker_fails_loud(tmp_path, monkeypatch):
    from sabiroute.harness.repo_roots import RepoRootError, registry_root

    empty = tmp_path / "not-a-registry"
    empty.mkdir()
    monkeypatch.setenv("SABIROUTE_REGISTRY_ROOT", str(empty))
    with pytest.raises(RepoRootError) as exc:
        registry_root()
    assert "index.json" in str(exc.value)


def test_r2p02_a_missing_root_fails_loud(tmp_path, monkeypatch):
    from sabiroute.harness.repo_roots import RepoRootError, plugins_root

    monkeypatch.setenv("SABIROUTE_PLUGINS_ROOT", str(tmp_path / "nope"))
    with pytest.raises(RepoRootError):
        plugins_root()


def test_r2p02_the_cli_and_the_plugin_module_share_one_resolver():
    from sabiroute.harness import plugin
    from sabiroute.registry_cli import registry_root

    assert plugin.plugins_root() == REPO / "plugins"
    assert registry_root() == REPO / "registry"


# ---------- R2-P03: one merged catalogue ----------


def test_r2p03_the_merged_catalogue_carries_both_systems():
    from sabiroute.harness.plugin import merged_catalogue

    rows = merged_catalogue()
    sources = {row["source"] for row in rows}
    assert "plugin" in sources, "the plugins/ half is missing"
    assert "registry" in sources, "the registry/ half is missing"
    names = {row["name"] for row in rows}
    assert "sabicrew" in names, "the installed plugin is missing"
    assert "chef-p-security-toolkit" in names, "a registry entry is missing"


def test_r2p03_every_row_says_where_it_came_from():
    from sabiroute.harness.plugin import merged_catalogue

    for row in merged_catalogue():
        assert row["source"] in {"plugin", "registry", "both"}, row["name"]


def test_r2p03_a_name_in_both_systems_is_one_row(tmp_path):
    from sabiroute.harness.plugin import merged_catalogue
    from sabiroute.harness.plugin_registry import write_index

    plugins_dir = tmp_path / "plugins"
    (plugins_dir / "sabicrew").mkdir(parents=True)
    (plugins_dir / "index.json").write_text('{"plugins": []}', encoding="utf-8")
    (plugins_dir / "sabicrew" / "plugin.json").write_text(
        json.dumps({"name": "sabicrew", "version": "0.1.0"}), encoding="utf-8"
    )
    registry_dir = tmp_path / "registry"
    (registry_dir / "entries").mkdir(parents=True)
    (registry_dir / "entries" / "sabicrew.json").write_text(
        json.dumps(
            {
                "name": "sabicrew",
                "id": "sabicrew",
                "kind": "plugin",
                "version": "0.1.0",
                "artifact_uri": "https://example.com/sabicrew.tar.gz",
                "checksum_sha256": "0" * 64,
                "license": "MIT",
                "install_command": "sabiroute plugins install sabicrew",
                "verified_at": "2026-12-13",
                "category": "harness",
                "signature": None,
            }
        ),
        encoding="utf-8",
    )
    write_index(registry_dir / "entries", registry_dir / "index.json")

    rows = merged_catalogue(plugins_dir=plugins_dir, registry_dir=registry_dir)
    sabicrew = [r for r in rows if r["name"] == "sabicrew"]
    assert len(sabicrew) == 1, "a name in both systems must be one row, not two"
    assert sabicrew[0]["source"] == "both"


# ---------- R2-P04: the placeholder is a fixture, not a published entry ----------


def test_r2p04_the_placeholder_is_not_in_the_published_index():
    index = json.loads((REGISTRY / "index.json").read_text(encoding="utf-8"))
    ids = {entry["id"] for entry in index["entries"]}
    assert "sabiroute-mcp" not in ids, (
        "a placeholder must never be presented as a real v1.0.0 entry"
    )


def test_r2p04_the_placeholder_survives_as_a_fixture():
    fixture = REGISTRY / "fixtures" / "entries" / "sabiroute-mcp.json"
    assert fixture.is_file(), "the fixture must still exist, under fixtures/"
    assert (REGISTRY / "fixtures" / "sabiroute-mcp-1.0.0.txt").is_file()


def test_r2p04_the_listing_does_not_name_the_placeholder():
    listing = json.loads((REGISTRY / "listing.json").read_text(encoding="utf-8"))
    assert "sabiroute-mcp" not in listing["entries"]


def test_r2p04_the_published_index_still_validates():
    from sabiroute.harness.plugin_registry import load_index, validate_registry_index

    index = load_index(REGISTRY / "index.json")
    assert validate_registry_index(index.document) == []


# ---------- R2-P01: the Plugins view is reachable ----------


def test_r2p01_the_plugins_endpoint_is_polled():
    js = read("dashboard.js")
    assert 'plugins: "/dashboard/plugins"' in js, "the endpoint is not registered"


def test_r2p01_the_plugins_view_is_routed():
    js = read("dashboard.js")
    assert '{ id: "plugins"' in js, "the view is not in the rail"
    assert 'state.view === "plugins"' in js, "the view is not dispatched"


def test_r2p01_the_panel_renders_the_merged_catalogue():
    js = read("dashboard.js")
    panel = _strip_function(js, "buildPluginsPanel")
    assert panel, "buildPluginsPanel is missing"
    assert 'readDisplay("plugins")' in panel, "the panel does not read the endpoint"
    assert "pluginSourceLabel" in panel, "the panel does not say where a row came from"
    assert "install_command" in panel, "the panel does not print the install command"


def test_r2p01_the_panel_never_runs_the_install_command():
    js = read("dashboard.js")
    panel = _strip_function(js, "buildPluginsPanel")
    for verb in ("fetch(", "XMLHttpRequest", "window.open("):
        assert verb not in panel, (
            f"the panel must print the install command, not run it ({verb})"
        )
