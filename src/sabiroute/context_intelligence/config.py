"""The ``context_intelligence`` configuration block (spec §4.2).

Opt-in: an absent block means disabled and behaviour is identical to a
deployment without this package. Validation rejects unknown modes, negative
limits, invalid TTLs, unknown optimizer names and incompatible settings; the
checks live here so they fire at config load, never at request time.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .errors import InvalidPolicy


class ScieMode(StrEnum):
    """Operating modes, most restrictive first (§4.3)."""

    OBSERVE = "observe"
    SAFE = "safe"
    BALANCED = "balanced"
    AGGRESSIVE = "aggressive"


#: Restrictiveness order: a lower index is the more restrictive mode.
MODE_RESTRICTIVENESS: dict[ScieMode, int] = {
    ScieMode.OBSERVE: 0,
    ScieMode.SAFE: 1,
    ScieMode.BALANCED: 2,
    ScieMode.AGGRESSIVE: 3,
}


class BudgetsConfig(BaseModel):
    """Time and size budgets (§4.2). Negative or zero limits are rejected."""

    max_inspection_ms: int = Field(default=25, gt=0)
    max_optimization_ms: int = Field(default=150, gt=0)
    max_request_bytes: int = Field(default=8_388_608, gt=0)
    max_recovery_object_bytes: int = Field(default=33_554_432, gt=0)
    minimum_expected_token_savings: int = Field(default=64, ge=0)
    minimum_expected_cost_savings_ratio: float = Field(default=0.02, ge=0.0, le=1.0)
    model_config = ConfigDict(extra="forbid", frozen=True)


class TokenAccountingConfig(BaseModel):
    """Estimator selection (§4.2). SCIE-02 owns the implementations."""

    estimator: str = "provider_tokenizer_when_available"
    fallback_estimator: str = "conservative"
    record_estimates: bool = True
    prefer_provider_reported_usage: bool = True
    model_config = ConfigDict(extra="forbid", frozen=True)


class CacheConfig(BaseModel):
    """Cache-awareness settings (§4.2). SCIE-03/TE-2 own the behaviour."""

    preserve_stable_prefix: bool = True
    allow_prefix_mutation: bool = False
    prefer_cache_reuse_over_small_savings: bool = True
    provider_specific_controls: bool = True
    record_cache_read_tokens: bool = True
    record_cache_write_tokens: bool = True
    model_config = ConfigDict(extra="forbid", frozen=True)


class RecoveryBackend(StrEnum):
    LOCAL = "local"
    REDIS = "redis"
    POSTGRES = "postgres"
    OBJECT_STORAGE = "object_storage"


class TenantIsolation(StrEnum):
    STRICT = "strict"
    LEGACY = "legacy"


class RecoveryConfig(BaseModel):
    """Recovery-object settings (§4.2). TTLs must be positive and ordered."""

    enabled: bool = True
    backend: RecoveryBackend = RecoveryBackend.LOCAL
    encrypt_at_rest: bool = True
    default_ttl_seconds: int = Field(default=86_400, gt=0)
    max_ttl_seconds: int = Field(default=604_800, gt=0)
    require_recovery_for_lossy: bool = True
    tenant_isolation: TenantIsolation = TenantIsolation.STRICT
    model_config = ConfigDict(extra="forbid", frozen=True)

    @model_validator(mode="after")
    def _ttl_ordered(self) -> RecoveryConfig:
        if self.default_ttl_seconds > self.max_ttl_seconds:
            raise ValueError(
                "recovery.default_ttl_seconds must not exceed max_ttl_seconds"
            )
        return self


class SafetyConfig(BaseModel):
    """Protected content classes (§4.2); all guards default on."""

    protect_code: bool = True
    protect_json: bool = True
    protect_secrets: bool = True
    protect_system_instructions: bool = True
    protect_tool_schemas: bool = True
    protect_legal_and_policy_text: bool = True
    reject_unknown_content_type_for_lossy: bool = True
    model_config = ConfigDict(extra="forbid", frozen=True)


class OptimizerConfig(BaseModel):
    """One optimizer entry inside the ``optimizers`` block."""

    enabled: bool = True
    loss_class: str = "lossless"
    model_config = ConfigDict(extra="forbid", frozen=True)


#: The optimizer names known to the build (spec §4.2). Any other name fails
#: validation at config load (spec §9 SCIE-01), never at request time.
KNOWN_OPTIMIZER_NAMES: frozenset[str] = frozenset(
    {"json", "logs", "terminal", "diffs", "semantic"}
)


class ContextIntelligenceSettings(BaseModel):
    """The root ``context_intelligence`` block (spec §4.2). Off by default."""

    enabled: bool = False
    mode: ScieMode = ScieMode.OBSERVE
    fail_open: bool = True
    budgets: BudgetsConfig = Field(default_factory=BudgetsConfig)
    token_accounting: TokenAccountingConfig = Field(default_factory=TokenAccountingConfig)
    cache: CacheConfig = Field(default_factory=CacheConfig)
    recovery: RecoveryConfig = Field(default_factory=RecoveryConfig)
    safety: SafetyConfig = Field(default_factory=SafetyConfig)
    optimizers: dict[str, OptimizerConfig] = Field(default_factory=dict)
    model_config = ConfigDict(extra="forbid", frozen=True)

    @model_validator(mode="after")
    def _validate_intelligence(self) -> ContextIntelligenceSettings:
        unknown = sorted(set(self.optimizers) - KNOWN_OPTIMIZER_NAMES)
        if unknown:
            raise ValueError(f"unknown SCIE optimizers: {', '.join(unknown)}")
        lossy = [
            name
            for name, entry in self.optimizers.items()
            if entry.enabled and entry.loss_class != "lossless"
        ]
        if lossy and not (self.recovery.enabled and self.recovery.require_recovery_for_lossy):
            # §6.5 rule 1: no lossy transform without a valid recovery object.
            raise ValueError(
                "lossy SCIE optimizers require recovery.enabled with "
                "recovery.require_recovery_for_lossy"
            )
        if lossy and self.mode is ScieMode.OBSERVE:
            # observe inspects and reports only; it never enables a transform.
            raise ValueError("observe mode cannot enable lossy SCIE optimizers")
        if self.mode is not ScieMode.OBSERVE and not self.recovery.enabled:
            lossy_any = any(
                entry.enabled and entry.loss_class != "lossless"
                for entry in self.optimizers.values()
            )
            if lossy_any:
                raise ValueError("recovery must be enabled when lossy optimizers exist")
        return self

    @classmethod
    def parse(cls, raw: dict[str, Any] | None) -> ContextIntelligenceSettings:
        """Parse one block, converting pydantic faults into ``InvalidPolicy``.

        Called from config load so a bad block is a startup failure with a
        SCIE code, not a request-time surprise.
        """

        if raw is None:
            return cls()
        try:
            return cls.model_validate(raw)
        except Exception as exc:  # noqa: BLE001 — pydantic raises several types
            raise InvalidPolicy(
                "invalid context_intelligence configuration",
                detail={"source": type(exc).__name__},
            ) from exc
