"""Client API-key primitives. Plaintext keys are returned only at issuance."""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Protocol
from uuid import uuid4

_KEY_PATTERN = re.compile(r"^sr_live_([a-f0-9]{24})_([A-Za-z0-9_-]{43})$")


@dataclass(frozen=True, slots=True)
class ApiKeyRecord:
    """Persistable, non-secret client key metadata and one-way digest."""

    key_id: str
    key_hash: str
    project_id: str
    name: str
    created_at: datetime
    revoked_at: datetime | None = None
    metadata: dict[str, Any] | None = None
    lineage_id: str | None = None
    allowed_models: tuple[str, ...] | None = None
    # S2 (WP-03, Phase 80): optional ownership, provider allowlist and
    # lifecycle timestamps. Every field is nullable and defaults to None, so
    # every legacy operator key reads back exactly as before.
    organisation_id: str | None = None
    workspace_id: str | None = None
    owner_member_id: str | None = None
    allowed_providers: tuple[str, ...] | None = None
    expires_at: datetime | None = None
    last_used_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class ApiKeyIdentity:
    """Trusted request identity derived only after successful key validation.

    ``allowed_models`` is the key's model allowlist (FS-003). ``None`` means
    unrestricted, which is the behaviour of every key issued before the
    field existed. ``allowed_providers`` is the S2 declared-provider
    allowlist with the same ``None`` = unrestricted meaning.
    """

    key_id: str
    project_id: str
    lineage_id: str | None = None
    allowed_models: tuple[str, ...] | None = None
    allowed_providers: tuple[str, ...] | None = None
    # S3 (WP-04, P-S3-10): workspace-scoped keys are the only ones that use
    # the consolidated admission order. Legacy operator keys are None.
    workspace_id: str | None = None
    # S4a (WP-05, P-S4A-17): organisation owning the wallet; None for legacy keys.
    organisation_id: str | None = None


#: S2 (P-S2-12): a key's ``last_used_at`` is written at most once per minute.
LAST_USED_TOUCH_SECONDS = 60


def _as_aware_utc(value: datetime | None) -> datetime | None:
    """S2: rows read back from SQLite carry naive datetimes; normalise to UTC."""
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _provider_token(value: str) -> str:
    return value.strip().lower()


def deployment_declared_tokens(deployment: Any) -> frozenset[str]:
    """S2 (P-S2-07): the declared tokens one deployment matches on.

    Name, declared ``aggregator`` when non-null, and declared ``source_type``
    (``first_party`` when absent). Never the real upstream behind an
    aggregator: unknown stays unknown.
    """
    tokens = {_provider_token(str(deployment.name))}
    aggregator = getattr(deployment, "aggregator", None)
    if aggregator:
        tokens.add(_provider_token(str(aggregator)))
    tokens.add(_provider_token(str(getattr(deployment, "source_type", None) or "first_party")))
    return frozenset(token for token in tokens if token)


def declared_provider_identities(registry: Any) -> frozenset[str]:
    """Union of declared tokens across the registered deployments."""
    tokens: set[str] = set()
    for deployment in registry.list_deployments():
        tokens.update(deployment_declared_tokens(deployment))
    return frozenset(tokens)


def normalise_allowed_providers(requested: Sequence[str]) -> tuple[str, ...]:
    """Lower-case, strip and de-duplicate an allowlist; refuse an empty one."""
    cleaned = tuple(
        dict.fromkeys(
            token for token in (_provider_token(str(entry)) for entry in requested) if token
        )
    )
    if not cleaned:
        raise ValueError("allowed_providers must name at least one provider.")
    return cleaned


def provider_allowed(allowed_providers: Sequence[str] | None, deployment: Any) -> bool:
    """S2 (CR-OD-W7): fail-closed declared-identity predicate.

    ``None`` is unrestricted (every legacy key). A set matches a deployment
    only when it intersects the deployment's declared tokens.
    """
    if allowed_providers is None:
        return True
    wanted = {_provider_token(str(entry)) for entry in allowed_providers}
    return bool(wanted & deployment_declared_tokens(deployment))


@dataclass(frozen=True, slots=True)
class ApiKeyRateLimit:
    """Per-key token-bucket refill rate and maximum burst, in requests."""

    requests_per_minute: int
    burst_capacity: int

    def __post_init__(self) -> None:
        if self.requests_per_minute < 1 or self.burst_capacity < 1:
            raise ValueError("Rate limits and burst capacity must be positive integers.")


@dataclass(frozen=True, slots=True)
class ApiKeyBudget:
    """Optional per-key daily and monthly token/USD ceilings."""

    daily_tokens: int | None = None
    monthly_tokens: int | None = None
    daily_cost_usd: Decimal | None = None
    monthly_cost_usd: Decimal | None = None

    def __post_init__(self) -> None:
        if all(
            value is None
            for value in (
                self.daily_tokens,
                self.monthly_tokens,
                self.daily_cost_usd,
                self.monthly_cost_usd,
            )
        ):
            raise ValueError("At least one budget limit must be configured.")
        if any(
            value is not None and value < 1 for value in (self.daily_tokens, self.monthly_tokens)
        ):
            raise ValueError("Token budgets must be positive integers.")
        if any(
            value is not None and value <= 0
            for value in (self.daily_cost_usd, self.monthly_cost_usd)
        ):
            raise ValueError("Monetary budgets must be positive.")


#: Allowed usage-source attributions. ``unknown`` is the default for every
#: request and the permanent value for historical rows: attribution is never
#: backfilled or invented. ``byok`` and ``paid`` are reserved for future
#: arrangements that do not exist yet; only ``free_pool`` is assigned today.
USAGE_SOURCES = frozenset({"unknown", "free_pool", "byok", "paid"})

#: Internal request-body field carrying the canonical SabiChat user ID from
#: the chat backend to the gateway over the in-process call. It is popped
#: like the Free Chat marker and is NEVER trusted from ordinary API-key
#: callers: only a request bearing the server-held SabiChat service key may
#: establish it, and it is never forwarded to LiteLLM, logs, or usage rows.
SABI_USER_ID_FIELD = "sabi_route_user_id"

#: Bounds for a trusted internal user ID. Anything else on the service path
#: is a server-side bug and fails the request loudly instead of proceeding
#: without identity.
MAX_USER_ID_CHARS = 128


@dataclass(frozen=True, slots=True)
class RequestUsageEvent:
    """One durable accounting row for one authenticated client request."""

    request_id: str
    key_id: str
    project_id: str
    created_at: datetime
    requested_alias: str | None
    final_deployment: str | None = None
    final_status: int | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None
    failure_category: str | None = None
    estimated_input_tokens: int | None = None
    reserved_tokens: int | None = None
    actual_cost_usd: Decimal | None = None
    estimated_cost_usd: Decimal | None = None
    routing_decisions: tuple[dict[str, Any], ...] = ()
    feature_schema_version: str | None = "1.0"
    pre_routing_features: tuple[dict[str, Any], ...] = ()
    usage_source: str = "unknown"
    #: FS-003 cost provenance. ``cost_source`` labels where ``actual_cost_usd``
    #: came from; a null cost is always labelled 'unknown' and never zero.
    cost_source: str = "unknown"
    #: ISO-4217 code. Null means the unit is unknown; no code path implies USD.
    currency: str | None = None
    #: Owner-supplied label identifying the prices that produced the cost.
    price_version: str | None = None
    #: Reserved for a verified provider-reported figure (spec Q2). Never written.
    provider_reported_cost_usd: Decimal | None = None
    #: FS-006 phase 35: ``{"ids": [...], "tokens": N}`` for requests that
    #: injected memory; null for every non-memory request. Additive column.
    memory_injected: dict[str, Any] | None = None
    #: TE-1 (phase 65): provider-reported cache accounting. Additive,
    #: nullable, no backfill: NULL means unknown — a provider that reports
    #: nothing records ``cache_source="none"`` with NULL counts, and a cache
    #: hit is never inferred from a hash, latency or prompt equality.
    cached_tokens: int | None = None
    cache_write_tokens: int | None = None
    #: Plan default is "unknown" (review-r1 LOW on PR #285): a row with no
    #: provider usage at all is unknown; the event layer only ever writes
    #: a concrete provider name or "none". Legacy NULL rows read back as NULL.
    cache_source: str | None = "unknown"


class UsageEventValidationError(ValueError):
    """Raised when a finalized request contains inconsistent attempt telemetry."""


def _aware_timestamp(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        return None
    return parsed if parsed.tzinfo is not None else None


def validate_usage_event_finalization(event: RequestUsageEvent) -> None:
    """Validate the request/attempt contract before persisting final telemetry.

    An in-progress admission row may have no attempts. Once attempts are
    finalized, every feature snapshot must have exactly one corresponding
    outcome, with matching logical request, sequential attempt number, and an
    eligible selected deployment.
    """
    if not isinstance(event.request_id, str) or not event.request_id:
        raise UsageEventValidationError("finalized request requires a request identifier")
    if (
        isinstance(event.final_status, bool)
        or not isinstance(event.final_status, int)
        or not 100 <= event.final_status <= 599
    ):
        raise UsageEventValidationError("finalized request requires an HTTP final_status")
    if event.usage_source not in USAGE_SOURCES:
        raise UsageEventValidationError("finalized request has an unknown usage_source")

    features = event.pre_routing_features
    outcomes = event.routing_decisions
    if len(features) != len(outcomes):
        raise UsageEventValidationError("feature/outcome attempt counts differ")
    if not features:
        return

    if not event.final_deployment:
        raise UsageEventValidationError("attempted request requires a final_deployment")

    for index, (feature, outcome) in enumerate(zip(features, outcomes, strict=True), start=1):
        if not isinstance(feature, Mapping):
            raise UsageEventValidationError("feature snapshot must be an object")
        if feature.get("logical_request_id") != event.request_id:
            raise UsageEventValidationError("feature logical request identifier differs")
        attempt_number = feature.get("attempt_number")
        if (
            isinstance(attempt_number, bool)
            or not isinstance(attempt_number, int)
            or attempt_number != index
        ):
            raise UsageEventValidationError("feature attempt number is not sequential")
        if (
            event.feature_schema_version is not None
            and feature.get("feature_schema_version") != event.feature_schema_version
        ):
            raise UsageEventValidationError("feature schema version differs from request schema")

        if not isinstance(outcome, Mapping):
            raise UsageEventValidationError("attempt outcome must be an object")
        outcome_ids = [
            outcome.get(name)
            for name in ("request_id", "logical_request_id")
            if outcome.get(name) is not None
        ]
        if not outcome_ids or any(value != event.request_id for value in outcome_ids):
            raise UsageEventValidationError("outcome logical request identifier differs")
        fallback_attempt = outcome.get("fallback_attempt")
        if (
            isinstance(fallback_attempt, bool)
            or not isinstance(fallback_attempt, int)
            or fallback_attempt != index
        ):
            raise UsageEventValidationError("outcome attempt number is not sequential")
        if outcome.get("outcome") not in {"success", "failure"}:
            raise UsageEventValidationError("attempt outcome label is missing or invalid")

        selected = outcome.get("selected_deployment")
        if not isinstance(selected, str) or not selected:
            raise UsageEventValidationError("attempt outcome requires selected_deployment")
        for field in (
            "candidate_deployments",
            "capability_eligible_deployments",
            "health_eligible_deployments",
        ):
            candidates = feature.get(field)
            if not isinstance(candidates, Sequence) or isinstance(candidates, (str, bytes)):
                raise UsageEventValidationError(f"feature snapshot requires {field}")
            if selected not in candidates:
                raise UsageEventValidationError(f"selected deployment was not in {field}")
        outcome_eligible = outcome.get("eligible_deployments")
        if outcome_eligible is not None:
            if not isinstance(outcome_eligible, Sequence) or isinstance(
                outcome_eligible, (str, bytes)
            ):
                raise UsageEventValidationError("outcome eligible_deployments must be a list")
            if selected not in outcome_eligible:
                raise UsageEventValidationError(
                    "outcome selected deployment is outside its eligible set"
                )

        if (
            feature.get("feature_schema_version") == "1.1"
            or outcome.get("attempt_schema_version") == "1.1"
        ):
            if (
                feature.get("feature_schema_version") != "1.1"
                or outcome.get("attempt_schema_version") != "1.1"
            ):
                raise UsageEventValidationError("feature and outcome schema versions disagree")
            decision_at = _aware_timestamp(feature.get("decision_timestamp"))
            started_at = _aware_timestamp(outcome.get("attempt_started_at"))
            completed_at = _aware_timestamp(outcome.get("attempt_completed_at"))
            recorded_at = _aware_timestamp(outcome.get("outcome_recorded_at"))
            if None in (decision_at, started_at, completed_at, recorded_at):
                raise UsageEventValidationError(
                    "schema 1.1 attempt requires timezone-aware provenance timestamps"
                )
            assert decision_at is not None
            assert started_at is not None
            assert completed_at is not None
            assert recorded_at is not None
            if not decision_at <= started_at <= completed_at <= recorded_at:
                raise UsageEventValidationError("attempt provenance timestamps are out of order")

    if outcomes[-1].get("selected_deployment") != event.final_deployment:
        raise UsageEventValidationError(
            "final_deployment differs from the last selected deployment"
        )


def validate_pre_routing_feature_snapshot(
    request_id: str,
    attempt_number: int,
    snapshot: Mapping[str, Any],
    existing_schema_version: str | None,
) -> None:
    """Validate one decision snapshot before it is durably appended."""
    if snapshot.get("logical_request_id") != request_id:
        raise UsageEventValidationError("feature logical request identifier differs")
    saved_attempt_number = snapshot.get("attempt_number")
    if (
        isinstance(saved_attempt_number, bool)
        or not isinstance(saved_attempt_number, int)
        or saved_attempt_number != attempt_number
    ):
        raise UsageEventValidationError("feature attempt number is not sequential")
    schema_version = snapshot.get("feature_schema_version")
    if schema_version not in {"1.0", "1.1"}:
        raise UsageEventValidationError("unsupported feature schema version")
    if existing_schema_version is not None and schema_version != existing_schema_version:
        raise UsageEventValidationError("feature schema version differs from request schema")
    for field in (
        "candidate_deployments",
        "capability_eligible_deployments",
        "health_eligible_deployments",
    ):
        candidates = snapshot.get(field)
        if not isinstance(candidates, Sequence) or isinstance(candidates, (str, bytes)):
            raise UsageEventValidationError(f"feature snapshot requires {field}")
    if schema_version == "1.1" and _aware_timestamp(snapshot.get("decision_timestamp")) is None:
        raise UsageEventValidationError(
            "schema 1.1 feature requires a timezone-aware decision timestamp"
        )


class ApiKeyStore(Protocol):
    """Persistence contract used by the key lifecycle and auth boundary."""

    def create(self, record: ApiKeyRecord) -> None: ...

    def get(self, key_id: str) -> ApiKeyRecord | None: ...

    def list_keys(
        self,
        *,
        limit: int,
        offset: int,
        organisation_id: str | None = None,
        workspace_id: str | None = None,
        workspace_ids: tuple[str, ...] | list[str] | None = None,
        owner_member_id: str | None = None,
        include_owned_by: str | None = None,
    ) -> tuple[list[ApiKeyRecord], int]: ...

    def touch_last_used(self, key_id: str, at: datetime) -> bool: ...

    def revoke(self, key_id: str, at: datetime) -> bool: ...

    def rotate(self, old_key_id: str, new_record: ApiKeyRecord, at: datetime) -> bool: ...

    def get_rate_limit(self, key_id: str) -> ApiKeyRateLimit | None: ...

    def set_rate_limit(self, key_id: str, limit: ApiKeyRateLimit | None) -> bool: ...

    def get_budget(self, key_id: str) -> ApiKeyBudget | None: ...

    def set_budget(self, key_id: str, budget: ApiKeyBudget | None) -> bool: ...

    def get_budget_usage(self, key_id: str, now: datetime) -> dict[str, dict[str, Any]]: ...

    def reserve_budget(
        self,
        key_id: str,
        request_id: str,
        estimated_tokens: int,
        estimated_cost_usd: Decimal | None,
        now: datetime,
    ) -> str | None: ...

    def reconcile_budget(
        self,
        key_id: str,
        request_id: str,
        actual_tokens: int | None,
        actual_cost_usd: Decimal | None,
    ) -> None: ...

    def release_budget(self, key_id: str, request_id: str) -> None: ...

    # S3 (WP-04, Phase 82): workspace budgets (used only on the consolidated
    # admission path when cloud_account.enabled is true).
    def get_workspace_budgets(self, workspace_id: str) -> list[dict[str, Any]]: ...

    def reserve_workspace_budget(
        self,
        workspace_id: str,
        request_id: str,
        estimated_micro_usd: int,
        now: datetime,
    ) -> dict[str, Any] | None: ...

    def reconcile_workspace_budget(
        self, workspace_id: str, request_id: str, actual_micro_usd: int | None
    ) -> None: ...

    def release_workspace_budget(self, workspace_id: str, request_id: str) -> None: ...

    def create_usage_event(self, event: RequestUsageEvent) -> None: ...

    def append_pre_routing_feature_snapshot(
        self, request_id: str, snapshot: Mapping[str, Any]
    ) -> bool: ...

    def finalize_usage_event(self, event: RequestUsageEvent) -> bool: ...

    def list_usage_events(
        self, key_id: str, *, limit: int, offset: int
    ) -> tuple[list[RequestUsageEvent], int]: ...

    def aggregate_daily_usage(
        self, *, start: datetime, end: datetime, timezone_name: str
    ) -> list[dict[str, Any]]: ...

    def first_usage_recorded_at(self) -> datetime | None: ...

    def list_usage_events_between(
        self, *, start: datetime, end: datetime
    ) -> list[RequestUsageEvent]: ...
    def list_recent_usage(self, *, limit: int) -> list[RequestUsageEvent]: ...

    def get_shared_inference(self) -> bool | None: ...

    def set_shared_inference(self, enabled: bool, actor: str) -> None: ...

    def previous_shared_inference(self) -> bool | None: ...

    def shared_inference_status(self) -> dict[str, Any]: ...

    def check_and_reserve_quota(
        self,
        user_id: str,
        request_id: str,
        estimate: int,
        window_start: datetime,
        quota: int,
    ) -> bool: ...

    def settle_quota(
        self, user_id: str, request_id: str, actual_tokens: int | None
    ) -> None: ...

    def release_quota(self, user_id: str, request_id: str) -> None: ...

    def get_quota_usage(self, user_id: str, window_start: datetime) -> dict[str, int]: ...


_UNSET: Any = object()


def _new_key_record(
    *, project_id: str, name: str, metadata: dict[str, Any] | None = None,
    lineage_id: str | None = None,
    allowed_models: tuple[str, ...] | None = None,
    organisation_id: str | None = None,
    workspace_id: str | None = None,
    owner_member_id: str | None = None,
    allowed_providers: tuple[str, ...] | None = None,
    expires_at: datetime | None = None,
) -> tuple[ApiKeyRecord, str]:
    key_id = secrets.token_hex(12)
    secret = secrets.token_urlsafe(32)
    plaintext = f"sr_live_{key_id}_{secret}"
    record = ApiKeyRecord(
        key_id=key_id,
        key_hash=hashlib.sha256(plaintext.encode("utf-8")).hexdigest(),
        project_id=project_id,
        name=name,
        created_at=datetime.now(UTC),
        metadata=metadata or {},
        lineage_id=lineage_id if lineage_id is not None else str(uuid4()),
        allowed_models=allowed_models if allowed_models is None else tuple(allowed_models),
        organisation_id=organisation_id,
        workspace_id=workspace_id,
        owner_member_id=owner_member_id,
        allowed_providers=None if allowed_providers is None else tuple(allowed_providers),
        expires_at=expires_at,
    )
    return record, plaintext


def canonical_tenant_project_id(record: ApiKeyRecord) -> str:
    """Return the canonical project scope for a tenant key, or refuse it."""
    tenant_fields = record.organisation_id is not None, record.workspace_id is not None
    if tenant_fields == (False, False):
        return record.project_id
    if tenant_fields != (True, True):
        raise ValueError("Incomplete tenant ownership.")
    if record.project_id != record.workspace_id:
        raise ValueError("Mismatched tenant project ownership.")
    return record.workspace_id


def issue_api_key(
    store: ApiKeyStore,
    *,
    project_id: str,
    name: str,
    metadata: dict[str, Any] | None = None,
    allowed_models: tuple[str, ...] | None = None,
    organisation_id: str | None = None,
    workspace_id: str | None = None,
    owner_member_id: str | None = None,
    allowed_providers: tuple[str, ...] | None = None,
    expires_at: datetime | None = None,
) -> tuple[ApiKeyRecord, str]:
    tenant_fields = organisation_id is not None, workspace_id is not None
    if tenant_fields != (False, False):
        if tenant_fields != (True, True):
            raise ValueError("Tenant keys require organisation_id and workspace_id.")
        if project_id != workspace_id:
            raise ValueError("Tenant project_id must equal workspace_id.")
    """Create a random key and persist only its SHA-256 digest.

    ``allowed_models=None`` and ``allowed_providers=None`` issue an
    unrestricted key, which is what every key issued before those fields was.
    """
    record, plaintext = _new_key_record(
        project_id=project_id,
        name=name,
        metadata=metadata,
        allowed_models=allowed_models,
        organisation_id=organisation_id,
        workspace_id=workspace_id,
        owner_member_id=owner_member_id,
        allowed_providers=allowed_providers,
        expires_at=expires_at,
    )
    store.create(record)
    return record, plaintext


def rotate_api_key(
    store: ApiKeyStore,
    old_key_id: str,
    *,
    allowed_providers: Any = _UNSET,
    expires_at: Any = _UNSET,
    now: datetime | None = None,
) -> tuple[ApiKeyRecord, str] | None:
    """Atomically revoke a key and issue its replacement, if it is active.

    S2 (P-S2-10): the replacement inherits the tenant columns, lineage,
    ``allowed_providers`` and ``expires_at`` unless the caller overrides
    the last two. An expired key is inactive, like a revoked one.
    """
    at = now or datetime.now(UTC)
    old_record = store.get(old_key_id)
    old_expires = _as_aware_utc(old_record.expires_at) if old_record is not None else None
    if (
        old_record is None
        or old_record.revoked_at is not None
        or (old_expires is not None and at >= old_expires)
    ):
        return None
    try:
        canonical_tenant_project_id(old_record)
    except ValueError:
        return None

    # NULL-lineage legacy keys: establish a fresh lineage row in the same
    # transaction as the rotation (handled inside store.rotate via the
    # same-transaction backstop). Do not mint a dangling pointer here.
    new_record, plaintext = _new_key_record(
        project_id=old_record.project_id,
        name=old_record.name,
        metadata=old_record.metadata,
        lineage_id=old_record.lineage_id,
        allowed_models=old_record.allowed_models,
        organisation_id=old_record.organisation_id,
        workspace_id=old_record.workspace_id,
        owner_member_id=old_record.owner_member_id,
        allowed_providers=(
            old_record.allowed_providers if allowed_providers is _UNSET else allowed_providers
        ),
        expires_at=old_record.expires_at if expires_at is _UNSET else expires_at,
    )
    if not store.rotate(old_key_id, new_record, at):
        return None
    return new_record, plaintext


def revoke_api_key(store: ApiKeyStore, key_id: str) -> bool:
    """Revoke a key without returning or logging any credential material."""
    return store.revoke(key_id, datetime.now(UTC))


def authenticate_api_key(
    store: ApiKeyStore, plaintext: str, *, now: datetime | None = None
) -> ApiKeyRecord | None:
    """Validate format, identifier, revocation/expiry state, and one-way digest.

    S2 (P-S2-11/12): an expired key is refused exactly like a revoked one,
    and a successful authentication records ``last_used_at`` at most once per
    minute. A failed touch never denies a valid request.
    """
    match = _KEY_PATTERN.fullmatch(plaintext)
    if match is None:
        return None

    at = now or datetime.now(UTC)
    key_id = match.group(1)
    record = store.get(key_id)
    if record is None or record.revoked_at is not None:
        return None
    try:
        canonical_tenant_project_id(record)
    except ValueError:
        return None
    expires = _as_aware_utc(record.expires_at)
    if expires is not None and at >= expires:
        return None

    presented_hash = hashlib.sha256(plaintext.encode("utf-8")).hexdigest()
    if not hmac.compare_digest(record.key_hash, presented_hash):
        return None
    last_used = _as_aware_utc(record.last_used_at)
    if last_used is None or (at - last_used).total_seconds() >= LAST_USED_TOUCH_SECONDS:
        try:
            store.touch_last_used(key_id, at)
        except Exception:  # noqa: BLE001 - a touch fault never denies a valid key
            pass
    return record
