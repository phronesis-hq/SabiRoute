"""PL-11 Tier 5: production hardening.

Proof gates (PL-11 §9):
- PL11-T5-01: stale cache never silently replaces verified index.
- PL11-T5-02: invalid index cannot merge.
- PL11-T5-03: removal process is tested once.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from sabiroute.harness.plugin_registry import (
    RegistryError,
    RegistryFetchError,
    RegistryIndex,
    Revocation,
    apply_revocations,
    build_registry_index,
    load_revocations,
    read_cache,
    read_index_cached,
    refresh_due,
    validate_revocation,
    write_cache,
)
from sabiroute.registry_cli import EXIT_FAIL, EXIT_OK, run_registry_command

CHECKSUM = "a" * 64
NOW = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)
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


def _write_index(path: Path, *entries: dict[str, object]) -> Path:
    path.write_text(json.dumps(build_registry_index(entries)), encoding="utf-8")
    return path


# --- T5-01: offline cache and bounded refresh ---------------------------


def test_fetch_failure_serves_a_fresh_cache(tmp_path: Path) -> None:
    cache = tmp_path / "cache.json"
    write_cache(_index(_entry()), cache, now=NOW - timedelta(hours=1))
    missing = tmp_path / "missing.json"
    result = read_index_cached(missing, cache_path=cache, now=NOW)
    assert result.from_cache is True
    assert result.index.get("sabiroute-mcp")["id"] == "sabiroute-mcp"


def test_stale_cache_is_refused_not_served(tmp_path: Path) -> None:
    cache = tmp_path / "cache.json"
    write_cache(_index(_entry()), cache, now=NOW - timedelta(days=2))
    missing = tmp_path / "missing.json"
    with pytest.raises(RegistryFetchError) as excinfo:
        read_index_cached(
            missing, cache_path=cache, now=NOW, max_age_seconds=3600
        )
    assert excinfo.value.reason == "stale_cache"


def test_successful_fetch_writes_the_cache(tmp_path: Path) -> None:
    source = _write_index(tmp_path / "index.json", _entry())
    cache = tmp_path / "cache.json"
    result = read_index_cached(source, cache_path=cache, now=NOW)
    assert result.from_cache is False
    cached = read_cache(cache)
    assert cached is not None
    assert cached[0].get("sabiroute-mcp")["id"] == "sabiroute-mcp"


def test_bounded_refresh_respects_the_interval(tmp_path: Path) -> None:
    cache = tmp_path / "cache.json"
    write_cache(_index(_entry()), cache, now=NOW - timedelta(minutes=5))
    assert refresh_due(cache, min_interval_seconds=3600, now=NOW) is False
    assert refresh_due(cache, min_interval_seconds=60, now=NOW) is True


# --- T5-02: CI index validation -----------------------------------------


def test_verify_index_accepts_the_committed_index() -> None:
    code = run_registry_command(
        ["verify-index", "--index", str(REPO / "registry" / "index.json")]
    )
    assert code == EXIT_OK


def test_verify_index_rejects_a_tampered_index(tmp_path: Path) -> None:
    document = build_registry_index([_entry()])
    document["entries"][0]["version"] = "9.9.9"
    path = tmp_path / "index.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    assert run_registry_command(["verify-index", "--index", str(path)]) == EXIT_FAIL


def test_ci_workflow_validates_the_index() -> None:
    workflow = (REPO / ".github" / "workflows" / "ci.yml").read_text(
        encoding="utf-8"
    )
    assert "registry verify-index" in workflow
    # SEC-01: CI also checks the out-of-band digest and the signatures.
    assert "--digest registry/index.json.sha256" in workflow
    assert "--public-key registry/keys/sabiroute-registry-2026.pub" in workflow


# --- T5-03: revocation and removal --------------------------------------


def test_revocation_removes_the_entry() -> None:
    index = _index(_entry(), _entry(id="other", name="other"))
    updated, removed = apply_revocations(
        index,
        [Revocation(id="other", reason="superseded", revoked_at="2026-12-14")],
    )
    assert removed == ("other",)
    assert [e["id"] for e in updated.entries] == ["sabiroute-mcp"]


def test_revocation_of_unknown_id_is_refused() -> None:
    with pytest.raises(RegistryError):
        apply_revocations(
            _index(_entry()),
            [Revocation(id="nope", reason="typo", revoked_at="2026-12-14")],
        )


def test_committed_revocation_document_is_valid() -> None:
    records = load_revocations(REPO / "registry" / "revocations.json")
    assert records == ()
    assert run_registry_command(["revocations"]) == EXIT_OK


def test_revocation_document_rejects_unknown_fields() -> None:
    defects = validate_revocation(
        {
            "format": 1,
            "revocations": [
                {
                    "id": "sabiroute-mcp",
                    "reason": "r",
                    "revoked_at": "2026-12-14",
                    "extra": 1,
                }
            ],
        }
    )
    assert any("unknown field" in defect for defect in defects)
