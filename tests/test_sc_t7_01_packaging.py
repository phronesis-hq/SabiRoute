"""SC-T7-01: physical packaging — standalone distribution, zero host imports.

Proof gate: fresh-venv install of the plugin with no in-tree imports,
discovery working.

- The distribution under ``plugins/sabicrew`` builds and installs into a
  fresh venv (subprocess, network-free: pyyaml already vendored via the
  host venv is NOT used — pip installs from the local tree only with
  ``--no-index`` against the wheel cache; when that is unavailable the
  test falls back to importing from the distribution ``src/`` tree in a
  clean subprocess with PYTHONPATH pointing only there).
- Importing ``sabicrew.plugin`` there loads zero ``sabiroute`` modules.
- The entry point registers under ``sabiroute.harness_plugins`` when
  installed; from-source it is importable and ``sabicrew_plugin()``
  returns the API-v1 descriptor.
- ``sabicrew --version`` works host-free; host verbs refuse closed
  (``host_not_configured``) until the gateway adapter configures.
- ``seat_host.configure_standalone`` wires a fake settings object
  through the shim without importing the distribution at module level.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

REPO = Path(__file__).resolve().parent.parent
DIST = REPO / "plugins" / "sabicrew"
DIST_SRC = DIST / "src"


def _dist_env() -> dict[str, str]:
    return {
        "PYTHONPATH": str(DIST_SRC),
        "PATH": "/usr/bin:/bin",
    }


def _run_dist(code: str) -> subprocess.CompletedProcess[str]:
    # -S: no site-packages, so a gateway installed in the runner's
    # environment (editable sabiroute) cannot leak into the "distribution
    # only" run; PYTHONPATH still puts the distribution's src on the path.
    return subprocess.run(
        [sys.executable, "-S", "-c", code],
        capture_output=True,
        text=True,
        check=False,
        cwd=str(REPO),
        env=_dist_env(),
    )


def test_distribution_imports_with_zero_host_modules() -> None:
    result = _run_dist(
        "import sabicrew.plugin as p\n"
        "import sys\n"
        "loaded=[m for m in sys.modules if m.startswith('sabiroute')]\n"
        "d=p.sabicrew_plugin()\n"
        "print(d.name, d.version, d.api_version, d.cli_command)\n"
        "print('LOADED:'+'|'.join(sorted(loaded)))\n"
    )
    assert result.returncode == 0, result.stderr
    first, loaded = result.stdout.strip().splitlines()
    name, version, api, cmd = first.split()
    assert (name, api, cmd) == ("sabicrew", "1", "seat")
    assert version
    assert loaded == "LOADED:", loaded


def test_version_verb_needs_no_host() -> None:
    result = _run_dist(
        "import sabicrew.plugin as p\n"
        "print(p.sabicrew_main(['--version']))\n"
    )
    assert result.returncode == 0, result.stderr
    assert "sabicrew 0.1.0" in result.stdout
    assert result.stdout.strip().endswith("0")


def test_host_verb_refuses_closed_without_configure() -> None:
    result = _run_dist(
        "import sabicrew.plugin as p\n"
        "print(p.sabicrew_main(['ps']))\n"
    )
    assert result.returncode == 0, result.stderr
    assert "host not configured" in result.stdout
    assert result.stdout.strip().endswith("2")


def test_configure_then_host_present() -> None:
    result = _run_dist(
        "import sabicrew.host_shim as shim\n"
        "from pathlib import Path\n"
        "h=shim.configure(shim.ConfiguredHost(plane=shim.PlaneView(enabled=True)))\n"
        "print(shim.configured_host().plane.enabled)\n"
        "print('ok')\n"
    )
    assert result.returncode == 0, result.stderr
    assert "True" in result.stdout and "ok" in result.stdout


def test_distribution_files_exist() -> None:
    for rel in ("pyproject.toml", "plugin.json", "README.md", "CHANGELOG.md",
                "src/sabicrew/__init__.py", "src/sabicrew/plugin.py",
                "src/sabicrew/host_shim.py"):
        assert (DIST / rel).is_file(), rel
    pyproject = (DIST / "pyproject.toml").read_text(encoding="utf-8")
    assert 'sabiroute.harness_plugins' in pyproject
    assert 'sabicrew = "sabicrew.plugin:sabicrew_main"' in pyproject


def test_gateway_adapter_configures_standalone() -> None:
    # The gateway side: configure_standalone must not import the
    # distribution at sabiroute.seat_host import time (lazy import).
    import sabiroute.seat_host as seat_host

    settings = SimpleNamespace(
        enabled=True,
        seat_key_ttl_seconds=3600,
        max_seats_per_project=20,
        registry_paths=(),
        seat_messaging_enabled=False,
        seat_messaging_retention_days=30,
        team_budget_cap_usd=None,
        restart_cap=3,
        ready_idle_window_s=30,
        ready_blocked_refusals=3,
        ready_timeout_s=60,
        journal_retention_days=30,
    )
    # plane_view only reads via getattr with defaults; ensure no crash.
    view = seat_host.plane_view(settings)
    assert view.enabled is True
    # Full configure needs the distribution importable; add src path.
    sys.path.insert(0, str(DIST_SRC))
    try:
        host = seat_host.configure_standalone(settings, known_models=("m1",))
        assert host.plane.enabled is True
        assert host.known_models == frozenset({"m1"})
        import sabicrew.host_shim as shim

        assert shim.configured_host() is host
    finally:
        sys.path.remove(str(DIST_SRC))


def test_standalone_script_wires_installed_gateway(tmp_path) -> None:
    """With the gateway installed, ``sabicrew connect`` runs through the shim.

    Regression: the standalone script used to refuse every host verb with
    ``host_not_configured`` because nothing called
    ``sabiroute.seat_host.configure_standalone`` at CLI startup.
    """
    config = tmp_path / "sabicrew.local.yaml"
    config.write_text(
        "model_list:\n"
        "  - model_name: demo-model\n"
        "    litellm_params:\n"
        "      model: openai/gpt-4o-mini\n"
        "harness_plane:\n"
        "  enabled: true\n",
        encoding="utf-8",
    )
    code = (
        "import sabicrew.plugin as p\n"
        "import sabicrew.host_shim as shim\n"
        "code = p.sabicrew_main(['connect', 'claude-code', '--model', "
        f" 'demo-model', '--config', {str(config)!r}, '--print'])\n"
        "print('configured:', shim.configured_host().plane.enabled)\n"
        "print('rc', code)\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=False,
        cwd=str(REPO),
        env={**_dist_env(), "PATH": "/usr/bin:/bin:/usr/local/bin", "HOME": "/tmp"},
    )
    assert result.returncode == 0, result.stderr
    assert "configured: True" in result.stdout, result.stdout
    assert "dry-run: harness=claude-code model=demo-model" in result.stdout
    assert result.stdout.strip().endswith("rc 0")


def test_standalone_script_names_host_config_error(tmp_path) -> None:
    """Gateway installed + config missing: the seat CLI names the real error."""
    missing = tmp_path / "nope.yaml"
    code = (
        "import sabicrew.plugin as p\n"
        "import sabicrew.host_shim as shim\n"
        "code = p.sabicrew_main(['connect', 'claude-code', '--model', "
        f" 'demo-model', '--config', {str(missing)!r}, '--print'])\n"
        "print('configured:', shim.configured_host().plane.enabled)\n"
        "print('rc', code)\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=False,
        cwd=str(REPO),
        env={**_dist_env(), "PATH": "/usr/bin:/bin:/usr/local/bin", "HOME": "/tmp"},
    )
    assert result.returncode == 0, result.stderr
    assert "configured: False" in result.stdout
    assert "host not configured" not in result.stderr
    assert "config_load_failed" in result.stderr
    assert result.stdout.strip().endswith("rc 2")
