"""SCIE-06 real end-to-end proof on captured developer-command output (local, default-off tool).

Runs real commands in this checkout, passes captured output through the public
optimize_command_output API with DeveloperOutputSettings(enabled=True), and writes a
sanitized dated evidence JSON. Never invents RTK results: RTK is not installed.

Run: PYTHONPATH=src ./.venv/bin/python artifacts/scie-06-e2e-2026-12-24/run_e2e.py
"""

from __future__ import annotations

import datetime
import hashlib
import json
import platform
import subprocess
import sys
from pathlib import Path

from sabiroute.context_intelligence.compression.base import token_estimate_text
from sabiroute.context_intelligence.config import DeveloperOutputSettings
from sabiroute.context_intelligence.developer_output import CommandOutput, optimize_command_output
from sabiroute.context_intelligence.developer_output.benchmark import (
    failing_marker_lines,
    rtk_probe,
)
from sabiroute.context_intelligence.developer_output.redaction import redact_command

PY = sys.executable

CASES = [
    ("git_status_short", "git", ("status", "--short")),
    ("git_status_long", "git", ("status",)),
    (
        "pytest_verbose_pass",
        PY,
        ("-m", "pytest", "-v", "tests/test_scie_06_developer_output.py"),
    ),
    (
        "pytest_verbose_fail_harness_pin_drift",
        PY,
        ("-m", "pytest", "-v", "tests/test_harness_conformance_r2b.py"),
    ),
    (
        "ruff_check_developer_output",
        str(Path(PY).parent / "ruff"),
        ("check", "src/sabiroute/context_intelligence/developer_output/"),
    ),
]


def sanitize(text: str) -> str:
    return text.replace("/Users/airm2", "[HOME]")


def command_name(command: str) -> str:
    if command == PY:
        return "python"
    return str(Path(command).name) if "/" in command else command


def main() -> None:
    root = Path.cwd()
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], capture_output=True, text=True
    ).stdout.strip()
    branch = subprocess.run(
        ["git", "rev-parse", "--abbrev-ref", "HEAD"], capture_output=True, text=True
    ).stdout.strip()
    env = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True
    ).stdout.strip()
    settings = DeveloperOutputSettings(enabled=True)
    cases = []
    for name, command, args in CASES:
        proc = subprocess.run([command, *args], capture_output=True, text=True, cwd=root)
        stdout, stderr = sanitize(proc.stdout), sanitize(proc.stderr)
        output = CommandOutput(
            command=command_name(command),
            args=args,
            exit_status=proc.returncode,
            stdout=stdout,
            stderr=stderr,
        )
        result = optimize_command_output(output, settings=settings, store=None, tenant_id=None)
        record = result.transform_record
        markers = failing_marker_lines(stdout)
        changed = result.stdout != stdout
        recoverable = (
            (record.get("applied") and record.get("loss_class") == "lossless")
            or (record.get("applied") and record.get("recovery_ref") is not None)
            or (record.get("applied") is False and not changed)
        )
        checks = {
            "exit_status_preserved": result.exit_status == proc.returncode,
            "stderr_byte_equal": result.stderr == stderr,
            "failing_names_present": all(line in result.stdout for line in markers),
            "recoverable": bool(recoverable),
            "streams_not_merged": stderr == "" or stderr not in result.stdout,
            "failed_run_not_summarised_to_failure_only": (
                proc.returncode == 0 or bool(markers) or not changed
            ),
        }
        cases.append(
            {
                "name": name,
                "command": sanitize(redact_command(command_name(command), args)),
                "exit_status_raw": proc.returncode,
                "exit_status_returned": result.exit_status,
                "stdout_bytes_before": len(stdout.encode()),
                "stdout_bytes_after": len(result.stdout.encode()),
                "stdout_changed": changed,
                "stdout_sha256_before": hashlib.sha256(stdout.encode()).hexdigest(),
                "stdout_sha256_after": hashlib.sha256(result.stdout.encode()).hexdigest(),
                "stderr_bytes": len(stderr.encode()),
                "stderr_sha256_before": hashlib.sha256(stderr.encode()).hexdigest(),
                "stderr_sha256_after": hashlib.sha256(result.stderr.encode()).hexdigest(),
                "before_token_estimate": token_estimate_text(stdout),
                "after_token_estimate": token_estimate_text(result.stdout),
                "tokens_saved": max(
                    0, token_estimate_text(stdout) - token_estimate_text(result.stdout)
                ),
                "failing_marker_count": len(markers),
                "correctness": checks,
                "correct": all(checks.values()),
                "transform_record": record,
            }
        )
    evidence = {
        "schema": "scie-06-e2e-evidence/1",
        "recorded_at": datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds"),
        "repository": "SabiRoute",
        "head": head,
        "branch": branch,
        "python": platform.python_version(),
        "executable": sanitize(PY),
        "working_tree": sanitize(env),
        "settings": {
            "developer_output.enabled": settings.enabled,
            "developer_output.lossy_enabled": settings.lossy_enabled,
        },
        "api": "sabiroute.context_intelligence.developer_output.optimize_command_output",
        "scope_note": (
            "SCIE-06 is a local developer tool, default-off, not in the gateway request path. "
            "Captured outputs were sanitized ([HOME]) before writing this file.",
        ),
        "rtk": {**rtk_probe(), "comparison": "rtk_not_available"},
        "rtk_note": (
            "RTK is not installed and the license/API review is pending; "
            "no RTK comparison numbers are claimed."
        ),
        "cases": cases,
    }
    out = Path(__file__).parent / "e2e-evidence.json"
    out.write_text(json.dumps(evidence, indent=2) + "\n")
    print(out)
    for c in cases:
        print(
            c["name"],
            c["exit_status_raw"],
            c["before_token_estimate"],
            "->",
            c["after_token_estimate"],
            "correct",
            c["correct"],
        )


if __name__ == "__main__":
    main()
