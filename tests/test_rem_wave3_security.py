"""Remediation Wave 3: SEC-01..SEC-05 close-out.

One test group per finding, each asserting the *refusal* rather than the
happy path:

- SEC-01: a tampered index is refused, http is refused, an oversized body
  is refused, and a signature that does not cover the entry is refused.
- SEC-02: a forced exception never puts its text in an admin response body.
- SEC-03: the full export guard runs at the export seam, not just the
  credential-shape check.
- SEC-04: a provider ``api_base`` is scheme/host validated at config load.
- SEC-05: the SabiChat window is a shared Redis counter when Redis is
  configured, and the per-process fallback is disclosed.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from sabiroute.api.chat import (
    CHAT_LIMIT_PER_MINUTE,
    FixedWindowLimiter,
    RedisFixedWindowLimiter,
    SabiChatService,
)
from sabiroute.config.models import LiteLLMParams, validate_provider_base_url
from sabiroute.harness.plugin_registry import (
    MAX_INDEX_BYTES,
    RegistryError,
    RegistryFetchError,
    RegistryIndex,
    build_registry_index,
    fetch_index,
    read_index,
    render_index_digest,
    sign_entry,
    validate_registry_entry,
    verify_entry_signature,
    verify_index_digest,
    verify_index_signatures,
)
from sabiroute.monitoring.decision_replay import replay_decision
from sabiroute.monitoring.export_guard import is_clean, violations
from sabiroute.monitoring.otel import _attributes
from sabiroute.registry_cli import EXIT_FAIL, EXIT_OK, run_registry_command

REPO = Path(__file__).resolve().parents[1]
CHECKSUM = "a" * 64


def _entry(**overrides: object) -> dict[str, Any]:
    base: dict[str, Any] = {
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


# --- SEC-01: registry integrity -----------------------------------------


def test_tampered_index_is_refused_by_verify_index(tmp_path: Path) -> None:
    """The acceptance test: edit an entry, leave the digest, expect exit 1."""
    document = build_registry_index([_entry()])
    document["entries"][0]["checksum_sha256"] = "b" * 64
    path = tmp_path / "index.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    assert run_registry_command(["verify-index", "--index", str(path)]) == EXIT_FAIL


def test_tampered_index_is_refused_against_the_out_of_band_digest(
    tmp_path: Path,
) -> None:
    """A tamperer who also rewrites ``index_sha256`` still fails the digest."""
    document = build_registry_index([_entry()])
    digest_path = tmp_path / "index.json.sha256"
    digest_path.write_text(
        render_index_digest(RegistryIndex(document=document, source="test")),
        encoding="utf-8",
    )
    document["entries"][0]["version"] = "9.9.9"
    document["index_sha256"] = build_registry_index(document["entries"])[
        "index_sha256"
    ]
    path = tmp_path / "index.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(RegistryError, match="index digest mismatch"):
        read_index(path, digest_source=digest_path)


def test_committed_index_matches_its_published_digest() -> None:
    index = read_index(
        REPO / "registry" / "index.json",
        digest_source=REPO / "registry" / "index.json.sha256",
    )
    # Wave 2 moved the sabiroute-mcp placeholder to registry/fixtures/entries,
    # so the published index carries the two real entries.
    assert len(index.entries) == 2
    assert all(entry.get("signature") for entry in index.entries)


def test_http_index_url_is_refused() -> None:
    with pytest.raises(RegistryFetchError, match="https") as caught:
        fetch_index("http://example.invalid/index.json")
    assert caught.value.reason == "insecure"


def test_oversized_index_body_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    """An unbounded read is the defect; the cap is the fix."""

    class _Response:
        headers: dict[str, str] = {}

        def read(self, size: int = -1) -> bytes:
            return b"x" * (MAX_INDEX_BYTES + 1)

        def __enter__(self) -> _Response:
            return self

        def __exit__(self, *exc: object) -> None:
            return None

    monkeypatch.setattr(
        "sabiroute.harness.plugin_registry.fetch_validated_url",
        lambda *a, **k: _Response(),
    )
    with pytest.raises(RegistryFetchError) as caught:
        fetch_index("https://example.invalid/index.json")
    assert caught.value.reason == "too_large"


def test_declared_oversized_content_length_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _Response:
        headers = {"Content-Length": str(MAX_INDEX_BYTES + 1)}

        def read(self, size: int = -1) -> bytes:
            return b"{}"

        def __enter__(self) -> _Response:
            return self

        def __exit__(self, *exc: object) -> None:
            return None

    monkeypatch.setattr(
        "sabiroute.harness.plugin_registry.fetch_validated_url",
        lambda *a, **k: _Response(),
    )
    with pytest.raises(RegistryFetchError) as caught:
        fetch_index("https://example.invalid/index.json")
    assert caught.value.reason == "too_large"


def test_signed_entry_verifies_and_a_changed_field_does_not() -> None:
    key = Ed25519PrivateKey.generate()
    signed = sign_entry(_entry(), private_key=key)
    assert validate_registry_entry(signed) == []
    assert verify_entry_signature(signed, public_key=key.public_key()).ok
    tampered = dict(signed, checksum_sha256="c" * 64)
    result = verify_entry_signature(tampered, public_key=key.public_key())
    assert not result.ok
    assert "does not verify" in result.reasons[0]


def test_unsigned_entry_is_refused_when_a_key_is_supplied() -> None:
    key = Ed25519PrivateKey.generate()
    result = verify_entry_signature(_entry(), public_key=key.public_key())
    assert not result.ok
    assert result.reasons == ("entry is unsigned",)


def test_committed_entries_verify_against_the_published_public_key() -> None:
    from sabiroute.harness.plugin_registry import load_public_key

    index = read_index(REPO / "registry" / "index.json")
    key = load_public_key(REPO / "registry" / "keys" / "sabiroute-registry-2026.pub")
    result = verify_index_signatures(index, public_key=key)
    assert result.ok, result.reasons


def test_verify_index_with_public_key_accepts_the_committed_index() -> None:
    code = run_registry_command(
        [
            "verify-index",
            "--index",
            str(REPO / "registry" / "index.json"),
            "--digest",
            str(REPO / "registry" / "index.json.sha256"),
            "--public-key",
            str(REPO / "registry" / "keys" / "sabiroute-registry-2026.pub"),
        ]
    )
    assert code == EXIT_OK


def test_verify_index_with_public_key_refuses_a_tampered_entry(
    tmp_path: Path,
) -> None:
    from cryptography.hazmat.primitives import serialization

    key = Ed25519PrivateKey.generate()
    signed = sign_entry(_entry(), private_key=key)
    document = build_registry_index([signed])
    document["entries"][0]["version"] = "2.0.0"
    document["index_sha256"] = build_registry_index(document["entries"])[
        "index_sha256"
    ]
    path = tmp_path / "index.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    pub = tmp_path / "key.pub"
    pub.write_bytes(
        key.public_key().public_bytes(
            serialization.Encoding.PEM,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
    )
    assert (
        run_registry_command(
            ["verify-index", "--index", str(path), "--public-key", str(pub)]
        )
        == EXIT_FAIL
    )


def test_digest_mismatch_is_reported_by_verify_index_digest() -> None:
    index = RegistryIndex(document=build_registry_index([_entry()]), source="test")
    result = verify_index_digest(index, "0" * 64)
    assert result.ok is False
    assert result.reasons


# --- SEC-02: no exception text in admin responses -----------------------


def test_forced_exception_text_never_reaches_the_admin_body() -> None:
    """The typed-code pattern: the message is fixed, the code is the signal."""
    from sabiroute.api.admin import _key_store_unavailable

    exc = _key_store_unavailable()
    body = json.dumps(exc.detail)
    assert "postgresql://" not in body
    assert "Traceback" not in body
    assert exc.detail["error"]["type"] == "key_store_unavailable"


def test_forced_store_exception_never_reaches_the_admin_body() -> None:
    """A store that raises a DSN-bearing error must not echo it to the client."""
    import asyncio
    from types import SimpleNamespace

    from fastapi import HTTPException

    from sabiroute.api import admin as admin_module

    secret = "postgresql://user:hunter2@db.internal:5432/sabiroute"

    class _RaisingExecutor:
        async def run(self, func: Any, *args: Any, **kwargs: Any) -> Any:
            raise RuntimeError(secret)

    store = SimpleNamespace(get=lambda _key_id: SimpleNamespace(lineage_id="l-1"))
    state = SimpleNamespace(key_store=store, store_executor=_RaisingExecutor())
    request = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(gateway=state)), headers={}
    )
    with pytest.raises(HTTPException) as caught:
        asyncio.run(
            admin_module.reconcile_client_lineage("key-1", request)
        )
    body = json.dumps(caught.value.detail)
    assert secret not in body
    assert "hunter2" not in body
    assert caught.value.status_code == 503


def test_admin_and_completions_carry_no_exception_text() -> None:
    """Every SEC-02 site returns a fixed message plus a typed code.

    ``str(exc)`` may still appear as a *control token* comparison (the
    ``key_not_found`` branch); what must never appear is exception text in
    a response body, so the patterns checked are the body positions.
    """
    leak_patterns = (
        '"message": str(exc)',
        "detail=str(exc)",
        "_error_response(400, str(exc)",
        "detail = str(exc)",
    )
    for name in ("admin.py", "completions.py"):
        source = (REPO / "src" / "sabiroute" / "api" / name).read_text(
            encoding="utf-8"
        )
        for pattern in leak_patterns:
            assert pattern not in source, f"{name}: {pattern}"


# --- SEC-03: the full export guard runs at the seam ---------------------


def test_export_guard_refuses_a_forbidden_field_name() -> None:
    assert not is_clean({"sabiroute.content": "hello"})
    assert violations({"sabiroute.content": "hello"}) == ("forbidden field: content",)


def test_otel_attributes_drop_a_forbidden_field_and_a_secret_value() -> None:
    attributes = _attributes(
        {
            "request_id": "req-1",
            "deployment": "sk-abcdefghijklmnop",
            "content": "the user's prompt",
        }
    )
    assert "sabiroute.deployment" not in attributes
    assert "sabiroute.content" not in attributes
    assert attributes["sabiroute.request_id"] == "req-1"


def test_decision_replay_drops_a_secret_shaped_field() -> None:
    replay = replay_decision(
        {
            "request_id": "req-1",
            "deployment": "sk-abcdefghijklmnop",
            "selection_reason": "cheapest",
        }
    )
    assert replay["deployment"] is None
    assert replay["selection_reason"] == "cheapest"


# --- SEC-04: provider base_url validation -------------------------------


@pytest.mark.parametrize(
    "url",
    [
        "http://169.254.169.254/latest/meta-data/",
        "http://metadata.google.internal/computeMetadata/v1/",
        "http://[fe80::1]/v1",
        "http://[::ffff:169.254.169.254]/v1",
        "http://0.0.0.0:4000",
        "file:///etc/passwd",
        "ftp://example.com/v1",
        "gopher://example.com/",
        "example.com:4000",
        "http://example.com/v1",
    ],
)
def test_unsafe_provider_base_url_is_refused(url: str) -> None:
    with pytest.raises(ValueError):
        validate_provider_base_url(url)


@pytest.mark.parametrize(
    "url",
    [
        "https://api.example.com/v1",
        "http://127.0.0.1:4000",
        "http://localhost:4000",
        "http://[::1]:4000",
    ],
)
def test_safe_provider_base_url_is_accepted(url: str) -> None:
    assert validate_provider_base_url(url) == url


def test_config_load_refuses_a_metadata_api_base() -> None:
    with pytest.raises(ValueError, match="link-local or a metadata endpoint"):
        LiteLLMParams(model="openai/gpt", api_base="http://169.254.169.254/v1")


def test_config_load_refuses_cleartext_to_a_public_host() -> None:
    with pytest.raises(ValueError, match="plain http to a public host"):
        LiteLLMParams(model="openai/gpt", api_base="http://api.example.com/v1")


def test_config_load_allows_cleartext_to_an_internal_service() -> None:
    """A Compose service name or a private address is the operator's network."""
    for url in ("http://litellm:4000", "http://10.0.0.5:4000", "http://[fd00::1]:4000"):
        assert LiteLLMParams(model="openai/gpt", api_base=url).api_base == url


def test_config_load_accepts_a_loopback_api_base() -> None:
    params = LiteLLMParams(model="openai/gpt", api_base="http://127.0.0.1:4000")
    assert params.api_base == "http://127.0.0.1:4000"


# --- SEC-05: SabiChat rate limiting -------------------------------------


class _FakeRedis:
    """Minimal Redis stand-in: one counter per key, shared across callers.

    Mirrors the limiter's script contract: ``eval(script, 1, key, limit,
    window_ms)`` returns ``[admitted, retry_ms]``.
    """

    def __init__(self) -> None:
        self.counts: dict[str, int] = {}

    async def eval(
        self, script: str, numkeys: int, key: str, limit: int, window_ms: int
    ) -> list[int]:
        self.counts[key] = self.counts.get(key, 0) + 1
        if self.counts[key] > limit:
            return [0, window_ms]
        return [1, 0]


class _BrokenRedis:
    async def eval(self, *args: object) -> list[int]:
        raise ConnectionError("redis is down")


@pytest.mark.asyncio
async def test_redis_limiter_shares_one_counter_across_instances() -> None:
    """Two workers, one Redis: the limit is deployment-wide, not per worker."""
    client = _FakeRedis()
    worker_a = RedisFixedWindowLimiter(client, 2, 60.0)
    worker_b = RedisFixedWindowLimiter(client, 2, 60.0)
    assert await worker_a.check("chat:s1") is None
    assert await worker_b.check("chat:s1") is None
    assert await worker_a.check("chat:s1") is not None
    assert await worker_b.check("chat:s1") is not None


@pytest.mark.asyncio
async def test_redis_limiter_reports_retry_after() -> None:
    limiter = RedisFixedWindowLimiter(_FakeRedis(), 1, 30.0)
    assert await limiter.check("chat:s1") is None
    retry_after = await limiter.check("chat:s1")
    assert retry_after is not None and retry_after > 0


def test_service_uses_redis_when_a_client_is_configured() -> None:
    class _State:
        redis_client = _FakeRedis()

    service = SabiChatService(_State())  # type: ignore[arg-type]
    assert service.limiter_scope == "redis"
    assert isinstance(service.chat_limiter, RedisFixedWindowLimiter)


def test_service_falls_back_to_the_documented_process_limit() -> None:
    class _State:
        redis_client = None

    service = SabiChatService(_State())  # type: ignore[arg-type]
    assert service.limiter_scope == "process"
    assert isinstance(service.chat_limiter, FixedWindowLimiter)
    assert CHAT_LIMIT_PER_MINUTE > 0


@pytest.mark.asyncio
async def test_broken_redis_is_a_503_not_an_admit() -> None:
    from fastapi import HTTPException

    from sabiroute.api.chat import _check_limit

    limiter = RedisFixedWindowLimiter(_BrokenRedis(), 5, 60.0)
    with pytest.raises(HTTPException) as caught:
        await _check_limit(limiter, "chat:s1")
    assert caught.value.status_code == 503
    assert caught.value.detail["error"]["type"] == "rate_limit_unavailable"
