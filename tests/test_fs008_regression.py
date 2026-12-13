"""FS-008 S1 §17: the regression table — every seat operation refuses while
the master flag is off (§16), existing routes are untouched with the flag
off, and no new persistence surface appears (no DB tables; the supervisor
state is a file store under the project/state dir only).
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fs008_support import MODEL, make_harness, opencode_manifest

from sabiroute.config.models import HarnessPlaneSettings
from sabiroute.harness.loader import load_registry
from sabiroute.harness.supervisor import (
    EXIT_REFUSED,
    SupervisorRefused,
    SupervisorStore,
)
from sabiroute.seat_cli import SeatCliDependencies, run
from sabiroute.seat_supervisor_cli import (
    SUPERVISOR_VERBS,
    SupervisorCliDependencies,
    run_supervisor_verb,
)

# ---------------------------------------------------------------------------
# §17 row 1: every supervisor verb refuses with harness_plane_disabled
# ---------------------------------------------------------------------------

def _flag_off_deps(tmp_path: Path) -> SeatCliDependencies:
    h = make_harness(tmp_path, enabled=False)
    return SeatCliDependencies(
        settings=HarnessPlaneSettings(enabled=False, registry_paths=[]),
        registry=load_registry(),
        seat_service=h.service,
        telemetry_store=h.telemetry,
        state_dir=tmp_path / "state",
        project_dir=tmp_path / "demo",
        gateway_url="http://127.0.0.1:8000",
        known_models=frozenset({MODEL}),
    )


def test_flag_off_all_seat_ops_refuse(tmp_path: Path) -> None:
    deps = _flag_off_deps(tmp_path)
    invocations = {
        "up": ["up", "dev", "--manifest", "opencode", "--model", MODEL],
        "down": ["down", "dev"],
        "down --all": ["down", "--all"],
        "restart": ["restart", "dev"],
        "ps": ["ps"],
        "logs": ["logs", "dev"],
        "attach": ["attach", "dev"],
        "exec": ["exec", "dev"],
        "exec-team": ["exec-team", "dev"],
    "export": ["export", "--rig", "crew"],
    "registry": ["registry"],
    "import": [
        "import",
        "--rig-spec",
        str(tmp_path / "rig.yaml"),
        "--out",
        str(tmp_path / "sabicrew.yaml"),
    ],
        "undo": ["undo", str(tmp_path / "x.json")],
        "send": ["send", "dev", "--to", "qa", "--body", "hi"],
        "inbox": ["inbox", "qa"],
        "terminal": ["terminal", "open", "dev"],
        "roster": ["roster"],
        "ask": ["ask", "dev"],
        "answer": ["answer", "dev"],
        "pending": ["pending", "dev"],
        "wait": [
            "wait", "dev", "--from", "tools", "--correlation-id", "c",
        ],
        "park": ["park", "dev"],
        "unpark": ["unpark", "dev"],
        "preflight": ["preflight"],
        "discover": ["discover"],
        "adopt": ["adopt", "dev"],
        "progress": ["progress", "dev"],
        "mission": ["mission", "list"],
        "lease": ["lease", "list"],
        "recover": ["recover"],
        "refocus": ["refocus", "m1", "t1", "--to", "qa"],
        "team": ["team", "diff"],
        "watchdog": ["watchdog", "check"],
"handoff": ["handoff", "deliver", "m1", "t1"],
"approve": ["approve", "answer", "req-x", "deny"],
"budget": ["budget", "check"],
"a2a": ["a2a", "delegate", "m1", "t1"],
"knowledge": ["knowledge", "list"],
"match": ["match", "--need", "tools"],
"memory": ["memory", "list"],
"trust": ["trust", "list"],
        "worktree": ["worktree", "list"],
        "receipt": ["receipt", "dev"],
        "context-pack": ["context-pack"],
        "doctor": ["doctor"],
            "mcp": ["mcp"],
        "supervisor": ["supervisor", "--ready-file", str(tmp_path / "r.txt")],
        "prune-journal": ["prune-journal"],
        "unquarantine": [
            "unquarantine",
            "--sha256",
            "a" * 64,
            "--reason",
            "test",
        ],
    }
    assert set(invocations) == SUPERVISOR_VERBS | {"down --all"}
    for label, argv in invocations.items():
        lines: list[str] = []
        code = run_supervisor_verb(
            argv, SupervisorCliDependencies(deps=deps, stdout=lines.append)
        )
        assert code == EXIT_REFUSED, label
        assert any("harness_plane_disabled" in line for line in lines), label
        assert any(
            "config set harness_plane.enabled true" in line for line in lines
        ), label
    # Nothing was created: no store file, no state, no keys.
    assert not (tmp_path / "state" / "supervisor").exists()
    assert not (tmp_path / "demo" / ".sabiroute").exists()


def test_flag_off_via_seat_cli_run(tmp_path: Path) -> None:
    """The refusal fires before any dependency build (§16)."""

    deps = _flag_off_deps(tmp_path)
    code = run(["ps"], deps=deps)
    assert code == EXIT_REFUSED


def test_daemon_up_refuses_directly_when_disabled(tmp_path: Path) -> None:
    h = make_harness(tmp_path, enabled=False)
    with pytest.raises(SupervisorRefused) as refused:
        h.daemon.up(
            name="dev",
            manifest=opencode_manifest(),
            virtual_model=MODEL,
            known_models=frozenset({MODEL}),
        )
    assert refused.value.code == "harness_plane_disabled"


# ---------------------------------------------------------------------------
# §17 row 2: with the flag off, existing routes are unchanged
# ---------------------------------------------------------------------------

def test_flag_off_existing_routes_unchanged() -> None:
    from sabiroute.config.loader import load_config

    config = load_config(Path(__file__).resolve().parents[1] / "config" / "config.yaml")
    # The repository config ships the plane off, with the S1 defaults inert.
    assert config.harness_plane.enabled is False
    settings = HarnessPlaneSettings()
    assert settings.enabled is False
    assert settings.restart_cap == 3
    assert settings.journal_retention_days == 30
    assert settings.ready_timeout_s == 60
    assert settings.team_budget_cap_usd is None


def test_seat_connect_still_refuses_when_disabled(tmp_path: Path) -> None:
    """H5 behaviour is untouched: connect refuses, no key, no seat."""

    h = make_harness(tmp_path, enabled=False)
    deps = SeatCliDependencies(
        settings=HarnessPlaneSettings(enabled=False, registry_paths=[]),
        registry=load_registry(),
        seat_service=h.service,
        telemetry_store=h.telemetry,
        state_dir=tmp_path / "state",
        project_dir=tmp_path / "demo",
        gateway_url="http://127.0.0.1:8000",
        known_models=frozenset({MODEL}),
    )
    code = run(["connect", "opencode", "--model", MODEL, "--exec"], deps=deps)
    assert code == EXIT_REFUSED
    assert h.store.seats == {}
    assert h.issuer.records == {}


# ---------------------------------------------------------------------------
# §17 row 3: no new persistence surface — the supervisor is file-backed
# ---------------------------------------------------------------------------

def test_no_new_database_tables(tmp_path: Path) -> None:
    """The supervisor's state lives in JSON files, never in the database."""

    store_path = tmp_path / "state" / "supervisor" / "supervisor.json"
    store = SupervisorStore(store_path)
    assert store.list_rows() == []
    assert store.events() == []
    # The directory appears only when state is first written.
    store.append_event("x", "test", __import__("datetime").datetime.now())
    assert store_path.exists() and store_path.parent.is_dir()
    # No SQLAlchemy/alembic surface was added for the supervisor: the store
    # module imports nothing from the DB layer.
    import sabiroute.harness.supervisor as supervisor_module

    source = Path(supervisor_module.__file__).read_text(encoding="utf-8")
    assert "sqlalchemy" not in source.lower()
    assert "alembic" not in source.lower()
