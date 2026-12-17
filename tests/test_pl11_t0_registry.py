"""PL-11 Tier 0: registry entry schema, deterministic index, pinning rules.

Proof gates (PL-11 §4):
- PL11-T0-01: the entry contract validates required fields.
- PL11-T0-02: ordering and duplicate-name rules are tested.
- PL11-T0-03: pinned tags, checksum and stale-entry behaviour are tested.

Contract only: no fetch, no install, no execution, no signing.
"""

from __future__ import annotations

import copy
import json
from datetime import date
from pathlib import Path

import pytest

from sabiroute.harness.errors import ManifestLoadError, ManifestValidationError
from sabiroute.harness.plugin_registry import (
    DEFAULT_STALE_AFTER_DAYS,
    ENTRY_FIELDS,
    RegistryError,
    _canonical,
    _sha256_text,
    build_registry_index,
    evaluate_pin,
    is_stale,
    load_registry_entry,
    render_registry_index,
    stale_entries,
    validate_registry_entry,
    validate_registry_index,
)

CHECKSUM = "a" * 64


def _entry(**overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "name": "sabiroute-mcp",
        "id": "sabiroute-mcp",
        "kind": "plugin",
        "version": "1.0.0",
        "artifact_uri": "https://example.invalid/sabiroute-mcp-1.0.0.tar.gz",
        "checksum_sha256": CHECKSUM,
        "license": "MIT",
        "install_command": "sabiroute plugins install sabiroute-mcp",
        "verified_at": "2026-12-13",
        "category": "agent-client",
        "signature": None,
    }
    base.update(overrides)
    return base


def _reseal(doc: dict) -> dict:
    """Recompute index_sha256 so a test isolates the rule it targets."""
    doc["index_sha256"] = _sha256_text(_canonical(doc["entries"]))
    return doc


# --- PL11-T0-01: entry schema -------------------------------------------


def test_valid_entry_has_no_errors() -> None:
    assert validate_registry_entry(_entry()) == []


def test_required_fields_are_exactly_the_pl11_set() -> None:
    assert ENTRY_FIELDS == (
        "name",
        "id",
        "kind",
        "version",
        "artifact_uri",
        "checksum_sha256",
        "license",
        "install_command",
        "verified_at",
        "category",
        "signature",
    )


@pytest.mark.parametrize("field", ENTRY_FIELDS)
def test_each_required_field_missing_is_reported(field: str) -> None:
    entry = _entry()
    del entry[field]
    errors = validate_registry_entry(entry)
    assert f"missing required field '{field}'" in errors


def test_unknown_field_is_rejected() -> None:
    errors = validate_registry_entry(_entry(extra="x"))
    assert "unknown field 'extra'" in errors


@pytest.mark.parametrize(
    ("field", "value", "fragment"),
    [
        ("id", "Bad_ID", "id must match"),
        ("name", "  ", "name must be a non-empty string"),
        ("kind", "binary", "kind must be one of"),
        ("version", "1.0", "semantic version"),
        ("version", "v1.0.0", "semantic version"),
        ("artifact_uri", "ftp://example.invalid/x", "artifact_uri must be an http(s) URL"),
        ("checksum_sha256", "A" * 64, "64 lowercase hex"),
        ("checksum_sha256", "abc", "64 lowercase hex"),
        ("license", "", "license must be a non-empty"),
        ("install_command", "", "install_command must be a non-empty"),
        ("verified_at", "13/12/2026", "verified_at must be an ISO 8601"),
        ("verified_at", "2026-12-13T00:00:00", "verified_at must be an ISO 8601"),
        ("category", "", "category must be a non-empty"),
    ],
)
def test_field_rules(field: str, value: object, fragment: str) -> None:
    errors = validate_registry_entry(_entry(**{field: value}))
    assert any(fragment in e for e in errors), errors


def test_signature_must_be_well_formed() -> None:
    """SEC-01: signing is implemented, so a malformed signature is refused."""
    errors = validate_registry_entry(_entry(signature={"alg": "ed25519", "sig": "x"}))
    assert any("signature.key_id" in e for e in errors), errors
    assert any("signature.sig" in e for e in errors), errors


def test_signature_algorithm_is_pinned() -> None:
    errors = validate_registry_entry(
        _entry(signature={"alg": "rsa", "key_id": "k", "sig": "a" * 128})
    )
    assert any("signature.alg" in e for e in errors), errors


def test_null_signature_is_still_accepted() -> None:
    """An unsigned entry validates; it is refused at verification, not here."""
    assert validate_registry_entry(_entry(signature=None)) == []


@pytest.mark.parametrize(
    "command",
    [
        "install --api-key=abc",
        "install --token: xyz",
        "install --password hunter2",
        "install sk-abcdefghijklmnopqrstuvwx",
        "install ghp_abcdefghijklmnopqrstuvwxyz",
        "install AKIAABCDEFGHIJKLMNOP",
    ],
)
def test_secret_like_install_command_is_rejected(command: str) -> None:
    errors = validate_registry_entry(_entry(install_command=command))
    assert "install_command must not contain secret-like arguments" in errors


def test_timezone_aware_timestamp_is_accepted() -> None:
    assert validate_registry_entry(_entry(verified_at="2026-12-13T10:00:00Z")) == []


def test_non_mapping_is_rejected() -> None:
    assert validate_registry_entry(["not", "a", "mapping"]) == [
        "registry entry must be a mapping"
    ]


def test_load_registry_entry_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "sabiroute-mcp.json"
    path.write_text(json.dumps(_entry()), encoding="utf-8")
    assert load_registry_entry(path) == _entry()


def test_load_registry_entry_invalid_raises_with_digest(tmp_path: Path) -> None:
    path = tmp_path / "bad.json"
    path.write_text(json.dumps(_entry(version="nope")), encoding="utf-8")
    with pytest.raises(ManifestValidationError) as exc:
        load_registry_entry(path)
    assert exc.value.sha256 and len(exc.value.sha256) == 64
    assert any("semantic version" in e for e in exc.value.errors)


def test_load_registry_entry_unparseable_raises(tmp_path: Path) -> None:
    path = tmp_path / "bad.json"
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(ManifestLoadError):
        load_registry_entry(path)


def test_load_registry_entry_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(ManifestLoadError):
        load_registry_entry(tmp_path / "absent.json")


# --- PL11-T0-02: deterministic index ------------------------------------


def test_index_sorts_entries_by_id() -> None:
    doc = build_registry_index(
        [_entry(id="zeta"), _entry(id="alpha"), _entry(id="mid")]
    )
    assert [e["id"] for e in doc["entries"]] == ["alpha", "mid", "zeta"]


def test_index_is_deterministic_regardless_of_input_order() -> None:
    a = build_registry_index([_entry(id="b"), _entry(id="a")])
    b = build_registry_index([_entry(id="a"), _entry(id="b")])
    assert a == b
    assert render_registry_index(a) == render_registry_index(b)


def test_index_duplicate_id_raises_naming_positions() -> None:
    with pytest.raises(RegistryError) as exc:
        build_registry_index([_entry(id="dup"), _entry(id="dup")])
    assert "duplicate registry id 'dup'" in str(exc.value)
    assert "positions 0 and 1" in str(exc.value)


def test_index_entry_without_id_raises() -> None:
    with pytest.raises(RegistryError):
        build_registry_index([{"name": "x"}])


def test_index_sha256_matches_entries() -> None:
    doc = build_registry_index([_entry()])
    assert validate_registry_index(doc) == []


def test_index_tamper_is_detected() -> None:
    doc = build_registry_index([_entry()])
    tampered = copy.deepcopy(doc)
    tampered["entries"][0]["version"] = "9.9.9"
    defects = validate_registry_index(tampered)
    assert "index_sha256 does not match entries digest (tampered or stale)" in defects


def test_index_unsorted_is_a_defect() -> None:
    doc = build_registry_index([_entry(id="a"), _entry(id="b")])
    doc["entries"].reverse()
    defects = validate_registry_index(_reseal(doc))
    assert any("not sorted by id" in d for d in defects)


def test_index_duplicate_is_a_defect() -> None:
    doc = build_registry_index([_entry(id="a")])
    doc["entries"].append(dict(doc["entries"][0]))
    assert "duplicate registry id 'a'" in validate_registry_index(_reseal(doc))


def test_index_wrong_format_is_a_defect() -> None:
    doc = build_registry_index([_entry()])
    doc["format"] = 2
    assert any("format must be 1" in d for d in validate_registry_index(doc))


def test_index_non_object_is_a_defect() -> None:
    assert validate_registry_index([]) == ["registry index is not an object"]


def test_render_is_canonical_text() -> None:
    doc = build_registry_index([_entry()])
    text = render_registry_index(doc)
    assert text.endswith("\n")
    assert json.loads(text) == doc


# --- PL11-T0-03: pinning and staleness ----------------------------------


def test_pin_matching_version_and_checksum_passes() -> None:
    result = evaluate_pin(
        _entry(), pinned_version="1.0.0", expected_checksum=CHECKSUM
    )
    assert result.ok and result.reasons == ()


def test_pin_version_mismatch_refuses() -> None:
    result = evaluate_pin(_entry(), pinned_version="1.0.1")
    assert not result.ok
    assert "version mismatch" in result.reasons[0]


def test_pin_checksum_mismatch_refuses() -> None:
    result = evaluate_pin(_entry(), expected_checksum="b" * 64)
    assert not result.ok
    assert result.reasons == ("checksum mismatch: artifact does not match the pin",)


def test_pin_reports_both_mismatches() -> None:
    result = evaluate_pin(
        _entry(), pinned_version="2.0.0", expected_checksum="b" * 64
    )
    assert len(result.reasons) == 2


def test_no_pin_means_no_constraint() -> None:
    assert evaluate_pin(_entry()).ok


def test_entry_within_cadence_is_not_stale() -> None:
    entry = _entry(verified_at="2026-12-01")
    assert not is_stale(entry, today=date(2026, 12, 13))


def test_entry_past_cadence_is_stale() -> None:
    entry = _entry(verified_at="2026-01-01")
    assert is_stale(entry, today=date(2026, 12, 13))


def test_cadence_boundary_is_inclusive() -> None:
    entry = _entry(verified_at="2026-06-16")
    today = date(2026, 12, 13)
    assert (today - date(2026, 6, 16)).days == DEFAULT_STALE_AFTER_DAYS
    assert not is_stale(entry, today=today)
    assert is_stale(entry, today=date(2026, 12, 14))


def test_unparseable_verified_at_is_stale() -> None:
    assert is_stale(_entry(verified_at="garbage"), today=date(2026, 12, 13))


def test_stale_entries_lists_ids_sorted() -> None:
    entries = [
        _entry(id="fresh", verified_at="2026-12-01"),
        _entry(id="old-b", verified_at="2025-01-01"),
        _entry(id="old-a", verified_at="2025-01-01"),
    ]
    assert stale_entries(entries, today=date(2026, 12, 13)) == ["old-a", "old-b"]
