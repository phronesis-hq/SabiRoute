"""SC-T6-10 (first slice): Agent Images (Containerized Seats).

The row asks for reproducible, portable seat environments: a
versioned image carrying harness + tools + skills, pulled by
digest. Its proof bar names three honest refusals: a mutable
tag is refused (only digest-pinned images are reproducible),
a missing container tool refuses cleanly, and a fresh-host
pull→boot→smoke flow passes before an image is trusted.

This slice is the image-spec core (the container runtime
itself stays with the SC-T6-03 sandbox backends):

- :func:`plan_image` validates a declared image spec: the
  reference must be digest-pinned (``name@sha256:<64 hex>``) —
  mutable tags refuse ``mutable_tag``; the digest is
  normalised lowercase; harness/tools/skills contents are
  declared explicitly (harness is required);
- :func:`image_manifest` renders the canonical manifest
  (checksummed, sorted contents) a pull would verify against;
  :func:`verify_manifest` re-checks a stored manifest's digest
  (tamper → ``digest_mismatch``);
- :func:`plan_pull` decides a pull: container tool missing →
  ``container_tool_missing`` refusal naming the tool; spec
  invalid → the spec refusal; otherwise ``pull`` with the
  digest-pinned argv (never a mutable ref);
- :func:`fresh_host_check` simulates the fresh-host proof over
  manifest + tool presence + a smoke result: only
  digest-pinned + verified manifest + tool present + smoke
  ``pass`` yields ``ready``; every gap is named.

No new tables: specs/manifests are plain dicts the caller owns
(dashboard rows carry the declared image name/digest). Actual
container execution stays delegated (SC-T6-03); this slice
decides and refuses honestly.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from typing import Any

_DIGEST_RE = re.compile(r"^sha256:([0-9a-fA-F]{64})$")
# name[:tag]@digest — tag present but digest also present is pinned.
_REF_RE = re.compile(r"^([A-Za-z0-9][\w./-]*?)(?::([\w][\w.-]{0,127}))?@(.+)$")

class ImageRefused(Exception):
    """Typed image-spec refusal (code + human reason)."""

    def __init__(self, code: str, reason: str) -> None:
        super().__init__(reason)
        self.code = code
        self.reason = reason

    def as_dict(self) -> dict[str, Any]:
        return {"code": self.code, "reason": self.reason}

def parse_image_ref(ref: str) -> dict[str, Any]:
    """Parse ``name[:tag]@sha256:<hex>``; mutable tags refuse."""
    text = str(ref or "").strip()
    if not text:
        raise ImageRefused("usage", "image reference is required")
    match = _REF_RE.match(text)
    if not match:
        # No @digest at all: a bare name or name:tag is mutable.
        raise ImageRefused(
            "mutable_tag",
            f"image reference {text!r} is not digest-pinned; "
            "pin by digest (name@sha256:<64 hex>) — tags move")
    name, tag, digest_part = match.group(1), match.group(2), match.group(3)
    digest_match = _DIGEST_RE.match(digest_part)
    if not digest_match:
        raise ImageRefused(
            "bad_digest",
            f"image digest {digest_part!r} is not sha256:<64 hex>")
    if tag:
        raise ImageRefused(
            "mutable_tag",
            f"image reference {text!r} carries tag {tag!r}; "
            "digest-pinned references only (drop the tag)")
    return {"name": name, "digest": f"sha256:{digest_match.group(1).lower()}"}

def plan_image(
    ref: str,
    *,
    harness: str,
    tools: list[str] | None = None,
    skills: list[str] | None = None,
) -> dict[str, Any]:
    """Validate a declared seat image spec (pure).

    Contents are explicit: harness required; tools/skills
    default empty but always rendered (sorted, de-duplicated)
    so the manifest is canonical.
    """
    parsed = parse_image_ref(ref)
    harness_name = str(harness or "").strip()
    if not harness_name:
        raise ImageRefused("usage", "image harness is required (contents must be explicit)")
    spec = {
        "name": parsed["name"],
        "digest": parsed["digest"],
        "harness": harness_name,
        "tools": sorted({str(t).strip() for t in (tools or []) if str(t).strip()}),
        "skills": sorted({str(s).strip() for s in (skills or []) if str(s).strip()}),
    }
    spec["manifest"] = image_manifest(spec)
    return spec

def _canonical(spec: dict[str, Any]) -> bytes:
    payload = {
        "name": spec.get("name"),
        "digest": spec.get("digest"),
        "harness": spec.get("harness"),
        "tools": sorted(spec.get("tools") or []),
        "skills": sorted(spec.get("skills") or []),
    }
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")

def image_manifest(spec: dict[str, Any]) -> str:
    """SHA-256 over the canonical spec payload (the pull checksum)."""
    return hashlib.sha256(_canonical(spec)).hexdigest()

def verify_manifest(spec: dict[str, Any]) -> dict[str, Any]:
    """Re-check a stored manifest digest against the spec payload."""
    stored = str(spec.get("manifest") or "")
    computed = image_manifest(spec)
    if not stored:
        return {"ok": False, "code": "manifest_missing",
                "reason": "spec carries no manifest digest"}
    if stored != computed:
        return {"ok": False, "code": "digest_mismatch",
                "reason": f"stored manifest {stored[:12]}… != computed {computed[:12]}…"}
    return {"ok": True, "code": "verified", "reason": "manifest digest matches"}

def plan_pull(
    spec: dict[str, Any],
    *,
    container_tool: str | None,
) -> dict[str, Any]:
    """Decide a pull: tool must exist; ref must be digest-pinned."""
    if not container_tool or not str(container_tool).strip():
        raise ImageRefused(
            "container_tool_missing",
            "no container tool available (docker/podman not found); "
            "image pull refused cleanly — nothing was fetched")
    verdict = verify_manifest(spec)
    if not verdict["ok"]:
        raise ImageRefused(str(verdict["code"]), str(verdict["reason"]))
    ref = f"{spec.get('name')}@{spec.get('digest')}"
    return {
        "action": "pull",
        "tool": str(container_tool).strip(),
        "ref": ref,
        "argv": [str(container_tool).strip(), "pull", ref],
    }

def fresh_host_check(
    spec: dict[str, Any],
    *,
    container_tool: str | None,
    smoke: str | None,
) -> dict[str, Any]:
    """Fresh-host proof: verified + tool + smoke pass → ready.

    Every gap is named in ``gaps`` — a missing tool, a tampered
    manifest, or a failed/missing smoke each block readiness
    honestly instead of a blanket pass.
    """
    gaps: list[str] = []
    manifest = verify_manifest(spec)
    if not manifest["ok"]:
        gaps.append(f"manifest: {manifest['code']}")
    if not container_tool or not str(container_tool).strip():
        gaps.append("container_tool_missing")
    if smoke != "pass":
        gaps.append(f"smoke:{smoke or 'missing'}")
    return {
        "state": "ready" if not gaps else "not_ready",
        "ref": f"{spec.get('name')}@{spec.get('digest')}",
        "gaps": gaps,
        "manifest": manifest,
    }


SMOKE_RESULTS = frozenset({"pass", "fail"})

def record_smoke(
    spec: dict[str, Any],
    result: str,
    *,
    ran_on: str,
    at: str,
) -> dict[str, Any]:
    """Shape a recorded smoke result bound to the spec digest.

    The runner records; this core refuses to shape evidence
    that cannot be bound: unknown result vocabulary refuses
    ``bad_result``; a tampered spec refuses its manifest code
    (a smoke over a different image proves nothing about this
    one); empty host/stamp refuse ``usage``.
    """
    verdict = verify_manifest(spec)
    if not verdict["ok"]:
        raise ImageRefused(str(verdict["code"]), str(verdict["reason"]))
    outcome = str(result or "").strip()
    if outcome not in SMOKE_RESULTS:
        raise ImageRefused(
            "bad_result",
            f"smoke result {result!r} is not in the closed vocabulary "
            f"{sorted(SMOKE_RESULTS)}; outcomes are never paraphrased")
    host = str(ran_on or "").strip()
    stamp = str(at or "").strip()
    if not host or not stamp:
        raise ImageRefused(
            "usage",
            "smoke evidence needs a host and a timestamp; "
            "unattributed results prove nothing")
    return {
        "ref": f"{spec.get('name')}@{spec.get('digest')}",
        "digest": spec.get("digest"),
        "manifest": spec.get("manifest"),
        "result": outcome,
        "ran_on": host,
        "at": stamp,
    }

def smoke_for_digest(
    records: Any,
    *,
    digest: str,
    manifest: str | None = None,
) -> dict[str, Any] | None:
    """Latest smoke record for a digest (manifest must also match).

    A record for the same digest but a different manifest
    describes different contents — it is not evidence for this
    spec and is skipped, never borrowed.
    """
    latest: dict[str, Any] | None = None
    for record in records or []:
        if not isinstance(record, dict):
            continue
        if str(record.get("digest") or "") != digest:
            continue
        if manifest is not None and str(record.get("manifest") or "") != manifest:
            continue
        if latest is None or str(record.get("at") or "") >= str(latest.get("at") or ""):
            latest = record
    return latest


def plan_container_run(
    spec: dict[str, Any],
    *,
    container_tool: str | None,
    argv: list[str],
) -> dict[str, Any]:
    """Plan a container run of ``argv`` in the image (delegated exec).

    Composition, in order — every refusal fires before any
    other decision:

    1. spec manifest must verify (tampered contents never run);
    2. a container tool must be named (``container_tool_missing``);
    3. the inner argv must be non-empty (``usage``).

    The planned argv is ``<tool> run --rm <ref> <inner...>`` —
    always digest-pinned via the verified spec, never a
    mutable ref. This module plans; spawning stays with the
    caller's executor (tests inject a fake runner).
    """
    verdict = verify_manifest(spec)
    if not verdict["ok"]:
        raise ImageRefused(str(verdict["code"]), str(verdict["reason"]))
    if not container_tool or not str(container_tool).strip():
        raise ImageRefused(
            "container_tool_missing",
            "no container tool available (docker/podman not found); "
            "container run refused cleanly — nothing was executed")
    inner = [str(a) for a in (argv or [])]
    if not inner:
        raise ImageRefused(
            "usage",
            "container run argv is empty; nothing to execute")
    tool = str(container_tool).strip()
    ref = f"{spec.get('name')}@{spec.get('digest')}"
    return {
        "action": "run",
        "tool": tool,
        "ref": ref,
        "argv": [tool, "run", "--rm", ref, *inner],
    }

def execute_container_run(
    spec: dict[str, Any],
    *,
    container_tool: str | None,
    argv: list[str],
    runner: Any = None,
) -> dict[str, Any]:
    """Plan then invoke ``runner(argv)``; map its exit to a result.

    ``runner`` is injected (a subprocess runner in production,
    a fake in tests) with signature ``runner(argv) ->
    (exit_code, stdout, stderr)``. A nonzero exit plans
    ``fail``; a runner exception plans ``fail`` with the error
    named — execution failures are evidence, never exceptions
    escaping as fabricated success. Refusals from
    :func:`plan_container_run` propagate typed and happen
    *before* the runner is touched.
    """
    plan = plan_container_run(spec, container_tool=container_tool, argv=argv)
    runner = runner or DEFAULT_RUNNER
    try:
        exit_code, stdout, stderr = runner(plan["argv"])
    except Exception as exc:  # noqa: BLE001 - runner down = failed run
        return {
            "action": "run", "ref": plan["ref"], "argv": plan["argv"],
            "result": "fail", "exit_code": None,
            "error": f"{type(exc).__name__}: {exc}",
            "stdout": "", "stderr": "",
        }
    return {
        "action": "run", "ref": plan["ref"], "argv": plan["argv"],
        "result": "pass" if int(exit_code) == 0 else "fail",
        "exit_code": int(exit_code),
        "error": None,
        "stdout": stdout or "", "stderr": stderr or "",
    }

def plan_sandboxed_run(
    spec: dict[str, Any],
    *,
    container_tool: str | None,
    argv: list[str],
    sandbox_level: str,
    seat_home: str,
    workdir: str,
) -> dict[str, Any]:
    """Container run argv composed under the SC-T6-03 sandbox wrap.

    Delegation seam: :func:`plan_container_run` pins the
    image; ``isolation.plan_wrap`` (seatbelt on macOS,
    bubblewrap on Linux) wraps the *tool itself* so the
    container runtime runs inside the declared sandbox.
    ``sandbox_level`` other than ``"sandbox"`` returns the
    unwrapped container plan with ``backend: "none"`` —
    declared-isolation honesty: a ``sandbox`` claim with no
    available backend refuses ``SandboxRefused`` from
    ``plan_wrap`` instead of silently downgrading.
    """
    from .isolation import plan_wrap

    plan = plan_container_run(spec, container_tool=container_tool, argv=argv)
    if str(sandbox_level or "") != "sandbox":
        return {**plan, "backend": "none", "evidence": []}
    from pathlib import Path as _Path

    wrap = plan_wrap(
        plan["argv"], declared="sandbox",
        home=_Path(seat_home), cwd=_Path(workdir))
    if wrap is None:  # declared sandbox but no wrap planned: refuse, never downgrade
        raise ImageRefused(
            "sandbox_unavailable",
            "sandbox declared but plan_wrap returned no wrap; "
            "refusing instead of silently running unwrapped")
    return {
        **plan,
        "argv": list(wrap.argv),
        "backend": wrap.backend,
        "evidence": list(wrap.evidence),
    }


def execute_pull(
    spec: dict[str, Any],
    *,
    container_tool: str | None,
    runner: Any = None,
) -> dict[str, Any]:
    """Plan then invoke ``runner(argv)`` for the pull; map the exit.

    Pull twin of :func:`execute_container_run`: the pull argv
    comes from :func:`plan_pull` (verified manifest, named
    tool, digest-pinned ref — refusals propagate typed and
    happen *before* the runner is touched), then the injected
    ``runner(argv) -> (exit_code, stdout, stderr)`` runs it.
    Exit 0 plans ``pass``; a nonzero exit plans ``fail`` with
    stdout/stderr carried; a runner exception plans ``fail``
    with the error named. The result vocabulary is the closed
    smoke vocabulary, so a passed pull is exactly the evidence
    :func:`record_smoke` accepts — a pull that did not happen
    is never recorded as success.
    """
    plan = plan_pull(spec, container_tool=container_tool)
    runner = runner or DEFAULT_RUNNER
    try:
        exit_code, stdout, stderr = runner(plan["argv"])
    except Exception as exc: # noqa: BLE001 - runner down = failed pull
        return {
            "action": "pull", "ref": plan["ref"], "argv": plan["argv"],
            "result": "fail", "exit_code": None,
            "error": f"{type(exc).__name__}: {exc}",
            "stdout": "", "stderr": "",
        }
    return {
        "action": "pull", "ref": plan["ref"], "argv": plan["argv"],
        "result": "pass" if int(exit_code) == 0 else "fail",
        "exit_code": int(exit_code),
        "error": None,
        "stdout": stdout or "", "stderr": stderr or "",
    }


def make_default_runner(
    timeout_s: float = 3600.0,
) -> Any:
    """The owned executor: a real subprocess runner for argv lists.

    Executor ownership (final T6-10 remainder): until now every
    execution seam required the caller to inject a runner.
    This factory supplies the production runner — one
    ``subprocess.run`` per argv (no shell, captured text output,
    ``check=False`` so exits map honestly instead of raising).
    A missing binary raises ``FileNotFoundError`` from the
    runner itself; the execute seams already map runner
    exceptions to ``fail`` with the error named, so a missing
    container tool fails closed through the same honest path
    as an exploding daemon. Tests keep injecting fakes; this
    factory is the one place real spawning lives.
    """
    def _runner(argv: list[str]) -> tuple[int, str, str]:
        completed = subprocess.run(
            list(argv), capture_output=True, text=True,
            check=False, timeout=timeout_s)
        return completed.returncode, completed.stdout, completed.stderr

    return _runner

DEFAULT_RUNNER = make_default_runner()

__all__ = [
    "ImageRefused",
    "fresh_host_check",
    "image_manifest",
    "parse_image_ref",
    "plan_image",
    "execute_container_run",
    "execute_pull",
    "DEFAULT_RUNNER",
    "make_default_runner",
    "plan_container_run",
    "plan_pull",
    "plan_sandboxed_run",
    "record_smoke",
    "smoke_for_digest",
    "verify_manifest",
]
