"""C0 source typing (Operation Compass, Phase 57 boundary).

Covers AR-OD-A3 (schema, validated at load, absent = first_party), AR-OD-A5
(SabiRoute-held aggregator credentials are environment references), the
OpenRouter deployment label, and the off-by-default router source filter.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import ValidationError

from sabiroute.capabilities import Capability, DeploymentCapabilities
from sabiroute.config.loader import load_config
from sabiroute.config.models import SabiRouteConfig
from sabiroute.providers.base import ProviderDeployment, ProviderInfo
from sabiroute.providers.registry import ProviderRegistry, registry_from_config
from sabiroute.routing.policies import PolicyRegistry
from sabiroute.routing.router import NoCapableDeploymentError, Router, SourceFilter

REPO = Path(__file__).resolve().parents[1]


def _config(deployments: list[dict[str, Any]]) -> SabiRouteConfig:
    return SabiRouteConfig.from_mapping({"model_list": deployments})


def _aggregator(name: str = "agg", **overrides: Any) -> dict[str, Any]:
    entry = {
        "model_name": name,
        "litellm_params": {
            "model": "openrouter/google/gemini-3.8-flash",
            "api_key": "os.environ/OPENROUTER_API_KEY",
        },
        "source_type": "upstream_aggregator",
        "aggregator": "openrouter",
        "credential_owner": "sabiroute",
        "price_source": "config_declared",
    }
    entry.update(overrides)
    return entry


def _plain(name: str = "plain") -> dict[str, Any]:
    return {
        "model_name": name,
        "litellm_params": {
            "model": "openai/gpt-4o-mini",
            "api_key": "os.environ/OPENAI_API_KEY",
        },
    }


@pytest.mark.parametrize(
    "entry",
    [
        _plain() | {"source_type": "first_party"},
        _aggregator(),
        _aggregator(credential_owner="upstream"),
        {
            "model_name": "b",
            "litellm_params": _plain()["litellm_params"],
            "source_type": "byok",
            "credential_owner": "tenant",
        },
        {
            "model_name": "l",
            "litellm_params": {"model": "ollama/llama3", "api_base": "http://127.0.0.1:11434"},
            "source_type": "local",
            "price_source": "none",
        },
    ],
)
def test_valid_source_types_load(entry: dict[str, Any]) -> None:
    config = _config([entry])
    assert config.model_list[0].source_type == entry["source_type"]


def test_absent_block_is_legacy_first_party() -> None:
    config = _config([_plain()])
    deployment = config.model_list[0]
    assert deployment.source_type is None
    assert deployment.aggregator is None
    assert deployment.credential_owner is None
    assert deployment.price_source is None
    assert config.source_typing.enabled is False


def test_unknown_values_are_refused_at_load() -> None:
    with pytest.raises(ValidationError):
        _config([_aggregator(source_type="partner")])
    with pytest.raises(ValidationError):
        _config([_aggregator(credential_owner="someone")])
    with pytest.raises(ValidationError):
        _config([_aggregator(price_source="live_feed")])


def test_sabiroute_held_aggregator_credential_must_be_env_reference() -> None:
    literal = "sk-or-v1-this-must-not-appear"
    entry = _aggregator()
    entry["litellm_params"] = {
        "model": "openrouter/google/gemini-3.8-flash",
        "api_key": literal,
    }
    with pytest.raises(ValidationError) as excinfo:
        _config([entry])
    assert literal not in str(excinfo.value)


def test_aggregator_requires_owner_name_and_no_aggregator_elsewhere() -> None:
    no_owner = _aggregator()
    no_owner.pop("credential_owner")
    with pytest.raises(ValidationError):
        _config([no_owner])
    no_aggregator = _aggregator()
    no_aggregator.pop("aggregator")
    with pytest.raises(ValidationError):
        _config([no_aggregator])
    with pytest.raises(ValidationError):
        _config([_plain("x") | {"aggregator": "openrouter"}])
    with pytest.raises(ValidationError):
        _config([_plain("x") | {"source_type": "first_party", "aggregator": "openrouter"}])


def test_byok_and_local_rules() -> None:
    with pytest.raises(ValidationError):
        _config(
            [
                {
                    "model_name": "b",
                    "litellm_params": _plain()["litellm_params"],
                    "source_type": "byok",
                }
            ]
        )
    with pytest.raises(ValidationError):
        _config(
            [
                {
                    "model_name": "b",
                    "litellm_params": _plain()["litellm_params"],
                    "source_type": "byok",
                    "credential_owner": "sabiroute",
                }
            ]
        )
    with pytest.raises(ValidationError):
        _config(
            [
                {
                    "model_name": "l",
                    "litellm_params": {"model": "ollama/llama3", "api_base": "http://127.0.0.1:11434"},
                    "source_type": "local",
                    "price_source": "config_declared",
                }
            ]
        )


def test_openrouter_deployment_is_labelled_in_shipped_config() -> None:
    config = load_config(REPO / "config" / "config.yaml")
    by_name = {item.model_name: item for item in config.model_list}
    openrouter = by_name["sabiroute-openrouter"]
    assert openrouter.source_type == "upstream_aggregator"
    assert openrouter.aggregator == "openrouter"
    assert openrouter.credential_owner == "sabiroute"
    assert openrouter.price_source == "config_declared"
    assert openrouter.litellm_params.api_key == "os.environ/OPENROUTER_API_KEY"
    labelled = [name for name, item in by_name.items() if item.source_type is not None]
    assert labelled == ["sabiroute-openrouter"]
    assert config.source_typing.enabled is False
    example = yaml.safe_load((REPO / "config" / "litellm-proxy.example.yaml").read_text())
    entry = next(
        item for item in example["model_list"] if item["model_name"] == "sabiroute-openrouter"
    )
    assert entry["source_type"] == "upstream_aggregator"
    assert entry["credential_owner"] == "sabiroute"


def test_registry_copies_source_fields() -> None:
    registry = registry_from_config(_config([_aggregator(), _plain()]))
    agg = registry.get("agg")
    assert agg.source_type == "upstream_aggregator"
    assert agg.aggregator == "openrouter"
    assert agg.credential_owner == "sabiroute"
    assert agg.price_source == "config_declared"
    assert registry.get("plain").source_type is None


def _registry() -> ProviderRegistry:
    registry = ProviderRegistry()
    registry.register_provider(ProviderInfo(name="prov", display_name="Prov"))
    for name, source_type in (("agg", "upstream_aggregator"), ("plain", None)):
        registry.register(
            ProviderDeployment(
                name=name,
                provider="prov",
                model="prov/model",
                capabilities=DeploymentCapabilities(supported=frozenset({Capability.CHAT})),
                source_type=source_type,
                aggregator="openrouter" if source_type else None,
                credential_owner="sabiroute" if source_type else None,
            )
        )
    return registry


def test_filter_off_by_default_changes_nothing() -> None:
    router = Router(_registry())
    evaluation = router.evaluate_candidates(
        ["agg", "plain"], allowed_source_types=["first_party"]
    )
    assert evaluation.capability_excluded_deployments == {}
    assert evaluation.capability_eligible_deployments == ("agg", "plain")
    decision = router.choose_deployment(
        ["agg", "plain"], allowed_source_types=["first_party"]
    )
    assert decision.deployment == "agg"


def test_filter_enabled_excludes_on_declared_source_only() -> None:
    router = Router(_registry(), source_filter=SourceFilter(enabled=True))
    evaluation = router.evaluate_candidates(["agg", "plain"], allowed_source_types=["first_party"])
    assert evaluation.capability_excluded_deployments == {
        "agg": ("source:upstream_aggregator",)
    }
    assert evaluation.capability_eligible_deployments == ("plain",)
    unrestricted = router.evaluate_candidates(["agg", "plain"])
    assert unrestricted.capability_excluded_deployments == {}
    allowed = router.evaluate_candidates(["agg"], allowed_source_types=["upstream_aggregator"])
    assert allowed.capability_eligible_deployments == ("agg",)
    with pytest.raises(NoCapableDeploymentError):
        router.choose_deployment(["agg"], allowed_source_types=["first_party"])


def test_route_policy_parses_allowed_source_types(tmp_path: Path) -> None:
    (tmp_path / "r.yaml").write_text(
        "name: r\ndeployments:\n  - agg\nallowed_source_types:\n  - upstream_aggregator\n",
        encoding="utf-8",
    )
    policies = PolicyRegistry.from_directory(tmp_path, _registry())
    assert policies.get("r").allowed_source_types == frozenset({"upstream_aggregator"})
    (tmp_path / "bad.yaml").write_text(
        "name: bad\ndeployments:\n  - agg\nallowed_source_types:\n  - partner\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError):
        PolicyRegistry.from_directory(tmp_path, _registry())
