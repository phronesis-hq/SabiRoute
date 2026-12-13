"""PL13-T0-02/T0-03: conformance matrix completeness + engine/adapter boundary.

T0-02 proof gate: every required operation and error class is named, and
the names agree with the contracts that already exist (EngineClient
protocol, completions.py error categorization).

T0-03 proof gate: import and call boundaries hold — the manifest/conformance
modules import no adapter code, load nothing, and are not pulled into the
gateway composition; the only engine implementations in the tree remain
behind ``providers``.
"""

from __future__ import annotations

import ast
import inspect
from pathlib import Path

from sabiroute.providers import conformance
from sabiroute.providers.conformance import (
    BOUNDARY_FAILURE_CLASSES,
    FORBIDDEN_BEHAVIOURS,
    REQUIRED_ERROR_CLASSES,
    REQUIRED_OPERATIONS,
    EngineOperation,
    ErrorClass,
    conformance_gaps,
)
from sabiroute.providers.protocol import EngineClient

SRC = Path(__file__).resolve().parents[1] / "src" / "sabiroute"


def test_all_required_operations_named() -> None:
    names = {req.operation.value for req in REQUIRED_OPERATIONS}
    assert names == {
        "chat_completion",
        "start_chat_completion_stream",
        "stream.events",
        "stream.aclose",
    }
    for req in REQUIRED_OPERATIONS:
        assert req.requirement.strip(), f"{req.operation} has no requirement text"


def test_operations_match_engine_client_protocol() -> None:
    protocol_ops = {
        name
        for name, _ in inspect.getmembers(EngineClient, predicate=inspect.isfunction)
        if not name.startswith("_")
    }
    engine_ops = {
        op.value
        for op in EngineOperation
        if op in {EngineOperation.CHAT_COMPLETION, EngineOperation.START_CHAT_COMPLETION_STREAM}
    }
    assert engine_ops == protocol_ops


def test_all_required_error_classes_named() -> None:
    names = {req.error_class.value for req in REQUIRED_ERROR_CLASSES}
    assert names == {"timeout", "transport", "auth", "rate_limit", "server", "client"}


def test_retry_dispositions_match_gateway_policy() -> None:
    retryable = {req.error_class for req in REQUIRED_ERROR_CLASSES if req.retryable}
    # completions.py: retryable iff status absent, >=500, or in
    # RETRYABLE_STATUS_CODES = {401, 403, 429} (corrected in T2 against
    # live code; the T0 draft wrongly marked AUTH non-retryable).
    assert retryable == {
        ErrorClass.TIMEOUT,
        ErrorClass.TRANSPORT,
        ErrorClass.AUTH,
        ErrorClass.RATE_LIMIT,
        ErrorClass.SERVER,
    }
    assert ErrorClass.CLIENT not in retryable


def test_complete_record_has_no_gaps() -> None:
    gaps = conformance_gaps(
        operations=[op.value for op in EngineOperation],
        error_classes=[e.value for e in ErrorClass],
    )
    assert gaps == ()


def test_incomplete_record_names_each_gap() -> None:
    gaps = conformance_gaps(operations=["chat_completion"], error_classes=[])
    assert "missing operation: start_chat_completion_stream" in gaps
    assert "missing error class: auth" in gaps
    assert len(gaps) == len(REQUIRED_OPERATIONS) + len(REQUIRED_ERROR_CLASSES) - 1


def test_forbidden_behaviours_cover_the_spec_boundary() -> None:
    joined = " ".join(FORBIDDEN_BEHAVIOURS).lower()
    for needle in ("route", "score", "health", "budget", "directly", "implicitly", "credential"):
        assert needle in joined, needle
    assert {"configuration", "plugin", "sabiroute"} <= set(BOUNDARY_FAILURE_CLASSES)


def _imports_of(rel: str) -> set[str]:
    tree = ast.parse((SRC / rel).read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    return names


def test_t0_modules_import_no_loader_or_network() -> None:
    for rel in ("providers/adapter_manifest.py", "providers/conformance.py"):
        imports = _imports_of(rel)
        joined = " ".join(sorted(imports)).lower()
        forbidden_mods = (
            "importlib",
            "pkg_resources",
            "entry_points",
            "httpx",
            "requests",
            "socket",
        )
        for forbidden in forbidden_mods:
            assert forbidden not in joined, f"{rel} imports {forbidden}"


def test_gateway_does_not_depend_on_adapter_t0_modules() -> None:
    # T0 adds contracts only: nothing on the request path may import them yet.
    gateway_imports = _imports_of("gateway.py")
    assert not any("adapter_manifest" in m or "conformance" in m for m in gateway_imports)


def test_no_adapter_discovery_surface_exists_in_providers() -> None:
    # PL13-T1-01 supersedes the T0 absence assertion: loading now exists, but
    # only as one explicit, allowlist-gated function. Discovery/scanning and
    # entry-point enumeration remain forbidden surfaces.
    tree_names: set[str] = set()
    for path in (SRC / "providers").glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                tree_names.add(node.name.lower())
    for forbidden in ("discover", "entry_point", "scan"):
        assert not any(forbidden in name for name in tree_names), forbidden
    assert "load_adapter" in tree_names  # the single sanctioned loader (T1-01)


def test_conformance_module_exposes_the_frozen_matrix() -> None:
    assert conformance.REQUIRED_OPERATIONS is REQUIRED_OPERATIONS
    assert conformance.REQUIRED_ERROR_CLASSES is REQUIRED_ERROR_CLASSES
