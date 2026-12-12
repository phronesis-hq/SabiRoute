"""SC-T4-02: ask/wake semantics — ask→answer round-trip between two stub seats.

Proof bar: a seat asks another a question and blocks/wakes on the answer.
The round-trip runs over the real FileTransport mailbox with the answer
delivered from a thread (a stub seat), proving ask_question wakes with
the matching answer joined by correlation id. Timeouts refuse
``ask_timeout`` and leave the question pending + reconcilable.
"""

from __future__ import annotations

import threading
from pathlib import Path

import pytest

from sabiroute.harness.messaging import (
    AskRefused,
    FileTransport,
    answer_question,
    ask_question,
    pending_questions,
    wake_on_answer,
)


def test_ask_answer_round_trip_between_stub_seats(tmp_path: Path) -> None:
    transport = FileTransport(tmp_path / "mail")
    asked: dict[str, str] = {}

    def stub_seat_b() -> None:
        # Seat B polls its inbox (bounded) until the question lands, then
        # answers it — a stub seat's read loop, not a sleep-and-hope.
        import time

        inbox_q = []
        deadline = time.monotonic() + 10.0
        while time.monotonic() < deadline and not inbox_q:
            inbox_q = [e for e in transport.inbox("seat-b")
                       if e.kind == "question"]
            if not inbox_q:
                time.sleep(0.02)
        assert inbox_q, "seat B never received the question"
        q = inbox_q[0]
        asked["correlation_id"] = q.correlation_id
        answer_question(
            transport, from_seat="seat-b", to_seat="seat-a",
            body=f"answer to: {q.body}",
            question_correlation=q.correlation_id,
        )

    thread = threading.Thread(target=stub_seat_b)
    thread.start()
    outcome = ask_question(
        transport, from_seat="seat-a", to_seat="seat-b",
        body="what is the deploy window?",
        timeout_s=10.0, poll_interval_s=0.02,
    )
    thread.join(timeout=10)
    assert outcome.timed_out is False
    assert outcome.answer is not None
    assert outcome.answer.body == "answer to: what is the deploy window?"
    assert outcome.answer.from_seat == "seat-b"
    assert outcome.correlation_id == asked["correlation_id"]
    # Answered questions leave the pending set.
    assert pending_questions(transport, asker="seat-a") == ()


def test_ask_timeout_refuses_and_stays_pending_then_wakes(tmp_path: Path) -> None:
    transport = FileTransport(tmp_path / "mail")
    with pytest.raises(AskRefused) as exc:
        ask_question(
            transport, from_seat="seat-a", to_seat="seat-b",
            body="anyone there?", timeout_s=0.2, poll_interval_s=0.02,
        )
    assert exc.value.code == "ask_timeout"
    assert "correlation_id=" in exc.value.message

    pending = pending_questions(transport, asker="seat-a")
    assert len(pending) == 1
    q = pending[0].question
    assert q.kind == "question" and q.body == "anyone there?"

    # The answer lands later; wake_on_answer reconciles it.
    answer_question(
        transport, from_seat="seat-b", to_seat="seat-a",
        body="yes, here", question_correlation=q.correlation_id,
    )
    answer = wake_on_answer(
        transport, asker="seat-a", correlation_id=q.correlation_id,
        from_seat="seat-b", timeout_s=2.0, poll_interval_s=0.02,
    )
    assert answer.body == "yes, here"
    assert pending_questions(transport, asker="seat-a") == ()


def test_wake_timeout_refuses(tmp_path: Path) -> None:
    transport = FileTransport(tmp_path / "mail")
    with pytest.raises(AskRefused) as exc:
        wake_on_answer(
            transport, asker="seat-a", correlation_id="corr-x",
            from_seat="seat-b", timeout_s=0.15, poll_interval_s=0.02,
        )
    assert exc.value.code == "ask_timeout"


def test_self_ask_and_empty_body_refuse_before_send(tmp_path: Path) -> None:
    transport = FileTransport(tmp_path / "mail")
    with pytest.raises(AskRefused) as exc:
        ask_question(transport, from_seat="seat-a", to_seat="seat-a",
                     body="hello?", timeout_s=1.0)
    assert exc.value.code == "ask_self"
    with pytest.raises(AskRefused) as exc2:
        ask_question(transport, from_seat="seat-a", to_seat="seat-b",
                     body="  ", timeout_s=1.0)
    assert exc2.value.code == "empty_body"
    # Nothing was delivered by either refusal.
    assert transport.inbox("seat-a") == []
    assert transport.inbox("seat-b") == []
