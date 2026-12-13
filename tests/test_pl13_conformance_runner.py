"""PL13-T2-01..05: conformance runner checks against fixture adapters."""

from __future__ import annotations

import sys
import types
from collections.abc import Mapping, Sequence
from typing import Any

import pytest

from sabiroute.providers.adapter_loader import load_adapter
from sabiroute.providers.adapter_manifest import ENGINE_API
from sabiroute.providers.conformance_runner import (
    error_class_for,
    is_retryable,
    run_conformance,
)
from sabiroute.providers.protocol import EngineError
from sabiroute.routing.health import HealthRegistry
from sabiroute.routing.router import RouteDecision


class GoodAdapter:
    async def chat_completion(
        self, decision: RouteDecision, messages: Sequence[Mapping[str, Any]], **kw: Any
    ) -> dict[str, Any]:
        return {"choices": [{"message": {"content": "ok"}}]}

    async def start_chat_completion_stream(self, *a: Any, **k: Any) -> Any:
        raise NotImplementedError


class AuthFailAdapter(GoodAdapter):
    async def chat_completion(self, *a: Any, **k: Any) -> dict[str, Any]:
        raise EngineError("bad key", status_code=401)


class PolicySurfaceAdapter(GoodAdapter):
    def __init__(self) -> None:
        self.route = "prefer-me"  # forbidden public surface (T2-04)


_MODULE = types.ModuleType("pl13_t2_fixture")
_MODULE.GoodAdapter = GoodAdapter  # type: ignore[attr-defined]
_MODULE.AuthFailAdapter = AuthFailAdapter  # type: ignore[attr-defined]
_MODULE.PolicySurfaceAdapter = PolicySurfaceAdapter  # type: ignore[attr-defined]
sys.modules.setdefault(_MODULE.__name__, _MODULE)


def _manifest(entrypoint: str, **over: object) -> dict[str, object]:
    raw: dict[str, object] = {
        "name": "fixture-provider",
        "version": "1.0.0",
        "engine_api": ENGINE_API,
        "entrypoint": entrypoint,
        "license": "MIT",
        "supported_models": ["fixture/model"],
        "capability_claims": ["chat"],
        "evidence": [{"url": "https://example.invalid/proof"}],
        "verified_at": "2026-12-13",
    }
    raw.update(over)
    return raw


def _loaded(entrypoint: str, **over: object) -> Any:
    return load_adapter(_manifest(entrypoint, **over), allow={"fixture-provider"})


@pytest.mark.asyncio
async def test_good_adapter_passes_all_checks() -> None:
    report = await run_conformance(_loaded("pl13_t2_fixture:GoodAdapter"))
    assert report.passed, report.failed_checks
    assert [r.check_id for r in report.results] == [
        "PL13-T2-01",
        "PL13-T2-02",
        "PL13-T2-03",
        "PL13-T2-04",
        "PL13-T2-05",
    ]


@pytest.mark.asyncio
async def test_claims_without_evidence_fail_t2_01() -> None:
    loaded = _loaded("pl13_t2_fixture:GoodAdapter", evidence=[])
    report = await run_conformance(loaded)
    assert "PL13-T2-01" in report.failed_checks
    assert not report.passed


@pytest.mark.asyncio
async def test_health_availability_unchanged_by_run() -> None:
    health = HealthRegistry()
    health.mark_failure("fixture/model")
    before = health.deployments["fixture/model"].is_available()
    await run_conformance(_loaded("pl13_t2_fixture:GoodAdapter"), health=health)
    assert health.deployments["fixture/model"].is_available() == before


@pytest.mark.asyncio
async def test_auth_error_maps_and_is_retryable_per_gateway_policy() -> None:
    report = await run_conformance(_loaded("pl13_t2_fixture:AuthFailAdapter"))
    by_id = {r.check_id: r for r in report.results}
    assert by_id["PL13-T2-03"].passed and "auth" in by_id["PL13-T2-03"].detail
    assert by_id["PL13-T2-05"].passed and "retryable=True" in by_id["PL13-T2-05"].detail


@pytest.mark.asyncio
async def test_policy_surface_adapter_fails_t2_04() -> None:
    report = await run_conformance(_loaded("pl13_t2_fixture:PolicySurfaceAdapter"))
    assert "PL13-T2-04" in report.failed_checks


@pytest.mark.parametrize(
    ("kwargs", "expected_class", "retryable"),
    [
        ({"timed_out": True}, "timeout", True),
        ({}, "transport", True),
        ({"status_code": 401}, "auth", True),
        ({"status_code": 403}, "auth", True),
        ({"status_code": 429}, "rate_limit", True),
        ({"status_code": 503}, "server", True),
        ({"status_code": 400}, "client", False),
        ({"status_code": 404}, "client", False),
    ],
)
def test_error_mapping_and_retry_table(
    kwargs: dict[str, Any], expected_class: str, retryable: bool
) -> None:
    exc = EngineError("x", **kwargs)
    assert error_class_for(exc).value == expected_class
    assert is_retryable(exc) is retryable
