"""Typed configuration models for SabiRoute and LiteLLM."""

from __future__ import annotations

import ipaddress
import re
from decimal import Decimal
from typing import Any, Literal, cast
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..agent_protocols.a2a import A2ASettings
from ..agent_protocols.acp import AcpSettings
from ..billing.currency import is_iso_currency
from ..capabilities import Capability, CapabilityDeclaration
from ..context_intelligence.cache import CacheAlignmentConfig
from ..context_intelligence.config import ContextIntelligenceSettings
from ..security.audit import AuditConfig
from ..security.oidc import OidcSettings
from ..security.tenant_oidc import TenantOidcSettings

#: Hosts that mean "this machine". FS-010 §5 refuses a ``kind: local``
#: deployment whose ``api_base`` resolves anywhere else.
_LOOPBACK_HOSTS: frozenset[str] = frozenset(
    {"localhost", "127.0.0.1", "::1", "0.0.0.0", "[::1]"}
)


def _is_loopback_url(url: str) -> bool:
    """True when ``url``'s host is a loopback name or address.

    Deliberately literal: no DNS resolution, because a name that resolves to
    loopback today may not tomorrow, and config validation must be
    deterministic. A hostname that is not one of the loopback spellings is
    treated as remote.
    """
    from urllib.parse import urlsplit

    try:
        host = urlsplit(url).hostname
    except ValueError:
        return False
    if not host:
        return False
    return host.lower() in _LOOPBACK_HOSTS

#: SEC-04: hosts that are never a legitimate provider endpoint. Link-local
#: (169.254.0.0/16, fe80::/10) carries the cloud metadata services
#: (169.254.169.254, fd00:ec2::254); ``metadata.google.internal`` is the
#: GCP name for the same thing. A provider ``api_base`` pointing there is
#: an SSRF surface, not a provider.
_METADATA_HOSTS: frozenset[str] = frozenset(
    {
        "metadata.google.internal",
        "metadata.goog",
        "instance-data",
        "metadata",
    }
)

#: SEC-04: address ranges that are never a legitimate provider endpoint.
#: Link-local carries the cloud metadata services; the two /32 and /128
#: entries are the Alibaba Cloud and AWS IPv6 metadata addresses, which sit
#: outside link-local and would otherwise pass.
_BLOCKED_NETWORKS: tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, ...] = (
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("100.100.100.200/32"),
    ipaddress.ip_network("fd00:ec2::254/128"),
    ipaddress.ip_network("fe80::/10"),
)


def _is_link_local_or_metadata(host: str) -> bool:
    """True for link-local, metadata and unspecified addresses/names."""
    import ipaddress

    bare = host.strip("[]").lower()
    if bare in _METADATA_HOSTS:
        return True
    try:
        address = ipaddress.ip_address(bare)
    except ValueError:
        return False
    if address.is_link_local or address.is_unspecified:
        return True
    for network in _BLOCKED_NETWORKS:
        if address.version == network.version and address in network:
            return True
    # IPv4-mapped IPv6 (::ffff:169.254.169.254) is the same address.
    mapped = getattr(address, "ipv4_mapped", None)
    if mapped is not None:
        return bool(mapped.is_link_local or mapped.is_unspecified)
    return False


def _is_internal_host(host: str) -> bool:
    """True for a host that is this machine or a private network.

    A single-label name (``litellm``, ``upstream``) is a Compose service
    name or a hosts-file entry, not a public endpoint. RFC1918 and ULA
    addresses are the operator's own network. Cleartext to any of these is
    a deployment choice; cleartext to the public internet is not.
    """
    import ipaddress

    bare = host.strip("[]").lower()
    if "." not in bare and ":" not in bare:
        return True
    try:
        address = ipaddress.ip_address(bare)
    except ValueError:
        return False
    mapped = getattr(address, "ipv4_mapped", None)
    if mapped is not None:
        address = mapped
    return bool(address.is_loopback or address.is_private)


def validate_provider_base_url(url: str) -> str:
    """SEC-04: refuse a provider ``api_base`` that is not a safe endpoint.

    Rules, all deterministic (no DNS resolution, so validation cannot be
    steered by a name that resolves differently later):

    * scheme must be ``http`` or ``https`` — ``file:``, ``ftp:``, ``gopher:``
      and bare host:port strings are refused;
    * a host is required;
    * link-local, unspecified and cloud-metadata hosts are refused
      (``169.254.169.254``, ``fe80::/10``, ``::ffff:169.254.169.254``,
      ``metadata.google.internal``, ``0.0.0.0``, ``::``);
    * plain ``http`` is allowed only to this machine or a private network
      (loopback, RFC1918, ULA, or a single-label service name) — a public
      provider over cleartext would send the API key in the clear.
    """
    from urllib.parse import urlsplit

    try:
        parts = urlsplit(url)
    except ValueError as exc:
        raise ValueError(f"api_base is not a valid URL: {exc}") from exc
    scheme = (parts.scheme or "").lower()
    if scheme not in {"http", "https"}:
        raise ValueError(
            f"api_base must use http or https, got {parts.scheme or 'no scheme'!r}"
        )
    host = parts.hostname
    if not host:
        raise ValueError("api_base must name a host")
    if _is_link_local_or_metadata(host):
        raise ValueError(
            f"api_base host {host!r} is link-local or a metadata endpoint; refused"
        )
    if scheme == "http" and not _is_internal_host(host):
        raise ValueError(
            f"api_base {url!r} uses plain http to a public host; use https"
        )
    return url


class LiteLLMParams(BaseModel):
    """Parameters for one LiteLLM model deployment."""

    model: str
    api_key: str | None = None
    api_base: str | None = None
    account_id: str | None = None
    model_config = ConfigDict(extra="allow", frozen=True)

    @field_validator("api_base")
    @classmethod
    def validate_api_base(cls, value: str | None) -> str | None:
        """SEC-04: refuse a base URL that is not a plain http(s) provider.

        ``api_base`` is operator-supplied and the gateway dials it on every
        request, so an unvalidated value is a server-side request forgery
        surface: a config that names a link-local or cloud-metadata address
        turns the gateway into a proxy for the host's credentials. The check
        is literal and does no DNS resolution, so validation stays
        deterministic and a name that resolves somewhere else later is not
        silently trusted.
        """
        if value is None:
            return None
        return validate_provider_base_url(value)


class DeploymentConfig(BaseModel):
    """One public provider alias and the LiteLLM route behind it."""

    model_name: str
    litellm_params: LiteLLMParams
    input_cost_per_million_tokens: Decimal | None = Field(default=None, ge=0)
    output_cost_per_million_tokens: Decimal | None = Field(default=None, ge=0)
    capabilities: dict[Capability, CapabilityDeclaration] | None = None
    #: FS-002 optional per-deployment evidence block, keyed by capability name.
    #: Declared explicitly so it validates at startup like every other config
    #: section instead of riding through ``extra="allow"`` unvalidated. Absent
    #: means the evidence layer stays unconfigured and declarations alone
    #: continue to admit a capability.
    capability_evidence: dict[str, dict[str, Any]] | None = None
    #: FS-003 cost provenance (spec line 88). ``price_version`` is the
    #: owner-supplied label identifying which prices produced a cost, so a past
    #: settlement can be re-explained against the prices it used.
    price_version: str | None = None
    #: FS-006 phase 35 (work item 5): the deployment's context window, **in
    #: provider tokens**. The only other estimator in the codebase
    #: (``security.budgets.estimate_input_tokens``) is byte-based and the two
    #: must never be confused. Null means undeclared: the memory context
    #: recheck skips and logs, it is never guessed.
    context_window: int | None = Field(default=None, ge=1)
    #: Per-deployment currency override. Null means unknown, never an implied
    #: unit; a disagreement with the config default makes the cost unknown.
    currency: str | None = None
    #: FS-010 phase 41: ``local`` marks a provider that runs on this machine.
    #: A local deployment is reachable only through ``local_fallback.providers``
    #: and is excluded from normal route selection, so it can never be picked
    #: as a primary route by accident. Null means an ordinary cloud provider.
    kind: str | None = None
    #: FS-010: how a call's cost is accounted. ``local`` means "no provider
    #: cost", which is not the same as a free cloud call (spec §7).
    cost_basis: str | None = None
    #: C0 (Operation Compass, Phase 57 boundary): declared origin of this
    #: deployment. Absent means legacy ``first_party``. Validated at load;
    #: never inferred from the upstream provider's real identity.
    source_type: Literal["first_party", "upstream_aggregator", "local", "byok"] | None = None
    #: Upstream aggregator identifier when ``source_type`` is
    #: ``upstream_aggregator`` (for example ``openrouter``). Null otherwise.
    aggregator: str | None = None
    #: Who holds the upstream credential. Required for aggregator and BYOK
    #: sources. Aggregator credentials with owner ``sabiroute`` must be
    #: environment references, never literals in config.
    credential_owner: Literal["sabiroute", "upstream", "tenant"] | None = None
    #: Where the declared price numbers came from. Absent stays unknown.
    price_source: (
        Literal["litellm_map", "config_declared", "provider_reported", "none"] | None
    ) = None
    model_config = ConfigDict(extra="allow", frozen=True)

    @field_validator("kind")
    @classmethod
    def validate_kind(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip().lower()
        if normalized != "local":
            raise ValueError(
                "kind must be 'local' when set; omit it for a cloud provider"
            )
        return normalized

    @field_validator("cost_basis")
    @classmethod
    def validate_cost_basis(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip().lower()
        if normalized != "local":
            raise ValueError(
                "cost_basis must be 'local' when set; omit it for a priced provider"
            )
        return normalized

    @model_validator(mode="after")
    def validate_source_typing(self) -> DeploymentConfig:
        """C0: declared source identity rules (AR-OD-A3, AR-OD-A5)."""
        source_type = self.source_type
        if source_type is None:
            if self.aggregator is not None:
                raise ValueError(
                    f"deployment {self.model_name!r} declares an aggregator "
                    "without source_type 'upstream_aggregator'"
                )
            return self
        aggregator = self.aggregator
        if aggregator is not None:
            aggregator = aggregator.strip().lower()
            if not aggregator or not all(
                part and part.replace("_", "").replace("-", "").isalnum()
                for part in aggregator.split(".")
            ):
                raise ValueError(
                    f"deployment {self.model_name!r} has an invalid aggregator identifier"
                )
            object.__setattr__(self, "aggregator", aggregator)
        if source_type == "upstream_aggregator":
            if aggregator is None:
                raise ValueError(
                    f"deployment {self.model_name!r} with source_type "
                    "'upstream_aggregator' must declare aggregator"
                )
            if self.credential_owner not in {"sabiroute", "upstream"}:
                raise ValueError(
                    f"deployment {self.model_name!r} with source_type "
                    "'upstream_aggregator' must declare credential_owner "
                    "'sabiroute' or 'upstream'"
                )
            if self.credential_owner == "sabiroute":
                reference = self.litellm_params.api_key
                if not isinstance(reference, str) or not reference.startswith("os.environ/"):
                    raise ValueError(
                        f"deployment {self.model_name!r}: SabiRoute-held aggregator "
                        "credentials must be environment references (os.environ/NAME)"
                    )
                if not reference.removeprefix("os.environ/").strip():
                    raise ValueError(
                        f"deployment {self.model_name!r}: aggregator credential "
                        "environment reference is empty"
                    )
        else:
            if aggregator is not None:
                raise ValueError(
                    f"deployment {self.model_name!r} declares aggregator but "
                    "source_type is not 'upstream_aggregator'"
                )
            if source_type == "byok" and self.credential_owner != "tenant":
                raise ValueError(
                    f"deployment {self.model_name!r} with source_type 'byok' "
                    "must declare credential_owner 'tenant'"
                )
            if source_type == "local":
                if self.credential_owner not in {None, "tenant"}:
                    raise ValueError(
                        f"deployment {self.model_name!r} with source_type 'local' "
                        "cannot declare that credential owner"
                    )
                if self.price_source not in {None, "none"}:
                    raise ValueError(
                        f"deployment {self.model_name!r} with source_type 'local' "
                        "must use price_source 'none' or omit it"
                    )
            if source_type == "first_party" and self.credential_owner not in {None, "sabiroute"}:
                raise ValueError(
                    f"deployment {self.model_name!r} with source_type 'first_party' "
                    "cannot declare that credential owner"
                )
        return self

    @model_validator(mode="after")
    def validate_local_deployment(self) -> DeploymentConfig:
        """FS-010 §5: a ``kind: local`` deployment is loopback-only and keyless.

        "Local" means this machine. A remote endpoint wearing the label is a
        normal provider, and a local provider that names an API key is either
        mislabelled or leaking a credential into a config that should not
        carry one. Both are refused at load rather than at request time.
        """
        if self.kind != "local":
            return self

        base_url = self.litellm_params.api_base
        if not base_url:
            raise ValueError(
                f"local deployment {self.model_name!r} must declare "
                "litellm_params.api_base"
            )
        if not _is_loopback_url(base_url):
            raise ValueError(
                f"local deployment {self.model_name!r} must use a loopback "
                f"api_base; {base_url!r} is not this machine"
            )
        if self.litellm_params.api_key is not None:
            raise ValueError(
                f"local deployment {self.model_name!r} must not declare an "
                "api_key; a local provider is keyless"
            )
        return self

    @field_validator("capabilities", mode="before")
    @classmethod
    def validate_capability_declarations(cls, value: Any) -> Any:
        if value is None:
            return value
        if not isinstance(value, dict):
            raise ValueError(
                "capabilities must map each capability to true, false, or unknown"
            )
        if any(
            not isinstance(declaration, bool)
            and declaration != "unknown"
            for declaration in value.values()
        ):
            raise ValueError("capability declarations must be true, false, or unknown")
        return value

    @field_validator("capability_evidence", mode="before")
    @classmethod
    def validate_capability_evidence_keys(cls, value: Any) -> Any:
        """Reject unknown capability names at config load.

        The keys are what the evidence layer resolves against, so a typo would
        otherwise become dead evidence: the deployment would be denied at
        request time with no error at startup, which reads as a routing
        mystery rather than a config mistake. Failing here makes the gateway
        refuse to start instead.
        """
        if value is None:
            return value
        if not isinstance(value, dict):
            raise ValueError(
                "capability_evidence must map capability names to evidence blocks"
            )
        known = {capability.value for capability in Capability}
        unknown = sorted(str(key) for key in value if str(key) not in known)
        if unknown:
            raise ValueError(
                "capability_evidence has unknown capability name(s): "
                + ", ".join(unknown)
                + "; known names are "
                + ", ".join(sorted(known))
            )
        return value


class LiteLLMSettings(BaseModel):
    """General LiteLLM proxy tuning settings."""

    request_timeout: int = 120
    drop_params: bool = True
    set_verbose: bool = False
    model_config = ConfigDict(extra="allow", frozen=True)


class GeneralSettings(BaseModel):
    """Top-level gateway settings loaded from the config file."""

    master_key: str | None = None
    model_config = ConfigDict(extra="allow", frozen=True)


class RoutingScoringConfig(BaseModel):
    """Versioned weights and freshness requirements for measured routing."""

    policy_version: str = "deterministic-v1"
    reliability_weight: float = Field(default=0.7, ge=0, le=1)
    latency_weight: float = Field(default=0.3, ge=0, le=1)
    minimum_samples: int = Field(default=5, ge=1)
    max_signal_age_seconds: int = Field(default=3600, ge=1)
    model_config = ConfigDict(extra="forbid", frozen=True)

    @field_validator("policy_version")
    @classmethod
    def validate_policy_version(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("policy_version must not be empty")
        return value

    @model_validator(mode="after")
    def validate_weights(self) -> RoutingScoringConfig:
        if abs(self.reliability_weight + self.latency_weight - 1.0) > 1e-9:
            raise ValueError("routing scoring weights must sum to 1")
        return self


class WebhookEndpointConfig(BaseModel):
    """One operator-configured webhook receiver.

    ``secret_env`` names an environment variable; a literal ``secret`` key
    is rejected by ``extra="forbid"`` so configuration can never carry a
    credential (CLAUDE.md §9).
    """

    name: str
    url: str
    secret_env: str
    events: tuple[str, ...]
    model_config = ConfigDict(extra="forbid", frozen=True)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("webhook endpoint name must not be empty")
        return value

    @field_validator("events")
    @classmethod
    def validate_events(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if not value:
            raise ValueError("a webhook endpoint must subscribe to at least one event")
        return value


class WebhooksConfig(BaseModel):
    """Event webhooks. Off by default: no outbound traffic until enabled."""

    enabled: bool = False
    endpoints: tuple[WebhookEndpointConfig, ...] = ()
    timeout_seconds: float = Field(default=5.0, gt=0)
    max_attempts: int = Field(default=4, ge=1, le=10)
    queue_capacity: int = Field(default=1000, ge=1)
    model_config = ConfigDict(extra="forbid", frozen=True)


class OtelConfig(BaseModel):
    """FS-001 M5b: OpenTelemetry export. Off by default.

    The environment variable ``SABIROUTE_OTEL_ENABLED`` also turns export on;
    either source alone is enough. Both off means the gateway emits nothing
    and never imports the OTel packages.
    """

    enabled: bool = False
    model_config = ConfigDict(extra="forbid", frozen=True)


class ProtocolAliasesConfig(BaseModel):
    """FS-007: per-protocol names that resolve before the shared namespace.

    Only the protocols SabiRoute actually speaks may appear here, so an
    unknown key is a configuration fault rather than an inert section nobody
    reads. Unknown protocol keys are rejected at startup validation (not here)
    so the error can name the config file and the entry, the way every other
    Tier B startup fault does; this model keeps the raw mapping so a typo is
    still visible instead of being silently dropped.

    A protocol that is disabled may still carry aliases: they are listed as
    inert by ``GET /admin/api-endpoints``, because flipping the flag must not
    require a config edit.
    """

    messages: dict[str, str] = Field(default_factory=dict)
    responses: dict[str, str] = Field(default_factory=dict)
    model_config = ConfigDict(extra="allow", frozen=True)


class HarnessPlaneSettings(BaseModel):
    """FS-007 H0: the harness plane. Off by default, and inert while off.

    H0 ships the manifest model, validator, registry loader and JSON Schema
    only; nothing in the request path reads this block. ``enabled`` is the
    single switch later milestones must consult before a seat can be created
    or launched, and while it is false the gateway behaves exactly as it did
    before this section existed.

    ``registry_paths`` are extra manifest sources on top of the built-in
    registry: each entry is one ``*.harness.yaml`` file or a directory of
    them. The default empty list means "built-in only".
    """

    enabled: bool = False
    registry_paths: list[str] = Field(default_factory=list)
    # FS-015 D-49-C: catalog sources, mirroring registry_paths. Default
    # empty = no user catalog entries (slice-1 loader only; inert).
    catalog_paths: list[str] = Field(default_factory=list)
    # ADR-002 D-12 / Q1: ephemeral seat keys, 12 hours by default. Recorded
    # here as data in H0; issuing and expiring a key is H2 work.
    seat_key_ttl_seconds: int = Field(default=43200, gt=0)
    max_seats_per_project: int = Field(default=8, ge=1)
    # FS-008 S1 (§15): supervisor knobs. Additive; all inert while the
    # master flag is off.
    restart_cap: int = Field(default=3, ge=1, le=5)
    ready_idle_window_s: int = Field(default=30, gt=0)
    ready_blocked_refusals: int = Field(default=3, gt=0)
    ready_timeout_s: int = Field(default=60, gt=0)
    journal_retention_days: int = Field(default=30, ge=1)
    team_budget_cap_usd: str | None = None
    model_config = ConfigDict(extra="forbid", frozen=True)

    @field_validator("registry_paths", "catalog_paths")
    @classmethod
    def _validate_registry_paths(cls, value: list[str]) -> list[str]:
        for entry in value:
            if not isinstance(entry, str) or not entry.strip():
                raise ValueError("harness_plane path entries must be non-empty strings")
        return value


class ToolProjectPolicy(BaseModel):
    """TBR-07: one project's terminal-tool allowlist.

    An empty allowlist denies every tool call. Unknown keys are a startup
    fault: a typo must not silently turn into deny-all at request time.
    """

    allowlist: frozenset[str] = frozenset()
    model_config = ConfigDict(extra="forbid", frozen=True)


class ToolFirewallServer(BaseModel):
    """ADR-003: one real MCP server the proxy holds.

    ``env_from`` names environment variables, never literal secrets: a config
    file is not a place to put a credential.
    """

    name: str
    command: str
    args: list[str] = Field(default_factory=list)
    env_from: list[str] = Field(default_factory=list)
    model_config = ConfigDict(extra="forbid", frozen=True)


class ToolFirewallPolicy(BaseModel):
    """ADR-003: the TBR-07 vocabulary, applied at the proxy.

    ``deny`` wins over ``allow``, so a name in both is denied. An empty
    ``allow`` denies everything, matching TBR-07's deny-by-default.
    """

    allow: frozenset[str] = frozenset()
    deny: frozenset[str] = frozenset()
    model_config = ConfigDict(extra="forbid", frozen=True)


class ToolFirewallSettings(BaseModel):
    """ADR-003: the controlled MCP proxy. Off by default, inert while off.

    While ``enabled`` is false there is no proxy process, no new key in a
    rendered seat config and no audit table: the gateway behaves exactly as
    it did before this section existed.
    """

    enabled: bool = False
    servers: list[ToolFirewallServer] = Field(default_factory=list)
    policy: ToolFirewallPolicy = Field(default_factory=ToolFirewallPolicy)
    #: ADR-003 open question 3: 30 days, matching the seat journal (FS-008 D-4).
    audit_retention_days: int = Field(default=30, ge=1)
    #: PL15-T1-04: per-seat forwarded-call budget and time window.
    #: ``None`` (the default) means that dimension is unlimited.
    max_calls_per_seat: int | None = Field(default=None, ge=1)
    window_seconds: float | None = Field(default=None, gt=0)
    #: PL15-T5-03: when true, no call executes until an operator clears it.
    emergency_stop: bool = False
    model_config = ConfigDict(extra="forbid", frozen=True)


class MemoryPolicy(BaseModel):
    """TBR-10: one project's memory capabilities.

    An empty set means memory stays off for the project — D-10-A default.
    The store reads nothing for a project without an entry or with an empty
    set; injection is gated by this set and by ``can_read``.
    """

    capabilities: frozenset[str] = frozenset()
    #: FS-006 phase 35 (R5 H1): the canary secrets configured for this
    #: project's memory retrieval. ``assemble`` reads them from here, so a
    #: caller can never pass a different set than the config declares.
    memory_canaries: frozenset[str] = frozenset()
    model_config = ConfigDict(extra="forbid")

    @field_validator("capabilities")
    @classmethod
    def _validate_capability_names(cls, value: object) -> object:
        """Validate capability names at config load (work item 3, step 10).

        The names mirror ``memory.trust.Capability``; they are restated as
        literals here because ``config.models`` must not import the memory
        package (``memory.injection`` imports this module).
        """
        if isinstance(value, (list, tuple, set, frozenset)):
            valid = {"can_read", "can_add", "can_search"}
            for name in value:
                if name not in valid:
                    raise ValueError(
                        f"unknown memory capability '{name}'; "
                        f"valid names: {sorted(valid)}"
                    )
        return value


class SemanticCacheSettings(BaseModel):
    """P-2 slice 2: the semantic layer, its own flag, off by default (D-P2-A).

    Separate from ``ResponseCacheSettings`` on purpose: enabling the exact
    layer must never enable this one. A semantic hit is only ever served for
    a request the exact layer would have cached, so this layer is inert
    unless the exact layer is on.
    """

    enabled: bool = False
    max_entries: int = Field(default=128, ge=1, le=10_000)
    ttl_seconds: float = Field(default=300.0, gt=0)
    threshold: float = Field(default=0.97, gt=0.0, le=1.0)
    model_config = ConfigDict(extra="forbid", frozen=True)


class ResponseCacheSettings(BaseModel):
    """TBR-12: bounded response cache, disabled by default (D-12-A)."""

    enabled: bool = False
    max_entries: int = Field(default=256, ge=1, le=10_000)
    ttl_seconds: float = Field(default=300.0, gt=0)
    #: P-2 slice 2. Off by default and independent of ``enabled``.
    semantic: SemanticCacheSettings = Field(default_factory=SemanticCacheSettings)
    model_config = ConfigDict(extra="forbid", frozen=True)


class SourceTypingSettings(BaseModel):
    """C0 source typing routing filter. Off by default.

    Off means the router never consults ``source_type``. The declaration is
    still validated and recorded on every deployment, so labels exist before
    any routing decision uses them.
    """

    enabled: bool = False
    model_config = ConfigDict(extra="forbid", frozen=True)

class ConsoleSettings(BaseModel):
    """TBR-14: the dashboard's write half. Off unless an operator says so.

    With ``writes_enabled`` false the console renders no write control at
    all and a console-actor write is refused, so the default deployment is
    the read-only console D-08 describes.
    """

    writes_enabled: bool = False
    model_config = ConfigDict(extra="forbid", frozen=True)

class AgentProtocolsSettings(BaseModel):
    """TBR-15: A2A (inbound) and ACP (outbound). Both off by default."""

    a2a: A2ASettings = Field(default_factory=A2ASettings)
    acp: AcpSettings = Field(default_factory=AcpSettings)
    model_config = ConfigDict(extra="forbid", frozen=True)

class MediaCacheSettings(BaseModel):
    """TBR-16: content-addressed media cache, disabled by default (D-16-A)."""

    enabled: bool = False
    max_entries: int = Field(default=64, ge=1, le=10_000)
    max_bytes_total: int = Field(default=256 * 1024 * 1024, ge=1)
    max_bytes_per_entry: int = Field(default=16 * 1024 * 1024, ge=1)
    ttl_seconds: float = Field(default=3600.0, gt=0)
    model_config = ConfigDict(extra="forbid", frozen=True)


class ConversationSettings(BaseModel):
    """TBR-13: opt-in conversation store, disabled by default (D-13-B)."""

    enabled: bool = False
    max_turns_per_conversation: int = Field(default=50, ge=1, le=1000)
    max_bytes_per_turn: int = Field(default=8192, ge=1, le=1_048_576)
    retention_days: int = Field(default=30, ge=1, le=3650)
    model_config = ConfigDict(extra="forbid", frozen=True)


class BatchWorkerSettings(BaseModel):
    """TBR-09: bounded in-process batch worker, disabled by default."""

    enabled: bool = False
    concurrency: int = Field(default=2, ge=1, le=2)
    poll_interval_seconds: float = Field(default=1.0, gt=0)
    model_config = ConfigDict(extra="forbid", frozen=True)


class PlaygroundSettings(BaseModel):
    """TBR-17: the admin playground, disabled by default (D-17-C).

    The playground is a normal gateway client: it authenticates with a client
    key, is metered and settled like any other call, and is tagged
    ``surface: playground`` on the request trace. It is not a routing bypass.
    """

    enabled: bool = False
    max_calls_per_hour: int = Field(default=60, ge=1, le=100_000)
    max_tokens: int = Field(default=4096, ge=1, le=1_000_000)

class OutcomeSettings(BaseModel):
    """FS-011 (phase 42): outcome capture. Off unless an operator enables it.

    ``unknown`` is the default answer for a request with no record and is
    never read as success, so enabling capture only adds an observation
    surface -- it cannot change what a reader concludes about a request
    that reported nothing.
    """

    enabled: bool = False
    retention_days: int = Field(default=90, ge=7, le=365)
    max_records_per_request: int = Field(default=8, ge=1, le=64)
    model_config = ConfigDict(extra="forbid", frozen=True)


class DistillationSettings(BaseModel):
    """P-4 (phase 52): traffic-distillation capture. Off by default.

    Capture is opt-in per tenant and per route (D-P4-B): a tenant/route
    pair is captured only when named in ``capture_routes``. Captured rows
    go into the FS-011 outcome store as a ``DISTILLATION`` record carrying
    the redacted prompt/response digests — never raw prompt text.
    ``training_authorized`` is pinned false (D-P4-C): no setting here can
    authorize training; that stays the Phase 13 gate's decision.
    """

    enabled: bool = False
    #: ``tenant:route`` scopes capture is permitted for, e.g. ``acme:fast``.
    capture_routes: tuple[str, ...] = ()
    #: Redact captured text with the phase-17 secret masks before storing.
    redact: bool = True
    #: Pinned by spec, not a knob: training stays gated (Phase 13).
    training_authorized: Literal[False] = False
    model_config = ConfigDict(extra="forbid", frozen=True)

    @field_validator("capture_routes")
    @classmethod
    def validate_capture_routes(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        cleaned: list[str] = []
        seen: set[str] = set()
        for entry in value:
            scope = entry.strip()
            if not scope or ":" not in scope:
                raise ValueError(
                    "distillation.capture_routes entries must be 'tenant:route'"
                )
            tenant, _, route = scope.partition(":")
            if not tenant.strip() or not route.strip():
                raise ValueError(
                    "distillation.capture_routes entries must be 'tenant:route'"
                )
            if scope in seen:
                continue
            seen.add(scope)
            cleaned.append(scope)
        return tuple(cleaned)

    @model_validator(mode="after")
    def validate_enabled(self) -> DistillationSettings:
        """Enabled with no capture scope is a config fault, not a no-op."""
        if self.enabled and not self.capture_routes:
            raise ValueError(
                "distillation.enabled requires at least one capture scope"
            )
        return self


class ShadowEvalSettings(BaseModel):
    """FS-012 (phase 43): synthetic shadow evaluation. Off unless enabled.

    ``max_cost_usd`` defaults to 0, which is not "unlimited" -- it is "no
    spend authorised", and the runner refuses to start on it. There is no
    default budget because a default budget is a default bill.
    """

    enabled: bool = False
    max_cost_usd: float = Field(default=0.0, ge=0)
    max_requests: int = Field(default=200, ge=1)
    timeout_s: float = Field(default=120.0, gt=0)
    model_config = ConfigDict(extra="forbid", frozen=True)

class LocalFallbackConfig(BaseModel):
    """FS-010 phase 41: serve an exhausted request from a local model.

    Off by default. While ``enabled`` is false nothing in the request path
    changes: no local provider is consulted, no header is added and no ledger
    row is written (spec §8).
    """

    enabled: bool = False
    #: Ordered provider ids, each naming a ``kind: local`` deployment. Order is
    #: the attempt order; the first that can honour the request wins.
    providers: tuple[str, ...] = ()
    #: Per-attempt ceiling for the local call. A local model that hangs must
    #: not hold the request open indefinitely.
    timeout_s: float = Field(default=60.0, gt=0)
    #: Refuse rather than truncate when the estimated prompt is larger than
    #: this (spec §3.3). Truncation would answer a different question.
    max_prompt_tokens: int = Field(default=8192, ge=1)
    #: ``refuse`` keeps the original cloud error when the local model cannot
    #: honour a declared requirement. ``allow-degraded`` strips the unsupported
    #: features and labels the response; it is opt-in because dropping tools
    #: changes what the agent can do, not just how well it does it.
    on_capability_mismatch: Literal["refuse", "allow-degraded"] = "refuse"
    model_config = ConfigDict(extra="forbid", frozen=True)

    @field_validator("providers")
    @classmethod
    def validate_providers(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        cleaned: list[str] = []
        seen: set[str] = set()
        for entry in value:
            name = entry.strip()
            if not name:
                raise ValueError("local_fallback.providers cannot contain an empty id")
            if name in seen:
                continue
            seen.add(name)
            cleaned.append(name)
        return tuple(cleaned)

    @model_validator(mode="after")
    def validate_enabled(self) -> LocalFallbackConfig:
        """An enabled fallback with no providers is a config fault, not a no-op.

        Refusing at load means the operator learns at startup rather than
        discovering at 3am that the fallback they configured never ran.
        """
        if self.enabled and not self.providers:
            raise ValueError(
                "local_fallback.enabled requires at least one provider id"
            )
        return self


class HedgingConfig(BaseModel):
    """P-5 (phase 53): hedged requests. Off by default, per-route.

    ``enabled: false`` means the trigger always refuses with ``disabled`` and
    the request path is byte-identical to pre-feature behaviour. ``routes``
    names the routing policies (aliases) hedging is allowed on; a route not
    named here is never hedged, whatever the global flag says (D-P5-A).
    ``delay_ms`` is the fixed wait before the hedge branch is sent; when
    ``None`` the caller's measured p95 for the primary is used instead, and
    with no measurement the trigger refuses rather than guessing.
    """

    enabled: bool = False
    #: Routing-policy aliases hedging is permitted on. Empty = no route.
    routes: tuple[str, ...] = ()
    #: Fixed hedge delay in milliseconds; ``None`` = measured p95.
    delay_ms: float | None = Field(default=None, gt=0)
    #: Minimum latency samples before a measured p95 may be used.
    min_samples: int = Field(default=20, ge=1)
    #: Per-request cap on the hedge branch spend, in USD. ``None`` = unset:
    #: a hedge whose second branch the caller cannot price is refused.
    max_extra_cost_usd: Decimal | None = Field(default=None, ge=0)
    #: Per-window cap on hedge branches per route, in USD. Slice 1 defines
    #: the field; the window accumulator lands with slice 3 metering.
    max_window_extra_cost_usd: Decimal | None = Field(default=None, ge=0)
    model_config = ConfigDict(extra="forbid", frozen=True)

    @field_validator("routes")
    @classmethod
    def validate_routes(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        cleaned: list[str] = []
        seen: set[str] = set()
        for entry in value:
            name = entry.strip()
            if not name:
                raise ValueError("hedging.routes cannot contain an empty id")
            if name in seen:
                continue
            seen.add(name)
            cleaned.append(name)
        return tuple(cleaned)

    @model_validator(mode="after")
    def validate_enabled(self) -> HedgingConfig:
        """Enabled with no route is a config fault, not a silent no-op."""
        if self.enabled and not self.routes:
            raise ValueError("hedging.enabled requires at least one route id")
        return self


class QueueSettings(BaseModel):
    """FS-013 (phase 44): the durable offline queue. Off unless enabled.

    ``enabled: false`` means no request is ever queued and the CLI verbs
    refuse with ``queue_disabled``; entries already on disk stay readable.
    """

    enabled: bool = False
    path: str = ".sabiroute/queue.db"
    max_entries: int = Field(default=1000, ge=1)
    max_body_bytes: int = Field(default=262144, ge=1)
    ttl_hours: float = Field(default=24.0, ge=1, le=168)
    max_attempts: int = Field(default=3, ge=1)
    auto_drain: bool = False
    model_config = ConfigDict(extra="forbid", frozen=True)


class SeatDashboardSettings(BaseModel):
    """FS-014 (phase 46): read-only seat dashboard. Off by default.

    ``enabled: false`` means the seat routes are absent and the phase-15
    dashboard is exactly what it shipped before this section existed.
    """

    enabled: bool = False
    refresh_s: int = Field(default=5, ge=2, le=60)
    journal_limit: int = Field(default=50, ge=1, le=500)
    model_config = ConfigDict(extra="forbid", frozen=True)


class SeatMessagingSettings(BaseModel):
    """ADR-004 (phase 45): seat messaging. Off by default.

    ``enabled: false`` means the send/inbox verbs refuse with
    ``seat_messaging_disabled``. ``transport`` is ``file`` (the reference
    durable mailbox) or ``openrig`` (fail-closed when unavailable).
    """

    enabled: bool = False
    transport: str = "file"
    max_body_bytes: int = Field(default=65536, ge=1, le=1_048_576)
    model_config = ConfigDict(extra="forbid", frozen=True)

    @field_validator("transport")
    @classmethod
    def _validate_transport(cls, value: str) -> str:
        if value not in ("file", "openrig"):
            raise ValueError("transport must be 'file' or 'openrig'")
        return value


class BillingPackPrice(BaseModel):
    """G-WP-05B: one provider/currency price entry for a credit pack."""

    provider: Literal["polar", "paystack"]
    currency: str
    #: Polar: the fixed provider amount in ISO minor units. Paystack entries
    #: derive their amount from the locked FX quote and carry no amount.
    amount_minor: int | None = None
    #: Polar: the one-time product/price reference for this currency.
    polar_product_id: str | None = None
    model_config = ConfigDict(extra="forbid", frozen=True)


class BillingPackSettings(BaseModel):
    """G-WP-05B: server-owned fixed credit pack. No client-chosen amount."""

    id: str
    credit_micro_usd: int
    list_price_micro_usd: int
    prices: tuple[BillingPackPrice, ...] = ()
    active: bool = True
    model_config = ConfigDict(extra="forbid", frozen=True)


class FxSourceSettings(BaseModel):
    """G-WP-05B: one FX snapshot source. Bounds are enforced in BillingSettings."""

    enabled: bool = True
    base_url: str | None = None
    snapshot_path: str | None = None
    cache_seconds: int = 21_600
    max_age_seconds: int = 259_200
    #: Name of the environment variable holding this source's credential.
    credential_env: str | None = None
    model_config = ConfigDict(extra="forbid", frozen=True)


def _default_fx_sources() -> dict[str, FxSourceSettings]:
    return {
        "exchange_api": FxSourceSettings(
            base_url="https://latest.currency-api.pages.dev",
            snapshot_path="/v1/currencies/usd.json",
        ),
        "frankfurter": FxSourceSettings(
            base_url="https://api.frankfurter.dev",
            snapshot_path="/v1/latest?base=USD",
        ),
        "open_exchange_rates": FxSourceSettings(
            enabled=False,
            base_url="https://openexchangerates.org",
            snapshot_path="/api/latest.json",
            cache_seconds=21_600,
            max_age_seconds=21_600,
            credential_env="SABIROUTE_OXR_APP_ID",
        ),
    }


_PACK_ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")


class BillingSettings(BaseModel):
    """Phase 59 (D13 billing & checkout) + G-WP-05B dual-gateway FX.

    Off by default. When on: fixed USD-credit packs are sold in an explicit
    configured currency, routed to exactly one provider; USD wallet credits
    remain the accounting unit. No flag here enables a live provider call by
    itself; credentials and entitlements are deployment data.
    """

    enabled: bool = False
    currency: str = "USD"
    paystack_secret_key: str | None = None
    paystack_public_key: str | None = None
    #: G-WP-05B configuration (all inert while ``enabled`` is false).
    paystack_currency_allowlist: tuple[str, ...] = ()
    polar_currency_allowlist: tuple[str, ...] = ()
    currency_routes: dict[str, Literal["polar", "paystack"]] = Field(default_factory=dict)
    packs: tuple[BillingPackSettings, ...] = ()
    polar_access_token: str | None = None
    polar_webhook_secret: str | None = None
    polar_api_base_url: str = "https://api.polar.sh"
    fx_provider_order: tuple[str, ...] = (
        "exchange_api",
        "frankfurter",
        "open_exchange_rates",
    )
    fx_sources: dict[str, FxSourceSettings] = Field(default_factory=_default_fx_sources)
    fx_max_disagreement_bps: int = 200
    model_config = ConfigDict(extra="forbid", frozen=True)

    @model_validator(mode="after")
    def _validate_double_gateway(self) -> BillingSettings:
        if not self.enabled:
            return self
        for label, codes in (
            ("paystack_currency_allowlist", self.paystack_currency_allowlist),
            ("polar_currency_allowlist", self.polar_currency_allowlist),
        ):
            for code in codes:
                if not is_iso_currency(code):
                    raise ValueError(f"{label}: unknown ISO 4217 currency {code!r}")
            if len(set(codes)) != len(codes):
                raise ValueError(f"{label}: duplicate currency")
        allowlists = {
            "paystack": set(self.paystack_currency_allowlist),
            "polar": set(self.polar_currency_allowlist),
        }
        for code, provider in self.currency_routes.items():
            if not is_iso_currency(code):
                raise ValueError(f"currency_routes: unknown ISO 4217 currency {code!r}")
            if provider not in allowlists:
                raise ValueError(f"currency_routes[{code}]: unsupported provider {provider!r}")
            if code not in allowlists[provider]:
                raise ValueError(
                    f"currency_routes[{code}]: {provider} is not entitled for {code}"
                )
        seen: set[str] = set()
        for pack in self.packs:
            if not _PACK_ID_PATTERN.match(pack.id):
                raise ValueError(f"packs: invalid pack id {pack.id!r}")
            if pack.id in seen:
                raise ValueError(f"packs: duplicate pack id {pack.id!r}")
            seen.add(pack.id)
            if pack.credit_micro_usd <= 0 or pack.list_price_micro_usd <= 0:
                raise ValueError(f"pack {pack.id!r}: amounts must be positive")
            if pack.credit_micro_usd != pack.list_price_micro_usd:
                raise ValueError(f"pack {pack.id!r}: list price must equal credit (D02)")
            if pack.credit_micro_usd < 5_000_000 or pack.credit_micro_usd % 10_000 != 0:
                raise ValueError(
                    f"pack {pack.id!r}: credit must be >= $5 and cent-aligned"
                )
            price_keys: set[tuple[str, str]] = set()
            for price in pack.prices:
                key = (price.provider, price.currency)
                if key in price_keys:
                    raise ValueError(f"pack {pack.id!r}: duplicate price {key}")
                price_keys.add(key)
                if not is_iso_currency(price.currency):
                    raise ValueError(
                        f"pack {pack.id!r}: unknown ISO 4217 currency {price.currency!r}"
                    )
                if price.currency not in allowlists[price.provider]:
                    raise ValueError(
                        f"pack {pack.id!r}: {price.provider} is not entitled for "
                        f"{price.currency}"
                    )
                if price.provider == "polar":
                    if not price.polar_product_id or not price.polar_product_id.strip():
                        raise ValueError(
                            f"pack {pack.id!r}: Polar price {price.currency} needs "
                            "polar_product_id"
                        )
                    if price.amount_minor is None or price.amount_minor <= 0:
                        raise ValueError(
                            f"pack {pack.id!r}: Polar price {price.currency} needs a "
                            "positive amount_minor"
                        )
                elif price.amount_minor is not None:
                    raise ValueError(
                        f"pack {pack.id!r}: Paystack price {price.currency} derives from "
                        "the locked FX quote; amount_minor is not allowed"
                    )
        if not (0 <= self.fx_max_disagreement_bps <= 10_000):
            raise ValueError("fx_max_disagreement_bps must be 0..10000")
        if len(set(self.fx_provider_order)) != len(self.fx_provider_order):
            raise ValueError("fx_provider_order: duplicate source")
        for name in self.fx_provider_order:
            if name not in self.fx_sources:
                raise ValueError(f"fx_provider_order: unknown source {name!r}")
        for name, source in self.fx_sources.items():
            if not (1 <= source.cache_seconds <= 21_600):
                raise ValueError(f"fx_sources[{name}]: cache_seconds must be 1..21600")
            if not (1 <= source.max_age_seconds <= 259_200):
                raise ValueError(f"fx_sources[{name}]: max_age_seconds must be 1..259200")
            if source.credential_env is not None and not source.credential_env.strip():
                raise ValueError(f"fx_sources[{name}]: credential_env is empty")
            if name == "open_exchange_rates" and (
                source.enabled and not source.credential_env
            ):
                raise ValueError(
                    "fx_sources[open_exchange_rates]: enabled without a credential_env"
                )
        return self


class FreePoolSettings(BaseModel):
    """Phase 60 (D13 free-pool abuse controls). Off by default."""

    enabled: bool = False
    requests_per_minute: int = Field(default=60, ge=1)
    max_error_ratio: float = Field(default=0.5, ge=0.0, le=1.0)
    model_config = ConfigDict(extra="forbid", frozen=True)


class CloudAccountSettings(BaseModel):
    """Phase 58 (D13 cloud account plane). Off by default.

    ``enabled: false`` means no cloud account, key issuance, or BYOK/
    aggregator/credits mode is available; self-hosted behaviour unchanged.
    """

    enabled: bool = False
    max_keys_per_account: int = Field(default=10, ge=1, le=1000)
    model_config = ConfigDict(extra="forbid", frozen=True)


class CacheAccountingSettings(BaseModel):
    """TE-1: provider-reported cache accounting. Off unless enabled.

    ``sources`` restricts which providers' cache numbers are recorded; a
    provider outside the list counts as not reported (NULL, source "none").
    Absent block = off = the cache columns stay NULL.
    """

    enabled: bool = False
    sources: list[Literal["anthropic", "openai", "google"]] = Field(
        default_factory=lambda: cast(
            list[Literal["anthropic", "openai", "google"]],
            ["anthropic", "openai", "google"],
        )
    )
    model_config = ConfigDict(extra="forbid", frozen=True)


class TelemetrySettings(BaseModel):
    """TE-1+ telemetry blocks. Every sub-block is opt-in; absent = off."""

    cache_accounting: CacheAccountingSettings = Field(
        default_factory=CacheAccountingSettings
    )
    model_config = ConfigDict(extra="forbid", frozen=True)


class SavingsLedgerSettings(BaseModel):
    """SCIE-13 (phase 76): derived savings ledger (TE-3).

    Read-only: routing/cache/compression savings are derived from existing
    usage rows and the price table; the ledger stores nothing and buckets
    are never summed into one figure.
    """

    enabled: bool = True
    buckets: tuple[Literal["routing", "cache", "compression"], ...] = (
        "routing",
        "cache",
        "compression",
    )
    #: What a bucket reports when a price is unknown. Only null is allowed:
    #: an unknown price is never represented as zero.
    unknown_price: None = None
    #: Share of the input rate at which provider-reported cached input tokens
    #: are assumed to be billed:
    #: cache_savings = cached_tokens * input_rate * (1 - multiplier).
    cache_read_multiplier: Decimal = Field(default=Decimal("0.1"), gt=0, le=1)
    model_config = ConfigDict(extra="forbid", frozen=True)

    @field_validator("buckets")
    @classmethod
    def _unique_buckets(
        cls, value: tuple[str, ...]
    ) -> tuple[str, ...]:
        if len(set(value)) != len(value):
            raise ValueError("savings_ledger.buckets must not repeat a bucket")
        return value


class DeferredFeaturesSettings(BaseModel):
    """Explicit opt-ins for deferred, experimental and product surfaces."""

    scie: bool = False
    mcp: bool = False
    admin_extensions: bool = False
    shared_inference: bool = False
    legal: bool = False
    tenant: bool = False
    billing: bool = False
    model_config = ConfigDict(extra="forbid", frozen=True)


class CorsSettings(BaseModel):
    """SEC-A14: explicit browser-origin policy. Empty means same-origin only."""

    allowed_origins: list[str] = Field(default_factory=list)
    allowed_methods: list[str] = Field(
        default_factory=lambda: ["GET", "POST", "OPTIONS"]
    )
    allowed_headers: list[str] = Field(
        default_factory=lambda: ["Authorization", "Content-Type"]
    )
    allow_credentials: bool = False
    max_age_seconds: int = Field(default=600, ge=0, le=86400)
    model_config = ConfigDict(extra="forbid", frozen=True)

    @field_validator("allowed_origins")
    @classmethod
    def validate_allowed_origins(cls, value: list[str]) -> list[str]:
        normalised: list[str] = []
        for raw in value:
            origin = raw.strip()
            if not origin:
                raise ValueError("CORS origin cannot be empty")
            if "*" in origin or origin.lower() == "null":
                raise ValueError("Wildcard or null CORS origins are not allowed")
            parts = urlsplit(origin)
            if (
                parts.scheme not in {"http", "https"}
                or not parts.netloc
                or parts.username is not None
                or parts.password is not None
                or parts.path not in {"", "/"}
                or parts.query
                or parts.fragment
            ):
                raise ValueError(
                    "CORS origin must be an exact scheme://host[:port] value"
                )
            canonical = f"{parts.scheme}://{parts.netloc}".lower()
            if canonical not in normalised:
                normalised.append(canonical)
        return normalised

    @model_validator(mode="after")
    def validate_credentialed_headers(self) -> CorsSettings:
        if self.allow_credentials and any(
            "*" in item for item in (*self.allowed_methods, *self.allowed_headers)
        ):
            raise ValueError(
                "Wildcard CORS methods/headers are not allowed with credentials"
            )
        return self


class SabiChatSettings(BaseModel):
    """SabiChat product-surface controls. Registration is off by default."""

    registration_enabled: bool = False
    model_config = ConfigDict(extra="forbid", frozen=True)


class SabiRouteConfig(BaseModel):
    """The full configuration shape used by SabiRoute."""

    model_list: list[DeploymentConfig] = Field(default_factory=list)
    # SCIE-13 (phase 76): derived savings ledger (read-only; see
    # monitoring/savings_ledger.py). Unknown price is always null.
    savings_ledger: SavingsLedgerSettings = Field(
        default_factory=SavingsLedgerSettings
    )
    litellm_settings: LiteLLMSettings = Field(default_factory=LiteLLMSettings)
    general_settings: GeneralSettings = Field(default_factory=GeneralSettings)
    routing_scoring: RoutingScoringConfig = Field(default_factory=RoutingScoringConfig)
    webhooks: WebhooksConfig = Field(default_factory=WebhooksConfig)
    # FS-007: absent means absent. Every existing caller resolves through the
    # shared namespace exactly as before.
    protocol_aliases: ProtocolAliasesConfig = Field(
        default_factory=ProtocolAliasesConfig
    )
    # FS-001 M5b: export is off unless this section or the env says otherwise.
    otel: OtelConfig = Field(default_factory=OtelConfig)
    #: FS-003: optional account-wide currency default. Null means unknown; no
    #: code path may substitute USD for it.
    currency: str | None = None
    # FS-007 H0: manifests only. No route, key or seat code reads this yet;
    # see the harness package docstring for the H0 claim boundary.
    harness_plane: HarnessPlaneSettings = Field(default_factory=HarnessPlaneSettings)
    seat_dashboard: SeatDashboardSettings = Field(default_factory=SeatDashboardSettings)
    seat_messaging: SeatMessagingSettings = Field(default_factory=SeatMessagingSettings)
    # TBR-07: keyed by the authenticated project id. Absent means no project
    # has an allowlist, so every tool call is denied on the response path.
    tool_policy: dict[str, ToolProjectPolicy] = Field(default_factory=dict)
    # ADR-003: the controlled MCP proxy. Off by default; while off there is no
    # proxy, no rendered key and no audit table.
    tool_firewall: ToolFirewallSettings = Field(default_factory=ToolFirewallSettings)
    # TBR-10: per-project memory capabilities, all default off (D-10-A).
    # Absent means no injection for that project; no store is read unless a
    # capability is configured for it.
    memory_policy: dict[str, MemoryPolicy] = Field(default_factory=dict)
    batch_worker: BatchWorkerSettings = Field(default_factory=BatchWorkerSettings)
    # TBR-12: response caching is off unless this section enables it.
    response_cache: ResponseCacheSettings = Field(
        default_factory=ResponseCacheSettings
    )
    # TBR-14: console writes are off unless this section enables them.
    console: ConsoleSettings = Field(default_factory=ConsoleSettings)
    # TBR-15: agent protocols are off unless this section enables them.
    agent_protocols: AgentProtocolsSettings = Field(
        default_factory=AgentProtocolsSettings
    )
    # TBR-16: media caching is off unless this section enables it.
    media_cache: MediaCacheSettings = Field(default_factory=MediaCacheSettings)
    # TBR-13: conversation storage is off unless this section enables it.
    conversations: ConversationSettings = Field(default_factory=ConversationSettings)
    # TBR-17: the playground is off unless this section enables it (D-17-C).
    playground: PlaygroundSettings = Field(default_factory=PlaygroundSettings)
    # FS-011 (phase 42): outcome capture is off unless this section enables it.
    outcomes: OutcomeSettings = Field(default_factory=OutcomeSettings)
    # P-4 (phase 52): distillation capture. Off by default; opt-in per
    # tenant and route. training_authorized stays false (Phase 13 gate).
    distillation: DistillationSettings = Field(default_factory=DistillationSettings)
    # FS-012: the shadow-evaluation runner is off unless this section enables
    # it, and it still refuses to run without an explicit cost ceiling.
    shadow_eval: ShadowEvalSettings = Field(default_factory=ShadowEvalSettings)
    # FS-013: the offline queue is off unless this section enables it.
    queue: QueueSettings = Field(default_factory=QueueSettings)
    # FS-010 phase 41: local-model fallback. Off by default; while off the
    # request path is byte-identical to pre-feature behaviour.
    local_fallback: LocalFallbackConfig = Field(default_factory=LocalFallbackConfig)
    # P-5 (phase 53): hedged requests. Off by default; while off the request
    # path is byte-identical to pre-feature behaviour.
    hedging: HedgingConfig = Field(default_factory=HedgingConfig)
    oidc: OidcSettings = Field(default_factory=OidcSettings)
    audit: AuditConfig = Field(default_factory=AuditConfig)
    source_typing: SourceTypingSettings = Field(default_factory=SourceTypingSettings)
    cloud_account: CloudAccountSettings = Field(default_factory=CloudAccountSettings)
    # S1 (WP-02, Phase 58): tenant member OIDC verifier settings. Off by default.
    tenant_oidc: TenantOidcSettings = Field(default_factory=TenantOidcSettings)
    billing: BillingSettings = Field(default_factory=BillingSettings)
    # INV-02: deferred/product surfaces remain absent unless explicitly enabled.
    # These flags are not secrets and are never inferred from deployment state.
    deferred_features: DeferredFeaturesSettings = Field(
        default_factory=lambda: DeferredFeaturesSettings()
    )
    free_pool: FreePoolSettings = Field(default_factory=FreePoolSettings)
    # SCIE-01 (phase 64): the context-intelligence engine. Off by default;
    # an absent block means disabled and behaviour is byte-identical to a
    # deployment without this package (spec §4.2).
    context_intelligence: ContextIntelligenceSettings = Field(
        default_factory=ContextIntelligenceSettings
    )
    # TE-1 (phase 65): cache-hit accounting. Off by default; while off the
    # cache columns stay NULL and no cache field is recorded (never zero).
    telemetry: TelemetrySettings = Field(default_factory=TelemetrySettings)
    # TE-2 (phase 66): prompt-cache alignment. Off by default; while off the
    # request path is byte-identical to a deployment without TE-2.
    cache_alignment: CacheAlignmentConfig = Field(default_factory=CacheAlignmentConfig)
    cors: CorsSettings = Field(default_factory=CorsSettings)
    sabichat: SabiChatSettings = Field(default_factory=SabiChatSettings)
    model_config = ConfigDict(extra="allow", frozen=True)

    @model_validator(mode="after")
    def _validate_deferred_feature_consistency(self) -> SabiRouteConfig:
        deferred = self.deferred_features
        if deferred.shared_inference and not deferred.admin_extensions:
            raise ValueError(
                "deferred_features.shared_inference requires "
                "deferred_features.admin_extensions"
            )
        if deferred.tenant and not self.cloud_account.enabled:
            raise ValueError(
                "deferred_features.tenant requires cloud_account.enabled"
            )
        if deferred.billing and not deferred.tenant:
            raise ValueError(
                "deferred_features.billing requires deferred_features.tenant"
            )
        if deferred.billing and not self.billing.enabled:
            raise ValueError(
                "deferred_features.billing requires billing.enabled"
            )
        if deferred.scie and not self.context_intelligence.enabled:
            raise ValueError(
                "deferred_features.scie requires context_intelligence.enabled"
            )
        if self.context_intelligence.enabled and not deferred.scie:
            raise ValueError(
                "context_intelligence.enabled requires deferred_features.scie"
            )
        return self

    @classmethod
    def from_mapping(cls, raw: dict[str, Any]) -> SabiRouteConfig:
        """Create a typed config object from a plain Python mapping."""

        return cls.model_validate(raw)
