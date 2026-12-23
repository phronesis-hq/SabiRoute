"""S0 (WP-01, Phase 58) — account persistence store: the tenant foundation.

Organisation -> workspace -> member -> role grant, plus invitations. This module
is the only code that reads or writes the five ``sabiroute_*`` tenant tables
created by revision ``0010-s0-account-tenancy``; nothing in ``main.py``,
``gateway.py`` or any router constructs it, and there is no HTTP caller.

Accepted scope: ``docs/planning/S0_ACCOUNT_PERSISTENCE_SCOPE_SPEC.md`` (§3.3,
§5). Deliberately absent: sessions, password hashing, login/logout, invitation
token issuing or acceptance (WP-02), tenant routes or RBAC enforcement, key
tenant listing and ``allowed_providers`` (WP-03), and every money table.

Invariants enforced here rather than documented:

* ``create_organisation`` inserts the organisation and its default workspace
  in one transaction; a failure inserts neither.
* At most one default workspace per organisation (checked in the transaction
  and backed by the partial unique index ``uq_sabiroute_workspaces_one_default``).
* Slugs are stored lower-kebab; emails are stored lower-cased.
* Every lookup that names an organisation scopes by ``organisation_id``; a
  workspace id from another organisation returns ``None``.
* Role vocabulary is exactly the six accepted CR-OD-R1 roles, and a grant's
  scope kind must match its role (org scope -> ``org_*`` role, workspace scope
  -> ``workspace_*`` role). No secrets are stored by this slice.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol

from sqlalchemy import delete, insert, select, update
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError

from .store import (
    _INVITATIONS,
    _MEMBER_ROLES,
    _MEMBERS,
    _ORGANISATIONS,
 _TENANT_AUDIT,
 _TENANT_LOGIN_ATTEMPTS,
 _TENANT_SESSIONS,
    _WORKSPACES,
    _connect,
)

ORGANISATION_STATUSES: frozenset[str] = frozenset({"active", "archived"})
MEMBER_STATUSES: frozenset[str] = frozenset({"invited", "active", "disabled"})
ACCOUNT_MODES: frozenset[str] = frozenset({"byok", "aggregator", "credits"})

#: The six accepted CR-OD-R1 roles, keyed to the scope kind each may hold.
ORG_ROLES: frozenset[str] = frozenset({"org_owner", "org_admin", "org_viewer"})
WORKSPACE_ROLES: frozenset[str] = frozenset(
    {"workspace_admin", "workspace_member", "workspace_viewer"}
)
ROLE_VOCABULARY: frozenset[str] = ORG_ROLES | WORKSPACE_ROLES
ROLE_SCOPES: dict[str, str] = {
    **{role: "org" for role in ORG_ROLES},
    **{role: "workspace" for role in WORKSPACE_ROLES},
}

_SLUG_SEPARATORS = re.compile(r"[^a-z0-9]+")


class TenancyError(ValueError):
    """A refused tenancy write or lookup. Carries a stable ``kind`` only."""

    def __init__(self, kind: str, field: str | None = None) -> None:
        super().__init__(kind)
        self.kind = kind
        self.field = field


class TenancyConflictError(TenancyError):
    """A uniqueness or one-default-workspace conflict, including a race."""


def _id() -> str:
    return str(uuid.uuid4())


def _now() -> datetime:
    return datetime.now(UTC)


def normalise_slug(raw: str) -> str:
    """Lower-kebab form: lowercase, runs of non-alphanumerics become one ``-``."""
    if not isinstance(raw, str):
        raise TenancyError("invalid_slug")
    slug = _SLUG_SEPARATORS.sub("-", raw.strip().lower()).strip("-")
    if not slug or len(slug) > 64:
        raise TenancyError("invalid_slug")
    return slug


def normalise_email(raw: str) -> str:
    """Stored lower-cased; must look like an address and fit the column."""
    if not isinstance(raw, str):
        raise TenancyError("invalid_email")
    email = raw.strip().lower()
    if not email or len(email) > 254 or "@" not in email:
        raise TenancyError("invalid_email")
    local, _, domain = email.partition("@")
    if not local or not domain or domain.startswith(".") or domain.endswith("."):
        raise TenancyError("invalid_email")
    return email


def _as_utc(value: datetime) -> datetime:
    """SQLite returns naive datetimes; every stored value is UTC."""
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value


@dataclass(frozen=True, slots=True)
class Organisation:
    id: str
    name: str
    slug: str
    status: str
    created_at: datetime


@dataclass(frozen=True, slots=True)
class Workspace:
    id: str
    organisation_id: str
    name: str
    slug: str
    is_default: bool
    mode: str | None
    created_at: datetime
    archived_at: datetime | None


@dataclass(frozen=True, slots=True)
class Member:
    """``password_hash`` is carried but never set by this slice and never shown."""

    id: str
    organisation_id: str
    email: str
    status: str
    created_at: datetime
    password_hash: str | None = None

    def __repr__(self) -> str:
        return (
            f"Member(id={self.id!r}, organisation_id={self.organisation_id!r}, "
            f"email={self.email!r}, status={self.status!r}, created_at={self.created_at!r})"
        )


@dataclass(frozen=True, slots=True)
class MemberRoleGrant:
    id: str
    organisation_id: str
    member_id: str
    scope_type: str
    scope_id: str
    role: str
    created_at: datetime


@dataclass(frozen=True, slots=True)
class Invitation:
    """``token_hash`` is carried but never issued or shown by this slice."""

    id: str
    organisation_id: str
    email: str
    org_role: str | None
    workspace_ids: tuple[str, ...] | None
    expires_at: datetime | None
    accepted_at: datetime | None
    created_by_member_id: str | None
    created_at: datetime
    token_hash: str | None = None

    def __repr__(self) -> str:
        return (
            f"Invitation(id={self.id!r}, organisation_id={self.organisation_id!r}, "
            f"email={self.email!r}, org_role={self.org_role!r}, "
            f"workspace_ids={self.workspace_ids!r}, expires_at={self.expires_at!r}, "
            f"accepted_at={self.accepted_at!r}, "
            f"created_by_member_id={self.created_by_member_id!r}, "
            f"created_at={self.created_at!r})"
        )


# --- S1 (WP-02, Phase 58): sessions, login attempts, tenant audit -----------
#: CR-OD-R6: idle 12 h, absolute 7 d.
SESSION_IDLE_SECONDS: int = 12 * 3600
SESSION_ABSOLUTE_SECONDS: int = 7 * 24 * 3600
#: P-S1-13: refresh last_seen at most once per 60 s.
SESSION_TOUCH_SECONDS: int = 60
#: CR-OD-R7: 5 failures within 15 minutes locks for 15 minutes.
LOGIN_MAX_FAILURES: int = 5
LOGIN_WINDOW_SECONDS: int = 15 * 60
#: CR-OD-R7: invitations live 72 h.
INVITATION_TTL_SECONDS: int = 72 * 3600
#: Closed vocabulary of tenant audit actions (S1 spec 5.6).
AUDIT_ACTIONS: frozenset[str] = frozenset(
    {
        "invitation.issued",
        "invitation.accepted",
        "invitation.revoked",
        "member.role_changed",
        "member.status_changed",
        "member.removed",
        "org.updated",
        "workspace.created",
        "workspace.updated",
        "workspace.archived",
        "workspace.role_changed",
        "workspace.role_removed",
        "session.revoked",
        "auth.login",
        "auth.logout",
        # S2 (WP-03, P-S2-18): tenant-session key writes.
        "key.created",
        "key.rotated",
        "key.revoked",
        "key.budget_updated",
        "key.rate_limit_updated",
        # S3 (WP-04, P-S3-15): workspace budget/settings writes.
        "workspace.budget_updated",
        "workspace.settings_updated",
        # S4a (WP-05, P-S4A-20): wallet writes/verify.
        "wallet.checkout_intent_created",
        "wallet.adjustment_recorded",
        "wallet.verify_attempted",
    }
)


class AuthError(TenancyError):
    """A refused authentication step with a stable kind (e.g. locked)."""


@dataclass(frozen=True, slots=True)
class Session:
    """A login session. token_hash is never shown in repr."""

    id: str
    organisation_id: str
    member_id: str
    created_at: datetime
    last_seen_at: datetime
    expires_at: datetime
    idle_expires_at: datetime
    revoked_at: datetime | None = None
    ip_hash: str | None = None
    user_agent_hash: str | None = None
    token_hash: str | None = None

    def __repr__(self) -> str:
        return (
            f"Session(id={self.id!r}, organisation_id={self.organisation_id!r}, "
            f"member_id={self.member_id!r}, created_at={self.created_at!r}, "
            f"last_seen_at={self.last_seen_at!r}, expires_at={self.expires_at!r}, "
            f"idle_expires_at={self.idle_expires_at!r}, revoked_at={self.revoked_at!r})"
        )


@dataclass(frozen=True, slots=True)
class TenantAuditRow:
    id: str
    organisation_id: str
    workspace_id: str | None
    actor_member_id: str | None
    action: str
    target_type: str | None
    target_id: str | None
    request_id: str | None
    created_at: datetime


@dataclass(frozen=True, slots=True)
class LoginAttemptState:
    failure_count: int
    window_start: datetime
    last_failure_at: datetime
    locked_until: datetime | None


def _session_from_row(row: Any) -> Session:
    return Session(
        id=row.id,
        organisation_id=row.organisation_id,
        member_id=row.member_id,
        created_at=_as_utc(row.created_at),
        last_seen_at=_as_utc(row.last_seen_at),
        expires_at=_as_utc(row.expires_at),
        idle_expires_at=_as_utc(row.idle_expires_at),
        revoked_at=_as_utc(row.revoked_at) if row.revoked_at is not None else None,
        ip_hash=row.ip_hash,
        user_agent_hash=row.user_agent_hash,
        token_hash=row.token_hash,
    )


def _audit_from_row(row: Any) -> TenantAuditRow:
    return TenantAuditRow(
        id=row.id,
        organisation_id=row.organisation_id,
        workspace_id=row.workspace_id,
        actor_member_id=row.actor_member_id,
        action=row.action,
        target_type=row.target_type,
        target_id=row.target_id,
        request_id=row.request_id,
        created_at=_as_utc(row.created_at),
    )


def _organisation_from_row(row: Any) -> Organisation:
    return Organisation(
        id=row.id,
        name=row.name,
        slug=row.slug,
        status=row.status,
        created_at=_as_utc(row.created_at),
    )


def _workspace_from_row(row: Any) -> Workspace:
    return Workspace(
        id=row.id,
        organisation_id=row.organisation_id,
        name=row.name,
        slug=row.slug,
        is_default=bool(row.is_default),
        mode=row.mode,
        created_at=_as_utc(row.created_at),
        archived_at=_as_utc(row.archived_at) if row.archived_at is not None else None,
    )


def _member_from_row(row: Any) -> Member:
    return Member(
        id=row.id,
        organisation_id=row.organisation_id,
        email=row.email,
        status=row.status,
        created_at=_as_utc(row.created_at),
        password_hash=row.password_hash,
    )


def _grant_from_row(row: Any) -> MemberRoleGrant:
    return MemberRoleGrant(
        id=row.id,
        organisation_id=row.organisation_id,
        member_id=row.member_id,
        scope_type=row.scope_type,
        scope_id=row.scope_id,
        role=row.role,
        created_at=_as_utc(row.created_at),
    )


def _invitation_from_row(row: Any) -> Invitation:
    ids = row.workspace_ids
    return Invitation(
        id=row.id,
        organisation_id=row.organisation_id,
        email=row.email,
        org_role=row.org_role,
        workspace_ids=tuple(ids) if isinstance(ids, list) else None,
        expires_at=_as_utc(row.expires_at) if row.expires_at is not None else None,
        accepted_at=_as_utc(row.accepted_at) if row.accepted_at is not None else None,
        created_by_member_id=row.created_by_member_id,
        created_at=_as_utc(row.created_at),
        token_hash=row.token_hash,
    )


class TenancyStore(Protocol):
    """The tenant-foundation operations this slice proves (S0 spec §3.3)."""

    def create_organisation(
        self, name: str, slug: str, *, now: datetime | None = None
    ) -> tuple[Organisation, Workspace]: ...

    def get_organisation(self, organisation_id: str) -> Organisation | None: ...

    def create_workspace(
        self,
        organisation_id: str,
        name: str,
        slug: str,
        *,
        mode: str | None = None,
        now: datetime | None = None,
    ) -> Workspace: ...

    def get_workspace(self, organisation_id: str, workspace_id: str) -> Workspace | None: ...

    def list_workspaces(self, organisation_id: str) -> list[Workspace]: ...

    def create_member(
        self, organisation_id: str, email: str, *, now: datetime | None = None
    ) -> Member: ...

    def get_member_by_email(self, organisation_id: str, email: str) -> Member | None: ...

    def grant_role(
        self,
        organisation_id: str,
        member_id: str,
        role: str,
        *,
        scope_id: str | None = None,
        now: datetime | None = None,
    ) -> MemberRoleGrant: ...

    def list_roles(self, member_id: str) -> list[MemberRoleGrant]: ...

    def create_invitation(
        self,
        organisation_id: str,
        email: str,
        *,
        org_role: str | None = None,
        workspace_ids: list[str] | None = None,
        expires_at: datetime | None = None,
        created_by_member_id: str | None = None,
        now: datetime | None = None,
    ) -> Invitation: ...

    def list_invitations(self, organisation_id: str) -> list[Invitation]: ...

    def delete_member(self, organisation_id: str, member_id: str) -> bool: ...

    def delete_organisation(self, organisation_id: str) -> bool: ...


class SqlTenancyStore:
    """SQLAlchemy implementation of :class:`TenancyStore` on a caller's engine.

    Works on SQLite (tests) and PostgreSQL. The engine is owned by the caller;
    this class never creates tables and never opens a connection at import.
    """

    def __init__(self, engine: Engine) -> None:
        self._engine = engine
        # SQLite does not enforce foreign keys (so ON DELETE CASCADE never
        # fires) unless the pragma is switched on for each connection. Applied
        # here because this store is the only code that deletes through these
        # tables; PostgreSQL enforces the same constraints natively.
        if getattr(getattr(engine, "dialect", None), "name", None) == "sqlite":
            from sqlalchemy import event

            @event.listens_for(engine, "connect")
            def _sqlite_foreign_keys(dbapi_connection: Any, _record: Any) -> None:
                cursor = dbapi_connection.cursor()
                cursor.execute("PRAGMA foreign_keys=ON")
                cursor.close()

            # An in-memory SQLite pool (StaticPool) may hand out a connection
            # that was opened before the listener was attached; switch the
            # pragma on once for that connection as well.
            with self._engine.connect() as _priming:
                _priming.exec_driver_sql("PRAGMA foreign_keys=ON")
                _priming.commit()

    # -- organisations ----------------------------------------------------

    def create_organisation(
        self, name: str, slug: str, *, now: datetime | None = None
    ) -> tuple[Organisation, Workspace]:
        """Insert the organisation and its default workspace in one transaction."""
        if not isinstance(name, str) or not name.strip() or len(name) > 128:
            raise TenancyError("invalid_name", "name")
        org_slug = normalise_slug(slug)
        created = now or _now()
        org_id = _id()
        workspace_id = _id()
        try:
            with self._engine.begin() as connection:
                connection.execute(
                    insert(_ORGANISATIONS).values(
                        id=org_id,
                        name=name.strip(),
                        slug=org_slug,
                        status="active",
                        created_at=created,
                    )
                )
                connection.execute(
                    insert(_WORKSPACES).values(
                        id=workspace_id,
                        organisation_id=org_id,
                        name="default",
                        slug="default",
                        is_default=True,
                        mode=None,
                        created_at=created,
                        archived_at=None,
                    )
                )
        except IntegrityError as exc:
            raise TenancyConflictError("organisation_slug_taken", "slug") from exc
        organisation = self.get_organisation(org_id)
        workspace = self.get_workspace(org_id, workspace_id)
        if organisation is None or workspace is None:  # pragma: no cover - invariant
            raise TenancyError("organisation_not_visible")
        return organisation, workspace

    def get_organisation(self, organisation_id: str) -> Organisation | None:
        with self._engine.begin() as connection:
            row = connection.execute(
                select(_ORGANISATIONS).where(_ORGANISATIONS.c.id == organisation_id)
            ).first()
        return _organisation_from_row(row) if row is not None else None

    def delete_organisation(self, organisation_id: str) -> bool:
        """Refuse while workspaces or members exist (RESTRICT); True when deleted."""
        with self._engine.begin() as connection:
            children = connection.execute(
                select(_WORKSPACES.c.id).where(_WORKSPACES.c.organisation_id == organisation_id)
            ).first()
            members = connection.execute(
                select(_MEMBERS.c.id).where(_MEMBERS.c.organisation_id == organisation_id)
            ).first()
            if children is not None or members is not None:
                raise TenancyError("organisation_not_empty")
            result = connection.execute(
                delete(_ORGANISATIONS).where(_ORGANISATIONS.c.id == organisation_id)
            )
            return bool(result.rowcount)

    # -- workspaces -------------------------------------------------------

    def create_workspace(
        self,
        organisation_id: str,
        name: str,
        slug: str,
        *,
        mode: str | None = None,
        now: datetime | None = None,
    ) -> Workspace:
        """Create a non-default workspace; one default per org is invariant."""
        if mode is not None and mode not in ACCOUNT_MODES:
            raise TenancyError("invalid_mode", "mode")
        if not isinstance(name, str) or not name.strip() or len(name) > 128:
            raise TenancyError("invalid_name", "name")
        workspace_slug = normalise_slug(slug)
        created = now or _now()
        workspace_id = _id()
        try:
            with self._engine.begin() as connection:
                organisation = connection.execute(
                    select(_ORGANISATIONS.c.id).where(_ORGANISATIONS.c.id == organisation_id)
                ).first()
                if organisation is None:
                    raise TenancyError("organisation_not_found", "organisation_id")
                connection.execute(
                    insert(_WORKSPACES).values(
                        id=workspace_id,
                        organisation_id=organisation_id,
                        name=name.strip(),
                        slug=workspace_slug,
                        is_default=False,
                        mode=mode,
                        created_at=created,
                        archived_at=None,
                    )
                )
        except IntegrityError as exc:
            raise TenancyConflictError("workspace_slug_taken", "slug") from exc
        workspace = self.get_workspace(organisation_id, workspace_id)
        if workspace is None:  # pragma: no cover - invariant
            raise TenancyError("workspace_not_visible")
        return workspace

    def get_workspace(self, organisation_id: str, workspace_id: str) -> Workspace | None:
        """Return the workspace only when it belongs to ``organisation_id``."""
        with self._engine.begin() as connection:
            row = connection.execute(
                select(_WORKSPACES).where(
                    _WORKSPACES.c.id == workspace_id,
                    _WORKSPACES.c.organisation_id == organisation_id,
                )
            ).first()
        return _workspace_from_row(row) if row is not None else None

    def list_workspaces(self, organisation_id: str) -> list[Workspace]:
        with self._engine.begin() as connection:
            rows = connection.execute(
                select(_WORKSPACES)
                .where(_WORKSPACES.c.organisation_id == organisation_id)
                .order_by(_WORKSPACES.c.created_at, _WORKSPACES.c.id)
            ).all()
        return [_workspace_from_row(row) for row in rows]

    # -- members ----------------------------------------------------------

    def create_member(
        self, organisation_id: str, email: str, *, now: datetime | None = None
    ) -> Member:
        normalised = normalise_email(email)
        created = now or _now()
        member_id = _id()
        try:
            with self._engine.begin() as connection:
                organisation = connection.execute(
                    select(_ORGANISATIONS.c.id).where(_ORGANISATIONS.c.id == organisation_id)
                ).first()
                if organisation is None:
                    raise TenancyError("organisation_not_found", "organisation_id")
                connection.execute(
                    insert(_MEMBERS).values(
                        id=member_id,
                        organisation_id=organisation_id,
                        email=normalised,
                        password_hash=None,
                        status="invited",
                        created_at=created,
                    )
                )
        except IntegrityError as exc:
            raise TenancyConflictError("member_email_taken", "email") from exc
        member = self.get_member_by_email(organisation_id, normalised)
        if member is None:  # pragma: no cover - invariant
            raise TenancyError("member_not_visible")
        return member

    def get_member_by_email(self, organisation_id: str, email: str) -> Member | None:
        normalised = normalise_email(email)
        with self._engine.begin() as connection:
            row = connection.execute(
                select(_MEMBERS).where(
                    _MEMBERS.c.organisation_id == organisation_id,
                    _MEMBERS.c.email == normalised,
                )
            ).first()
        return _member_from_row(row) if row is not None else None

    def delete_member(self, organisation_id: str, member_id: str) -> bool:
        """Delete a member; its role rows cascade (only those). True when deleted."""
        with self._engine.begin() as connection:
            result = connection.execute(
                delete(_MEMBERS).where(
                    _MEMBERS.c.id == member_id,
                    _MEMBERS.c.organisation_id == organisation_id,
                )
            )
            return bool(result.rowcount)

    # -- roles ------------------------------------------------------------

    def grant_role(
        self,
        organisation_id: str,
        member_id: str,
        role: str,
        *,
        scope_id: str | None = None,
        now: datetime | None = None,
    ) -> MemberRoleGrant:
        """Grant one of the six CR-OD-R1 roles at its matching scope kind.

        Org-scoped roles use ``scope_id == organisation_id``. Workspace-scoped
        roles need a workspace that belongs to the same organisation.
        """
        if role not in ROLE_VOCABULARY:
            raise TenancyError("unknown_role", "role")
        scope_type = ROLE_SCOPES[role]
        if scope_type == "org":
            if scope_id is not None and scope_id != organisation_id:
                raise TenancyError("scope_mismatch", "scope_id")
            resolved_scope = organisation_id
        else:
            if scope_id is None:
                raise TenancyError("workspace_scope_required", "scope_id")
            resolved_scope = scope_id
        created = now or _now()
        grant_id = _id()
        try:
            with self._engine.begin() as connection:
                member = connection.execute(
                    select(_MEMBERS.c.id).where(
                        _MEMBERS.c.id == member_id,
                        _MEMBERS.c.organisation_id == organisation_id,
                    )
                ).first()
                if member is None:
                    raise TenancyError("member_not_in_organisation", "member_id")
                if scope_type == "workspace":
                    workspace = connection.execute(
                        select(_WORKSPACES.c.id).where(
                            _WORKSPACES.c.id == resolved_scope,
                            _WORKSPACES.c.organisation_id == organisation_id,
                        )
                    ).first()
                    if workspace is None:
                        raise TenancyError("workspace_not_in_organisation", "scope_id")
                connection.execute(
                    insert(_MEMBER_ROLES).values(
                        id=grant_id,
                        organisation_id=organisation_id,
                        member_id=member_id,
                        scope_type=scope_type,
                        scope_id=resolved_scope,
                        role=role,
                        created_at=created,
                    )
                )
        except IntegrityError as exc:
            raise TenancyConflictError("role_already_granted", "role") from exc
        with self._engine.begin() as connection:
            row = connection.execute(
                select(_MEMBER_ROLES).where(_MEMBER_ROLES.c.id == grant_id)
            ).first()
        if row is None:  # pragma: no cover - invariant
            raise TenancyError("grant_not_visible")
        return _grant_from_row(row)

    def list_roles(self, member_id: str) -> list[MemberRoleGrant]:
        with self._engine.begin() as connection:
            rows = connection.execute(
                select(_MEMBER_ROLES)
                .where(_MEMBER_ROLES.c.member_id == member_id)
                .order_by(_MEMBER_ROLES.c.created_at, _MEMBER_ROLES.c.id)
            ).all()
        return [_grant_from_row(row) for row in rows]

    # -- invitations ------------------------------------------------------

    def create_invitation(
        self,
        organisation_id: str,
        email: str,
        *,
        org_role: str | None = None,
        workspace_ids: list[str] | None = None,
        expires_at: datetime | None = None,
        created_by_member_id: str | None = None,
        now: datetime | None = None,
    ) -> Invitation:
        """Record an invitation; no token is issued and ``token_hash`` stays NULL."""
        normalised = normalise_email(email)
        if org_role is not None and (org_role not in ORG_ROLES or org_role == "org_owner"):
            raise TenancyError("invalid_org_role", "org_role")
        workspace_list = list(workspace_ids) if workspace_ids is not None else None
        created = now or _now()
        invitation_id = _id()
        with self._engine.begin() as connection:
            organisation = connection.execute(
                select(_ORGANISATIONS.c.id).where(_ORGANISATIONS.c.id == organisation_id)
            ).first()
            if organisation is None:
                raise TenancyError("organisation_not_found", "organisation_id")
            for workspace_id in workspace_list or ():
                workspace = connection.execute(
                    select(_WORKSPACES.c.id).where(
                        _WORKSPACES.c.id == workspace_id,
                        _WORKSPACES.c.organisation_id == organisation_id,
                    )
                ).first()
                if workspace is None:
                    raise TenancyError("workspace_not_in_organisation", "workspace_ids")
            connection.execute(
                insert(_INVITATIONS).values(
                    id=invitation_id,
                    organisation_id=organisation_id,
                    email=normalised,
                    org_role=org_role,
                    workspace_ids=workspace_list,
                    token_hash=None,
                    expires_at=expires_at,
                    accepted_at=None,
                    created_by_member_id=created_by_member_id,
                    created_at=created,
                )
            )
            row = connection.execute(
                select(_INVITATIONS).where(_INVITATIONS.c.id == invitation_id)
            ).first()
        if row is None:  # pragma: no cover - invariant
            raise TenancyError("invitation_not_visible")
        return _invitation_from_row(row)

    def list_invitations(self, organisation_id: str) -> list[Invitation]:
        with self._engine.begin() as connection:
            rows = connection.execute(
                select(_INVITATIONS)
                .where(_INVITATIONS.c.organisation_id == organisation_id)
                .order_by(_INVITATIONS.c.created_at, _INVITATIONS.c.id)
            ).all()
        return [_invitation_from_row(row) for row in rows]


    # -- S1 (WP-02, Phase 58): members by email, org/workspace edits -------

    def list_members_by_email(self, email: str) -> list[Member]:
        """Every member row with this email across organisations (P-S1-08)."""
        normalised = normalise_email(email)
        with self._engine.begin() as connection:
            rows = connection.execute(
                select(_MEMBERS)
                .where(_MEMBERS.c.email == normalised)
                .order_by(_MEMBERS.c.created_at, _MEMBERS.c.id)
            ).all()
        return [_member_from_row(row) for row in rows]

    def get_member(self, organisation_id: str, member_id: str) -> Member | None:
        """Tenant-scoped member lookup; another organisation's id -> None."""
        with self._engine.begin() as connection:
            row = connection.execute(
                select(_MEMBERS).where(
                    _MEMBERS.c.id == member_id,
                    _MEMBERS.c.organisation_id == organisation_id,
                )
            ).first()
        return _member_from_row(row) if row is not None else None

    def list_members(self, organisation_id: str) -> list[Member]:
        with self._engine.begin() as connection:
            rows = connection.execute(
                select(_MEMBERS)
                .where(_MEMBERS.c.organisation_id == organisation_id)
                .order_by(_MEMBERS.c.created_at, _MEMBERS.c.id)
            ).all()
        return [_member_from_row(row) for row in rows]

    def list_roles_for_organisation(self, organisation_id: str) -> list[MemberRoleGrant]:
        with self._engine.begin() as connection:
            rows = connection.execute(
                select(_MEMBER_ROLES)
                .where(_MEMBER_ROLES.c.organisation_id == organisation_id)
                .order_by(_MEMBER_ROLES.c.created_at, _MEMBER_ROLES.c.id)
            ).all()
        return [_grant_from_row(row) for row in rows]

    def count_org_owners(self, organisation_id: str) -> int:
        with self._engine.begin() as connection:
            rows = connection.execute(
                select(_MEMBER_ROLES.c.member_id).where(
                    _MEMBER_ROLES.c.organisation_id == organisation_id,
                    _MEMBER_ROLES.c.role == "org_owner",
                )
            ).all()
        return len({row.member_id for row in rows})

    def set_member_password(
        self, organisation_id: str, member_id: str, password_hash: str | None
    ) -> bool:
        with self._engine.begin() as connection:
            result = connection.execute(
                update(_MEMBERS)
                .where(
                    _MEMBERS.c.id == member_id,
                    _MEMBERS.c.organisation_id == organisation_id,
                )
                .values(password_hash=password_hash)
            )
            return bool(result.rowcount)

    def update_member_status(self, organisation_id: str, member_id: str, status: str) -> bool:
        if status not in MEMBER_STATUSES:
            raise TenancyError("invalid_status", "status")
        with self._engine.begin() as connection:
            result = connection.execute(
                update(_MEMBERS)
                .where(
                    _MEMBERS.c.id == member_id,
                    _MEMBERS.c.organisation_id == organisation_id,
                )
                .values(status=status)
            )
            return bool(result.rowcount)

    def update_organisation_name(self, organisation_id: str, name: str) -> bool:
        if not isinstance(name, str) or not name.strip() or len(name) > 128:
            raise TenancyError("invalid_name", "name")
        with self._engine.begin() as connection:
            result = connection.execute(
                update(_ORGANISATIONS)
                .where(_ORGANISATIONS.c.id == organisation_id)
                .values(name=name.strip())
            )
            return bool(result.rowcount)

    def update_workspace_name(self, organisation_id: str, workspace_id: str, name: str) -> bool:
        if not isinstance(name, str) or not name.strip() or len(name) > 128:
            raise TenancyError("invalid_name", "name")
        with self._engine.begin() as connection:
            result = connection.execute(
                update(_WORKSPACES)
                .where(
                    _WORKSPACES.c.id == workspace_id,
                    _WORKSPACES.c.organisation_id == organisation_id,
                )
                .values(name=name.strip())
            )
            return bool(result.rowcount)

    def archive_workspace(
        self, organisation_id: str, workspace_id: str, *, now: datetime | None = None
    ) -> Workspace | None:
        """Mark a non-default workspace archived; None when not visible; 409 default."""
        with self._engine.begin() as connection:
            row = connection.execute(
                select(_WORKSPACES).where(
                    _WORKSPACES.c.id == workspace_id,
                    _WORKSPACES.c.organisation_id == organisation_id,
                )
            ).first()
            if row is None:
                return None
            if bool(row.is_default):
                raise TenancyConflictError("default_workspace", "workspace_id")
            if row.archived_at is None:
                connection.execute(
                    update(_WORKSPACES)
                    .where(_WORKSPACES.c.id == workspace_id)
                    .values(archived_at=now or _now())
                )
        return self.get_workspace(organisation_id, workspace_id)

    def list_workspace_grants(
        self, organisation_id: str, workspace_id: str
    ) -> list[MemberRoleGrant]:
        with self._engine.begin() as connection:
            rows = connection.execute(
                select(_MEMBER_ROLES)
                .where(
                    _MEMBER_ROLES.c.organisation_id == organisation_id,
                    _MEMBER_ROLES.c.scope_type == "workspace",
                    _MEMBER_ROLES.c.scope_id == workspace_id,
                )
                .order_by(_MEMBER_ROLES.c.created_at, _MEMBER_ROLES.c.id)
            ).all()
        return [_grant_from_row(row) for row in rows]

    def revoke_workspace_role(
        self, organisation_id: str, member_id: str, workspace_id: str, role: str
    ) -> bool:
        with self._engine.begin() as connection:
            result = connection.execute(
                delete(_MEMBER_ROLES).where(
                    _MEMBER_ROLES.c.organisation_id == organisation_id,
                    _MEMBER_ROLES.c.member_id == member_id,
                    _MEMBER_ROLES.c.scope_type == "workspace",
                    _MEMBER_ROLES.c.scope_id == workspace_id,
                    _MEMBER_ROLES.c.role == role,
                )
            )
            return bool(result.rowcount)

    def get_organisation_by_slug(self, slug: str) -> Organisation | None:
        """Lookup by normalised slug (P-S1-08 login disambiguation)."""
        try:
            normalised = normalise_slug(slug)
        except TenancyError:
            return None
        with self._engine.begin() as connection:
            row = connection.execute(
                select(_ORGANISATIONS).where(_ORGANISATIONS.c.slug == normalised)
            ).first()
        return _organisation_from_row(row) if row is not None else None

    def revoke_org_role(self, organisation_id: str, member_id: str, role: str) -> bool:
        with self._engine.begin() as connection:
            result = connection.execute(
                delete(_MEMBER_ROLES).where(
                    _MEMBER_ROLES.c.organisation_id == organisation_id,
                    _MEMBER_ROLES.c.member_id == member_id,
                    _MEMBER_ROLES.c.scope_type == "org",
                    _MEMBER_ROLES.c.role == role,
                )
            )
            return bool(result.rowcount)

    # -- S1: sessions -------------------------------------------------------

    def start_session(
        self,
        organisation_id: str,
        member_id: str,
        token_hash: str,
        *,
        ip_hash: str | None = None,
        user_agent_hash: str | None = None,
        now: datetime | None = None,
    ) -> Session:
        """Create a session; only the token hash is stored."""
        created = now or _now()
        session_id = _id()
        absolute = created + _td(SESSION_ABSOLUTE_SECONDS)
        idle = min(created + _td(SESSION_IDLE_SECONDS), absolute)
        with self._engine.begin() as connection:
            connection.execute(
                insert(_TENANT_SESSIONS).values(
                    id=session_id,
                    member_id=member_id,
                    organisation_id=organisation_id,
                    token_hash=token_hash,
                    created_at=created,
                    last_seen_at=created,
                    expires_at=absolute,
                    idle_expires_at=idle,
                    revoked_at=None,
                    ip_hash=ip_hash,
                    user_agent_hash=user_agent_hash,
                )
            )
            row = connection.execute(
                select(_TENANT_SESSIONS).where(_TENANT_SESSIONS.c.id == session_id)
            ).first()
        if row is None:  # pragma: no cover - invariant
            raise TenancyError("session_not_visible")
        return _session_from_row(row)

    def get_session_by_token_hash(self, token_hash: str) -> Session | None:
        with self._engine.begin() as connection:
            row = connection.execute(
                select(_TENANT_SESSIONS).where(_TENANT_SESSIONS.c.token_hash == token_hash)
            ).first()
        return _session_from_row(row) if row is not None else None

    def touch_session(self, session_id: str, *, now: datetime | None = None) -> bool:
        """Refresh last_seen/idle when live and 60 s elapsed; revoked rows never."""
        moment = now or _now()
        with self._engine.begin() as connection:
            row = connection.execute(
                select(_TENANT_SESSIONS).where(_TENANT_SESSIONS.c.id == session_id)
            ).first()
            if row is None or row.revoked_at is not None:
                return False
            if (moment - _as_utc(row.last_seen_at)).total_seconds() < SESSION_TOUCH_SECONDS:
                return False
            idle = min(moment + _td(SESSION_IDLE_SECONDS), _as_utc(row.expires_at))
            result = connection.execute(
                update(_TENANT_SESSIONS)
                .where(
                    _TENANT_SESSIONS.c.id == session_id,
                    _TENANT_SESSIONS.c.revoked_at.is_(None),
                )
                .values(last_seen_at=moment, idle_expires_at=idle)
            )
            return bool(result.rowcount)

    def revoke_session(
        self,
        organisation_id: str,
        member_id: str,
        session_id: str,
        *,
        now: datetime | None = None,
    ) -> bool:
        """Revoke one session owned by (organisation, member); True when revoked."""
        with self._engine.begin() as connection:
            result = connection.execute(
                update(_TENANT_SESSIONS)
                .where(
                    _TENANT_SESSIONS.c.id == session_id,
                    _TENANT_SESSIONS.c.organisation_id == organisation_id,
                    _TENANT_SESSIONS.c.member_id == member_id,
                    _TENANT_SESSIONS.c.revoked_at.is_(None),
                )
                .values(revoked_at=now or _now())
            )
            return bool(result.rowcount)

    def revoke_member_sessions(
        self, organisation_id: str, member_id: str, *, now: datetime | None = None
    ) -> int:
        """Revoke every live session of a member (CR-OD-R6 rotation)."""
        with self._engine.begin() as connection:
            result = connection.execute(
                update(_TENANT_SESSIONS)
                .where(
                    _TENANT_SESSIONS.c.organisation_id == organisation_id,
                    _TENANT_SESSIONS.c.member_id == member_id,
                    _TENANT_SESSIONS.c.revoked_at.is_(None),
                )
                .values(revoked_at=now or _now())
            )
            return int(result.rowcount or 0)

    def list_member_sessions(self, organisation_id: str, member_id: str) -> list[Session]:
        with self._engine.begin() as connection:
            rows = connection.execute(
                select(_TENANT_SESSIONS)
                .where(
                    _TENANT_SESSIONS.c.organisation_id == organisation_id,
                    _TENANT_SESSIONS.c.member_id == member_id,
                )
                .order_by(_TENANT_SESSIONS.c.created_at, _TENANT_SESSIONS.c.id)
            ).all()
        return [_session_from_row(row) for row in rows]

    # -- S1: login attempts (CR-OD-R7) ---------------------------------------

    def login_locked(self, key_hash: str, *, now: datetime | None = None) -> datetime | None:
        """Return locked_until when the key is currently locked."""
        moment = now or _now()
        with self._engine.begin() as connection:
            row = connection.execute(
                select(_TENANT_LOGIN_ATTEMPTS).where(_TENANT_LOGIN_ATTEMPTS.c.key_hash == key_hash)
            ).first()
        if row is None or row.locked_until is None:
            return None
        locked_until = _as_utc(row.locked_until)
        return locked_until if locked_until > moment else None

    def record_login_failure(
        self, key_hash: str, *, now: datetime | None = None
    ) -> LoginAttemptState:
        """Count a failure; the 5th within 15 minutes locks for 15 minutes."""
        moment = now or _now()
        window_start = moment
        locked_until: datetime | None = None
        count = 1
        with self._engine.begin() as connection:
            row = connection.execute(
                select(_TENANT_LOGIN_ATTEMPTS).where(_TENANT_LOGIN_ATTEMPTS.c.key_hash == key_hash)
            ).first()
            if row is None:
                connection.execute(
                    insert(_TENANT_LOGIN_ATTEMPTS).values(
                        key_hash=key_hash,
                        failure_count=count,
                        window_start=window_start,
                        last_failure_at=moment,
                        locked_until=None,
                    )
                )
            else:
                prior_start = _as_utc(row.window_start)
                if (moment - prior_start).total_seconds() > LOGIN_WINDOW_SECONDS:
                    count = 1
                    locked_until = None
                else:
                    count = int(row.failure_count) + 1
                    window_start = prior_start
                    locked_until = _as_utc(row.locked_until) if row.locked_until else None
                if count >= LOGIN_MAX_FAILURES:
                    locked_until = moment + _td(LOGIN_WINDOW_SECONDS)
                connection.execute(
                    update(_TENANT_LOGIN_ATTEMPTS)
                    .where(_TENANT_LOGIN_ATTEMPTS.c.key_hash == key_hash)
                    .values(
                        failure_count=count,
                        window_start=window_start,
                        last_failure_at=moment,
                        locked_until=locked_until,
                    )
                )
        return LoginAttemptState(
            failure_count=count,
            window_start=window_start,
            last_failure_at=moment,
            locked_until=locked_until,
        )

    def clear_login_failures(self, key_hash: str) -> int:
        """Clear a key's counter; returns the count that was cleared."""
        with self._engine.begin() as connection:
            row = connection.execute(
                select(_TENANT_LOGIN_ATTEMPTS).where(_TENANT_LOGIN_ATTEMPTS.c.key_hash == key_hash)
            ).first()
            if row is None:
                return 0
            cleared = int(row.failure_count)
            connection.execute(
                delete(_TENANT_LOGIN_ATTEMPTS).where(
                    _TENANT_LOGIN_ATTEMPTS.c.key_hash == key_hash
                )
            )
        return cleared

    # -- S1: invitations -------------------------------------------------------

    def get_invitation(self, organisation_id: str, invitation_id: str) -> Invitation | None:
        with self._engine.begin() as connection:
            row = connection.execute(
                select(_INVITATIONS).where(
                    _INVITATIONS.c.id == invitation_id,
                    _INVITATIONS.c.organisation_id == organisation_id,
                )
            ).first()
        return _invitation_from_row(row) if row is not None else None

    def open_invitation_for_email(self, organisation_id: str, email: str) -> Invitation | None:
        """An invitation that is neither accepted nor revoked (expiry ignored)."""
        normalised = normalise_email(email)
        with self._engine.begin() as connection:
            rows = connection.execute(
                select(_INVITATIONS)
                .where(
                    _INVITATIONS.c.organisation_id == organisation_id,
                    _INVITATIONS.c.email == normalised,
                    _INVITATIONS.c.token_hash.is_not(None),
                    _INVITATIONS.c.accepted_at.is_(None),
                )
                .order_by(_INVITATIONS.c.created_at, _INVITATIONS.c.id)
            ).all()
        return _invitation_from_row(rows[0]) if rows else None

    def get_invitation_by_token_hash(self, token_hash: str) -> Invitation | None:
        with self._engine.begin() as connection:
            row = connection.execute(
                select(_INVITATIONS).where(_INVITATIONS.c.token_hash == token_hash)
            ).first()
        return _invitation_from_row(row) if row is not None else None

    def issue_invitation_token(
        self, organisation_id: str, invitation_id: str, token_hash: str
    ) -> bool:
        with self._engine.begin() as connection:
            result = connection.execute(
                update(_INVITATIONS)
                .where(
                    _INVITATIONS.c.id == invitation_id,
                    _INVITATIONS.c.organisation_id == organisation_id,
                    _INVITATIONS.c.token_hash.is_(None),
                )
                .values(token_hash=token_hash)
            )
            return bool(result.rowcount)

    def revoke_invitation(self, organisation_id: str, invitation_id: str) -> bool:
        """Clear the token digest (row kept as revoked). False if used/unknown/revoked."""
        with self._engine.begin() as connection:
            result = connection.execute(
                update(_INVITATIONS)
                .where(
                    _INVITATIONS.c.id == invitation_id,
                    _INVITATIONS.c.organisation_id == organisation_id,
                    _INVITATIONS.c.accepted_at.is_(None),
                    _INVITATIONS.c.token_hash.is_not(None),
                )
                .values(token_hash=None)
            )
            return bool(result.rowcount)

    def mark_invitation_accepted(
        self, organisation_id: str, invitation_id: str, *, now: datetime | None = None
    ) -> bool:
        with self._engine.begin() as connection:
            result = connection.execute(
                update(_INVITATIONS)
                .where(
                    _INVITATIONS.c.id == invitation_id,
                    _INVITATIONS.c.organisation_id == organisation_id,
                    _INVITATIONS.c.accepted_at.is_(None),
                    _INVITATIONS.c.token_hash.is_not(None),
                )
                .values(accepted_at=now or _now())
            )
            return bool(result.rowcount)

    # -- S1: tenant audit -----------------------------------------------------

    def write_audit(
        self,
        organisation_id: str,
        action: str,
        *,
        actor_member_id: str | None = None,
        workspace_id: str | None = None,
        target_type: str | None = None,
        target_id: str | None = None,
        request_id: str | None = None,
        ip_hash: str | None = None,
        now: datetime | None = None,
    ) -> TenantAuditRow:
        if action not in AUDIT_ACTIONS:
            raise TenancyError("unknown_audit_action", "action")
        audit_id = _id()
        created = now or _now()
        with self._engine.begin() as connection:
            connection.execute(
                insert(_TENANT_AUDIT).values(
                    id=audit_id,
                    organisation_id=organisation_id,
                    workspace_id=workspace_id,
                    actor_member_id=actor_member_id,
                    action=action,
                    target_type=target_type,
                    target_id=target_id,
                    request_id=request_id,
                    ip_hash=ip_hash,
                    created_at=created,
                )
            )
            row = connection.execute(
                select(_TENANT_AUDIT).where(_TENANT_AUDIT.c.id == audit_id)
            ).first()
        if row is None:  # pragma: no cover - invariant
            raise TenancyError("audit_not_visible")
        return _audit_from_row(row)

    def list_audit(
        self,
        organisation_id: str,
        *,
        limit: int = 50,
        before_id: str | None = None,
    ) -> list[TenantAuditRow]:
        """Tenant audit rows newest first; before_id is a keyset cursor."""
        bounded = max(1, min(int(limit), 200))
        with self._engine.begin() as connection:
            rows = connection.execute(
                select(_TENANT_AUDIT)
                .where(_TENANT_AUDIT.c.organisation_id == organisation_id)
                .order_by(_TENANT_AUDIT.c.created_at.desc(), _TENANT_AUDIT.c.id.desc())
            ).all()
        items = [_audit_from_row(row) for row in rows]
        if before_id is not None:
            index = next((i for i, item in enumerate(items) if item.id == before_id), None)
            items = items[index + 1 :] if index is not None else []
        return items[:bounded]


def _td(seconds: int) -> Any:
    from datetime import timedelta

    return timedelta(seconds=seconds)


def open_tenancy_store(
    database_url: str,
    *,
    engine: Engine | None = None,
    migrate: bool = False,
    groups: str | None = None,
) -> SqlTenancyStore:
    """Build a :class:`SqlTenancyStore` on its own engine.

    ``migrate=True`` runs ``ensure_schema`` first; it is for operator tooling
    and tests, never a request path. With ``migrate=False`` the caller owns
    the schema state, exactly like ``PostgresApiKeyStore``.
    """
    from .store import ensure_schema

    built = _connect(database_url, engine)
    if migrate:
        ensure_schema(built, groups=groups)
    return SqlTenancyStore(built)


__all__ = [
    "ACCOUNT_MODES",
    "Invitation",
    "MEMBER_STATUSES",
    "Member",
    "MemberRoleGrant",
    "ORGANISATION_STATUSES",
    "ORG_ROLES",
    "Organisation",
    "ROLE_SCOPES",
    "ROLE_VOCABULARY",
    "SqlTenancyStore",
    "TenancyConflictError",
    "TenancyError",
    "TenancyStore",
    "WORKSPACE_ROLES",
    "Workspace",
    "normalise_email",
    "normalise_slug",
    "open_tenancy_store",
]
