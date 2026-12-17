"""Pinned resolution of the repo's data roots (R2-P02).

``plugins_root()`` and ``registry_root()`` used to walk parents looking for
``pyproject.toml``. In an extracted tree that walk can land on a *different*
checkout's root, so the probe silently read the wrong catalogue: the audit
found a probe resolving to the main checkout's registry (one placeholder
entry) instead of the tree's own registry (three entries). A wrong root that
answers is worse than a missing one, because nothing in the output says which
tree was read.

Resolution order, highest precedence first:

1. An explicit path argument (the caller knows where it wants to look).
2. The environment variable (``SABIROUTE_PLUGINS_ROOT`` /
   ``SABIROUTE_REGISTRY_ROOT``), which is how a deployment pins the root.
3. The nearest ancestor of this file that carries ``pyproject.toml``.

Every path is then *checked*: the root must exist and must carry the marker
file that makes it that root (``index.json``). A root that resolves but does
not look like the expected one raises :class:`RepoRootError` naming both the
path and what was missing, rather than returning a directory that will
produce a plausible-looking empty catalogue.
"""

from __future__ import annotations

import os
from pathlib import Path

#: Environment variables that pin each root explicitly.
PLUGINS_ROOT_ENV = "SABIROUTE_PLUGINS_ROOT"
REGISTRY_ROOT_ENV = "SABIROUTE_REGISTRY_ROOT"

#: The file that makes a directory the root it claims to be.
PLUGINS_MARKER = "index.json"
REGISTRY_MARKER = "index.json"


class RepoRootError(RuntimeError):
    """A data root resolved to something that is not the expected root."""


def _repo_root_from_this_file() -> Path:
    """Nearest ancestor of this module carrying ``pyproject.toml``."""

    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "pyproject.toml").is_file():
            return parent
    # No pyproject.toml anywhere above: fall back to the package's own
    # grandparent, which is the historical behaviour, and let the caller's
    # marker check decide whether that is usable.
    return here.parents[2] if len(here.parents) > 2 else Path.cwd()


def _resolve(
    *,
    name: str,
    env_var: str,
    marker: str,
    explicit: str | Path | None,
) -> Path:
    """Resolve one root, then prove it is that root."""

    if explicit is not None:
        candidate = Path(explicit).expanduser()
        source = "explicit path"
    else:
        pinned = os.environ.get(env_var)
        if pinned:
            candidate = Path(pinned).expanduser()
            source = f"${env_var}"
        else:
            candidate = _repo_root_from_this_file() / name
            source = "pyproject.toml walk"

    if not candidate.is_dir():
        raise RepoRootError(
            f"{name} root resolved to {candidate} (from {source}), which is not "
            f"a directory. Set {env_var} to the tree you mean."
        )
    if not (candidate / marker).is_file():
        raise RepoRootError(
            f"{name} root resolved to {candidate} (from {source}), which has no "
            f"{marker}. That is not a {name} root; set {env_var} to the tree "
            f"you mean."
        )
    return candidate


def plugins_root(explicit: str | Path | None = None) -> Path:
    """The repo ``plugins/`` root, pinned and verified (R2-P02)."""

    return _resolve(
        name="plugins",
        env_var=PLUGINS_ROOT_ENV,
        marker=PLUGINS_MARKER,
        explicit=explicit,
    )


def registry_root(explicit: str | Path | None = None) -> Path:
    """The repo ``registry/`` root, pinned and verified (R2-P02)."""

    return _resolve(
        name="registry",
        env_var=REGISTRY_ROOT_ENV,
        marker=REGISTRY_MARKER,
        explicit=explicit,
    )


__all__ = [
    "PLUGINS_ROOT_ENV",
    "REGISTRY_ROOT_ENV",
    "RepoRootError",
    "plugins_root",
    "registry_root",
]
