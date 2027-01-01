"""Shared gateway application state wiring config, routing, and monitoring."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from redis import Redis as SyncRedis
from redis.asyncio import Redis

from .agent_protocols.acp import AcpClient, validate_peers
from .cache.media_cache import MediaCache, MediaCachePolicy
from .cache.response_cache import ResponseCache, ResponseCachePolicy
from .cache.semantic_cache import SemanticCache, SemanticCachePolicy
from .chat.store import SabiChatStore
from .config.loader import load_config
from .config.models import SabiRouteConfig
from .config.validation import OptimizationSettings, load_optimization_settings
from .conversations.store import ConversationPolicy, ConversationStore
from .evidence import build_evidence_from_config
from .freepool.eligibility import FreePoolPolicy
from .idempotency import IdempotencyStore, PostgresIdempotencyStore
from .monitoring.errors import ErrorTracker
from .monitoring.latency import LatencyTracker
from .monitoring.metrics import Metrics
from .monitoring.otel import (
    DisabledExporter,
    SpanExporter,
    exporter_from_env,
)
from .monitoring.signals_store import InMemoryBackend, RedisBackend, SignalsBackend
from .monitoring.usage import UsageTracker
from .monitoring.webhooks import WebhookDispatcher, disabled_dispatcher
from .providers.litellm_client import LiteLLMClient
from .providers.protocol import EngineClient
from .providers.registry import ProviderRegistry, registry_from_config
from .quotas import QuotaPolicy
from .routing.combos import ComboRegistry
from .routing.health import HealthRegistry
from .routing.policies import PolicyRegistry
from .routing.router import Router, SourceFilter
from .routing.scoring import ScoringSettings
from .security.key_audit import KeyAuditLog
from .security.keys import ApiKeyStore
from .security.rate_limit import RedisTokenBucket
from .security.store import (
    PostgresApiKeyStore,
    check_sabichat_schema,
    check_schema,
    check_shared_inference_schema,
)
from .security.store_executor import BoundedStoreExecutor
from .security.tool_policy import ToolAuditLog

DEFAULT_PROXY_URL = "http://127.0.0.1:4000"
DEFAULT_ROUTES_PATH = Path(__file__).resolve().parents[2] / "config" / "routes"
DEFAULT_COMBOS_PATH = Path(__file__).resolve().parents[2] / "config" / "combos"

#: Bounded so an unavailable signals store degrades quickly instead of
#: stalling the background writer (and, at startup, hydration).
_SIGNALS_SOCKET_TIMEOUT_SECONDS = 0.5


def _signals_backend_from_env(ttl_seconds: int) -> SignalsBackend:
    """Select the health/latency signal store using the rate limiter's rules.

    ``REDIS_URL`` wins; otherwise ``REDIS_HOST`` with ``REDIS_PORT``,
    ``REDIS_DB`` and ``REDIS_PASSWORD`` is used, with the same blank-means-unset
    handling as request admission. No Redis configuration selects the
    in-process default, which is exactly the pre-persistence behaviour.

    The client is synchronous because the registry write path is synchronous
    and runs inside async request handlers; ``RedisBackend`` moves the actual
    I/O to a background writer so the event loop never blocks. ``Redis`` does
    not dial on construction, so an unavailable server degrades at first use
    rather than failing startup.
    """
    redis_url = os.environ.get("REDIS_URL")
    redis_host = os.environ.get("REDIS_HOST")
    if redis_url:
        client = SyncRedis.from_url(
            redis_url,
            decode_responses=True,
            socket_timeout=_SIGNALS_SOCKET_TIMEOUT_SECONDS,
            socket_connect_timeout=_SIGNALS_SOCKET_TIMEOUT_SECONDS,
        )
    elif redis_host:
        redis_port = (os.environ.get("REDIS_PORT") or "").strip() or "6379"
        redis_db = (os.environ.get("REDIS_DB") or "").strip() or "0"
        client = SyncRedis(
            host=redis_host,
            port=int(redis_port),
            password=os.environ.get("REDIS_PASSWORD") or None,
            db=int(redis_db),
            decode_responses=True,
            socket_timeout=_SIGNALS_SOCKET_TIMEOUT_SECONDS,
            socket_connect_timeout=_SIGNALS_SOCKET_TIMEOUT_SECONDS,
        )
    else:
        return InMemoryBackend()
    return RedisBackend(client, ttl_seconds=ttl_seconds)


@dataclass
class GatewayState:
    """Single shared state object for the API layer.

    Every component that must observe the same traffic (router, health
    registry, metrics, admin endpoints) reads from one instance of this
    class instead of constructing its own.
    """

    config: SabiRouteConfig
    registry: ProviderRegistry
    policies: PolicyRegistry
    # A1: named fallback chains. Empty unless config/combos exists, so a
    # deployment that never wrote one behaves exactly as before.
    combos: ComboRegistry
    router: Router
    health: HealthRegistry
    metrics: Metrics
    latency: LatencyTracker
    errors: ErrorTracker
    usage: UsageTracker
    client: EngineClient  # Phase 57: protocol, default LiteLLMClient
    # TBR-07: bounded, content-free audit rows for denied tool calls. Shared
    # by every protocol surface because they all call chat_completions.
    tool_audit: ToolAuditLog = field(default_factory=ToolAuditLog)
    # TBR-14: one row per key write, carrying the actor and no secret.
    key_audit: KeyAuditLog = field(default_factory=KeyAuditLog)
    startup_error: str | None = None
    key_store: ApiKeyStore | None = None
    wallet_store: Any = None
    paystack_initiator: Any = None
    paystack_verifier: Any = None
    # G-WP-05B: provider-neutral billing seams (all inert unless both flags on).
    billing_catalogue: Any = None
    fx_service: Any = None
    checkout_providers: dict[str, Any] = field(default_factory=dict)
    checkout_success_url: str | None = None
    rate_limiter: RedisTokenBucket | None = None
    #: SEC-05: the same Redis client the API-key limiter uses, exposed so
    #: SabiChat's auth/chat windows are shared across processes instead of
    #: being per-process counters. ``None`` means no Redis is configured and
    #: SabiChat falls back to its documented single-process limit.
    redis_client: Any = None
    free_pool: FreePoolPolicy = field(default_factory=FreePoolPolicy)
    chat_store: SabiChatStore | None = None
    # Key ID of the server-held SabiChat service credential, set by the chat
    # backend after provisioning. Only a request bearing this key may
    # establish trusted SabiChat user identity. Never sourced from config,
    # environment, or client input.
    sabichat_service_key_id: str | None = None
    # Per-user quota policy for pilot shared inference. Empty pilot cohort
    # by default: nobody is metered until deliberately configured.
    quota_policy: QuotaPolicy = field(default_factory=QuotaPolicy)
    # R6.3 / I5: the optimisation policy, resolved once at startup and frozen.
    # Never re-read during a request: a mid-request flip would split one
    # reservation across two requests.
    optimization: OptimizationSettings = field(default_factory=OptimizationSettings)
    store_executor: BoundedStoreExecutor = field(
        default_factory=BoundedStoreExecutor
    )
    # Dedicated executor for PBKDF2 password hashing (registration, login
    # verification, and dummy verification). Password hashing is
    # CPU-intensive (tens of milliseconds per call at 600k iterations) and
    # must never occupy slots on the database executor: saturating the
    # store executor with hashing work would stall request accounting
    # behind logins.
    password_executor: BoundedStoreExecutor = field(
        default_factory=lambda: BoundedStoreExecutor(max_concurrency=4)
    )
    # FS-002: signed event webhooks. Disabled by default and inert unless
    # config enables it, so an unconfigured gateway builds no receivers and
    # performs no outbound I/O.
    webhooks: WebhookDispatcher = field(default_factory=disabled_dispatcher)
    # FS-007: validated per-protocol aliases, protocol -> {alias: target}.
    # Empty by default, so resolution is byte-for-byte the pre-FS-007 path.
    protocol_aliases: dict[str, dict[str, str]] = field(default_factory=dict)
    # FS-001 M5b: one span per finished request, ids and counts only. The
    # default accepts the call and emits nothing, so an unconfigured gateway
    # performs no OTel import and no outbound traffic.
    otel: SpanExporter = field(default_factory=DisabledExporter)
    #: FS-005: the policy file this config was loaded from, if any. Carried on
    #: the state so the admin endpoint reports what actually loaded rather than
    #: a value a caller injected.
    policy: Any = None
    #: FS-005: alias -> policy name from the merged policy file. Empty when no
    #: policy file is adopted, so resolution falls back to the alias itself.
    policy_names: dict[str, str] = field(default_factory=dict)
    # TBR-12: response cache. ``None`` means disabled (D-12-A), so the request
    # path never touches cache code on an unconfigured gateway.
    response_cache: ResponseCache | None = None
    #: P-2 slice 2: the semantic layer. ``None`` means disabled (D-P2-A), and
    #: it is only ever built when the exact layer is on, because a semantic
    #: hit is only served for a request the exact layer would have cached.
    semantic_cache: SemanticCache | None = None
    #: P-2 slice 2: the embedder the semantic layer uses. ``None`` means no
    #: embedder is configured, so the layer is built but never looks anything
    #: up — an operator can see "on, no embedder" rather than a silent miss.
    semantic_embedder: Any = None
    # TBR-13: conversation store. ``None`` means disabled (D-13-B).
    conversations: ConversationStore | None = None
    # TBR-16: media cache. ``None`` means disabled (D-16-A), so the request
    # path never touches media-cache code on an unconfigured gateway.
    media_cache: MediaCache | None = None
    # TBR-15: ACP client. ``None`` means disabled (D-15-A).
    acp_client: AcpClient | None = None
    # TBR-15: A2A settings, kept so the app can decide whether to mount routes.
    a2a_settings: Any = None
    # PL12-T5: Idempotency-Key dedupe store. Always present but consulted
    # only when a request carries the header, so headerless requests are
    # byte-for-byte the pre-PL12-T5 path.
    idempotency: Any | None = None


class AllowlistStartupError(RuntimeError):
    """A persisted key allowlist names a model nothing can resolve.

    FS-003 makes this a startup error, not a runtime 404: an operator who
    narrows a key to a misspelt model should learn at boot, not from a client
    a week later. The message names the key, the model and the config file.
    """


#: The protocols SabiRoute speaks today. An alias section for anything else is
#: a typo, not a future feature: startup refuses it by name.
SUPPORTED_ALIAS_PROTOCOLS: frozenset[str] = frozenset({"messages", "responses"})


class ProtocolAliasStartupError(RuntimeError):
    """A ``protocol_aliases`` entry cannot be honoured.

    FS-007 makes each of these a startup error rather than a runtime 404: an
    operator who wrote an alias for a protocol that does not exist, an empty
    name, or a target nothing resolves should learn at boot, with the config
    file and the entry named. A name that resolves today must never silently
    stop resolving because an alias typo'd into its place.
    """


def validate_protocol_aliases(
    config: SabiRouteConfig, *, resolvable: set[str], config_path: str
) -> dict[str, dict[str, str]]:
    """Return the configured per-protocol aliases, or raise at startup.

    Four faults each name the file and the entry:

    * a protocol key SabiRoute does not speak;
    * an empty alias name or an empty target;
    * a target that is neither a deployment, a combo nor a policy.

    A duplicate alias within one protocol never reaches this function: the
    YAML loader rejects it first, because last-wins would have erased the
    evidence. A disabled protocol's aliases are kept and reported as inert by
    the admin surface, never rejected — flipping the flag must not require a
    config edit.
    """
    section = getattr(config, "protocol_aliases", None)
    if section is None:
        return {}
    declared: dict[str, dict[str, str]] = {}
    extras = getattr(section, "model_extra", None) or {}
    for protocol in sorted(extras):
        raise ProtocolAliasStartupError(
            f"{config_path}: protocol_aliases.{protocol} is not a protocol "
            f"SabiRoute speaks. Known protocols: {sorted(SUPPORTED_ALIAS_PROTOCOLS)}"
        )
    for protocol in sorted(SUPPORTED_ALIAS_PROTOCOLS):
        entries = getattr(section, protocol, None) or {}
        for alias, target in entries.items():
            if not str(alias).strip():
                raise ProtocolAliasStartupError(
                    f"{config_path}: protocol_aliases.{protocol} has an empty alias name."
                )
            if not str(target).strip():
                raise ProtocolAliasStartupError(
                    f"{config_path}: protocol_aliases.{protocol}.{alias} has an "
                    f"empty target."
                )
            if target not in resolvable:
                raise ProtocolAliasStartupError(
                    f"{config_path}: protocol_aliases.{protocol}.{alias} points at "
                    f"{target!r}, which nothing resolves. Known names: "
                    f"{sorted(resolvable)}"
                )
            declared.setdefault(protocol, {})[str(alias)] = str(target)
    return declared


def _resolvable_names(registry: Any, policies: Any, combos: Any) -> set[str]:
    names = {deployment.name for deployment in registry.list_deployments()}
    if combos is not None:
        names.update(combo.name for combo in combos.list())
    names.update(policy.name for policy in policies.list())
    return names


def validate_key_allowlists(
    key_store: Any, *, resolvable: set[str], config_path: str
) -> None:
    """Cross-check every stored allowlist against the resolved model set.

    Only runs where a store can be listed cheaply; a KeyError-free no-op when
    the store exposes no ``list_keys``. Unknown names raise before the server
    accepts traffic. A stale entry is never silently pruned: the operator is
    told, because a pruned allowlist would silently widen a key.
    """
    list_keys = getattr(key_store, "list_keys", None)
    if list_keys is None:
        return
    offset = 0
    page = 200
    while True:
        records, total = list_keys(limit=page, offset=offset)
        for record in records:
            allowed = getattr(record, "allowed_models", None)
            if allowed is None:
                continue
            unknown = sorted(name for name in allowed if name not in resolvable)
            if unknown:
                raise AllowlistStartupError(
                    f"API key {record.key_id!r} ({record.name!r}) allows "
                    f"{unknown}, which {config_path} does not define. "
                    f"Known names: {sorted(resolvable)}"
                )
        offset += page
        if offset >= total or not records:
            return



def build_gateway_state(
    config_path: str | Path | None = None,
    *,
    config: SabiRouteConfig | None = None,
    client: EngineClient | None = None,
    key_store: ApiKeyStore | None = None,
    rate_limiter: RedisTokenBucket | None = None,
    free_pool: FreePoolPolicy | None = None,
    chat_store: SabiChatStore | None = None,
    idempotency: Any | None = None,
    quota_policy: QuotaPolicy | None = None,
    wallet_store: Any = None,
    paystack_initiator: Any = None,
    paystack_verifier: Any = None,
    billing_catalogue: Any = None,
    fx_service: Any = None,
    checkout_providers: dict[str, Any] | None = None,
    checkout_success_url: str | None = None,
) -> GatewayState:
    """Build gateway state from configuration.

    The config path defaults to ``SABIROUTE_CONFIG_PATH`` or the repo's
    ``config/config.yaml``. Pass ``config`` directly to skip file loading
    (used by tests and embedders), and ``client`` to inject a custom
    LiteLLM boundary client, and ``key_store`` to inject SabiRoute-owned key
    persistence (tests/embedders). When omitted, ``DATABASE_URL`` selects the
    PostgreSQL-backed store. Pass ``rate_limiter`` to inject Redis admission;
    otherwise it is configured from ``REDIS_URL`` or ``REDIS_HOST``.
    """

    load_runtime_routes = config is None
    if config is None:
        path = config_path or os.environ.get("SABIROUTE_CONFIG_PATH")
        config = load_config(path)

    registry = registry_from_config(config)
    # FS-005: alias -> policy name from the adopted policy file, or empty when
    # no file is adopted. Derived from the config's loaded policy so BOTH
    # construction paths carry it; the registry-backed validation below only
    # exists where a real registry is built.
    _adopted = getattr(config, "policy", None)
    if _adopted is not None:
        # Unconditional on every construction path: an injected config must not
        # carry an unknown policy name into a running router.
        from .policy import CODE_UNKNOWN_POLICY, PolicyError, shipped_policy_names

        _known = shipped_policy_names(Path(DEFAULT_ROUTES_PATH))
        _named = {route.policy for route in _adopted.document.routes}
        _unknown = sorted(_named - _known)
        if _unknown:
            raise PolicyError(
                CODE_UNKNOWN_POLICY,
                "routes name policies that do not exist: "
                + ", ".join(_unknown)
                + "; known: "
                + ", ".join(sorted(_known)),
            )
    policy_names: dict[str, str] = (
        {route.alias: route.policy for route in _adopted.document.routes}
        if _adopted is not None
        else {}
    )
    if load_runtime_routes:
        # Blank means unset: an empty SABIROUTE_ROUTES_PATH must select the
        # repository default, not the process working directory.
        routes_path = (os.environ.get("SABIROUTE_ROUTES_PATH") or "").strip() or str(
            DEFAULT_ROUTES_PATH
        )
        policies = PolicyRegistry.from_directory(routes_path, registry)
        # FS-005: the policy file decides which policy an alias resolves to.
        # Validated against the registry that actually exists, so a file naming
        # a policy that is not there refuses the start.
        loaded_policy = getattr(config, "policy", None)
        if loaded_policy is not None:
            known = {policy.name for policy in policies.list()}
            named = {
                route.alias: route.policy for route in loaded_policy.document.routes
            }
            unknown = sorted(set(named.values()) - known)
            if unknown:
                from .policy import CODE_UNKNOWN_POLICY, PolicyError

                raise PolicyError(
                    CODE_UNKNOWN_POLICY,
                    "routes name policies that do not exist: "
                    + ", ".join(unknown)
                    + "; known: "
                    + ", ".join(sorted(known)),
                )
            policy_names = named
        # A1: combos are optional. A missing directory is a supported state
        # (no combos), but an unreadable or invalid one is not: like routes,
        # a malformed chain fails startup instead of silently not existing.
        combos_path = (os.environ.get("SABIROUTE_COMBOS_PATH") or "").strip()
        combo_dir = Path(combos_path) if combos_path else DEFAULT_COMBOS_PATH
        combos = (
            ComboRegistry.from_directory(combo_dir, registry)
            if combo_dir.is_dir()
            else ComboRegistry()
        )
    else:
        # Explicitly injected configs are used by tests and embedders; keep
        # their policy and combo defaults independent of the repository's
        # production routes.
        policies = PolicyRegistry()
        combos = ComboRegistry()
    signals_backend = _signals_backend_from_env(
        config.routing_scoring.max_signal_age_seconds
    )
    health = HealthRegistry(backend=signals_backend)
    # FS-002: `deployment.cooldown` is emitted from the health registry's
    # own transition, so it fires once per cooldown entry rather than once
    # per failed request. The dispatcher is inert until config enables it.
    webhooks = WebhookDispatcher(config=config.webhooks)
    health.on_cooldown = lambda name, failure_class: webhooks.emit(
        "deployment.cooldown", deployment=name, failure_class=failure_class
    )

    # Pre-register every configured deployment so the console can render the
    # full route set before any traffic exists. Without this the health
    # snapshot is empty at cold start and the topology shows nothing, because
    # registration otherwise only happens on the first success/failure mark.
    for deployment in registry:
        health.register(deployment.name)
    metrics = Metrics()
    latency = LatencyTracker(backend=signals_backend)
    errors = ErrorTracker()
    usage = UsageTracker()

    router = Router(
        registry,
        health=health,
        policies=policies,
        scoring_settings=ScoringSettings(
            policy_version=config.routing_scoring.policy_version,
            reliability_weight=config.routing_scoring.reliability_weight,
            latency_weight=config.routing_scoring.latency_weight,
            minimum_samples=config.routing_scoring.minimum_samples,
            max_signal_age_seconds=config.routing_scoring.max_signal_age_seconds,
        ),
        latency=latency,
        # FS-002: the loader has to be called or nothing loads, and an empty
        # set is falsy so an unconfigured deployment keeps declaration-only
        # behaviour (spec: loading is off unless configured).
        evidence=build_evidence_from_config(
            (deployment.model_name, deployment.capability_evidence)
            for deployment in config.model_list
        ),
        # C0: source filter off unless source_typing.enabled is set.
        source_filter=SourceFilter(enabled=config.source_typing.enabled),
    )

    if client is None:
        # Blank means unset: an empty SABIROUTE_LITELLM_URL must select the
        # default proxy URL, not an empty base URL. Non-blank values,
        # including invalid ones, pass through unchanged.
        client = LiteLLMClient(
            base_url=(os.environ.get("SABIROUTE_LITELLM_URL") or "").strip()
            or DEFAULT_PROXY_URL,
            api_key=os.environ.get("LITELLM_MASTER_KEY") or None,
            timeout_seconds=float(config.litellm_settings.request_timeout),
        )

    # Captured before auto-creation below: an explicitly injected key store
    # signals a test/embedding context that manages its own stores, which must
    # not trigger a surprise database connection for the chat store either.
    stores_managed_by_caller = key_store is not None or chat_store is not None

    if key_store is None:
        database_url = os.environ.get("DATABASE_URL")
        key_store = PostgresApiKeyStore(database_url) if database_url else None

    idempotency_store = idempotency
    if idempotency_store is None:
        database_url = os.environ.get("DATABASE_URL")
        if key_store is not None and not hasattr(key_store, "_engine"):
            # Test and embedding injection only. Production with no PostgreSQL
            # URL has no process-local durable fallback.
            idempotency_store = IdempotencyStore()
        elif database_url:
            idempotency_store = PostgresIdempotencyStore(database_url)
        else:
            idempotency_store = None

    redis_client: Any = None
    if rate_limiter is None:
        redis_url = os.environ.get("REDIS_URL")
        redis_host = os.environ.get("REDIS_HOST")
        if redis_url:
            redis_client = Redis.from_url(redis_url, decode_responses=True)
            rate_limiter = RedisTokenBucket(redis_client)
        elif redis_host:
            # Blank means unset for numeric options too: int("") would crash
            # startup even though no value was really provided. Non-blank
            # invalid values still raise loudly instead of becoming defaults.
            redis_port = (os.environ.get("REDIS_PORT") or "").strip() or "6379"
            redis_db = (os.environ.get("REDIS_DB") or "").strip() or "0"
            redis_client = Redis(
                host=redis_host,
                port=int(redis_port),
                password=os.environ.get("REDIS_PASSWORD") or None,
                db=int(redis_db),
                decode_responses=True,
            )
            rate_limiter = RedisTokenBucket(redis_client)

    if free_pool is None:
        free_pool = _free_pool_from_env()

    if quota_policy is None:
        quota_policy = QuotaPolicy.from_env()

    # R6.3 / I5: optimisation settings load once here and are frozen on the state.
    # Invalid values raise ConfigValidationError, which is a startup failure rather
    # than a runtime degrade — an operator who mistyped a policy should not discover
    # it by silently serving uncompressed traffic. Absent section means defaults,
    # which is disabled.
    optimization = load_optimization_settings(
        (config.model_extra or {}).get("optimization")
    )

    if chat_store is None and not stores_managed_by_caller:
        # Neither store was injected, so this is a real deployment (or a
        # storeless test): both stores come from the environment together.
        database_url = os.environ.get("DATABASE_URL")
        chat_store = SabiChatStore(database_url) if database_url else None

    # Read-only schema compatibility validation (no mutation, no migration).
    # An incompatible schema fails startup instead of serving requests.
    if key_store is not None and hasattr(key_store, "_engine"):
        check_schema(key_store._engine)
        check_shared_inference_schema(key_store._engine)
    if chat_store is not None and hasattr(chat_store, "_engine"):
        check_sabichat_schema(chat_store._engine)

    if key_store is not None:
        try:
            validate_key_allowlists(
                key_store,
                resolvable=_resolvable_names(registry, policies, combos),
                config_path=os.environ.get("SABIROUTE_CONFIG_PATH", "config.yaml"),
            )
        except AllowlistStartupError:
            # An allowlist naming an unknown model is a configuration fault:
            # fail startup rather than serve a key whose grants are unknown.
            raise

    # FS-007: a per-protocol alias naming a protocol we do not speak, an empty
    # entry, or a target nothing resolves fails startup. The check runs whether
    # the config came from a file or was injected, so a test cannot build a
    # state the real loader would have refused.
    protocol_aliases = validate_protocol_aliases(
        config,
        resolvable=_resolvable_names(registry, policies, combos),
        config_path=os.environ.get("SABIROUTE_CONFIG_PATH", "config.yaml"),
    )

    # FS-001 M5b: config or env, either one enough. A test state built with
    # ``make_config`` never enables it, so the existing suite emits nothing.
    otel: SpanExporter = (
        exporter_from_env(config_enabled=config.otel.enabled)
    )

    # TBR-12 / TBR-13: built only when the config enables them, so an
    # unconfigured gateway holds ``None`` and the request path is unchanged.
    cache_settings = getattr(config, "response_cache", None)
    response_cache = (
        ResponseCache(
            ResponseCachePolicy(
                enabled=cache_settings.enabled,
                max_entries=cache_settings.max_entries,
                ttl_seconds=cache_settings.ttl_seconds,
            )
        )
        if cache_settings is not None and cache_settings.enabled
        else None
    )
    semantic_settings = getattr(cache_settings, "semantic", None)
    semantic_cache = (
        SemanticCache(
            SemanticCachePolicy(
                enabled=semantic_settings.enabled,
                max_entries=semantic_settings.max_entries,
                ttl_seconds=semantic_settings.ttl_seconds,
                threshold=semantic_settings.threshold,
            )
        )
        if (
            response_cache is not None
            and semantic_settings is not None
            and semantic_settings.enabled
        )
        else None
    )
    agent_settings = getattr(config, "agent_protocols", None)
    acp_settings = getattr(agent_settings, "acp", None)
    if acp_settings is not None and acp_settings.enabled:
        # D-15-F: a public peer is refused here, at startup, not on first use.
        validate_peers(acp_settings)
    acp_client = (
        AcpClient(acp_settings)
        if acp_settings is not None and acp_settings.enabled
        else None
    )
    a2a_settings = getattr(agent_settings, "a2a", None)
    media_settings = getattr(config, "media_cache", None)
    media_cache = (
        MediaCache(
            MediaCachePolicy(
                enabled=media_settings.enabled,
                max_entries=media_settings.max_entries,
                max_bytes_total=media_settings.max_bytes_total,
                max_bytes_per_entry=media_settings.max_bytes_per_entry,
                ttl_seconds=media_settings.ttl_seconds,
            )
        )
        if media_settings is not None and media_settings.enabled
        else None
    )
    conversation_settings = getattr(config, "conversations", None)
    conversations = (
        ConversationStore(
            ConversationPolicy(
                enabled=conversation_settings.enabled,
                max_turns_per_conversation=conversation_settings.max_turns_per_conversation,
                max_bytes_per_turn=conversation_settings.max_bytes_per_turn,
                retention_days=conversation_settings.retention_days,
            )
        )
        if conversation_settings is not None and conversation_settings.enabled
        else None
    )

    return GatewayState(
        config=config,
        registry=registry,
        policies=policies,
        policy=getattr(config, "policy", None),
        policy_names=policy_names,
        combos=combos,
        otel=otel,
        response_cache=response_cache,
        semantic_cache=semantic_cache,
        conversations=conversations,
        media_cache=media_cache,
        acp_client=acp_client,
        a2a_settings=a2a_settings,
        router=router,
        health=health,
        webhooks=webhooks,
        protocol_aliases=protocol_aliases,
        metrics=metrics,
        latency=latency,
        errors=errors,
        usage=usage,
        client=client,
        key_store=key_store,
        idempotency=idempotency_store,
        rate_limiter=rate_limiter,
        redis_client=redis_client,
        free_pool=free_pool,
        chat_store=chat_store,
        quota_policy=quota_policy,
        optimization=optimization,
        wallet_store=wallet_store,
        paystack_initiator=paystack_initiator,
        paystack_verifier=paystack_verifier,
        billing_catalogue=billing_catalogue,
        fx_service=fx_service,
        checkout_providers=dict(checkout_providers or {}),
        checkout_success_url=checkout_success_url,
    )


def _free_pool_from_env() -> FreePoolPolicy:
    """Build the Free Pool policy from the environment. Disabled by default.

    ``SABIROUTE_FREEPOOL_ENABLED`` accepts ``1``/``true``/``yes``/``on``
    (case-insensitive); anything else, including unset, means disabled.
    ``SABIROUTE_FREEPOOL_DEPLOYMENTS`` is a comma-separated allowlist of
    configured deployment aliases. Blank entries are ignored.
    """
    raw_enabled = (os.environ.get("SABIROUTE_FREEPOOL_ENABLED") or "").strip().lower()
    enabled = raw_enabled in {"1", "true", "yes", "on"}
    raw_deployments = os.environ.get("SABIROUTE_FREEPOOL_DEPLOYMENTS") or ""
    eligible = frozenset(
        part.strip() for part in raw_deployments.split(",") if part.strip()
    )
    return FreePoolPolicy(enabled=enabled, eligible_deployments=eligible)


def _policy_names(config: Any) -> dict[str, Any]:
    """Aliases from the loaded policy file, or an empty map when none is loaded.

    ``policy`` is optional config state, and a loaded policy may not have a
    document yet. Both are legitimate at startup, so neither may be deferred
    as an attribute access on None.
    """
    policy = getattr(config, "policy", None)
    document = getattr(policy, "document", None)
    routes = getattr(document, "routes", None) or []
    return {route.alias: route.policy for route in routes}


def empty_gateway_state(*, client: EngineClient | None = None) -> GatewayState:
    """Degraded state with no deployments, used when startup fails."""

    config = SabiRouteConfig()
    registry = ProviderRegistry()
    policies = PolicyRegistry()
    health = HealthRegistry()
    latency = LatencyTracker()

    router = Router(
        registry,
        health=health,
        policies=policies,
        latency=latency,
        # FS-002: same loader at this site. A default-constructed config has an
        # empty model_list, so this yields an empty (falsy) evidence set.
        evidence=build_evidence_from_config(
            (deployment.model_name, deployment.capability_evidence)
            for deployment in config.model_list
        ),
        # C0: source filter off unless source_typing.enabled is set.
        source_filter=SourceFilter(enabled=config.source_typing.enabled),
    )

    return GatewayState(
        config=config,
        registry=registry,
        policies=policies,
        policy=getattr(config, "policy", None),
        policy_names=_policy_names(config),
        combos=ComboRegistry(),
        router=router,
        health=health,
        metrics=Metrics(),
        latency=latency,
        errors=ErrorTracker(),
        usage=UsageTracker(),
        client=client or LiteLLMClient(),
        key_store=None,
        idempotency=None,
        rate_limiter=None,
    )
