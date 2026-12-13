"""PL13-T1-01..04: explicit fail-closed loading, credentials, fixture execution.

Adapters here are test doubles defined in this module and injected via
``sys.modules`` — no community code, no network. Execution fixtures are
recorded-shaped dicts/SSE frames passed through the loaded engine.
"""

from __future__ import annotations

import sys
import types
from collections.abc import AsyncIterator, Mapping, Sequence
from typing import Any

import pytest

from sabiroute.providers.adapter_loader import (
    AdapterLoadError,
    load_adapter,
    resolve_adapter_credential,
)
from sabiroute.providers.adapter_manifest import ENGINE_API
from sabiroute.providers.base import MissingCredentialError
from sabiroute.providers.protocol import EngineError
from sabiroute.routing.router import RouteDecision


class _RecordedStream:
    def __init__(self, frames: list[bytes]) -> None:
        self._frames = frames
        self.closed = False

    async def events(self) -> AsyncIterator[bytes]:
        for frame in self._frames:
            yield frame

    async def aclose(self) -> None:
        self.closed = True


class GoodAdapter:
    """Fixture engine: recorded non-streaming + streaming behavior."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    async def chat_completion(
        self,
        decision: RouteDecision,
        messages: Sequence[Mapping[str, Any]],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
        extra_headers: Mapping[str, str] | None = None,
        **extra: Any,
    ) -> dict[str, Any]:
        self.calls.append(
            {"deployment": decision.deployment, "messages": [dict(m) for m in messages]}
        )
        return {"choices": [{"message": {"content": "recorded-ok"}}], "usage": {"total_tokens": 3}}

    async def start_chat_completion_stream(
        self,
        decision: RouteDecision,
        messages: Sequence[Mapping[str, Any]],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
        **extra: Any,
    ) -> _RecordedStream:
        return _RecordedStream([b'data: {"delta":1}\n\n', b"data: [DONE]\n\n"])


class SyncAdapter:
    """Wrong shape: synchronous methods must be refused."""

    def chat_completion(self, *a: Any, **k: Any) -> dict[str, Any]:  # noqa: D102
        return {}

    def start_chat_completion_stream(self, *a: Any, **k: Any) -> Any:
        return None


class ExplodingAdapter:
    def __init__(self) -> None:
        raise RuntimeError("boom-construction")


class FailingAdapter(GoodAdapter):
    async def chat_completion(self, *a: Any, **k: Any) -> dict[str, Any]:
        raise EngineError("adapter timed out", timed_out=True)


_MODULE = types.ModuleType("pl13_fixture_adapter")
_MODULE.GoodAdapter = GoodAdapter  # type: ignore[attr-defined]
_MODULE.SyncAdapter = SyncAdapter  # type: ignore[attr-defined]
_MODULE.ExplodingAdapter = ExplodingAdapter  # type: ignore[attr-defined]
_MODULE.FailingAdapter = FailingAdapter  # type: ignore[attr-defined]
_MODULE.not_a_class = 42  # type: ignore[attr-defined]
sys.modules.setdefault(_MODULE.__name__, _MODULE)


def _manifest(**overrides: object) -> dict[str, object]:
    raw: dict[str, object] = {
        "name": "fixture-provider",
        "version": "1.0.0",
        "engine_api": ENGINE_API,
        "entrypoint": "pl13_fixture_adapter:GoodAdapter",
        "license": "MIT",
        "supported_models": ["fixture/model"],
        "capability_claims": ["chat", "streaming"],
        "evidence": [{"url": "https://example.invalid/proof"}],
        "verified_at": "2026-12-13",
    }
    raw.update(overrides)
    return raw


def test_valid_adapter_loads() -> None:
    loaded = load_adapter(_manifest(), allow={"fixture-provider"})
    assert loaded.name == "fixture-provider"
    assert isinstance(loaded.engine, GoodAdapter)
    assert "GoodAdapter" not in repr(loaded)  # provenance only, no engine repr


def test_not_allowlisted_refused_before_import() -> None:
    with pytest.raises(AdapterLoadError, match="allowlist"):
        load_adapter(_manifest(entrypoint="definitely_missing_module_xyz:Nope"), allow=set())


def test_invalid_manifest_fails_closed() -> None:
    from sabiroute.providers.adapter_manifest import AdapterManifestError

    raw = _manifest()
    raw["unexpected"] = True
    with pytest.raises(AdapterManifestError):
        load_adapter(raw, allow={"fixture-provider"})


def test_unimportable_entrypoint_fails() -> None:
    with pytest.raises(AdapterLoadError, match="not importable"):
        load_adapter(
            _manifest(entrypoint="definitely_missing_module_xyz:Nope"),
            allow={"fixture-provider"},
        )


def test_non_class_entrypoint_fails() -> None:
    with pytest.raises(AdapterLoadError, match="not a class"):
        load_adapter(
            _manifest(entrypoint="pl13_fixture_adapter:not_a_class"),
            allow={"fixture-provider"},
        )


def test_sync_adapter_fails_protocol_check() -> None:
    with pytest.raises(AdapterLoadError, match="EngineClient"):
        load_adapter(
            _manifest(entrypoint="pl13_fixture_adapter:SyncAdapter"),
            allow={"fixture-provider"},
        )


def test_exploding_constructor_fails_with_cause() -> None:
    with pytest.raises(AdapterLoadError, match="construction failed") as ei:
        load_adapter(
            _manifest(entrypoint="pl13_fixture_adapter:ExplodingAdapter"),
            allow={"fixture-provider"},
        )
    assert isinstance(ei.value.__cause__, RuntimeError)


def test_credential_resolves_from_env_only(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PL13_FIXTURE_KEY", "fixture-secret-value")
    assert resolve_adapter_credential("os.environ/PL13_FIXTURE_KEY") == "fixture-secret-value"
    assert resolve_adapter_credential(None) is None


def test_literal_credential_rejected() -> None:
    with pytest.raises(AdapterLoadError, match="never a literal"):
        resolve_adapter_credential("sk-literal-secret")


def test_missing_env_credential_is_missing_not_provider_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("PL13_FIXTURE_KEY_MISSING", raising=False)
    with pytest.raises(MissingCredentialError):
        resolve_adapter_credential("os.environ/PL13_FIXTURE_KEY_MISSING")


def test_credential_never_in_handle_repr_or_manifest(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PL13_FIXTURE_KEY", "fixture-secret-value")
    secret = resolve_adapter_credential("os.environ/PL13_FIXTURE_KEY")
    loaded = load_adapter(_manifest(), allow={"fixture-provider"})
    assert secret not in repr(loaded)
    assert secret not in repr(loaded.manifest)


def _decision() -> RouteDecision:
    return RouteDecision(deployment="fixture/model", provider="fixture", reason="t1-fixture")


@pytest.mark.asyncio
async def test_nonstreaming_recorded_fixture_execution() -> None:
    loaded = load_adapter(_manifest(), allow={"fixture-provider"})
    body = await loaded.engine.chat_completion(_decision(), [{"role": "user", "content": "hi"}])
    assert body["choices"][0]["message"]["content"] == "recorded-ok"


@pytest.mark.asyncio
async def test_streaming_recorded_fixture_execution() -> None:
    loaded = load_adapter(_manifest(), allow={"fixture-provider"})
    stream = await loaded.engine.start_chat_completion_stream(
        _decision(), [{"role": "user", "content": "hi"}]
    )
    frames = [frame async for frame in stream.events()]
    await stream.aclose()
    assert frames == [b'data: {"delta":1}\n\n', b"data: [DONE]\n\n"]


@pytest.mark.asyncio
async def test_engine_error_propagates_as_engine_error() -> None:
    loaded = load_adapter(
        _manifest(entrypoint="pl13_fixture_adapter:FailingAdapter"),
        allow={"fixture-provider"},
    )
    with pytest.raises(EngineError) as ei:
        await loaded.engine.chat_completion(_decision(), [])
    assert ei.value.timed_out is True
