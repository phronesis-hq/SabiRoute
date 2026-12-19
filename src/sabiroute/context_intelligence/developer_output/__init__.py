"""SCIE-06 Developer Output Optimizer (phase 69, spec §6.3, §9 SCIE-06).

A local developer integration, not a gateway request-path transform: the
:func:`optimize_command_output` wrapper takes one command's captured output
plus its exit status and returns ``(exit_status, stdout, stderr,
transform_record)``. Exit status and stderr pass through verbatim and stay
distinguishable; stdout is compacted by the SCIE-04 deterministic compactors
(git / test-runner / build / package-manager adapters) or, for test output
only and only when opted in, summarised by the reversible-lossy
:class:`TestOutputSummarizer` through the SCIE-05 recovery store.
"""

from __future__ import annotations

from ..config import DeveloperOutputSettings
from .adapters import FAMILIES, Adapter, adapter_for, detect_family
from .benchmark import BenchmarkCase, load_cases, rtk_probe, run_benchmark, run_case
from .contract import CommandOutput, DeveloperOutputResult
from .fields import extract_fields
from .redaction import (
    REDACTED,
    redact_argument,
    redact_arguments,
    redact_command,
    redact_text,
)
from .service import (
    DeveloperOutputOptimizer,
    optimize_command_output,
    preview_command_output,
)
from .summarizer import TestOutputSummarizer, required_diagnostic_lines

__all__ = [
    "FAMILIES",
    "REDACTED",
    "Adapter",
    "BenchmarkCase",
    "CommandOutput",
    "DeveloperOutputOptimizer",
    "DeveloperOutputResult",
    "DeveloperOutputSettings",
    "TestOutputSummarizer",
    "adapter_for",
    "detect_family",
    "extract_fields",
    "load_cases",
    "optimize_command_output",
    "preview_command_output",
    "redact_argument",
    "redact_arguments",
    "redact_command",
    "redact_text",
    "required_diagnostic_lines",
    "rtk_probe",
    "run_benchmark",
    "run_case",
]
