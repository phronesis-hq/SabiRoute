"""P-6 (phase 54) slice 1 — admin roles: viewer, operator, admin.

Today there is one administrative secret and it can do everything. This
module names the three roles from the spec (D-P6-A) and the pure decision
of which role a route requires, so enforcement is testable without a
request handler:

* ``viewer`` — read endpoints only (GET/HEAD).
* ``operator`` — viewer plus writes: keys, budgets, cooldowns, cache clear.
* ``admin`` — operator plus the sensitive writes: gateway restart/shutdown
  and anything under a config path.

Assignment of a credential to a role lives in ``auth.py``; this module
only ranks roles and classifies routes. Unconfigured deployments keep
today's behaviour exactly: the single ``SABIROUTE_ADMIN_KEY`` is admin.
"""

from __future__ import annotations

from enum import StrEnum

#: Safe methods are reads; everything else is a write.
_READ_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})

#: Paths whose writes are admin-only regardless of method classification.
_ADMIN_WRITE_PREFIXES = (
    "/gateway/restart",
    "/gateway/shutdown",
    "/admin/gateway/restart",
    "/admin/gateway/shutdown",
    "/admin/config",
    # SEC-A8: only an owner/admin credential may clear an auth cooldown.
    "/admin/routing/auth-cooldowns",
)

#: SEC-A9: the platform-global shared-inference control surface is admin-only
#: for reads as well as writes (owner decision 2027-01-02).
_ADMIN_ONLY_PATHS = ("/admin/shared-inference",)


class AdminRole(StrEnum):
    """Ordered admin roles. Higher value means more privilege."""

    VIEWER = "viewer"
    OPERATOR = "operator"
    ADMIN = "admin"

    @property
    def rank(self) -> int:
        return _RANKS[self]

    def at_least(self, required: AdminRole) -> bool:
        return self.rank >= required.rank

    @classmethod
    def parse(cls, value: str | None) -> AdminRole | None:
        """Parse a role name, or ``None`` when it is not a known role."""
        if value is None:
            return None
        try:
            return cls(value.strip().lower())
        except ValueError:
            return None


_RANKS: dict[AdminRole, int] = {
    AdminRole.VIEWER: 0,
    AdminRole.OPERATOR: 1,
    AdminRole.ADMIN: 2,
}


def required_role(method: str, path: str) -> AdminRole:
    """The minimum role a request to ``path`` with ``method`` needs.

    Reads are viewer. Writes are operator, except the sensitive writes
    (gateway lifecycle, config surfaces), which are admin.
    """
    if any(path == prefix or path.startswith(prefix + "/") for prefix in _ADMIN_ONLY_PATHS):
        return AdminRole.ADMIN
    if method.upper() in _READ_METHODS:
        return AdminRole.VIEWER
    if any(path.startswith(prefix) for prefix in _ADMIN_WRITE_PREFIXES):
        return AdminRole.ADMIN
    return AdminRole.OPERATOR


def allows(role: AdminRole, method: str, path: str) -> bool:
    """True when ``role`` may perform ``method`` on ``path``."""
    return role.at_least(required_role(method, path))


__all__ = ["AdminRole", "allows", "required_role"]
