"""SC-T6-10 (pull-execution slice): execute_pull over an injected runner.

Proof bar: ``execute_pull`` composes ``plan_pull`` (verified
manifest, named tool, digest-pinned argv) with the injected
runner — tampered specs refuse their manifest code and
missing tools refuse ``container_tool_missing``, both before
the runner is touched (zero calls asserted); exit 0 plans
``pass``, nonzero plans ``fail`` with output carried, runner
exceptions plan ``fail`` with the error named — never
fabricated success. The closed smoke vocabulary composes:
a passed pull records via ``record_smoke`` and feeds
``fresh_host_check``/``smoke_for_digest`` without borrowing
across manifests.
"""

from __future__ import annotations

import pytest

from sabiroute.harness.agent_image import (
    ImageRefused,
    execute_pull,
    fresh_host_check,
    plan_image,
    record_smoke,
    smoke_for_digest,
)

DIGEST = "sha256:" + "a" * 64
REF = f"ghcr.io/acme/seat-dev@{DIGEST}"

def _spec() -> dict:
    return plan_image(REF, harness="opencode", tools=["git"], skills=["tdd"])

class _Runner:
    def __init__(self, result=(0, "", "")) -> None:
        self.result = result
        self.calls: list = []

    def __call__(self, argv):
        self.calls.append(list(argv))
        if isinstance(self.result, Exception):
            raise self.result
        return self.result

def test_pull_argv_digest_pinned_and_passes() -> None:
    runner = _Runner((0, "pulled", ""))
    result = execute_pull(_spec(), container_tool="docker", runner=runner)
    assert result["action"] == "pull"
    assert result["ref"] == REF
    assert result["argv"] == ["docker", "pull", REF]
    assert runner.calls == [["docker", "pull", REF]]
    assert result["result"] == "pass"
    assert result["exit_code"] == 0
    assert result["stdout"] == "pulled"

def test_tampered_spec_refuses_before_runner() -> None:
    spec = _spec()
    spec["tools"] = ["git", "evil"]
    runner = _Runner()
    with pytest.raises(ImageRefused) as refused:
        execute_pull(spec, container_tool="docker", runner=runner)
    assert refused.value.code == "digest_mismatch"
    assert runner.calls == []

def test_missing_tool_refuses_cleanly_before_runner() -> None:
    runner = _Runner()
    with pytest.raises(ImageRefused) as refused:
        execute_pull(_spec(), container_tool=None, runner=runner)
    assert refused.value.code == "container_tool_missing"
    assert runner.calls == []

def test_exit_and_exception_map_to_fail() -> None:
    nonzero = execute_pull(
        _spec(), container_tool="podman",
        runner=_Runner((3, "", "denied")))
    assert nonzero["result"] == "fail"
    assert nonzero["exit_code"] == 3
    assert nonzero["stderr"] == "denied"
    exploded = execute_pull(
        _spec(), container_tool="podman",
        runner=_Runner(RuntimeError("daemon exploded")))
    assert exploded["result"] == "fail"
    assert exploded["exit_code"] is None
    assert "RuntimeError" in exploded["error"]

def test_pull_pass_records_smoke_and_readies_fresh_host() -> None:
    spec = _spec()
    pulled = execute_pull(
        spec, container_tool="docker", runner=_Runner((0, "", "")))
    smoke = record_smoke(
        spec, pulled["result"], ran_on="ci-host",
        at="2026-12-13T12:00:00+00:00")
    assert smoke["result"] == "pass"
    found = smoke_for_digest(
        [smoke], digest=spec["digest"], manifest=spec["manifest"])
    assert found is not None
    check = fresh_host_check(
        spec, container_tool="docker", smoke=found["result"])
    assert check["state"] == "ready"
    # A failed pull never records as a pass.
    failed = execute_pull(
        spec, container_tool="docker", runner=_Runner((1, "", "boom")))
    failed_smoke = record_smoke(
        spec, failed["result"], ran_on="ci-host",
        at="2026-12-13T12:05:00+00:00")
    check2 = fresh_host_check(
        spec, container_tool="docker", smoke=failed_smoke["result"])
    assert check2["state"] == "not_ready"
    assert "smoke:fail" in check2["gaps"]
