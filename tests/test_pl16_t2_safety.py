"""PL-16 T2: secret-pattern scan, safe paths, no-write proof, network isolation."""

from __future__ import annotations

import hashlib
import socket
from pathlib import Path

import pytest

from sabiroute.setup_cli import analyze_source, safe_doctor_path, scan_secrets

SECRET = "sk-" + "live" + "examplevalue1234567890"
CONFIG_WITH_SECRET = f"""\
model_list:
  - model_name: a
    litellm_params:
      model: openai/x
      api_key: {SECRET}
  - model_name: b
    litellm_params:
      model: openai/y
      api_key: os.environ/OPENAI_API_KEY
"""


def test_secret_values_never_emitted_env_refs_pass(tmp_path: Path) -> None:
    src = tmp_path / "config.yaml"
    src.write_text(CONFIG_WITH_SECRET)
    report = analyze_source(src, kind="config")
    blob = report.render_text() + str(report.as_dict())
    assert SECRET not in blob
    hits = [f for f in report.findings if f.code == "secret_pattern"]
    assert len(hits) == 1
    assert hits[0].loc == "$.model_list[0].litellm_params.api_key"
    assert hits[0].severity == "error"


def test_scan_secrets_direct() -> None:
    findings = scan_secrets({"a": {"k": SECRET}, "ok": "os.environ/X", "n": 1})
    assert [f.loc for f in findings] == ["$.a.k"]
    assert SECRET not in findings[0].message


def test_traversal_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        safe_doctor_path(tmp_path / ".." / "etc" / "passwd.yaml")
    report = analyze_source(tmp_path / ".." / "x.yaml", kind="config")
    assert [f.code for f in report.findings] == ["unsafe_path"]


def test_symlink_refused(tmp_path: Path) -> None:
    real = tmp_path / "real.yaml"
    real.write_text("model_list: []\n")
    link = tmp_path / "link.yaml"
    link.symlink_to(real)
    with pytest.raises(ValueError):
        safe_doctor_path(link)
    report = analyze_source(link, kind="config")
    assert [f.code for f in report.findings] == ["unsafe_path"]


def test_analysis_leaves_files_unchanged(tmp_path: Path) -> None:
    src = tmp_path / "config.yaml"
    src.write_text(CONFIG_WITH_SECRET)
    before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in tmp_path.iterdir()}
    mtimes = {p.name: p.stat().st_mtime_ns for p in tmp_path.iterdir()}
    analyze_source(src, kind="config")
    after = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in tmp_path.iterdir()}
    assert after == before
    assert {p.name: p.stat().st_mtime_ns for p in tmp_path.iterdir()} == mtimes


def test_zero_network_calls(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*args: object, **kwargs: object) -> None:
        raise AssertionError("doctor attempted a network call")

    monkeypatch.setattr(socket, "create_connection", boom)
    monkeypatch.setattr(socket.socket, "connect", boom)  # type: ignore[attr-defined]
    src = tmp_path / "config.yaml"
    src.write_text(CONFIG_WITH_SECRET)
    report = analyze_source(src, kind="config")  # must not raise
    assert report.findings  # analysis still ran
