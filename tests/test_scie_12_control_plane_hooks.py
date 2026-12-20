"""SCIE-12 self-host control-plane hook tests (phase 75, Wave E).

Gate 6 scope: interfaces and self-host no-op implementations only. Covers the
six hook protocols and their defaults, the gate-6 boundary static scan, the
read-only admin status route, dependency-injection overrides, gate-9 bucket
separation with estimate vs provider-reported provenance and unknown=None, no
network, determinism, bounded in-memory audit history, and the docs deferral
table.
"""

from __future__ import annotations

import ast
import re
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from sabiroute.context_intelligence.control_plane import (
    AllowAllQuotaMeter,
    AnalyticsSink,
    AuditTrail,
    BoundedAuditTrail,
    ControlPlaneHooks,
    NoOpAnalyticsSink,
    PlatformDefaultsPolicySource,
    PolicySource,
    QuotaDecision,
    QuotaMeter,
    RecoveryNamespace,
    SavingsReportSource,
    SelfHostSavingsReportSource,
    SingleNamespaceRecovery,
)
from sabiroute.context_intelligence.control_plane.api import router as hooks_router
from sabiroute.monitoring.savings_ledger import PriceTable

PACKAGE = Path("src/sabiroute/context_intelligence/control_plane")
DEFERRED_STATUS = (
    "DEFERRED — requires owner/orch-lead amendment of AGENDA §6 and a later explicit decision"
)
DEFERRED_ITEMS = (
    "tenant-level policy",
    "organisation/project policy inheritance",
    "tenant-isolated multi-user recovery storage",
    "verified multi-tenant savings reports",
    "provider/model/workload analytics",
    "usage quotas and retention controls",
    "admin audit trail for tenant operations",
)


def _prices() -> PriceTable:
    return PriceTable.from_mapping(
        {
            "gpt-x": {"input_per_million": "1", "output_per_million": "2", "currency": "USD"},
            "cached-x": {"input_per_million": "2", "output_per_million": "2", "currency": "USD"},
        }
    )


# -- no-op defaults ---------------------------------------------------------


def test_default_registry_wires_all_six_self_host_defaults() -> None:
    hooks = ControlPlaneHooks()
    assert isinstance(hooks.policy_source, PlatformDefaultsPolicySource)
    assert isinstance(hooks.recovery_namespace, SingleNamespaceRecovery)
    assert isinstance(hooks.quota_meter, AllowAllQuotaMeter)
    assert isinstance(hooks.analytics_sink, NoOpAnalyticsSink)
    assert isinstance(hooks.audit_trail, BoundedAuditTrail)
    assert isinstance(hooks.savings_report, SelfHostSavingsReportSource)
    assert isinstance(hooks.policy_source, PolicySource)
    assert isinstance(hooks.recovery_namespace, RecoveryNamespace)
    assert isinstance(hooks.quota_meter, QuotaMeter)
    assert isinstance(hooks.analytics_sink, AnalyticsSink)
    assert isinstance(hooks.audit_trail, AuditTrail)
    assert isinstance(hooks.savings_report, SavingsReportSource)


def test_policy_source_returns_only_platform_defaults() -> None:
    source = PlatformDefaultsPolicySource()
    platform = {"mode": "OBSERVE", "enabled": False}
    effective = source.effective(platform)
    assert effective == platform and effective is not platform
    effective["mode"] = "ENFORCE"
    assert platform["mode"] == "OBSERVE"


def test_recovery_namespace_returns_single_self_host_namespace() -> None:
    hook = SingleNamespaceRecovery()
    assert hook.namespace_for(None) is None
    assert hook.namespace_for("scope-a") is None
    assert hook.namespace_for("scope-b") is None


def test_quota_meter_default_always_allows_and_stores_nothing() -> None:
    hook = AllowAllQuotaMeter()
    decision = hook.check(Decimal("1000000"))
    assert decision == QuotaDecision(allowed=True, reason="self_host_unmetered")
    assert not hasattr(hook, "ledger") and not hasattr(hook, "usage")


def test_analytics_sink_default_is_a_noop() -> None:
    hook = NoOpAnalyticsSink()
    assert hook.record({"event": "anything", "tokens": 10}) is None
    assert not hasattr(hook, "events")


def test_audit_trail_is_bounded_in_memory_only() -> None:
    trail = BoundedAuditTrail(capacity=3)
    for n in range(5):
        trail.append({"n": n})
    entries = trail.entries()
    assert [e["n"] for e in entries] == [2, 3, 4]
    stats = trail.stats()
    assert stats["appended"] == 5 and stats["retained"] == 3
    assert stats["capacity"] == 3 and stats["persisted"] is False


def test_audit_trail_entries_are_copies() -> None:
    trail = BoundedAuditTrail()
    event = {"k": "v"}
    trail.append(event)
    event["k"] = "changed"
    entries = trail.entries()
    assert entries[0]["k"] == "v"
    entries[0]["k"] = "mutated"
    assert trail.entries()[0]["k"] == "v"


# -- savings report source (gate 9) -----------------------------------------


def _events() -> list[Any]:
    return [
        SimpleNamespace(
            key_id="hmac-1",
            routing_decisions=(
                {
                    "requested_deployment": "gpt-x",
                    "chosen_deployment": "cached-x",
                    "transform": {"tokens_saved": 10, "priced_deployment": "gpt-x"},
                },
            ),
            final_deployment="gpt-x",
            prompt_tokens=100,
            completion_tokens=50,
            cached_tokens=20,
        )
    ]


def test_savings_report_keeps_buckets_separate_and_never_sums() -> None:
    report = SelfHostSavingsReportSource().report(_events(), prices=_prices())
    assert report["buckets"] == ["routing", "cache", "compression"]
    assert report["combined_total"] is None
    totals = report["totals"]
    assert (
        "routing_savings" in totals
        and "cache_savings" in totals
        and "compression_savings" in totals
    )
    assert "total_savings" not in totals and "combined_savings" not in totals


def test_savings_report_labels_estimate_and_provider_reported_provenance() -> None:
    report = SelfHostSavingsReportSource().report(_events(), prices=_prices())
    provenance = report["provenance"]
    # Provenance is derived per bucket from the ledger total, never hardcoded:
    # a known cache total is provider-reported, a known estimate bucket is
    # estimate, and an unknown (None) total is labelled None.
    assert provenance["cache"] == "provider_reported"
    for bucket in ("routing", "compression"):
        total = report["totals"].get(f"{bucket}_savings")
        assert provenance[bucket] == ("estimate" if total is not None else None)


def test_savings_report_unknown_stays_none() -> None:
    unpriced = SimpleNamespace(
        key_id="hmac-1",
        routing_decisions=({"transform": {"tokens_saved": 10}},),
        final_deployment="unknown-model",
        prompt_tokens=100,
        completion_tokens=50,
    )
    report = SelfHostSavingsReportSource().report([unpriced], prices=_prices())
    assert report["totals"]["compression_savings"] is None
    assert report["totals"]["routing_savings"] is None
    assert report["totals"]["cache_savings"] is None
    row = report["keys"][0]
    assert row["compression_savings"] is None and row["cache_savings"] is None
    # unknown_price names the affected buckets with the ledger's actual
    # contribution reasons (the unpriced model yields "unknown_price").
    assert set(report["unknown_price"]) == {"routing", "cache", "compression"}
    assert report["unknown_price"]["routing"]["reasons"] == ["no_routing_evidence"]
    assert report["unknown_price"]["cache"]["reasons"] == ["no_provider_cache_figure"]
    assert report["unknown_price"]["compression"]["reasons"] == ["unknown_price"]
    for info in report["unknown_price"].values():
        assert info["value"] is None and info["rows"] >= 1 and info["reason_counts"]
    assert report["provenance"] == {"routing": None, "cache": None, "compression": None}


def test_unknown_price_uses_real_ledger_reason_for_missing_cache_figure() -> None:
    # Priced model with cached_tokens=None: the cache contribution reason is
    # no_provider_cache_figure, never mislabelled unpriced_model.
    event = SimpleNamespace(
        key_id="hmac-1",
        routing_decisions=(),
        final_deployment="gpt-x",
        prompt_tokens=100,
        completion_tokens=50,
        cached_tokens=None,
    )
    report = SelfHostSavingsReportSource().report([event], prices=_prices())
    assert report["totals"]["cache_savings"] is None
    assert report["unknown_price"]["cache"]["reasons"] == ["no_provider_cache_figure"]
    assert report["unknown_price"]["cache"]["reason_counts"] == {"no_provider_cache_figure": 1}
    assert "cache" in report["unknown_price"]
    assert report["unknown_price"]["routing"]["reasons"] == ["no_routing_evidence"]
    assert "compression" not in report["unknown_price"]


def test_savings_report_known_cache_is_provider_reported_and_not_unknown() -> None:
    report = SelfHostSavingsReportSource().report(_events(), prices=_prices())
    assert report["provenance"]["cache"] == "provider_reported"
    assert "cache" not in report["unknown_price"]


def test_savings_report_is_deterministic_and_read_only() -> None:
    source = SelfHostSavingsReportSource()
    first = source.report(_events(), prices=_prices())
    second = source.report(_events(), prices=_prices())
    assert first == second


# -- gate 6 boundary static scans -------------------------------------------

CLOUD_ONLY = re.compile(r"tenant|organi[sz]ation|\borg\b|org_id|billing|rate_limit", re.I)


def test_package_has_no_cloud_only_identifiers() -> None:
    files = sorted(PACKAGE.glob("*.py"))
    assert files
    for path in files:
        text = path.read_text(encoding="utf-8")
        assert not CLOUD_ONLY.search(text), f"{path}: {CLOUD_ONLY.search(text).group(0)}"


def test_package_has_no_network_or_storage_imports() -> None:
    forbidden = {"urllib", "requests", "httpx", "socket", "http", "sqlite3", "psycopg", "redis"}
    files = sorted(PACKAGE.glob("*.py"))
    for path in files:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name.split(".")[0] not in forbidden, f"{path}: {alias.name}"
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert node.module.split(".")[0] not in forbidden, f"{path}: {node.module}"


def _resolves_to_control_plane(path: Path, root: Path, node: ast.AST) -> bool:
    """True when an Import/ImportFrom in ``path`` refers to control_plane."""

    if isinstance(node, ast.Import):
        return any(
            "sabiroute.context_intelligence.control_plane" in alias.name for alias in node.names
        )
    if isinstance(node, ast.ImportFrom):
        parts = ["sabiroute", *path.relative_to(root).with_suffix("").parts]
        package = parts[:-1]
        if package and package[-1] == "__init__":
            package = package[:-1]
        if node.level > 0:
            base = package[: len(package) - (node.level - 1)]
            module = ".".join([*base, *(node.module.split(".") if node.module else [])])
        else:
            module = node.module or ""
        if module.startswith("sabiroute.context_intelligence.control_plane"):
            return True
        if module in {"sabiroute.context_intelligence", "sabiroute"}:
            return any(alias.name == "control_plane" for alias in node.names)
        return False
    return False


def test_gate6_import_scan_catches_relative_and_absolute_imports() -> None:
    root = Path("src/sabiroute")
    relative = ast.parse("from ..control_plane import ControlPlaneHooks\n").body[0]
    absolute = ast.parse("from sabiroute.context_intelligence.control_plane import hooks\n").body[0]
    import_mod = ast.parse("import sabiroute.context_intelligence.control_plane.api\n").body[0]
    path = Path("src/sabiroute/context_intelligence/conversation/service.py")
    assert _resolves_to_control_plane(path, root, relative) is True
    assert _resolves_to_control_plane(path, root, absolute) is True
    assert _resolves_to_control_plane(path, root, import_mod) is True
    unrelated = ast.parse("from ..recovery import store\n").body[0]
    assert _resolves_to_control_plane(path, root, unrelated) is False


_HOOK_INTEGRATED_FILES = frozenset(
    {
        "src/sabiroute/context_intelligence/conversation/service.py",
        "src/sabiroute/context_intelligence/retrieval/service.py",
        "src/sabiroute/context_intelligence/codebase/service.py",
    }
)


def test_no_module_outside_control_plane_defines_cloud_only_hooks() -> None:
    root = Path("src/sabiroute")
    hook_classes = (
        "PlatformDefaultsPolicySource",
        "SingleNamespaceRecovery",
        "AllowAllQuotaMeter",
        "NoOpAnalyticsSink",
        "BoundedAuditTrail",
        "SelfHostSavingsReportSource",
        "ControlPlaneHooks",
    )
    for path in root.rglob("*.py"):
        if "control_plane" in path.parts:
            continue
        text = path.read_text(encoding="utf-8")
        for name in hook_classes:
            assert f"def {name}" not in text and f"class {name}" not in text, f"{path}:{name}"
        tree = ast.parse(text)
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                allowed = path.name == "main.py" or path.as_posix() in _HOOK_INTEGRATED_FILES
                if allowed and isinstance(node, ast.ImportFrom):
                    continue
                assert not _resolves_to_control_plane(path, root, node), f"{path}:{ast.dump(node)}"


# -- status, admin route, DI ------------------------------------------------


def test_status_reports_wired_defaults_and_no_provider_calls() -> None:
    status = ControlPlaneHooks().status()
    assert status["self_host_only"] is True and status["provider_calls"] is False
    assert set(status["hooks"]) == {
        "policy_source",
        "recovery_namespace",
        "quota_meter",
        "analytics_sink",
        "audit_trail",
        "savings_report",
    }
    for info in status["hooks"].values():
        assert info["self_host_default"] is True
        assert info["implementation"] and info["protocol"]


def test_status_is_deterministic() -> None:
    assert ControlPlaneHooks().status() == ControlPlaneHooks().status()


def test_status_route_requires_admin_key() -> None:
    app = FastAPI()
    app.include_router(hooks_router)
    client = TestClient(app)
    assert client.get("/internal/control/hooks").status_code in {401, 403, 503}


def test_status_route_returns_defaults_and_has_no_mutation_routes() -> None:
    from sabiroute.security.auth import require_admin_key

    app = FastAPI()
    app.include_router(hooks_router)
    app.dependency_overrides[require_admin_key] = lambda: "admin"
    client = TestClient(app)
    response = client.get("/internal/control/hooks")
    assert response.status_code == 200
    body = response.json()
    assert body["self_host_only"] is True and body["provider_calls"] is False
    assert all(info["self_host_default"] for info in body["hooks"].values())
    paths = [getattr(r, "path", "") for r in hooks_router.routes]
    assert paths == ["/internal/control/hooks"]
    for method in ("post", "put", "patch", "delete"):
        assert getattr(client, method)("/internal/control/hooks").status_code == 405


def test_dependency_injection_overrides_work_for_fake_hooks() -> None:
    class FakePolicy:
        def effective(self, platform_settings: Any) -> dict[str, Any]:
            return {**platform_settings, "mode": "OBSERVE"}

    class FakeQuota:
        def check(self, cost: Any) -> QuotaDecision:
            return QuotaDecision(allowed=False, reason="would_exceed")

    hooks = ControlPlaneHooks(policy_source=FakePolicy(), quota_meter=FakeQuota())
    status = hooks.status()
    assert status["hooks"]["policy_source"]["self_host_default"] is False
    assert status["hooks"]["quota_meter"]["self_host_default"] is False
    assert status["hooks"]["analytics_sink"]["self_host_default"] is True
    assert hooks.quota_meter.check(Decimal("1")).allowed is False
    assert isinstance(hooks.policy_source, PolicySource)
    assert isinstance(hooks.quota_meter, QuotaMeter)


def test_route_uses_explicit_registry_from_app_state() -> None:
    from sabiroute.security.auth import require_admin_key

    app = FastAPI()
    app.include_router(hooks_router)
    app.dependency_overrides[require_admin_key] = lambda: "admin"
    app.state.control_plane_hooks = ControlPlaneHooks(analytics_sink=NoOpAnalyticsSink())
    body = TestClient(app).get("/internal/control/hooks").json()
    assert body["hooks"]["analytics_sink"]["implementation"] == "NoOpAnalyticsSink"


# -- default wiring leaves request paths unchanged --------------------------


def test_default_wiring_keeps_ci_defaults_observe_and_disabled() -> None:
    from sabiroute.context_intelligence.config import ContextIntelligenceSettings

    settings = ContextIntelligenceSettings()
    assert settings.enabled is False
    assert settings.mode.value == "observe"
    assert settings.conversation_context.enabled is False


def test_conversation_and_retrieval_handlers_unchanged_without_hooks() -> None:
    from sabiroute.context_intelligence.conversation.service import ConversationContextManager
    from sabiroute.context_intelligence.retrieval.service import QueryRetrievalService

    messages = [{"role": "user", "content": "hello"}]
    outcome = ConversationContextManager().manage(messages)
    assert outcome.messages == messages and outcome.applied is False
    assert "control_plane" not in repr(QueryRetrievalService.__init__.__annotations__)
    hooks = ControlPlaneHooks()
    # A hook audit trail stays empty until something explicitly appends.
    assert isinstance(hooks.audit_trail, AuditTrail)
    assert hooks.audit_trail.entries() == []


# -- docs deferral table ----------------------------------------------------


def test_docs_deferral_table_lists_every_item_with_deferred_status() -> None:
    docs = Path("docs/scie-12-control-plane-hooks.md").read_text(encoding="utf-8")
    for item in DEFERRED_ITEMS:
        row = next((line for line in docs.splitlines() if line.startswith(f"| {item} |")), None)
        assert row is not None, item
        assert DEFERRED_STATUS in row, item
    rows = [line for line in docs.splitlines() if line.startswith("| ") and DEFERRED_STATUS in line]
    assert len(rows) == len(DEFERRED_ITEMS)


def test_docs_describe_all_six_hooks_and_gate_6() -> None:
    docs = Path("docs/scie-12-control-plane-hooks.md").read_text(encoding="utf-8")
    for name in (
        "PolicySource",
        "RecoveryNamespace",
        "QuotaMeter",
        "AnalyticsSink",
        "AuditTrail",
        "SavingsReportSource",
        "Gate 6",
        "AGENDA_SETTLEMENT",
        "/internal/control/hooks",
    ):
        assert name in docs, name


# -- Wave A-D services accept optional hooks (review r1 HIGH) ---------------


class _RecordingHooks:
    """Fake hook overrides that record every call made through real entry points."""

    def __init__(self) -> None:
        self.policy_calls: list[dict[str, Any]] = []
        self.namespace_calls: list[str | None] = []
        self.quota_calls: list[Any] = []
        self.analytics_events: list[dict[str, Any]] = []
        self.audit_events: list[dict[str, Any]] = []

    def _hooks(self) -> ControlPlaneHooks:
        outer = self

        class Policy:
            def effective(self, platform_settings: Any) -> dict[str, Any]:
                outer.policy_calls.append(dict(platform_settings))
                return dict(platform_settings)

        class Namespace:
            def namespace_for(self, scope_id: str | None) -> str | None:
                outer.namespace_calls.append(scope_id)
                return None

        class Quota:
            def check(self, cost: Any) -> QuotaDecision:
                outer.quota_calls.append(cost)
                return QuotaDecision(allowed=True, reason="recorded")

        class Analytics:
            def record(self, event: Any) -> None:
                outer.analytics_events.append(dict(event))

        class Audit:
            def append(self, event: Any) -> None:
                outer.audit_events.append(dict(event))

        return ControlPlaneHooks(
            policy_source=Policy(),
            recovery_namespace=Namespace(),
            quota_meter=Quota(),
            analytics_sink=Analytics(),
            audit_trail=Audit(),
        )


def test_conversation_service_accepts_hooks_and_fake_overrides_observe() -> None:
    from sabiroute.context_intelligence.config import ConversationContextSettings
    from sabiroute.context_intelligence.conversation.service import ConversationContextManager

    messages = [{"role": "user", "content": "hello"}]
    plain = ConversationContextManager(ConversationContextSettings()).manage(messages)
    recorder = _RecordingHooks()
    wired = ConversationContextManager(
        ConversationContextSettings(), hooks=recorder._hooks()
    ).manage(messages)
    # Default no-op wiring leaves the request path unchanged.
    assert wired.messages == plain.messages and wired.applied == plain.applied
    assert recorder.audit_events and recorder.audit_events[-1]["service"] == "conversation"
    assert recorder.analytics_events and recorder.analytics_events[-1]["service"] == "conversation"
    assert recorder.namespace_calls and recorder.quota_calls
    assert recorder.policy_calls and isinstance(recorder.policy_calls[-1], dict)


def test_retrieval_service_accepts_hooks_and_fake_overrides_observe() -> None:
    from sabiroute.context_intelligence.config import QueryRetrievalSettings
    from sabiroute.context_intelligence.retrieval.service import QueryRetrievalService

    plain = QueryRetrievalService(QueryRetrievalSettings()).retrieve("q", [])
    recorder = _RecordingHooks()
    wired = QueryRetrievalService(QueryRetrievalSettings(), hooks=recorder._hooks()).retrieve(
        "q", []
    )
    assert wired.content == plain.content and wired.reason == plain.reason
    assert wired.metadata == plain.metadata
    assert recorder.audit_events and recorder.audit_events[-1]["service"] == "retrieval"
    assert recorder.analytics_events and recorder.analytics_events[-1]["service"] == "retrieval"
    assert recorder.namespace_calls and recorder.quota_calls


def test_codebase_service_accepts_hooks_and_fake_overrides_observe() -> None:
    from sabiroute.context_intelligence.codebase.service import CodebaseIntelligenceService
    from sabiroute.context_intelligence.config import CodebaseIntelligenceSettings

    plain = CodebaseIntelligenceService(CodebaseIntelligenceSettings()).retrieve("ctx")
    recorder = _RecordingHooks()
    wired = CodebaseIntelligenceService(
        CodebaseIntelligenceSettings(), hooks=recorder._hooks()
    ).retrieve("ctx")
    assert wired.content == plain.content and wired.reason == plain.reason
    assert wired.metadata == plain.metadata
    assert recorder.audit_events and recorder.audit_events[-1]["service"] == "codebase"
    assert recorder.analytics_events and recorder.analytics_events[-1]["service"] == "codebase"
    assert recorder.namespace_calls and recorder.quota_calls


def test_default_hooks_are_the_self_host_noops_on_real_services() -> None:
    from sabiroute.context_intelligence.codebase.service import CodebaseIntelligenceService
    from sabiroute.context_intelligence.conversation.service import ConversationContextManager
    from sabiroute.context_intelligence.retrieval.service import QueryRetrievalService

    for service in (
        ConversationContextManager(),
        QueryRetrievalService(),
        CodebaseIntelligenceService(),
    ):
        assert isinstance(service.hooks, ControlPlaneHooks)
        status = service.hooks.status()
        assert all(info["self_host_default"] for info in status["hooks"].values())


def test_failing_custom_hook_never_breaks_the_request() -> None:
    from sabiroute.context_intelligence.config import ConversationContextSettings
    from sabiroute.context_intelligence.conversation.service import ConversationContextManager

    class Exploding:
        def effective(self, platform_settings: Any) -> Any:
            raise RuntimeError("boom")

        def namespace_for(self, scope_id: str | None) -> Any:
            raise RuntimeError("boom")

        def check(self, cost: Any) -> Any:
            raise RuntimeError("boom")

        def record(self, event: Any) -> None:
            raise RuntimeError("boom")

        def append(self, event: Any) -> None:
            raise RuntimeError("boom")

    hooks = ControlPlaneHooks(
        policy_source=Exploding(),
        recovery_namespace=Exploding(),
        quota_meter=Exploding(),
        analytics_sink=Exploding(),
        audit_trail=Exploding(),
    )
    messages = [{"role": "user", "content": "hello"}]
    outcome = ConversationContextManager(ConversationContextSettings(), hooks=hooks).manage(
        messages
    )
    assert outcome.messages == messages and outcome.applied is False


def test_docs_describe_service_integration_accurately() -> None:
    docs = Path("docs/scie-12-control-plane-hooks.md").read_text(encoding="utf-8")
    for needle in (
        "ConversationContextManager(..., hooks=",
        "QueryRetrievalService(..., hooks=",
        "CodebaseIntelligenceService(..., hooks=",
        "notify_hooks",
    ):
        assert needle in docs, needle
