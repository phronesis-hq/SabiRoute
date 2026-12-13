"""PL13-T4-01..03 + T5-01..02: ecosystem tiers.

T4-01 reference community adapter passes the T2 conformance runner through
the normal ``load_adapter`` path (third-party-style, protocol-only).
T4-02 curated set differs only in hosting provenance. T4-03 verification
import names evidence candidates but can never upgrade an unknown claim.
T5-01 sandbox decision refuses declarations above host evidence.
T5-02 adapter failures record into the existing HealthRegistry cooldown.
"""

from __future__ import annotations

import sys
import types

import pytest

from sabiroute.providers.adapter_ecosystem import (
    AdapterIsolationRefused,
    CuratedAdapter,
    CuratedAdapterSet,
    HostingKind,
    ReferenceCommunityAdapter,
    curated_differences_only_provenance,
    decide_adapter_isolation,
    import_verification_report,
    record_adapter_failure,
    record_adapter_success,
    require_adapter_isolation,
)
from sabiroute.providers.adapter_loader import load_adapter
from sabiroute.providers.adapter_manifest import ENGINE_API
from sabiroute.providers.conformance_runner import run_conformance
from sabiroute.providers.protocol import EngineError
from sabiroute.routing.health import HealthRegistry

_MODULE = types.ModuleType("pl13_reference_adapter")
_MODULE.ReferenceCommunityAdapter = ReferenceCommunityAdapter  # type: ignore[attr-defined]
sys.modules.setdefault(_MODULE.__name__, _MODULE)


def _manifest(**overrides: object) -> dict[str, object]:
    raw: dict[str, object] = {
        "name": "reference-community",
        "version": "1.0.0",
        "engine_api": ENGINE_API,
        "entrypoint": "pl13_reference_adapter:ReferenceCommunityAdapter",
        "license": "MIT",
        "supported_models": ["reference/model"],
        "capability_claims": ["chat", "streaming"],
        "evidence": [{"url": "https://example.invalid/proof"}],
        "verified_at": "2026-12-13",
    }
    raw.update(overrides)
    return raw


# -- T4-01 -------------------------------------------------------------------


async def test_reference_adapter_loads_and_passes_conformance() -> None:
    loaded = load_adapter(_manifest(), allow={"reference-community"})
    assert isinstance(loaded.engine, ReferenceCommunityAdapter)
    report = await run_conformance(loaded)
    assert report.passed, report.failed_checks


async def test_reference_adapter_streaming_shape() -> None:
    loaded = load_adapter(_manifest(), allow={"reference-community"})
    engine = loaded.engine
    from sabiroute.routing.router import RouteDecision

    stream = await engine.start_chat_completion_stream(
        RouteDecision(deployment="reference/model", provider="reference"),
        [{"role": "user", "content": "hi"}],
    )
    frames = [frame async for frame in stream.events()]
    await stream.aclose()
    assert frames and getattr(stream, "closed", False)


# -- T4-02 -------------------------------------------------------------------


def test_curated_set_same_manifest_different_hosting() -> None:
    from sabiroute.providers.adapter_manifest import parse_adapter_manifest

    manifest = parse_adapter_manifest(_manifest())
    a = CuratedAdapter(manifest=manifest, hosting=HostingKind.FIRST_PARTY)
    b = CuratedAdapter(manifest=manifest, hosting=HostingKind.CLOUD_HOSTED)
    assert curated_differences_only_provenance(a, b)
    cur = CuratedAdapterSet(entries=(a,))
    assert cur.get("reference-community") is a
    assert cur.names() == ("reference-community",)


def test_curated_set_different_manifest_not_provenance_only() -> None:
    from sabiroute.providers.adapter_manifest import parse_adapter_manifest

    a = CuratedAdapter(
        manifest=parse_adapter_manifest(_manifest()),
        hosting=HostingKind.FIRST_PARTY,
    )
    b = CuratedAdapter(
        manifest=parse_adapter_manifest(_manifest(version="1.0.1")),
        hosting=HostingKind.CLOUD_HOSTED,
    )
    assert not curated_differences_only_provenance(a, b)


def test_curated_set_duplicate_names_rejected() -> None:
    from sabiroute.providers.adapter_manifest import parse_adapter_manifest

    manifest = parse_adapter_manifest(_manifest())
    a = CuratedAdapter(manifest=manifest, hosting=HostingKind.FIRST_PARTY)
    b = CuratedAdapter(manifest=manifest, hosting=HostingKind.CLOUD_HOSTED)
    with pytest.raises(ValueError, match="duplicate"):
        CuratedAdapterSet(entries=(a, b))


# -- T4-03 -------------------------------------------------------------------


def test_verification_import_names_candidates_but_never_upgrades() -> None:
    from sabiroute.providers.adapter_manifest import parse_adapter_manifest

    manifest = parse_adapter_manifest(_manifest(capability_claims=["vision"]))
    report = {
        "providers": {
            "reference-community": {
                "capabilities": ["vision", "chat"],
                "refs": ["https://example.invalid/report#vision"],
            }
        }
    }
    imp = import_verification_report(report, "reference-community")
    assert imp.evidenced_capabilities == ("vision", "chat")
    # Import alone never upgrades: manifest evidence (T2-01) is the gate.
    assert imp.upgrades_claim(manifest, "vision") is False
    assert imp.upgrades_claim(manifest, "chat") is False


def test_verification_import_unknown_adapter_is_empty() -> None:
    imp = import_verification_report({"providers": {}}, "nope")
    assert imp.evidenced_capabilities == ()
    assert imp.report_refs == ()


def test_verification_import_without_claims_stays_unknown() -> None:
    from sabiroute.providers.adapter_manifest import parse_adapter_manifest

    manifest = parse_adapter_manifest(_manifest(capability_claims=[]))
    imp = import_verification_report(
        {"reference-community": {"capabilities": ["chat"], "refs": ["r"]}},
        "reference-community",
    )
    assert imp.upgrades_claim(manifest, "chat") is False


# -- T5-01 -------------------------------------------------------------------


def test_isolation_decision_allows_within_evidence() -> None:
    d = decide_adapter_isolation("process", detected="sandbox")
    assert d.allowed and d.reason is None


def test_isolation_decision_refuses_above_evidence() -> None:
    d = decide_adapter_isolation(
        "vm", detected="process", evidence=("no container backend",)
    )
    assert not d.allowed
    assert "exceeds" in (d.reason or "")


def test_isolation_decision_unknown_level_refused() -> None:
    d = decide_adapter_isolation("ring0", detected="process")  # type: ignore[arg-type]
    assert not d.allowed


async def test_require_isolation_raises_on_refusal() -> None:
    loaded = load_adapter(_manifest(), allow={"reference-community"})
    decision = decide_adapter_isolation("container", detected="none")
    with pytest.raises(AdapterIsolationRefused):
        require_adapter_isolation(loaded, decision)
    ok = decide_adapter_isolation("none", detected="none")
    require_adapter_isolation(loaded, ok)  # no raise


# -- T5-02 -------------------------------------------------------------------


def test_adapter_timeout_trips_existing_cooldown() -> None:
    health = HealthRegistry(failure_threshold=3, cooldown_seconds=30)
    exc = EngineError("adapter timed out", timed_out=True)
    for _ in range(3):
        cls = record_adapter_failure(health, "reference/model", exc)
    assert cls == "timeout"
    snap = health.snapshot()["reference/model"]
    assert snap["healthy"] is False
    assert snap["last_failure_class"] == "timeout"
    assert health.deployments["reference/model"].is_available() is False


def test_adapter_success_clears_failure_budget() -> None:
    health = HealthRegistry(failure_threshold=3, cooldown_seconds=30)
    exc = EngineError("boom", status_code=500)
    record_adapter_failure(health, "reference/model", exc)
    record_adapter_success(health, "reference/model")
    snap = health.snapshot()["reference/model"]
    assert snap["healthy"] is True
    assert snap["consecutive_failures"] == 0
    assert snap["total_successes"] == 1


def test_adapter_auth_failure_class_recorded() -> None:
    health = HealthRegistry(failure_threshold=5, cooldown_seconds=30)
    cls = record_adapter_failure(
        health, "reference/model", EngineError("nope", status_code=401)
    )
    assert cls == "auth"
    assert health.snapshot()["reference/model"]["last_failure_class"] == "auth"
