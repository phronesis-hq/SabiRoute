"""SCIE-06 (phase 69): Developer Output Optimizer.

Covers the spec §9 SCIE-06 acceptance list and the phase-69 brief: exit status
preserved, stderr verbatim and distinguishable from stdout, failed tests
individually identifiable, recovery object for every lossy summary, disabled
config byte-identical, preview == actual, unknown (non-developer) commands
refused unchanged, secret-scrubbed fixtures and record, and the recorded RTK
comparison benchmark.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from sabiroute.context_intelligence.config import (
    ContextIntelligenceSettings,
    DeveloperOutputSettings,
)
from sabiroute.context_intelligence.contracts import LossClass
from sabiroute.context_intelligence.developer_output import (
    FAMILIES,
    REDACTED,
    CommandOutput,
    DeveloperOutputOptimizer,
    TestOutputSummarizer,
    adapter_for,
    detect_family,
    extract_fields,
    load_cases,
    optimize_command_output,
    preview_command_output,
    redact_argument,
    redact_arguments,
    redact_command,
    redact_text,
    required_diagnostic_lines,
    run_benchmark,
)
from sabiroute.context_intelligence.recovery import (
    LocalRecoveryStore,
    RecoveryStorageError,
    RecoveryTenantMismatch,
    cipher_for_key,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
FIXTURES = REPO_ROOT / "tests" / "fixtures" / "scie06" / "rtk_benchmark_cases.json"
RECORDED = REPO_ROOT / "docs" / "benchmarks" / "scie-06-rtk-comparison.json"
KEY = b"k" * 32
FAILED_ONE = "FAILED tests/test_alpha.py::test_one - AssertionError: expected 1, got 2"

PYTEST_STDOUT = (
    "============================= test session starts ==============================\n"
    "collected 5 items\n"
    "tests/test_alpha.py::test_a PASSED [ 20%]\n"
    "tests/test_alpha.py::test_b PASSED [ 40%]\n"
    "tests/test_alpha.py::test_c PASSED [ 60%]\n"
    "tests/test_alpha.py::test_one FAILED [ 80%]\n"
    "FAILED tests/test_alpha.py::test_one - AssertionError: expected 1, got 2\n"
    "tests/test_beta.py::test_two FAILED [100%]\n"
    "FAILED tests/test_beta.py::test_two - AssertionError: missing key\n"
    "=========================== 2 failed, 3 passed in 0.12s ============================\n"
)

def _store() -> LocalRecoveryStore:
    return LocalRecoveryStore(cipher_for_key(KEY, prefer="hmac"))

class _FailingStore:
    def put(self, *args: Any, **kwargs: Any) -> Any:
        raise RecoveryStorageError("storage unavailable")

    def get(self, *args: Any, **kwargs: Any) -> Any:
        raise RecoveryStorageError("storage unavailable")

    def delete(self, *args: Any, **kwargs: Any) -> bool:
        return False

    def purge_expired(self, now: float | None = None) -> int:
        return 0

    def stats(self, now: float | None = None) -> dict[str, Any]:
        return {}

def _enabled(**kwargs: Any) -> DeveloperOutputSettings:
    return DeveloperOutputSettings(enabled=True, **kwargs)

# --- config -----------------------------------------------------------------

def test_config_defaults_are_off():
    settings = DeveloperOutputSettings()
    assert settings.enabled is False
    assert settings.lossy_enabled is False
    assert settings.ttl_seconds is None
    root = ContextIntelligenceSettings()
    assert root.developer_output.enabled is False
    assert root.enabled is False
    # The default settings object passed explicitly is also inert.
    output = CommandOutput(command="pytest", stdout=PYTEST_STDOUT, exit_status=1)
    raw = optimize_command_output(output, settings=settings)
    assert raw.stdout == PYTEST_STDOUT
    assert raw.transform_record["applied"] is False

def test_settings_reject_unknown_keys_and_non_positive_ttl():
    with pytest.raises(ValueError):
        DeveloperOutputSettings(enabled=True, unknown_key=True)  # type: ignore[call-arg]
    with pytest.raises(ValueError):
        DeveloperOutputSettings(ttl_seconds=0)
    with pytest.raises(ValueError):
        ContextIntelligenceSettings(developer_output={"lossy": True})  # type: ignore[arg-type]

def test_disabled_settings_return_input_byte_identical():
    output = CommandOutput(
        command="pytest", args=("-q",), exit_status=1, stdout=PYTEST_STDOUT, stderr="err\n"
    )
    for settings in (None, DeveloperOutputSettings()):
        result = optimize_command_output(output, settings=settings)
        assert result.exit_status == 1
        assert result.stdout == PYTEST_STDOUT
        assert result.stderr == "err\n"
        assert result.transform_record["applied"] is False
        assert result.transform_record["reason"] == "disabled"

# --- exit status, streams, failing tests ------------------------------------

@pytest.mark.parametrize("status", [0, 1, 2, 126, 127, 137, -11, -9])
def test_exit_status_is_passed_through_unchanged(status):
    output = CommandOutput(
        command="pytest", exit_status=status, stdout=PYTEST_STDOUT, stderr="e\n"
    )
    result = optimize_command_output(output, settings=_enabled())
    assert result.exit_status == status
    assert result.transform_record["exit_status"] == status

def test_stderr_is_verbatim_and_stays_distinguishable():
    stderr = "FATAL: stderr line one\n  at frame (x.py:1)\nFATAL: stderr line one\n"
    stdout = "\n".join(
        ["2026-12-18T10:00:00Z INFO chunk " + str(i) for i in range(10)]
        + ["2026-12-18T10:00:00Z INFO chunk 0"] * 30
    )
    output = CommandOutput(
        command="pip", args=("install", "x"), exit_status=0, stdout=stdout, stderr=stderr
    )
    result = optimize_command_output(output, settings=_enabled())
    assert result.stderr == stderr  # byte-identical, never compacted
    assert "FATAL" not in result.stdout
    assert result.stdout != stdout  # stdout was compacted
    assert result.transform_record["stderr_verbatim"] is True

def test_failed_tests_remain_individually_identifiable():
    output = CommandOutput(
        command="pytest", args=("-q",), exit_status=1, stdout=PYTEST_STDOUT
    )
    result = optimize_command_output(output, settings=_enabled())
    assert result.transform_record["applied"] is True
    assert FAILED_ONE in result.stdout
    assert "FAILED tests/test_beta.py::test_two - AssertionError: missing key" in result.stdout
    assert "2 failed, 3 passed" in result.stdout
    # Passing test lines are summarised by count, not silently dropped.
    assert "passing test lines summarised" in result.stdout
    assert len(result.stdout) < len(PYTEST_STDOUT)
    # Never reduced to "tests failed".
    assert "tests failed" not in result.stdout.lower()

# --- adapter detection and family behaviour ---------------------------------

@pytest.mark.parametrize(
    ("command", "args", "family"),
    [
        ("git", ["status"], "git"),
        ("/usr/bin/git", ["log", "--oneline"], "git"),
        ("pytest", ["-q"], "tests"),
        ("python3", ["-m", "pytest", "tests/"], "tests"),
        ("uv", ["run", "pytest"], "tests"),
        ("npm", ["test"], "tests"),
        ("npm", ["run", "test"], "tests"),
        ("cargo", ["test"], "tests"),
        ("go", ["test", "./..."], "tests"),
        ("jest", [], "tests"),
        ("cargo", ["build"], "build"),
        ("go", ["build", "./..."], "build"),
        ("make", ["all"], "build"),
        ("tsc", ["--noEmit"], "build"),
        ("npm", ["run", "build"], "build"),
        ("pip", ["install", "requests"], "packages"),
        ("uv", ["sync"], "packages"),
        ("poetry", ["add", "x"], "packages"),
        ("npx", ["create-react-app", "x"], None),
        ("vim", ["README.md"], None),
        ("mcp-server", ["--stdio"], None),
        ("ruff", ["check", "src"], "linters"),
        ("mypy", ["src"], "linters"),
        ("eslint", ["src/"], "linters"),
        ("shellcheck", ["run.sh"], "linters"),
        ("docker", ["build", "."], "containers"),
        ("docker", ["compose", "up"], "containers"),
        ("podman", ["ps"], "containers"),
        ("kubectl", ["get", "pods"], None),
        ("helm", ["upgrade", "--install", "x"], None),
        ("terraform", ["plan"], None),
    ],
)
def test_adapter_family_detection(command, args, family):
    assert detect_family(command, tuple(args)) == family

def test_unknown_command_is_refused_unchanged():
    stdout = "some output\nsome output\nsome output\n"
    output = CommandOutput(
        command="mytool", args=("--x",), exit_status=3, stdout=stdout, stderr="e\n"
    )
    result = optimize_command_output(output, settings=_enabled())
    assert result.stdout == stdout
    assert result.stderr == "e\n"
    assert result.exit_status == 3
    assert result.transform_record["applied"] is False
    assert result.transform_record["reason"] == "unknown_command"
    assert result.transform_record["adapter"] == "unknown"

def test_explicit_runner_override_selects_family():
    output = CommandOutput(
        command="my-custom-test-harness", runner="tests", stdout=PYTEST_STDOUT, exit_status=1
    )
    result = optimize_command_output(output, settings=_enabled())
    assert result.transform_record["adapter"] == "tests"
    assert result.transform_record["applied"] is True

def test_git_adapter_preserves_paths_and_lines():
    stdout = (
        "On branch main\nChanges not staged for commit:\n"
        + "".join(f"\tmodified:   src/m_{i}.py\n" for i in range(12))
        + "\nno changes added to commit\n"
    )
    output = CommandOutput(command="git", args=("status",), stdout=stdout)
    result = optimize_command_output(output, settings=_enabled())
    assert result.transform_record["adapter"] == "git"
    assert "src/m_0.py" in result.stdout and "src/m_11.py" in result.stdout

def test_build_and_package_adapters_dedupe_repeated_lines():
    build = CommandOutput(
        command="cargo",
        args=("build",),
        exit_status=101,
        stdout="   Compiling foo v0.1.0\n" * 30 + "error[E0308]: mismatched types\n",
    )
    res_build = optimize_command_output(build, settings=_enabled())
    assert res_build.transform_record["adapter"] == "build"
    assert res_build.transform_record["applied"] is True
    assert "error[E0308]: mismatched types" in res_build.stdout
    assert res_build.stdout.count("Compiling foo") == 1
    assert "repeated" in res_build.stdout

    pkg = CommandOutput(
        command="pip",
        args=("install", "x"),
        stdout="WARNING: Retrying\n" * 20 + "Successfully installed x\n",
    )
    res_pkg = optimize_command_output(pkg, settings=_enabled())
    assert res_pkg.transform_record["adapter"] == "packages"
    assert res_pkg.transform_record["applied"] is True
    assert "Successfully installed x" in res_pkg.stdout
    assert len(res_pkg.stdout) < len(pkg.stdout)

# --- lossy summary + recovery ------------------------------------------------

def _test_output(**kwargs: Any) -> CommandOutput:
    defaults: dict[str, Any] = {
        "command": "pytest",
        "args": ("-q",),
        "exit_status": 1,
        "stdout": PYTEST_STDOUT,
    }
    defaults.update(kwargs)
    return CommandOutput(**defaults)

def test_lossless_path_needs_no_recovery_object():
    result = optimize_command_output(_test_output(), settings=_enabled())
    assert result.transform_record["applied"] is True
    assert result.transform_record["recovery_ref"] is None
    assert result.transform_record["loss_class"] == LossClass.LOSSLESS.value

def test_lossy_not_run_when_not_enabled():
    store = _store()
    result = optimize_command_output(
        _test_output(),
        settings=_enabled(),
        store=store,
        tenant_id="tenant-a",
    )
    assert result.transform_record["lossy_requested"] is False
    assert "lossy_attempt" not in result.transform_record
    assert result.transform_record["loss_class"] == LossClass.LOSSLESS.value
    assert store.stats()["entries"] == 0

def test_lossy_not_attempted_for_non_test_family():
    store = _store()
    build = CommandOutput(
        command="cargo", args=("build",), exit_status=101,
        stdout="   Compiling foo v0.1.0\n" * 20 + "error[E0308]: mismatched types\n",
    )
    result = optimize_command_output(
        build, settings=_enabled(lossy_enabled=True), store=store, tenant_id="tenant-a"
    )
    assert result.transform_record["lossy_requested"] is False
    assert store.stats()["entries"] == 0

def test_lossy_summary_requires_recovery_store():
    # No store: the lossy summary does not run; the lossless result stands.
    result = optimize_command_output(
        _test_output(), settings=_enabled(lossy_enabled=True), store=None, tenant_id="tenant-a"
    )
    assert result.transform_record["lossy_requested"] is True
    attempt = result.transform_record["lossy_attempt"]
    assert attempt["applied"] is False
    assert attempt["recovery_failure"] == "disabled"
    # Planned fallback: the pass-through original, not a summary and not the
    # lossless compaction.
    assert result.transform_record["applied"] is False
    assert result.transform_record["reason"] == "lossy_fallback_original"
    assert result.stdout == PYTEST_STDOUT
    # No tenant: also refused, and nothing stored.
    store = _store()
    no_tenant = optimize_command_output(
        _test_output(), settings=_enabled(lossy_enabled=True), store=store, tenant_id=None
    )
    assert no_tenant.transform_record["lossy_attempt"]["recovery_failure"] == "tenant_required"
    assert no_tenant.stdout == PYTEST_STDOUT
    assert no_tenant.transform_record["reason"] == "lossy_fallback_original"
    assert store.stats()["entries"] == 0

def test_lossy_summary_stores_original_and_carries_recovery_ref():
    store = _store()
    result = optimize_command_output(
        _test_output(),
        settings=_enabled(lossy_enabled=True, ttl_seconds=600),
        store=store,
        tenant_id="tenant-a",
    )
    record = result.transform_record
    assert record["applied"] is True
    assert record["loss_class"] == LossClass.REVERSIBLE_LOSSY.value
    reference = record["recovery_ref"]
    assert reference is not None and reference.startswith("rec_")
    assert record["lossy_attempt"]["applied"] is True
    # The summary preserves failing names and totals and is smaller.
    assert FAILED_ONE in result.stdout
    assert "FAILED tests/test_beta.py::test_two - AssertionError: missing key" in result.stdout
    assert "2 failed, 3 passed" in result.stdout
    assert len(result.stdout) < len(PYTEST_STDOUT)
    assert "non-failing lines omitted" in result.stdout
    # Original stdout is recoverable from the store, tenant-scoped.
    stored = store.get("tenant-a", reference)
    assert stored.content == PYTEST_STDOUT
    with pytest.raises(RecoveryTenantMismatch):
        store.get("tenant-b", reference)
    # Record carries extracted details only, never the whole output text.
    dumped = json.dumps(record)
    assert "collected 5 items" not in dumped
    assert PYTEST_STDOUT not in dumped
    assert "tests/test_alpha.py::test_one" in record["fields"]["failing_tests"]

def test_lossy_summary_falls_back_when_store_fails():
    result = optimize_command_output(
        _test_output(),
        settings=_enabled(lossy_enabled=True),
        store=_FailingStore(),
        tenant_id="tenant-a",
    )
    attempt = result.transform_record["lossy_attempt"]
    assert attempt["applied"] is False
    assert attempt["recovery_failure"] == "storage"
    # Falls back to the pass-through original, never to a summary without a
    # recovery object and never to the lossless compaction.
    assert result.transform_record["applied"] is False
    assert result.transform_record["reason"] == "lossy_fallback_original"
    assert result.stdout == PYTEST_STDOUT
    assert result.stderr == ""
    assert result.transform_record["fields"]["recovery_reference"] is None

def test_summarizer_declares_reversible_lossy_and_needs_recovery_ref():
    summarizer = TestOutputSummarizer()
    descriptor = summarizer.descriptor()
    assert descriptor.loss_class is LossClass.REVERSIBLE_LOSSY
    assert descriptor.recovery_compatibility_version == "1.0.0"
    # Without a recovery_ref the optimizer returns the original.
    plain = summarizer.optimize_sync(
        __import__(
            "sabiroute.context_intelligence.contracts", fromlist=["OptimizationContext"]
        ).OptimizationContext(
            tenant_id=None, request_id="r", provider=None, model=None,
            workload="test", query=None, token_budget=None, cache_sensitive=False,
            content_type="terminal",
        ),
        PYTEST_STDOUT,
    )
    assert plain.applied is False
    assert plain.content == PYTEST_STDOUT
    assert plain.metadata["reason"] == "recovery_ref_required_for_lossy"

# --- preview, record, redaction ----------------------------------------------

def test_preview_equals_actual_lossless():
    output = _test_output()
    actual = optimize_command_output(output, settings=_enabled())
    preview = preview_command_output(output, settings=_enabled())
    assert preview.exit_status == actual.exit_status
    assert preview.stdout == actual.stdout
    assert preview.stderr == actual.stderr
    assert preview.transform_record["preview"] is True
    assert actual.transform_record["preview"] is False
    # The preview never touches the recovery store.
    store = _store()
    optimiser = DeveloperOutputOptimizer(
        _enabled(lossy_enabled=True), store=store, tenant_id="tenant-a"
    )
    optimiser.preview(output)
    assert store.stats()["entries"] == 0

def test_transform_record_is_json_serialisable_and_content_free():
    canary = "CANARY_VALUE_9f3a"
    output = CommandOutput(
        command="pytest", args=("-q",), exit_status=1,
        stdout=PYTEST_STDOUT + f"# {canary}\n", stderr=f"stderr {canary}\n",
    )
    result = optimize_command_output(output, settings=_enabled())
    dumped = json.dumps(result.transform_record)
    assert canary not in dumped
    parsed = json.loads(dumped)
    for key in (
        "adapter", "applied", "reason", "command", "exit_status", "loss_class",
        "original_token_estimate", "optimized_token_estimate", "tokens_saved",
        "stderr_verbatim", "exit_status_verbatim", "fields",
    ):
        assert key in parsed
    fields = parsed["fields"]
    for key in (
        "command", "exit_code", "stdout_sha256", "stderr_sha256", "stderr_verbatim",
        "errors", "warnings", "file_references", "test_totals", "failing_tests",
        "recovery_reference",
    ):
        assert key in fields

@pytest.mark.parametrize(
    ("raw", "secret"),
    [
        (["--token=abc123"], "abc123"),
        (["--password", "hunter2"], "hunter2"),
        (["--api-key", "k-123"], "k-123"),
        (["API_SECRET=zzz"], "zzz"),
        (["https://user:pw@example.com/repo.git"], "pw"),
        (["ghp_AAAAAAAAAAAAAAAAAAAAAAAAAAAA"], "ghp_AAAA"),
        (["sk-1234567890abcdefghijklmnop"], "sk-1234"),
    ],
)
def test_redaction_variants(raw, secret):
    redacted = redact_arguments(raw)
    assert secret not in " ".join(redacted)
    assert REDACTED in " ".join(redacted)

def test_record_redacts_secret_command_arguments():
    output = CommandOutput(
        command="git",
        args=(
            "clone",
            "https://user:pw@example.com/repo.git",
            "--token=ghp_AAAAAAAAAAAAAAAAAAAAAAAAAAAA",
        ),
        stdout="Cloning into 'repo'...\ndone.\n",
    )
    result = optimize_command_output(output, settings=_enabled())
    command = result.transform_record["command"]
    assert "pw" not in command.replace("user", "")
    assert "ghp_" not in command
    assert command.count(REDACTED) >= 2
    assert redact_command("git", ["--password", "x"]) == f"git --password {REDACTED}"
    assert redact_argument("--api-key=abc") == f"--api-key={REDACTED}"

def test_input_object_is_not_mutated():
    output = CommandOutput(command="pytest", args=("-q",), exit_status=1, stdout=PYTEST_STDOUT)
    before = (output.command, output.args, output.exit_status, output.stdout, output.stderr)
    optimize_command_output(
        output, settings=_enabled(lossy_enabled=True), store=_store(), tenant_id="tenant-a"
    )
    assert (output.command, output.args, output.exit_status, output.stdout, output.stderr) == before
    assert isinstance(output.args, tuple)

# --- adapters registry and benchmark ------------------------------------------

def test_every_family_has_an_adapter_with_a_compactor():
    assert set(FAMILIES) == {"git", "tests", "build", "packages", "linters", "containers"}
    for family in FAMILIES:
        adapter = adapter_for(family)
        assert adapter.family == family
        assert adapter.optimizer.name in {"terminal", "logs"}
        assert adapter.lossy_supported is (family == "tests")
        assert adapter.optimizer.descriptor().loss_class is LossClass.LOSSLESS
    with pytest.raises(ValueError):
        adapter_for("unknown")

def test_fixtures_are_scrubbed_and_benchmark_all_correct():
    document = json.loads(FIXTURES.read_text())
    assert document["scrubbed"] is True
    cases = load_cases(FIXTURES)
    assert len(cases) >= 6
    report = run_benchmark(cases, repeats=3, rtk_binary=None)
    assert report["totals"]["all_correct"] is True
    assert report["totals"]["optimized_tokens"] <= report["totals"]["baseline_tokens"]
    for row in report["cases"]:
        assert row["correct"] is True, row
        if row["applied"]:
            assert row["optimized_tokens"] <= row["baseline_tokens"]
    # The recorded fixture command redacts its synthetic token.
    git_log = next(row for row in report["cases"] if row["name"] == "git_log")
    assert "ghp_" not in git_log["command"]
    assert REDACTED in git_log["command"]

def test_recorded_rtk_benchmark_matches_fresh_run():
    assert RECORDED.exists(), "docs/benchmarks/scie-06-rtk-comparison.json missing"
    recorded = json.loads(RECORDED.read_text())
    report = run_benchmark(load_cases(FIXTURES), repeats=2, rtk_binary=None)
    assert recorded["benchmark"] == "scie-06-developer-output-rtk-comparison"
    assert recorded["rtk"]["available"] == report["rtk"]["available"]
    assert recorded["rtk"]["comparison"] in {"rtk_not_available", "adapter_not_reviewed"}
    by_name = {row["name"]: row for row in recorded["cases"]}
    for row in report["cases"]:
        rec = by_name[row["name"]]
        assert rec["baseline_tokens"] == row["baseline_tokens"]
        assert rec["optimized_tokens"] == row["optimized_tokens"]
        assert rec["tokens_saved"] == row["tokens_saved"]
        assert rec["correct"] == row["correct"]
        assert rec["correctness"] == row["correctness"]
        assert rec["command"] == row["command"]
    assert recorded["totals"]["baseline_tokens"] == report["totals"]["baseline_tokens"]
    assert recorded["totals"]["optimized_tokens"] == report["totals"]["optimized_tokens"]
    assert all(row["wall_clock_ms_median"] >= 0 for row in recorded["cases"])


# --- spec §6.3 record fields, diff exactness, docs and skills ------------------

def test_record_fields_carry_errors_warnings_paths_totals_and_failing_tests():
    stdout = (
        "tests/test_alpha.py::test_a PASSED [ 50%]\n"
        "FAILED tests/test_alpha.py::test_one - AssertionError: expected 1, got 2\n"
        "src/sabiroute/module.py:42:5: error: undefined name 'x'\n"
        "src/sabiroute/module.py:43: warning: unused variable 'y'\n"
        "=========================== 1 failed, 1 passed in 0.12s ============================\n"
    )
    stderr = "WARNING: SabiRoute fixture warning on stderr\n"
    output = CommandOutput(
        command="pytest", args=("-q", "--token=ghp_AAAAAAAAAAAAAAAAAAAAAAAAAAAA"),
        exit_status=1, stdout=stdout, stderr=stderr,
    )
    result = optimize_command_output(output, settings=_enabled())
    fields = result.transform_record["fields"]
    assert fields["command"] == f"pytest -q --token={REDACTED}"
    assert "ghp_" not in fields["command"]
    assert fields["exit_code"] == 1
    assert fields["stdout_sha256"] != fields["stderr_sha256"]
    assert fields["stderr_verbatim"] is True
    # errors and warnings preserved
    assert any("error: undefined name" in line for line in fields["errors"])
    assert any("FAILED tests/test_alpha.py::test_one" in line for line in fields["errors"])
    assert any("warning: unused variable" in line for line in fields["warnings"])
    assert any("WARNING: SabiRoute fixture warning" in line for line in fields["warnings"])
    # file paths and line numbers
    assert {"path": "src/sabiroute/module.py", "line": 42} in fields["file_references"]
    assert {"path": "src/sabiroute/module.py", "line": 43} in fields["file_references"]
    # test totals and failing tests individually identifiable
    assert any("1 failed, 1 passed" in line for line in fields["test_totals"])
    assert "tests/test_alpha.py::test_one" in fields["failing_tests"]
    # lossless path: no omitted content -> no recovery reference
    assert fields["recovery_reference"] is None
    # record stays JSON-serialisable
    json.dumps(result.transform_record)

def test_record_fields_carry_build_error_details_and_linter_family():
    build = CommandOutput(
        command="cargo", args=("build",), exit_status=101,
        stdout="   Compiling foo v0.1.0\n" * 5
        + "warning: unused variable: `x`\n  --> src/lib.rs:10:5\nerror[E0308]: mismatched types\n",
    )
    res = optimize_command_output(build, settings=_enabled())
    fields = res.transform_record["fields"]
    assert any("error[E0308]" in line for line in fields["errors"])
    assert any("warning: unused variable" in line for line in fields["warnings"])
    assert {"path": "src/lib.rs", "line": 10} in fields["file_references"]

    lint = CommandOutput(
        command="ruff", args=("check", "src"), exit_status=1,
        stdout="src/sabiroute/a.py:3:1: F401 `os` imported but unused\n"
        "src/sabiroute/a.py:9:5: E501 Line too long\n"
        "Found 2 errors.\n",
    )
    lint_res = optimize_command_output(lint, settings=_enabled())
    assert lint_res.transform_record["adapter"] == "linters"
    lint_fields = lint_res.transform_record["fields"]
    assert {"path": "src/sabiroute/a.py", "line": 3} in lint_fields["file_references"]
    assert {"path": "src/sabiroute/a.py", "line": 9} in lint_fields["file_references"]
    assert any("Found 2 errors" in line for line in lint_fields["errors"])
    # the lint adapter is lossless and keeps every diagnostic
    assert lint_res.stdout == lint.stdout

def test_container_adapter_dedupes_repeated_layer_lines():
    container = CommandOutput(
        command="docker", args=("build", "."), exit_status=1,
        stdout="Step 1/3 : FROM python:3.12\n" * 8 + "ERROR: failed to solve: process failed\n",
    )
    res = optimize_command_output(container, settings=_enabled())
    assert res.transform_record["adapter"] == "containers"
    assert res.transform_record["applied"] is True
    assert "ERROR: failed to solve: process failed" in res.stdout
    assert len(res.stdout) < len(container.stdout)

def test_deployment_cli_is_refused_unchanged():
    output = CommandOutput(command="kubectl", args=("get", "pods"), stdout="pods\n" * 20)
    result = optimize_command_output(output, settings=_enabled())
    assert result.stdout == output.stdout
    assert result.transform_record["applied"] is False
    assert result.transform_record["reason"] == "unknown_command"

def test_git_diff_hunks_are_never_pruned():
    diff = (
        "diff --git a/src/a.py b/src/a.py\n"
        "index 1111111..2222222 100644\n"
        "--- a/src/a.py\n+++ b/src/a.py\n"
        "@@ -1,4 +1,4 @@\n"
        " def f(x):\n-    return x\n+    return x + 1\n"
        "@@ -10,3 +10,4 @@\n ctx = 1\n" + "".join(f"+line_{i} = {i}\n" for i in range(6))
    )
    output = CommandOutput(command="git", args=("diff",), stdout=diff, exit_status=0)
    result = optimize_command_output(output, settings=_enabled())
    # Exact hunks, headers and line numbers are preserved; patches are not pruned.
    assert result.stdout == diff
    assert result.transform_record["applied"] is False
    assert result.transform_record["adapter"] == "git"

def test_recovery_reference_is_set_for_lossy_omitted_content():
    store = _store()
    result = optimize_command_output(
        _test_output(), settings=_enabled(lossy_enabled=True),
        store=store, tenant_id="tenant-a",
    )
    fields = result.transform_record["fields"]
    assert fields["recovery_reference"] == result.transform_record["recovery_ref"]
    assert fields["recovery_reference"] is not None
    assert "tests/test_alpha.py::test_one" in fields["failing_tests"]
    assert any("2 failed, 3 passed" in line for line in fields["test_totals"])

def test_portable_skill_packs_are_shipped_in_the_repo_skills_location():
    packs = REPO_ROOT / "src" / "sabiroute" / "harness" / "skill_packs"
    catalogs = REPO_ROOT / "src" / "sabiroute" / "harness" / "catalogs"
    for skill_id in ("sabiroute-context-optimizer", "sabiroute-compression-benchmark"):
        payload = (packs / skill_id / "SKILL.md").read_text()
        assert payload.startswith("---\nname: " + skill_id + "\n")
        assert "description:" in payload.split("---")[1]
        catalog = (catalogs / f"{skill_id}.catalog.yaml").read_text()
        assert f"id: {skill_id}" in catalog
        assert "kind: skill" in catalog
        assert f"path_ref: skills/{skill_id}" in catalog
    optimiser_skill = (packs / "sabiroute-context-optimizer" / "SKILL.md").read_text()
    assert "never claims the gateway can change a provider" in optimiser_skill
    assert "recovery.require_recovery_for_lossy" in optimiser_skill
    benchmark_skill = (packs / "sabiroute-compression-benchmark" / "SKILL.md").read_text()
    assert "Token reduction alone is not a result" in benchmark_skill
    assert "rtk.available: false" in benchmark_skill

def test_agent_config_and_docs_are_present():
    doc = (REPO_ROOT / "docs" / "scie-06-developer-output-optimizer.md").read_text()
    for needle in (
        "developer_output", "enabled: false", "lossy_enabled: false", "ttl_seconds",
        "## Portable agent configuration", "Claude Code", "Codex", "OpenCode",
        "sabiroute-context-optimizer", "sabiroute-compression-benchmark",
        "## Permissions and security", "## Lossy path and recovery",
    ):
        assert needle in doc, needle


# --- review-r1 regressions on PR #297 (phase 69) ------------------------------

def _summarize(stdout: str):
    from sabiroute.context_intelligence.contracts import OptimizationContext

    context = OptimizationContext(
        tenant_id="tenant-a", request_id="r", provider=None, model=None,
        workload="developer_output:tests", query=None, token_budget=None,
        cache_sensitive=False, content_type="terminal",
    )
    return TestOutputSummarizer().optimize_sync(context, stdout, recovery_ref="rec_reg")

PYTEST_TRACEBACK_STDOUT = (
    "tests/test_alpha.py::test_a PASSED [ 25%]\n"
    "tests/test_alpha.py::test_one FAILED [ 50%]\n"
    "tests/test_beta.py::test_two FAILED [ 75%]\n"
    "tests/test_gamma.py::test_three PASSED [100%]\n"
    "=================================== FAILURES ===================================\n"
    "_________________________________ test_one _____________________________________\n"
    "def test_one():\n"
    ">       assert value == 1\n"
    "E       assert 2 == 1\n"
    "tests/test_alpha.py:10: AssertionError\n"
    "_____________________________ Captured traceback _______________________________\n"
    "Traceback (most recent call last):\n"
    '  File "tests/test_gamma.py", line 22, in helper\n'
    "    raise ValueError(\"boom\")\n"
    "ValueError: boom\n"
    "FAILED tests/test_alpha.py::test_one - AssertionError: assert 2 == 1\n"
    "FAILED tests/test_beta.py::test_two - AssertionError: missing key\n"
    "=========================== 2 failed, 2 passed in 0.12s ============================\n"
)

def test_summarizer_preserves_pytest_node_failed_lines_and_traceback():
    result = _summarize(PYTEST_TRACEBACK_STDOUT)
    assert result.applied is True
    assert len(result.content) < len(PYTEST_TRACEBACK_STDOUT)
    # pytest node lines with FAILED keep failing test names individually.
    assert "tests/test_alpha.py::test_one FAILED [ 50%]" in result.content
    assert "tests/test_beta.py::test_two FAILED [ 75%]" in result.content
    # Passing node lines may be omitted, failing diagnostics never.
    for line in required_diagnostic_lines(PYTEST_TRACEBACK_STDOUT):
        assert line in result.content, line
    # The traceback frame keeps path + line and its source/diagnostic lines.
    assert '  File "tests/test_gamma.py", line 22, in helper' in result.content
    assert '    raise ValueError("boom")' in result.content
    assert "ValueError: boom" in result.content
    assert "E       assert 2 == 1" in result.content

def test_summarizer_preserves_jest_cross_bullets_and_go_panic():
    jest = (
        "PASS src/a.test.js\n"
        "  \u2713 passes\n" * 12
        + "FAIL src/b.test.js\n"
        "  \u2715 breaks on input\n"
        "  \u25cf test suite failed\n"
        "Tests:       1 failed, 12 passed, 13 total\n"
    )
    res_jest = _summarize(jest)
    assert res_jest.applied is True
    assert "  \u2715 breaks on input" in res_jest.content
    assert "  \u25cf test suite failed" in res_jest.content
    assert "Tests:       1 failed, 12 passed, 13 total" in res_jest.content

    go_panic = (
        "ok  \tpkg/a\t0.10s\n" * 12
        + "panic: runtime error: index out of range\n\n"
        "goroutine 7 [running]:\n"
        "pkg/a.List(0xc000)\n"
        "\t/src/pkg/a.go:42 +0x1d\n"
    )
    res_go = _summarize(go_panic)
    assert res_go.applied is True
    assert "panic: runtime error: index out of range" in res_go.content
    assert "goroutine 7 [running]:" in res_go.content
    assert "\t/src/pkg/a.go:42 +0x1d" in res_go.content

def test_required_diagnostics_agree_between_summarizer_and_benchmark():
    for stdout in (PYTEST_TRACEBACK_STDOUT, PYTEST_STDOUT):
        result = _summarize(stdout)
        assert result.applied is True
        for line in required_diagnostic_lines(stdout):
            assert line in result.content, line
    # The benchmark marker list is the same shared list.
    from sabiroute.context_intelligence.developer_output.benchmark import (
        failing_marker_lines,
    )

    markers = failing_marker_lines(PYTEST_TRACEBACK_STDOUT)
    assert "tests/test_alpha.py::test_one FAILED [ 50%]" in markers
    assert any(line.startswith('  File "tests/test_gamma.py", line 22') for line in markers)

def test_record_fields_redact_secrets_in_error_and_warning_lines():
    token = "ghp_BBBBBBBBBBBBBBBBBBBBBBBBBBBB"
    stdout = (
        "src/a/b.py:12: error: request failed with token " + token + "\n"
        "warning: Authorization: Bearer sk-1234567890abcdefghijklmnop\n"
        "src/a/b.py:13: warning: API_SECRET=" + token + " leaked in env\n"
    )
    output = CommandOutput(command="ruff", args=("check", "src"), exit_status=1, stdout=stdout)
    result = optimize_command_output(output, settings=_enabled())
    fields = result.transform_record["fields"]
    dumped = json.dumps(fields)
    assert token not in dumped
    assert "sk-1234" not in dumped
    assert REDACTED in dumped
    assert fields["errors"] and "error: request failed with token" in fields["errors"][0]
    assert any("warning: API_SECRET=" in line for line in fields["warnings"])
    assert redact_text("x --token=" + token) == f"x --token={REDACTED}"

def test_file_references_parse_python_traceback_file_line():
    stdout = (
        "Traceback (most recent call last):\n"
        '  File "tests/test_gamma.py", line 22, in helper\n'
        '  File "/src/pkg/mod.py", line 7, in run\n'
        "ValueError: boom\n"
    )
    fields = extract_fields(stdout, "")
    refs = fields["file_references"]
    assert {"path": "tests/test_gamma.py", "line": 22} in refs
    assert {"path": "/src/pkg/mod.py", "line": 7} in refs
    assert all(ref["line"] is not None for ref in refs)

def test_preview_equals_actual_with_lossy_enabled_and_stores_nothing():
    store = _store()
    settings = _enabled(lossy_enabled=True, ttl_seconds=600)
    output = _test_output()
    actual = optimize_command_output(output, settings=settings, store=store, tenant_id="tenant-a")
    entries_after_actual = store.stats()["entries"]
    preview = preview_command_output(
        output, settings=settings, store=store, tenant_id="tenant-a"
    )
    assert preview.exit_status == actual.exit_status
    assert preview.stdout == actual.stdout
    assert preview.stderr == actual.stderr
    assert preview.transform_record["preview"] is True
    assert preview.transform_record["applied"] is True
    assert preview.transform_record["loss_class"] == LossClass.REVERSIBLE_LOSSY.value
    # A preview has no recovery object yet, and creates none.
    assert preview.transform_record["recovery_ref"] is None
    assert preview.transform_record["fields"]["recovery_reference"] is None
    assert preview.transform_record["recovery_pending"] is True
    assert store.stats()["entries"] == entries_after_actual
    # The live path carries the real reference.
    assert actual.transform_record["recovery_ref"].startswith("rec_")
    assert "recovery_pending" not in actual.transform_record


def test_lossy_preview_without_store_or_tenant_matches_live_pass_through():
    store = _store()
    settings = _enabled(lossy_enabled=True, ttl_seconds=600)
    output = _test_output()
    original = output.stdout

    no_store_actual = optimize_command_output(
        output, settings=settings, store=None, tenant_id="tenant-a"
    )
    no_store_preview = preview_command_output(output, settings=settings, tenant_id="tenant-a")
    assert no_store_actual.stdout == original
    assert no_store_preview.stdout == no_store_actual.stdout
    assert no_store_preview.stderr == no_store_actual.stderr
    assert no_store_preview.exit_status == no_store_actual.exit_status
    assert no_store_preview.transform_record["lossy_attempt"]["recovery_failure"] == "disabled"
    assert no_store_preview.transform_record["reason"] == "lossy_fallback_original"

    no_tenant_actual = optimize_command_output(output, settings=settings, store=store)
    entries = store.stats()["entries"]
    no_tenant_preview = preview_command_output(output, settings=settings, store=store)
    assert no_tenant_actual.stdout == original
    assert no_tenant_preview.stdout == no_tenant_actual.stdout
    assert (
        no_tenant_preview.transform_record["lossy_attempt"]["recovery_failure"]
        == "tenant_required"
    )
    assert store.stats()["entries"] == entries

    # The optimizer object uses its own store/tenant, so its preview matches
    # its live path too.
    optimizer = DeveloperOutputOptimizer(
        settings=settings, store=store, tenant_id="tenant-a", request_id="req-prev"
    )
    assert optimizer.preview(output).stdout == optimizer.optimize(output).stdout
    assert optimizer.preview(output).transform_record["applied"] is True


def test_lossy_preview_with_unusable_store_matches_live_pass_through():
    class _BrokenStore:
        def stats(self):
            raise RuntimeError("store offline")

        def put(self, *args, **kwargs):
            raise RuntimeError("store offline")

    settings = _enabled(lossy_enabled=True, ttl_seconds=600)
    output = _test_output()
    preview = preview_command_output(
        output, settings=settings, store=_BrokenStore(), tenant_id="tenant-a"
    )
    assert preview.stdout == output.stdout
    assert preview.transform_record["applied"] is False
    assert preview.transform_record["lossy_attempt"]["recovery_failure"] == "storage"


def test_fields_extract_jest_default_bullet_and_vitest_fail_node_names():
    jest_stdout = (
        "FAIL src/math.test.js\n"
        "  ● math › adds numbers\n"
        "\n"
        "    expect(received).toBe(expected)\n"
        "\n"
        "  ● math › divides zero\n"
        "\n"
        "Tests:       2 failed, 3 passed, 5 total\n"
    )
    jest = optimize_command_output(
        CommandOutput(command="npx", args=("jest",), exit_status=1, stdout=jest_stdout),
        settings=_enabled(),
    )
    jest_failing = jest.transform_record["fields"]["failing_tests"]
    assert "math › adds numbers" in jest_failing
    assert "math › divides zero" in jest_failing
    jest_errors = jest.transform_record["fields"]["errors"]
    assert any("● math › adds numbers" in line for line in jest_errors)

    vitest_stdout = (
        " ❯ test/foo.test.ts (2 tests | 1 failed)\n"
        " FAIL  test/foo.test.ts > math > adds numbers\n"
        "AssertionError: expected 1 to be 2\n"
        " Test Files  1 failed (1)\n"
        "      Tests  1 failed | 1 passed (2)\n"
    )
    vitest = optimize_command_output(
        CommandOutput(command="npx", args=("vitest", "run"), exit_status=1, stdout=vitest_stdout),
        settings=_enabled(),
    )
    vitest_failing = vitest.transform_record["fields"]["failing_tests"]
    assert "test/foo.test.ts > math > adds numbers" in vitest_failing
    fields = extract_fields(jest_stdout, "")
    assert "src/math.test.js" in fields["failing_tests"]


def test_summarizer_preserves_go_panic_column_zero_function_frames():
    stdout = (
        "".join(f"ok  \tpkg/b{i:02d}\t0.10s\n" for i in range(12))
        + "tests\n"
        "panic: runtime error: index out of range [5] with length 3\n"
        "goroutine 7 [running]:\n"
        "pkg/a.List(0xc000, 0x3)\n"
        "\t/src/pkg/a.go:42 +0x1d\n"
        "created by main.main in goroutine 1\n"
        "\t/src/main.go:9 +0x99\n"
    )
    res = _summarize(stdout)
    assert res.applied is True
    for marker in (
        "panic: runtime error: index out of range [5] with length 3",
        "goroutine 7 [running]:",
        "pkg/a.List(0xc000, 0x3)",
        "\t/src/pkg/a.go:42 +0x1d",
        "created by main.main in goroutine 1",
    ):
        assert marker in res.content
    required = required_diagnostic_lines(stdout)
    assert "pkg/a.List(0xc000, 0x3)" in required
    lines = res.content.splitlines()
    assert all(line in lines for line in required)
