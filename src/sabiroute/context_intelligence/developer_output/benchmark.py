"""RTK comparison benchmark on recorded scrubbed fixtures (phase 69, §6.3).

Token reduction alone is not a result. For each recorded command fixture the
benchmark reports:

* baseline token estimate (the uncompacted stdout, SCIE-04 conservative
  UTF-8 byte upper bound);
* optimized token estimate and tokens saved;
* wall-clock of the transform (median of ``repeats`` runs);
* correctness checks: exit status equal, stderr byte-equal, every failing
  test marker line still present, and — whenever the output was changed —
  a recovery reference for lossy output or a lossless hash of the result.

RTK is probed, never guessed: when an ``rtk`` binary is on PATH the report
records its path and version and marks the comparison ``adapter_not_reviewed``
(the RTK-compatible adapter ships only after a license/API review); when RTK
is absent the report records ``available: false`` and no RTK numbers.
"""

from __future__ import annotations

import json
import re
import shutil
import statistics
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..compression.base import token_estimate_text
from ..config import DeveloperOutputSettings
from ..recovery.store import RecoveryStore
from .contract import CommandOutput
from .redaction import redact_command
from .service import optimize_command_output

__all__ = [
    "BenchmarkCase",
    "failing_marker_lines",
    "load_cases",
    "rtk_probe",
    "run_benchmark",
    "run_case",
]

_FAILING_MARKER = re.compile(
    r"^(?:FAILED|ERROR|FAIL|XFAIL|XPASS)\b"
    r"|^\s*--- FAIL\b"
    r"|^\s+\S+_test\.go:\d+:"
    r"|^={3,}.*(?:FAILURES|ERRORS).*={3,}$"
    r"|^test\s+.*\.\.\.\s+FAILED"
    r"|^FAIL\s+\S+\s+[\d.]+s\b",
    re.M,
)

@dataclass(frozen=True)
class BenchmarkCase:
    """One recorded, scrubbed developer command and its captured output."""

    name: str
    command: str
    args: tuple[str, ...]
    exit_status: int
    stdout: str
    stderr: str = ""

def failing_marker_lines(stdout: str) -> list[str]:
    """Every failing-test / error marker line present in ``stdout``."""

    return [line for line in stdout.splitlines() if _FAILING_MARKER.match(line)]

def load_cases(path: str | Path) -> list[BenchmarkCase]:
    """Load the recorded fixture set (``{"cases": [...]}``)."""

    data = json.loads(Path(path).read_text(encoding="utf-8"))
    cases: list[BenchmarkCase] = []
    for entry in data["cases"]:
        cases.append(
            BenchmarkCase(
                name=str(entry["name"]),
                command=str(entry["command"]),
                args=tuple(str(a) for a in entry.get("args", [])),
                exit_status=int(entry["exit_status"]),
                stdout=str(entry["stdout"]),
                stderr=str(entry.get("stderr", "")),
            )
        )
    return cases

def rtk_probe(binary: str | None = None) -> dict[str, Any]:
    """Probe for a local ``rtk`` binary; never invents numbers."""

    path = binary or shutil.which("rtk")
    if not path:
        return {"available": False, "path": None, "version": None}
    try:
        completed = subprocess.run(
            [path, "--version"], capture_output=True, text=True, timeout=10
        )
    except Exception as exc:  # noqa: BLE001 - probe only
        return {
            "available": True,
            "path": path,
            "version": None,
            "probe_error": type(exc).__name__,
        }
    output = (completed.stdout or completed.stderr).strip()
    version = output.splitlines()[0] if output else None
    return {"available": True, "path": path, "version": version}

def run_case(
    case: BenchmarkCase,
    *,
    settings: DeveloperOutputSettings | None = None,
    store: RecoveryStore | None = None,
    tenant_id: str | None = None,
    repeats: int = 5,
) -> dict[str, Any]:
    """Run one fixture and return its measurements and correctness checks."""

    effective = settings or DeveloperOutputSettings(enabled=True)
    output = CommandOutput(
        command=case.command,
        args=case.args,
        exit_status=case.exit_status,
        stdout=case.stdout,
        stderr=case.stderr,
    )
    timings: list[float] = []
    result = optimize_command_output(
        output, settings=effective, store=store, tenant_id=tenant_id
    )
    for _ in range(max(1, repeats)):
        started = time.perf_counter()
        result = optimize_command_output(
            output, settings=effective, store=store, tenant_id=tenant_id
        )
        timings.append((time.perf_counter() - started) * 1000.0)
    baseline_tokens = token_estimate_text(case.stdout)
    optimized_tokens = token_estimate_text(result.stdout)
    record = result.transform_record
    markers = failing_marker_lines(case.stdout)
    changed = result.stdout != case.stdout
    if changed and record.get("applied") and record.get("recovery_ref") is not None:
        recoverable = True
    elif changed and record.get("applied") and record.get("recovery_ref") is None:
        recoverable = record.get("loss_class") == "lossless"
    else:
        recoverable = record.get("applied") is False and result.stdout == case.stdout
    checks = {
        "exit_status_preserved": result.exit_status == case.exit_status,
        "stderr_byte_equal": result.stderr == case.stderr,
        "failing_names_present": all(line in result.stdout for line in markers),
        "recoverable": bool(recoverable),
        "streams_not_merged": (case.stderr == "" or case.stderr not in result.stdout),
    }
    return {
        "name": case.name,
        "command": redact_command(case.command, case.args),
        "adapter": record.get("adapter"),
        "applied": bool(record.get("applied")),
        "loss_class": record.get("loss_class"),
        "baseline_tokens": baseline_tokens,
        "optimized_tokens": optimized_tokens,
        "tokens_saved": max(0, baseline_tokens - optimized_tokens),
        "savings_ratio": (
            round((baseline_tokens - optimized_tokens) / baseline_tokens, 4)
            if baseline_tokens
            else 0.0
        ),
        "wall_clock_ms_median": round(statistics.median(timings), 4),
        "wall_clock_ms_min": round(min(timings), 4),
        "repeats": len(timings),
        "correctness": checks,
        "correct": all(checks.values()),
    }

def run_benchmark(
    cases: list[BenchmarkCase] | tuple[BenchmarkCase, ...],
    *,
    settings: DeveloperOutputSettings | None = None,
    store: RecoveryStore | None = None,
    tenant_id: str | None = None,
    repeats: int = 5,
    rtk_binary: str | None = None,
) -> dict[str, Any]:
    """Run every fixture and return the JSON-serialisable report."""

    effective = settings or DeveloperOutputSettings(enabled=True)
    rows = [
        run_case(
            case,
            settings=effective,
            store=store,
            tenant_id=tenant_id,
            repeats=repeats,
        )
        for case in cases
    ]
    rtk = rtk_probe(rtk_binary)
    rtk["comparison"] = (
        "adapter_not_reviewed" if rtk["available"] else "rtk_not_available"
    )
    return {
        "benchmark": "scie-06-developer-output-rtk-comparison",
        "fixture_schema": 1,
        "token_estimator": "scie04_utf8_byte_upper_bound",
        "settings": effective.model_dump(mode="json"),
        "rtk": rtk,
        "cases": rows,
        "totals": {
            "cases": len(rows),
            "all_correct": all(row["correct"] for row in rows),
            "baseline_tokens": sum(row["baseline_tokens"] for row in rows),
            "optimized_tokens": sum(row["optimized_tokens"] for row in rows),
            "tokens_saved": sum(row["tokens_saved"] for row in rows),
        },
    }
