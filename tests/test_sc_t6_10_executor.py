"""SC-T6-10 (executor slice): owned default subprocess runner.

Proof bar: ``make_default_runner()`` really spawns
(``sys.executable -c`` exit/stdout/stderr round-trip), a
missing binary raises from the runner and the execute seams
map it to ``fail`` naming the error — never fabricated
success. ``execute_pull``/``execute_container_run`` with no
runner use ``DEFAULT_RUNNER``; an explicitly injected runner
still wins (fake-recorder precedence). Refusals (tampered
spec, missing tool) still precede any spawn.
"""

from __future__ import annotations

import sys

import pytest

from sabiroute.harness.agent_image import (
    DEFAULT_RUNNER,
    ImageRefused,
    execute_container_run,
    execute_pull,
    make_default_runner,
    plan_image,
)

DIGEST = "sha256:" + "a" * 64
REF = f"ghcr.io/acme/seat-dev@{DIGEST}"

def _spec() -> dict:
    return plan_image(REF, harness="opencode", tools=["git"], skills=["tdd"])

def test_default_runner_really_spawns() -> None:
    runner = make_default_runner(timeout_s=30.0)
    code, out, err = runner(
        [sys.executable, "-c", "import sys; print('hi'); sys.exit(3)"])
    assert code == 3
    assert out.strip() == "hi"
    assert err == ""
    code0, out0, _err0 = runner([sys.executable, "-c", "print('ok')"])
    assert code0 == 0 and out0.strip() == "ok"

def test_missing_binary_raises_from_runner() -> None:
    runner = make_default_runner(timeout_s=30.0)
    with pytest.raises(FileNotFoundError):
        runner(["sabiroute-definitely-missing-binary-xyz123", "pull"])

def test_execute_pull_default_runner_missing_tool_fails_closed() -> None:
    # container_tool names a binary that does not exist: the
    # default runner raises FileNotFoundError, mapped to fail.
    result = execute_pull(
        _spec(), container_tool="sabiroute-definitely-missing-xyz123")
    assert result["result"] == "fail"
    assert result["exit_code"] is None
    assert "FileNotFoundError" in result["error"]

def test_execute_run_default_runner_missing_tool_fails_closed() -> None:
    result = execute_container_run(
        _spec(), container_tool="sabiroute-definitely-missing-xyz123",
        argv=["seat"])
    assert result["result"] == "fail"
    assert "FileNotFoundError" in result["error"]

def test_injected_runner_still_wins() -> None:
    calls: list = []

    def fake(argv):
        calls.append(list(argv))
        return 0, "fake", ""

    result = execute_pull(_spec(), container_tool="docker", runner=fake)
    assert result["result"] == "pass"
    assert result["stdout"] == "fake"
    assert calls == [["docker", "pull", REF]]
    assert DEFAULT_RUNNER is not None  # owned default exists

def test_tamper_refuses_before_default_spawn() -> None:
    spec = _spec()
    spec["tools"] = ["git", "evil"]
    with pytest.raises(ImageRefused) as refused:
        execute_pull(spec, container_tool="docker")
    assert refused.value.code == "digest_mismatch"
    with pytest.raises(ImageRefused) as refused:
        execute_pull(_spec(), container_tool=None)
    assert refused.value.code == "container_tool_missing"
