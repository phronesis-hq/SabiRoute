"""SC-T6-10 (execution slice): delegated container execution.

Proof bar: a verified digest-pinned spec plans
``<tool> run --rm <ref> <argv>``; tampered specs and missing
tools refuse before the runner is touched; nonzero exits and
runner exceptions plan ``fail`` (evidence, never fabricated
success); the sandbox composition wraps the tool argv under
SC-T6-03 ``plan_wrap`` and a ``sandbox`` claim with no backend
refuses instead of silently downgrading.
"""

from __future__ import annotations

import pytest

from sabiroute.harness.agent_image import (
    ImageRefused,
    execute_container_run,
    plan_container_run,
    plan_image,
    plan_sandboxed_run,
)

DIGEST = "sha256:" + "a" * 64
REF = f"ghcr.io/acme/seat-dev@{DIGEST}"

def _spec() -> dict:
    return plan_image(REF, harness="opencode", tools=["git"], skills=["tdd"])

def test_run_argv_digest_pinned() -> None:
    plan = plan_container_run(
        _spec(), container_tool="docker", argv=["seat", "smoke"])
    assert plan["action"] == "run"
    assert plan["ref"] == REF
    assert plan["argv"] == ["docker", "run", "--rm", REF, "seat", "smoke"]

def test_tampered_spec_refuses_before_tool_and_runner() -> None:
    spec = _spec()
    spec["tools"] = ["git", "evil"]
    calls: list = []

    def runner(argv):
        calls.append(argv)
        return 0, "", ""

    with pytest.raises(ImageRefused) as refused:
        execute_container_run(
            spec, container_tool="docker", argv=["seat"], runner=runner)
    assert refused.value.code == "digest_mismatch"
    assert calls == []

def test_missing_tool_refuses_cleanly() -> None:
    with pytest.raises(ImageRefused) as refused:
        plan_container_run(_spec(), container_tool=None, argv=["seat"])
    assert refused.value.code == "container_tool_missing"

def test_empty_argv_refuses() -> None:
    with pytest.raises(ImageRefused) as refused:
        plan_container_run(_spec(), container_tool="docker", argv=[])
    assert refused.value.code == "usage"

def test_exit_mapping_pass_fail_and_exception() -> None:
    spec = _spec()
    ok = execute_container_run(
        spec, container_tool="docker", argv=["seat"],
        runner=lambda argv: (0, "hello", ""))
    assert ok["result"] == "pass" and ok["stdout"] == "hello"
    nonzero = execute_container_run(
        spec, container_tool="docker", argv=["seat"],
        runner=lambda argv: (3, "", "boom"))
    assert nonzero["result"] == "fail"
    assert nonzero["exit_code"] == 3
    assert nonzero["stderr"] == "boom"

    def exploding(argv):
        raise RuntimeError("runtime exploded")

    failed = execute_container_run(
        spec, container_tool="docker", argv=["seat"], runner=exploding)
    assert failed["result"] == "fail"
    assert failed["exit_code"] is None
    assert "RuntimeError" in failed["error"]

def test_sandboxed_run_wraps_tool_argv(tmp_path) -> None:
    from sabiroute.harness.isolation import plan_wrap

    spec = _spec()
    home = tmp_path / "home"
    work = tmp_path / "work"
    home.mkdir()
    work.mkdir()
    try:
        expected_wrap = plan_wrap(
            ["docker", "run", "--rm", REF, "seat"],
            declared="sandbox", home=home, cwd=work)
    except Exception as exc:  # noqa: BLE001 - no backend on this host
        pytest.skip(f"no sandbox backend available: {exc}")
    plan = plan_sandboxed_run(
        spec, container_tool="docker", argv=["seat"],
        sandbox_level="sandbox",
        seat_home=str(home), workdir=str(work))
    assert plan["argv"] == list(expected_wrap.argv)
    assert plan["backend"] == expected_wrap.backend
    assert plan["ref"] == REF

def test_unwrapped_level_is_declared_honestly() -> None:
    plan = plan_sandboxed_run(
        _spec(), container_tool="docker", argv=["seat"],
        sandbox_level="process", seat_home="/tmp", workdir="/tmp")
    assert plan["backend"] == "none"
    assert plan["evidence"] == []
    assert plan["argv"] == ["docker", "run", "--rm", REF, "seat"]
