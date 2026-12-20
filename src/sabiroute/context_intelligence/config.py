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

from .contracts import LossClass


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
    #: Local (filesystem) backend directory; None -> SABIROUTE_RECOVERY_DIR
    #: else a per-host temp directory.
    local_path: str | None = None
    #: Prefix for keys in the redis backend.
    redis_prefix: str = "sabiroute:recovery:"
    #: Global capacity bounds.
    max_entries: int = Field(default=1000, gt=0)
    max_bytes: int = Field(default=8 * 1024 * 1024 * 1024, gt=0)
    #: Per-tenant quotas; None -> a quarter of the global bound so one
    #: tenant cannot exhaust storage and deny another.
    max_tenant_entries: int | None = Field(default=None, gt=0)
    max_tenant_bytes: int | None = Field(default=None, gt=0)
    model_config = ConfigDict(extra="forbid", frozen=True)

    @model_validator(mode="after")
    def _ttl_ordered(self) -> RecoveryConfig:
        if self.default_ttl_seconds > self.max_ttl_seconds:
            raise ValueError("recovery.default_ttl_seconds must not exceed max_ttl_seconds")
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
    """One optimizer entry inside the ``optimizers`` block (spec §4.2).

    Typed per review-r1 on PR #284: ``loss_class`` is the enum, and every
    key of the spec's published sample block is an accepted field, so the
    sole build authority's sample config loads under ``extra="forbid"``.
    """

    enabled: bool = True
    loss_class: LossClass = LossClass.LOSSLESS
    #: §4.2 spells the loss class ``mode:`` for the json optimizer; an
    #: explicit conflict between ``mode`` and ``loss_class`` is rejected.
    mode: LossClass | None = None
    # json
    remove_null_fields: bool | None = None
    remove_empty_fields: bool | None = None
    preserve_key_order: bool | None = None
    # logs
    deduplicate_repeated_lines: bool | None = None
    preserve_first_and_last_occurrence: bool | None = None
    preserve_timestamps: bool | None = None
    preserve_error_causes: bool | None = None
    # terminal
    summarize_known_commands: bool | None = None
    preserve_exit_code: bool | None = None
    preserve_stderr: bool | None = None
    # diffs
    preserve_hunks: bool | None = None
    preserve_file_paths: bool | None = None
    preserve_line_numbers: bool | None = None
    # semantic
    require_recovery: bool | None = None
    minimum_quality_score: float | None = Field(default=None, ge=0.0, le=1.0)
    allowed_content_types: list[str] | None = None
    model_config = ConfigDict(extra="forbid", frozen=True)

    def effective_loss_class(self) -> LossClass:
        return self.mode or self.loss_class


#: The optimizer names known to the build (spec §4.2). Any other name fails
#: validation at config load (spec §9 SCIE-01), never at request time.
KNOWN_OPTIMIZER_NAMES: frozenset[str] = frozenset(
    # ``dedup`` is the phase-67 (SCIE-04) lossless exact-content
    # deduplicator; the other five are the section 4.2 sample names.
    {"json", "logs", "terminal", "diffs", "dedup", "semantic", "mcp", "retrieval"}
)


class DeveloperOutputSettings(BaseModel):
    """SCIE-06 Developer Output Optimizer settings (phase 69, spec §6.3).

    Off by default and local to the developer integration: the gateway request
    path never reads this block. ``lossy_enabled`` opts in to the reversible
    lossy test-output summariser, which only runs through the SCIE-05
    recovery store and falls back to the original when the store is
    unavailable.
    """

    enabled: bool = False
    lossy_enabled: bool = False
    #: Recovery-object TTL for lossy summaries; None -> recovery default.
    ttl_seconds: int | None = Field(default=None, gt=0)
    model_config = ConfigDict(extra="forbid", frozen=True)


class CodebaseIntelligenceSettings(BaseModel):
    """SCIE-09 codebase intelligence settings (phase 72, spec §9 SCIE-09).

    Off by default: the supplied files are returned verbatim. Only the Python
    stdlib parser ships; no parser dependency is added.
    """

    enabled: bool = False
    retrieval_max_tokens: int = Field(default=1200, gt=0)
    map_max_tokens: int = Field(default=800, gt=0)
    top_k: int = Field(default=8, gt=0)
    ttl_seconds: int | None = Field(default=None, gt=0)
    model_config = ConfigDict(extra="forbid", frozen=True)


class QueryRetrievalSettings(BaseModel):
    """SCIE-08 query-aware context retrieval settings (phase 71, spec §6.7).

    Off by default: the complete sources are returned verbatim. Embedding /
    reranking adapters are interfaces only and default to ``"none"``; naming
    one is refused unless the owner sets ``allow_provider_calls=True``.
    """

    enabled: bool = False
    max_tokens: int = Field(default=1500, gt=0)
    top_k: int = Field(default=8, gt=0)
    max_span_lines: int = Field(default=12, gt=0)
    embedding_adapter: str = "none"
    reranker: str = "none"
    allow_provider_calls: bool = False
    ttl_seconds: int | None = Field(default=None, gt=0)
    model_config = ConfigDict(extra="forbid", frozen=True)


class InfrastructureCostSettings(BaseModel):
    """Infrastructure overhead priced per call, per output token and/or per second.

    Values are in micro-USD (or the ``currency`` named here, which must match
    the price table currency or the net saving is unknown). A field left
    ``None`` is an unknown component, never zero.
    """

    per_call_micro: str | None = None
    per_output_token_micro: str | None = None
    per_second_micro: str | None = None
    currency: str | None = None
    model_config = ConfigDict(extra="forbid", frozen=True)


class SemanticBackendSettings(BaseModel):
    """SCIE-11 semantic compression backend settings (phase 74, spec §9 SCIE-11).

    Optional and disabled by default. The default install never needs
    ``llmlingua``/``torch``; when the configured backend is unavailable the
    original content is returned. Only workloads in ``allowed_workloads`` whose
    content type is in ``evaluated_content_types`` are eligible, and protected
    content classes (spec §6.10) are never sent.
    """

    enabled: bool = False
    backend: str = "none"
    model: str = "llmlingua-2"
    revision: str | None = None
    tokenizer: str | None = None
    inference: str = "local"
    model_path: str | None = None
    device: str | None = None
    endpoint: str | None = None
    auth_env: str | None = None
    timeout_ms: int = Field(default=3000, gt=0)
    rate: float = Field(default=0.5, gt=0, le=1)
    max_input_tokens: int = Field(default=4000, gt=0)
    max_output_tokens: int = Field(default=4000, gt=0)
    max_calls_per_request: int = Field(default=1, gt=0)
    allowed_workloads: frozenset[str] = frozenset()
    evaluated_content_types: frozenset[str] = frozenset()
    min_quality_score: float = Field(default=0.35, gt=0, le=1)
    min_token_reduction: float = Field(default=0.2, gt=0, lt=1)
    ttl_seconds: int | None = Field(default=None, gt=0)
    #: Price hook: model -> {input_per_million, output_per_million, currency} the
    #: same shape as ``savings_ledger.PriceTable.from_mapping``.
    price_table: dict[str, dict[str, Any]] | None = None
    #: Infrastructure-overhead hook; None means overhead is unknown (net unknown).
    infrastructure_cost: InfrastructureCostSettings | None = None
    model_config = ConfigDict(extra="forbid", frozen=True)


class ConversationContextSettings(BaseModel):
    """SCIE-10 conversation context management settings (phase 73, spec §9 SCIE-10).

    Off by default: the managed conversation is returned byte-identical. When
    enabled, duplicate turns after the cache prefix are elided losslessly and
    budget-driven compaction replaces old turns with a labelled deterministic
    summary whose complete original is stored via SCIE-05 (``recovery_ref``).
    Model-assisted summarising is an explicit opt-in flag that is not used on
    the hot path: the summary stays deterministic and records provenance.
    """

    enabled: bool = False
    keep_recent_turns: int = Field(default=4, ge=0)
    summary_max_chars: int = Field(default=160, gt=0)
    reserve_tokens: int = Field(default=0, ge=0)
    context_window_overrides: dict[str, int] = Field(default_factory=dict)
    model_assisted_summary: bool = False
    ttl_seconds: int | None = Field(default=None, gt=0)
    model_config = ConfigDict(extra="forbid", frozen=True)


class McpOptimizerSettings(BaseModel):
    """SCIE-07 MCP Context Optimizer settings (phase 70, spec §6.6).

    Off by default; an optional integration boundary that never affects the
    provider request path. ``allow_fields`` is the default response field
    allowlist (None = every declared field), ``max_response_chars`` caps a
    projected response (projection lists it in the truncation metadata and
    stores the original for recovery), ``proxy_enabled`` opts in to the
    ``security.tool_firewall_proxy`` projection hook.
    """

    enabled: bool = False
    proxy_enabled: bool = False
    allow_fields: list[str] | None = None
    max_response_chars: int = Field(default=24_000, gt=0)
    ttl_seconds: int | None = Field(default=None, gt=0)
    model_config = ConfigDict(extra="forbid", frozen=True)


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
    developer_output: DeveloperOutputSettings = Field(default_factory=DeveloperOutputSettings)
    mcp_optimizer: McpOptimizerSettings = Field(default_factory=McpOptimizerSettings)
    query_retrieval: QueryRetrievalSettings = Field(default_factory=QueryRetrievalSettings)
    codebase_intelligence: CodebaseIntelligenceSettings = Field(
        default_factory=CodebaseIntelligenceSettings
    )
    conversation_context: ConversationContextSettings = Field(
        default_factory=ConversationContextSettings
    )
    semantic_backend: SemanticBackendSettings = Field(default_factory=SemanticBackendSettings)
    model_config = ConfigDict(extra="forbid", frozen=True)

    @model_validator(mode="before")
    @classmethod
    def _default_semantic_loss_class(cls, data: Any) -> Any:
        """One authority for loss classes (review-r1 HIGH on re-review).

        §4.2's semantic entry carries ``require_recovery`` and no loss-class
        key; §6.5 rule 1 forbids lossy work without recovery. So ``semantic``
        defaults to irreversible when the block does not say otherwise —
        the default cannot silently be lossless.
        """

        if not isinstance(data, dict):
            return data
        optimizers = data.get("optimizers")
        if isinstance(optimizers, dict):
            # Review-r1 LOW on re-review 2: never mutate the caller's
            # mapping — copy before any write.
            patched = False
            result: dict[str, Any] = {}
            for name, entry in optimizers.items():
                if (
                    name == "semantic"
                    and isinstance(entry, dict)
                    and "loss_class" not in entry
                    and "mode" not in entry
                ):
                    entry = {**entry, "loss_class": "irreversible_lossy"}
                    patched = True
                result[name] = entry
            if patched:
                data = {**data, "optimizers": result}
        return data

    @model_validator(mode="after")
    def _validate_intelligence(self) -> ContextIntelligenceSettings:
        unknown = sorted(set(self.optimizers) - KNOWN_OPTIMIZER_NAMES)
        if unknown:
            raise ValueError(f"unknown SCIE optimizers: {', '.join(unknown)}")
        for name, entry in self.optimizers.items():
            if entry.mode is not None and entry.mode is not entry.loss_class:
                raise ValueError(
                    f"optimizer {name}: mode ({entry.mode.value}) conflicts with "
                    f"loss_class ({entry.loss_class.value})"
                )
        lossy = [
            name
            for name, entry in self.optimizers.items()
            if entry.enabled and entry.effective_loss_class() is not LossClass.LOSSLESS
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
        return self
