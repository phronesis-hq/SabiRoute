"""FS-007 H0: the harness manifest plane.

A *harness manifest* is declarative YAML data that teaches SabiRoute how to
connect one coding harness to the gateway. This package holds the format-1
model, the validator, the registry loader and the JSON Schema export. The
normative specification is
``docs/planning/harness-plane/HARNESS_MANIFEST_SPEC_v1.md``.

H1 added the isolated home renderer and change journal; H2 adds the seat
service policy core (key bindings, virtual-model scoping, budgets, limits and
the capability gate). Nothing here executes a harness or touches the network:
the seat service holds protocols for the caller's store and key issuer, and
refuses to act at all while ``harness_plane.enabled`` is false. See
``docs/planning/reports/PHASE29-2026-12-05.md`` for the H0/H1 boundary.
"""

from __future__ import annotations

from .errors import HarnessManifestError, ManifestLoadError, ManifestValidationError
from .feedback import (
    FeedbackRefusal,
    FeedbackResult,
    feedback_from_receipt,
)
from .leases import Lease, LeaseStore
from .loader import ManifestRegistry, load_manifest, load_registry
from .missions import (
    MISSION_STATUSES,
    TASK_STATUSES,
    Mission,
    MissionRefused,
    MissionStore,
    Task,
)
from .model import (
    PROTOCOL_KINDS,
    PROTOCOLS,
    TEMPLATE_VARIABLES,
    HarnessManifest,
    parse_argv,
    template_variables,
)
from .plugin import (
    BUILTIN_PLUGIN,
    ENTRY_POINT_GROUP,
    PLUGIN_API_VERSION,
    HarnessPlugin,
    HarnessPluginError,
    discover_plugins,
    sabicrew_main,
    sabicrew_plugin,
)
from .progress import (
    derive_phase,
    progress_summary,
    seat_progress,
    work_slices,
)
from .project_isolation import (
    IsolationRefused,
    find_scoped,
    path_within,
    project_state_dir,
    require_path_within,
    require_same_project,
    resolve_scoped_recipients,
    rows_for_project,
    scoped_state_path,
    workspace_grants,
)
from .receipts import (
    ProofReceipt,
    VerificationResult,
    issue_receipt,
    verified_for_feedback,
    verify_receipt,
)
from .refocus import (
    RefocusRefused,
    RefocusResult,
    assert_fencing_current,
    build_handoff_body,
    fencing_generation,
    refocus_task,
)
from .render import (
    Journal,
    RenderRefused,
    RenderResult,
    SeatContext,
    atomic_write,
    render_manifest,
    render_text,
    resolve_target,
    seat_environment,
)
from .scenarios import (
    SCENARIOS,
    Scenario,
    ScenarioFailure,
    ScenarioResult,
    StepResult,
    get_scenario,
    run_all,
    run_scenario,
    scenario_ids,
)
from .schema import MANIFEST_SCHEMA, export_schema
from .seats import (
    CapabilityBlock,
    GateResult,
    KeyIssuer,
    SeatBudget,
    SeatEvent,
    SeatKeyBinding,
    SeatRecord,
    SeatRefused,
    SeatService,
    SeatStore,
)
from .telemetry import (
    InMemoryTelemetryStore,
    Reconciliation,
    SeatEventRecord,
    SeatLedgerEntry,
    SeatState,
    SeatTelemetry,
    StateInference,
    TelemetryDisabled,
    TelemetryStore,
    UsageSample,
    build_ledger,
    export_csv,
    infer_state,
    reconcile,
)
from .validator import EXTRA_RULES, validate_manifest
from .worktrees import (
    Runner,
    WorktreeRefused,
    branch_for,
    create_worktree,
    is_repo,
    merge_back,
    seat_worktree_path,
    teardown_worktree,
)

__all__ = [
    "Runner",
    "teardown_worktree",
    "seat_worktree_path",
    "merge_back",
    "is_repo",
    "create_worktree",
    "branch_for",
    "WorktreeRefused",
    "workspace_grants",
    "scoped_state_path",
    "rows_for_project",
    "resolve_scoped_recipients",
    "require_same_project",
    "require_path_within",
    "project_state_dir",
    "path_within",
    "find_scoped",
    "IsolationRefused",
    "refocus_task",
    "fencing_generation",
    "build_handoff_body",
    "assert_fencing_current",
    "RefocusResult",
    "RefocusRefused",
    "LeaseStore",
    "Lease",
    "Task",
    "MissionStore",
    "MissionRefused",
    "Mission",
    "TASK_STATUSES",
    "MISSION_STATUSES",
    "work_slices",
    "seat_progress",
    "progress_summary",
    "derive_phase",
    "scenario_ids",
    "run_scenario",
    "run_all",
    "get_scenario",
    "StepResult",
    "ScenarioResult",
    "ScenarioFailure",
    "Scenario",
    "SCENARIOS",
    "feedback_from_receipt",
    "FeedbackResult",
    "FeedbackRefusal",
    "verified_for_feedback",
    "verify_receipt",
    "issue_receipt",
    "VerificationResult",
    "ProofReceipt",
    "EXTRA_RULES",
    "MANIFEST_SCHEMA",
    "PROTOCOLS",
    "PROTOCOL_KINDS",
    "TEMPLATE_VARIABLES",
    "HarnessManifest",
    "HarnessManifestError",
    "ManifestLoadError",
    "ManifestRegistry",
    "Journal",
    "ManifestValidationError",
    "RenderRefused",
    "RenderResult",
    "CapabilityBlock",
    "GateResult",
    "KeyIssuer",
    "SeatBudget",
    "SeatContext",
    "SeatEvent",
    "SeatKeyBinding",
    "SeatRecord",
    "SeatRefused",
    "SeatService",
    "SeatStore",
    "InMemoryTelemetryStore",
    "Reconciliation",
    "SeatEventRecord",
    "SeatLedgerEntry",
    "SeatState",
    "SeatTelemetry",
    "StateInference",
    "TelemetryDisabled",
    "TelemetryStore",
    "UsageSample",
    "build_ledger",
    "export_csv",
    "infer_state",
    "reconcile",
    "atomic_write",
    "export_schema",
    "render_manifest",
    "render_text",
    "resolve_target",
    "seat_environment",
    "load_manifest",
    "load_registry",
    "parse_argv",
    "template_variables",
    "validate_manifest",
 "BUILTIN_PLUGIN",
 "ENTRY_POINT_GROUP",
 "PLUGIN_API_VERSION",
 "HarnessPlugin",
 "HarnessPluginError",
 "discover_plugins",
 "sabicrew_main",
 "sabicrew_plugin",
]
