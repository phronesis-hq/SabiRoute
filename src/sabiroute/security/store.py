"""PostgreSQL persistence for SabiRoute-owned API-key records."""

from __future__ import annotations

import dataclasses
import logging
import os
from collections.abc import Mapping
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import uuid4

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    Numeric,
    SmallInteger,
    String,
    Table,
    Text,
    UniqueConstraint,
    and_,
    case,
    create_engine,
    delete,
    false,
    func,
    insert,
    or_,
    select,
    update,
)
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError

from .keys import (
    ApiKeyBudget,
    ApiKeyRateLimit,
    ApiKeyRecord,
    RequestUsageEvent,
    validate_pre_routing_feature_snapshot,
    validate_usage_event_finalization,
)

_METADATA = MetaData()
_API_KEYS = Table(
    "sabiroute_api_keys",
    _METADATA,
    Column("key_id", String(24), primary_key=True),
    Column("key_hash", String(64), nullable=False),
    Column("project_id", String(128), nullable=False, index=True),
    Column("name", String(128), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("revoked_at", DateTime(timezone=True), nullable=True),
    Column("metadata_json", JSON, nullable=False, default=dict),
    Column("lineage_id", String(36), nullable=True),
    # FS-003: nullable model allowlist. NULL means unrestricted, which is
    # how every pre-existing row reads; no row is ever backfilled.
    # Stored as JSON rather than text[] so the SQLite test backend keeps
    # working; the semantics are identical for a list of strings.
    Column("allowed_models", JSON, nullable=True),
    # S0 (WP-01, 0011): nullable key ownership. NULL means a legacy operator
    # key; no row is ever backfilled and no FK is declared so pre-existing
    # rows stay valid.
    Column("organisation_id", String(36), nullable=True, index=True),
    Column("workspace_id", String(36), nullable=True, index=True),
    Column("owner_member_id", String(36), nullable=True, index=True),
    # S2 (WP-03, 0013): nullable provider allowlist and lifecycle timestamps.
    # NULL allowed_providers = unrestricted; NULL expires_at = never expires;
    # NULL last_used_at = never used. No backfill.
    Column("allowed_providers", JSON, nullable=True),
    Column("expires_at", DateTime(timezone=True), nullable=True),
    Column("last_used_at", DateTime(timezone=True), nullable=True),
)
_API_KEY_RATE_LIMITS = Table(
    "sabiroute_api_key_rate_limits",
    _METADATA,
    Column("key_id", String(24), ForeignKey("sabiroute_api_keys.key_id"), primary_key=True),
    Column("requests_per_minute", Integer, nullable=False),
    Column("burst_capacity", Integer, nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)
_REQUEST_USAGE = Table(
    "sabiroute_request_usage",
    _METADATA,
    Column("request_id", String(36), primary_key=True),
    Column("key_id", String(24), ForeignKey("sabiroute_api_keys.key_id"), nullable=False),
    Column("project_id", String(128), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("requested_alias", String(256), nullable=True),
    Column("final_deployment", String(256), nullable=True),
    Column("final_status", Integer, nullable=True),
    Column("prompt_tokens", Integer, nullable=True),
    Column("completion_tokens", Integer, nullable=True),
    Column("total_tokens", Integer, nullable=True),
    Column("failure_category", String(64), nullable=True),
    Column("estimated_input_tokens", Integer, nullable=True),
    Column("reserved_tokens", Integer, nullable=True),
    Column("estimated_cost_usd", Numeric(20, 10), nullable=True),
    Column("actual_cost_usd", Numeric(20, 10), nullable=True),
    Column("routing_decisions", JSON, nullable=False, default=list),
    Column("feature_schema_version", String(16), nullable=True, default="1.0"),
    Column("pre_routing_features", JSON, nullable=False, default=list),
    Column("usage_source", String(16), nullable=True),
    Column("cost_source", String(32), nullable=False, server_default="unknown"),
    Column("currency", String(3), nullable=True),
    Column("price_version", String(64), nullable=True),
    Column("provider_reported_cost_usd", Numeric(18, 8), nullable=True),
    # FS-006 phase 35: additive, nullable. Null for every non-memory request.
    Column("memory_injected", JSON, nullable=True),
    # TE-1 (phase 65): additive, nullable cache accounting. NULL means
    # unknown; existing rows read back unchanged (no backfill).
    Column("cached_tokens", Integer, nullable=True),
    Column("cache_write_tokens", Integer, nullable=True),
    Column("cache_source", String(16), nullable=True),
)
Index(
    "ix_sabiroute_request_usage_created_cost_source",
    _REQUEST_USAGE.c.created_at,
    _REQUEST_USAGE.c.cost_source,
)
Index("ix_sabiroute_request_usage_key_time", _REQUEST_USAGE.c.key_id, _REQUEST_USAGE.c.created_at)
#: Date-leading index. Serves two different query shapes for opposite reasons:
#: ``list_recent_usage`` (``ORDER BY created_at DESC LIMIT n``, no key filter)
#: becomes a short backward index scan instead of a full scan plus top-N sort;
#: and ``aggregate_daily_usage`` can start at the window's lower bound instead
#: of reading rows that predate it. The second benefit only materialises once
#: the ledger retains history older than the queried window.
#:
#: OPERATIONAL WARNING: on an existing deployment this index must be created
#: with ``CREATE INDEX CONCURRENTLY`` *outside* any transaction, because the
#: schema-apply path runs ``create_all`` inside ``engine.begin()`` and a plain
#: ``CREATE INDEX`` there takes a write lock on the ledger that records billing
#: and quota settlement. Create it concurrently BEFORE deploying this change so
#: ``create_all`` finds it present and emits nothing. ``check_schema`` validates
#: tables and columns, not indexes, so a deployment that skips this step still
#: starts — it simply runs the slow plan until the index is built.
Index("ix_sabiroute_request_usage_time", _REQUEST_USAGE.c.created_at)
_SCHEMA_VERSIONS = Table(
    "sabiroute_schema_versions",
    _METADATA,
    Column("revision", String(64), primary_key=True),
    Column("description", String(256), nullable=False),
    Column("applied_at", DateTime(timezone=True), nullable=False),
)

# FS-002 Part 1: capability evidence, persisted. Provenance columns are all
# nullable because a claim may be recorded before its hash or test id exists;
# only the claim itself and its source are required. The unique constraint is
# on the hash, so re-importing the same artifact is idempotent while two
# genuinely different attestations both survive -- which is what makes a
# conflict detectable rather than silently collapsed.
_DEPLOYMENT_CAPABILITY = Table(
    "sabiroute_deployment_capability",
    _METADATA,
    Column("id", String(36), primary_key=True),
    Column("deployment_id", String(256), nullable=False),
    Column("capability", String(64), nullable=False),
    Column("status", String(16), nullable=False),
    Column("source", String(16), nullable=False),
    Column("evidence_uri", String(1024), nullable=True),
    Column("evidence_sha256", String(64), nullable=True),
    Column("verified_at", DateTime(timezone=True), nullable=True),
    Column("expires_at", DateTime(timezone=True), nullable=True),
    Column("runtime_version", String(128), nullable=True),
    Column("test_id", String(256), nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
)
Index(
    "ix_sabiroute_deployment_capability_lookup",
    _DEPLOYMENT_CAPABILITY.c.deployment_id,
    _DEPLOYMENT_CAPABILITY.c.capability,
    _DEPLOYMENT_CAPABILITY.c.status,
    _DEPLOYMENT_CAPABILITY.c.expires_at,
)

# FS-002 Part 2: the route-decision record, normalized for querying. The
# existing JSON column on sabiroute_request_usage stays as the transport; it
# is not replaced, so there is no dual-write consistency risk and no behaviour
# change for readers of that column. These rows are additional.
_ROUTE_DECISION = Table(
    "sabiroute_route_decision",
    _METADATA,
    Column("decision_id", String(36), primary_key=True),
    Column("logical_request_id", String(36), nullable=False),
    Column("decision_version", Integer, nullable=False, default=1),
    Column("request_type", String(32), nullable=True),
    Column("policy_id", String(128), nullable=True),
    Column("policy_version", String(64), nullable=True),
    Column("scoring_policy_version", String(64), nullable=True),
    Column("scoring_as_of", DateTime(timezone=True), nullable=True),
    Column("classifier_source", String(64), nullable=True),
    Column("requirements_json_redacted", JSON, nullable=False, default=list),
    Column("candidates_json_redacted", JSON, nullable=False, default=list),
    Column("selected_deployment", String(256), nullable=True),
    Column("selection_reason", String(128), nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
)
Index(
    "ix_sabiroute_route_decision_request",
    _ROUTE_DECISION.c.logical_request_id,
    unique=True,
)
Index(
    "ix_sabiroute_route_decision_policy_time",
    _ROUTE_DECISION.c.policy_id,
    _ROUTE_DECISION.c.created_at,
)

#: One row per decision/attempt action. ``ordinal`` gives a total order without
#: relying on clock resolution; ``(decision_id, ordinal)`` is unique so a
#: replayed write is idempotent rather than duplicated.
_DECISION_EVENT = Table(
    "sabiroute_decision_event",
    _METADATA,
    Column("event_id", String(36), primary_key=True),
    Column(
        "decision_id",
        String(36),
        ForeignKey("sabiroute_route_decision.decision_id"),
        nullable=False,
    ),
    Column("logical_request_id", String(36), nullable=False),
    Column("attempt", Integer, nullable=False),
    Column("deployment_id", String(256), nullable=True),
    Column("action", String(16), nullable=False),
    Column("reason_code", String(128), nullable=True),
    Column("evidence_ref", String(128), nullable=True),
    Column("ordinal", Integer, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
)
Index(
    "ix_sabiroute_decision_event_ordinal",
    _DECISION_EVENT.c.decision_id,
    _DECISION_EVENT.c.ordinal,
    unique=True,
)
Index(
    "ix_sabiroute_decision_event_idempotency",
    _DECISION_EVENT.c.logical_request_id,
    _DECISION_EVENT.c.attempt,
    _DECISION_EVENT.c.action,
    unique=True,
)
Index(
    "ix_sabiroute_decision_event_deployment_time",
    _DECISION_EVENT.c.deployment_id,
    _DECISION_EVENT.c.created_at,
)

# FS-011 (phase 42): the outcome of a logical request, appended beside its
# decision record. Metadata only -- there is no column here through which
# prompt or completion text could arrive. Corrections are new rows whose
# ``supersedes`` names the prior one, so the history is append-only (D-3) and
# a reader resolves the current answer as the newest row per
# ``(logical_request_id, source)``.
_OUTCOMES = Table(
    "sabiroute_outcomes",
    _METADATA,
    Column("outcome_id", String(36), primary_key=True),
    Column("logical_request_id", String(36), nullable=False),
    Column("source", String(64), nullable=False),
    Column("outcome", String(16), nullable=False),
    Column("error_class", String(32), nullable=True),
    Column("latency_ms", Integer, nullable=True),
    Column("attempts", Integer, nullable=True),
    Column("tokens_prompt", Integer, nullable=True),
    Column("tokens_completion", Integer, nullable=True),
    Column("cost_usd", Numeric(18, 8), nullable=True),
    Column("cost_basis", String(16), nullable=True),
    Column("fallback_used", Boolean, nullable=False, default=False),
    Column("user_signal", String(16), nullable=True),
    Column("body_sha256", String(64), nullable=False),
    Column("supersedes", String(36), nullable=True),
    Column("recorded_at", DateTime(timezone=True), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
)
Index(
    "ix_sabiroute_outcomes_request",
    _OUTCOMES.c.logical_request_id,
    _OUTCOMES.c.source,
    _OUTCOMES.c.recorded_at,
)
Index("ix_sabiroute_outcomes_recorded_at", _OUTCOMES.c.recorded_at)

# FS-006 phase 34: durable memory facts and per-project memory settings.
# Additive tables; no existing table is altered and a core-group database
# simply never sees them (memory is opt-in). Imported by
# sabiroute.memory.lifecycle and created via _METADATA/ensure_schema.
_MEMORY_FACTS = Table(
    "sabiroute_memory_facts",
    _METADATA,
    Column("fact_id", String(36), primary_key=True),
    Column("project_id", String(128), nullable=False),
    Column("content", String(500), nullable=False),
    Column("content_hash", String(64), nullable=False),
    Column("status", String(16), nullable=False),
    Column("source_client", String(64), nullable=False),
    Column("proposed_by", String(128), nullable=False),
    Column("accepted_by", String(128), nullable=True),
    Column("accepted_at", DateTime(timezone=True), nullable=True),
    Column("expires_at", DateTime(timezone=True), nullable=True),
    Column("supersedes", String(36), nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
)
Index(
    "ix_sabiroute_memory_facts_project_status",
    _MEMORY_FACTS.c.project_id,
    _MEMORY_FACTS.c.status,
)
Index(
    "ix_sabiroute_memory_facts_project_hash",
    _MEMORY_FACTS.c.project_id,
    _MEMORY_FACTS.c.content_hash,
)
_MEMORY_SETTINGS = Table(
    "sabiroute_memory_settings",
    _METADATA,
    Column("project_id", String(128), primary_key=True),
    Column("enabled", Boolean, nullable=False, default=False),
    Column("retention_days", Integer, nullable=False, default=90),
    Column("max_injected_tokens", Integer, nullable=False, default=800),
)

_ACCOUNTING_LINEAGES = Table(
    "sabiroute_accounting_lineages",
    _METADATA,
    Column("lineage_id", String(36), primary_key=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("superseded_by", String(36), nullable=True),
    Column("status", String(16), nullable=False, default="active"),
    Column("archived_at", DateTime(timezone=True), nullable=True),
)
#: Ordered schema revisions. Each revision must be idempotent and purely
#: additive: existing tables and rows are never rewritten or dropped.
#: Application order is the list order; applied revisions are recorded in
#: ``sabiroute_schema_versions`` so re-running is a no-op.
_SHARED_INFERENCE = Table(
    "sabiroute_shared_inference_policy",
    _METADATA,
    Column("id", String(16), primary_key=True),
    Column("enabled", Boolean, nullable=True),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("updated_by", String(128), nullable=False),
)
_QUOTA_WINDOWS = Table(
    "sabichat_quota_windows",
    _METADATA,
    Column("user_id", String(36), primary_key=True),
    Column("window_start", DateTime(timezone=True), primary_key=True),
    Column("reserved_tokens", Integer, nullable=False, default=0),
    Column("consumed_tokens", Integer, nullable=False, default=0),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)
_QUOTA_RESERVATIONS = Table(
    "sabichat_quota_reservations",
    _METADATA,
    Column("user_id", String(36), primary_key=True),
    Column("request_id", String(36), primary_key=True),
    Column("window_start", DateTime(timezone=True), nullable=False),
    Column("estimated_tokens", Integer, nullable=False),
    Column("status", String(16), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
)
# S0 (WP-01, Phase 58) account persistence: the tenant foundation. Additive
# tables that no request path reads or writes yet (accepted spec
# S0_ACCOUNT_PERSISTENCE_SCOPE_SPEC.md). None of them holds money.
_ORGANISATIONS = Table(
    "sabiroute_organisations",
    _METADATA,
    Column("id", String(36), primary_key=True),
    Column("name", String(128), nullable=False),
    Column("slug", String(64), nullable=False, unique=True),
    Column("status", String(16), nullable=False, server_default="active"),
    Column("created_at", DateTime(timezone=True), nullable=False),
)

_IDEMPOTENCY_OPERATIONS = Table(
    "sabiroute_idempotency_operations",
    _METADATA,
    Column("operation_id", String(36), primary_key=True),
    Column("queue_id", String(36), nullable=True, unique=True),
    Column("queue_fingerprint", String(64), nullable=True),
    Column("queue_protocol_version", String(32), nullable=True),
    Column("queue_admission_class", String(32), nullable=True),
    Column("queue_bound_at", DateTime(timezone=True), nullable=True),
    Column("organisation_id", String(36), nullable=False),
    Column("workspace_id", String(36), nullable=False),
    Column("key_lineage_id", String(36), nullable=False),
    Column("authenticated_key_id", String(24), nullable=False),
    Column("operation_class", String(32), nullable=False),
    Column("blind_index", String(64), nullable=False),
    Column("fingerprint", String(64), nullable=False),
    Column("fingerprint_schema_version", String(16), nullable=False),
    Column("state", String(32), nullable=False),
    Column("execution_phase", String(32), nullable=False),
    Column("reservation_owner", String(36), nullable=True),
    Column("lease_id", String(36), nullable=True),
    Column("lease_expires_at", DateTime(timezone=True), nullable=True),
    Column("fencing_generation", Integer, nullable=False, default=1),
    Column("provider_reference", String(512), nullable=True),
    Column("reconciliation_metadata", JSON, nullable=True),
    Column("response_body", JSON, nullable=True),
    Column("response_deployment", String(256), nullable=True),
    Column("response_fingerprint", String(64), nullable=True),
    Column("replay_available", Boolean, nullable=False, default=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("completed_at", DateTime(timezone=True), nullable=True),
    Column("replay_expires_at", DateTime(timezone=True), nullable=True),
    UniqueConstraint(
        "organisation_id",
        "workspace_id",
        "key_lineage_id",
        "operation_class",
        "blind_index",
        name="uq_sabiroute_idempotency_logical_operation",
    ),
)
Index(
    "ix_sabiroute_idempotency_tenant_state",
    _IDEMPOTENCY_OPERATIONS.c.organisation_id,
    _IDEMPOTENCY_OPERATIONS.c.workspace_id,
    _IDEMPOTENCY_OPERATIONS.c.state,
)
Index(
    "ix_sabiroute_idempotency_cleanup",
    _IDEMPOTENCY_OPERATIONS.c.state,
    _IDEMPOTENCY_OPERATIONS.c.replay_expires_at,
)

_IDEMPOTENCY_ACTIVATION = Table(
    "sabiroute_idempotency_activation",
    _METADATA,
    Column("id", String(16), primary_key=True),
    Column("state", String(16), nullable=False),
    Column("blind_index_key_fingerprint", String(64), nullable=True),
    Column("blind_index_key_id", String(64), nullable=True),
    Column("schema_revision", String(64), nullable=True),
    Column("protocol_version", String(32), nullable=True),
    Column("hedge_policy_digest", String(64), nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)
_WORKSPACES = Table(
    "sabiroute_workspaces",
    _METADATA,
    Column("id", String(36), primary_key=True),
    Column(
        "organisation_id",
        String(36),
        ForeignKey("sabiroute_organisations.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    ),
    Column("name", String(128), nullable=False),
    Column("slug", String(64), nullable=False),
    Column("is_default", Boolean, nullable=False, default=False, server_default=false()),
    Column("mode", String(16), nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("archived_at", DateTime(timezone=True), nullable=True),
    UniqueConstraint("organisation_id", "slug", name="uq_sabiroute_workspaces_org_slug"),
)
# At most one default workspace per organisation, enforced by a partial unique
# index on both SQLite and PostgreSQL so a race yields a conflict error rather
# than two defaults.
Index(
    "uq_sabiroute_workspaces_one_default",
    _WORKSPACES.c.organisation_id,
    unique=True,
    sqlite_where=_WORKSPACES.c.is_default.is_(True),
    postgresql_where=_WORKSPACES.c.is_default.is_(True),
)
_MEMBERS = Table(
    "sabiroute_members",
    _METADATA,
    Column("id", String(36), primary_key=True),
    Column(
        "organisation_id",
        String(36),
        ForeignKey("sabiroute_organisations.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    ),
    Column("email", String(254), nullable=False),
    Column("password_hash", String(255), nullable=True),
    Column("status", String(16), nullable=False, server_default="invited"),
    Column("created_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint("organisation_id", "email", name="uq_sabiroute_members_org_email"),
)
_MEMBER_ROLES = Table(
    "sabiroute_member_roles",
    _METADATA,
    Column("id", String(36), primary_key=True),
    Column(
        "organisation_id",
        String(36),
        ForeignKey("sabiroute_organisations.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    ),
    Column(
        "member_id",
        String(36),
        ForeignKey("sabiroute_members.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    ),
    Column("scope_type", String(16), nullable=False),
    Column("scope_id", String(36), nullable=False),
    Column("role", String(32), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint(
        "member_id",
        "scope_type",
        "scope_id",
        "role",
        name="uq_sabiroute_member_roles_grant",
    ),
)
_INVITATIONS = Table(
    "sabiroute_invitations",
    _METADATA,
    Column("id", String(36), primary_key=True),
    Column(
        "organisation_id",
        String(36),
        ForeignKey("sabiroute_organisations.id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("email", String(254), nullable=False),
    Column("org_role", String(16), nullable=True),
    Column("workspace_ids", JSON, nullable=True),
    Column("token_hash", String(64), nullable=True, unique=True),
    Column("expires_at", DateTime(timezone=True), nullable=True),
    Column("accepted_at", DateTime(timezone=True), nullable=True),
    Column("created_by_member_id", String(36), nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
)
Index(
    "ix_sabiroute_invitations_org_email",
    _INVITATIONS.c.organisation_id,
    _INVITATIONS.c.email,
)
SCHEMA_MIGRATIONS: tuple[tuple[str, str], ...] = (
    ("0001-usage-source", "Add nullable sabiroute_request_usage.usage_source."),
    ("0002-sabichat-backend", "Add sabichat_users/sessions/conversations/messages."),
    ("0003-shared-inference-switch", "Add sabiroute_shared_inference_policy."),
    ("0004-user-quota-ledger", "Add sabichat_quota_windows/reservations."),
    ("0006-accounting-lineages", "Add sabiroute_accounting_lineages and lineage_id columns."),
    (
        "0007-fs002-evidence-and-decisions",
        "Add sabiroute_deployment_capability, sabiroute_route_decision, "
        "sabiroute_decision_event.",
    ),
    (
        "0008-fs003-cost-provenance",
        "Add sabiroute_request_usage cost_source, currency, price_version and "
        "provider_reported_cost_usd; backfill cost_source only.",
    ),
    (
        "0009-fs006-memory-injected",
        "Add nullable sabiroute_request_usage.memory_injected (JSON). "
        "Additive; no existing column altered.",
    ),
    (
        "0010-s0-account-tenancy",
        "S0 (WP-01, Phase 58): add sabiroute_organisations, sabiroute_workspaces, "
        "sabiroute_members, sabiroute_member_roles, sabiroute_invitations. Additive.",
    ),
    (
        "0011-s0-api-key-ownership",
        "S0 (WP-01, Phase 58): add nullable organisation_id, workspace_id, "
        "owner_member_id to sabiroute_api_keys. Additive; no backfill.",
    ),
    (
        "0012-wp02-sessions-and-tenant-audit",
        "S1 (WP-02, Phase 58): add sabiroute_sessions, sabiroute_login_attempts, "
        "sabiroute_tenant_audit. Additive.",
    ),
    (
        "0013-wp03-api-key-tenant-extensions",
        "S2 (WP-03, Phase 80): add nullable allowed_providers, expires_at, "
        "last_used_at to sabiroute_api_keys. Additive; no backfill.",
    ),
    (
        "0014-wp04-workspace-budgets",
        "S3 (WP-04, Phase 82): add sabiroute_workspace_budgets, "
        "sabiroute_workspace_settings, sabiroute_workspace_budget_reservations. "
        "Additive; no backfill.",
    ),
    (
        "0015-wp05-wallet-ledger",
        "S4a (WP-05, Phase 84): add sabiroute_wallet_ledger (append-only) and "
        "sabiroute_wallet_reservations. Additive; no backfill.",
    ),
    (
        "0016-wp05-checkout-payments",
        "S4a (WP-05, Phase 84): add sabiroute_checkout_intents and "
        "sabiroute_payment_events. Additive; no backfill.",
    ),
    (
        "0017-wp05b-dual-gateway-fx",
        "G-WP-05B: add nullable locked-quote/provider columns to checkout "
        "intents, wallet ledger and payment events. Additive; no backfill.",
    ),
    (
        "0018-wp-idem-batch-a",
        "WP-IDEM-06: add durable chat idempotency operations and activation "
        "record. Additive; no chat legacy backfill.",
    ),
    (
        "0019-wp-idem-07a-s4rb",
        "WP-IDEM-07A-S4R-B: add exact SQLite queue-ID binding and replay "
        "authority fields to durable idempotency operations.",
    ),
)

# S1 (WP-02, Phase 58) sessions, login throttle and tenant audit. Additive
# tables behind ``cloud_account.enabled`` (default false); no request path
# reads them while the flag is off. None of them holds money or a raw token.
_TENANT_SESSIONS = Table(
    "sabiroute_sessions",
    _METADATA,
    Column("id", String(36), primary_key=True),
    Column(
        "member_id",
        String(36),
        ForeignKey("sabiroute_members.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column(
        "organisation_id",
        String(36),
        ForeignKey("sabiroute_organisations.id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("token_hash", String(64), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("last_seen_at", DateTime(timezone=True), nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=False),
    Column("idle_expires_at", DateTime(timezone=True), nullable=False),
    Column("revoked_at", DateTime(timezone=True), nullable=True),
    Column("ip_hash", String(64), nullable=True),
    Column("user_agent_hash", String(64), nullable=True),
    UniqueConstraint("token_hash", name="uq_sabiroute_sessions_token_hash"),
)
Index(
    "ix_sabiroute_sessions_org_member",
    _TENANT_SESSIONS.c.organisation_id,
    _TENANT_SESSIONS.c.member_id,
)
_TENANT_LOGIN_ATTEMPTS = Table(
    "sabiroute_login_attempts",
    _METADATA,
    Column("key_hash", String(64), primary_key=True),
    Column("failure_count", Integer, nullable=False, default=0),
    Column("window_start", DateTime(timezone=True), nullable=False),
    Column("last_failure_at", DateTime(timezone=True), nullable=False),
    Column("locked_until", DateTime(timezone=True), nullable=True),
)
_TENANT_AUDIT = Table(
    "sabiroute_tenant_audit",
    _METADATA,
    Column("id", String(36), primary_key=True),
    Column(
        "organisation_id",
        String(36),
        ForeignKey("sabiroute_organisations.id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("workspace_id", String(36), nullable=True),
    Column("actor_member_id", String(36), nullable=True),
    Column("action", String(64), nullable=False),
    Column("target_type", String(32), nullable=True),
    Column("target_id", String(64), nullable=True),
    Column("request_id", String(36), nullable=True),
    Column("ip_hash", String(64), nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
)
Index(
    "ix_sabiroute_tenant_audit_org_created",
    _TENANT_AUDIT.c.organisation_id,
    _TENANT_AUDIT.c.created_at,
)
Index("ix_sabiroute_tenant_audit_actor", _TENANT_AUDIT.c.actor_member_id)
Index("ix_sabiroute_tenant_audit_workspace", _TENANT_AUDIT.c.workspace_id)

#: Reverse SQL for revision 0012 (documented rollback; order matters for FKs).
#: The ``0012`` row in ``sabiroute_schema_versions`` is left in place.
REVERSE_SQL_0012: tuple[str, ...] = (
    "DROP TABLE sabiroute_tenant_audit",
    "DROP TABLE sabiroute_login_attempts",
    "DROP TABLE sabiroute_sessions",
)

#: Reverse SQL for revision 0013 (documented rollback; P-S2-17). The
#: ``0013`` row in ``sabiroute_schema_versions`` is left in place.
REVERSE_SQL_0013: tuple[str, ...] = (
    "ALTER TABLE sabiroute_api_keys DROP COLUMN last_used_at",
    "ALTER TABLE sabiroute_api_keys DROP COLUMN expires_at",
    "ALTER TABLE sabiroute_api_keys DROP COLUMN allowed_providers",
)

# S3 (WP-04, Phase 82) workspace budgets. Additive tables behind
# ``cloud_account.enabled`` (default false); no request path reads them while
# the flag is off, and no existing table or column is altered.
_WORKSPACE_BUDGETS = Table(
    "sabiroute_workspace_budgets",
    _METADATA,
    Column("id", String(36), primary_key=True),
    Column(
        "workspace_id",
        String(36),
        ForeignKey("sabiroute_workspaces.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("interval", String(16), nullable=False),
    Column("limit_micro_usd", BigInteger, nullable=False),
    Column("created_by_member_id", String(36), nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint("workspace_id", "interval", name="uq_sabiroute_workspace_budgets_interval"),
)
Index("ix_sabiroute_workspace_budgets_workspace", _WORKSPACE_BUDGETS.c.workspace_id)
_WORKSPACE_SETTINGS = Table(
    "sabiroute_workspace_settings",
    _METADATA,
    Column(
        "workspace_id",
        String(36),
        ForeignKey("sabiroute_workspaces.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column("include_byok_spend", Boolean, nullable=True, default=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("updated_by_member_id", String(36), nullable=True),
)
_WORKSPACE_BUDGET_RESERVATIONS = Table(
    "sabiroute_workspace_budget_reservations",
    _METADATA,
    Column("request_id", String(36), primary_key=True),
    Column(
        "workspace_id",
        String(36),
        ForeignKey("sabiroute_workspaces.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column("interval", String(16), primary_key=True),
    Column("period_start", DateTime(timezone=True), primary_key=True),
    Column("reserved_micro_usd", BigInteger, nullable=False),
    Column("accounted_micro_usd", BigInteger, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
)
Index(
    "ix_sabiroute_workspace_budget_reservations_period",
    _WORKSPACE_BUDGET_RESERVATIONS.c.workspace_id,
    _WORKSPACE_BUDGET_RESERVATIONS.c.interval,
    _WORKSPACE_BUDGET_RESERVATIONS.c.period_start,
)

#: Reverse SQL for revision 0014 (documented rollback; P-S3-22). FK order:
#: reservations first. The ``0014`` row in ``sabiroute_schema_versions`` is
#: left in place.
REVERSE_SQL_0014: tuple[str, ...] = (
    "DROP TABLE sabiroute_workspace_budget_reservations",
    "DROP TABLE sabiroute_workspace_settings",
    "DROP TABLE sabiroute_workspace_budgets",
)

# S4a (WP-05, Phase 84) wallet ledger, holds, checkout intents and payment
# events. Additive tables behind ``cloud_account.enabled`` + ``billing.enabled``
# (default false); no request path reads them while either flag is off.
_WALLET_LEDGER = Table(
    "sabiroute_wallet_ledger",
    _METADATA,
    Column("entry_id", String(36), primary_key=True),
    Column(
        "organisation_id",
        String(36),
        ForeignKey("sabiroute_organisations.id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("kind", String(16), nullable=False),
    Column("amount_micro_usd", BigInteger, nullable=False),
    Column("currency", String(8), nullable=False, default="USD"),
    Column("reference", String(128), nullable=True),
    Column("idempotency_key", String(128), nullable=False),
    Column("supersedes", String(36), nullable=True),
    Column("note", Text, nullable=True),
    Column("created_by_member_id", String(36), nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
    # G-WP-05B (0017): quote/provider provenance on grant/refund/chargeback
    # rows; spend rows keep these NULL (inference cost is USD micro-USD).
    Column("provider", String(16), nullable=True),
    Column("presentment_currency", String(3), nullable=True),
    Column("presentment_minor_units", SmallInteger, nullable=True),
    Column("presentment_amount_minor", BigInteger, nullable=True),
    Column("fx_rate", String(64), nullable=True),
    Column("fx_source", String(64), nullable=True),
    Column("fx_as_of", DateTime(timezone=True), nullable=True),
    Column("fx_locked_at", DateTime(timezone=True), nullable=True),
    UniqueConstraint("idempotency_key", name="uq_sabiroute_wallet_ledger_idempotency"),
)
Index(
    "ix_sabiroute_wallet_ledger_org_created",
    _WALLET_LEDGER.c.organisation_id,
    _WALLET_LEDGER.c.created_at,
)
Index("ix_sabiroute_wallet_ledger_supersedes", _WALLET_LEDGER.c.supersedes)
Index(
    "uq_sabiroute_wallet_ledger_reference",
    _WALLET_LEDGER.c.reference,
    unique=True,
    sqlite_where=and_(
        _WALLET_LEDGER.c.reference.is_not(None), _WALLET_LEDGER.c.kind == "grant"
    ),
    postgresql_where=and_(
        _WALLET_LEDGER.c.reference.is_not(None), _WALLET_LEDGER.c.kind == "grant"
    ),
)
_WALLET_RESERVATIONS = Table(
    "sabiroute_wallet_reservations",
    _METADATA,
    Column("request_id", String(36), primary_key=True),
    Column(
        "organisation_id",
        String(36),
        ForeignKey("sabiroute_organisations.id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("reserved_micro_usd", BigInteger, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
)
Index("ix_sabiroute_wallet_reservations_org", _WALLET_RESERVATIONS.c.organisation_id)
_CHECKOUT_INTENTS = Table(
    "sabiroute_checkout_intents",
    _METADATA,
    Column("reference", String(64), primary_key=True),
    Column(
        "organisation_id",
        String(36),
        ForeignKey("sabiroute_organisations.id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("amount_micro_usd", BigInteger, nullable=False),
    Column("amount_cents", Integer, nullable=False),
    Column("currency", String(3), nullable=False, default="USD"),
    Column("currency_display", String(8), nullable=True),
    Column("status", String(16), nullable=False),
    Column("idempotency_key", String(128), nullable=False),
    Column("checkout_url", String(512), nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("paid_at", DateTime(timezone=True), nullable=True),
    Column("ledger_entry_id", String(36), nullable=True),
    Column("expires_at", DateTime(timezone=True), nullable=True),
    # G-WP-05B (0017): immutable locked quote and selected rail.
    Column("provider", String(16), nullable=True),
    Column("pack_id", String(64), nullable=True),
    Column("provider_checkout_id", String(128), nullable=True),
    Column("presentment_currency", String(3), nullable=True),
    Column("presentment_minor_units", SmallInteger, nullable=True),
    Column("presentment_amount_minor", BigInteger, nullable=True),
    Column("fx_rate", String(64), nullable=True),
    Column("fx_source", String(64), nullable=True),
    Column("fx_as_of", DateTime(timezone=True), nullable=True),
    Column("fx_locked_at", DateTime(timezone=True), nullable=True),
    UniqueConstraint("organisation_id", "idempotency_key", name="uq_checkout_intents_org_idem"),
)
Index(
    "ix_sabiroute_checkout_intents_org_created",
    _CHECKOUT_INTENTS.c.organisation_id,
    _CHECKOUT_INTENTS.c.created_at,
)
Index(
    "uq_sabiroute_checkout_intents_one_pending",
    _CHECKOUT_INTENTS.c.organisation_id,
    unique=True,
    sqlite_where=_CHECKOUT_INTENTS.c.status == "pending",
    postgresql_where=_CHECKOUT_INTENTS.c.status == "pending",
)
_PAYMENT_EVENTS = Table(
    "sabiroute_payment_events",
    _METADATA,
    Column("provider_event_id", String(128), primary_key=True),
    Column(
        "reference",
        String(64),
        ForeignKey("sabiroute_checkout_intents.reference", ondelete="SET NULL"),
        nullable=True,
    ),
    Column("event_type", String(64), nullable=False),
    Column("payload_hash", String(64), nullable=False),
    Column("verified", Boolean, nullable=False),
    Column("received_at", DateTime(timezone=True), nullable=False),
    # G-WP-05B (0017): provider-aware handling; legacy NULL reads as Paystack.
    Column("provider", String(16), nullable=True),
)
Index("ix_sabiroute_payment_events_reference", _PAYMENT_EVENTS.c.reference)

#: Columns added by 0017 (G-WP-05B); shared by DDL, migration and reverse SQL.
_WP05B_INTENT_COLUMNS: tuple[tuple[str, str], ...] = (
    ("provider", "VARCHAR(16)"),
    ("pack_id", "VARCHAR(64)"),
    ("provider_checkout_id", "VARCHAR(128)"),
    ("presentment_currency", "VARCHAR(3)"),
    ("presentment_minor_units", "SMALLINT"),
    ("presentment_amount_minor", "BIGINT"),
    ("fx_rate", "VARCHAR(64)"),
    ("fx_source", "VARCHAR(64)"),
    ("fx_as_of", "TIMESTAMP WITH TIME ZONE"),
    ("fx_locked_at", "TIMESTAMP WITH TIME ZONE"),
)
_WP05B_LEDGER_COLUMNS: tuple[tuple[str, str], ...] = (
    ("provider", "VARCHAR(16)"),
    ("presentment_currency", "VARCHAR(3)"),
    ("presentment_minor_units", "SMALLINT"),
    ("presentment_amount_minor", "BIGINT"),
    ("fx_rate", "VARCHAR(64)"),
    ("fx_source", "VARCHAR(64)"),
    ("fx_as_of", "TIMESTAMP WITH TIME ZONE"),
    ("fx_locked_at", "TIMESTAMP WITH TIME ZONE"),
)
_WP05B_EVENT_COLUMNS: tuple[tuple[str, str], ...] = (("provider", "VARCHAR(16)"),)

#: Reverse SQL for revision 0017 (G-WP-05B). Drops only columns 0017 added,
#: last-added first; the revision row stays in sabiroute_schema_versions.
REVERSE_SQL_0017: tuple[str, ...] = (
    *(
        f"ALTER TABLE sabiroute_checkout_intents DROP COLUMN {name}"
        for name, _ in reversed(_WP05B_INTENT_COLUMNS)
    ),
    *(
        f"ALTER TABLE sabiroute_wallet_ledger DROP COLUMN {name}"
        for name, _ in reversed(_WP05B_LEDGER_COLUMNS)
    ),
    "ALTER TABLE sabiroute_payment_events DROP COLUMN provider",
)

#: Reverse SQL for revision 0016 (documented rollback; P-S4A-25). FK order.
REVERSE_SQL_0016: tuple[str, ...] = (
    "DROP TABLE sabiroute_payment_events",
    "DROP TABLE sabiroute_checkout_intents",
)
#: Reverse SQL for revision 0015 (documented rollback; P-S4A-25). FK order.
REVERSE_SQL_0015: tuple[str, ...] = (
    "DROP TABLE sabiroute_wallet_reservations",
    "DROP TABLE sabiroute_wallet_ledger",
)


def _connect(database_url: str, engine: Engine | None) -> Engine:
    """Build a SQLAlchemy engine with the project's URL conventions."""
    if engine is not None:
        return engine
    url = database_url
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url.removeprefix("postgresql://")
    elif url.startswith("postgres://"):
        url = "postgresql+psycopg://" + url.removeprefix("postgres://")
    return create_engine(url, pool_pre_ping=True)


def _migrate_lineage_columns(connection: Any, engine: Engine) -> None:
    """Add nullable lineage_id columns to _API_KEYS and _BUDGET_RESERVATIONS.

    Additive only: existing rows keep NULL lineage_id until an explicit
    admin reconciliation assigns them. Never fabricates IDs.
    """
    from sqlalchemy import inspect

    for table in (_API_KEYS, _BUDGET_RESERVATIONS):
        existing = {column["name"] for column in inspect(connection).get_columns(table.name)}
        if "lineage_id" not in existing:
            dialect = connection.dialect.name or engine.dialect.name
            if dialect == "postgresql":
                connection.exec_driver_sql(
                    f"ALTER TABLE {table.name} ADD COLUMN IF NOT EXISTS "
                    "lineage_id VARCHAR(36)"
                )
            else:
                connection.exec_driver_sql(
                    f"ALTER TABLE {table.name} ADD COLUMN lineage_id VARCHAR(36)"
                )


def _migrate_api_key_columns(connection: Any, engine: Engine) -> None:
    """Add FS-003's nullable allowlist column to an existing key table.

    Additive and never backfilled: an existing key keeps full access because
    NULL reads as unrestricted. JSON rather than text[] so the SQLite backend
    behaves identically to production.
    """
    from sqlalchemy import inspect

    key_columns = {
        column["name"] for column in inspect(connection).get_columns(_API_KEYS.name)
    }
    if "allowed_models" not in key_columns:
        connection.exec_driver_sql(
            f"ALTER TABLE {_API_KEYS.name} ADD COLUMN allowed_models JSON"
        )


def _migrate_api_key_ownership_columns(connection: Any, engine: Engine) -> None:
    """S0 (WP-01, 0011): add nullable key-ownership columns to an existing key table.

    Additive and never backfilled: NULL is the legacy operator-key meaning, so
    existing rows stay valid without a foreign key. PostgreSQL uses
    ``IF NOT EXISTS``; SQLite uses the inspector path (mirrors
    ``_migrate_api_key_columns``).
    """
    from sqlalchemy import inspect

    key_columns = {
        column["name"] for column in inspect(connection).get_columns(_API_KEYS.name)
    }
    dialect = connection.dialect.name or engine.dialect.name
    for column_name in ("organisation_id", "workspace_id", "owner_member_id"):
        if column_name not in key_columns:
            if dialect == "postgresql":
                connection.exec_driver_sql(
                    f"ALTER TABLE {_API_KEYS.name} ADD COLUMN IF NOT EXISTS "
                    f"{column_name} VARCHAR(36)"
                )
            else:
                connection.exec_driver_sql(
                    f"ALTER TABLE {_API_KEYS.name} ADD COLUMN {column_name} VARCHAR(36)"
                )
        connection.exec_driver_sql(
            f"CREATE INDEX IF NOT EXISTS ix_{_API_KEYS.name}_{column_name} "
            f"ON {_API_KEYS.name} ({column_name})"
        )


def _migrate_wp05b_columns(connection: Any, engine: Engine) -> None:
    """G-WP-05B (0017): add nullable locked-quote/provider columns.

    Additive and never backfilled (legacy NULL reads as Paystack/USD). Safe
    to run twice and after a reverse: columns are re-added when missing.
    """
    from sqlalchemy import inspect

    dialect = connection.dialect.name or engine.dialect.name
    timestamp_type = "TIMESTAMP WITH TIME ZONE" if dialect == "postgresql" else "DATETIME"
    inspector = inspect(connection)
    for table, columns in (
        (_CHECKOUT_INTENTS.name, _WP05B_INTENT_COLUMNS),
        (_WALLET_LEDGER.name, _WP05B_LEDGER_COLUMNS),
        (_PAYMENT_EVENTS.name, _WP05B_EVENT_COLUMNS),
    ):
        existing = {column["name"] for column in inspector.get_columns(table)}
        for name, sql_type in columns:
            if name in existing:
                continue
            kind = timestamp_type if sql_type.startswith("TIMESTAMP") else sql_type
            if dialect == "postgresql":
                connection.exec_driver_sql(
                    f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {name} {kind}"
                )
            else:
                connection.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {name} {kind}")


def _migrate_idempotency_queue_columns(connection: Any, engine: Engine) -> None:
    """WP-IDEM-07A-S4R-B: add exact queue-ID replay authority columns."""
    from sqlalchemy import inspect

    dialect = connection.dialect.name or engine.dialect.name
    inspector = inspect(connection)
    table = _IDEMPOTENCY_OPERATIONS.name
    if table not in set(inspector.get_table_names()):
        return
    timestamp_type = "TIMESTAMP WITH TIME ZONE" if dialect == "postgresql" else "DATETIME"
    columns = (
        ("queue_id", "VARCHAR(36)", True),
        ("queue_fingerprint", "VARCHAR(64)", True),
        ("queue_protocol_version", "VARCHAR(32)", True),
        ("queue_admission_class", "VARCHAR(32)", True),
        ("queue_bound_at", timestamp_type, True),
    )
    existing = {column["name"] for column in inspector.get_columns(table)}
    for name, sql_type, _nullable in columns:
        if name in existing:
            continue
        if dialect == "postgresql":
            connection.exec_driver_sql(
                f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {name} {sql_type}"
            )
        else:
            connection.exec_driver_sql(
                f"ALTER TABLE {table} ADD COLUMN {name} {sql_type}"
            )
    connection.exec_driver_sql(
        f"CREATE UNIQUE INDEX IF NOT EXISTS "
        f"uq_{table}_queue_id ON {table} (queue_id)"
        f" WHERE queue_id IS NOT NULL"
    )


def _migrate_api_key_tenant_extension_columns(connection: Any, engine: Engine) -> None:
    """S2 (WP-03, 0013): add nullable allowed_providers/expires_at/last_used_at.

    Additive and never backfilled. NULL keeps the legacy meaning for every
    pre-0013 row. PostgreSQL uses ``IF NOT EXISTS``; SQLite uses the
    inspector path (mirrors ``_migrate_api_key_ownership_columns``).
    """
    from sqlalchemy import inspect

    key_columns = {
        column["name"] for column in inspect(connection).get_columns(_API_KEYS.name)
    }
    dialect = connection.dialect.name or engine.dialect.name
    columns = (
        ("allowed_providers", "JSON"),
        ("expires_at", "TIMESTAMP WITH TIME ZONE" if dialect == "postgresql" else "DATETIME"),
        ("last_used_at", "TIMESTAMP WITH TIME ZONE" if dialect == "postgresql" else "DATETIME"),
    )
    for column_name, column_type in columns:
        if column_name not in key_columns:
            if dialect == "postgresql":
                connection.exec_driver_sql(
                    f"ALTER TABLE {_API_KEYS.name} ADD COLUMN IF NOT EXISTS "
                    f"{column_name} {column_type}"
                )
            else:
                connection.exec_driver_sql(
                    f"ALTER TABLE {_API_KEYS.name} ADD COLUMN {column_name} {column_type}"
                )

def _migrate_usage_columns(connection: Any, engine: Engine) -> None:
    """Add nullable accounting and routing telemetry fields to usage tables."""
    from sqlalchemy import inspect

    existing = {
        column["name"] for column in inspect(connection).get_columns(_REQUEST_USAGE.name)
    }
    additions = {
        "estimated_input_tokens": "INTEGER",
        "reserved_tokens": "INTEGER",
        "estimated_cost_usd": "NUMERIC(20, 10)",
        "actual_cost_usd": "NUMERIC(20, 10)",
        "routing_decisions": "JSON",
        "feature_schema_version": "VARCHAR(16)",
        "pre_routing_features": "JSON NOT NULL DEFAULT '[]'",
        "usage_source": "VARCHAR(16)",
        # FS-003. Only cost_source carries a default; currency has none, so
        # existing rows read NULL (unknown unit) rather than an implied USD.
        "cost_source": "VARCHAR(32) NOT NULL DEFAULT 'unknown'",
        "currency": "VARCHAR(3)",
        "price_version": "VARCHAR(64)",
        "provider_reported_cost_usd": "NUMERIC(18, 8)",
        # FS-006 phase 35: additive, nullable; existing rows read NULL.
        "memory_injected": "JSON",
        # TE-1 (phase 65): additive, nullable; existing rows read NULL and
        # are never backfilled. NULL stays unknown, never zero.
        "cached_tokens": "INTEGER",
        "cache_write_tokens": "INTEGER",
        "cache_source": "VARCHAR(16)",
    }
    # FS-003 backfill runs exactly once: at the moment cost_source is created.
    # Re-running it on every startup would relabel rows written after this
    # release, which is why it is keyed to the column's first appearance rather
    # than to the migration revision alone.
    dialect = connection.dialect.name or engine.dialect.name
    for name, sql_type in additions.items():
        if name not in existing:
            if dialect == "postgresql":
                connection.exec_driver_sql(
                    f"ALTER TABLE {_REQUEST_USAGE.name} ADD COLUMN IF NOT EXISTS "
                    f"{name} {sql_type}"
                )
                continue
            connection.exec_driver_sql(
                f"ALTER TABLE {_REQUEST_USAGE.name} ADD COLUMN {name} {sql_type}"
            )


def _backfill_cost_source(connection: Any) -> None:
    """Label pre-existing usage rows once, on the run that adds the column.

    Only the new column is written; no existing cost column is touched. A row
    with a real actual cost is labelled ``actual_config_price``; everything else
    keeps the column default ``unknown``. Null stays null -- the backfill never
    manufactures a zero.
    """
    connection.exec_driver_sql(
        f"UPDATE {_REQUEST_USAGE.name} "
        "SET cost_source = 'actual_config_price' "
        "WHERE actual_cost_usd IS NOT NULL AND cost_source = 'unknown'"
    )


def migrate_usage_columns(engine: Engine) -> None:
    """Public wrapper: run usage-column migration in its own transaction.

    On PostgreSQL the advisory lock is acquired so this path cannot bypass
    the migration-lock boundary.
    """
    with engine.begin() as connection:
        _acquire_migration_lock(connection, engine)
        _migrate_usage_columns(connection, engine)
        _migrate_lineage_columns(connection, engine)
        _migrate_api_key_columns(connection, engine)


def _apply_schema_migrations(connection: Any) -> None:
    """Record ordered schema revisions idempotently (connection-scoped)."""
    applied = {
        row[0] for row in connection.execute(select(_SCHEMA_VERSIONS.c.revision))
    }
    for revision, description in SCHEMA_MIGRATIONS:
        if revision in applied:
            continue
        connection.execute(
            insert(_SCHEMA_VERSIONS).values(
                revision=revision,
                description=description,
                applied_at=datetime.now(UTC),
            )
        )


def apply_schema_migrations(engine: Engine) -> None:
    """Public wrapper: record revisions in its own transaction.

    On PostgreSQL the advisory lock is acquired so this path cannot bypass
    the migration-lock boundary.
    """
    with engine.begin() as connection:
        _acquire_migration_lock(connection, engine)
        _apply_schema_migrations(connection)


def applied_schema_revisions(engine: Engine) -> list[str]:
    """Revisions recorded in application order (by applied timestamp)."""
    with engine.begin() as connection:
        rows = connection.execute(
            select(_SCHEMA_VERSIONS.c.revision).order_by(
                _SCHEMA_VERSIONS.c.applied_at, _SCHEMA_VERSIONS.c.revision
            )
        )
        return [row[0] for row in rows]


# Schema-group selection (B1 Stage B). ``core`` creates only the nine
# Core-owned tables; ``full`` creates all 13 (Core + SabiChat product).
# Absent/blank resolves to ``full`` for backward compatibility and logs a
# warning. Anything else fails loudly before any DDL.
SCHEMA_GROUPS_ENV_VAR = "SABIROUTE_SCHEMA_GROUPS"
SCHEMA_GROUP_CORE = "core"
SCHEMA_GROUP_FULL = "full"

logger = logging.getLogger(__name__)


def resolve_schema_groups(raw: str | None = None) -> str:
    """Resolve the requested schema group. Never returns an invalid value."""
    value = raw if raw is not None else os.environ.get(SCHEMA_GROUPS_ENV_VAR)
    if value is None or not value.strip():
        logger.warning(
            "%s unset; defaulting to 'full' for backward compatibility.",
            SCHEMA_GROUPS_ENV_VAR,
        )
        return SCHEMA_GROUP_FULL
    normalized = value.strip().lower()
    if normalized not in (SCHEMA_GROUP_CORE, SCHEMA_GROUP_FULL):
        raise ValueError(
            f"{SCHEMA_GROUPS_ENV_VAR} must be 'core' or 'full', got {value!r}."
        )
    return normalized


def _schema_tables() -> list[Any]:
    return [
        _API_KEYS,
        _API_KEY_RATE_LIMITS,
        _REQUEST_USAGE,
        _API_KEY_BUDGETS,
        _BUDGET_RESERVATIONS,
        _SCHEMA_VERSIONS,
        _SABICHAT_USERS,
        _SABICHAT_SESSIONS,
        _SABICHAT_CONVERSATIONS,
        _SABICHAT_MESSAGES,
        _SHARED_INFERENCE,
        _QUOTA_WINDOWS,
        _QUOTA_RESERVATIONS,
        _ACCOUNTING_LINEAGES,
        _IDEMPOTENCY_OPERATIONS,
        _IDEMPOTENCY_ACTIVATION,
        _DEPLOYMENT_CAPABILITY,
        _ROUTE_DECISION,
        _DECISION_EVENT,
        _MEMORY_FACTS,
        _MEMORY_SETTINGS,
    _OUTCOMES,
    _ORGANISATIONS,
    _WORKSPACES,
    _MEMBERS,
    _MEMBER_ROLES,
    _INVITATIONS,
     _TENANT_SESSIONS,
 _TENANT_LOGIN_ATTEMPTS,
 _TENANT_AUDIT,
 # S3 (WP-04, Phase 82): workspace budgets, settings and reservations.
 _WORKSPACE_BUDGETS,
 _WORKSPACE_SETTINGS,
 _WORKSPACE_BUDGET_RESERVATIONS,
 _WALLET_LEDGER,
 _WALLET_RESERVATIONS,
 _CHECKOUT_INTENTS,
 _PAYMENT_EVENTS,
 ]


def _group_tables(resolved: str) -> list[Any]:
    """Tables for one schema group. CORE_TABLES is defined below; looked up
    at call time so module import order is unaffected."""
    if resolved == SCHEMA_GROUP_CORE:
        return list(CORE_TABLES)
    if resolved == SCHEMA_GROUP_FULL:
        return _schema_tables()
    raise ValueError(f"Unknown schema group {resolved!r}.")


def _ensure_wallet_ledger_append_only(connection: Any) -> None:
    """S4a (P-S4A-18): DB trigger refusing UPDATE/DELETE on the wallet ledger."""
    from sqlalchemy import text as _text

    dialect = getattr(getattr(connection, "dialect", None), "name", "")
    if dialect == "postgresql":
        connection.execute(
            _text(
                "CREATE OR REPLACE FUNCTION sabiroute_wallet_ledger_append_only() "
                "RETURNS trigger AS $$ BEGIN RAISE EXCEPTION 'sabiroute_wallet_ledger is "
                "append-only'; END; $$ LANGUAGE plpgsql"
            )
        )
        connection.execute(
            _text(
                "DROP TRIGGER IF EXISTS trg_sabiroute_wallet_ledger_append_only "
                "ON sabiroute_wallet_ledger"
            )
        )
        connection.execute(
            _text(
                "CREATE TRIGGER trg_sabiroute_wallet_ledger_append_only BEFORE UPDATE OR "
                "DELETE ON sabiroute_wallet_ledger FOR EACH ROW EXECUTE FUNCTION "
                "sabiroute_wallet_ledger_append_only()"
            )
        )
    else:
        connection.execute(
            _text(
                "CREATE TRIGGER IF NOT EXISTS trg_sabiroute_wallet_ledger_no_update "
                "BEFORE UPDATE ON sabiroute_wallet_ledger BEGIN SELECT RAISE(ABORT, "
                "'sabiroute_wallet_ledger is append-only'); END"
            )
        )
        connection.execute(
            _text(
                "CREATE TRIGGER IF NOT EXISTS trg_sabiroute_wallet_ledger_no_delete "
                "BEFORE DELETE ON sabiroute_wallet_ledger BEGIN SELECT RAISE(ABORT, "
                "'sabiroute_wallet_ledger is append-only'); END"
            )
        )


def _ensure_idempotency_activation(connection: Any) -> None:
    """Create the Batch A activation row in PENDING state, never activated."""
    now = datetime.now(UTC)
    existing = connection.execute(
        select(_IDEMPOTENCY_ACTIVATION.c.id).where(
            _IDEMPOTENCY_ACTIVATION.c.id == "batch-a"
        )
    ).first()
    if existing is None:
        connection.execute(
            insert(_IDEMPOTENCY_ACTIVATION).values(
                id="batch-a",
                state="PENDING",
                blind_index_key_fingerprint=None,
                blind_index_key_id=None,
                schema_revision="0019-wp-idem-07a-s4rb",
                protocol_version="wp-idem-06-v1",
                hedge_policy_digest="durable-idempotency-plain-execution-v1",
                created_at=now,
                updated_at=now,
            )
        )


def ensure_schema_in_connection(
    connection: Any, engine: Engine, *, groups: str | None = None
) -> None:
    """Bring one database to the current schema within an existing transaction.

    On PostgreSQL the caller MUST have acquired pg_advisory_xact_lock in
    this transaction (see migrate.py or ensure_schema). This helper does not
    acquire the lock itself.

    Read-only validation (``check_schema``) runs before ledger recording so
    postconditions are verified before any revision is recorded.

    Runtime refusal rules (checked before any DDL, inside the caller's
    transaction): a database that already contains SabiChat product tables
    can never be marked Core-only — requesting ``core`` raises without
    writing anything. A database whose recorded group state is ``full``
    can never be downgraded to ``core``.
    """
    from sqlalchemy import inspect as _inspect

    resolved = resolve_schema_groups(groups)
    if resolved == SCHEMA_GROUP_CORE:
        prior_state = recorded_schema_group(connection)
        if prior_state == SCHEMA_GROUP_FULL:
            raise ValueError(
                "Cannot downgrade a full database to Core-only schema."
            )
        existing = set(_inspect(connection).get_table_names())
        if sabichat_product_table_names() & existing:
            raise ValueError(
                "Database contains SabiChat product tables; "
                "Core-only schema is not applicable."
            )
    group_tables = _group_tables(resolved)
    _METADATA.create_all(
        connection,
        tables=group_tables,
    )
    _migrate_usage_columns(connection, engine)
    _migrate_lineage_columns(connection, engine)
    _migrate_api_key_columns(connection, engine)
    _migrate_api_key_ownership_columns(connection, engine)
    _migrate_api_key_tenant_extension_columns(connection, engine)
    _migrate_wp05b_columns(connection, engine)
    _migrate_idempotency_queue_columns(connection, engine)
    _ensure_idempotency_activation(connection)
    _ensure_wallet_ledger_append_only(connection)
    check_schema(connection)
    if resolved == SCHEMA_GROUP_FULL:
        check_sabichat_schema(connection)
    else:
        _assert_no_product_tables(connection)
    _apply_schema_migrations(connection)
    _record_schema_group(connection, resolved)


def _assert_no_product_tables(connection: Any) -> None:
    """Fail if any SabiChat product table exists. Never writes."""
    from sqlalchemy import inspect as _inspect

    existing = set(_inspect(connection).get_table_names())
    unexpected = sabichat_product_table_names() & existing
    if unexpected:
        raise ValueError(
            "Unexpected SabiChat product tables present in Core database: "
            f"{sorted(unexpected)}"
        )


def _lineage_for_key(connection: Any, key_id: str) -> str | None:
    """Best-effort lookup of the key's lineage_id. Never fabricates."""
    try:
        row = connection.execute(
            select(_API_KEYS.c.lineage_id).where(_API_KEYS.c.key_id == key_id)
        ).first()
        return row[0] if row is not None else None
    except Exception:
        return None


def _acquire_migration_lock(connection: Any, engine: Engine) -> None:
    """Acquire the transaction-scoped PG advisory lock (no-op on other dialects)."""
    dialect_name = getattr(getattr(engine, "dialect", None), "name", None)
    if dialect_name is None and hasattr(connection, "dialect"):
        dialect_name = connection.dialect.name
    if dialect_name == "postgresql":
        from sqlalchemy import text as _text

        connection.execute(_text("SET LOCAL lock_timeout = '30s'"))
        connection.execute(
            _text("SELECT pg_advisory_xact_lock(:key)"),
            {"key": 0x534142524F555445},
        )


def ensure_schema(engine: Engine, *, groups: str | None = None) -> None:
    """Bring one database to the current schema: tables, columns, ledger.

    Shared by every store entry point so initialization order never matters:
    whichever store opens the database first performs the full upgrade.

    On PostgreSQL the advisory lock is acquired inside the transaction so
    this path cannot bypass the migration-lock boundary.

    ``groups`` selects the schema group (``core`` or ``full``); ``None``
    resolves from ``SABIROUTE_SCHEMA_GROUPS`` (default ``full``).
    """
    with engine.begin() as connection:
        _acquire_migration_lock(connection, engine)
        ensure_schema_in_connection(connection, engine, groups=groups)
_API_KEY_BUDGETS = Table(
    "sabiroute_api_key_budgets",
    _METADATA,
    Column("key_id", String(24), ForeignKey("sabiroute_api_keys.key_id"), primary_key=True),
    Column("daily_tokens", Integer, nullable=True),
    Column("monthly_tokens", Integer, nullable=True),
    Column("daily_cost_usd", Numeric(20, 10), nullable=True),
    Column("monthly_cost_usd", Numeric(20, 10), nullable=True),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)
_BUDGET_RESERVATIONS = Table(
    "sabiroute_budget_reservations",
    _METADATA,
    Column("request_id", String(36), primary_key=True),
    Column("key_id", String(24), ForeignKey("sabiroute_api_keys.key_id"), primary_key=True),
    Column("window_kind", String(8), primary_key=True),
    Column("window_start", DateTime(timezone=True), primary_key=True),
    Column("reserved_tokens", Integer, nullable=False),
    Column("accounted_tokens", Integer, nullable=False),
    Column("estimated_cost_usd", Numeric(20, 10), nullable=True),
    Column("accounted_cost_usd", Numeric(20, 10), nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("lineage_id", String(36), nullable=True),
)
_SABICHAT_USERS = Table(
    "sabichat_users",
    _METADATA,
    Column("user_id", String(36), primary_key=True),
    Column("email", String(320), nullable=False, unique=True),
    Column("password_hash", String(256), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("disabled_at", DateTime(timezone=True), nullable=True),
)
_SABICHAT_SESSIONS = Table(
    "sabichat_sessions",
    _METADATA,
    Column("session_id", String(36), primary_key=True),
    Column("user_id", String(36), ForeignKey("sabichat_users.user_id"), nullable=False),
    Column("token_hash", String(64), nullable=False, unique=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=False),
    Column("revoked_at", DateTime(timezone=True), nullable=True),
)
_SABICHAT_CONVERSATIONS = Table(
    "sabichat_conversations",
    _METADATA,
    Column("conversation_id", String(36), primary_key=True),
    Column("user_id", String(36), ForeignKey("sabichat_users.user_id"), nullable=False),
    Column("title", String(120), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)
_SABICHAT_MESSAGES = Table(
    "sabichat_messages",
    _METADATA,
    Column("message_id", String(36), primary_key=True),
    Column(
        "conversation_id",
        String(36),
        ForeignKey("sabichat_conversations.conversation_id"),
        nullable=False,
    ),
    Column("role", String(16), nullable=False),
    Column("content", String(8000), nullable=False),
    Column("model", String(256), nullable=True),
    Column("deployment", String(256), nullable=True),
    Column("error_type", String(64), nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
)
Index(
    "ix_sabichat_messages_conversation_time",
    _SABICHAT_MESSAGES.c.conversation_id,
    _SABICHAT_MESSAGES.c.created_at,
)
Index(
    "ix_sabichat_conversations_user_time",
    _SABICHAT_CONVERSATIONS.c.user_id,
    _SABICHAT_CONVERSATIONS.c.created_at,
)


# Explicit schema-ownership inventories (OD-3, B1 Stage A/B).
# Core owns the nine gateway tables below, including the two
# sabichat_quota_* ledger tables (ownership is by declared inventory,
# not by name prefix). The four sabichat_* product tables belong to the
# SabiChat product surface. Authoritative group state lives in the
# sabiroute_schema_versions ledger as ``0005-schema-groups:<core|full>``
# rows (see _record_schema_group); legacy rows 0001-0004 keep their
# original meanings.
CORE_TABLES: list[Any] = [
    _API_KEYS,
    _API_KEY_RATE_LIMITS,
    _REQUEST_USAGE,
    _API_KEY_BUDGETS,
    _BUDGET_RESERVATIONS,
    _SCHEMA_VERSIONS,
    _SHARED_INFERENCE,
    _QUOTA_WINDOWS,
    _QUOTA_RESERVATIONS,
    _ACCOUNTING_LINEAGES,
    _IDEMPOTENCY_OPERATIONS,
    _IDEMPOTENCY_ACTIVATION,
    # S0 (WP-01, Phase 58): the tenant foundation is Core-owned so it exists
    # in both schema groups; the tables are additive and unwired.
    _ORGANISATIONS,
    _WORKSPACES,
    _MEMBERS,
    _MEMBER_ROLES,
    _INVITATIONS,
    # S1 (WP-02, Phase 58): sessions, login throttle and tenant audit are
    # Core-owned like the S0 foundation; additive and unwired while the flag
    # is off.
    _TENANT_SESSIONS,
    _TENANT_LOGIN_ATTEMPTS,
    _TENANT_AUDIT,
    # FS-002: evidence and the normalized decision record are Core concerns --
    # they describe routing, not the SabiChat product -- so they ship in both
    # schema groups rather than being product-only.
    _DEPLOYMENT_CAPABILITY,
    _ROUTE_DECISION,
    _DECISION_EVENT,
    # S3 (WP-04, Phase 82): workspace budgets are Core-owned, both groups.
    _WORKSPACE_BUDGETS,
    _WORKSPACE_SETTINGS,
    _WORKSPACE_BUDGET_RESERVATIONS,
    # S4a (WP-05, Phase 84): wallet ledger, holds, checkout intents, events.
    _WALLET_LEDGER,
    _WALLET_RESERVATIONS,
    _CHECKOUT_INTENTS,
    _PAYMENT_EVENTS,
]

SABICHAT_PRODUCT_TABLES: list[Any] = [
    _SABICHAT_USERS,
    _SABICHAT_SESSIONS,
    _SABICHAT_CONVERSATIONS,
    _SABICHAT_MESSAGES,
]

SCHEMA_GROUP_REVISION_PREFIX = "0005-schema-groups:"


def _schema_group_revision(groups: str) -> str:
    return f"{SCHEMA_GROUP_REVISION_PREFIX}{groups}"


def recorded_schema_group(connection: Any) -> str | None:
    """Latest authoritative group state, or None when never recorded.

    Runtime refusal rules (checked before any DDL, inside the caller's
    transaction): a database that already contains SabiChat product tables
    can never be marked Core-only — requesting ``core`` raises without
    writing anything. A database whose recorded group state is ``full``
    can never be downgraded to ``core``.
    """
    from sqlalchemy import inspect as _inspect

    existing = set(_inspect(connection).get_table_names())
    if _SCHEMA_VERSIONS.name not in existing:
        return None
    rows = connection.execute(
        select(_SCHEMA_VERSIONS.c.revision).where(
            _SCHEMA_VERSIONS.c.revision.like(f"{SCHEMA_GROUP_REVISION_PREFIX}%")
        )
    ).all()
    if not rows:
        return None
    latest = sorted(row[0] for row in rows)[-1]
    suffix = latest.removeprefix(SCHEMA_GROUP_REVISION_PREFIX)
    return suffix if suffix in (SCHEMA_GROUP_CORE, SCHEMA_GROUP_FULL) else None


def _record_schema_group(connection: Any, groups: str) -> None:
    """Record authoritative group state. Call only after checks pass.

    Idempotent per group: re-running the same group is a no-op. A
    core→full upgrade replaces the ``core`` row with ``full`` (delete +
    insert in the same locked transaction).
    """
    from sqlalchemy import delete as _delete

    revision = _schema_group_revision(groups)
    existing = {
        row[0]
        for row in connection.execute(select(_SCHEMA_VERSIONS.c.revision))
    }
    if revision in existing:
        # Bump applied_at so ordering stays meaningful across re-runs.
        connection.execute(
            update(_SCHEMA_VERSIONS)
            .where(_SCHEMA_VERSIONS.c.revision == revision)
            .values(applied_at=datetime.now(UTC))
        )
        return
    if groups == SCHEMA_GROUP_FULL:
        connection.execute(
            _delete(_SCHEMA_VERSIONS).where(
                _SCHEMA_VERSIONS.c.revision == _schema_group_revision(SCHEMA_GROUP_CORE)
            )
        )
    connection.execute(
        insert(_SCHEMA_VERSIONS).values(
            revision=revision,
            description=f"Schema group state: {groups}.",
            applied_at=datetime.now(UTC),
        )
    )


def core_table_names() -> set[str]:
    """Names of the Core-owned tables (OD-3 inventory)."""
    return {table.name for table in CORE_TABLES}


def sabichat_product_table_names() -> set[str]:
    """Names of the SabiChat-product tables (OD-3 inventory)."""
    return {table.name for table in SABICHAT_PRODUCT_TABLES}


def create_lineage(connection: Any, lineage_id: str) -> None:
    """Insert a new lineage row. Idempotent: ignores duplicate PK.

    SAVEPOINT-scoped so a duplicate insert cannot abort the caller's
    transaction (psycopg/PostgreSQL aborts the whole transaction on any
    failed statement).
    """
    from sqlalchemy.exc import IntegrityError

    try:
        with connection.begin_nested():
            connection.execute(
                insert(_ACCOUNTING_LINEAGES).values(
                    lineage_id=lineage_id,
                    created_at=datetime.now(UTC),
                    superseded_by=None,
                    status="active",
                    archived_at=None,
                )
            )
    except IntegrityError:
        pass


def get_lineage(connection: Any, lineage_id: str) -> Any:
    """Return the lineage row or None."""
    from sqlalchemy import select as _select

    return connection.execute(
        _select(_ACCOUNTING_LINEAGES).where(_ACCOUNTING_LINEAGES.c.lineage_id == lineage_id)
    ).first()


def reconcile_lineage_budgets(
    connection: Any, lineage_id: str, keep_key_id: str, approver: str
) -> None:
    """Admin reconciliation: mark all other keys' budgets as superseded.

    Fails closed if the keep_key_id has no budget or if any key in the
    lineage lacks a reconciled budget. Records the approver in the lineage
    row's superseded_by (reused as an audit marker) — never fabricates.
    """
    # Verify the keep key has a budget.
    # Verify the keep key has a budget.
    keep_budget = connection.execute(
        select(_API_KEY_BUDGETS).where(_API_KEY_BUDGETS.c.key_id == keep_key_id)
    ).mappings().first()
    if keep_budget is None:
        raise ValueError(f"Keep key {keep_key_id!r} has no budget; cannot reconcile.")
    # Verify the keep key's lineage matches.
    keep_lineage = connection.execute(
        select(_API_KEYS.c.lineage_id).where(_API_KEYS.c.key_id == keep_key_id)
    ).scalar()
    if keep_lineage is not None and keep_lineage != lineage_id:
        raise ValueError(
            f"Keep key {keep_key_id!r} lineage {keep_lineage!r} != {lineage_id!r}."
        )
    # Approver required.
    if not approver or not approver.strip():
        raise ValueError("An approver identity is required for reconciliation.")
    # Conflict detection: any other key in the same lineage with a
    # different budget blocks reconciliation (fail closed).
    sibling_keys = connection.execute(
        select(_API_KEYS.c.key_id).where(
            _API_KEYS.c.lineage_id == lineage_id,
            _API_KEYS.c.key_id != keep_key_id,
        )
    ).all()
    for (sib_key,) in sibling_keys:
        sib_budget = connection.execute(
            select(_API_KEY_BUDGETS).where(_API_KEY_BUDGETS.c.key_id == sib_key)
        ).mappings().first()
        if sib_budget is not None:
            if (
                sib_budget["daily_tokens"] != keep_budget["daily_tokens"]
                or sib_budget["monthly_tokens"] != keep_budget["monthly_tokens"]
                or sib_budget["daily_cost_usd"] != keep_budget["daily_cost_usd"]
                or sib_budget["monthly_cost_usd"] != keep_budget["monthly_cost_usd"]
            ):
                raise ValueError(
                    f"Conflicting budgets between {keep_key_id!r} and {sib_key!r}; "
                    "reconciliation blocked until budgets are aligned."
                )
    # Mark lineage as reconciled (audit marker only; no data deletion).
    result = connection.execute(
        update(_ACCOUNTING_LINEAGES)
        .where(_ACCOUNTING_LINEAGES.c.lineage_id == lineage_id)
        .values(superseded_by=approver, status="reconciled")
    )
    if result.rowcount == 0:
        raise ValueError(f"Lineage {lineage_id!r} not found for reconciliation.")


_REQUIRED_COLUMNS: dict[str, set[str]] = {
    _API_KEYS.name: {
        "key_id",
        "key_hash",
        "project_id",
        "name",
        "created_at",
        "revoked_at",
        "allowed_providers",
        "expires_at",
        "last_used_at",
    },
    _API_KEY_BUDGETS.name: {"key_id", "updated_at"},
    _BUDGET_RESERVATIONS.name: {
        "key_id", "request_id", "window_kind", "window_start",
        "reserved_tokens", "accounted_tokens", "created_at",
    },
    _SCHEMA_VERSIONS.name: {"revision", "description", "applied_at"},
    _IDEMPOTENCY_OPERATIONS.name: {
        "operation_id",
        "organisation_id",
        "workspace_id",
        "key_lineage_id",
        "authenticated_key_id",
        "operation_class",
        "blind_index",
        "fingerprint",
        "state",
        "execution_phase",
        "lease_id",
        "lease_expires_at",
        "fencing_generation",
        "queue_id",
        "queue_fingerprint",
        "queue_protocol_version",
        "queue_admission_class",
        "queue_bound_at",
    },
    _IDEMPOTENCY_ACTIVATION.name: {
        "id",
        "state",
        "blind_index_key_fingerprint",
        "schema_revision",
        "protocol_version",
        "hedge_policy_digest",
    },
    _REQUEST_USAGE.name: {"request_id", "key_id", "project_id", "created_at", "final_status"},
    _ACCOUNTING_LINEAGES.name: {"lineage_id", "created_at", "status"},
    _ORGANISATIONS.name: {"id", "name", "slug", "status", "created_at"},
    _WORKSPACES.name: {
        "id",
        "organisation_id",
        "name",
        "slug",
        "is_default",
        "created_at",
    },
    _MEMBERS.name: {"id", "organisation_id", "email", "status", "created_at"},
    _MEMBER_ROLES.name: {
        "id",
        "organisation_id",
        "member_id",
        "scope_type",
        "scope_id",
        "role",
        "created_at",
    },
    _INVITATIONS.name: {"id", "organisation_id", "email", "created_at"},
    _TENANT_SESSIONS.name: {
        "id",
        "member_id",
        "organisation_id",
        "token_hash",
        "created_at",
        "last_seen_at",
        "expires_at",
        "idle_expires_at",
    },
    _TENANT_LOGIN_ATTEMPTS.name: {"key_hash", "failure_count", "locked_until"},
    _TENANT_AUDIT.name: {"id", "organisation_id", "action", "created_at"},
    _WORKSPACE_BUDGETS.name: {"id", "workspace_id", "interval", "limit_micro_usd"},
    _WORKSPACE_SETTINGS.name: {"workspace_id", "include_byok_spend", "updated_at"},
    _WORKSPACE_BUDGET_RESERVATIONS.name: {
        "request_id",
        "workspace_id",
        "interval",
        "period_start",
        "accounted_micro_usd",
    },
    _WALLET_LEDGER.name: {
        "entry_id",
        "organisation_id",
        "kind",
        "amount_micro_usd",
        "idempotency_key",
        "provider",
        "presentment_currency",
        "presentment_minor_units",
        "presentment_amount_minor",
        "fx_rate",
        "fx_source",
        "fx_as_of",
        "fx_locked_at",
    },
    _WALLET_RESERVATIONS.name: {"request_id", "organisation_id", "reserved_micro_usd"},
    _CHECKOUT_INTENTS.name: {
        "reference",
        "organisation_id",
        "status",
        "amount_micro_usd",
        "provider",
        "pack_id",
        "provider_checkout_id",
        "presentment_currency",
        "presentment_minor_units",
        "presentment_amount_minor",
        "fx_rate",
        "fx_source",
        "fx_as_of",
        "fx_locked_at",
    },
    _PAYMENT_EVENTS.name: {
        "provider_event_id",
        "event_type",
        "payload_hash",
        "verified",
        "provider",
    },
}


def check_schema(bind: Any, *, tables: set[str] | None = None) -> None:
    """Read-only schema compatibility check. Never mutates schema.

    Accepts an engine or an open connection. Validates required tables and
    their critical columns. Pass ``tables`` to restrict to a subset.
    """
    from sqlalchemy import inspect

    inspector = inspect(bind)
    required_tables = {
        _API_KEYS.name,
        _API_KEY_BUDGETS.name,
        _BUDGET_RESERVATIONS.name,
        _SCHEMA_VERSIONS.name,
        _REQUEST_USAGE.name,
        # Core-owned (see CORE_TABLES) and required by the accounting
        # contract: budget/quota settlement writes lineages. A database
        # missing this table is schema-incompatible, not merely degraded.
    _ACCOUNTING_LINEAGES.name,
    # S0 (WP-01, Phase 58): the five tenant tables are required after 0010.
    _ORGANISATIONS.name,
    _WORKSPACES.name,
    _MEMBERS.name,
    _MEMBER_ROLES.name,
    _INVITATIONS.name,
    # S1 (WP-02, Phase 58): the three tables of revision 0012 are required
    # after 0012; same rationale as the S0 tables above.
    _TENANT_SESSIONS.name,
    _TENANT_LOGIN_ATTEMPTS.name,
    _TENANT_AUDIT.name,
    # S3 (WP-04, Phase 82): the three workspace-budget tables of revision 0014.
    _WORKSPACE_BUDGETS.name,
    _WORKSPACE_SETTINGS.name,
    _WORKSPACE_BUDGET_RESERVATIONS.name,
    # S4a (WP-05, Phase 84): the four wallet/checkout tables of 0015/0016.
    _WALLET_LEDGER.name,
    _WALLET_RESERVATIONS.name,
    _CHECKOUT_INTENTS.name,
    _PAYMENT_EVENTS.name,
    # FS-002's three tables are deliberately NOT required here. The spec's
        # documented rollback is "drop the three tables", and a hard startup
        # requirement would make that rollback brick the gateway. Their absence
        # degrades instead: evidence resolves to unknown (denying required
        # capabilities) and the normalized decision write fails soft, exactly
        # as the spec's failure-mode table specifies.
    }
    if tables:
        required_tables = required_tables & tables
    existing = set(inspector.get_table_names())
    missing_tables = required_tables - existing
    if missing_tables:
        raise ValueError(
            f"Incompatible schema: missing tables {sorted(missing_tables)}"
        )
    for table_name in required_tables & existing:
        cols = {c["name"] for c in inspector.get_columns(table_name)}
        required_cols = _REQUIRED_COLUMNS.get(table_name, set())
        missing_cols = required_cols - cols
        if missing_cols:
            raise ValueError(
                f"Incompatible schema: table {table_name} missing columns "
                f"{sorted(missing_cols)}"
            )


def check_sabichat_schema(bind: Any) -> None:
    """Read-only compatibility check for SabiChat tables (optional feature)."""
    from sqlalchemy import inspect

    inspector = inspect(bind)
    required = {
        _SABICHAT_USERS.name,
        _SABICHAT_SESSIONS.name,
        _SABICHAT_CONVERSATIONS.name,
        _SABICHAT_MESSAGES.name,
    }
    existing = set(inspector.get_table_names())
    missing = required - existing
    if missing:
        raise ValueError(f"Incompatible schema: missing tables {sorted(missing)}")
    cols_map = {
        _SABICHAT_USERS.name: {"user_id", "email", "password_hash", "created_at"},
        _SABICHAT_SESSIONS.name: {"session_id", "user_id", "token_hash", "expires_at"},
        _SABICHAT_CONVERSATIONS.name: {"conversation_id", "user_id", "title", "created_at"},
        _SABICHAT_MESSAGES.name: {"message_id", "conversation_id", "created_at"},
    }
    for t in required & existing:
        cols = {c["name"] for c in inspector.get_columns(t)}
        mc = cols_map[t] - cols
        if mc:
            raise ValueError(f"Incompatible schema: table {t} missing columns {sorted(mc)}")


def check_quota_schema(bind: Any) -> None:
    """Read-only compatibility check for quota tables (optional feature)."""
    from sqlalchemy import inspect

    inspector = inspect(bind)
    required = {_QUOTA_WINDOWS.name, _QUOTA_RESERVATIONS.name}
    existing = set(inspector.get_table_names())
    missing = required - existing
    if missing:
        raise ValueError(f"Incompatible schema: missing tables {sorted(missing)}")


def check_shared_inference_schema(bind: Any) -> None:
    """Read-only compatibility check for shared-inference policy table (optional)."""
    from sqlalchemy import inspect

    inspector = inspect(bind)
    if _SHARED_INFERENCE.name not in set(inspector.get_table_names()):
        raise ValueError(
            f"Incompatible schema: missing table {_SHARED_INFERENCE.name}"
        )


class PostgresApiKeyStore:
    """SabiRoute-owned table in the configured PostgreSQL database.

    ``create_all`` is used because this repository has no migration framework or
    existing SabiRoute schema. The table name is namespaced and does not touch
    LiteLLM's tables.
    """

    def __init__(self, database_url: str, *, engine: Engine | None = None) -> None:
        if not database_url:
            raise ValueError("DATABASE_URL is required for API-key persistence.")
        if engine is None:
            url = database_url
            if url.startswith("postgresql://"):
                url = "postgresql+psycopg://" + url.removeprefix("postgresql://")
            elif url.startswith("postgres://"):
                url = "postgresql+psycopg://" + url.removeprefix("postgres://")
            engine = create_engine(url, pool_pre_ping=True)
        self._engine = engine
        # No schema mutation at startup. Compatibility is validated by the
        # caller (gateway/readiness) via check_schema when required.

    @property
    def engine(self) -> Engine:
        """Read-only engine handle for the memory retrieval path (FS-006
        phase 35, work item 5a). The absence-tolerant
        ``getattr(store, "_engine", None)`` elsewhere stays as it is: test
        doubles have no engine and must read ``None``, not raise."""
        return self._engine

    def _migrate_usage_columns(self) -> None:
        """Add nullable accounting and routing telemetry fields to usage tables."""
        migrate_usage_columns(self._engine)

    def _apply_schema_migrations(self) -> None:
        """Record ordered schema revisions idempotently (see module runner)."""
        apply_schema_migrations(self._engine)

    def applied_revisions(self) -> list[str]:
        """Revisions recorded in application order (by applied timestamp)."""
        return applied_schema_revisions(self._engine)

    def create(self, record: ApiKeyRecord) -> None:
        with self._engine.begin() as connection:
            if record.lineage_id is not None:
                # Persist lineage in the same transaction as the key so a
                # successfully issued key is never usable without its lineage.
                # SAVEPOINT-scoped: a duplicate-lineage insert must not abort
                # the outer transaction (psycopg/PostgreSQL aborts the whole
                # transaction on any failed statement). The try MUST wrap
                # the with block: catching inside leaves RELEASE to fail.
                try:
                    with connection.begin_nested():
                        connection.execute(
                            insert(_ACCOUNTING_LINEAGES).values(
                                lineage_id=record.lineage_id,
                                created_at=record.created_at,
                                superseded_by=None,
                                status="active",
                                archived_at=None,
                            )
                        )
                except IntegrityError:
                    pass  # Idempotent: lineage already exists (retry).
            connection.execute(insert(_API_KEYS).values(**_record_values(record)))

    def get(self, key_id: str) -> ApiKeyRecord | None:
        with self._engine.connect() as connection:
            row = (
                connection.execute(select(_API_KEYS).where(_API_KEYS.c.key_id == key_id))
                .mappings()
                .first()
            )
            if row is None:
                return None
            record = _from_row(row)
            # Fail closed on dangling lineage: a non-NULL lineage_id with no
            # backing row (crash, partial write, out-of-band deletion) must
            # not authenticate. Legacy NULL-lineage keys are unaffected.
            # Distinguishes missing row (deterministic deny here) from DB
            # outage (exception propagates to the 503 path, not 401).
            if record.lineage_id is not None and get_lineage(connection, record.lineage_id) is None:
                return None
            return record

    def list_keys(
        self,
        *,
        limit: int,
        offset: int,
        organisation_id: str | None = None,
        workspace_id: str | None = None,
        workspace_ids: list[str] | tuple[str, ...] | None = None,
        owner_member_id: str | None = None,
        include_owned_by: str | None = None,
    ) -> tuple[list[ApiKeyRecord], int]:
        """Paginated key listing, newest first. Never returns key_hash.

        S2 (WP-03): optional tenant scope filters. Absent filters list every
        key, which is the operator view and the pre-S2 behaviour.
        """
        filters = []
        if organisation_id is not None:
            filters.append(_API_KEYS.c.organisation_id == organisation_id)
        if workspace_id is not None:
            filters.append(_API_KEYS.c.workspace_id == workspace_id)
        if workspace_ids is not None:
            if include_owned_by is not None:
                filters.append(
                    or_(
                        _API_KEYS.c.workspace_id.in_(list(workspace_ids)),
                        _API_KEYS.c.owner_member_id == include_owned_by,
                    )
                )
            else:
                filters.append(_API_KEYS.c.workspace_id.in_(list(workspace_ids)))
        if owner_member_id is not None:
            filters.append(_API_KEYS.c.owner_member_id == owner_member_id)
        with self._engine.connect() as connection:
            total = connection.execute(
                select(func.count()).select_from(_API_KEYS).where(*filters)
            ).scalar_one()
            rows = (
                connection.execute(
                    select(_API_KEYS)
                    .where(*filters)
                    .order_by(_API_KEYS.c.created_at, _API_KEYS.c.key_id)
                    .limit(limit)
                    .offset(offset)
                )
                .mappings()
                .all()
            )
        return [_from_row(row) for row in rows], int(total)

    def touch_last_used(self, key_id: str, at: datetime) -> bool:
        """S2 (P-S2-12): record key use time; never touches revoked rows."""
        with self._engine.begin() as connection:
            result = connection.execute(
                update(_API_KEYS)
                .where(_API_KEYS.c.key_id == key_id, _API_KEYS.c.revoked_at.is_(None))
                .values(last_used_at=at)
            )
        return result.rowcount == 1

    def revoke(self, key_id: str, at: datetime) -> bool:
        with self._engine.begin() as connection:
            result = connection.execute(
                update(_API_KEYS)
                .where(_API_KEYS.c.key_id == key_id, _API_KEYS.c.revoked_at.is_(None))
                .values(revoked_at=at)
            )
        return result.rowcount == 1

    def rotate(self, old_key_id: str, new_record: ApiKeyRecord, at: datetime) -> bool:
        with self._engine.begin() as connection:
            old_limit = (
                connection.execute(
                    select(_API_KEY_RATE_LIMITS).where(_API_KEY_RATE_LIMITS.c.key_id == old_key_id)
                )
                .mappings()
                .first()
            )
            old_budget = (
                connection.execute(
                    select(_API_KEY_BUDGETS).where(_API_KEY_BUDGETS.c.key_id == old_key_id)
                )
                .mappings()
                .first()
            )
            old_lineage = connection.execute(
                select(_API_KEYS.c.lineage_id).where(_API_KEYS.c.key_id == old_key_id)
            ).scalar()
            result = connection.execute(
                update(_API_KEYS)
                .where(_API_KEYS.c.key_id == old_key_id, _API_KEYS.c.revoked_at.is_(None))
                .values(revoked_at=at)
            )
            if result.rowcount != 1:
                return False
            # Carry lineage identity forward; never fabricate a new one.
            if new_record.lineage_id is None and old_lineage is not None:
                new_record = dataclasses.replace(new_record, lineage_id=old_lineage)
            # A NULL-lineage legacy rotation must establish a valid lineage
            # row atomically in the same transaction; otherwise the new key
            # would carry a dangling pointer indistinguishable from valid
            # lineage. rotate_api_key pre-establishes this via create_lineage;
            # this path is the same-transaction backstop for direct callers.
            # SAVEPOINT-scoped so a duplicate insert cannot abort the txn.
            # The try MUST wrap the with block (see create() above).
            if new_record.lineage_id is not None:
                try:
                    with connection.begin_nested():
                        connection.execute(
                            insert(_ACCOUNTING_LINEAGES).values(
                                lineage_id=new_record.lineage_id,
                                created_at=at,
                                superseded_by=None,
                                status="active",
                                archived_at=None,
                            )
                        )
                except IntegrityError:
                    pass
            connection.execute(insert(_API_KEYS).values(**_record_values(new_record)))
            if old_limit is not None:
                connection.execute(
                    insert(_API_KEY_RATE_LIMITS).values(
                        key_id=new_record.key_id,
                        requests_per_minute=old_limit["requests_per_minute"],
                        burst_capacity=old_limit["burst_capacity"],
                        updated_at=at,
                    )
                )
            if old_budget is not None:
                connection.execute(
                    insert(_API_KEY_BUDGETS).values(
                        key_id=new_record.key_id,
                        daily_tokens=old_budget["daily_tokens"],
                        monthly_tokens=old_budget["monthly_tokens"],
                        daily_cost_usd=old_budget["daily_cost_usd"],
                        monthly_cost_usd=old_budget["monthly_cost_usd"],
                        updated_at=at,
                    )
                )
        return True

    def get_rate_limit(self, key_id: str) -> ApiKeyRateLimit | None:
        with self._engine.connect() as connection:
            row = (
                connection.execute(
                    select(_API_KEY_RATE_LIMITS).where(_API_KEY_RATE_LIMITS.c.key_id == key_id)
                )
                .mappings()
                .first()
            )
        if row is None:
            return None
        return ApiKeyRateLimit(
            requests_per_minute=row["requests_per_minute"],
            burst_capacity=row["burst_capacity"],
        )

    def set_rate_limit(self, key_id: str, limit: ApiKeyRateLimit | None) -> bool:
        with self._engine.begin() as connection:
            active_key = connection.execute(
                select(_API_KEYS.c.key_id)
                .where(
                    _API_KEYS.c.key_id == key_id,
                    _API_KEYS.c.revoked_at.is_(None),
                )
                .with_for_update()
            ).first()
            if active_key is None:
                return False
            if limit is None:
                connection.execute(
                    delete(_API_KEY_RATE_LIMITS).where(_API_KEY_RATE_LIMITS.c.key_id == key_id)
                )
                return True
            updated_at = datetime.now(UTC)
            result = connection.execute(
                update(_API_KEY_RATE_LIMITS)
                .where(_API_KEY_RATE_LIMITS.c.key_id == key_id)
                .values(
                    requests_per_minute=limit.requests_per_minute,
                    burst_capacity=limit.burst_capacity,
                    updated_at=updated_at,
                )
            )
            if result.rowcount == 0:
                connection.execute(
                    insert(_API_KEY_RATE_LIMITS).values(
                        key_id=key_id,
                        requests_per_minute=limit.requests_per_minute,
                        burst_capacity=limit.burst_capacity,
                        updated_at=updated_at,
                    )
                )
        return True

    def get_shared_inference(self) -> bool | None:
        """Read the shared-inference kill-switch state.

        Returns True only when an administrator explicitly enabled it, False
        when explicitly disabled, and None when no valid record exists.
        Callers treat anything but True as disabled (fail closed).
        """
        with self._engine.connect() as connection:
            row = (
                connection.execute(
                    select(_SHARED_INFERENCE).where(_SHARED_INFERENCE.c.id == "shared")
                )
                .mappings()
                .first()
            )
        if row is None:
            return None
        value = row["enabled"]
        return value if isinstance(value, bool) else None

    def set_shared_inference(self, enabled: bool, actor: str) -> None:
        """Upsert the kill-switch state with audit metadata (no secrets).

        Audit history rows reuse the same policy table with unique 16-hex ids
        (the current row keeps id 'shared'). This is additive and needs no
        schema change; history is bounded to the newest 100 records.
        """
        now = datetime.now(UTC)
        with self._engine.begin() as connection:
            current = (
                connection.execute(
                    select(_SHARED_INFERENCE).where(_SHARED_INFERENCE.c.id == "shared")
                )
                .mappings()
                .first()
            )
            if (
                current is not None
                and isinstance(current["enabled"], bool)
                and current["enabled"] != enabled
            ):
                connection.execute(
                    insert(_SHARED_INFERENCE).values(
                        id=uuid4().hex[:16],
                        enabled=current["enabled"],
                        updated_at=current["updated_at"] or now,
                        updated_by=str(current["updated_by"] or actor)[:128],
                    )
                )
            result = connection.execute(
                update(_SHARED_INFERENCE)
                .where(_SHARED_INFERENCE.c.id == "shared")
                .values(enabled=enabled, updated_at=now, updated_by=actor[:128])
            )
            if result.rowcount == 0:
                connection.execute(
                    insert(_SHARED_INFERENCE).values(
                        id="shared",
                        enabled=enabled,
                        updated_at=now,
                        updated_by=actor[:128],
                    )
                )
            connection.execute(
                insert(_SHARED_INFERENCE).values(
                    id=uuid4().hex[:16],
                    enabled=enabled,
                    updated_at=now,
                    updated_by=actor[:128],
                )
            )
            history_ids: list[str] = list(
                connection.execute(
                    select(_SHARED_INFERENCE.c.id)
                    .where(_SHARED_INFERENCE.c.id != "shared")
                    .order_by(_SHARED_INFERENCE.c.updated_at.desc())
                ).scalars()
            )
            for stale_id in history_ids[100:]:
                connection.execute(
                    delete(_SHARED_INFERENCE).where(_SHARED_INFERENCE.c.id == stale_id)
                )

    def previous_shared_inference(self) -> bool | None:
        """Return the state before the most recent effective change, if known."""
        with self._engine.connect() as connection:
            rows = (
                connection.execute(
                    select(_SHARED_INFERENCE)
                    .where(_SHARED_INFERENCE.c.id != "shared")
                    .order_by(_SHARED_INFERENCE.c.updated_at.desc())
                    .limit(2)
                )
                .mappings()
                .all()
            )
        if len(rows) < 2:
            return None
        value = rows[1]["enabled"]
        return value if isinstance(value, bool) else None

    def shared_inference_history(self, limit: int = 20) -> list[dict[str, Any]]:
        """Newest-first audit trail of shared-inference mutations."""
        with self._engine.connect() as connection:
            rows = (
                connection.execute(
                    select(_SHARED_INFERENCE)
                    .where(_SHARED_INFERENCE.c.id != "shared")
                    .order_by(_SHARED_INFERENCE.c.updated_at.desc())
                    .limit(max(1, min(int(limit), 100)))
                )
                .mappings()
                .all()
            )
        return [
            {
                "id": row["id"],
                "enabled": row["enabled"] is True,
                "updated_at": row["updated_at"],
                "updated_by": row["updated_by"],
            }
            for row in rows
        ]

    def shared_inference_status(self) -> dict[str, Any]:
        """Safe status snapshot for the admin endpoint (no secrets)."""
        with self._engine.connect() as connection:
            row = (
                connection.execute(
                    select(_SHARED_INFERENCE).where(_SHARED_INFERENCE.c.id == "shared")
                )
                .mappings()
                .first()
            )
        if row is None:
            return {"enabled": False, "configured": False, "updated_at": None, "updated_by": None}
        value = row["enabled"]
        return {
            "enabled": value is True,
            "configured": isinstance(value, bool),
            "updated_at": row["updated_at"],
            "updated_by": row["updated_by"],
        }

    def get_budget(self, key_id: str) -> ApiKeyBudget | None:
        with self._engine.connect() as connection:
            row = (
                connection.execute(
                    select(_API_KEY_BUDGETS).where(_API_KEY_BUDGETS.c.key_id == key_id)
                )
                .mappings()
                .first()
            )
        if row is None:
            return None
        return ApiKeyBudget(
            daily_tokens=row["daily_tokens"],
            monthly_tokens=row["monthly_tokens"],
            daily_cost_usd=row["daily_cost_usd"],
            monthly_cost_usd=row["monthly_cost_usd"],
        )

    def set_budget(self, key_id: str, budget: ApiKeyBudget | None) -> bool:
        with self._engine.begin() as connection:
            active = connection.execute(
                select(_API_KEYS.c.key_id)
                .where(_API_KEYS.c.key_id == key_id, _API_KEYS.c.revoked_at.is_(None))
                .with_for_update()
            ).first()
            if active is None:
                return False
            if budget is None:
                connection.execute(
                    delete(_API_KEY_BUDGETS).where(_API_KEY_BUDGETS.c.key_id == key_id)
                )
                return True
            values = {
                "daily_tokens": budget.daily_tokens,
                "monthly_tokens": budget.monthly_tokens,
                "daily_cost_usd": budget.daily_cost_usd,
                "monthly_cost_usd": budget.monthly_cost_usd,
                "updated_at": datetime.now(UTC),
            }
            result = connection.execute(
                update(_API_KEY_BUDGETS).where(_API_KEY_BUDGETS.c.key_id == key_id).values(**values)
            )
            if result.rowcount == 0:
                connection.execute(insert(_API_KEY_BUDGETS).values(key_id=key_id, **values))
        return True

    def get_budget_usage(self, key_id: str, now: datetime) -> dict[str, dict[str, Any]]:
        utc_now = now.astimezone(UTC)
        windows = {
            "daily": datetime(utc_now.year, utc_now.month, utc_now.day, tzinfo=UTC),
            "monthly": datetime(utc_now.year, utc_now.month, 1, tzinfo=UTC),
        }
        result: dict[str, dict[str, Any]] = {}
        with self._engine.connect() as connection:
            for kind, start in windows.items():
                row = connection.execute(
                    select(
                        func.coalesce(func.sum(_BUDGET_RESERVATIONS.c.accounted_tokens), 0),
                        func.coalesce(func.sum(_BUDGET_RESERVATIONS.c.accounted_cost_usd), 0),
                    ).where(
                        _BUDGET_RESERVATIONS.c.key_id == key_id,
                        _BUDGET_RESERVATIONS.c.window_kind == kind,
                        _BUDGET_RESERVATIONS.c.window_start == start,
                    )
                ).one()
                result[kind] = {"tokens": row[0], "cost_usd": row[1]}
        return result

    def reserve_budget(
        self,
        key_id: str,
        request_id: str,
        estimated_tokens: int,
        estimated_cost_usd: Decimal | None,
        now: datetime,
    ) -> str | None:
        """Atomically reserve one logical request against configured UTC windows."""
        with self._engine.begin() as connection:
            budget_row = (
                connection.execute(
                    select(_API_KEY_BUDGETS)
                    .where(_API_KEY_BUDGETS.c.key_id == key_id)
                    .with_for_update()
                )
                .mappings()
                .first()
            )
            if budget_row is None:
                return "budget_changed"
            windows = []
            utc_now = now.astimezone(UTC)
            windows.append(
                ("daily", datetime(utc_now.year, utc_now.month, utc_now.day, tzinfo=UTC))
            )
            windows.append(("monthly", datetime(utc_now.year, utc_now.month, 1, tzinfo=UTC)))
            pending_rows: list[dict[str, Any]] = []
            for kind, start in windows:
                token_limit = budget_row[f"{kind}_tokens"]
                cost_limit = budget_row[f"{kind}_cost_usd"]
                if token_limit is None and cost_limit is None:
                    continue
                if cost_limit is not None and estimated_cost_usd is None:
                    return f"{kind}_pricing_unknown"
                totals = connection.execute(
                    select(
                        func.coalesce(func.sum(_BUDGET_RESERVATIONS.c.accounted_tokens), 0),
                        func.coalesce(func.sum(_BUDGET_RESERVATIONS.c.accounted_cost_usd), 0),
                    ).where(
                        _BUDGET_RESERVATIONS.c.key_id == key_id,
                        _BUDGET_RESERVATIONS.c.window_kind == kind,
                        _BUDGET_RESERVATIONS.c.window_start == start,
                    )
                ).one()
                if token_limit is not None and totals[0] + estimated_tokens > token_limit:
                    return f"{kind}_tokens_exceeded"
                if cost_limit is not None and totals[1] + estimated_cost_usd > cost_limit:
                    return f"{kind}_cost_exceeded"
                pending_rows.append(
                    dict(
                        request_id=request_id,
                        key_id=key_id,
                        window_kind=kind,
                        window_start=start,
                        reserved_tokens=estimated_tokens,
                        accounted_tokens=estimated_tokens,
                        estimated_cost_usd=estimated_cost_usd,
                        accounted_cost_usd=estimated_cost_usd,
                        created_at=now,
                        lineage_id=_lineage_for_key(connection, key_id),
                    )
                )
            if pending_rows:
                connection.execute(insert(_BUDGET_RESERVATIONS), pending_rows)
        return None

    def reconcile_budget(
        self,
        key_id: str,
        request_id: str,
        actual_tokens: int | None,
        actual_cost_usd: Decimal | None,
    ) -> None:
        with self._engine.begin() as connection:
            rows = (
                connection.execute(
                    select(_BUDGET_RESERVATIONS).where(
                        _BUDGET_RESERVATIONS.c.key_id == key_id,
                        _BUDGET_RESERVATIONS.c.request_id == request_id,
                    )
                )
                .mappings()
                .all()
            )
            for row in rows:
                values: dict[str, Any] = {}
                if actual_tokens is not None:
                    values["accounted_tokens"] = actual_tokens
                if actual_cost_usd is not None:
                    values["accounted_cost_usd"] = actual_cost_usd
                if values:
                    connection.execute(
                        update(_BUDGET_RESERVATIONS)
                        .where(
                            _BUDGET_RESERVATIONS.c.key_id == key_id,
                            _BUDGET_RESERVATIONS.c.request_id == request_id,
                            _BUDGET_RESERVATIONS.c.window_kind == row["window_kind"],
                            _BUDGET_RESERVATIONS.c.window_start == row["window_start"],
                        )
                        .values(**values)
                    )

    def release_budget(self, key_id: str, request_id: str) -> None:
        with self._engine.begin() as connection:
            connection.execute(
                delete(_BUDGET_RESERVATIONS).where(
                    _BUDGET_RESERVATIONS.c.key_id == key_id,
                    _BUDGET_RESERVATIONS.c.request_id == request_id,
                )
            )

    # --- S3 (WP-04, Phase 82): workspace budgets -------------------------

    def get_workspace_budgets(self, workspace_id: str) -> list[dict[str, Any]]:
        with self._engine.connect() as connection:
            rows = (
                connection.execute(
                    select(_WORKSPACE_BUDGETS)
                    .where(_WORKSPACE_BUDGETS.c.workspace_id == workspace_id)
                    .order_by(_WORKSPACE_BUDGETS.c.interval)
                )
                .mappings()
                .all()
            )
        return [dict(row) for row in rows]

    def set_workspace_budgets(
        self,
        workspace_id: str,
        budgets: list[tuple[str, int]],
        *,
        actor_member_id: str | None,
        now: datetime,
    ) -> list[dict[str, Any]]:
        """Full-set replace in one transaction (P-S3-03, P-S3-06)."""
        rows = [
            dict(
                id=str(uuid4()),
                workspace_id=workspace_id,
                interval=interval,
                limit_micro_usd=int(limit_micro_usd),
                created_by_member_id=actor_member_id,
                created_at=now,
                updated_at=now,
            )
            for interval, limit_micro_usd in budgets
        ]
        with self._engine.begin() as connection:
            connection.execute(
                delete(_WORKSPACE_BUDGETS).where(
                    _WORKSPACE_BUDGETS.c.workspace_id == workspace_id
                )
            )
            if rows:
                connection.execute(insert(_WORKSPACE_BUDGETS), rows)
        return rows

    def get_workspace_settings(self, workspace_id: str) -> dict[str, Any]:
        with self._engine.connect() as connection:
            row = (
                connection.execute(
                    select(_WORKSPACE_SETTINGS).where(
                        _WORKSPACE_SETTINGS.c.workspace_id == workspace_id
                    )
                )
                .mappings()
                .first()
            )
        if row is None:
            return {"include_byok_spend": False, "updated_at": None}
        return {
            "include_byok_spend": bool(row["include_byok_spend"]),
            "updated_at": row["updated_at"],
        }

    def set_workspace_settings(
        self,
        workspace_id: str,
        *,
        include_byok_spend: bool,
        actor_member_id: str | None,
        now: datetime,
    ) -> None:
        values = dict(
            include_byok_spend=bool(include_byok_spend),
            updated_at=now,
            updated_by_member_id=actor_member_id,
        )
        with self._engine.begin() as connection:
            existing = connection.execute(
                select(_WORKSPACE_SETTINGS.c.workspace_id).where(
                    _WORKSPACE_SETTINGS.c.workspace_id == workspace_id
                )
            ).first()
            if existing is None:
                connection.execute(
                    insert(_WORKSPACE_SETTINGS).values(workspace_id=workspace_id, **values)
                )
            else:
                connection.execute(
                    update(_WORKSPACE_SETTINGS)
                    .where(_WORKSPACE_SETTINGS.c.workspace_id == workspace_id)
                    .values(**values)
                )

    def reserve_workspace_budget(
        self,
        workspace_id: str,
        request_id: str,
        estimated_micro_usd: int,
        now: datetime,
    ) -> dict[str, Any] | None:
        """Atomically check configured intervals (broadest first) and reserve.

        Returns the broadest exceeded interval as ``{interval, limit_micro_usd,
        spent_micro_usd}`` when the request would exceed it, else None. Locks
        the workspace's budget rows so concurrent admissions serialize.
        """
        from .workspace_budgets import INTERVALS_LONGEST_FIRST, period_bounds

        with self._engine.begin() as connection:
            # Take the write lock first (SQLite serialises writers at the
            # first write statement; PostgreSQL via the row lock below) so
            # two concurrent admissions cannot both read the same spend.
            connection.execute(
                update(_WORKSPACE_BUDGETS)
                .where(_WORKSPACE_BUDGETS.c.workspace_id == workspace_id)
                .values(updated_at=_WORKSPACE_BUDGETS.c.updated_at)
            )
            budget_rows = (
                connection.execute(
                    select(_WORKSPACE_BUDGETS)
                    .where(_WORKSPACE_BUDGETS.c.workspace_id == workspace_id)
                    .with_for_update()
                )
                .mappings()
                .all()
            )
            if not budget_rows:
                return None
            by_interval = {row["interval"]: row for row in budget_rows}
            pending: list[dict[str, Any]] = []
            for interval in INTERVALS_LONGEST_FIRST:
                row = by_interval.get(interval)
                if row is None:
                    continue
                start, _end = period_bounds(interval, now)
                spent = int(
                    connection.execute(
                        select(
                            func.coalesce(
                                func.sum(_WORKSPACE_BUDGET_RESERVATIONS.c.accounted_micro_usd), 0
                            )
                        ).where(
                            _WORKSPACE_BUDGET_RESERVATIONS.c.workspace_id == workspace_id,
                            _WORKSPACE_BUDGET_RESERVATIONS.c.interval == interval,
                            _WORKSPACE_BUDGET_RESERVATIONS.c.period_start == start,
                        )
                    ).scalar_one()
                )
                limit = int(row["limit_micro_usd"])
                if spent + estimated_micro_usd > limit:
                    return {
                        "interval": interval,
                        "limit_micro_usd": limit,
                        "spent_micro_usd": spent,
                    }
                pending.append(
                    dict(
                        request_id=request_id,
                        workspace_id=workspace_id,
                        interval=interval,
                        period_start=start,
                        reserved_micro_usd=estimated_micro_usd,
                        accounted_micro_usd=estimated_micro_usd,
                        created_at=now,
                    )
                )
            if pending:
                connection.execute(insert(_WORKSPACE_BUDGET_RESERVATIONS), pending)
        return None

    def get_workspace_budget_spend(
        self, workspace_id: str, interval: str, period_start: datetime
    ) -> int:
        with self._engine.connect() as connection:
            return int(
                connection.execute(
                    select(
                        func.coalesce(
                            func.sum(_WORKSPACE_BUDGET_RESERVATIONS.c.accounted_micro_usd), 0
                        )
                    ).where(
                        _WORKSPACE_BUDGET_RESERVATIONS.c.workspace_id == workspace_id,
                        _WORKSPACE_BUDGET_RESERVATIONS.c.interval == interval,
                        _WORKSPACE_BUDGET_RESERVATIONS.c.period_start == period_start,
                    )
                ).scalar_one()
            )

    def reconcile_workspace_budget(
        self, workspace_id: str, request_id: str, actual_micro_usd: int | None
    ) -> None:
        if actual_micro_usd is None:
            return
        with self._engine.begin() as connection:
            connection.execute(
                update(_WORKSPACE_BUDGET_RESERVATIONS)
                .where(
                    _WORKSPACE_BUDGET_RESERVATIONS.c.workspace_id == workspace_id,
                    _WORKSPACE_BUDGET_RESERVATIONS.c.request_id == request_id,
                )
                .values(accounted_micro_usd=int(actual_micro_usd))
            )

    def release_workspace_budget(self, workspace_id: str, request_id: str) -> None:
        with self._engine.begin() as connection:
            connection.execute(
                delete(_WORKSPACE_BUDGET_RESERVATIONS).where(
                    _WORKSPACE_BUDGET_RESERVATIONS.c.workspace_id == workspace_id,
                    _WORKSPACE_BUDGET_RESERVATIONS.c.request_id == request_id,
                )
            )

    def list_workspace_budget_activity(
        self, workspace_id: str, *, since: datetime, limit: int = 200
    ) -> list[dict[str, Any]]:
        """Bounded budget-refusal rows for keys in one workspace (P-S3-17)."""
        keys = select(_API_KEYS.c.key_id).where(_API_KEYS.c.workspace_id == workspace_id)
        with self._engine.connect() as connection:
            rows = (
                connection.execute(
                    select(
                        _REQUEST_USAGE.c.request_id,
                        _REQUEST_USAGE.c.key_id,
                        _REQUEST_USAGE.c.created_at,
                        _REQUEST_USAGE.c.failure_category,
                        _REQUEST_USAGE.c.estimated_cost_usd,
                        _REQUEST_USAGE.c.actual_cost_usd,
                    )
                    .where(
                        _REQUEST_USAGE.c.key_id.in_(keys),
                        _REQUEST_USAGE.c.failure_category == "budget_exceeded",
                        _REQUEST_USAGE.c.created_at >= since,
                    )
                    .order_by(_REQUEST_USAGE.c.created_at.desc())
                    .limit(limit)
                )
                .mappings()
                .all()
            )
        return [dict(row) for row in rows]

    def check_and_reserve_quota(
        self,
        user_id: str,
        request_id: str,
        estimate: int,
        window_start: datetime,
        quota: int,
    ) -> bool:
        """Atomically verify allowance and reserve estimate for one request.

        Single transaction: upsert the day aggregate, lock it, deny when
        consumed + reserved + estimate exceeds the quota, otherwise bump the
        reservation and record this request. Returns True when admitted.
        A repeated call with the same ``request_id`` is a no-op success
        (already counted), so retries of the admission itself cannot
        double-charge. Non-positive estimates are rejected by the caller;
        a non-positive estimate here admits nothing and reserves nothing.
        """
        if estimate < 1 or quota < 1:
            return False
        now = datetime.now(UTC)
        with self._engine.begin() as connection:
            # Portable upsert: the savepoint keeps the outer transaction
            # alive on PostgreSQL when the row already exists (a bare failing
            # INSERT would abort it); SQLite takes the same path.
            try:
                with connection.begin_nested():
                    connection.execute(
                        insert(_QUOTA_WINDOWS).values(
                            user_id=user_id,
                            window_start=window_start,
                            reserved_tokens=0,
                            consumed_tokens=0,
                            updated_at=now,
                        )
                    )
            except IntegrityError:
                pass
            window = (
                connection.execute(
                    select(_QUOTA_WINDOWS)
                    .where(
                        _QUOTA_WINDOWS.c.user_id == user_id,
                        _QUOTA_WINDOWS.c.window_start == window_start,
                    )
                    .with_for_update()
                )
                .mappings()
                .one()
            )
            existing = connection.execute(
                select(_QUOTA_RESERVATIONS.c.status).where(
                    _QUOTA_RESERVATIONS.c.user_id == user_id,
                    _QUOTA_RESERVATIONS.c.request_id == request_id,
                )
            ).first()
            if existing is not None:
                # Same logical request admitted before: no-op success so a
                # retry of the admission itself cannot double-charge.
                return True
            if window["reserved_tokens"] + window["consumed_tokens"] + estimate > quota:
                return False
            connection.execute(
                update(_QUOTA_WINDOWS)
                .where(
                    _QUOTA_WINDOWS.c.user_id == user_id,
                    _QUOTA_WINDOWS.c.window_start == window_start,
                )
                .values(
                    reserved_tokens=_QUOTA_WINDOWS.c.reserved_tokens + estimate,
                    updated_at=now,
                )
            )
            connection.execute(
                insert(_QUOTA_RESERVATIONS).values(
                    user_id=user_id,
                    request_id=request_id,
                    window_start=window_start,
                    estimated_tokens=estimate,
                    status="reserved",
                    created_at=now,
                )
            )
            return True

    def settle_quota(
        self, user_id: str, request_id: str, actual_tokens: int | None
    ) -> None:
        """Settle one reservation exactly once (idempotent).

        With actuals, consumed grows by actuals and the estimate is released
        from reserved. Without actuals (unknown provider usage), the estimate
        moves reserved → consumed so the capacity stays conservatively held —
        never silently freed, never assumed zero.
        """
        with self._engine.begin() as connection:
            row = (
                connection.execute(
                    select(_QUOTA_RESERVATIONS).where(
                        _QUOTA_RESERVATIONS.c.user_id == user_id,
                        _QUOTA_RESERVATIONS.c.request_id == request_id,
                        _QUOTA_RESERVATIONS.c.status == "reserved",
                    )
                    .with_for_update()
                )
                .mappings()
                .first()
            )
            if row is None:
                return
            estimate = row["estimated_tokens"]
            settled = actual_tokens if actual_tokens is not None else estimate
            connection.execute(
                update(_QUOTA_WINDOWS)
                .where(
                    _QUOTA_WINDOWS.c.user_id == user_id,
                    _QUOTA_WINDOWS.c.window_start == row["window_start"],
                )
                .values(
                    reserved_tokens=_QUOTA_WINDOWS.c.reserved_tokens - estimate,
                    consumed_tokens=_QUOTA_WINDOWS.c.consumed_tokens + settled,
                    updated_at=datetime.now(UTC),
                )
            )
            connection.execute(
                update(_QUOTA_RESERVATIONS)
                .where(
                    _QUOTA_RESERVATIONS.c.user_id == user_id,
                    _QUOTA_RESERVATIONS.c.request_id == request_id,
                    _QUOTA_RESERVATIONS.c.status == "reserved",
                )
                .values(status="settled")
            )

    def release_quota(self, user_id: str, request_id: str) -> None:
        """Release a reservation that never executed (idempotent).

        Only ``reserved`` rows convert; settled rows are never touched, so a
        release racing a settle cannot erase consumed usage.
        """
        with self._engine.begin() as connection:
            row = (
                connection.execute(
                    select(_QUOTA_RESERVATIONS).where(
                        _QUOTA_RESERVATIONS.c.user_id == user_id,
                        _QUOTA_RESERVATIONS.c.request_id == request_id,
                        _QUOTA_RESERVATIONS.c.status == "reserved",
                    )
                    .with_for_update()
                )
                .mappings()
                .first()
            )
            if row is None:
                return
            connection.execute(
                update(_QUOTA_WINDOWS)
                .where(
                    _QUOTA_WINDOWS.c.user_id == user_id,
                    _QUOTA_WINDOWS.c.window_start == row["window_start"],
                )
                .values(
                    reserved_tokens=_QUOTA_WINDOWS.c.reserved_tokens - row["estimated_tokens"],
                    updated_at=datetime.now(UTC),
                )
            )
            connection.execute(
                update(_QUOTA_RESERVATIONS)
                .where(
                    _QUOTA_RESERVATIONS.c.user_id == user_id,
                    _QUOTA_RESERVATIONS.c.request_id == request_id,
                    _QUOTA_RESERVATIONS.c.status == "reserved",
                )
                .values(status="released")
            )

    def get_quota_usage(self, user_id: str, window_start: datetime) -> dict[str, int]:
        """Current reserved/consumed totals for one user-day (tests/admin)."""
        with self._engine.connect() as connection:
            row = (
                connection.execute(
                    select(
                        _QUOTA_WINDOWS.c.reserved_tokens,
                        _QUOTA_WINDOWS.c.consumed_tokens,
                    ).where(
                        _QUOTA_WINDOWS.c.user_id == user_id,
                        _QUOTA_WINDOWS.c.window_start == window_start,
                    )
                )
                .mappings()
                .first()
            )
        if row is None:
            return {"reserved_tokens": 0, "consumed_tokens": 0}
        return {
            "reserved_tokens": row["reserved_tokens"],
            "consumed_tokens": row["consumed_tokens"],
        }

    def create_usage_event(self, event: RequestUsageEvent) -> None:
        with self._engine.begin() as connection:
            connection.execute(insert(_REQUEST_USAGE).values(**_usage_values(event)))

    def append_pre_routing_feature_snapshot(
        self, request_id: str, snapshot: Mapping[str, Any]
    ) -> bool:
        with self._engine.begin() as connection:
            row = (
                connection.execute(
                    select(
                        _REQUEST_USAGE.c.final_status,
                        _REQUEST_USAGE.c.feature_schema_version,
                        _REQUEST_USAGE.c.pre_routing_features,
                    )
                    .where(_REQUEST_USAGE.c.request_id == request_id)
                    .with_for_update()
                )
                .mappings()
                .first()
            )
            if row is None or row["final_status"] is not None:
                return False
            features = list(row["pre_routing_features"] or [])
            schema_version = snapshot.get("feature_schema_version")
            validate_pre_routing_feature_snapshot(
                request_id,
                len(features) + 1,
                snapshot,
                row["feature_schema_version"],
            )
            result = connection.execute(
                update(_REQUEST_USAGE)
                .where(
                    _REQUEST_USAGE.c.request_id == request_id,
                    _REQUEST_USAGE.c.final_status.is_(None),
                )
                .values(
                    pre_routing_features=features + [dict(snapshot)],
                    feature_schema_version=schema_version,
                )
            )
            return result.rowcount == 1

    def finalize_usage_event(self, event: RequestUsageEvent) -> bool:
        validate_usage_event_finalization(event)
        values = _usage_values(event)
        values.pop("request_id")
        values.pop("key_id")
        values.pop("project_id")
        values.pop("created_at")
        with self._engine.begin() as connection:
            result = connection.execute(
                update(_REQUEST_USAGE)
                .where(
                    # Tenant-scoped: ``request_id`` is server-generated today,
                    # but a row identifier alone is not an ownership proof.
                    # Requiring the key as well means a mismatched caller
                    # finalizes nothing instead of steering a foreign row.
                    _REQUEST_USAGE.c.request_id == event.request_id,
                    _REQUEST_USAGE.c.key_id == event.key_id,
                    _REQUEST_USAGE.c.final_status.is_(None),
                )
                .values(**values)
            )
        return result.rowcount == 1

    def list_usage_events(
        self, key_id: str, *, limit: int, offset: int
    ) -> tuple[list[RequestUsageEvent], int]:
        with self._engine.connect() as connection:
            total = connection.execute(
                select(func.count())
                .select_from(_REQUEST_USAGE)
                .where(_REQUEST_USAGE.c.key_id == key_id)
            ).scalar_one()
            rows = (
                connection.execute(
                    select(_REQUEST_USAGE)
                    .where(_REQUEST_USAGE.c.key_id == key_id)
                    .order_by(
                        _REQUEST_USAGE.c.created_at.desc(), _REQUEST_USAGE.c.request_id.desc()
                    )
                    .limit(limit)
                    .offset(offset)
                )
                .mappings()
                .all()
            )
        return [_usage_from_row(row) for row in rows], int(total)

    def aggregate_daily_usage(
        self, *, start: datetime, end: datetime, timezone_name: str
    ) -> list[dict[str, Any]]:
        """Per-day ledger aggregates over the half-open UTC window.

        The definitions this query encodes are authoritative in
        ``sabiroute.monitoring.usage_series``: ``requests`` counts every
        admitted row, ``failed`` is a finalized non-2xx status, ``unfinished``
        is a NULL status, and token sums are SKIP-NULL so a day with no
        recorded usage reports ``None`` rather than ``0``.

        Days with no ledger rows are absent from the result, never zero-filled.
        """
        day = func.date(func.timezone(timezone_name, _REQUEST_USAGE.c.created_at))
        status = _REQUEST_USAGE.c.final_status
        statement = (
            select(
                day.label("day"),
                func.count().label("requests"),
                func.count().filter(status.between(200, 299)).label("succeeded"),
                func.count().filter(~status.between(200, 299)).label("failed"),
                func.count().filter(status.is_(None)).label("unfinished"),
                func.sum(_REQUEST_USAGE.c.prompt_tokens).label("prompt_tokens"),
                func.sum(_REQUEST_USAGE.c.completion_tokens).label(
                    "completion_tokens"
                ),
                func.sum(_REQUEST_USAGE.c.total_tokens).label("total_tokens"),
                func.sum(_REQUEST_USAGE.c.cached_tokens).label("cached_tokens"),
                # TE-1 (review-r1 HIGH on PR #285): row-wise — only rows
                # where both figures are known and prompt >= cached
                # contribute; a NULL total means no qualifying row that day.
                func.sum(
                    case(
                        (
                            and_(
                                _REQUEST_USAGE.c.prompt_tokens.isnot(None),
                                _REQUEST_USAGE.c.cached_tokens.isnot(None),
                                _REQUEST_USAGE.c.prompt_tokens
                                >= _REQUEST_USAGE.c.cached_tokens,
                            ),
                            _REQUEST_USAGE.c.prompt_tokens
                            - _REQUEST_USAGE.c.cached_tokens,
                        ),
                        else_=None,
                    )
                ).label("uncached_input_tokens"),
                func.count()
                .filter(_REQUEST_USAGE.c.total_tokens.isnot(None))
                .label("requests_with_token_usage"),
            )
            .where(_REQUEST_USAGE.c.created_at >= start)
            .where(_REQUEST_USAGE.c.created_at < end)
            .group_by(day)
            .order_by(day)
        )
        with self._engine.connect() as connection:
            rows = connection.execute(statement).mappings().all()
        return [
            {
                # Postgres date() → date (.isoformat); SQLite date() → str.
                "day": row["day"].isoformat()
                if hasattr(row["day"], "isoformat")
                else str(row["day"]),
                "requests": int(row["requests"]),
                "succeeded": int(row["succeeded"]),
                "failed": int(row["failed"]),
                "unfinished": int(row["unfinished"]),
                "prompt_tokens": row["prompt_tokens"],
                "completion_tokens": row["completion_tokens"],
                "total_tokens": row["total_tokens"],
                "cached_tokens": row["cached_tokens"],
                "uncached_input_tokens": row["uncached_input_tokens"],
                "requests_with_token_usage": int(row["requests_with_token_usage"]),
            }
            for row in rows
        ]

    def first_usage_recorded_at(self) -> datetime | None:
        """Timestamp of the oldest ledger row, or ``None`` on an empty ledger.

        This is the left edge every time series must state: the first day the
        ledger actually recorded, which is a fact about the deployment and not
        about the shape of the data.
        """
        with self._engine.connect() as connection:
            return connection.execute(
                select(func.min(_REQUEST_USAGE.c.created_at))
            ).scalar()

    def list_recent_usage(self, *, limit: int) -> list[RequestUsageEvent]:
        """Newest-first cross-key ledger rows, bounded to ``limit``."""
        with self._engine.connect() as connection:
            rows = (
                connection.execute(
                    select(_REQUEST_USAGE)
                    .order_by(
                        _REQUEST_USAGE.c.created_at.desc(),
                        _REQUEST_USAGE.c.request_id.desc(),
                    )
                    .limit(limit)
                )
                .mappings()
                .all()
            )
        return [_usage_from_row(row) for row in rows]

    def list_usage_events_between(
        self, *, start: datetime, end: datetime
    ) -> list[RequestUsageEvent]:
        """Cross-key ledger rows admitted in the half-open ``[start, end)``."""
        with self._engine.connect() as connection:
            rows = (
                connection.execute(
                    select(_REQUEST_USAGE)
                    .where(_REQUEST_USAGE.c.created_at >= start)
                    .where(_REQUEST_USAGE.c.created_at < end)
                    .order_by(
                        _REQUEST_USAGE.c.created_at.asc(),
                        _REQUEST_USAGE.c.request_id.asc(),
                    )
                )
                .mappings()
                .all()
            )
        return [_usage_from_row(row) for row in rows]

    def close(self) -> None:
        self._engine.dispose()


def _record_values(record: ApiKeyRecord) -> dict[str, Any]:
    return {
        "key_id": record.key_id,
        "key_hash": record.key_hash,
        "project_id": record.project_id,
        "name": record.name,
        "created_at": record.created_at,
        "revoked_at": record.revoked_at,
        "metadata_json": record.metadata or {},
        "lineage_id": record.lineage_id,
        "allowed_models": (
            list(record.allowed_models)
            if record.allowed_models is not None
            else None
        ),
        "organisation_id": record.organisation_id,
        "workspace_id": record.workspace_id,
        "owner_member_id": record.owner_member_id,
        "allowed_providers": (
            list(record.allowed_providers)
            if record.allowed_providers is not None
            else None
        ),
        "expires_at": record.expires_at,
        "last_used_at": record.last_used_at,
    }


def _usage_values(event: RequestUsageEvent) -> dict[str, Any]:
    return {
        "request_id": event.request_id,
        "key_id": event.key_id,
        "project_id": event.project_id,
        "created_at": event.created_at,
        "requested_alias": event.requested_alias,
        "final_deployment": event.final_deployment,
        "final_status": event.final_status,
        "prompt_tokens": event.prompt_tokens,
        "completion_tokens": event.completion_tokens,
        "total_tokens": event.total_tokens,
        "failure_category": event.failure_category,
        "estimated_input_tokens": event.estimated_input_tokens,
        "reserved_tokens": event.reserved_tokens,
        "estimated_cost_usd": event.estimated_cost_usd,
        "actual_cost_usd": event.actual_cost_usd,
        "routing_decisions": list(event.routing_decisions),
        "feature_schema_version": event.feature_schema_version,
        "pre_routing_features": list(event.pre_routing_features),
        "usage_source": event.usage_source,
        "cost_source": event.cost_source,
        "currency": event.currency,
        "price_version": event.price_version,
        "provider_reported_cost_usd": event.provider_reported_cost_usd,
        "memory_injected": event.memory_injected,
        "cached_tokens": event.cached_tokens,
        "cache_write_tokens": event.cache_write_tokens,
        "cache_source": event.cache_source,
    }


def _usage_from_row(row: Any) -> RequestUsageEvent:
    return RequestUsageEvent(
        request_id=row["request_id"],
        key_id=row["key_id"],
        project_id=row["project_id"],
        created_at=row["created_at"],
        requested_alias=row["requested_alias"],
        final_deployment=row["final_deployment"],
        final_status=row["final_status"],
        prompt_tokens=row["prompt_tokens"],
        completion_tokens=row["completion_tokens"],
        total_tokens=row["total_tokens"],
        failure_category=row["failure_category"],
        estimated_input_tokens=row["estimated_input_tokens"],
        reserved_tokens=row["reserved_tokens"],
        estimated_cost_usd=row["estimated_cost_usd"],
        actual_cost_usd=row["actual_cost_usd"],
        routing_decisions=tuple(row.get("routing_decisions") or ()),
        feature_schema_version=row.get("feature_schema_version"),
        pre_routing_features=tuple(row.get("pre_routing_features") or ()),
        # Legacy rows predate the column (NULL): they stay "unknown".
        # Attribution is never backfilled or invented.
        usage_source=row.get("usage_source") or "unknown",
        cost_source=row.get("cost_source") or "unknown",
        currency=row.get("currency"),
        price_version=row.get("price_version"),
        provider_reported_cost_usd=row.get("provider_reported_cost_usd"),
        memory_injected=row.get("memory_injected"),
        # TE-1: legacy rows predate the columns (NULL); they stay NULL.
        # Attribution is never backfilled or invented.
        cached_tokens=row.get("cached_tokens"),
        cache_write_tokens=row.get("cache_write_tokens"),
        cache_source=row.get("cache_source"),
    )


def _from_row(row: Any) -> ApiKeyRecord:
    return ApiKeyRecord(
        key_id=row["key_id"],
        key_hash=row["key_hash"],
        project_id=row["project_id"],
        name=row["name"],
        created_at=row["created_at"],
        revoked_at=row["revoked_at"],
        metadata=row["metadata_json"] or {},
        lineage_id=row["lineage_id"] if "lineage_id" in row else None,
        allowed_models=(
            tuple(row["allowed_models"])
            if "allowed_models" in row and row["allowed_models"] is not None
            else None
        ),
        organisation_id=row["organisation_id"] if "organisation_id" in row else None,
        workspace_id=row["workspace_id"] if "workspace_id" in row else None,
        owner_member_id=row["owner_member_id"] if "owner_member_id" in row else None,
        allowed_providers=(
            tuple(row["allowed_providers"])
            if "allowed_providers" in row and row["allowed_providers"] is not None
            else None
        ),
        expires_at=_as_utc_or_none(row["expires_at"] if "expires_at" in row else None),
        last_used_at=_as_utc_or_none(row["last_used_at"] if "last_used_at" in row else None),
    )


def _as_utc_or_none(value: datetime | None) -> datetime | None:
    """S2: SQLite returns naive datetimes; the new key timestamps are UTC."""
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)
