from __future__ import annotations

import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_mcp_is_an_optional_extra_and_default_app_imports_without_it() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))[
        "project"
    ]
    dependencies = project["dependencies"]
    extras = project["optional-dependencies"]
    assert not any(dependency.lower().startswith("mcp") for dependency in dependencies)
    assert "mcp>=2.4,<3" in extras["mcp"]

    script = """
import builtins
original_import = builtins.__import__
def import_without_mcp(name, *args, **kwargs):
    if name == "mcp" or name.startswith("mcp."):
        raise ModuleNotFoundError("optional MCP SDK intentionally unavailable")
    return original_import(name, *args, **kwargs)
builtins.__import__ = import_without_mcp
from sabiroute.main import create_app
create_app()
"""
    result = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        check=False,
        cwd=ROOT,
        env={**os.environ, "PYTHONPATH": str(ROOT / "src")},
    )
    assert result.returncode == 0, result.stderr


def test_root_wheel_manifest_excludes_external_plugin_tree_and_reviews_entrypoints() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    wheel_packages = project["tool"]["hatch"]["build"]["targets"]["wheel"]["packages"]
    assert wheel_packages == ["src/sabiroute"]
    assert all(not package.startswith("web/") for package in wheel_packages)
    wheel_roots = [ROOT / path for path in wheel_packages]

    external_plugin = ROOT / "plugins" / "sabiroute-mcp" / "src" / "sabiroute_mcp"
    assert external_plugin.is_dir()
    assert not any(
        external_plugin == package_root or package_root in external_plugin.parents
        for package_root in wheel_roots
    )

    scripts = project["project"]["scripts"]
    entry_points = project["project"]["entry-points"]["sabiroute.harness_plugins"]
    assert scripts == {
        "sabiroute": "sabiroute.main:main",
        "sabicrew": "sabiroute.harness.plugin:sabicrew_main",
    }
    assert entry_points == {
        "sabicrew": "sabiroute.harness.plugin:sabicrew_plugin",
    }


def test_compass_web_assets_are_excluded_but_supported_static_ui_is_copied() -> None:
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    dockerignore_lines = {
        line.strip()
        for line in (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    }

    assert re.search(r"(?m)^COPY web/ \./web/$", dockerfile)
    assert "web/compass/" in dockerignore_lines
    assert not re.search(r"(?m)^COPY web/compass(?:/|\s)", dockerfile)

    included_web_assets = (
        "web/index.html",
        "web/app.js",
        "web/styles.css",
        "web/dashboard/index.html",
        "web/dashboard/dashboard.js",
        "web/dashboard/dashboard.css",
        "web/dashboard/landing.css",
        "web/dashboard/landing.html",
        "web/dashboard/landing.js",
        "web/dashboard/styles.css",
        "web/dashboard/theme-boot.js",
    )
    excluded_compass_assets = (
        "web/compass/index.html",
        "web/compass/compass.js",
        "web/compass/compass.css",
        "web/compass/design-system.html",
    )
    assert all((ROOT / path).is_file() for path in included_web_assets)
    assert all((ROOT / path).is_file() for path in excluded_compass_assets)
    assert all(not path.startswith("web/compass/") for path in included_web_assets)
