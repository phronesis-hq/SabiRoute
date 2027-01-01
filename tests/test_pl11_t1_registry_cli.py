"""PL-11 Tier 1: static index read/fetch, query, verify, stale disclosure.

Proof gates (PL-11 §5):
- PL11-T1-01: offline fixture and network-failure behaviour pass.
- PL11-T1-02: CLI output is stable and machine-readable.
- PL11-T1-03: valid and tampered artifacts behave differently.
- PL11-T1-04: expired verification is disclosed, never silently repointed.
"""

from __future__ import annotations

import hashlib
import json
import urllib.error
from pathlib import Path

import pytest

from sabiroute.harness.plugin_registry import (
    RegistryError,
    RegistryFetchError,
    build_registry_index,
    fetch_index,
    load_index,
    query_entries,
    read_index,
    render_registry_index,
    verify_artifact,
)
from sabiroute.registry_cli import (
    EXIT_FAIL,
    EXIT_OK,
    EXIT_REFUSED,
    EXIT_USAGE,
    run_registry_command,
)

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


def _write_index(tmp_path: Path, entries: list[dict]) -> Path:
    path = tmp_path / "index.json"
    path.write_text(render_registry_index(build_registry_index(entries)), encoding="utf-8")
    return path


# --- PL11-T1-01: read / fetch -------------------------------------------


def test_offline_fixture_loads(tmp_path: Path) -> None:
    path = _write_index(tmp_path, [_entry()])
    index = load_index(path)
    assert index.source == str(path)
    assert index.get("sabiroute-mcp")["version"] == "1.0.0"


def test_read_index_dispatches_file(tmp_path: Path) -> None:
    path = _write_index(tmp_path, [_entry()])
    assert read_index(path).entries[0]["id"] == "sabiroute-mcp"


def test_read_index_dispatches_http(monkeypatch: pytest.MonkeyPatch) -> None:
    doc = build_registry_index([_entry()])
    payload = json.dumps(doc).encode()

    class _Response:
        def __enter__(self) -> _Response:
            return self

        def __exit__(self, *exc: object) -> None:
            return None

        def read(self, size: int = -1) -> bytes:
            return payload

    monkeypatch.setattr(
        "sabiroute.harness.plugin_registry.fetch_validated_url", lambda url, timeout: _Response()
    )
    index = read_index("https://example.invalid/index.json")
    assert index.source == "https://example.invalid/index.json"
    assert index.entries[0]["id"] == "sabiroute-mcp"


def test_network_failure_is_classified(monkeypatch: pytest.MonkeyPatch) -> None:
    def _boom(url: str, timeout: float) -> None:
        raise urllib.error.URLError("dns failure")

    monkeypatch.setattr(
        "sabiroute.harness.plugin_registry.fetch_validated_url", _boom
    )
    with pytest.raises(RegistryFetchError) as exc:
        fetch_index("https://example.invalid/index.json")
    assert exc.value.reason == "network"


def test_http_failure_is_classified(monkeypatch: pytest.MonkeyPatch) -> None:
    def _boom(url: str, timeout: float) -> None:
        raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)

    monkeypatch.setattr(
        "sabiroute.harness.plugin_registry.fetch_validated_url", _boom
    )
    with pytest.raises(RegistryFetchError) as exc:
        fetch_index("https://example.invalid/index.json")
    assert exc.value.reason == "http"


def test_timeout_is_classified(monkeypatch: pytest.MonkeyPatch) -> None:
    def _boom(url: str, timeout: float) -> None:
        raise TimeoutError("slow")

    monkeypatch.setattr(
        "sabiroute.harness.plugin_registry.fetch_validated_url", _boom
    )
    with pytest.raises(RegistryFetchError) as exc:
        fetch_index("https://example.invalid/index.json")
    assert exc.value.reason == "timeout"


def test_bad_json_is_classified(monkeypatch: pytest.MonkeyPatch) -> None:
    class _Response:
        def __enter__(self) -> _Response:
            return self

        def __exit__(self, *exc: object) -> None:
            return None

        def read(self, size: int = -1) -> bytes:
            return b"{not json"

    monkeypatch.setattr(
        "sabiroute.harness.plugin_registry.fetch_validated_url", lambda url, timeout: _Response()
    )
    with pytest.raises(RegistryFetchError) as exc:
        fetch_index("https://example.invalid/index.json")
    assert exc.value.reason == "parse"


def test_missing_file_is_classified(tmp_path: Path) -> None:
    with pytest.raises(RegistryFetchError) as exc:
        load_index(tmp_path / "absent.json")
    assert exc.value.reason == "network"


def test_invalid_index_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "index.json"
    path.write_text(json.dumps({"format": 1, "entries": [], "index_sha256": "x"}))
    with pytest.raises(RegistryError):
        load_index(path)


# --- PL11-T1-02: query ------------------------------------------------


def test_query_by_id_name_category() -> None:
    entries = [
        _entry(id="a", name="Alpha", category="agent-client"),
        _entry(id="b", name="Beta", category="observability"),
    ]
    assert [e["id"] for e in query_entries(entries, id="b")] == ["b"]
    assert [e["id"] for e in query_entries(entries, name="Alpha")] == ["a"]
    assert [e["id"] for e in query_entries(entries, category="observability")] == ["b"]
    assert [e["id"] for e in query_entries(entries)] == ["a", "b"]


def test_cli_list_text_is_stable(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = _write_index(tmp_path, [_entry()])
    assert run_registry_command(["list", "--index", str(path)]) == EXIT_OK
    out = capsys.readouterr().out
    assert out.splitlines()[0] == "sabiroute-mcp 1.0.0 plugin agent-client stale=no"


def test_cli_list_json_is_machine_readable(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = _write_index(tmp_path, [_entry()])
    assert run_registry_command(["list", "--json", "--index", str(path)]) == EXIT_OK
    payload = json.loads(capsys.readouterr().out)
    assert payload["entries"][0]["id"] == "sabiroute-mcp"
    assert payload["defects"] == []


def test_cli_get_text_and_json(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = _write_index(tmp_path, [_entry()])
    assert run_registry_command(["get", "sabiroute-mcp", "--index", str(path)]) == EXIT_OK
    assert "id: sabiroute-mcp" in capsys.readouterr().out
    assert (
        run_registry_command(
            ["get", "sabiroute-mcp", "--json", "--index", str(path)]
        )
        == EXIT_OK
    )
    assert json.loads(capsys.readouterr().out)["version"] == "1.0.0"


def test_cli_get_unknown_id_refuses(tmp_path: Path) -> None:
    path = _write_index(tmp_path, [_entry()])
    assert run_registry_command(["get", "nope", "--index", str(path)]) == EXIT_REFUSED


def test_cli_usage_errors() -> None:
    assert run_registry_command([]) == EXIT_USAGE
    assert run_registry_command(["bogus"]) == EXIT_USAGE
    assert run_registry_command(["get"]) == EXIT_USAGE


# --- PL11-T1-03: verify -----------------------------------------------


def test_verify_valid_artifact(tmp_path: Path) -> None:
    artifact = tmp_path / "artifact.txt"
    artifact.write_bytes(b"hello")
    entry = _entry(checksum_sha256=hashlib.sha256(b"hello").hexdigest())
    assert verify_artifact(entry, artifact).ok


def test_verify_tampered_artifact(tmp_path: Path) -> None:
    artifact = tmp_path / "artifact.txt"
    artifact.write_bytes(b"tampered")
    result = verify_artifact(_entry(), artifact)
    assert not result.ok
    assert "checksum mismatch" in result.reasons[0]


def test_verify_missing_artifact(tmp_path: Path) -> None:
    result = verify_artifact(_entry(), tmp_path / "absent")
    assert not result.ok
    assert "cannot read artifact" in result.reasons[0]


def test_cli_verify_exit_codes(tmp_path: Path) -> None:
    artifact = tmp_path / "artifact.txt"
    artifact.write_bytes(b"hello")
    path = _write_index(
        tmp_path, [_entry(checksum_sha256=hashlib.sha256(b"hello").hexdigest())]
    )
    assert (
        run_registry_command(
            ["verify", "sabiroute-mcp", "--artifact-path", str(artifact), "--index", str(path)]
        )
        == EXIT_OK
    )
    artifact.write_bytes(b"tampered")
    assert (
        run_registry_command(
            ["verify", "sabiroute-mcp", "--artifact-path", str(artifact), "--index", str(path)]
        )
        == EXIT_FAIL
    )


def test_cli_verify_requires_artifact_path(tmp_path: Path) -> None:
    path = _write_index(tmp_path, [_entry()])
    assert run_registry_command(["verify", "sabiroute-mcp", "--index", str(path)]) == EXIT_USAGE


# --- PL11-T1-04: stale disclosure -------------------------------------


def test_cli_list_discloses_stale(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = _write_index(tmp_path, [_entry(verified_at="2020-01-01")])
    assert run_registry_command(["list", "--index", str(path)]) == EXIT_OK
    out = capsys.readouterr().out
    assert "stale=yes" in out
    assert "stale: sabiroute-mcp" in out


def test_cli_get_discloses_stale(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = _write_index(tmp_path, [_entry(verified_at="2020-01-01")])
    assert run_registry_command(["get", "sabiroute-mcp", "--index", str(path)]) == EXIT_OK
    assert "stale: yes" in capsys.readouterr().out
