"""SC-T3-07: worktree-per-seat execution.

Each seat gets its own Git worktree on its own branch
(``sabiroute/<project>/<seat>``) under the workspace grant its row
carries (SC-T6-05). Two stub seats therefore edit *concurrently*
with zero file collisions — they never share a working tree.
Merging a seat's branch back into the project branch is an explicit
ledger event (``worktree.merged``) and refuses on conflict naming
every conflicted file; tearing a worktree down with unmerged or
uncommitted work refuses (``worktree_dirty``) naming each file, so
seat work is never silently discarded.

Git is reached only through an injected runner (mirrors the tmux
runner seam): ``None`` defaults to ``subprocess.run``; tests inject
a fake. A missing git binary, a non-repo workspace, or a failed git
call refuses with a typed code — never a silent fallback to sharing
the main checkout (that collision is exactly what this prevents).
"""

from __future__ import annotations

import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .project_isolation import path_within

Runner = Callable[..., "subprocess.CompletedProcess[str]"]

class WorktreeRefused(Exception):
    """Typed refusal for worktree operations (ledger family)."""

    def __init__(self, code: str, reason: str) -> None:
        super().__init__(reason)
        self.code = code
        self.reason = reason

    def as_dict(self) -> dict[str, Any]:
        return {"code": self.code, "reason": self.reason}

def _run(runner: Runner | None, args: list[str], *, cwd: Path) -> subprocess.CompletedProcess[str]:
    fn = runner or subprocess.run
    try:
        return fn(["git", *args], cwd=str(cwd), capture_output=True, text=True, check=False)
    except FileNotFoundError as exc:
        raise WorktreeRefused(
            "git_unavailable", "git binary not found on PATH; refusing to "
            "fall back to a shared checkout") from exc
    except OSError as exc:
        raise WorktreeRefused("git_unavailable", f"git could not run: {exc}") from exc

def _ok(result: subprocess.CompletedProcess[str], what: str) -> str:
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip()
        raise WorktreeRefused("git_failed", f"git {what} failed: {detail}")
    return result.stdout or ""

def branch_for(project: str, seat: str) -> str:
    return f"sabiroute/{project}/{seat}"

def seat_worktree_path(workspace_root: Path, seat: str) -> Path:
    """``<root>/.sabiroute/worktrees/<seat>`` — inside the grant root."""
    safe = "".join(c if c.isalnum() or c in "-_" else "-" for c in seat)
    if not safe or safe.strip("-") == "":
        raise WorktreeRefused("usage", f"seat name {seat!r} yields no safe worktree directory")
    return Path(workspace_root) / ".sabiroute" / "worktrees" / safe

def is_repo(workspace_root: Path, *, runner: Runner | None = None) -> bool:
    result = _run(runner, ["rev-parse", "--is-inside-work-tree"], cwd=workspace_root)
    return result.returncode == 0 and (result.stdout or "").strip() == "true"

def create_worktree(workspace_root: Path, seat: str, *, project: str,
                    base: str = "HEAD", runner: Runner | None = None) -> dict[str, Any]:
    """Create ``seat``'s worktree+branch from ``base`` (idempotent-ish).

    Refuses when already present (named), when the workspace is not a
    Git repo, or when the computed path escapes the grant root.
    """
    root = Path(workspace_root).resolve()
    path = seat_worktree_path(root, seat)
    if not path_within(path, root):
        raise WorktreeRefused(
            "path_outside_workspace",
            f"worktree path {path} escapes workspace grant {root}; refusing")
    if path.exists() and (path / ".git").exists():
        raise WorktreeRefused(
            "worktree_exists",
            f"seat {seat!r} already has a worktree at {path}; "
            "merge it back or tear it down first")
    if not is_repo(root, runner=runner):
        raise WorktreeRefused(
            "not_a_repo",
            f"workspace {root} is not a Git work tree; refusing to fake one")
    branch = branch_for(project, seat)
    path.parent.mkdir(parents=True, exist_ok=True)
    _ok(_run(runner, ["worktree", "add", "-b", branch, str(path), base], cwd=root),
        f"worktree add for seat {seat!r}")
    return {"seat": seat, "branch": branch, "path": str(path), "base": base}

def _porcelain_files(path: Path, *, runner: Runner | None) -> list[str]:
    out = _ok(_run(runner, ["status", "--porcelain"], cwd=path), "status")
    files: list[str] = []
    for line in out.splitlines():
        if len(line) > 3 and line[2] == " ":
            files.append(line[3:].strip().strip('"'))
        elif len(line) > 3:
            files.append(line[3:].strip().strip('"'))
    return [f for f in files if f]

def _unmerged_branches(root: Path, target: str, *, runner: Runner | None) -> list[str]:
    # --list makes branch output machine-stable (decorations off); the
    # "+" marker (linked-worktree branches) is stripped like "*".
    out = _ok(
        _run(runner, ["branch", "--list", "--no-merged", target], cwd=root),
        "branch --no-merged")
    branches = []
    for line in out.splitlines():
        name = line.strip()
        if name.startswith(("*", "+")):
            name = name[1:].strip()
        if name and not name.startswith("("):
            branches.append(name)
    return branches

def merge_back(workspace_root: Path, seat: str, *, project: str,
               target: str | None = None, runner: Runner | None = None) -> dict[str, Any]:
    """Merge ``seat``'s branch into ``target`` (default: current HEAD branch).

    Conflicts refuse naming every conflicted file and abort the
    merge (working tree back to pre-merge state). Success returns
    the merge commit sha for the ledger event.
    """
    root = Path(workspace_root).resolve()
    path = seat_worktree_path(root, seat)
    if not (path / ".git").exists():
        raise WorktreeRefused(
            "worktree_not_found", f"seat {seat!r} has no worktree at {path}")
    branch = branch_for(project, seat)
    # Uncommitted work in the seat tree must land (or be named) first.
    dirty = _porcelain_files(path, runner=runner)
    if dirty:
        raise WorktreeRefused(
            "worktree_dirty",
            f"seat {seat!r} worktree has uncommitted changes; commit or "
            f"discard before merging: {', '.join(sorted(dirty))}")
    current = _ok(
        _run(runner, ["branch", "--show-current"], cwd=root),
        "branch --show-current").strip()
    into = target or current
    if not into:
        raise WorktreeRefused("usage", "no target branch: pass --into <branch>")
    result = _run(runner, ["merge", "--no-edit", branch], cwd=root)
    if result.returncode != 0:
        conflicts = _porcelain_files(root, runner=runner)
        _run(runner, ["merge", "--abort"], cwd=root)
        raise WorktreeRefused(
            "merge_conflict",
            f"merging {branch!r} into {into!r} conflicted in: "
            f"{', '.join(sorted(conflicts)) or 'unknown files'}; merge aborted")
    sha = _ok(_run(runner, ["rev-parse", "HEAD"], cwd=root), "rev-parse HEAD").strip()
    return {"seat": seat, "branch": branch, "into": into, "merge_sha": sha,
            "path": str(path)}

def teardown_worktree(workspace_root: Path, seat: str, *, project: str,
                      runner: Runner | None = None) -> dict[str, Any]:
    """Remove ``seat``'s worktree+branch — only when fully merged and clean.

    Uncommitted files refuse ``worktree_dirty`` naming each; an
    unmerged branch refuses ``worktree_unmerged`` naming the branch.
    Work is never silently discarded.
    """
    root = Path(workspace_root).resolve()
    path = seat_worktree_path(root, seat)
    if not (path / ".git").exists():
        raise WorktreeRefused(
            "worktree_not_found", f"seat {seat!r} has no worktree at {path}")
    dirty = _porcelain_files(path, runner=runner)
    if dirty:
        raise WorktreeRefused(
            "worktree_dirty",
            f"seat {seat!r} worktree is dirty; refusing teardown with "
            f"uncommitted work: {', '.join(sorted(dirty))}")
    branch = branch_for(project, seat)
    current = _ok(
        _run(runner, ["branch", "--show-current"], cwd=root),
        "branch --show-current").strip()
    if branch in _unmerged_branches(root, current or "HEAD", runner=runner):
        raise WorktreeRefused(
            "worktree_unmerged",
            f"branch {branch!r} is not merged into {current or 'HEAD'!r}; "
            "merge it back (seat worktree merge) before teardown")
    _ok(_run(runner, ["worktree", "remove", str(path)], cwd=root), "worktree remove")
    _run(runner, ["branch", "-d", branch], cwd=root)
    return {"seat": seat, "branch": branch, "path": str(path), "removed": True}

__all__ = [
    "Runner",
    "WorktreeRefused",
    "branch_for",
    "create_worktree",
    "is_repo",
    "merge_back",
    "seat_worktree_path",
    "teardown_worktree",
]
