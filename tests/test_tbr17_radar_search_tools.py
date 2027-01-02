"""TBR-17: radar and the tool catalog.

Two read-only joins over state the gateway already holds. These tests pin the
two honesty rules the spec was accepted on -- an unobserved deployment is not
healthy, an unknown price is not zero -- and the capability rule that makes
the catalog trustworthy: only a declared ``true`` is available, so a
deployment that has not declared a capability never appears as if it had.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from conftest import InMemoryApiKeyStore, StubLiteLLMClient, make_config, with_deferred_features
from fastapi.testclient import TestClient

from sabiroute.config.models import SabiRouteConfig
from sabiroute.config.validation import validate_config
from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app

ADMIN_KEY = "tbr17-radar-admin-secret-not-a-real-credential"
HEADERS = {"Authorization": f"Bearer {ADMIN_KEY}"}


def _client(monkeypatch: pytest.MonkeyPatch, config: object | None = None) -> TestClient:
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    state = build_gateway_state(
        config=with_deferred_features(
            config if config is not None else make_config(), admin_extensions=True
        ),
        client=StubLiteLLMClient(),
        key_store=InMemoryApiKeyStore(),
    )
    return TestClient(create_app(state=state))


def _config_with_unknown_capability() -> SabiRouteConfig:
    return validate_config(
        SabiRouteConfig.from_mapping(
            {
                "model_list": [
                    {
                        "model_name": "declared",
                        "capabilities": {"chat": True, "tool_use": True},
                        "litellm_params": {
                            "model": "openai/gpt-4o-mini",
                            "api_key": "sk-test-declared",
                        },
                    },
                    {
                        "model_name": "undeclared",
                        "capabilities": {"chat": True, "tool_use": "unknown"},
                        "litellm_params": {
                            "model": "groq/llama-3.1-8b-instant",
                            "api_key": "sk-test-undeclared",
                        },
                    },
                ]
            }
        ),
        allow_test_credentials=True,
    )


def test_radar_requires_the_admin_credential(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(monkeypatch)
    assert client.get("/admin/radar").status_code in (401, 403)
    assert client.get("/admin/tool-catalog").status_code in (401, 403)


def test_radar_returns_one_row_per_configured_deployment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _client(monkeypatch)
    body = client.get("/admin/radar", headers=HEADERS).json()
    names = [row["deployment"] for row in body["items"]]
    assert names == ["cloudy", "literal-key", "primary", "secondary"]
    assert body["count"] == 4
    assert body["total"] == 4


def test_an_unobserved_deployment_is_never_claimed_healthy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _client(monkeypatch)
    body = client.get("/admin/radar", headers=HEADERS).json()
    for row in body["items"]:
        assert row["observed"] is False
        assert row["healthy"] is None
        assert row["status"] == "unobserved"
        assert row["total_successes"] == 0
        assert row["total_failures"] == 0


def test_an_unknown_price_is_null_and_never_zero(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(monkeypatch)
    body = client.get("/admin/radar", headers=HEADERS).json()
    for row in body["items"]:
        assert row["priced"] is False
        assert row["input_per_million_tokens"] is None
        assert row["output_per_million_tokens"] is None
        assert row["input_per_million_tokens"] != 0


def test_provider_is_derived_from_the_upstream_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _client(monkeypatch)
    body = client.get("/admin/radar", headers=HEADERS).json()
    providers = {row["deployment"]: row["provider"] for row in body["items"]}
    assert providers == {
        "primary": "openai",
        "secondary": "groq",
        "cloudy": "cloudflare",
        "literal-key": "together",
    }


def test_capability_filter_matches_only_a_declared_true(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _client(monkeypatch)
    streaming = client.get("/admin/radar?capability=streaming", headers=HEADERS).json()
    assert [row["deployment"] for row in streaming["items"]] == ["primary", "secondary"]
    chat = client.get("/admin/radar?capability=chat", headers=HEADERS).json()
    assert chat["count"] == 4
    # A capability nobody declared matches nothing, rather than everything.
    absent = client.get("/admin/radar?capability=vision", headers=HEADERS).json()
    assert absent["count"] == 0


def test_priced_filter_is_exact(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(monkeypatch)
    unpriced = client.get("/admin/radar?priced=false", headers=HEADERS).json()
    assert unpriced["count"] == 4
    priced = client.get("/admin/radar?priced=true", headers=HEADERS).json()
    assert priced["count"] == 0


def test_tool_catalog_index_agrees_with_its_own_filter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _client(monkeypatch)
    body = client.get("/admin/tool-catalog", headers=HEADERS).json()
    assert body["available"]["streaming"] == ["primary", "secondary"]
    assert body["available"]["chat"] == [
        "cloudy",
        "literal-key",
        "primary",
        "secondary",
    ]
    filtered = client.get("/admin/tool-catalog?capability=streaming", headers=HEADERS).json()
    assert [row["deployment"] for row in filtered["items"]] == body["available"]["streaming"]


def test_an_unknown_capability_is_not_available(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _client(monkeypatch, _config_with_unknown_capability())
    body = client.get("/admin/tool-catalog", headers=HEADERS).json()
    assert body["available"]["tool_use"] == ["declared"]
    assert body["unknown"]["tool_use"] == ["undeclared"]
    filtered = client.get("/admin/tool-catalog?capability=tool_use", headers=HEADERS).json()
    assert [row["deployment"] for row in filtered["items"]] == ["declared"]


def test_repeated_capability_requires_every_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _client(monkeypatch)
    body = client.get(
        "/admin/tool-catalog?capability=chat&capability=streaming", headers=HEADERS
    ).json()
    assert [row["deployment"] for row in body["items"]] == ["primary", "secondary"]


def test_radar_declares_its_freshness(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(monkeypatch)
    response = client.get("/admin/radar", headers=HEADERS)
    assert response.headers["X-Snapshot-At"]
    assert response.headers["X-Snapshot-Max-Age"] == "15"


def test_radar_and_catalog_are_read_only(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(monkeypatch)
    for path in ("/admin/radar", "/admin/tool-catalog"):
        for method in ("post", "put", "patch", "delete"):
            response = getattr(client, method)(path, headers=HEADERS)
            assert response.status_code == 405, (path, method, response.status_code)


def test_radar_keeps_no_state_between_reads(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(monkeypatch)
    first = client.get("/admin/radar", headers=HEADERS).json()
    second = client.get("/admin/radar", headers=HEADERS).json()
    assert first["items"] == second["items"]


def test_the_module_persists_nothing() -> None:
    # The spec's "composed, not stored" claim, checked on the source: no
    # engine, no session, no write verb in the module that serves radar.
    source = (
        Path(__file__).resolve().parents[1] / "src" / "sabiroute" / "api" / "radar_admin.py"
    ).read_text(encoding="utf-8")
    for forbidden in ("insert(", "update(", "delete(", "commit(", "engine"):
        assert forbidden not in source, forbidden
