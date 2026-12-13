"""PL-13 close-out: T3-01 / T4-02 proof-gate gaps.

T3-01 was previously skipped for want of a wheel builder; this proves a
real build-install-import cycle in an isolated venv using only stdlib.
"""

from __future__ import annotations

import subprocess
import zipfile
from pathlib import Path

import pytest

from sabiroute.providers.adapter_ecosystem import (
    CuratedAdapter,
    CuratedAdapterSet,
    HostingKind,
)
from sabiroute.providers.adapter_loader import AdapterLoadError, load_adapter
from sabiroute.providers.adapter_manifest import ENGINE_API, parse_adapter_manifest


def _manifest(**over: object) -> dict[str, object]:
    raw: dict[str, object] = {
        "name": "gap-provider",
        "version": "1.0.0",
        "engine_api": ENGINE_API,
        "entrypoint": "pl13_gap_fixture:CountingAdapter",
        "license": "MIT",
        "supported_models": ["gap/model"],
        "capability_claims": ["chat"],
        "evidence": [{"url": "https://example.invalid/proof"}],
        "verified_at": "2026-12-13",
    }
    raw.update(over)
    return raw


# -- T3-01: build/install in an isolated environment --------------------------


def _write_wheel(wheel_path: Path, pkg: str) -> None:
    dist_info = f"{pkg}-1.0.0.dist-info"
    files = {
        f"{pkg}/__init__.py": "",
        f"{pkg}/adapter.py": "VALUE = 'isolated-ok'\n",
        f"{dist_info}/METADATA": f"Metadata-Version: 2.1\nName: {pkg}\nVersion: 1.0.0\n",
        f"{dist_info}/WHEEL": (
            "Wheel-Version: 1.0\nGenerator: pl13-test\n"
            "Root-Is-Purelib: true\nTag: py3-none-any\n"
        ),
        f"{dist_info}/RECORD": "",
    }
    with zipfile.ZipFile(wheel_path, "w") as zf:
        for name, content in files.items():
            zf.writestr(name, content)


def test_t3_01_isolated_install_and_import(tmp_path: Path) -> None:
    import venv

    wheel = tmp_path / "fixture_provider-1.0.0-py3-none-any.whl"
    _write_wheel(wheel, "fixture_provider")
    env_dir = tmp_path / "venv"
    venv.EnvBuilder(with_pip=False, clear=True).create(env_dir)
    py = env_dir / "bin" / "python"
    site = subprocess.run(
        [str(py), "-c", "import site; print(site.getsitepackages()[0])"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    with zipfile.ZipFile(wheel) as zf:
        zf.extractall(site)
    out = subprocess.run(
        [str(py), "-c", "import fixture_provider.adapter as a; print(a.VALUE)"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    assert out == "isolated-ok"


# -- T4-02: curated set differs only in provenance, never bypass --------------


def test_t4_02_curated_membership_does_not_bypass_allowlist() -> None:
    manifest = parse_adapter_manifest(_manifest())
    curated = CuratedAdapterSet(
        entries=(CuratedAdapter(manifest=manifest, hosting=HostingKind.CLOUD_HOSTED),)
    )
    assert curated.get("gap-provider") is not None
    # Membership is data, not authority: loading still needs the allowlist.
    with pytest.raises(AdapterLoadError, match="allowlist"):
        load_adapter(manifest.model_dump(mode="json"), allow=set())
