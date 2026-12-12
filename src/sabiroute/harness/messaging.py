"""ADR-004 (phase 45): seat messaging envelope over a pluggable transport.

SabiRoute keeps seat identity, budget attribution and journal linkage;
a transport moves the bytes. ``FileTransport`` is the reference durable
local mailbox (one JSON-lines append log per seat, durable-log).
``OpenRigTransport`` is fail-closed: when OpenRig is unavailable it refuses
with a stated reason instead of silently dropping the message.

Message bodies are data, never executed. ``from_seat`` is always set by
the caller from the authenticated/process identity; any ``from_seat`` in
the body is ignored.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

ENVELOPE_FORMAT = 1
KIND_MESSAGE = "message"
KIND_QUESTION = "question"
KIND_ANSWER = "answer"
# SC-T4-01 ask/wake kinds; empty kind reads as a plain message.
ASK_KINDS = frozenset({KIND_MESSAGE, KIND_QUESTION, KIND_ANSWER})
# SC-T4-02: blocking ask/wake refusal kinds.
ASK_TIMEOUT_KIND = "ask_timeout"
ASK_SELF_KIND = "ask_self"
DELIVERY_DURABLE_LOG = "durable-log"
#: Back-compat alias (deprecated name; value is the honest one).
DELIVERY_AT_MOST_ONCE = DELIVERY_DURABLE_LOG
DEFAULT_MAX_BODY_BYTES = 65536


class MessagingRefused(Exception):
    """A send was refused with a typed code."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message

    def as_dict(self) -> dict[str, str]:
        return {"code": self.code, "message": self.message}


@dataclass(frozen=True)
class MessageEnvelope:
    format: int
    from_seat: str
    to_seat: str
    team_id: str
    budget_attribution: str
    journal_ref: str | None
    correlation_id: str
    delivery: str
    body: str
    sent_at: str = ""
    kind: str = KIND_MESSAGE

    def as_dict(self) -> dict[str, Any]:
        return {
            "format": self.format,
            "from_seat": self.from_seat,
            "to_seat": self.to_seat,
            "team_id": self.team_id,
            "budget_attribution": self.budget_attribution,
            "journal_ref": self.journal_ref,
            "correlation_id": self.correlation_id,
            "delivery": self.delivery,
            "body": self.body,
            "sent_at": self.sent_at,
            "kind": self.kind,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> MessageEnvelope:
        return cls(
            format=int(raw.get("format", ENVELOPE_FORMAT)),
            from_seat=str(raw.get("from_seat", "")),
            to_seat=str(raw.get("to_seat", "")),
            team_id=str(raw.get("team_id", "")),
            budget_attribution=str(raw.get("budget_attribution", "")),
            journal_ref=raw.get("journal_ref"),
            correlation_id=str(raw.get("correlation_id", "")),
            delivery=str(raw.get("delivery", DELIVERY_DURABLE_LOG)),
            body=str(raw.get("body", "")),
            sent_at=str(raw.get("sent_at", "")),
            kind=str(raw.get("kind") or KIND_MESSAGE),
        )


@dataclass(frozen=True)
class MessageReceipt:
    correlation_id: str
    to_seat: str
    delivered: bool
    duplicate: bool = False
    charged_to: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "correlation_id": self.correlation_id,
            "to_seat": self.to_seat,
            "delivered": self.delivered,
            "duplicate": self.duplicate,
            "charged_to": self.charged_to,
            "delivery": DELIVERY_DURABLE_LOG,
        }


class Transport(Protocol):
    def send(self, envelope: MessageEnvelope) -> MessageReceipt: ...
    def inbox(
        self, seat_id: str, *, consume: bool = False, limit: int = 50
    ) -> list[MessageEnvelope]: ...
    def available(self) -> bool: ...


def _sent_path(root: Path, seat_id: str) -> Path:
    """SC-T4-01: sender-copy mailbox (``sent/<seat>.jsonl``)."""
    safe = "".join(c if c.isalnum() or c == "-" else f"%{ord(c):02X}" for c in seat_id)
    return root / "sent" / f"{safe}.jsonl"


def _inbox_path(root: Path, seat_id: str) -> Path:
    # Percent-encode every non-alphanumeric/``-`` char so distinct seat ids
    # never collide on one file (``a/b`` vs ``a_b``).
    safe = "".join(c if c.isalnum() or c == "-" else f"%{ord(c):02X}" for c in seat_id)
    return root / f"{safe}.jsonl"


class FileTransport:
    """Durable local mailbox: one append-only JSONL file per seat."""

    def __init__(self, root: Path, *, max_body_bytes: int = DEFAULT_MAX_BODY_BYTES) -> None:
        self.root = Path(root)
        self.max_body_bytes = max_body_bytes

    def available(self) -> bool:
        return True

    def _check_body(self, envelope: MessageEnvelope) -> None:
        size = len(envelope.body.encode("utf-8"))
        if size > self.max_body_bytes:
            raise MessagingRefused(
                "message_too_large",
                f"body is {size} bytes; cap is {self.max_body_bytes}",
            )

    def send(self, envelope: MessageEnvelope) -> MessageReceipt:
        self._check_body(envelope)
        existing = self._all(envelope.to_seat)
        if any(m.correlation_id == envelope.correlation_id for m in existing):
            return MessageReceipt(
                correlation_id=envelope.correlation_id,
                to_seat=envelope.to_seat,
                delivered=False,
                duplicate=True,
                charged_to=envelope.from_seat,
            )
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self._append(_inbox_path(self.root, envelope.to_seat), envelope)
        # SC-T4-01: keep a sender copy so the asker's pending scan can
        # join question->answer without touching the recipient mailbox.
        self._append(_sent_path(self.root, envelope.from_seat), envelope)
        return MessageReceipt(
            correlation_id=envelope.correlation_id,
            to_seat=envelope.to_seat,
            delivered=True,
            duplicate=False,
            charged_to=envelope.from_seat,
        )

    def _append(self, path: Path, envelope: MessageEnvelope) -> None:
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with open(path, "a", encoding="utf-8") as stream:
            stream.write(json.dumps(envelope.as_dict(), sort_keys=True) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass

    def _all(self, seat_id: str) -> list[MessageEnvelope]:
        path = _inbox_path(self.root, seat_id)
        if not path.exists():
            return []
        out: list[MessageEnvelope] = []
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            if not line.strip():
                continue
            try:
                out.append(MessageEnvelope.from_dict(json.loads(line)))
            except (ValueError, TypeError):
                continue
        return out

    def inbox(
        self, seat_id: str, *, consume: bool = False, limit: int = 50
    ) -> list[MessageEnvelope]:
        """Read this seat's durable log.

        Without ``consume`` this returns the newest ``limit`` messages and
        advances nothing (the log is re-readable). With ``consume=True`` it
        returns the oldest unread ``limit`` messages and advances the
        per-seat cursor past exactly those, under a file lock, so concurrent
        consumers never redeliver the same message and an unread remainder
        is never skipped.
        """
        if limit <= 0:
            return []
        if not consume:
            return self._all(seat_id)[-limit:]
        cursor_path = (
            self.root / ".cursors" / f"{_inbox_path(self.root, seat_id).stem}.offset"
        )
        cursor_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with open(cursor_path, "a+", encoding="utf-8") as stream:
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
            try:
                stream.seek(0)
                try:
                    cursor = int(stream.read().strip() or 0)
                except ValueError:
                    cursor = 0
                cursor = max(0, cursor)
                fresh = self._all(seat_id)[cursor:]
                out = fresh[:limit]
                stream.seek(0)
                stream.truncate()
                stream.write(str(cursor + len(out)))
                stream.flush()
                os.fsync(stream.fileno())
            finally:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
        try:
            os.chmod(cursor_path, 0o600)
        except OSError:
            pass
        return out

    def sent_inbox(
        self, seat_id: str, *, limit: int = 50
    ) -> list[MessageEnvelope]:
        """SC-T4-01: sender copies for ``seat_id`` (asker's questions)."""
        path = _sent_path(self.root, seat_id)
        if not path.exists():
            return []
        out: list[MessageEnvelope] = []
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            if not line.strip():
                continue
            try:
                out.append(MessageEnvelope.from_dict(json.loads(line)))
            except (ValueError, TypeError):
                continue
        return out[-limit:] if limit else out


class OpenRigTransport:
    """Fail-closed adapter: refuses with a stated reason when OpenRig is absent."""

    def __init__(
        self,
        root: Path,
        *,
        available_probe: Any = None,
        max_body_bytes: int = DEFAULT_MAX_BODY_BYTES,
    ) -> None:
        self.root = Path(root)
        self._probe = available_probe
        self.max_body_bytes = max_body_bytes

    def available(self) -> bool:
        if self._probe is not None:
            return bool(self._probe())
        return (self.root / ".openrig-ready").exists()

    def send(self, envelope: MessageEnvelope) -> MessageReceipt:
        if not self.available():
            raise MessagingRefused(
                "openrig_unavailable",
                "OpenRig transport is unavailable; message not delivered "
                "(fail-closed, no silent drop). Configure "
                "seat_messaging.transport: file to use the local mailbox.",
            )
        raise MessagingRefused(
            "openrig_unavailable",
            "OpenRig transport is not implemented in this build; message not "
            "delivered. Configure seat_messaging.transport: file.",
        )

    def inbox(
        self, seat_id: str, *, consume: bool = False, limit: int = 50
    ) -> list[MessageEnvelope]:
        if not self.available():
            raise MessagingRefused(
                "openrig_unavailable",
                "OpenRig transport is unavailable; inbox unreadable.",
            )
        raise MessagingRefused(
            "openrig_unavailable",
            "OpenRig transport is not implemented in this build; inbox unreadable.",
        )


def resolve_recipients(
    target: str,
    *,
    known_seats: dict[str, str],
    role_members: dict[str, list[str]] | None = None,
) -> list[str]:
    """Resolve a seat id or ``role:<name>`` broadcast at send time.

    ``known_seats`` maps seat name/id -> seat id. ``role_members`` maps a
    role name to the seat ids currently holding it.
    """

    if target.startswith("role:"):
        role = target[len("role:"):]
        members = (role_members or {}).get(role)
        if not members:
            raise MessagingRefused(
                "unknown_recipient",
                f"role {role!r} resolves to no current seats",
            )
        return list(members)
    if target not in known_seats:
        known = ", ".join(sorted(known_seats)) or "none"
        raise MessagingRefused(
            "unknown_recipient",
            f"seat {target!r} is unknown; known seats: {known}",
        )
    return [known_seats[target]]


def build_envelope(
    *,
    from_seat: str,
    to_seat: str,
    body: str,
    team_id: str = "",
    journal_ref: str | None = None,
    correlation_id: str | None = None,
    sent_at: datetime | None = None,
    kind: str = KIND_MESSAGE,
) -> MessageEnvelope:
    """Build an envelope; attribution is always the sender, never transferred."""

    now = sent_at or datetime.now(UTC)
    cid = correlation_id or hashlib.sha256(
        f"{from_seat}\0{to_seat}\0{now.isoformat()}\0{body}".encode()
    ).hexdigest()[:32]
    return MessageEnvelope(
        format=ENVELOPE_FORMAT,
        from_seat=from_seat,
        to_seat=to_seat,
        team_id=team_id,
        budget_attribution=from_seat,
        journal_ref=journal_ref,
        correlation_id=cid,
        delivery=DELIVERY_DURABLE_LOG,
        kind=kind,
        body=body,
        sent_at=now.isoformat(),
    )


@dataclass(frozen=True)
class AskRecord:
    """SC-T4-01: one pending question and its answer state."""

    question: MessageEnvelope
    answer: MessageEnvelope | None = None

    @property
    def answered(self) -> bool:
        return self.answer is not None

    def as_dict(self) -> dict[str, Any]:
        return {
            "question": self.question.as_dict(),
            "answer": self.answer.as_dict() if self.answer else None,
            "answered": self.answered,
        }


def answer_question(
    transport: Transport,
    *,
    from_seat: str,
    to_seat: str,
    question_correlation: str,
    body: str,
    team_id: str = "",
    sent_at: datetime | None = None,
) -> MessageReceipt:
    """SC-T4-01: answer a question over the transport.

    The answer envelope carries the question's correlation id, so the
    asker's pending scan joins question->answer by correlation.
    """
    return transport.send(
        build_envelope(
            from_seat=from_seat,
            to_seat=to_seat,
            body=body,
            team_id=team_id,
            correlation_id=question_correlation,
            sent_at=sent_at,
            kind=KIND_ANSWER,
        )
    )


# --- SC-T4-02: blocking ask with wake-on-answer ------------------------------
#
# T4-01 shipped the envelopes (question/answer kinds, correlation ids,
# sender-copy mailbox). T4-02 adds the conversational primitive: a seat
# asks another seat a question and blocks until the answer arrives —
# implemented as a bounded poll of the asker's own inbox joined on the
# question correlation id. There is no wake daemon and no busy infinity:
# ``ask_question`` polls at ``poll_interval_s`` up to ``timeout_s`` and
# refuses ``ask_timeout`` with the question's correlation id, so the
# caller can reconcile later via ``pending_questions``.

class AskRefused(MessagingRefused):
    """A refused ask/wake operation; kind names the refusal, never drops."""


@dataclass(frozen=True)
class AskOutcome:
    """Result of one blocking ask: the answer, or the timeout identity."""

    question: MessageEnvelope
    answer: MessageEnvelope | None

    @property
    def timed_out(self) -> bool:
        return self.answer is None

    @property
    def correlation_id(self) -> str:
        return self.question.correlation_id

    def as_dict(self) -> dict[str, Any]:
        return {
            "correlation_id": self.correlation_id,
            "question": self.question.as_dict(),
            "answer": self.answer.as_dict() if self.answer else None,
            "timed_out": self.timed_out,
        }

def _find_answer(
    envelopes: list[MessageEnvelope], *, correlation_id: str, from_seat: str
) -> MessageEnvelope | None:
    """First answer envelope for this correlation from the asked seat."""
    for env in envelopes:
        if (
            env.kind == KIND_ANSWER
            and env.correlation_id == correlation_id
            and env.from_seat == from_seat
        ):
            return env
    return None

def pending_questions(
    transport: Any, *, asker: str, limit: int = 500
) -> tuple[AskRecord, ...]:
    """Unanswered questions sent by ``asker`` (sent-inbox scan joined
    against the asker's inbox answers by correlation id)."""
    sent = transport.sent_inbox(asker, limit=limit)
    inbox = transport.inbox(asker, limit=limit)
    answered = {
        env.correlation_id
        for env in inbox
        if env.kind == KIND_ANSWER and env.correlation_id
    }
    return tuple(
        AskRecord(question=env, answer=None)
        for env in sent
        if env.kind == KIND_QUESTION and env.correlation_id not in answered
    )

def ask_question(
    transport: Any,
    *,
    from_seat: str,
    to_seat: str,
    body: str,
    team_id: str | None = None,
    timeout_s: float = 30.0,
    poll_interval_s: float = 0.05,
) -> AskOutcome:
    """Send a question and block (bounded poll) until its answer arrives.

    Refuses before sending when the seat asks itself or sends an empty
    body; refuses ``ask_timeout`` after ``timeout_s`` — the question
    stays durably in the target's inbox and remains reconcilable via
    :func:`pending_questions`. Bodies are data, never executed.
    """
    import time

    if from_seat == to_seat:
        raise AskRefused(ASK_SELF_KIND, "a seat cannot ask itself a question")
    if not body.strip():
        raise AskRefused("empty_body", "question body must not be empty")
    receipt_env = build_envelope(
        from_seat=from_seat, to_seat=to_seat, body=body,
        team_id=team_id or "", kind=KIND_QUESTION,
    )
    transport.send(receipt_env)
    deadline = time.monotonic() + max(0.0, timeout_s)
    while True:
        inbox = transport.inbox(from_seat, limit=500)
        answer = _find_answer(
            inbox, correlation_id=receipt_env.correlation_id, from_seat=to_seat
        )
        if answer is not None:
            return AskOutcome(question=receipt_env, answer=answer)
        if time.monotonic() >= deadline:
            raise AskRefused(
                ASK_TIMEOUT_KIND,
                f"no answer from {to_seat!r} within {timeout_s}s; "
                f"correlation_id={receipt_env.correlation_id} "
                "(question durable in target inbox; see pending_questions)",
            )
        time.sleep(min(poll_interval_s, max(0.0, deadline - time.monotonic())))

def wake_on_answer(
    transport: Any,
    *,
    asker: str,
    correlation_id: str,
    from_seat: str,
    timeout_s: float = 30.0,
    poll_interval_s: float = 0.05,
) -> MessageEnvelope:
    """Block for an answer to a previously sent question (the wake side).

    Use after ``ask_question`` timed out and the caller reconciled later:
    polls the asker's inbox until the matching answer lands, or refuses
    ``ask_timeout`` with the correlation id.
    """
    import time

    deadline = time.monotonic() + max(0.0, timeout_s)
    while True:
        answer = _find_answer(
            transport.inbox(asker, limit=500),
            correlation_id=correlation_id,
            from_seat=from_seat,
        )
        if answer is not None:
            return answer
        if time.monotonic() >= deadline:
            raise AskRefused(
                ASK_TIMEOUT_KIND,
                f"no answer from {from_seat!r} for correlation_id={correlation_id} "
                f"within {timeout_s}s",
            )
        time.sleep(min(poll_interval_s, max(0.0, deadline - time.monotonic())))
