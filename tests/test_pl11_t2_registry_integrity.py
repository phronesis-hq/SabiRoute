"""PL-11 Tier 2: security and integrity of the static registry.

Proof gates (PL-11 §6):
- PL11-T2-01: secret-pattern tests pass.
- PL11-T2-02: invalid index is nonzero and itemised.
- PL11-T2-03: pin mismatch or checksum mismatch is refused.
- PL11-T2-04: duplicate, missing and stale states are explicit.
"""

from __future__ import annotations

import copy
import json
from datetime import date
from pathlib import Path

import pytest

from sabiroute.harness.plugin_registry import (
    RegistryError,
    build_registry_index,
    evaluate_pin,
    registry_state,
    render_registry_index,
    validate_registry_entry,
    validate_registry_index,
    verify_artifact,
)
from sabiroute.registry_cli import EXIT_FAIL, run_registry_command

CHECKSUM = "a" * 64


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


# --- PL11-T2-01: secret-like install arguments -------------------------


@pytest.mark.parametrize(
    "command",
    [
        "install --api-key=abc",
        "install --api_key: abc",
        "install --secret hunter2",
        "install --token: xyz",
        "install --password hunter2",
        "install --passwd hunter2",
        "install --bearer abc",
        "install sk-abcdefghijklmnopqrstuvwx",
        "install ghp_abcdefghijklmnopqrstuvwxyz",
        "install xoxb-1234567890-abcdef",
        "install AKIAABCDEFGHIJKLMNOP",
    ],
)
def test_secret_like_install_command_is_rejected(command: str) -> None:
    errors = validate_registry_entry(_entry(install_command=command))
    assert "install_command must not contain secret-like arguments" in errors


def test_plain_install_command_is_accepted() -> None:
    assert validate_registry_entry(_entry()) == []


# --- PL11-T2-02: schema drift and duplicates ---------------------------


def test_unknown_field_is_itemised() -> None:
    errors = validate_registry_entry(_entry(extra="x"))
    assert errors == ["unknown field 'extra'"]


def test_missing_field_is_itemised() -> None:
    entry = _entry()
    del entry["license"]
    assert "missing required field 'license'" in validate_registry_entry(entry)


def test_index_reports_every_defect() -> None:
    doc = build_registry_index([_entry()])
    doc["entries"][0]["version"] = "nope"
    doc["entries"][0]["extra"] = 1
    defects = validate_registry_index(doc)
    assert any("semantic version" in d for d in defects)
    assert any("unknown field 'extra'" in d for d in defects)
    assert any("index_sha256 does not match" in d for d in defects)


def test_duplicate_entry_is_itemised() -> None:
    doc = build_registry_index([_entry(id="a")])
    doc["entries"].append(dict(doc["entries"][0]))
    from sabiroute.harness.plugin_registry import _canonical, _sha256_text

    doc["index_sha256"] = _sha256_text(_canonical(doc["entries"]))
    assert "duplicate registry id 'a'" in validate_registry_index(doc)


def test_cli_list_exits_nonzero_on_invalid_index(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    doc = build_registry_index([_entry()])
    doc["entries"][0]["version"] = "nope"
    path = tmp_path / "index.json"
    path.write_text(json.dumps(doc))
    assert run_registry_command(["list", "--index", str(path)]) == EXIT_FAIL
    assert "semantic version" in capsys.readouterr().err


# --- PL11-T2-03: package substitution ----------------------------------


def test_pin_version_mismatch_refused() -> None:
    assert not evaluate_pin(_entry(), pinned_version="2.0.0").ok


def test_pin_checksum_mismatch_refused() -> None:
    assert not evaluate_pin(_entry(), expected_checksum="b" * 64).ok


def test_artifact_substitution_refused(tmp_path: Path) -> None:
    artifact = tmp_path / "artifact.txt"
    artifact.write_bytes(b"substituted")
    assert not verify_artifact(_entry(), artifact).ok


def test_matching_artifact_accepted(tmp_path: Path) -> None:
    import hashlib

    artifact = tmp_path / "artifact.txt"
    artifact.write_bytes(b"original")
    entry = _entry(checksum_sha256=hashlib.sha256(b"original").hexdigest())
    assert verify_artifact(entry, artifact).ok


# --- PL11-T2-04: fail closed on ambiguity ------------------------------


def test_missing_id_is_explicit() -> None:
    doc = build_registry_index([_entry()])
    from sabiroute.harness.plugin_registry import RegistryIndex

    index = RegistryIndex(document=doc, source="test")
    with pytest.raises(RegistryError) as exc:
        index.get("absent")
    assert "unknown plugin id 'absent'" in str(exc.value)


def test_duplicate_state_is_explicit() -> None:
    doc = build_registry_index([_entry(id="a")])
    doc["entries"].append(copy.deepcopy(doc["entries"][0]))
    from sabiroute.harness.plugin_registry import RegistryIndex

    state = registry_state(RegistryIndex(document=doc, source="test"))
    assert state["ok"] is False
    assert any("duplicate registry id 'a'" in d for d in state["defects"])


def test_stale_state_is_explicit() -> None:
    doc = build_registry_index([_entry(verified_at="2020-01-01")])
    from sabiroute.harness.plugin_registry import RegistryIndex

    state = registry_state(
        RegistryIndex(document=doc, source="test"), today=date(2026, 12, 13)
    )
    assert state["stale"] == ["sabiroute-mcp"]
    assert state["ok"] is True  # stale is disclosed, not a schema defect


def test_healthy_state_has_no_defects() -> None:
    doc = build_registry_index([_entry()])
    from sabiroute.harness.plugin_registry import RegistryIndex

    state = registry_state(
        RegistryIndex(document=doc, source="test"), today=date(2026, 12, 13)
    )
    assert state == {
        "source": "test",
        "count": 1,
        "defects": [],
        "stale": [],
        "ok": True,
    }


def test_render_round_trip_is_stable() -> None:
    doc = build_registry_index([_entry()])
    text = render_registry_index(doc)
    assert json.loads(text) == doc
