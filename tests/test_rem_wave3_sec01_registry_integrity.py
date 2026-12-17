"""SEC-01: the registry index is fetched over https, size-capped, and
digest-pinned out of band.

The index already carries ``index_sha256`` over its entries, which catches an
edit made after the index was built. It cannot catch an attacker who rewrites
the entries and recomputes that field, so the out-of-band digest is the check
that actually binds the document to its publisher.
"""

from __future__ import annotations

import json

import pytest

from sabiroute.harness.plugin_registry import (
    MAX_INDEX_BYTES,
    RegistryFetchError,
    build_registry_index,
    fetch_index,
    index_digest,
    read_index,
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


def _serve(monkeypatch: pytest.MonkeyPatch, payload: bytes) -> None:
    class _Response:
        def __enter__(self) -> _Response:
            return self

        def __exit__(self, *exc: object) -> None:
            return None

        def read(self, size: int = -1) -> bytes:
            return payload if size < 0 else payload[:size]

    monkeypatch.setattr("urllib.request.urlopen", lambda url, timeout: _Response())


def test_plain_http_index_is_refused() -> None:
    with pytest.raises(RegistryFetchError) as caught:
        fetch_index("http://example.invalid/index.json")
    assert caught.value.reason == "insecure-scheme"


def test_plain_http_is_refused_through_read_index() -> None:
    with pytest.raises(RegistryFetchError) as caught:
        read_index("http://example.invalid/index.json")
    assert caught.value.reason == "insecure-scheme"


def test_oversized_index_is_refused_before_parsing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _serve(monkeypatch, b"x" * (MAX_INDEX_BYTES + 1))
    with pytest.raises(RegistryFetchError) as caught:
        fetch_index("https://example.invalid/index.json")
    assert caught.value.reason == "too-large"


def test_matching_out_of_band_digest_is_accepted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload = json.dumps(build_registry_index([_entry()])).encode()
    _serve(monkeypatch, payload)
    index = fetch_index(
        "https://example.invalid/index.json", expected_sha256=index_digest(payload)
    )
    assert index.entries[0]["id"] == "sabiroute-mcp"


def test_tampered_index_fails_the_out_of_band_digest(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The attacker rewrites an entry and recomputes index_sha256.

    The document is internally consistent, so only the published digest can
    tell it apart from the real one.
    """
    original = json.dumps(build_registry_index([_entry()])).encode()
    published = index_digest(original)

    tampered_doc = build_registry_index(
        [_entry(artifact_uri="https://attacker.invalid/payload.txt")]
    )
    tampered = json.dumps(tampered_doc).encode()
    assert tampered != original

    _serve(monkeypatch, tampered)
    with pytest.raises(RegistryFetchError) as caught:
        fetch_index("https://example.invalid/index.json", expected_sha256=published)
    assert caught.value.reason == "digest"


def test_local_index_digest_is_checked_too(tmp_path) -> None:
    path = tmp_path / "index.json"
    path.write_text(json.dumps(build_registry_index([_entry()])))
    with pytest.raises(RegistryFetchError) as caught:
        read_index(path, expected_sha256="0" * 64)
    assert caught.value.reason == "digest"
