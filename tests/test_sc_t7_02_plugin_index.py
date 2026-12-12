"""SC-T7-02: marketplace index (plugins/index.json) generate + validate.

Proof gate: index validates against schema; dashboard Plugins page can
render from it (the catalogue projection is the same rows the page
reads, carried losslessly into index entries).

- Checked-in ``plugins/index.json`` validates and ``--check`` passes.
- Generation is deterministic and content-addressed: editing a
  ``plugin.json`` (in a tmp copy) makes ``--check`` fail with drift.
- Tampering with an entry digest fails validation (index_sha256).
- The command refuses --write+--check together and unknown flags.
"""

from __future__ import annotations

import copy
import hashlib
import json
import shutil
from pathlib import Path

import pytest

from sabiroute.harness.plugin import plugins_root
from sabiroute.harness.plugin_index import (
    build_index,
    check_index,
    validate_index,
    write_index,
)

REPO = Path(__file__).resolve().parent.parent


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_text(encoding="utf-8").encode()).hexdigest()


@pytest.fixture()
def staged_root(tmp_path: Path) -> Path:
    """A tmp plugins/ tree mirroring the real one (folder plugin only)."""
    root = tmp_path / "plugins"
    src = plugins_root()
    for folder in src.iterdir():
        if folder.is_dir() and (folder / "plugin.json").is_file():
            shutil.copytree(folder, root / folder.name)
    return root


def test_checked_in_index_validates_and_checks() -> None:
    root = plugins_root()
    doc = json.loads((root / "index.json").read_text(encoding="utf-8"))
    assert validate_index(doc, root=root) == []
    ok, defects = check_index(root)
    assert ok, defects
    names = [p["name"] for p in doc["plugins"]]
    assert "sabicrew" in names
    entry = next(p for p in doc["plugins"] if p["name"] == "sabicrew")
    assert entry["version"] == "0.1.0"
    assert entry["api_version"] == 1
    assert entry["cli_command"] == "seat"
    assert entry["readme"] == "README.md"
    assert entry["plugin_json_sha256"] == _digest(root / "sabicrew" / "plugin.json")
    assert doc["index_sha256"]


def test_generation_is_deterministic(staged_root: Path) -> None:
    first = write_index(staged_root)
    text1 = first.read_text(encoding="utf-8")
    write_index(staged_root)
    assert first.read_text(encoding="utf-8") == text1
    ok, defects = check_index(staged_root)
    assert ok, defects


def test_plugin_json_edit_makes_check_fail(staged_root: Path) -> None:
    write_index(staged_root)
    meta_path = staged_root / "sabicrew" / "plugin.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta["version"] = "9.9.9"
    meta_path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    ok, defects = check_index(staged_root)
    assert not ok
    assert any("drift" in d or "stale" in d for d in defects), defects


def test_tampered_entry_digest_fails_validation(staged_root: Path) -> None:
    path = write_index(staged_root)
    doc = json.loads(path.read_text(encoding="utf-8"))
    tampered = copy.deepcopy(doc)
    tampered["plugins"][0]["plugin_json_sha256"] = "0" * 64
    defects = validate_index(tampered, root=staged_root)
    assert any("digest" in d for d in defects), defects
    # And the top-level digest catches entry tampering too.
    tampered2 = copy.deepcopy(doc)
    tampered2["plugins"][0]["version"] = "0.0.1"
    defects2 = validate_index(tampered2, root=staged_root)
    assert any("index_sha256" in d for d in defects2), defects2


def test_missing_index_check_fails_with_hint(staged_root: Path) -> None:
    ok, defects = check_index(staged_root)
    assert not ok
    assert any("--write" in d for d in defects), defects


def test_command_write_check_and_refusals(
    staged_root: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Point the command at the staged root by monkeypatching plugins_root.
    import sabiroute.harness.plugin as plugin_mod

    monkeypatch.setattr(plugin_mod, "plugins_root", lambda: staged_root)
    assert plugin_mod.run_plugins_index_command(["--write"]) == 0
    assert (staged_root / "index.json").is_file()
    capsys.readouterr()
    assert plugin_mod.run_plugins_index_command(["--check"]) == 0
    out = capsys.readouterr()
    assert "ok" in out.out
    assert plugin_mod.run_plugins_index_command(["--write", "--check"]) == 2
    assert plugin_mod.run_plugins_index_command(["--bogus"]) == 2
    assert plugin_mod.run_plugins_index_command(["extra-positional"]) == 2


def test_dashboard_projection_lossless_into_index() -> None:
    """Proof-gate second half: every catalogue field the dashboard page
    renders survives into its index entry."""
    from sabiroute.harness.plugin import plugin_catalogue

    root = plugins_root()
    doc = build_index(plugin_catalogue(), root=root)
    by_name = {p["name"]: p for p in doc["plugins"]}
    for row in plugin_catalogue():
        entry = by_name[row["name"]]
        fields = (
            "version", "api_version", "cli_command",
            "description", "registered", "readme",
        )
        for field in fields:
            assert entry[field] == row[field], (row["name"], field)
