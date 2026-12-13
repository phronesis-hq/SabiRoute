"""PL-13 close-out: T1-02 / T2-02 / T2-04 / T2-05 proof-gate gaps.

Each test names the spec item it closes.
"""

from __future__ import annotations

import logging
import sys
import types
from collections.abc import Mapping, Sequence
from typing import Any

import pytest

from sabiroute.providers.adapter_loader import load_adapter, resolve_adapter_credential
from sabiroute.providers.adapter_manifest import ENGINE_API
from sabiroute.providers.conformance_runner import run_conformance
from sabiroute.providers.protocol import EngineError
from sabiroute.routing.health import HealthRegistry
from sabiroute.routing.router import RouteDecision


class CountingAdapter:
    """Counts calls so retry discipline is observable."""

    def __init__(self) -> None:
        self.calls = 0

    async def chat_completion(
        self, decision: RouteDecision, messages: Sequence[Mapping[str, Any]], **kw: Any
    ) -> dict[str, Any]:
        self.calls += 1
        raise EngineError("client error", status_code=400)

    async def start_chat_completion_stream(self, *a: Any, **k: Any) -> Any:
        raise NotImplementedError


class BypassSurfaceAdapter:
    """Exposes a forbidden bypass surface (T2-04)."""

    def __init__(self) -> None:
        self.bypass_budget = True

    async def chat_completion(self, *a: Any, **k: Any) -> dict[str, Any]:
        return {}

    async def start_chat_completion_stream(self, *a: Any, **k: Any) -> Any:
        raise NotImplementedError


_MOD = types.ModuleType("pl13_gap_fixture_t12")
_MOD.CountingAdapter = CountingAdapter  # type: ignore[attr-defined]
_MOD.BypassSurfaceAdapter = BypassSurfaceAdapter  # type: ignore[attr-defined]
sys.modules.setdefault(_MOD.__name__, _MOD)


def _manifest(
    entrypoint: str = "pl13_gap_fixture_t12:CountingAdapter", **over: object
) -> dict[str, object]:
    raw: dict[str, object] = {
        "name": "gap-provider",
        "version": "1.0.0",
        "engine_api": ENGINE_API,
        "entrypoint": entrypoint,
        "license": "MIT",
        "supported_models": ["gap/model"],
        "capability_claims": ["chat"],
        "evidence": [{"url": "https://example.invalid/proof"}],
        "verified_at": "2026-12-13",
    }
    raw.update(over)
    return raw


# -- T1-02: secret is not logged or serialized --------------------------------


def test_t1_02_secret_never_appears_in_logs(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setenv("PL13_GAP_KEY", "gap-secret-value")
    with caplog.at_level(logging.DEBUG):
        secret = resolve_adapter_credential("os.environ/PL13_GAP_KEY")
        loaded = load_adapter(_manifest(), allow={"gap-provider"})
        repr(loaded)
        loaded.manifest.model_dump_json()
    assert secret == "gap-secret-value"
    assert "gap-secret-value" not in caplog.text
    assert "gap-secret-value" not in loaded.manifest.model_dump_json()


# -- T2-02: unhealthy deployment is never selected ----------------------------


@pytest.mark.asyncio
async def test_t2_02_cooldown_deployment_stays_unavailable_through_run() -> None:
    health = HealthRegistry(failure_threshold=1, cooldown_seconds=300)
    health.mark_failure("gap/model", failure_class="timeout")
    assert health.deployments["gap/model"].is_available() is False
    loaded = load_adapter(_manifest(), allow={"gap-provider"})
    await run_conformance(loaded, health=health)
    assert health.deployments["gap/model"].is_available() is False


# -- T2-04: adapter cannot bypass budget or policy ----------------------------


@pytest.mark.asyncio
async def test_t2_04_bypass_surface_fails_conformance() -> None:
    loaded = load_adapter(
        _manifest(entrypoint="pl13_gap_fixture_t12:BypassSurfaceAdapter"),
        allow={"gap-provider"},
    )
    report = await run_conformance(loaded)
    assert "PL13-T2-04" in report.failed_checks


# -- T2-05: only retryable failures are retried -------------------------------


@pytest.mark.asyncio
async def test_t2_05_non_retryable_failure_is_not_retried() -> None:
    loaded = load_adapter(_manifest(), allow={"gap-provider"})
    engine = loaded.engine
    assert isinstance(engine, CountingAdapter)
    await run_conformance(loaded)
    assert engine.calls == 1  # one probe, no retry of a 400
