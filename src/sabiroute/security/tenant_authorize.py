"""S1 (WP-02, Phase 58) — six-role tenant authorization (CR-OD-R1, CR-OD-U1).

Accepted scope: ``docs/planning/S1_SESSIONS_AUTH_SCOPE_SPEC.md`` §5.4. One pure
function, ``authorize``, is the single server-side switch; every S1 route
declares one ``Capability``. Deny-by-default: an unknown capability or role
never grants. Workspace-scoped roles apply only when the caller names the
workspace they are scoped to.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from .tenancy_store import ORG_ROLES, ROLE_VOCABULARY, WORKSPACE_ROLES


class Capability(StrEnum):
    ORG_READ = "org:read"
    ORG_EDIT = "org:edit"
    ORG_MEMBERS_READ = "org:members:read"
    ORG_MEMBERS_EDIT = "org:members:edit"
    ORG_MEMBERS_REMOVE = "org:members:remove"
    ORG_INVITE = "org:invite"
    ORG_WORKSPACES_CREATE = "org:workspaces:create"
    WORKSPACE_READ = "workspace:read"
    WORKSPACE_EDIT = "workspace:edit"
    WORKSPACE_ARCHIVE = "workspace:archive"
    WORKSPACE_MEMBERS_READ = "workspace:members:read"
    WORKSPACE_MEMBERS_EDIT = "workspace:members:edit"
    ORG_AUDIT_READ = "org:audit:read"
    SELF_SESSION = "self:session"
    # S2 (WP-03, P-S2-06): tenant key-lifecycle capabilities.
    KEY_CREATE = "key:create"
    KEY_READ = "key:read"
    KEY_ROTATE = "key:rotate"
    KEY_REVOKE = "key:revoke"
    KEY_BUDGET_WRITE = "key:budget_write"
    KEY_RATE_LIMIT_WRITE = "key:rate_limit_write"
    # S3 (WP-04, P-S3-14): workspace budget refusal activity (owner, admin,
    # workspace_admin); budget edits use ORG_EDIT (CR-OD-C2).
    WORKSPACE_BUDGET_ACTIVITY = "workspace:budget:activity"
    # S4a (WP-05, P-S4A-09): wallet read (org roles) and owner-only manage.
    WALLET_READ = "wallet:read"
    WALLET_MANAGE = "wallet:manage"


#: Capabilities held by an org-scoped role (they apply to every workspace).
_ORG_ROLE_CAPABILITIES: dict[str, frozenset[Capability]] = {
    "org_owner": frozenset(Capability),
    "org_admin": frozenset(
        {
            Capability.ORG_READ,
            Capability.ORG_EDIT,
            Capability.ORG_MEMBERS_READ,
            Capability.ORG_MEMBERS_EDIT,
            Capability.ORG_MEMBERS_REMOVE,
            Capability.ORG_INVITE,
            Capability.ORG_WORKSPACES_CREATE,
            Capability.WORKSPACE_READ,
            Capability.WORKSPACE_EDIT,
            Capability.WORKSPACE_ARCHIVE,
            Capability.WORKSPACE_MEMBERS_READ,
            Capability.WORKSPACE_MEMBERS_EDIT,
            Capability.ORG_AUDIT_READ,
            Capability.SELF_SESSION,
 Capability.KEY_CREATE,
 Capability.KEY_READ,
 Capability.KEY_ROTATE,
 Capability.KEY_REVOKE,
 Capability.KEY_BUDGET_WRITE,
 Capability.KEY_RATE_LIMIT_WRITE,
 Capability.WORKSPACE_BUDGET_ACTIVITY,
            Capability.WALLET_READ,
        }
    ),
    "org_viewer": frozenset(
        {
            Capability.ORG_READ,
            Capability.ORG_MEMBERS_READ,
            Capability.WORKSPACE_READ,
            Capability.WORKSPACE_MEMBERS_READ,
            Capability.ORG_AUDIT_READ,
            Capability.SELF_SESSION,
 Capability.KEY_READ,
            Capability.WALLET_READ,
        }
    ),
}

#: Capabilities held by a workspace-scoped role, only for the named workspace.
_WORKSPACE_ROLE_CAPABILITIES: dict[str, frozenset[Capability]] = {
    "workspace_admin": frozenset(
        {
            Capability.WORKSPACE_READ,
            Capability.WORKSPACE_EDIT,  # P-S1-04b
            Capability.WORKSPACE_MEMBERS_READ,
            Capability.WORKSPACE_MEMBERS_EDIT,  # P-S1-04b, limited below
            Capability.SELF_SESSION,
 Capability.KEY_CREATE,
 Capability.KEY_READ,
 Capability.KEY_ROTATE,
 Capability.KEY_REVOKE,
 Capability.KEY_BUDGET_WRITE,
 Capability.KEY_RATE_LIMIT_WRITE,
 Capability.WORKSPACE_BUDGET_ACTIVITY,
        }
    ),
    "workspace_member": frozenset(
        {
            Capability.WORKSPACE_READ,
            Capability.WORKSPACE_MEMBERS_READ,  # own record only, see route
            Capability.SELF_SESSION,
 Capability.KEY_CREATE,
 Capability.KEY_READ,
 Capability.KEY_ROTATE,
 Capability.KEY_REVOKE,
        }
    ),
    "workspace_viewer": frozenset(
        {
            Capability.WORKSPACE_READ,
            Capability.WORKSPACE_MEMBERS_READ,
            Capability.SELF_SESSION,
        }
    ),
}

#: What a workspace admin (P-S1-04b) may assign or remove — nothing else.
WADMIN_ASSIGNABLE_ROLES: frozenset[str] = frozenset({"workspace_member", "workspace_viewer"})


@dataclass(frozen=True, slots=True)
class RoleGrant:
    """One grant the caller holds: the role and the scope it was given on."""

    role: str
    scope_type: str  # "org" | "workspace"
    scope_id: str


@dataclass(frozen=True, slots=True)
class Decision:
    allowed: bool
    reason: str


def authorize(
    capability: Capability,
    grants: list[RoleGrant] | tuple[RoleGrant, ...],
    *,
    workspace_id: str | None = None,
) -> Decision:
    """Allow only when a held grant covers the capability, deny otherwise.

    Org-scoped roles cover every workspace of the organisation. Workspace-scoped
    roles cover only the workspace named by ``workspace_id``; when the route is
    workspace-scoped and the caller does not name it, they are ignored.
    """
    if not isinstance(capability, Capability):
        return Decision(False, "unknown_capability")
    if capability is Capability.SELF_SESSION:
        return Decision(True, "self") if grants else Decision(False, "no_grant")
    for grant in grants:
        if grant.role not in ROLE_VOCABULARY:
            continue
        if grant.scope_type == "org" and grant.role in ORG_ROLES:
            if capability in _ORG_ROLE_CAPABILITIES[grant.role]:
                return Decision(True, f"org:{grant.role}")
        elif grant.scope_type == "workspace" and grant.role in WORKSPACE_ROLES:
            if workspace_id is None or grant.scope_id != workspace_id:
                continue
            if capability in _WORKSPACE_ROLE_CAPABILITIES[grant.role]:
                return Decision(True, f"workspace:{grant.role}")
    return Decision(False, "forbidden")


def has_org_role(grants: list[RoleGrant] | tuple[RoleGrant, ...]) -> bool:
    """True when the caller holds any org-scoped role (full email visibility)."""
    return any(g.scope_type == "org" and g.role in ORG_ROLES for g in grants)


def can_assign_role(
    grants: list[RoleGrant] | tuple[RoleGrant, ...],
    role: str,
    *,
    workspace_id: str | None = None,
) -> Decision:
    """May this caller assign (or remove) ``role`` at the given scope?"""
    if role not in ROLE_VOCABULARY:
        return Decision(False, "unknown_role")
    roles = {g.role for g in grants if g.scope_type == "org" and g.role in ORG_ROLES}
    if role == "org_owner":
        return Decision(True, "owner") if "org_owner" in roles else Decision(False, "owner_only")
    if role in ORG_ROLES:
        return (
            Decision(True, "org_admin")
            if roles & {"org_owner", "org_admin"}
            else Decision(False, "forbidden")
        )
    # workspace roles
    if roles & {"org_owner", "org_admin"}:
        return Decision(True, "org_admin")
    if role in WADMIN_ASSIGNABLE_ROLES:
        decision = authorize(Capability.WORKSPACE_MEMBERS_EDIT, grants, workspace_id=workspace_id)
        if decision.allowed and "workspace_admin" in decision.reason:
            return Decision(True, "workspace_admin")
    return Decision(False, "forbidden")


def can_see_email(grants: list[RoleGrant] | tuple[RoleGrant, ...]) -> bool:
    """Full emails only for org-scoped holders; workspace holders see masks."""
    return has_org_role(grants)
