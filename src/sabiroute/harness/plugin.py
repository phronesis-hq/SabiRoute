"""SabiCrew plugin boundary: the harness plane as a loadable plugin.

SabiCrew is SabiRoute's connector plugin for external coding harnesses
(OpenCode, Claude Code, Codex). The implementation still lives in this
package for now -- extracting it into a separately distributed package is a
later step -- but it is registered and discovered exactly like an external
plugin would be:

- the built-in descriptor is published under the
  ``sabiroute.harness_plugins`` entry-point group in ``pyproject.toml``;
- :func:`discover_plugins` loads that group, so a third-party distribution
  can register its own descriptor there and SabiRoute will find it;
- the ``sabicrew`` console script is the plugin's own entry point, distinct
  from the ``sabiroute`` server entry point.

The normative boundary (what is inside the plugin, what stays in the
gateway, and what an external plugin may rely on) is
``docs/planning/harness-plane/SABICREW_PLUGIN_BOUNDARY.md``.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from importlib.metadata import EntryPoint, entry_points
from pathlib import Path
from typing import Any

ENTRY_POINT_GROUP = "sabiroute.harness_plugins"
PLUGIN_API_VERSION = 1


class HarnessPluginError(RuntimeError):
    """A discovered harness plugin is malformed or incompatible."""


@dataclass(frozen=True)
class HarnessPlugin:
    """Descriptor a harness-plane plugin registers under the entry-point group.

    ``cli_command`` is the host subcommand the plugin serves (``seat`` for
    the built-in SabiCrew). ``api_version`` must equal
    :data:`PLUGIN_API_VERSION`; anything else is refused at discovery.
    """

    name: str
    version: str
    api_version: int
    cli_command: str
    description: str = ""

    def __post_init__(self) -> None:
        for field in ("name", "version", "cli_command"):
            if not getattr(self, field).strip():
                raise HarnessPluginError(f"plugin field {field!r} must be non-empty")


def _package_version() -> str:
    from importlib.metadata import version

    try:
        return version("sabiroute")
    except Exception:  # noqa: BLE001 - uninstalled checkout: fall back to source
        return "0.1.0"


BUILTIN_PLUGIN = HarnessPlugin(
    name="sabicrew",
    version=_package_version(),
    api_version=PLUGIN_API_VERSION,
    cli_command="seat",
    description="SabiRoute harness connector: seats for OpenCode, Claude Code, Codex",
)


def sabicrew_plugin() -> HarnessPlugin:
    """Entry-point factory for the built-in SabiCrew plugin."""
    return BUILTIN_PLUGIN


def _by_value_descriptor(value: Any) -> HarnessPlugin | None:
    """Coerce a same-shape descriptor from another package into ours.

    The standalone ``sabicrew`` distribution (SC-T7-01) carries its own
    ``HarnessPlugin`` dataclass with the same API-v1 fields: physical
    extraction severed the class identity. Shape parity by value is the
    established boundary rule (cf. the plugin-owned host contract types),
    so any object carrying name/version/api_version/cli_command (and an
    optional string description) is accepted and re-validated here.
    """
    names = ("name", "version", "api_version", "cli_command")
    if not all(hasattr(value, field) for field in names):
        return None
    name, version, api_version, cli_command = (
        getattr(value, field) for field in names
    )
    description = getattr(value, "description", "")
    if not all(
        isinstance(item, str)
        for item in (name, version, cli_command, description)
    ):
        return None
    if isinstance(api_version, bool) or not isinstance(api_version, int):
        return None
    return HarnessPlugin(
        name=name,
        version=version,
        api_version=api_version,
        cli_command=cli_command,
        description=description,
    )


def _coerce(candidate: Any, source: str) -> HarnessPlugin:
    """Resolve one loaded entry point to a descriptor, or refuse it closed."""
    if isinstance(candidate, HarnessPlugin):
        descriptor = candidate
    elif hasattr(candidate, "SABIROUTE_HARNESS_PLUGIN"):
        descriptor = candidate.SABIROUTE_HARNESS_PLUGIN
    elif hasattr(candidate, "get_harness_plugin"):
        descriptor = candidate.get_harness_plugin()
    elif callable(candidate):
        descriptor = candidate()
    else:
        shaped = _by_value_descriptor(candidate)
        if shaped is None:
            raise HarnessPluginError(
                f"{source}: entry point must be a HarnessPlugin, a factory "
                "returning one, or a module exposing "
                "SABIROUTE_HARNESS_PLUGIN / get_harness_plugin()"
            )
        descriptor = shaped
    if not isinstance(descriptor, HarnessPlugin):
        shaped = _by_value_descriptor(descriptor)
        if shaped is None:
            raise HarnessPluginError(
                f"{source}: did not resolve to a HarnessPlugin"
            )
        descriptor = shaped
    if descriptor.api_version != PLUGIN_API_VERSION:
        raise HarnessPluginError(
            f"{source}: plugin api_version {descriptor.api_version} is not "
            f"supported (host supports {PLUGIN_API_VERSION})"
        )
    return descriptor


def discover_plugins(
    discovered: Iterable[EntryPoint] | None = None,
) -> tuple[HarnessPlugin, ...]:
    """Return the built-in plugin plus every registered harness plugin.

    Registration is by entry point (``sabiroute.harness_plugins``). A broken
    or incompatible entry point fails discovery loudly rather than being
    skipped: a silently missing connector looks exactly like a connector
    that works but has nothing to say.
    """
    found: dict[str, HarnessPlugin] = {BUILTIN_PLUGIN.name: BUILTIN_PLUGIN}
    points = entry_points(group=ENTRY_POINT_GROUP) if discovered is None else discovered
    for point in points:
        try:
            loaded = point.load()
        except Exception as exc:  # noqa: BLE001 - re-raised closed below
            raise HarnessPluginError(f"{point.name}: failed to load: {exc}") from exc
        descriptor = _coerce(loaded, point.name)
        existing = found.get(descriptor.name)
        if existing is not None and existing != descriptor:
            # The standalone distribution ships the same plugin as the
            # built-in (SC-T7-01): name, version, API and command agree and
            # only the description wording differs. That is one plugin
            # registered twice, not a conflict — keep the built-in.
            if _same_registration(existing, descriptor):
                continue
            raise HarnessPluginError(
                f"{descriptor.name}: conflicting plugin registrations "
                f"({existing.version} vs {descriptor.version})"
            )
        found[descriptor.name] = descriptor
    return tuple(sorted(found.values(), key=lambda plugin: plugin.name))


def _same_registration(a: HarnessPlugin, b: HarnessPlugin) -> bool:
    """True when two descriptors name the same plugin identity."""
    return (
        a.version == b.version
        and a.api_version == b.api_version
        and a.cli_command == b.cli_command
    )


def plugins_root(explicit: str | Path | None = None) -> Path:
    """Tier 2 (SC-T2-01): repo ``plugins/`` folder, pinned and verified.

    R2-P02: the walk alone could land on another checkout's root and read
    the wrong catalogue. Resolution now honours an explicit path and
    ``SABIROUTE_PLUGINS_ROOT``, and raises when the result is not a plugins
    root rather than returning a directory that answers with nothing.
    """
    from .repo_roots import plugins_root as _pinned

    return _pinned(explicit)


def folder_plugins(root: Path | None = None) -> dict[str, dict[str, Any]]:
    """Tier 2 (SC-T2-01/04): catalogue entries from ``plugins/<name>/`` folders.

    Each folder may carry ``plugin.json`` with ``name``, ``version`` and
    ``description``; ``README.md`` presence is reported, never required.
    A malformed folder is reported, not hidden — but it never breaks
    entry-point discovery.
    """
    base = root if root is not None else plugins_root()
    found: dict[str, dict[str, Any]] = {}
    if not base.is_dir():
        return found
    for folder in sorted(p for p in base.iterdir() if p.is_dir()):
        name = folder.name
        entry: dict[str, Any] = {
            "name": name,
            "folder": folder.name,
            "folder_path": str(folder),
            "readme": "README.md" if (folder / "README.md").is_file() else None,
            "plugin_json": None,
            "error": None,
            "acp": None,
            "acp_error": None,
        }
        # SC-T7-06: ACP descriptor (acp.json or plugin.json#acp), validated
        # read-only; a refusal is reported by name, never breaks discovery.
        from .acp import _document_from_folder as _acp_doc
        from .acp import validate_descriptor

        _found = _acp_doc(folder)
        if _found is not None:
            _doc, _src = _found
            try:
                entry["acp"] = validate_descriptor(_doc, source=_src).as_dict()
            except ValueError as _exc:
                entry["acp_error"] = str(_exc)
        manifest = folder / "plugin.json"
        if manifest.is_file():
            try:
                payload = json.loads(manifest.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                entry["error"] = f"{manifest}: {exc}"
            else:
                if isinstance(payload, dict):
                    entry["plugin_json"] = payload
                    if isinstance(payload.get("name"), str) and payload["name"].strip():
                        entry["name"] = payload["name"]
                else:
                    entry["error"] = f"{manifest}: plugin.json must be an object"
        found[name] = entry
    return found


def plugin_catalogue(
    discovered: Iterable[EntryPoint] | None = None,
    *,
    root: Path | None = None,
) -> list[dict[str, Any]]:
    """Entry-point plugins merged with folder plugins (Tier 2, SC-T2-04).

    Folder-only plugins (present in ``plugins/`` but not yet installed)
    appear with ``registered: false`` so they are visible, not hidden.
    """
    folders = folder_plugins(root)
    by_name = {entry["name"]: entry for entry in folders.values()}
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for plugin in discover_plugins(discovered):
        seen.add(plugin.name)
        folder = folders.get(plugin.name) or by_name.get(plugin.name)
        row: dict[str, Any] = {
            "name": plugin.name,
            "version": plugin.version,
            "api_version": plugin.api_version,
            "cli_command": plugin.cli_command,
            "description": plugin.description,
            "registered": True,
            "acp": folder.get("acp") if folder else None,
            "acp_error": folder.get("acp_error") if folder else None,
            "folder": folder["folder"] if folder else None,
            "readme": folder["readme"] if folder else None,
            "error": folder["error"] if folder else None,
        }
        if folder and isinstance(folder.get("plugin_json"), dict):
            meta = folder["plugin_json"]
            if isinstance(meta.get("version"), str) and meta["version"].strip():
                row["folder_version"] = meta["version"]
        rows.append(row)
    for folder_name, entry in folders.items():
        if entry["name"] in seen or folder_name in seen:
            continue
        raw_meta = entry.get("plugin_json")
        folder_meta: dict[str, Any] = raw_meta if isinstance(raw_meta, dict) else {}
        rows.append(
            {
                "name": entry["name"],
                "version": folder_meta.get("version")
                if isinstance(folder_meta.get("version"), str)
                else None,
                "api_version": None,
                "acp": entry.get("acp"),
                "acp_error": entry.get("acp_error"),
                "cli_command": folder_meta.get("cli_command")
                if isinstance(folder_meta.get("cli_command"), str)
                else None,
                "description": folder_meta.get("description")
                if isinstance(folder_meta.get("description"), str)
                else "",
                "registered": False,
                "folder": entry["folder"],
                "readme": entry["readme"],
                "error": entry["error"],
            }
        )
    return sorted(rows, key=lambda r: str(r["name"]))


def merged_catalogue(
    *,
    plugins_dir: str | Path | None = None,
    registry_dir: str | Path | None = None,
) -> list[dict[str, Any]]:
    """One catalogue over both discovery systems (R2-P03).

    SabiRoute grew two disjoint catalogues: ``plugins/`` (folder and
    entry-point plugins, what ``sabiroute plugins`` prints) and ``registry/``
    (the static distribution index, what ``sabiroute registry list`` prints).
    ``sabicrew`` appeared only in the first; ``sabiroute-mcp``,
    ``chef-p-security-toolkit`` and ``sabiroute-demo-routes`` only in the
    second. An operator asking "what can I install" got two half answers.

    This returns one list. Every row carries ``source``: ``"plugin"`` for a
    discovered plugin, ``"registry"`` for a registry entry. A name present in
    both is one row with ``source: "both"``, so a duplicate is visible rather
    than silently doubled.

    A registry that cannot be read is reported as ``registry_error`` on the
    caller's side, never as an empty catalogue: "no entries" and "could not
    read the index" are different answers.
    """

    from .plugin_registry import RegistryError, load_index
    from .repo_roots import registry_root as _registry_root

    rows: list[dict[str, Any]] = []
    by_name: dict[str, dict[str, Any]] = {}

    for plugin in plugin_catalogue(
        root=Path(plugins_dir) if plugins_dir is not None else None
    ):
        row: dict[str, Any] = {
            "name": plugin.get("name"),
            "id": plugin.get("name"),
            "version": plugin.get("version"),
            "kind": "plugin",
            "category": "harness",
            "description": plugin.get("description") or "",
            "source": "plugin",
            "registered": plugin.get("registered"),
            "install_command": None,
            "artifact_uri": None,
            "license": None,
            "verified_at": None,
            "folder": plugin.get("folder"),
            "readme": plugin.get("readme"),
            "cli_command": plugin.get("cli_command"),
            "api_version": plugin.get("api_version"),
        }
        rows.append(row)
        by_name[str(row["name"])] = row

    index_path = Path(registry_dir) / "index.json" if registry_dir else (
        _registry_root() / "index.json"
    )
    try:
        index = load_index(index_path)
    except RegistryError:
        raise
    for entry in index.entries:
        name = str(entry.get("id") or entry.get("name") or "")
        existing = by_name.get(name)
        if existing is not None:
            existing["source"] = "both"
            existing["kind"] = entry.get("kind") or existing["kind"]
            existing["category"] = entry.get("category") or existing["category"]
            existing["install_command"] = entry.get("install_command")
            existing["artifact_uri"] = entry.get("artifact_uri")
            existing["license"] = entry.get("license")
            existing["verified_at"] = entry.get("verified_at")
            continue
        row = {
            "name": entry.get("name") or name,
            "id": name,
            "version": entry.get("version"),
            "kind": entry.get("kind"),
            "category": entry.get("category"),
            "description": entry.get("description") or "",
            "source": "registry",
            "registered": False,
            "install_command": entry.get("install_command"),
            "artifact_uri": entry.get("artifact_uri"),
            "license": entry.get("license"),
            "verified_at": entry.get("verified_at"),
            "folder": None,
            "readme": None,
            "cli_command": None,
            "api_version": None,
        }
        rows.append(row)
        by_name[name] = row

    return sorted(rows, key=lambda r: str(r["name"]))


def run_seat(argv: Sequence[str] | None = None) -> int:
    """Serve the plugin's ``seat`` command (lazy import avoids a cycle)."""
    from .host import run_seat_cli as run

    return run(argv)


def sabicrew_main(argv: Sequence[str] | None = None) -> int:
    """``sabicrew`` console script: the plugin's standalone entry point.

    ``--version`` is answered here, host-free, the same way the standalone
    distribution answers it; every other argument is the seat CLI.
    """
    import sys

    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] in ("--version", "version", "-V"):
        print(f"sabicrew {BUILTIN_PLUGIN.version}")
        return 0
    return run_seat(argv)


def _latest_release_version(releases_dir: Path) -> str | None:
    """Highest ``vX.Y.Z.md`` in a releases folder, or None (Tier 2)."""
    if not releases_dir.is_dir():
        return None
    found: list[tuple[tuple[int, ...], str]] = []
    for path in releases_dir.glob("v*.md"):
        raw = path.stem[1:]
        try:
            key = tuple(int(part) for part in raw.split("."))
        except ValueError:
            continue
        if len(key) == 3:
            found.append((key, raw))
    return max(found)[1] if found else None


def _release_commits_since(
    since_version: str | None, *, cwd: Path | None = None
) -> list[str]:
    """Merge-commit subjects since ``v<since_version>``, else recent history."""
    import subprocess

    repo = cwd or plugins_root().parent
    rng = f"v{since_version}..HEAD" if since_version else "HEAD"
    try:
        out = subprocess.run(
            ["git", "log", "--merges", "--first-parent", "--format=%s", rng],
            cwd=str(repo),
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    if out.returncode != 0:
        # No tag yet (first release): fall back to recent first-parent merges.
        try:
            out = subprocess.run(
                ["git", "log", "--merges", "--first-parent", "-30", "--format=%s"],
                cwd=str(repo),
                capture_output=True,
                text=True,
                check=False,
                timeout=30,
            )
        except (OSError, subprocess.SubprocessError):
            return []
    return [line.strip() for line in out.stdout.splitlines() if line.strip()]


def draft_release_note(
    name: str, *, root: Path | None = None, commits: list[str] | None = None
) -> tuple[Path, str, str]:
    """Draft ``releases/v<version>.md`` from the folder template (Tier 2).

    Returns ``(target, version, note_text)``. Raises ``ValueError`` with a
    typed message when the plugin folder/version/template is missing;
    never overwrites an existing release note.
    """
    base = root if root is not None else plugins_root()
    folder = base / name
    if not folder.is_dir():
        raise ValueError(f"plugin folder not found: {folder}")
    meta_path = folder / "plugin.json"
    if not meta_path.is_file():
        raise ValueError(f"plugin.json not found: {meta_path}")
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"{meta_path}: {exc}") from exc
    version = meta.get("version") if isinstance(meta, dict) else None
    if not isinstance(version, str) or not version.strip():
        raise ValueError(f"{meta_path}: version must be a non-empty string")
    version = version.strip()
    releases = folder / "releases"
    template = releases / "_template.md"
    if not template.is_file():
        raise ValueError(f"release template not found: {template}")
    target = releases / f"v{version}.md"
    if target.exists():
        raise ValueError(f"release note already exists: {target}")
    text = template.read_text(encoding="utf-8")
    text = text.replace("vX.Y.Z", f"v{version}", 1)
    since = _latest_release_version(releases)
    subjects = commits if commits is not None else _release_commits_since(since)
    bullets = "\n".join(f"- {s}" for s in subjects) if subjects else "- (fill in)"
    marker = "- Feature / fix bullets (PR numbers preferred)."
    if marker in text:
        text = text.replace(marker, bullets, 1)
    else:
        text += f"\n\n## Commits Since v{since or '0.0.0'}\n\n{bullets}\n"
    commits_marker = "- `<sha>` subject"
    if commits_marker in text:
        text = text.replace(commits_marker, bullets, 1)
    return target, version, text


def run_plugins_release_command(argv: Sequence[str] | None = None) -> int:
    """``sabiroute plugins release <name> [--dry-run]`` (Tier 2, SC-T2-03).

    Dry-run (or no flag) prints the draft note. ``--write`` writes
    ``plugins/<name>/releases/v<version>.md`` and refuses to overwrite.
    No tags, no GitHub release, no git writes in this slice.
    """
    args = list(sys.argv[1:] if argv is None else argv)
    positional = [a for a in args if not a.startswith("-")]
    flags = {a for a in args if a.startswith("-")}
    if args in (["-h"], ["--help"]):
        print(
            "Usage: sabiroute plugins release <name> [--dry-run|--write]\n\n"
            "Draft a per-plugin release note from merged PRs.\n"
            "Default (and --dry-run) prints only; --write creates the file."
        )
        return 0
    unknown = flags - {"--dry-run", "--write", "-h", "--help"}
    if unknown or len(positional) != 1 or len(args) > 3:
        print(
            "plugins release: usage: sabiroute plugins release <name> [--dry-run|--write]",
            file=sys.stderr,
        )
        return 2
    if "--dry-run" in flags and "--write" in flags:
        print("plugins release: --dry-run and --write are mutually exclusive", file=sys.stderr)
        return 2
    try:
        target, version, text = draft_release_note(positional[0])
    except ValueError as exc:
        print(f"plugins release: {exc}", file=sys.stderr)
        return 2
    if "--write" in flags:
        target.write_text(text, encoding="utf-8")
        print(f"wrote {target} (v{version})")
        return 0
    print(f"# dry-run: would write {target} (v{version})")
    print(text)
    return 0



def run_plugins_publish_command(argv: Sequence[str] | None = None) -> int:
    """``sabiroute plugins publish <name>`` (SC-T7-04).

    Default is a dry-run: prints the deterministic publish plan
    (tag, note hash, per-file manifest, plan digest) and writes
    nothing. ``--write`` stages the release locally (note + plan
    JSON) with immutability refusals; ``--verify`` recomputes every
    hash against the written plan.
    """
    args = list(sys.argv[1:] if argv is None else argv)
    if args in (["-h"], ["--help"]):
        print(
            "Usage: sabiroute plugins publish <name> [--write|--verify] "
            "[--expected-plan-sha256 HEX]\n\n"
            "Per-plugin publish plan (SC-T7-04). Default: dry-run plan print.\n"
            "--write stages note+plan (refuses overwrites); --verify checks hashes."
        )
        return 0
    flags = {a for a in args if a.startswith("-")}
    expected: str | None = None
    rest: list[str] = []
    i = 0
    while i < len(args):
        arg = args[i]
        if arg == "--expected-plan-sha256" and i + 1 < len(args):
            expected = args[i + 1]
            i += 2
            continue
        if arg.startswith("-"):
            i += 1
            continue
        rest.append(arg)
        i += 1
    allowed_flags = {"--write", "--verify", "--json", "--dry-run", "-h", "--help"}
    if flags - allowed_flags - {"--expected-plan-sha256"} or len(rest) != 1:
        print(
            "plugins publish: usage: sabiroute plugins publish <name> "
            "[--write|--verify] [--expected-plan-sha256 HEX]",
            file=sys.stderr,
        )
        return 2
    if "--write" in flags and "--verify" in flags:
        print("plugins publish: --write and --verify are mutually exclusive", file=sys.stderr)
        return 2
    from .plugin_publish import PublishRefused, build_publish_plan, publish, verify_published

    name = rest[0]
    as_json = "--json" in flags
    try:
        if "--verify" in flags:
            defects = verify_published(name)
            if as_json:
                print(json.dumps({"ok": not defects, "defects": defects}, indent=2, sort_keys=True))
            elif defects:
                for defect in defects:
                    print(f"plugins publish: {defect}", file=sys.stderr)
            else:
                print(f"plugins publish: {name} intact")
            return 0 if not defects else 1
        if "--write" in flags:
            note, plan_path, plan = publish(
                name, expected_plan_sha256=expected
            )
            print(f"published {plan['tag']}: {note} + {plan_path}")
            return 0
        plan = build_publish_plan(name)
        if as_json:
            print(json.dumps(plan, indent=2, sort_keys=True))
        else:
            print(f"dry-run publish plan for {plan['tag']}:")
            note_sha = plan["release_note_sha256"][:16]
            print(f"  release_note: {plan['release_note']} sha256={note_sha}…")
            print(f"  files: {len(plan['files'])}")
            print(f"  plan_sha256: {plan['plan_sha256']}")
        return 0
    except PublishRefused as exc:
        print(f"plugins publish: refused: {exc}", file=sys.stderr)
        return 2

def run_plugins_index_command(argv: Sequence[str] | None = None) -> int:
    """``sabiroute plugins index [--write|--check] [--json]`` (SC-T7-02).

    Default prints the generated index. ``--write`` regenerates
    ``plugins/index.json``; ``--check`` exits non-zero on any drift
    or validation defect and names each one.
    """
    args = list(sys.argv[1:] if argv is None else argv)
    flags = {a for a in args if a.startswith("-")}
    if args in (["-h"], ["--help"]):
        print(
            "Usage: sabiroute plugins index [--write|--check] [--json]\n\n"
            "Marketplace index (SC-T7-02): generate plugins/index.json from the\n"
            "folder catalogue, or --check that the checked-in index is current.\n"
            "Default prints the generated index (no write)."
        )
        return 0
    unknown = flags - {"--write", "--check", "--json", "-h", "--help"}
    positional = [a for a in args if not a.startswith("-")]
    if unknown or positional:
        print(
            "plugins index: usage: sabiroute plugins index [--write|--check] [--json]",
            file=sys.stderr,
        )
        return 2
    if "--write" in flags and "--check" in flags:
        print("plugins index: --write and --check are mutually exclusive", file=sys.stderr)
        return 2
    from .plugin_index import check_index, render_index, write_index

    root = plugins_root()
    as_json = "--json" in flags
    try:
        if "--check" in flags:
            ok, defects = check_index(root)
            if as_json:
                print(json.dumps({"ok": ok, "defects": defects}, indent=2, sort_keys=True))
            elif ok:
                print(f"plugins index: ok ({root / 'index.json'})")
            else:
                for defect in defects:
                    print(f"plugins index: {defect}", file=sys.stderr)
            return 0 if ok else 1
        if "--write" in flags:
            path = write_index(root)
            if as_json:
                print(json.dumps({"wrote": str(path)}, indent=2, sort_keys=True))
            else:
                print(f"wrote {path}")
            return 0
    except HarnessPluginError as exc:
        print(f"plugins index: {exc}", file=sys.stderr)
        return 2
    from .plugin_index import build_index

    try:
        print(render_index(build_index(plugin_catalogue(), root=root)))
    except HarnessPluginError as exc:
        print(f"plugins index: {exc}", file=sys.stderr)
        return 2
    return 0


def run_plugins_command(argv: Sequence[str] | None = None) -> int:
    """``sabiroute plugins``: list discovered harness plugins."""
    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] == "release":
        return run_plugins_release_command(args[1:])
    if args and args[0] == "index":
        return run_plugins_index_command(args[1:])
    if args and args[0] == "publish":
        return run_plugins_publish_command(args[1:])
    if args in (["-h"], ["--help"]):
        print(
            "Usage: sabiroute plugins [--json]\n"
            "       sabiroute plugins release <name> [--dry-run|--write]\n\n"
            "List harness-plane plugins; draft a per-plugin release note."
        )
        return 0
    if args not in ([], ["--json"]):
        print(f"plugins: unknown arguments: {' '.join(args)}", file=sys.stderr)
        return 2
    try:
        catalogue = plugin_catalogue()
    except HarnessPluginError as exc:
        print(f"plugins: {exc}", file=sys.stderr)
        return 2
    if args == ["--json"]:
        print(json.dumps(catalogue, indent=2, sort_keys=True))
        return 0
    for plugin in catalogue:
        status = "registered" if plugin["registered"] else "folder-only"
        version = plugin["version"] or "-"
        api = plugin["api_version"] if plugin["api_version"] is not None else "-"
        command = plugin["cli_command"] or "-"
        readme = plugin["readme"] or "-"
        print(
            f"{plugin['name']}\t{version}\tapi={api}"
            f"\tcommand={command}\t{status}\treadme={readme}\t{plugin['description']}"
        )
    return 0
