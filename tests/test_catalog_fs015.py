"""FS-015 slice 1: catalog loader + validator acceptance (#1-#5, #7 shape)."""

from __future__ import annotations

import json

import pytest

from sabiroute.config.models import HarnessPlaneSettings
from sabiroute.harness.catalog import (
    catalog_from_config,
    load_catalog,
    validate_catalog_entry,
)
from sabiroute.harness.errors import ManifestLoadError

SERVER = """\
format: 1
id: example-fs
kind: mcp-server
name: Example filesystem server
maintainer: Example project
homepage: https://example.invalid/
server:
  transport: stdio
  policy_ref: example-fs
"""

SKILL = """\
format: 1
id: example-skill
kind: skill
name: Example skill
maintainer: Example project
skill:
  path_ref: skills/example
  format: markdown
"""


def _write(tmp_path, name, text):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return p


def test_valid_entries_load(tmp_path):
    _write(tmp_path, "a.catalog.yaml", SERVER)
    _write(tmp_path, "b.catalog.yaml", SKILL)
    reg = load_catalog([tmp_path], builtin_dir=tmp_path / "none")
    assert reg.ids() == ("example-fs", "example-skill")
    assert not reg.rejected
    assert reg.get("example-fs").sha256  # content-addressed
    assert reg.get("example-skill").skill_path_ref == "skills/example"


def test_malformed_quarantined_siblings_load(tmp_path):
    _write(tmp_path, "good.catalog.yaml", SERVER)
    _write(tmp_path, "bad.catalog.yaml", SKILL.replace("kind: skill", "kind: bogus"))
    reg = load_catalog([tmp_path], builtin_dir=tmp_path / "none")
    assert reg.ids() == ("example-fs",)
    assert len(reg.rejected) == 1
    assert "kind must be" in reg.rejected[0].errors[0]


@pytest.mark.parametrize("bad_path", ["../escape", "/abs/path", "~/skill", "a/../../b"])
def test_skill_unsafe_path_quarantined(bad_path):
    doc = {
        "format": 1, "id": "s1", "kind": "skill", "name": "S", "maintainer": "M",
        "skill": {"path_ref": bad_path, "format": "markdown"},
    }
    assert any("path_ref" in e for e in validate_catalog_entry(doc))


def test_bool_format_and_unknown_keys_refused():
    base = {"format": True, "id": "x1", "kind": "mcp-server", "name": "X",
            "maintainer": "M", "server": {"transport": "stdio", "policy_ref": "x1"},
            "bogus": 1}
    errors = validate_catalog_entry(base)
    assert "format must be the integer 1" in errors
    assert "unknown top-level field 'bogus'" in errors


def test_missing_policy_ref_quarantined(tmp_path):
    _write(tmp_path, "a.catalog.yaml", SERVER)
    reg = load_catalog([tmp_path], builtin_dir=tmp_path / "none", known_policy_refs=set())
    assert reg.ids() == ()
    assert "does not exist in config" in reg.rejected[0].errors[0]
    reg2 = load_catalog([tmp_path], builtin_dir=tmp_path / "none", known_policy_refs={"example-fs"})
    assert reg2.ids() == ("example-fs",)


def test_duplicate_id_raises_with_both_paths(tmp_path):
    _write(tmp_path, "a.catalog.yaml", SERVER)
    dup = tmp_path / "other"
    dup.mkdir(exist_ok=True)
    (dup / "b.catalog.yaml").write_text(SERVER, encoding="utf-8")
    with pytest.raises(ManifestLoadError, match="duplicate catalog entry id 'example-fs'"):
        load_catalog([tmp_path, dup], builtin_dir=tmp_path / "none")


def test_missing_path_raises(tmp_path):
    with pytest.raises(ManifestLoadError, match="does not exist"):
        load_catalog([tmp_path / "nope"], builtin_dir=tmp_path / "none")


def test_config_key_default_and_validation():
    assert HarnessPlaneSettings().catalog_paths == []
    with pytest.raises(Exception):  # noqa: B017 - pydantic ValidationError
        HarnessPlaneSettings(catalog_paths=[""])
    # SC-T5-01: the builtin catalog now ships skill entries, so the
    # default (no user paths) loads exactly those — still no user entries.
    # Phase 69 (SCIE-06) adds the two portable SCIE skill packs to the
    # builtin catalog alongside the three harness packs.
    assert catalog_from_config(HarnessPlaneSettings(catalog_paths=[])).ids() == (
        "evidence-first",
        "review-discipline",
        "sabiroute-compression-benchmark",
        "sabiroute-context-optimizer",
        "sabiroute-mcp-optimizer",
        "safe-change",
    )


def test_as_dict_stable_keys_no_secrets(tmp_path):
    _write(tmp_path, "a.catalog.yaml", SERVER)
    reg = load_catalog([tmp_path], builtin_dir=tmp_path / "none")
    d = reg.get("example-fs").as_dict()
    expected = ["id", "kind", "name", "maintainer", "homepage",
                "server", "skill", "sha256", "source"]
    assert list(d) == expected
    json.dumps(d)  # serializable, refs only
    assert "command" not in d and "env" not in json.dumps(d)
