"""SC-T4-07: seat wait — bounded block on an earlier ask's answer.

Reuse is the point: wait delegates to T4-02's wake_on_answer verbatim,
so the timeout identity (ask_timeout) and the answer envelope shape
cannot drift from ask. Round-trip follows the T4-02 pattern: seat B
answers through answer_question (kind=answer, correlation set), and
wait reconciles the later ask.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path

import pytest
from fs008_support import make_harness, up_default

from sabiroute.config.models import SeatMessagingSettings
from sabiroute.harness.messaging import (
    AskRefused,
    FileTransport,
    answer_question,
    ask_question,
    wake_on_answer,
)
from sabiroute.harness.supervisor import SupervisorRefused
from sabiroute.seat_cli import SeatCliDependencies
from sabiroute.seat_supervisor_cli import SupervisorCliDependencies, _wait


def test_wait_returns_answer_when_it_lands(tmp_path: Path) -> None:
    transport = FileTransport(tmp_path / "mail")

    def stub_seat_b() -> None:
        deadline = time.monotonic() + 10.0
        question = None
        while time.monotonic() < deadline and question is None:
            for env in transport.inbox("seat-b"):
                if env.kind == "question":
                    question = env
                    break
            if question is None:
                time.sleep(0.02)
        assert question is not None
        answer_question(
            transport, from_seat="seat-b", to_seat="seat-a",
            body="here is the answer",
            question_correlation=question.correlation_id,
        )

    thread = threading.Thread(target=stub_seat_b)
    thread.start()
    outcome = ask_question(
        transport, from_seat="seat-a", to_seat="seat-b",
        body="wait test?", timeout_s=10.0, poll_interval_s=0.02,
    )
    thread.join(timeout=10)
    assert outcome.timed_out is False
    assert outcome.answer is not None and outcome.answer.body == "here is the answer"


def test_wait_timeout_identity_is_ask_timeout(tmp_path: Path) -> None:
    transport = FileTransport(tmp_path / "mail")
    with pytest.raises(AskRefused) as excinfo:
        wake_on_answer(
            transport, asker="seat-a", correlation_id="corr-1",
            from_seat="seat-b", timeout_s=0.15, poll_interval_s=0.02,
        )
    assert excinfo.value.code == "ask_timeout"


def _cli(h, stdout) -> SupervisorCliDependencies:
    opts = h.daemon.options
    deps = SeatCliDependencies(
        settings=h.service.settings,
        registry=None,  # type: ignore[arg-type]
        seat_service=h.service,
        telemetry_store=h.telemetry,
        state_dir=opts.state_dir,
        project_dir=opts.project_dir,
        gateway_url="http://127.0.0.1:8000",
        seat_messaging=SeatMessagingSettings(enabled=True, transport="file"),
    )
    return SupervisorCliDependencies(deps=deps, stdout=stdout)


def test_wait_cli_unknown_seat_refuses(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    up_default(h, "dev")
    with pytest.raises(SupervisorRefused) as excinfo:
        _wait(
            h.daemon,
            ["--from", "tools", "--correlation-id", "c1"],
            ["dev"],
            _cli(h, lambda s: None),
            as_json=False,
        )
    assert excinfo.value.code == "seat_not_found"


def test_wait_cli_timeout_raises_typed_refusal(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    up_default(h, "dev")
    up_default(h, "tools")
    with pytest.raises(SupervisorRefused) as excinfo:
        _wait(
            h.daemon,
            ["--from", "tools", "--correlation-id", "never", "--timeout-s", "0.15"],
            ["dev"],
            _cli(h, lambda s: None),
            as_json=False,
        )
    assert excinfo.value.code == "ask_timeout"


def test_wait_cli_usage_refuses_missing_flags(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    up_default(h, "dev")
    with pytest.raises(SupervisorRefused) as excinfo:
        _wait(h.daemon, [], ["dev"], _cli(h, lambda s: None), as_json=False)
    assert excinfo.value.code == "usage"
