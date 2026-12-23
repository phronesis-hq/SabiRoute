"""SabiCrew plugin boundary: discovery, closed failure, CLI, entry points."""

from __future__ import annotations

import json
import subprocess
import sys
import tomllib
from importlib.metadata import EntryPoint
from pathlib import Path
from unittest.mock import patch

import pytest

from sabiroute.harness.plugin import (
    BUILTIN_PLUGIN,
    ENTRY_POINT_GROUP,
    PLUGIN_API_VERSION,
    HarnessPlugin,
    HarnessPluginError,
    discover_plugins,
    draft_release_note,
    folder_plugins,
    plugin_catalogue,
    run_plugins_command,
    sabicrew_plugin,
)

REPO = Path(__file__).resolve().parents[1]


def _point(name: str, loader: object) -> EntryPoint:
    point = EntryPoint(name=name, value="tests.fake:value", group=ENTRY_POINT_GROUP)
    object.__setattr__(point, "load", loader)  # type: ignore[arg-type]
    return point


def _discover(points: list[EntryPoint]) -> tuple[HarnessPlugin, ...]:
    return discover_plugins(points)


def test_builtin_descriptor() -> None:
    plugin = sabicrew_plugin()
    assert plugin is BUILTIN_PLUGIN
    assert plugin.name == "sabicrew"
    assert plugin.api_version == PLUGIN_API_VERSION == 1
    assert plugin.cli_command == "seat"
    assert plugin.version


class _Module:
    SABIROUTE_HARNESS_PLUGIN = HarnessPlugin(
        name="mod-harness",
        version="1.0",
        api_version=PLUGIN_API_VERSION,
        cli_command="mod",
    )


class _WithGetter:
    @staticmethod
    def get_harness_plugin() -> HarnessPlugin:
        return HarnessPlugin(
            name="getter-harness",
            version="1.0",
            api_version=PLUGIN_API_VERSION,
            cli_command="getter",
        )


def test_discovery_factory_descriptor_and_module_attribute() -> None:
    external = HarnessPlugin(
        name="other-harness",
        version="2.0",
        api_version=PLUGIN_API_VERSION,
        cli_command="other",
    )
    plugins = _discover(
        [
            _point("other-harness", lambda: external),
            _point("mod-harness", lambda: _Module),
            _point("getter-harness", lambda: _WithGetter),
            _point("direct", lambda: BUILTIN_PLUGIN),
        ]
    )
    assert [p.name for p in plugins] == [
        "getter-harness",
        "mod-harness",
        "other-harness",
        "sabicrew",
    ]


def test_discovery_refuses_incompatible_api() -> None:
    bad = HarnessPlugin(name="bad", version="1", api_version=99, cli_command="bad")
    with pytest.raises(HarnessPluginError, match="api_version"):
        _discover([_point("bad", lambda: bad)])


def test_discovery_refuses_garbage() -> None:
    with pytest.raises(HarnessPluginError):
        _discover([_point("garbage", lambda: 42)])


def test_discovery_refuses_broken_load() -> None:
    def boom() -> object:
        raise ImportError("boom")

    with pytest.raises(HarnessPluginError, match="failed to load"):
        _discover([_point("broken", boom)])


def test_discovery_refuses_conflicting_registration() -> None:
    impostor = HarnessPlugin(
        name="sabicrew",
        version="9.9",
        api_version=PLUGIN_API_VERSION,
        cli_command="seat",
    )
    with pytest.raises(HarnessPluginError, match="conflicting"):
        _discover([_point("sabicrew", lambda: impostor)])


def test_discovery_accepts_by_value_descriptor_from_standalone() -> None:
    """The standalone distribution's own same-shape dataclass is accepted.

    ``sabicrew.plugin.HarnessPlugin`` is a different class (physical
    extraction severed the class identity) with the same API-v1 fields.
    """
    from dataclasses import dataclass

    @dataclass(frozen=True)
    class _ForeignDescriptor:
        name: str
        version: str
        api_version: int
        cli_command: str
        description: str = ""

    foreign = _ForeignDescriptor(
        name="byvalue-harness",
        version="0.1.0",
        api_version=PLUGIN_API_VERSION,
        cli_command="seat",
        description="standalone shape",
    )
    plugins = _discover([_point("byvalue-harness", lambda: foreign)])
    names = {p.name for p in plugins}
    assert "byvalue-harness" in names
    matched = next(p for p in plugins if p.name == "byvalue-harness")
    assert isinstance(matched, HarnessPlugin)
    assert matched.description == "standalone shape"

    bad_api = _ForeignDescriptor(
        name="bad-shape", version="1", api_version=99, cli_command="x"
    )
    with pytest.raises(HarnessPluginError, match="api_version"):
        _discover([_point("bad-shape", lambda: bad_api)])


def test_discovery_dedupes_same_identity_registration() -> None:
    """The standalone distribution re-registers the built-in sabicrew.

    Same name/version/api/command with different description wording is one
    plugin registered twice (SC-T7-01), not a conflict.
    """
    same = HarnessPlugin(
        name="sabicrew",
        version=BUILTIN_PLUGIN.version,
        api_version=PLUGIN_API_VERSION,
        cli_command="seat",
        description="SabiRoute harness connector (standalone distribution)",
    )
    plugins = _discover([_point("sabicrew", lambda: same)])
    assert [p.name for p in plugins] == ["sabicrew"]
    assert plugins[0] is BUILTIN_PLUGIN

    other_command = HarnessPlugin(
        name="sabicrew",
        version=BUILTIN_PLUGIN.version,
        api_version=PLUGIN_API_VERSION,
        cli_command="other",
    )
    with pytest.raises(HarnessPluginError, match="conflicting"):
        _discover([_point("sabicrew", lambda: other_command)])


def test_descriptor_rejects_empty_fields() -> None:
    with pytest.raises(HarnessPluginError):
        HarnessPlugin(name=" ", version="1", api_version=1, cli_command="x")


def test_plugins_command_json_text_and_unknown(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert run_plugins_command(["--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload[0]["name"] == "sabicrew"
    assert payload[0]["cli_command"] == "seat"

    assert run_plugins_command([]) == 0
    assert "sabicrew" in capsys.readouterr().out

    assert run_plugins_command(["--bogus"]) == 2
    assert "unknown arguments" in capsys.readouterr().err


def test_plugins_catalogue_merges_folder_and_entry_points(tmp_path: Path) -> None:
    # Tier 2 (SC-T2-01/04): folder-only plugins stay visible; a folder
    # matching a registered plugin attaches README/version without
    # hiding the entry-point truth.
    root = tmp_path / "plugins"
    (root / "sabicrew").mkdir(parents=True)
    (root / "sabicrew" / "README.md").write_text("# sabicrew\n", encoding="utf-8")
    (root / "sabicrew" / "plugin.json").write_text(
        json.dumps({"name": "sabicrew", "version": "0.1.0"}), encoding="utf-8"
    )
    (root / "drafty").mkdir()
    (root / "drafty" / "plugin.json").write_text(
        json.dumps({"name": "drafty", "version": "0.0.1", "description": "draft"}),
        encoding="utf-8",
    )
    (root / "broken").mkdir()
    (root / "broken" / "plugin.json").write_text("{nope", encoding="utf-8")

    folders = folder_plugins(root)
    assert folders["sabicrew"]["readme"] == "README.md"
    assert folders["broken"]["error"]

    rows = {row["name"]: row for row in plugin_catalogue([], root=root)}
    assert rows["sabicrew"]["registered"] is True
    assert rows["sabicrew"]["readme"] == "README.md"
    assert rows["sabicrew"]["folder_version"] == "0.1.0"
    assert rows["drafty"]["registered"] is False
    assert rows["drafty"]["version"] == "0.0.1"
    assert rows["broken"]["registered"] is False
    assert rows["broken"]["error"]


def test_plugins_folder_ships_sabicrew_layout() -> None:
    # Tier 2 (SC-T2-01/02): the repo plugins/ folder itself is the
    # contract — README, plugin.json, CHANGELOG, releases template+note.
    base = REPO / "plugins" / "sabicrew"
    assert (base / "README.md").is_file()
    assert (base / "CHANGELOG.md").is_file()
    assert (base / "releases" / "_template.md").is_file()
    assert (base / "releases" / "v0.1.0.md").is_file()
    meta = json.loads((base / "plugin.json").read_text(encoding="utf-8"))
    assert meta["name"] == "sabicrew"
    assert meta["api_version"] == PLUGIN_API_VERSION


def test_release_factory_drafts_and_refuses_overwrite(tmp_path: Path) -> None:
    # Tier 2 (SC-T2-03): draft from template + commits; never overwrite.
    root = tmp_path / "plugins"
    folder = root / "demo"
    (folder / "releases").mkdir(parents=True)
    (folder / "plugin.json").write_text(
        json.dumps({"name": "demo", "version": "1.2.0"}), encoding="utf-8"
    )
    (folder / "releases" / "_template.md").write_text(
        "# Demo vX.Y.Z\n\n## Included In This Release\n\n"
        "- Feature / fix bullets (PR numbers preferred).\n\n"
        "## Commits Included\n\n- `<sha>` subject\n",
        encoding="utf-8",
    )
    target, version, text = draft_release_note(
        "demo", root=root, commits=["feat(x): thing (#9)"]
    )
    assert version == "1.2.0"
    assert target == folder / "releases" / "v1.2.0.md"
    assert "# Demo v1.2.0" in text
    assert "- feat(x): thing (#9)" in text
    assert not target.exists()

    target.write_text(text, encoding="utf-8")
    with pytest.raises(ValueError, match="already exists"):
        draft_release_note("demo", root=root, commits=[])


def test_release_command_dry_run_and_usage(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    # Tier 2 (SC-T2-03): --dry-run prints and writes nothing; bad usage -> 2.
    root = tmp_path / "plugins"
    folder = root / "demo"
    (folder / "releases").mkdir(parents=True)
    (folder / "plugin.json").write_text(
        json.dumps({"name": "demo", "version": "2.0.0"}), encoding="utf-8"
    )
    (folder / "releases" / "_template.md").write_text(
        "# Demo vX.Y.Z\n\n- Feature / fix bullets (PR numbers preferred).\n",
        encoding="utf-8",
    )
    with patch("sabiroute.harness.plugin.plugins_root", return_value=root):
        assert run_plugins_command(["release", "demo", "--dry-run"]) == 0
        assert run_plugins_command(["release", "demo", "--bogus"]) == 2
        assert run_plugins_command(["release"]) == 2
    out = capsys.readouterr().out
    assert "dry-run" in out
    assert "# Demo v2.0.0" in out
    assert not (folder / "releases" / "v2.0.0.md").exists()


def test_plugins_command_surfaces_discovery_failure(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with patch(
        "sabiroute.harness.plugin.discover_plugins",
        side_effect=HarnessPluginError("kaboom"),
    ):
        assert run_plugins_command(["--json"]) == 2
    assert "kaboom" in capsys.readouterr().err


def test_sabicrew_main_delegates_to_seat_run() -> None:
    from sabiroute.harness.plugin import sabicrew_main

    with patch("sabiroute.seat_cli.run", return_value=7) as run:
        assert sabicrew_main(["registry"]) == 7
    run.assert_called_once_with(["registry"])


def test_sabicrew_main_answers_version_without_host(capsys) -> None:
    """``sabicrew --version`` prints a version, not the seat usage text."""
    from sabiroute.harness.plugin import sabicrew_main

    assert sabicrew_main(["--version"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("sabicrew ")
    assert "Usage:" not in out


def test_pyproject_registers_plugin_and_script() -> None:
    data = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
    assert data["project"]["scripts"]["sabicrew"] == (
        "sabiroute.harness.plugin:sabicrew_main"
    )
    groups = data["project"]["entry-points"]
    assert groups["sabiroute.harness_plugins"]["sabicrew"] == (
        "sabiroute.harness.plugin:sabicrew_plugin"
    )


def test_harness_couples_to_host_only_through_facade() -> None:
    """Every module outside harness/host.py must stay host-import free.

    Aggregate relative imports (``from ..``) or absolute ``sabiroute.``
    imports of sibling gateway modules are the extraction-blocking shape;
    ``harness/host.py`` is the single sanctioned exception (it also
    hosts the lazy seat-CLI dispatch the plugin delegates to).
    """
    harness_dir = REPO / "src" / "sabiroute" / "harness"
    offenders: list[str] = []
    for module in sorted(harness_dir.glob("*.py")):
        if module.name == "host.py":
            continue
        text = module.read_text(encoding="utf-8")
        for lineno, line in enumerate(text.splitlines(), start=1):
            stripped = line.strip()
            if stripped.startswith("from ..") or stripped.startswith(
                "from sabiroute."
            ):
                offenders.append(f"{module.name}:{lineno}: {stripped}")
    assert offenders == []


def test_host_contract_types_are_plugin_owned_not_gateway_reexports() -> None:
    """host.py must define its own contract types, not alias gateway ones.

    Identity re-exports were the extraction-blocking shape: severing the
    plugin would have forced copies. The contract types are plugin-owned;
    gateway adapters in seat_cli convert at the boundary.
    """
    import sabiroute.harness.host as host
    from sabiroute.config.models import HarnessPlaneSettings as GatewaySettings
    from sabiroute.evidence import CapabilityEvidence as GatewayEvidence
    from sabiroute.evidence import CapabilityResolution as GatewayResolution
    from sabiroute.security.keys import ApiKeyBudget as GatewayBudget
    from sabiroute.security.keys import ApiKeyRateLimit as GatewayLimit
    from sabiroute.security.keys import ApiKeyRecord as GatewayRecord

    assert host.SeatKeyBudget is not GatewayBudget
    assert host.SeatKeyRateLimit is not GatewayLimit
    assert host.SeatKeyRecord is not GatewayRecord
    assert host.CapabilityResolution is not GatewayResolution
    assert GatewaySettings is not host.HarnessPlaneView
    # The gateway evidence class is not the plugin checker protocol.
    assert GatewayEvidence is not host.CapabilityChecker


def test_host_contract_validation_and_settings_projection() -> None:
    from decimal import Decimal

    import pytest

    from sabiroute.config.models import HarnessPlaneSettings
    from sabiroute.harness.host import (
        HarnessPlaneView,
        SeatKeyBudget,
        SeatKeyRateLimit,
    )

    with pytest.raises(ValueError):
        SeatKeyBudget()
    with pytest.raises(ValueError):
        SeatKeyBudget(daily_cost_usd=Decimal("0"))
    with pytest.raises(ValueError):
        SeatKeyRateLimit(requests_per_minute=0, burst_capacity=1)
    assert SeatKeyBudget(daily_tokens=10).daily_tokens == 10

    view = HarnessPlaneView.from_settings(
        HarnessPlaneSettings(enabled=True, seat_key_ttl_seconds=60, max_seats_per_project=2)
    )
    assert view.enabled is True
    assert view.seat_key_ttl_seconds == 60
    assert view.max_seats_per_project == 2
    assert view.registry_paths == ()
    assert HarnessPlaneView.from_settings(view) is view


def test_plugin_imports_without_gateway_modules() -> None:
    """Importing the plugin must not load any non-harness sabiroute module.

    Runs in a clean subprocess (the test session itself has already loaded
    gateway modules). The plugin packages import cleanly; seat_cli and
    seat_host (the host side of the seam) stay unloaded.
    """
    code = (
        "import sys\n"
        "import sabiroute.harness\n"
        "import sabiroute.harness.conformance\n"
        "import sabiroute.harness.host\n"
        "import sabiroute.harness.plugin\n"
        "import sabiroute.harness.seats\n"
        "import sabiroute.harness.supervisor\n"
        "import sabiroute.harness.telemetry\n"
        "loaded = sorted(\n"
        "    m for m in sys.modules\n"
        "    if m.startswith('sabiroute.') and not m.startswith('sabiroute.harness')\n"
        ")\n"
        "print('|'.join(loaded))\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=False,
        cwd=str(REPO),
        env={"PYTHONPATH": str(REPO / "src"), "PATH": "/usr/bin:/bin"},
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == ""
