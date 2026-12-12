"""SabiCrew distribution entry points (SC-T7-01).

``sabicrew_main`` is the ``sabicrew`` console script;
``sabicrew_plugin`` is the factory registered under
``sabiroute.harness_plugins``. Both are pure: importing this module
loads no host configuration and touches no state.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class HarnessPlugin:
    """Descriptor shape the host discovery validates (API v1)."""

    name: str
    version: str
    api_version: int
    cli_command: str
    description: str = ""


def sabicrew_plugin() -> HarnessPlugin:
    """Entry-point factory for the standalone SabiCrew distribution."""
    from . import __version__

    return HarnessPlugin(
        name="sabicrew",
        version=__version__,
        api_version=1,
        cli_command="seat",
        description=(
            "SabiRoute harness connector: seats for OpenCode, "
            "Claude Code, Codex (standalone distribution)"
        ),
    )


def sabicrew_main(argv: Sequence[str] | None = None) -> int:
    """``sabicrew`` console script.

    With no host configured, still answers metadata verbs that need no
    host (``--version``); host-dependent verbs refuse closed via
    :func:`sabicrew.host_shim.configured_host`.
    """
    import sys as _sys

    args = list(argv) if argv is not None else list(_sys.argv[1:])
    if args and args[0] in ("--version", "version", "-V"):
        from . import __version__

        print(f"sabicrew {__version__}")
        return 0
    from .host_shim import HostNotConfigured, configured_host

    try:
        configured_host()
    except HostNotConfigured as exc:
        print(f"sabicrew: {exc}")
        return 2
    # Host configured: dispatch to the in-tree seat CLI, which the
    # gateway adapter has wired with real host capabilities. The lazy
    # import keeps metadata paths host-free.
    from sabiroute.seat_cli import run  # type: ignore[import-not-found]

    return run(args)
