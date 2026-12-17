"""PL-11 Tier 3: static schema + index fixture, one plugin end to end.

Proof gates (PL-11 §7):
- PL11-T3-01: fresh checkout validates.
- PL11-T3-02: one plugin can be discovered and verified.
- PL11-T3-03: no live credentials or shell-code injection.
"""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import pytest

from sabiroute.harness.plugin_registry import (
    ENTRY_FIELDS,
    load_entries_dir,
    load_index,
    load_registry_entry,
    validate_registry_entry,
    validate_registry_index,
    write_index,
)
from sabiroute.registry_cli import EXIT_FAIL, EXIT_OK, run_registry_command

REPO = Path(__file__).resolve().parents[1]
REGISTRY = REPO / "registry"
SCHEMA = REGISTRY / "schema" / "plugin-entry.schema.json"
INDEX = REGISTRY / "index.json"
ENTRIES = REGISTRY / "entries"
FIXTURE = REGISTRY / "fixtures" / "sabiroute-mcp-1.0.0.txt"
#: R2-P04: the placeholder entry is a fixture, not a published entry. It
#: lives under fixtures/ so it can never be presented as a real v1.0.0.
FIXTURE_ENTRY = REGISTRY / "fixtures" / "entries" / "sabiroute-mcp.json"
FIXTURE_INDEX = REGISTRY / "fixtures" / "entries" / "index.json"


# --- PL11-T3-01: published schema and index ----------------------------


def test_schema_file_is_valid_json() -> None:
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    assert schema["type"] == "object"
    assert schema["additionalProperties"] is False
    assert tuple(schema["required"]) == ENTRY_FIELDS


def test_schema_signature_allows_ed25519_or_null() -> None:
    """SEC-01: the schema admits a real signature, and still admits null."""
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    signature = schema["properties"]["signature"]
    assert signature["oneOf"][0] == {"type": "null"}
    signed = signature["oneOf"][1]
    assert signed["required"] == ["alg", "key_id", "sig"]
    assert signed["properties"]["alg"] == {"const": "ed25519"}


def test_published_index_validates() -> None:
    index = load_index(INDEX)
    assert validate_registry_index(index.document) == []


def test_published_entries_validate() -> None:
    entries = load_entries_dir(ENTRIES)
    assert entries
    for entry in entries:
        assert validate_registry_entry(entry) == []


def test_index_is_current_with_entries(tmp_path: Path) -> None:
    regenerated = write_index(ENTRIES, tmp_path / "index.json")
    assert regenerated.read_text(encoding="utf-8") == INDEX.read_text(encoding="utf-8")


def test_fresh_checkout_copy_validates(tmp_path: Path) -> None:
    copy = tmp_path / "registry"
    shutil.copytree(REGISTRY, copy)
    index = load_index(copy / "index.json")
    assert validate_registry_index(index.document) == []
    assert load_entries_dir(copy / "entries")


# --- PL11-T3-02: one plugin discoverable and verifiable ----------------


def test_cli_list_finds_published_plugins(capsys: pytest.CaptureFixture[str]) -> None:
    assert run_registry_command(["list"]) == EXIT_OK
    out = capsys.readouterr().out
    assert "chef-p-security-toolkit" in out
    assert "sabiroute-demo-routes" in out


def test_the_placeholder_is_not_a_published_entry(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """R2-P04: a fixture must never be presented as a real v1.0.0 entry."""

    assert run_registry_command(["list"]) == EXIT_OK
    assert "sabiroute-mcp" not in capsys.readouterr().out
    published = {entry["id"] for entry in load_entries_dir(ENTRIES)}
    assert "sabiroute-mcp" not in published
    assert FIXTURE_ENTRY.is_file(), "the fixture entry must still exist, as a fixture"


def test_cli_get_returns_fixture_entry(capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run_registry_command(
            ["get", "sabiroute-mcp", "--json", "--index", str(FIXTURE_INDEX)]
        )
        == EXIT_OK
    )
    entry = json.loads(capsys.readouterr().out)
    assert entry["id"] == "sabiroute-mcp"
    # The fixture entry is deliberately unsigned; the published entries are
    # signed (see tests/test_rem_wave3_security.py).
    assert entry["signature"] is None


def test_cli_verify_fixture() -> None:
    assert (
        run_registry_command(
            [
                "verify",
                "sabiroute-mcp",
                "--artifact-path",
                str(FIXTURE),
                "--index",
                str(FIXTURE_INDEX),
            ]
        )
        == EXIT_OK
    )


def test_cli_verify_tampered_copy_fails(tmp_path: Path) -> None:
    tampered = tmp_path / "artifact.txt"
    tampered.write_bytes(FIXTURE.read_bytes() + b"tampered")
    assert (
        run_registry_command(
            [
                "verify",
                "sabiroute-mcp",
                "--artifact-path",
                str(tampered),
                "--index",
                str(FIXTURE_INDEX),
            ]
        )
        == EXIT_FAIL
    )


def test_entry_checksum_matches_fixture() -> None:
    import hashlib

    entry = load_registry_entry(FIXTURE_ENTRY)
    assert entry["checksum_sha256"] == hashlib.sha256(FIXTURE.read_bytes()).hexdigest()


# --- PL11-T3-03: safe install documentation ----------------------------


def test_install_command_has_no_shell_metacharacters() -> None:
    entry = load_registry_entry(FIXTURE_ENTRY)
    assert not re.search(r"[;|&$`><]", entry["install_command"])


def test_install_command_has_no_credentials() -> None:
    entry = load_registry_entry(FIXTURE_ENTRY)
    assert not re.search(
        r"(?i)(api[_-]?key|secret|token|password|passwd|bearer)\s*[=:]",
        entry["install_command"],
    )


def test_readme_documents_metadata_only_install() -> None:
    text = (REGISTRY / "README.md").read_text(encoding="utf-8")
    assert "never executes" in text
    assert "Ed25519 signature" in text
