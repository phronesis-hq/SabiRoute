"""ADR-005 (phase 47) + SC-T6-03: declared isolation for seats.

Phase 47 shipped declare-and-refuse: a manifest declares the isolation it
requires (``none``, ``process``, ``sandbox``, ``container``, ``vm``);
:func:`probe` reports evidence; :func:`check` refuses a launch whose
declaration exceeds that evidence. SC-T6-03 adds the delegate backends
(ADR-005 Option C): :func:`plan_wrap` turns a declared ``sandbox`` seat
into a wrapped argv — macOS Seatbelt (``sandbox-exec``, deprecated and
labelled as such), Linux bubblewrap/Landlock — or refuses when no backend
is available on this host. The probe never summarises its evidence into a
verdict — callers render the evidence lines themselves, so an operator can
see *why* a level was or was not met.
"""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

IsolationLevel = Literal["none", "process", "sandbox", "container", "vm"]

ISOLATION_LEVELS: tuple[IsolationLevel, ...] = (
    "none", "process", "sandbox", "container", "vm"
)

#: Ordered strength. ``process`` is always available: a seat is a separate
#: process with a permission profile — cooperative, never enforced.
#: ``sandbox`` (SC-T6-03) sits above ``process`` and below ``container``:
#: OS-enforced confinement of the seat process by an external backend
#: (Seatbelt / bubblewrap / Landlock), evidenced by a successful wrap.
_STRENGTH: dict[str, int] = {name: rank for rank, name in enumerate(ISOLATION_LEVELS)}

#: Rendered wherever ``process`` appears (ADR-005 D-47-E).
PROCESS_LABEL = "process (cooperative, not enforced)"


def isolation_label(level: str) -> str:
    """Human label for a declared/detected level, honest about ``process``."""

    if level == "process":
        return PROCESS_LABEL
    if level == "none":
        return "none (unsandboxed)"
    if level == "sandbox":
        return "sandbox (OS-enforced, external backend)"
    return level


@dataclass(frozen=True)
class IsolationEvidence:
    """What the probe found. ``level`` is the strongest evidenced level."""

    level: IsolationLevel
    evidence: tuple[str, ...]
    detected_at: datetime

    def as_dict(self) -> dict[str, object]:
        return {
            "level": self.level,
            "label": isolation_label(self.level),
            "evidence": list(self.evidence),
            "detected_at": self.detected_at.isoformat(),
        }


@dataclass(frozen=True)
class LaunchDecision:
    """Outcome of :func:`check`. ``allowed`` is False only when exceeded."""

    allowed: bool
    declared: IsolationLevel
    detected: IsolationLevel
    evidence: tuple[str, ...]
    reason: str | None

    def as_dict(self) -> dict[str, object]:
        return {
            "allowed": self.allowed,
            "declared": self.declared,
            "declared_label": isolation_label(self.declared),
            "detected": self.detected,
            "evidence": list(self.evidence),
            "reason": self.reason,
        }


def _read_lines(path: Path) -> tuple[str, ...]:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ()
    return tuple(line.strip() for line in text.splitlines() if line.strip())


def probe(
    *,
    dockerenv: Path = Path("/.dockerenv"),
    cgroup: Path = Path("/proc/1/cgroup"),
    cpuinfo: Path = Path("/proc/cpuinfo"),
    detect_virt: str | None = None,
    now: datetime | None = None,
) -> IsolationEvidence:
    """Detect container/VM evidence on this host. Reports lines, no verdict.

    ``container`` is evidenced by a docker marker, cgroup paths naming a
    container runtime, or ``systemd-detect-virt`` reporting a container
    type. ``vm`` is evidenced by the ``hypervisor`` CPU flag or a VM type
    from ``systemd-detect-virt``. Anything else evidences at most
    ``process`` — a seat always runs as its own process.
    """

    found: list[str] = []
    in_container = False
    in_vm = False

    if dockerenv.exists():
        found.append(f"present: {dockerenv}")
        in_container = True

    for line in _read_lines(cgroup):
        found.append(f"{cgroup}: {line}")
        lowered = line.lower()
        if any(
            marker in lowered
            for marker in ("docker", "kubepods", "containerd", "libpod", "/lxc/")
        ):
            in_container = True

    for line in _read_lines(cpuinfo):
        if "hypervisor" in line.split():
            found.append(f"{cpuinfo}: hypervisor flag set")
            in_vm = True
            break

    virt = detect_virt
    if virt is None:
        binary = shutil.which("systemd-detect-virt")
        if binary is not None:
            try:
                completed = subprocess.run(
                    [binary],
                    capture_output=True,
                    text=True,
                    timeout=5,
                    check=False,
                )
                virt = (completed.stdout or "").strip() or None
            except (OSError, subprocess.TimeoutExpired):
                virt = None
    if virt:
        found.append(f"systemd-detect-virt: {virt}")
        if virt in ("none", "bare"):
            pass
        elif virt in ("docker", "podman", "lxc", "systemd-nspawn", "wsl"):
            in_container = True
        else:
            in_vm = True

    if in_vm:
        level: IsolationLevel = "vm"
    elif in_container:
        level = "container"
    else:
        level = "process"
    return IsolationEvidence(
        level=level,
        evidence=tuple(found) or ("no container or hypervisor evidence found",),
        detected_at=now or datetime.now(UTC),
    )


def check(
    declared: IsolationLevel, evidence: IsolationEvidence
) -> LaunchDecision:
    """Refuse only when the declaration exceeds the evidenced level."""

    if declared not in _STRENGTH:
        raise ValueError(
            f"unknown isolation level {declared!r}; expected one of {ISOLATION_LEVELS}"
        )
    allowed = _STRENGTH[declared] <= _STRENGTH[evidence.level]
    reason = None
    if not allowed:
        reason = (
            f"declared isolation {declared!r} exceeds detected "
            f"{evidence.level!r}; evidence: {'; '.join(evidence.evidence)}"
        )
    return LaunchDecision(
        allowed=allowed,
        declared=declared,
        detected=evidence.level,
        evidence=evidence.evidence,
        reason=reason,
    )


# --- SC-T6-03: delegate sandbox backends (ADR-005 Option C) -----------------
#
# ``sandbox`` is stronger than ``process`` (cooperative) and weaker than
# ``container`` (the seat itself lives inside one). The wrap builders below
# delegate enforcement to an external, platform-native mechanism:
#
# - macOS: Seatbelt via ``sandbox-exec -p <profile> -- <argv>`` (deprecated
#   by Apple, still shipped; the deprecation is stated in every evidence
#   line, never hidden). The profile denies reads/writes outside the seat
#   home + project cwd allowlist, and denies network by default unless the
#   seat declares access (the gateway is loopback — see ``allow_network``).
# - Linux: ``bwrap`` (bubblewrap) namespaces when available; otherwise the
#   Landlock wrapper script declared by the backend registry if present.
#
# Evidence is only claimed after the wrapper binary is found on PATH; a
# missing backend is a refusal, never a silent downgrade to ``process``.

#: Default read deny list (never readable by a sandboxed seat, even when the
#: allowlist would otherwise permit the parent tree).
SANDBOX_DENY_READ: tuple[str, ...] = (".ssh", ".gnupg", ".aws", ".config/gcloud")

def _sb_path(path: Path) -> str:
    """Escape a path for a Seatbelt profile literal (Scheme string)."""
        # Paths are matched by the kernel literally; backslash/quote are
        # escaped for the SBPL string syntax.
    return str(path).replace("\\", "\\\\").replace('"', '\\"')

def seatbelt_profile(
    *,
    home: Path,
    cwd: Path,
    extra_write: tuple[Path, ...] = (),
    allow_network: bool = False,
) -> str:
    """macOS Seatbelt (SBPL) profile for one seat (probed on macOS 15).

    Seatbelt semantics that shape this profile (all verified live):
    last matching rule wins *per leaf operation*, paths are matched
    canonically (``/tmp`` -> ``/private/tmp``), variable expansion is
    unavailable, and ``file-write-setattr`` is not a valid operation.
    A blanket ``(deny file-write*)`` cannot be refined by leaf allows,
    so writes are confined at the leaf level: ``file-write-data`` and
    ``file-write-create`` are denied everywhere, then allowed under the
    seat home + project cwd (+ ``extra_write``, ``/dev/null``, ``/dev/tty``).
    Reads stay allowed by default except the sensitive subdirs (denied
    last). Network is denied except local (the loopback gateway) unless
    ``allow_network`` — the evidence line states which was chosen.
    """
    def canon(path: Path) -> str:
        return _sb_path(path.resolve())

    writable = [home, cwd, *extra_write]
    lines = [
        "(version 1)",
        "(allow default)",
        "(deny file-write-data)",
        "(deny file-write-create)",
    ]
    for path in writable:
        lines.append(f'(allow file-write-data (subpath "{canon(path)}"))')
        lines.append(f'(allow file-write-create (subpath "{canon(path)}"))')
        lines.append(f'(allow file-write-unlink (subpath "{canon(path)}"))')
    for dev in ("/dev/null", "/dev/tty"):
        lines.append(f'(allow file-write-data (literal "{dev}"))')
        lines.append(f'(allow file-write-create (literal "{dev}"))')
    user_home = Path.home()
    for rel in SANDBOX_DENY_READ:
        target = canon(user_home / rel)
        lines.append(f'(deny file-read-data (subpath "{target}"))')
        lines.append(f'(deny file-write-data (subpath "{target}"))')
        lines.append(f'(deny file-write-create (subpath "{target}"))')
    if not allow_network:
        lines.append("(deny network*)")
        lines.append("(allow network* (local ip))")
    return "\n".join(lines) + "\n"

def bubblewrap_argv(
    argv: list[str],
    *,
    home: Path,
    cwd: Path,
    extra_write: tuple[Path, ...] = (),
) -> list[str]:
    """Linux bubblewrap argv: ro-bind system, rw-bind seat home + cwd only."""
    wrapped: list[str] = [
        "bwrap", "--die-with-parent", "--unshare-all",
        "--proc", "/proc", "--dev", "/dev",
    ]
    for base in ("/usr", "/bin", "/sbin", "/etc", "/lib", "/lib64"):
        wrapped += ["--ro-bind", base, base]
    wrapped += ["--bind", str(home), str(home), "--bind", str(cwd), str(cwd)]
    for path in extra_write:
        wrapped += ["--bind", str(path), str(path)]
    wrapped += ["--", *argv]
    return wrapped

@dataclass(frozen=True)
class SandboxWrap:
    """A planned wrap: argv to spawn plus the evidence lines it rests on."""

    argv: list[str]
    backend: str
    evidence: tuple[str, ...]

    def as_dict(self) -> dict[str, object]:
        return {"backend": self.backend, "evidence": list(self.evidence), "argv": list(self.argv)}

class SandboxRefused(RuntimeError):
    """Declared ``sandbox`` but no backend on this host can provide it."""

def plan_wrap(
    argv: list[str],
    *,
    declared: str,
    home: Path,
    cwd: Path,
    extra_write: tuple[Path, ...] = (),
    platform: str | None = None,
    which: object | None = None,
) -> SandboxWrap | None:
    """Wrap ``argv`` for a ``sandbox`` seat, or refuse (``SandboxRefused``).

    Returns ``None`` when the seat did not declare ``sandbox`` (no wrap —
    the ADR-005 probe/check gate decides below/above on its own). Raises
    :class:`SandboxRefused` when ``sandbox`` is declared but this host has
    no usable backend: honesty over a silent downgrade.
    """
    import platform as _platform

    if declared != "sandbox":
        return None
    system = platform or _platform.system()
    finder = which if callable(which) else shutil.which
    if system == "Darwin":
        binary = finder("sandbox-exec")
        if not binary:
            raise SandboxRefused(
                "declared isolation 'sandbox' but no sandbox-exec on PATH "
                "(macOS Seatbelt backend unavailable)"
            )
        profile = seatbelt_profile(home=home, cwd=cwd, extra_write=extra_write)
        return SandboxWrap(
            argv=[str(binary), "-p", profile, "--", *argv],
            backend="seatbelt (sandbox-exec, deprecated by Apple)",
            evidence=(
                f"sandbox-exec: {binary}",
                "seatbelt profile: deny write outside seat home + cwd; "
                "deny read of sensitive subdirs",
            ),
        )
    if system == "Linux":
        bwrap = finder("bwrap")
        if bwrap:
            return SandboxWrap(
                argv=[
                    str(bwrap),
                    *bubblewrap_argv(argv, home=home, cwd=cwd, extra_write=extra_write)[1:],
                ],
                backend="bubblewrap",
                evidence=(
                    f"bwrap: {bwrap}",
                    "namespaces: unshare-all, ro-bind system, rw-bind home+cwd",
                ),
            )
        landlock = finder("sabiroute-landlock")
        if landlock:
            return SandboxWrap(
                argv=[str(landlock), "--home", str(home), "--cwd", str(cwd), "--", *argv],
                backend="landlock-wrapper",
                evidence=(f"landlock wrapper: {landlock}",),
            )
        raise SandboxRefused(
            "declared isolation 'sandbox' but no bwrap or Landlock wrapper "
            "on PATH (Linux backend unavailable)"
        )
    raise SandboxRefused(
        f"declared isolation 'sandbox' has no backend on platform {system!r}"
    )

def sandbox_evidence(wrap: SandboxWrap, base: IsolationEvidence) -> IsolationEvidence:
    """Merge a successful wrap into probe evidence (the seat's level)."""
    level: IsolationLevel = "sandbox"
    if _STRENGTH[base.level] > _STRENGTH[level]:
        level = base.level
    return IsolationEvidence(
        level=level,
        evidence=base.evidence + wrap.evidence,
        detected_at=base.detected_at,
    )
