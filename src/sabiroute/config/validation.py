from __future__ import annotations

import os
import re

from pydantic import BaseModel, ConfigDict, Field, field_validator

from ..security.outbound import OutboundUrlError, validate_outbound_url
from .models import SabiRouteConfig

_ENV_REFERENCE_PATTERN = re.compile(r"^os\.environ/[A-Za-z_][A-Za-z0-9_]*$")
# Explicit, default-off opt-in for literal *marked test* credentials only.
TEST_CREDENTIAL_OPT_IN_ENV_VAR = "SABIROUTE_ALLOW_TEST_CREDENTIALS"
_TEST_CREDENTIAL_OPT_IN_ENABLED = {"1", "true", "yes", "on"}
_TEST_CREDENTIAL_OPT_IN_DISABLED = {"0", "false", "no", "off"}
_ENV_REFERENCE_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class ConfigValidationError(ValueError):
    """Raised when SabiRoute configuration fails semantic validation."""


def validate_config(
    config: SabiRouteConfig,
    *,
    allow_test_credentials: bool | None = None,
) -> SabiRouteConfig:
    """
    Validate SabiRoute configuration after Pydantic parsing.

    This function performs semantic checks that are more specific
    to SabiRoute than basic Pydantic type validation.
    """

    allow_test = (
        _allow_test_credentials_from_env()
        if allow_test_credentials is None
        else allow_test_credentials
    )

    if not config.model_list:
        raise ConfigValidationError("model_list must contain at least one deployment.")

    aliases: set[str] = set()

    for deployment in config.model_list:
        if not deployment.model_name.strip():
            raise ConfigValidationError(
                "Every deployment must have a non-empty model_name."
            )

        if deployment.model_name in aliases:
            raise ConfigValidationError(
                f"Duplicate model_name detected: {deployment.model_name!r}"
            )

        aliases.add(deployment.model_name)

        model = deployment.litellm_params.model.strip()

        if not model:
            raise ConfigValidationError(
                f"Deployment {deployment.model_name!r} has an empty LiteLLM model."
            )

        api_key = deployment.litellm_params.api_key

        if api_key is not None and api_key.startswith("os.environ/"):
            if not _ENV_REFERENCE_PATTERN.match(api_key):
                raise ConfigValidationError(
                    f"Invalid environment reference in "
                    f"{deployment.model_name!r}: {api_key!r}"
                )
        elif api_key is not None:
            # Literal secrets are always rejected (never echoed). Marked
            # test credentials need the explicit default-off opt-in.
            if _is_test_credential(api_key):
                if not allow_test:
                    raise ConfigValidationError(
                        f"Deployment {deployment.model_name!r} embeds a literal "
                        f"test credential; literal test credentials are disabled "
                        f"by default. Set {TEST_CREDENTIAL_OPT_IN_ENV_VAR}=1 to "
                        f"allow them for controlled local testing only, or use "
                        f"an 'os.environ/VAR_NAME' reference instead."
                    )
            else:
                raise ConfigValidationError(
                    f"Deployment {deployment.model_name!r} embeds a literal "
                    f"api_key; use an 'os.environ/VAR_NAME' reference instead."
                )

    if config.litellm_settings.request_timeout <= 0:
        raise ConfigValidationError(
            "litellm_settings.request_timeout must be greater than zero."
        )

    _validate_webhooks(getattr(config, "webhooks", None))

    return config


#: The only events the dispatcher can emit (FS-002). A typo in config is a
#: startup error, not an endpoint that silently never receives anything.
WEBHOOK_EVENTS = frozenset(
    {"request.failed", "budget.exhausted", "deployment.cooldown"}
)


def _allow_test_credentials_from_env(raw: str | None = None) -> bool:
    """Resolve the opt-in: unset/blank=off, garbage=fail loudly (no echo)."""
    value = os.environ.get(TEST_CREDENTIAL_OPT_IN_ENV_VAR) if raw is None else raw
    if value is None:
        return False
    token = value.strip().lower()
    if not token:
        return False
    if token in _TEST_CREDENTIAL_OPT_IN_ENABLED:
        return True
    if token in _TEST_CREDENTIAL_OPT_IN_DISABLED:
        return False
    raise ConfigValidationError(
        f"{TEST_CREDENTIAL_OPT_IN_ENV_VAR} must be one of '1', 'true', 'yes', "
        f"'on', '0', 'false', 'no', 'off' (case-insensitive); got an "
        f"unrecognized value."
    )


def _validate_webhooks(webhooks: object) -> None:
    """Validate the webhooks section. Never echoes a URL or secret value."""

    endpoints = getattr(webhooks, "endpoints", ())
    enabled = bool(getattr(webhooks, "enabled", False))

    if enabled and not endpoints:
        raise ConfigValidationError(
            "webhooks.enabled is true but no endpoints are configured."
        )

    seen: set[str] = set()

    for endpoint in endpoints:
        name = endpoint.name

        if name in seen:
            raise ConfigValidationError(f"Duplicate webhook endpoint name: {name!r}")

        seen.add(name)

        try:
            validate_outbound_url(endpoint.url, allowed_schemes=("https",))
        except OutboundUrlError:
            # The URL is not echoed: it may carry a token in its path.
            raise ConfigValidationError(
                f"Webhook endpoint {name!r} must use an https:// URL."
            ) from None

        if not _ENV_REFERENCE_NAME.match(endpoint.secret_env):
            raise ConfigValidationError(
                f"Webhook endpoint {name!r} has an invalid secret_env; it must "
                "name an environment variable (A-Z, digits and underscores)."
            )

        unknown = sorted(set(endpoint.events) - WEBHOOK_EVENTS)

        if unknown:
            raise ConfigValidationError(
                f"Webhook endpoint {name!r} subscribes to unknown event(s): "
                f"{', '.join(unknown)}. Known events: "
                f"{', '.join(sorted(WEBHOOK_EVENTS))}."
            )


def _is_test_credential(value: str) -> bool:
    """Recognize explicitly marked non-secret test credentials.

    Only values that cannot be confused with a real provider secret are
    accepted: the ``sk-test-`` / ``sk-literal-test`` prefixes used by this
    repository's own test suite. Anything else is treated as a secret.
    """
    candidate = value.strip()
    if candidate != value:
        return False
    return candidate.startswith(("sk-test-", "sk-test_", "sk-literal-test"))


# --- R6.3 / I5: the optimisation policy -------------------------------------
#
# Track A protected file. The block below was added in 68bde1f and is DECLARED here,
# not justified by the cited grant. Owner Row B (2026-11-17, contract §10) ratifies
# those 91 lines. They are not reverted.
#
# The comment 68bde1f left here cited the "B2 grant of EXECUTIONER-WORK-ORDER-2 (owner
# authorisation, tranche 2)". That work order DOES exist -- it is
# artifacts/sprint-phoenix-2/EXECUTIONER-WORK-ORDER-2.md, whose :130 heading defines B2
# as "R6.3: the optimisation policy" landing in this file, and whose :226 says to touch
# this file "only inside the B2 grant". It is untracked, it predates 68bde1f by three
# hours, and its own section 1 makes it INERT until the owner grants the tranche. No
# tranche-2 grant existed at that point, so the cited authorisation was never discharged.
# That is why the 91 lines were unratified then -- the grant's absence, not a document's
# non-existence. Owner Row B (contract §10) ratifies them on 2026-11-17.
# The same work order's section B2 also reserved ``max_ratio`` to the owner as an OWNER
# SLOT and instructed the executor to leave it unset, which 68bde1f did not do.
#
# Note that ``B2`` is overloaded in this repository and the two senses must not be
# merged: the R6.6 semantic-evaluation gate (NOT AUTHORISED) is a different B2 from this
# work order's tranche B2.
#
# The values below are set by owner decisions D1 and D2, approved by the owner on
# 2026-11-17 and recorded in artifacts/sprint-phoenix/D1-D7-OWNER-APPROVAL.md. That
# approval -- not a work-order grant -- is the authority for this edit. The decision
# sheet itself (OWNER-DECISION-SHEET-R6.1.md:5) recommends and authorises nothing.
#
# ``max_ratio`` was an OWNER SLOT (``None``). D2 sets it to 0.50 over the range
# 0.25..1.0, because a ``None`` ceiling can never reject anything and so can never be
# shown to regress. D1 likewise replaces the I2 budget slots with configurable values.

class OptimizationPolicy(BaseModel):
    """The optimisation policy, loaded once at startup and frozen after load.

    A mid-request flip would split one reservation across two requests, so the
    object is frozen and is never re-read during a request.
    """

    enabled: bool = False
    strategy: str = "none"
    version: int = Field(default=1, ge=1)
    max_ratio: float | None = 0.50
    latency_budget_ms: float = 150.0
    byte_budget_ratio: float = 1.25
    model_config = ConfigDict(extra="forbid", frozen=True)

    @field_validator("max_ratio")
    @classmethod
    def _validate_max_ratio(cls, value: float | None) -> float | None:
        if value is None:
            return value
        # Bounds shrinkage only. There is no expansion knob.
        if not 0.25 <= value <= 1.0:
            raise ValueError("max_ratio must be between 0.25 and 1.0")
        return value

    @field_validator("latency_budget_ms")
    @classmethod
    def _validate_latency_budget(cls, value: float) -> float:
        if not value > 0.0:
            raise ValueError("latency_budget_ms must be greater than 0")
        return value

    @field_validator("byte_budget_ratio")
    @classmethod
    def _validate_byte_budget_ratio(cls, value: float) -> float:
        if not value >= 1.0:
            raise ValueError("byte_budget_ratio must be at least 1.0")
        return value

class RouteOptimizationOverride(BaseModel):
    """A per-route override of the global optimisation policy."""

    enabled: bool | None = None
    strategy: str | None = None
    max_ratio: float | None = None
    model_config = ConfigDict(extra="forbid", frozen=True)

    @field_validator("max_ratio")
    @classmethod
    def _validate_max_ratio(cls, value: float | None) -> float | None:
        if value is None:
            return value
        if not 0.25 <= value <= 1.0:
            raise ValueError("max_ratio must be between 0.25 and 1.0")
        return value

class OptimizationSettings(BaseModel):
    """The global policy plus any per-route overrides."""

    policy: OptimizationPolicy = Field(default_factory=OptimizationPolicy)
    routes: dict[str, RouteOptimizationOverride] = Field(default_factory=dict)
    model_config = ConfigDict(extra="forbid", frozen=True)

def load_optimization_settings(raw: object) -> OptimizationSettings:
    """Parse and validate optimisation settings.

    Invalid configuration is a **startup failure**, not a runtime degrade: a
    policy that cannot be understood must not silently become "off" at request
    time, because that would hide a misconfiguration behind a working service.
    """
    if raw is None:
        return OptimizationSettings()
    if not isinstance(raw, dict):
        raise ConfigValidationError("optimization settings must be a mapping")
    try:
        return OptimizationSettings.model_validate(raw)
    except Exception as exc:  # pydantic ValidationError and friends
        raise ConfigValidationError(f"invalid optimization settings: {exc}") from exc

def resolve_optimization_policy(
    settings: OptimizationSettings, route: str | None
) -> OptimizationPolicy:
    """Return the effective policy for one route, applying any override."""
    base = settings.policy
    if route is None or route not in settings.routes:
        return base
    override = settings.routes[route]
    return OptimizationPolicy(
        enabled=base.enabled if override.enabled is None else override.enabled,
        strategy=base.strategy if override.strategy is None else override.strategy,
        version=base.version,
        max_ratio=base.max_ratio if override.max_ratio is None else override.max_ratio,
        latency_budget_ms=base.latency_budget_ms,
        byte_budget_ratio=base.byte_budget_ratio,
    )
