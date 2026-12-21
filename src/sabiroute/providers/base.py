from __future__ import annotations

import os
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from ..capabilities import DeploymentCapabilities

_ENV_PREFIX = "os.environ/"


class MissingCredentialError(RuntimeError):
    """Raised when a deployment's credential environment variable is not set."""


def _resolve_env_reference(value: Any) -> Any:
    """Resolve ``os.environ/NAME`` strings into their environment values."""

    if not isinstance(value, str) or not value.startswith(_ENV_PREFIX):
        return value

    name = value.removeprefix(_ENV_PREFIX)
    resolved = os.environ.get(name)
    if resolved is None:
        raise MissingCredentialError(f"Environment variable '{name}' is not set.")

    return resolved


@dataclass(frozen=True, slots=True)
class ProviderDeployment:
    """
    Immutable description of one LiteLLM-backed deployment.

    Credentials are stored as environment variable names and resolved
    lazily at the LiteLLM call boundary, keeping secrets out of config
    snapshots and logs. ``api_key`` holds a literal key only when the
    configuration did not use an environment reference.
    """

    name: str
    provider: str
    model: str
    api_key_env: str | None = None
    api_key: str | None = None
    api_base: str | None = None
    metadata: dict[str, Any] | None = None
    input_cost_per_million_tokens: Decimal | None = None
    output_cost_per_million_tokens: Decimal | None = None
    capabilities: DeploymentCapabilities = DeploymentCapabilities()
    #: FS-006 phase 35 (work item 5): the deployment's context window, **in
    #: provider tokens**, threaded from ``DeploymentConfig``. ``None`` means
    #: undeclared: the memory context recheck skips and logs, never guesses.
    context_window: int | None = None
    #: FS-010 phase 41: ``"local"`` marks a provider on this machine. A local
    #: deployment is excluded from normal route selection and reachable only
    #: through ``local_fallback.providers``. ``None`` means an ordinary provider.
    kind: str | None = None
    #: FS-010: ``"local"`` means the call carries no provider cost. It is not a
    #: free cloud call and must not be summed into cloud spend (spec §7).
    cost_basis: str | None = None
    #: C0: declared origin of this deployment. ``None`` means legacy
    #: first-party behaviour. Never inferred from an aggregator's real upstream.
    source_type: str | None = None
    aggregator: str | None = None
    credential_owner: str | None = None
    price_source: str | None = None

    @property
    def is_local(self) -> bool:
        """True when this deployment is a local-model fallback target."""
        return self.kind == "local"

    def as_litellm_params(self) -> dict[str, Any]:
        """
        Convert this deployment into LiteLLM SDK parameters.

        ``os.environ/NAME`` references are resolved here. That form is
        only meaningful in LiteLLM proxy config files — the SDK call
        itself must receive the real secret.
        """

        params: dict[str, Any] = {
            "model": self.model,
        }

        if self.api_key_env is not None:
            params["api_key"] = _resolve_env_reference(f"{_ENV_PREFIX}{self.api_key_env}")
        elif self.api_key is not None:
            params["api_key"] = self.api_key

        if self.api_base is not None:
            params["api_base"] = _resolve_env_reference(self.api_base)

        if self.metadata:
            for key, value in self.metadata.items():
                params[key] = _resolve_env_reference(value)

        return params


@dataclass(frozen=True, slots=True)
class ProviderInfo:
    """
    Metadata describing a provider.
    """

    name: str
    display_name: str
    native_litellm: bool = True
    enabled: bool = True
