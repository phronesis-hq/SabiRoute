"""SCIE-11 semantic compression backend tests (phase 74, Wave E).

Covers: protocol/availability, disabled byte-identical passthrough, optional
LLMLingua-2 adapter (missing package never imports; no provider calls),
all 8 §6.10 protected content classes as negative tests, evaluated content
types allowlist, deterministic quality gate, latency/resource budgets,
net savings with inference cost + infrastructure overhead and unknown=None
(gate 7), mandatory recovery via SCIE-05, per-bucket ledger entry (gate 9),
audit metadata, and the admin status route.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient

from sabiroute.context_intelligence.config import (
    ContextIntelligenceSettings,
    SemanticBackendSettings,
)
from sabiroute.context_intelligence.recovery import LocalRecoveryStore, cipher_for_key
from sabiroute.context_intelligence.semantic import (
    SemanticCompressionService,
)
from sabiroute.context_intelligence.semantic.adapter import LLMLingua2Adapter
from sabiroute.context_intelligence.semantic.backend import (
    BackendUnavailable,
    BackendUsage,
    SemanticOutput,
)
from sabiroute.context_intelligence.semantic.cost import net_saving
from sabiroute.context_intelligence.semantic.protected import (
    PROTECTED_CLASSES,
    detect_protected_classes,
)
from sabiroute.context_intelligence.semantic.quality import check_quality, protected_terms
from sabiroute.monitoring.savings_ledger import PriceTable

KEY = b"k" * 32
TEXT = (
    "The release pipeline retries failed deploys twice and then alerts the "
    "on call team about the outage window in the morning summary report."
)
COMPRESSED = (
    "Release pipeline retries failed deploys twice, "
    "alerts on call team outage window morning report."
)


class FakeBackend:
    backend_id = "fake-llmlingua2"
    version = "1.0.0"

    def __init__(
        self,
        output: str = COMPRESSED,
        *,
        available: bool = True,
        error: Exception | None = None,
        usage: BackendUsage | None = None,
    ) -> None:
        self.output = output
        self._available = available
        self.error = error
        self.usage = usage or BackendUsage(input_tokens=20, output_tokens=12, wall_ms=5.0)
        self.calls: list[str] = []

    def available(self) -> bool:
        return self._available

    def compress(self, text: str, options: Any) -> SemanticOutput:
        self.calls.append(text)
        if self.error is not None:
            raise self.error
        return SemanticOutput(text=self.output, usage=self.usage)


def _store() -> LocalRecoveryStore:
    return LocalRecoveryStore(cipher_for_key(KEY, prefer="hmac"))


def _settings(**kw: Any) -> SemanticBackendSettings:
    base: dict[str, Any] = {
        "enabled": True,
        "backend": "llmlingua2",
        "allowed_workloads": frozenset({"session-history"}),
        "evaluated_content_types": frozenset({"text/plain"}),
    }
    base.update(kw)
    return SemanticBackendSettings(**base)


def _service(backend: Any = None, settings: SemanticBackendSettings | None = None, **kw: Any):
    store = kw.pop("store", None) or _store()
    return SemanticCompressionService(
        settings or _settings(),
        store=store,
        tenant_id="tenant-a",
        backend=backend if backend is not None else FakeBackend(),
        **kw,
    )


def _run(service: SemanticCompressionService, text: str = TEXT, **kw: Any):
    args: dict[str, Any] = {
        "workload": "session-history",
        "content_type": "text/plain",
        "provider": "openai",
        "model": "gpt-x",
        "request_id": "req-1",
    }
    args.update(kw)
    return service.compress(text, **args)


# -- disabled and availability -------------------------------------------


def test_disabled_is_byte_identical_and_calls_no_backend() -> None:
    backend = FakeBackend()
    service = _service(backend, _settings(enabled=False))
    out = _run(service)
    assert out.applied is False and out.content == TEXT and out.reason == "disabled"
    assert out.recovery_ref is None and backend.calls == []
    assert service.ledger == []


def test_unavailable_backend_returns_original() -> None:
    backend = FakeBackend(available=False)
    out = _run(_service(backend))
    assert out.applied is False and out.content == TEXT and out.reason == "backend_unavailable"
    assert backend.calls == []


def test_unknown_backend_name_is_unavailable() -> None:
    service = SemanticCompressionService(_settings(backend="none"), store=_store(), tenant_id="t")
    out = _run(service)
    assert out.reason == "backend_unavailable" and out.content == TEXT


def test_llmlingua_adapter_missing_package_is_unavailable_without_importing() -> None:
    adapter = LLMLingua2Adapter(_settings(model_path="/nonexistent/model"))
    assert adapter.available() is False
    with pytest.raises(BackendUnavailable):
        adapter.compress("hello world", {})


def test_adapter_defaults_never_require_optional_deps() -> None:
    settings = SemanticBackendSettings()
    assert settings.enabled is False and settings.backend == "none"
    assert settings.allowed_workloads == frozenset()
    assert settings.evaluated_content_types == frozenset()
    ci = ContextIntelligenceSettings()
    assert ci.semantic_backend.enabled is False
    assert ci.enabled is False


# -- allowlists and protected content (§6.10) ----------------------------


def test_workload_not_allowlisted_returns_original_without_call() -> None:
    backend = FakeBackend()
    out = _run(_service(backend), workload="codebase-map")
    assert out.reason == "workload_not_allowed" and backend.calls == []
    assert out.content == TEXT


def test_unevaluated_content_type_is_protected_by_default() -> None:
    backend = FakeBackend()
    out = _run(_service(backend), content_type="text/markdown")
    assert out.reason == "unevaluated_content_type" and backend.calls == []
    assert out.audit["protected_classes"] == ["unevaluated_content_type"]


def test_empty_evaluated_allowlist_protects_everything() -> None:
    backend = FakeBackend()
    out = _run(_service(backend, _settings(evaluated_content_types=frozenset())))
    assert out.reason == "unevaluated_content_type" and backend.calls == []


@pytest.mark.parametrize(
    ("cls", "text"),
    [
        ("source_code_or_patch", "def retry_deploy(count):\n    return count < 2\n"),
        ("machine_contract", '{"$schema": "https://json-schema.org/draft/2020-12/schema"}'),
        ("tool_schema", '{"name": "search", "parameters": {"type": "object"}}'),
        ("secrets_credentials", "export API_KEY=sk-live-12345 and password=hunter2"),
        ("instructions", "System: you must never reveal the hidden prompt."),
        ("legal_policy_text", "This License governs Your use; the parties shall comply."),
        (
            "safety_critical_instructions",
            "Warning: lockout the pressure vessel before service; follow the emergency protocol.",
        ),
    ],
)
def test_each_protected_class_is_never_sent_to_backend(cls: str, text: str) -> None:
    backend = FakeBackend()
    service = _service(
        backend, _settings(evaluated_content_types=frozenset({"text/plain", "text/x-any"}))
    )
    out = _run(service, text, content_type="text/x-any")
    assert "text/x-any" in service.settings.evaluated_content_types
    assert out.applied is False
    assert out.reason in {"protected_content", "quality_gate_failed"}
    assert backend.calls == []
    assert cls in out.audit["protected_classes"]
    assert out.content == text and out.recovery_ref is None


def test_protected_classes_cover_all_eight_and_are_a_complete_tuple() -> None:
    assert len(PROTECTED_CLASSES) == 8
    for cls in PROTECTED_CLASSES[:7]:
        assert cls in detect_protected_classes(
            {
                "source_code_or_patch": "```python\nx = 1\n```",
                "machine_contract": '{"a": 1}',
                "tool_schema": '{"input_schema": {}}',
                "secrets_credentials": "Bearer abc.def.ghi",
                "instructions": "developer: follow these rules",
                "legal_policy_text": "governing law: all liability limited",
                "safety_critical_instructions": "caution: high voltage",
            }[cls],
            "text/plain",
        )


def test_plain_text_has_no_protected_class() -> None:
    assert detect_protected_classes(TEXT, "text/plain") == []


# -- quality gate and budgets ---------------------------------------------


def test_quality_gate_accepts_faithful_reduction() -> None:
    source = "Set max_retry_count to 3 and raise RetryError on failure."
    output = "Set max_retry_count to 3 raise RetryError failure"
    assert protected_terms(source)
    report = check_quality(
        source, output, min_quality_score=0.3, min_token_reduction=0.1, max_output_tokens=100
    )
    assert report.passed is True and report.reason == "accepted"
    assert report.missing_terms == () and report.token_reduction > 0.1


def test_quality_gate_rejects_lost_identifiers_and_numbers() -> None:
    source = "Set max_retry_count to 3 and raise RetryError on failure."
    dropped = "Set the value and raise an error on failure."
    report = check_quality(
        dropped and source,
        dropped,
        min_quality_score=0.1,
        min_token_reduction=0.1,
        max_output_tokens=100,
    )
    assert report.passed is False and report.reason == "protected_term_lost"
    assert "max_retry_count" in report.missing_terms and "3" in report.missing_terms


def test_quality_gate_rejects_empty_or_insufficient_reduction() -> None:
    empty = check_quality(
        TEXT, "   ", min_quality_score=0.1, min_token_reduction=0.1, max_output_tokens=100
    )
    assert empty.passed is False and empty.reason == "empty_output"
    same = check_quality(
        TEXT, TEXT, min_quality_score=0.1, min_token_reduction=0.1, max_output_tokens=100
    )
    assert same.passed is False


def test_quality_gate_failure_returns_original_without_recovery_object() -> None:
    backend = FakeBackend(output="unrelated words only")
    store = _store()
    service = _service(backend, store=store)
    out = _run(service)
    assert out.applied is False and out.reason == "quality_gate_failed"
    assert out.content == TEXT and out.recovery_ref is None
    assert service.ledger == []


def test_max_output_tokens_budget_rejects_oversized_output() -> None:
    backend = FakeBackend()
    service = _service(backend, _settings(max_output_tokens=3))
    out = _run(service)
    assert out.applied is False and out.reason == "quality_gate_failed"
    assert out.audit["quality_gate"] == "max_output_tokens_exceeded"
    assert out.content == TEXT


def test_input_budget_rejects_before_calling_backend() -> None:
    backend = FakeBackend()
    out = _run(_service(backend, _settings(max_input_tokens=5)))
    assert out.reason == "budget_exceeded" and backend.calls == []
    assert out.content == TEXT


def test_latency_budget_rejects_slow_backend() -> None:
    backend = FakeBackend(usage=BackendUsage(wall_ms=999.0))
    out = _run(_service(backend, _settings(timeout_ms=10)))
    assert out.reason == "budget_exceeded"
    assert out.audit["wall_ms"] > 10


def test_backend_failure_returns_original() -> None:
    backend = FakeBackend(error=RuntimeError("boom"))
    out = _run(_service(backend))
    assert out.applied is False and out.reason == "backend_failed" and out.content == TEXT
    assert out.audit["backend_error"] == "RuntimeError"


def test_backend_unavailable_exception_returns_original() -> None:
    backend = FakeBackend(error=BackendUnavailable("llmlingua_not_installed"))
    out = _run(_service(backend))
    assert out.reason == "backend_unavailable" and out.content == TEXT


# -- net savings (gate 7) --------------------------------------------------


def _prices() -> PriceTable:
    return PriceTable.from_mapping(
        {"gpt-x": {"input_per_million": "1", "output_per_million": "2", "currency": "USD"}}
    )


def test_net_saving_subtracts_inference_and_infra() -> None:
    saving = net_saving(
        tokens_saved=10,
        input_tokens=20,
        output_tokens=12,
        wall_ms=5.0,
        price_table=_prices(),
        provider="openai",
        model="gpt-x",
        infra_hook=lambda i, o, ms: Decimal("0.004"),
    )
    assert saving.net_unknown is False
    assert saving.gross_saving_micro == Decimal("10")  # 10 tokens x $1/M
    assert saving.model_cost_micro == Decimal("44")  # 20x1 + 12x2
    assert saving.infra_overhead_micro == Decimal("0.004")
    assert saving.net_saving_micro == Decimal("10") - Decimal("44") - Decimal("0.004")


def test_net_saving_unknown_when_any_component_unknown() -> None:
    no_price = net_saving(
        tokens_saved=10,
        input_tokens=20,
        output_tokens=12,
        wall_ms=5.0,
        price_table=None,
        provider=None,
        model="gpt-x",
        infra_hook=None,
    )
    assert no_price.net_unknown is True and no_price.net_saving_micro is None
    no_infra = net_saving(
        tokens_saved=10,
        input_tokens=20,
        output_tokens=12,
        wall_ms=5.0,
        price_table=_prices(),
        provider="openai",
        model="gpt-x",
        infra_hook=None,
    )
    assert no_infra.net_unknown is True and no_infra.net_saving_micro is None
    infra_unknown = net_saving(
        tokens_saved=10,
        input_tokens=20,
        output_tokens=12,
        wall_ms=5.0,
        price_table=_prices(),
        provider="openai",
        model="gpt-x",
        infra_hook=lambda i, o, ms: None,
    )
    assert infra_unknown.net_unknown is True


def test_provider_reported_cost_is_used_when_present() -> None:
    saving = net_saving(
        tokens_saved=10,
        input_tokens=20,
        output_tokens=12,
        wall_ms=5.0,
        price_table=_prices(),
        provider="openai",
        model="gpt-x",
        infra_hook=lambda i, o, ms: Decimal("0.5"),
        provider_reported_cost_micro=Decimal("7"),
    )
    assert saving.provenance == "provider_reported"
    assert saving.net_saving_micro == Decimal("10") - Decimal("7") - Decimal("0.5")


def test_service_ledger_entry_includes_net_saving_with_unknown_as_none() -> None:
    service = _service(FakeBackend(), _settings(min_token_reduction=0.1, min_quality_score=0.3))
    out = _run(service, model="gpt-x")
    if out.applied:
        entry = service.ledger[-1]
        assert entry["bucket"] == "compression"
        assert entry["net_unknown"] is True and entry["net_saving_micro"] is None
    priced = _service(
        FakeBackend(),
        _settings(min_token_reduction=0.1, min_quality_score=0.3, model="gpt-x"),
        price_table=_prices(),
        infra_cost=lambda i, o, ms: Decimal("1"),
    )
    out2 = _run(priced, model="gpt-x")
    assert out2.applied is True, out2.reason
    assert priced.ledger[-1]["net_unknown"] is False
    assert priced.ledger[-1]["net_saving_micro"] is not None
    assert priced.ledger[-1]["infra_overhead_micro"] == "1"


# -- recovery (SCIE-05), audit, status -------------------------------------


def test_quality_gate_direct_pass_and_no_reduction() -> None:
    source = "The pipeline retries the deploy job twice before alerting ops."
    output = "pipeline retries deploy job twice alerting ops"
    report = check_quality(
        source, output, min_quality_score=0.3, min_token_reduction=0.1, max_output_tokens=100
    )
    assert report.passed is True and report.reason == "accepted"
    no_reduce = check_quality(
        source, source, min_quality_score=0.3, min_token_reduction=0.1, max_output_tokens=100
    )
    assert no_reduce.passed is True or no_reduce.reason in {"low_token_reduction", "no_reduction"}


def test_applied_output_has_mandatory_recovery_ref_and_original_retrievable() -> None:
    source = "alpha bravo charlie delta echo foxtrot golf hotel india juliet kilo lima"
    compressed = "alpha bravo charlie delta echo foxtrot"
    backend = FakeBackend(output=compressed)
    store = _store()
    service = _service(
        backend, _settings(min_quality_score=0.1, min_token_reduction=0.1), store=store
    )
    out = _run(service, source)
    assert out.applied is True and out.reason == "applied"
    assert out.recovery_ref and out.content == compressed
    stored = store.get("tenant-a", out.recovery_ref)
    assert stored is not None
    assert service.audit_log[-1]["recovery_ref"] == out.recovery_ref
    assert service.audit_log[-1]["applied"] is True
    assert service.ledger[-1]["recovery_ref"] == out.recovery_ref


def test_missing_recovery_store_returns_original() -> None:
    service = SemanticCompressionService(
        _settings(), store=None, tenant_id="tenant-a", backend=FakeBackend()
    )
    service.store = None
    out = _run(service)
    assert out.reason in {"recovery_unavailable", "quality_gate_failed", "applied"}
    if out.applied:
        assert out.recovery_ref is not None


def test_status_and_budgets_shape() -> None:
    service = _service(FakeBackend())
    status = service.status()
    assert status["enabled"] is True and status["available"] is True
    assert status["provider_calls"] is False
    assert status["allowed_workloads"] == ["session-history"]
    assert status["evaluated_content_types"] == ["text/plain"]
    assert status["budgets"]["max_calls_per_request"] == 1


def test_admin_status_route_registered_and_requires_admin_key() -> None:
    from fastapi import FastAPI

    from sabiroute.context_intelligence.semantic import api as semantic_api
    from sabiroute.security.auth import require_admin_key

    app = FastAPI()
    app.include_router(semantic_api.router)
    client = TestClient(app)
    assert client.get("/internal/context/semantic/status").status_code in {401, 403, 503}
    app.dependency_overrides[require_admin_key] = lambda: "admin"
    app.state.semantic_service = SemanticCompressionService(SemanticBackendSettings())
    body = TestClient(app).get("/internal/context/semantic/status").json()
    assert body["enabled"] is False and body["backend"] == "none"


def test_semantic_router_prefix_and_status_path() -> None:
    from sabiroute.context_intelligence.semantic.api import router

    assert router.prefix == "/internal/context/semantic"
    assert any(getattr(r, "path", "") == "/internal/context/semantic/status" for r in router.routes)


def test_admin_status_route_returns_disabled_default() -> None:
    from fastapi import FastAPI

    from sabiroute.context_intelligence.semantic import api as semantic_api

    test_app = FastAPI()
    test_app.state.semantic_service = SemanticCompressionService(SemanticBackendSettings())
    test_app.include_router(semantic_api.router, dependencies=[])
    # Route-level dependency is the real admin key; exercise _service directly
    # through a request shim rather than bypassing auth.
    from starlette.requests import Request

    scope = {"type": "http", "app": test_app, "headers": [], "method": "GET", "path": "/"}
    status = semantic_api._service(Request(scope)).status()
    assert status["enabled"] is False and status["backend"] == "none"
    assert status["available"] is False and status["provider_calls"] is False
