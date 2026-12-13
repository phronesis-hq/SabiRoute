"""PL-13 close-out: T5-01 / T5-03 proof-gate gaps.

T5-01 gains an execution gate (refusal happens before the adapter is
touched); T5-03 gains the dependency-audit half of the supply-chain gate.
"""

from __future__ import annotations

import sys
import types
from collections.abc import Mapping, Sequence
from typing import Any

import pytest

from sabiroute.providers.adapter_ecosystem import (
    AdapterIsolationRefused,
    decide_adapter_isolation,
    run_conformance_isolated,
)
from sabiroute.providers.adapter_loader import load_adapter
from sabiroute.providers.adapter_manifest import ENGINE_API
from sabiroute.providers.adapter_pack import audit_pack_dependencies
from sabiroute.providers.protocol import EngineError
from sabiroute.routing.router import RouteDecision


class CountingAdapter:
    """Counts calls so pre-execution refusal is observable."""

    def __init__(self) -> None:
        self.calls = 0

    async def chat_completion(
        self, decision: RouteDecision, messages: Sequence[Mapping[str, Any]], **kw: Any
    ) -> dict[str, Any]:
        self.calls += 1
        raise EngineError("client error", status_code=400)

    async def start_chat_completion_stream(self, *a: Any, **k: Any) -> Any:
        raise NotImplementedError


_MOD = types.ModuleType("pl13_gap_fixture_t5")
_MOD.CountingAdapter = CountingAdapter  # type: ignore[attr-defined]
sys.modules.setdefault(_MOD.__name__, _MOD)


def _manifest(**over: object) -> dict[str, object]:
    raw: dict[str, object] = {
        "name": "gap-provider",
        "version": "1.0.0",
        "engine_api": ENGINE_API,
        "entrypoint": "pl13_gap_fixture_t5:CountingAdapter",
        "license": "MIT",
        "supported_models": ["gap/model"],
        "capability_claims": ["chat"],
        "evidence": [{"url": "https://example.invalid/proof"}],
        "verified_at": "2026-12-13",
    }
    raw.update(over)
    return raw


# -- T5-01: sandbox decision refuses, never downgrades ------------------------


@pytest.mark.asyncio
async def test_t5_01_isolated_run_refuses_before_execution() -> None:
    loaded = load_adapter(_manifest(), allow={"gap-provider"})
    engine = loaded.engine
    assert isinstance(engine, CountingAdapter)
    refused = decide_adapter_isolation("container", detected="none")
    with pytest.raises(AdapterIsolationRefused):
        await run_conformance_isolated(loaded, refused)
    assert engine.calls == 0  # refused before any execution


@pytest.mark.asyncio
async def test_t5_01_isolated_run_allows_within_evidence() -> None:
    loaded = load_adapter(_manifest(), allow={"gap-provider"})
    allowed = decide_adapter_isolation("process", detected="sandbox")
    report = await run_conformance_isolated(loaded, allowed)
    assert report.adapter_name == "gap-provider"


# -- T5-03: dependency audit --------------------------------------------------


def test_t5_03_dependency_audit_rejects_undeclared_dependency() -> None:
    assert audit_pack_dependencies(()) == ()
    assert audit_pack_dependencies(("requests",)) == ("requests",)
    assert audit_pack_dependencies(("httpx",), allowed=frozenset({"httpx"})) == ()
