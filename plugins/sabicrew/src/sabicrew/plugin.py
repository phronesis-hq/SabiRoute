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


def _config_path_from_args(args: Sequence[str]) -> str | None:
    """Resolve ``--config`` from the seat CLI args, then the env var."""
    import os

    override: str | None = None
    for index, item in enumerate(args):
        if item == "--config" and index + 1 < len(args):
            override = args[index + 1]
        elif item.startswith("--config="):
            override = item.split("=", 1)[1]
    if override:
        return override
    return (os.environ.get("SABIROUTE_CONFIG_PATH") or "").strip() or None


def _configure_from_gateway(args: Sequence[str]) -> bool:
    """Ask an installed SabiRoute gateway to inject the host into the shim.

    The standalone distribution carries no seat implementation: the seat
    CLI and the host adapters live in the ``sabiroute`` gateway package.
    When that package is installed beside this distribution, its adapter
    :func:`sabiroute.seat_host.configure_standalone` wires the shim with
    the gateway's harness-plane settings. Returns False when no gateway
    is installed (a dist-only environment), so the caller keeps the closed
    ``host_not_configured`` refusal. Everything is imported lazily: the
    module still loads zero host modules at import time.
    """
    try:
        from sabiroute.config.loader import load_config
        from sabiroute.seat_host import configure_standalone
    except Exception: # gateway not installed beside the plugin
        return False
    from .host_shim import ConfiguredHost, PlaneView, configure

    try:
        config = load_config(_config_path_from_args(args))
    except Exception: # no usable config: let the seat CLI name that error
        configure(ConfiguredHost(plane=PlaneView(enabled=False)))
        return True
    known_models: tuple[str, ...] = ()
    try:
        from sabiroute.policy import config_routing_table

        known_models = tuple(config_routing_table(config))
    except Exception: # routing table unavailable: an empty model set is honest
        known_models = ()
    configure_standalone(config.harness_plane, known_models=known_models)
    return True


def sabicrew_main(argv: Sequence[str] | None = None) -> int:
    """``sabicrew`` console script.

    Answers metadata verbs that need no host (``--version``). Host verbs
    first try to wire an installed SabiRoute gateway through the shim
    (:func:`_configure_from_gateway`); with no gateway installed they
    refuse closed via :func:`sabicrew.host_shim.configured_host`.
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
        if not _configure_from_gateway(args):
            print(f"sabicrew: {exc}")
            return 2
    # Host configured: dispatch to the in-tree seat CLI, which the
    # gateway adapter has wired with real host capabilities. The lazy
    # import keeps metadata paths host-free.
    from sabiroute.seat_cli import run  # type: ignore[import-not-found]

    return run(args)
