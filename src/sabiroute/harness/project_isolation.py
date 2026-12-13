"""SC-T6-05: project isolation and workspace management.

One daemon serves one project (``DaemonOptions.project``), but the
store is a shared JSON payload: without guards, a row from another
project is indistinguishable from our own, and a seat in project A
could be addressed, messaged, or have its journal undone from
project B. This module is the single boundary that prevents it:

- :func:`rows_for_project` — the only row listing the CLI/messaging
  surfaces use; returns this project's rows and only those.
- :func:`resolve_scoped_recipients` — seat/role resolution over the
  scoped rows; a name that exists only in another project refuses
  ``cross_project_access`` naming both projects, never silently
  resolving (or silently "unknown").
- :func:`require_same_project` — row-level guard for direct row
  access (inbox, progress, refocus receivers, undo path owner).
- :func:`path_within` — workspace containment: a path is inside a
  workspace root only after ``resolve()`` on both sides, so ``..``,
  symlinks, and prefix siblings (``/ws-evil`` vs ``/ws``) cannot leak.
- :func:`scoped_state_path` — every per-project durable surface
  (supervisor store is already project-owned by daemon construction;
  mailboxes, journals, receipts) lives under
  ``state/<project>/…`` via :func:`project_state_dir`, so two
  projects sharing a state root never share a mailbox or journal.

The isolation *declared* level on each row (SC-T6-03,
``isolation_declared``/``isolation_backend``) is process sandboxing
and stays orthogonal: this module governs *which project's* seats,
mail, journals, and workspaces an operation may touch — the grants
SC-T3-07 worktree-per-seat will check before handing a seat a
checkout.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any


class IsolationRefused(Exception):
    """Typed refusal for cross-project access (ledger family)."""

    def __init__(self, code: str, reason: str) -> None:
        super().__init__(reason)
        self.code = code
        self.reason = reason

    def as_dict(self) -> dict[str, Any]:
        return {"code": self.code, "reason": self.reason}

def rows_for_project(rows: Any, project: str) -> list[Any]:
    """Rows belonging to ``project`` only — the scoped listing."""
    return [r for r in rows if getattr(r, "project", None) == project]

def find_scoped(rows: Any, project: str, name_or_id: str) -> Any | None:
    """The row named ``name_or_id`` iff it belongs to ``project``."""
    for row in rows_for_project(rows, project):
        if name_or_id in (getattr(row, "name", None), getattr(row, "seat_id", None)):
            return row
    return None

def require_same_project(row: Any, *, project: str, action: str) -> None:
    """Refuse when ``row`` belongs to another project (named both sides)."""
    owner = getattr(row, "project", None)
    if owner != project:
        raise IsolationRefused(
            "cross_project_access",
            f"seat {getattr(row, 'name', '?')!r} belongs to project "
            f"{owner!r}; this daemon serves project {project!r} "
            f"and refuses to {action} across projects")

def resolve_scoped_recipients(
    target: str,
    *,
    all_rows: Any,
    project: str,
    role_members: dict[str, list[str]] | None = None,
) -> list[str]:
    """Resolve ``target`` to seat ids within ``project`` only.

    A target that resolves in another project refuses
    ``cross_project_access``; a target that resolves nowhere refuses
    ``unknown_recipient`` naming only this project's seats — the
    other project's seats are never enumerated across the boundary.
    """
    if target.startswith("role:"):
        role = target[len("role:"):]
        members = [m for m in (role_members or {}).get(role, [])
                   if find_scoped(all_rows, project, m) is not None]
        if members:
            return members
        other = [m for m in (role_members or {}).get(role, [])
                 if find_scoped(all_rows, project, m) is None]
        if other:
            raise IsolationRefused(
                "cross_project_access",
                f"role {role!r} has members only in other projects; "
                f"project {project!r} refuses cross-project broadcast")
        raise IsolationRefused(
            "unknown_recipient",
            f"role {role!r} resolves to no current seats in project {project!r}")
    row = find_scoped(all_rows, project, target)
    if row is not None:
        return [row.seat_id]
    foreign = [r for r in all_rows
               if target in (getattr(r, "name", None), getattr(r, "seat_id", None))]
    if foreign:
        owner = getattr(foreign[0], "project", None)
        raise IsolationRefused(
            "cross_project_access",
            f"seat {target!r} belongs to project {owner!r}; "
            f"this daemon serves project {project!r} and refuses "
            "cross-project access")
    known = ", ".join(sorted(
        str(getattr(r, "name", "")) for r in rows_for_project(all_rows, project)
    )) or "none"
    raise IsolationRefused(
        "unknown_recipient",
        f"seat {target!r} is unknown in project {project!r}; "
        f"known seats: {known}")

def path_within(path: Path, root: Path) -> bool:
    """True iff ``path`` resolves inside ``root`` (no ``..``/symlink escape)."""
    try:
        resolved = Path(path).resolve()
        base = Path(root).resolve()
    except OSError:
        return False
    return resolved == base or resolved.is_relative_to(base)

def require_path_within(path: Path, root: Path, *, what: str = "path") -> Path:
    """Return the resolved path, or refuse ``path_outside_workspace``."""
    if not path_within(path, root):
        raise IsolationRefused(
            "path_outside_workspace",
            f"{what} {Path(path)} escapes workspace {Path(root)}; refusing")
    return Path(path).resolve()

def project_state_dir(state_root: Path, project: str) -> Path:
    """``state_root/<project>`` — one project's durable surfaces."""
    safe = "".join(c if c.isalnum() or c in "-_" else "-" for c in project)
    if not safe or safe.strip("-") == "":
        raise IsolationRefused(
            "usage", f"project name {project!r} yields no safe state directory")
    return Path(state_root) / safe

def scoped_state_path(state_root: Path, project: str, *parts: str) -> Path:
    """A path under this project's state dir (parts may not escape)."""
    base = project_state_dir(state_root, project)
    target = base.joinpath(*parts)
    return require_path_within(target, base, what="state path")

def workspace_grants(row: Any, *, project_dir: Path) -> dict[str, Any]:
    """The workspace grant a seat row carries (consumed by SC-T3-07).

    The grant is the project directory itself, scoped to the row's
    project: a worktree handed to this seat must resolve inside it.
    """
    return {
        "seat": getattr(row, "name", None),
        "seat_id": getattr(row, "seat_id", None),
        "project": getattr(row, "project", None),
        "workspace_root": str(Path(project_dir).resolve()),
        "isolation_declared": getattr(row, "isolation_declared", "none") or "none",
        "isolation_backend": getattr(row, "isolation_backend", None),
    }

__all__ = [
    "IsolationRefused",
    "find_scoped",
    "path_within",
    "project_state_dir",
    "require_path_within",
    "require_same_project",
    "resolve_scoped_recipients",
    "rows_for_project",
    "scoped_state_path",
    "workspace_grants",
]
