"""SC-T6-03: ADR-005 Option C delegate sandbox backends.

Proof bar: a sandboxed seat *escapes fail in test* — the wrapped child
cannot write outside its home/cwd or read sensitive dirs on macOS
(Seatbelt, live), and declared==enforced: a ``sandbox`` declaration on a
host with no backend is refused in the supervisor, never downgraded.
"""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fs008_support import make_harness, opencode_manifest, up_default

from sabiroute.harness.isolation import (
    IsolationEvidence,
    SandboxRefused,
    bubblewrap_argv,
    check,
    isolation_label,
    plan_wrap,
    sandbox_evidence,
    seatbelt_profile,
)
from sabiroute.harness.supervisor import SupervisorRefused
from sabiroute.harness.validator import validate_manifest

SEATBELT = shutil.which("sandbox-exec")


def _evidence(level: str) -> IsolationEvidence:
    return IsolationEvidence(
        level=level,  # type: ignore[arg-type]
        evidence=(f"fake {level}",),
        detected_at=datetime.now(UTC),
    )


# --- level semantics ---------------------------------------------------------

def test_sandbox_sits_between_process_and_container() -> None:
    assert check("sandbox", _evidence("process")).allowed is False
    assert check("sandbox", _evidence("sandbox")).allowed is True
    assert check("sandbox", _evidence("container")).allowed is True
    assert "OS-enforced" in isolation_label("sandbox")


def test_validator_accepts_sandbox_rejects_unknown() -> None:
    assert not any("isolation" in e for e in validate_manifest({"isolation": "sandbox"}))
    assert any("isolation" in e for e in validate_manifest({"isolation": "firejail"}))


# --- wrap builders -----------------------------------------------------------

def test_plan_wrap_none_unless_declared_sandbox(tmp_path: Path) -> None:
    assert plan_wrap(["/bin/true"], declared="process", home=tmp_path, cwd=tmp_path) is None
    assert plan_wrap(["/bin/true"], declared="none", home=tmp_path, cwd=tmp_path) is None


def test_plan_wrap_linux_no_backend_refuses(tmp_path: Path) -> None:
    with pytest.raises(SandboxRefused, match="no bwrap"):
        plan_wrap(
            ["/bin/true"], declared="sandbox", home=tmp_path, cwd=tmp_path,
            platform="Linux", which=lambda _n: None,
        )


def test_plan_wrap_linux_bwrap_argv(tmp_path: Path) -> None:
    wrap = plan_wrap(
        ["/bin/true"], declared="sandbox", home=tmp_path, cwd=tmp_path,
        platform="Linux", which=lambda n: "/usr/bin/bwrap" if n == "bwrap" else None,
    )
    assert wrap is not None and wrap.backend == "bubblewrap"
    assert wrap.argv[0] == "/usr/bin/bwrap"
    assert "--unshare-all" in wrap.argv
    assert "/bin/true" in wrap.argv


def test_bubblewrap_binds_only_home_and_cwd(tmp_path: Path) -> None:
    argv = bubblewrap_argv(["/bin/true"], home=tmp_path / "h", cwd=tmp_path / "p")
    binds = [argv[i + 1] for i, a in enumerate(argv) if a in ("--bind", "--ro-bind")]
    assert str(tmp_path / "h") in binds and str(tmp_path / "p") in binds


def test_sandbox_evidence_merges_without_downgrade(tmp_path: Path) -> None:
    wrap = plan_wrap(
        ["/bin/true"], declared="sandbox", home=tmp_path, cwd=tmp_path,
        platform="Linux", which=lambda n: "/usr/bin/bwrap" if n == "bwrap" else None,
    )
    assert wrap is not None
    merged = sandbox_evidence(wrap, _evidence("process"))
    assert merged.level == "sandbox"
    assert any("bwrap" in line for line in merged.evidence)
    # A container envelope stays stronger than the wrap.
    assert sandbox_evidence(wrap, _evidence("container")).level == "container"


# --- live Seatbelt enforcement (the escape proof) ----------------------------

@pytest.mark.skipif(SEATBELT is None, reason="sandbox-exec unavailable (not macOS)")
def test_seatbelt_wrap_confines_writes_and_sensitive_reads(tmp_path: Path) -> None:
    home = tmp_path / "seat-home"
    home.mkdir()
    wrap = plan_wrap(
        ["/usr/bin/touch", str(home / "ok.txt")],
        declared="sandbox", home=home, cwd=tmp_path,
    )
    assert wrap is not None and "Seatbelt" in wrap.backend or "sandbox" in wrap.backend
    r = subprocess.run(wrap.argv, capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    assert (home / "ok.txt").exists()

    # Escape attempt 1: write outside home+cwd must fail.
    wrap_escape = plan_wrap(
        ["/usr/bin/touch", str(tmp_path.parent / "sb-escape.txt")],
        declared="sandbox", home=home, cwd=tmp_path,
    )
    assert wrap_escape is not None
    r2 = subprocess.run(wrap_escape.argv, capture_output=True, text=True, timeout=30)
    assert r2.returncode != 0
    assert not (tmp_path.parent / "sb-escape.txt").exists()

    # Escape attempt 2: read a sensitive dir must fail.
    wrap_read = plan_wrap(
        ["/bin/ls", str(Path.home() / ".ssh")],
        declared="sandbox", home=home, cwd=tmp_path,
    )
    assert wrap_read is not None
    r3 = subprocess.run(wrap_read.argv, capture_output=True, text=True, timeout=30)
    assert r3.returncode != 0


def test_seatbelt_profile_shape(tmp_path: Path) -> None:
    profile = seatbelt_profile(home=tmp_path / "h", cwd=tmp_path / "p")
    assert "(version 1)" in profile
    assert "deny file-write-data" in profile
    assert "deny network*" in profile
    assert ".ssh" in profile


# --- supervisor gate ---------------------------------------------------------

def test_supervisor_refuses_sandbox_when_backend_missing(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    h.daemon.options.isolation_probe = lambda: _evidence("sandbox")
    h.daemon.options.sandbox_wrap = lambda *a, **k: (_ for _ in ()).throw(
        SandboxRefused("declared isolation 'sandbox' but no backend")
    )
    manifest = replace(opencode_manifest(), isolation="sandbox")
    with pytest.raises(SupervisorRefused) as exc:
        up_default(h, manifest=manifest)
    assert exc.value.code == "sandbox_unavailable"
    assert h.spawner.spawned == []  # refused before any process exists


def test_supervisor_wraps_sandbox_seat_and_records_backend(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    h.daemon.options.isolation_probe = lambda: _evidence("sandbox")

    def fake_wrap(argv, *, declared, home, cwd):  # type: ignore[no-untyped-def]
        from sabiroute.harness.isolation import SandboxWrap

        return SandboxWrap(
            argv=["sandbox-exec", "-p", "PROFILE", "--", *argv],
            backend="seatbelt (test)",
            evidence=("fake wrap",),
        )

    h.daemon.options.sandbox_wrap = fake_wrap
    manifest = replace(opencode_manifest(), isolation="sandbox")
    row = up_default(h, manifest=manifest)
    assert row.isolation_declared == "sandbox"
    assert row.isolation_backend == "seatbelt (test)"
    assert h.spawner.spawned, "seat must have spawned"
    assert h.spawner.spawned[0]["argv"][:1] == ["sandbox-exec"]
    ps = h.daemon.ps()
    assert ps[0]["isolation_backend"] == "seatbelt (test)"


def test_supervisor_process_seat_unwrapped_unchanged(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    h.daemon.options.isolation_probe = lambda: _evidence("process")
    manifest = replace(opencode_manifest(), isolation="process")
    row = up_default(h, manifest=manifest)
    assert row.isolation_backend is None
    argv = h.spawner.spawned[0]["argv"]
    assert argv[0] != "sandbox-exec"
