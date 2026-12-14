"""PL3-T1-03: a recorded decision replays deterministically; monitor is portable."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from sabiroute.monitoring.decision_replay import (
    DECISION_REPLAY_VERSION,
    render_decision,
    replay_decision,
)

RECORD = {
    "request_id": "req-1",
    "protocol": "chat_completions",
    "requested_model": "primary",
    "deployment": "openai/gpt-4o-mini",
    "status": 200,
    "failure_category": None,
    "latency_ms": 12.5,
    "tokens": (7, 3, 10),
    "actual_cost_usd": 0.0042,
    "attempts": 1,
    "surface": "chat",
}


def test_replay_is_repeatable() -> None:
    assert render_decision(RECORD) == render_decision(RECORD)
    assert replay_decision(RECORD) == replay_decision(RECORD)


def test_key_order_cannot_change_the_output() -> None:
    shuffled = dict(reversed(list(RECORD.items())))
    assert render_decision(shuffled) == render_decision(RECORD)


def test_replay_carries_ids_counts_and_status() -> None:
    view = replay_decision(RECORD)
    assert view["replay_version"] == DECISION_REPLAY_VERSION
    assert view["request_id"] == "req-1"
    assert view["deployment"] == "openai/gpt-4o-mini"
    assert view["status"] == 200
    assert view["success"] is True
    assert (view["prompt_tokens"], view["completion_tokens"], view["total_tokens"]) == (7, 3, 10)
    assert view["actual_cost_usd"] == 0.0042
    assert view["cost_status"] == "measured"


def test_absent_cost_stays_absent() -> None:
    record = {k: v for k, v in RECORD.items() if k != "actual_cost_usd"}
    view = replay_decision(record)
    assert view["actual_cost_usd"] is None
    assert view["cost_status"] == "not_calculable"


def test_failed_decision_replays_success_false() -> None:
    record = dict(RECORD, status=503, failure_category="server")
    view = replay_decision(record)
    assert view["success"] is False
    assert view["failure_category"] == "server"


def test_replay_has_no_content_fields() -> None:
    record = dict(RECORD, prompt_text="secret", messages=[{"content": "secret"}])
    rendered = render_decision(record)
    assert "secret" not in rendered
    assert set(json.loads(rendered)) == set(replay_decision(RECORD))


def _load_monitor(monkeypatch: pytest.MonkeyPatch, **env: str):
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    path = Path(__file__).resolve().parents[1] / "tools" / "monitor" / "server.py"
    spec = importlib.util.spec_from_file_location("sabiroute_monitor_server", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_monitor_paths_are_derived_from_its_location(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SABIROUTE_REPO", raising=False)
    monkeypatch.delenv("SABIROUTE_MONITOR_LOG", raising=False)
    module = _load_monitor(monkeypatch)
    repo = Path(__file__).resolve().parents[1]
    assert Path(module.REPO) == repo
    assert Path(module.LOG) == repo / "tools" / "monitor" / "pr-replay.log"


def test_monitor_paths_honor_overrides(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    module = _load_monitor(
        monkeypatch,
        SABIROUTE_REPO=str(tmp_path),
        SABIROUTE_MONITOR_LOG=str(tmp_path / "replay.log"),
    )
    assert module.REPO == str(tmp_path)
    assert module.LOG == str(tmp_path / "replay.log")
