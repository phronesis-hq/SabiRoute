"""`sabiroute registry list|get|verify` (PL-11 Tiers 1–3).

Lives in the existing setup/config CLI (``commands.dispatch``), per the
owner's CLI-ownership decision recorded in ``docs/planning/APPROVALS.md``.
Read-only: it reads a static index, prints entries, and recomputes an
artifact digest. It never installs, executes, fetches a provider, or
writes anything.

Exit codes match ``commands.py``: 0 ok, 1 verification/defect failure,
2 refusal (unknown id, unreadable index), 64 usage.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from .harness.plugin_registry import (
    RegistryError,
    RegistryFetchError,
    RegistryIndex,
    is_stale,
    read_index,
    registry_state,
    verify_artifact,
)

EXIT_OK = 0
EXIT_FAIL = 1
EXIT_REFUSED = 2
EXIT_USAGE = 64

USAGE = (
    "usage:\n"
    "  sabiroute registry list [--json] [--index PATH] [--category C] [--name N]\n"
    "  sabiroute registry get <plugin-id> [--json] [--index PATH]\n"
    "  sabiroute registry verify <plugin-id> --artifact-path PATH [--json] [--index PATH]\n"
)


def registry_root() -> Path:
    """Repo ``registry/`` folder, walked up from this file (like plugins_root)."""
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "pyproject.toml").is_file():
            return parent / "registry"
    return here.parents[2] / "registry" if len(here.parents) > 2 else Path("registry")


def _option(args: list[str], name: str) -> str | None:
    if name in args:
        index = args.index(name)
        if index + 1 < len(args):
            return args[index + 1]
    return None


def _positional(args: list[str], flags_with_values: set[str]) -> list[str]:
    out: list[str] = []
    skip = False
    for arg in args:
        if skip:
            skip = False
            continue
        if arg in flags_with_values:
            skip = True
            continue
        if arg.startswith("-"):
            continue
        out.append(arg)
    return out


def _load(args: list[str]) -> RegistryIndex:
    source = _option(args, "--index") or str(registry_root() / "index.json")
    return read_index(source)


def _entry_line(entry: dict[str, Any], *, today: Any = None) -> str:
    stale = "yes" if is_stale(entry, today=today) else "no"
    return (
        f"{entry.get('id')} {entry.get('version')} {entry.get('kind')} "
        f"{entry.get('category')} stale={stale}"
    )


def _list(args: list[str]) -> int:
    as_json = "--json" in args
    try:
        index = _load(args)
    except RegistryFetchError as exc:
        print(f"registry list: {exc}", file=sys.stderr)
        return EXIT_REFUSED
    except RegistryError as exc:
        print(f"registry list: {exc}", file=sys.stderr)
        return EXIT_FAIL
    entries = index.query(
        name=_option(args, "--name"), category=_option(args, "--category")
    )
    state = registry_state(index)
    if as_json:
        print(
            json.dumps(
                {
                    "source": index.source,
                    "entries": entries,
                    "stale": state["stale"],
                    "defects": state["defects"],
                },
                indent=2,
                sort_keys=True,
            )
        )
    else:
        for entry in entries:
            print(_entry_line(entry))
        if state["stale"]:
            print(f"stale: {', '.join(state['stale'])}")
        for defect in state["defects"]:
            print(f"! {defect}", file=sys.stderr)
    return EXIT_OK if state["ok"] else EXIT_FAIL


def _get(args: list[str]) -> int:
    as_json = "--json" in args
    positional = _positional(args, {"--index"})
    if len(positional) != 1:
        print(USAGE, file=sys.stderr)
        return EXIT_USAGE
    try:
        index = _load(args)
    except RegistryFetchError as exc:
        print(f"registry get: {exc}", file=sys.stderr)
        return EXIT_REFUSED
    except RegistryError as exc:
        print(f"registry get: {exc}", file=sys.stderr)
        return EXIT_FAIL
    try:
        entry = index.get(positional[0])
    except RegistryError as exc:
        print(f"registry get: {exc}", file=sys.stderr)
        return EXIT_REFUSED
    if as_json:
        print(json.dumps(entry, indent=2, sort_keys=True))
    else:
        for key in sorted(entry):
            print(f"{key}: {entry[key]}")
        if is_stale(entry):
            print("stale: yes (verification past cadence)")
    return EXIT_OK


def _verify(args: list[str]) -> int:
    as_json = "--json" in args
    positional = _positional(args, {"--index", "--artifact-path"})
    if len(positional) != 1:
        print(USAGE, file=sys.stderr)
        return EXIT_USAGE
    try:
        index = _load(args)
    except RegistryFetchError as exc:
        print(f"registry verify: {exc}", file=sys.stderr)
        return EXIT_REFUSED
    except RegistryError as exc:
        print(f"registry verify: {exc}", file=sys.stderr)
        return EXIT_FAIL
    try:
        entry = index.get(positional[0])
    except RegistryError as exc:
        print(f"registry verify: {exc}", file=sys.stderr)
        return EXIT_REFUSED
    artifact = _option(args, "--artifact-path")
    if artifact is None:
        print(
            "registry verify: --artifact-path is required "
            "(no download or install is performed)",
            file=sys.stderr,
        )
        return EXIT_USAGE
    result = verify_artifact(entry, artifact)
    if as_json:
        print(
            json.dumps(
                {"ok": result.ok, "reasons": list(result.reasons)},
                indent=2,
                sort_keys=True,
            )
        )
    elif result.ok:
        print(f"ok: {entry.get('id')} matches checksum_sha256")
    else:
        for reason in result.reasons:
            print(f"registry verify: {reason}", file=sys.stderr)
    return EXIT_OK if result.ok else EXIT_FAIL


def run_registry_command(argv: Sequence[str] | None = None) -> int:
    """Dispatch ``sabiroute registry ...``. Read-only; never installs."""
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in ("-h", "--help"):
        print(USAGE)
        return EXIT_OK if args else EXIT_USAGE
    command, rest = args[0], args[1:]
    if command == "list":
        return _list(rest)
    if command == "get":
        return _get(rest)
    if command == "verify":
        return _verify(rest)
    print(USAGE, file=sys.stderr)
    return EXIT_USAGE
