"""FS-007 H4: conformance of a real harness binary against a stub upstream.

The runner has one job: prove that a pinned harness can complete a prompt
through a SabiRoute-shaped gateway *without* touching a real provider. It does
that with three deliberately narrow pieces:

- an in-process HTTP server bound to loopback that records every request and
  answers with one fixed OpenAI-compatible streaming chat completion;
- the ordinary H1 renderer and H2 seat service, so the config and ephemeral
  key follow exactly the same code path a seat would use;
- the real harness binary, launched non-interactively in an isolated seat home
  with a hard timeout.

Evidence is redacted before it leaves this module. The seat key is written
only into the child process environment, never into argv, a rendered file, an
evidence record or an exception message. A mismatch of any assertion fails
closed by raising :class:`ConformanceFailure`; the manifest's verified_against
is the caller's responsibility and must stay ``untested`` on failure.

No provider key is read, required or propagated. There is no code path here
that can reach a network address other than the loopback stub.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any, Protocol
from uuid import uuid4

from .host import (
    CapabilityChecker,
    CapabilityResolution,
    HarnessPlaneView,
    SeatKeyBudget,
    SeatKeyRateLimit,
    SeatKeyRecord,
)
from .model import HarnessManifest
from .render import Journal, SeatContext, render_manifest, seat_environment
from .seats import (
    SeatBudget,
    SeatKeyBinding,
    SeatRecord,
    SeatService,
)

#: The only upstream address the runner will bind or let the harness reach.
LOOPBACK_HOST = "127.0.0.1"
DEFAULT_TIMEOUT_SECONDS = 45
DEFAULT_PROMPT = "ping"
STUB_REPLY = "pong"

#: R-2b: the gateway path each harness protocol speaks.
PROTOCOL_PATHS: dict[str, str] = {
    "openai_chat": "/v1/chat/completions",
    "anthropic_messages": "/v1/messages",
    "openai_responses": "/v1/responses",
}


#: R-2b: the last SSE event each protocol emits before the stream closes.
TERMINAL_EVENTS: dict[str, str] = {
    "openai_chat": "[DONE]",
    "anthropic_messages": "message_stop",
    "openai_responses": "response.completed",
}


def _terminal_event(protocol: str) -> str:
    return TERMINAL_EVENTS.get(protocol, "[DONE]")


def _expand_seat_home(value: str, home: Path) -> str:
    """Expand the one template variable a conformance env value may carry."""

    return value.replace("{{seat.home}}", str(home))


# ---------------------------------------------------------------------------
# R-2b: the stub answers in the wire format the harness actually speaks
# ---------------------------------------------------------------------------
#
# The stub stands in for a real provider, so it must emit what a real provider
# emits -- not what SabiRoute's own translators emit. These frames are written
# by hand for that reason: reusing the gateway's emitters would let a drift in
# either side pass unnoticed.


def _sse(name: str, payload: Mapping[str, Any]) -> bytes:
    return f"event: {name}\ndata: {json.dumps(payload)}\n\n".encode()


def _chat_completion_frames(
    model: str,
) -> tuple[bytes, tuple[str, ...]]:
    """OpenAI chat-completions SSE: two chunks, then ``[DONE]``."""
    events = [
        {
            "id": "conformance-1",
            "object": "chat.completion.chunk",
            "created": 1,
            "model": model,
            "choices": [
                {
                    "index": 0,
                    "delta": {"role": "assistant", "content": STUB_REPLY},
                    "finish_reason": None,
                }
            ],
        },
        {
            "id": "conformance-1",
            "object": "chat.completion.chunk",
            "created": 1,
            "model": model,
            "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
        },
    ]
    chunks = [f"data: {json.dumps(event)}\n\n".encode() for event in events]
    chunks.append(b"data: [DONE]\n\n")
    return (
        b"".join(chunks),
        tuple(json.dumps(event, sort_keys=True) for event in events) + ("[DONE]",),
    )


def _messages_frames(model: str) -> tuple[bytes, tuple[str, ...]]:
    """Anthropic Messages SSE: the six-event text-only shape."""
    message_id = f"msg_{uuid4().hex}"
    frames = [
        _sse(
            "message_start",
            {
                "type": "message_start",
                "message": {
                    "id": message_id,
                    "type": "message",
                    "role": "assistant",
                    "model": model,
                    "content": [],
                    "stop_reason": None,
                    "stop_sequence": None,
                    "usage": {"input_tokens": 1, "output_tokens": 0},
                },
            },
        ),
        _sse(
            "content_block_start",
            {
                "type": "content_block_start",
                "index": 0,
                "content_block": {"type": "text", "text": ""},
            },
        ),
        _sse(
            "content_block_delta",
            {
                "type": "content_block_delta",
                "index": 0,
                "delta": {"type": "text_delta", "text": STUB_REPLY},
            },
        ),
        _sse(
            "content_block_stop",
            {"type": "content_block_stop", "index": 0},
        ),
        _sse(
            "message_delta",
            {
                "type": "message_delta",
                "delta": {"stop_reason": "end_turn", "stop_sequence": None},
                "usage": {"output_tokens": 1},
            },
        ),
        _sse("message_stop", {"type": "message_stop"}),
    ]
    names = (
        "message_start",
        "content_block_start",
        "content_block_delta",
        "content_block_stop",
        "message_delta",
        "message_stop",
    )
    return b"".join(frames), names


def _responses_frames(model: str) -> tuple[bytes, tuple[str, ...]]:
    """OpenAI Responses SSE: created -> text delta -> completed."""
    response_id = f"resp_{uuid4().hex}"
    item_id = f"msg_{uuid4().hex}"
    sequence = 0

    def event(name: str, payload: Mapping[str, Any]) -> bytes:
        nonlocal sequence
        sequence += 1
        return _sse(name, {"type": name, "sequence_number": sequence, **payload})

    def response_object(status: str, *, text: str = "") -> dict[str, Any]:
        return {
            "id": response_id,
            "object": "response",
            "created_at": 1,
            "status": status,
            "error": None,
            "incomplete_details": None,
            "instructions": None,
            "model": model,
            "output": [],
            "output_text": text,
            "parallel_tool_calls": True,
            "tool_choice": "auto",
            "tools": [],
            "usage": (
                {"input_tokens": 1, "output_tokens": 1, "total_tokens": 2}
                if status == "completed"
                else None
            ),
        }

    item = {
        "type": "message",
        "id": item_id,
        "status": "in_progress",
        "role": "assistant",
        "content": [],
    }
    done_item = {
        **item,
        "status": "completed",
        "content": [
            {"type": "output_text", "text": STUB_REPLY, "annotations": []}
        ],
    }
    frames = [
        event("response.created", {"response": response_object("in_progress")}),
        event("response.in_progress", {"response": response_object("in_progress")}),
        event("response.output_item.added", {"output_index": 0, "item": item}),
        event(
            "response.content_part.added",
            {
                "item_id": item_id,
                "output_index": 0,
                "content_index": 0,
                "part": {"type": "output_text", "text": "", "annotations": []},
            },
        ),
        event(
            "response.output_text.delta",
            {
                "item_id": item_id,
                "output_index": 0,
                "content_index": 0,
                "delta": STUB_REPLY,
            },
        ),
        event(
            "response.output_text.done",
            {
                "item_id": item_id,
                "output_index": 0,
                "content_index": 0,
                "text": STUB_REPLY,
            },
        ),
        event(
            "response.content_part.done",
            {
                "item_id": item_id,
                "output_index": 0,
                "content_index": 0,
                "part": {
                    "type": "output_text",
                    "text": STUB_REPLY,
                    "annotations": [],
                },
            },
        ),
        event("response.output_item.done", {"output_index": 0, "item": done_item}),
        event(
            "response.completed",
            {"response": response_object("completed", text=STUB_REPLY)},
        ),
    ]
    names = (
        "response.created",
        "response.in_progress",
        "response.output_item.added",
        "response.content_part.added",
        "response.output_text.delta",
        "response.output_text.done",
        "response.content_part.done",
        "response.output_item.done",
        "response.completed",
    )
    return b"".join(frames), names


def _messages_body(model: str) -> bytes:
    """Anthropic Messages, non-streaming: one complete text message."""
    return json.dumps(
        {
            "id": f"msg_{uuid4().hex}",
            "type": "message",
            "role": "assistant",
            "model": model,
            "content": [{"type": "text", "text": STUB_REPLY}],
            "stop_reason": "end_turn",
            "stop_sequence": None,
            "usage": {"input_tokens": 1, "output_tokens": 1},
        }
    ).encode()


def _responses_body(model: str) -> bytes:
    """OpenAI Responses, non-streaming: one complete text message."""
    return json.dumps(
        {
            "id": f"resp_{uuid4().hex}",
            "object": "response",
            "created_at": 1,
            "status": "completed",
            "error": None,
            "incomplete_details": None,
            "instructions": None,
            "model": model,
            "output": [
                {
                    "type": "message",
                    "id": f"msg_{uuid4().hex}",
                    "status": "completed",
                    "role": "assistant",
                    "content": [
                        {
                            "type": "output_text",
                            "text": STUB_REPLY,
                            "annotations": [],
                        }
                    ],
                }
            ],
            "output_text": STUB_REPLY,
            "parallel_tool_calls": True,
            "tool_choice": "auto",
            "tools": [],
            "usage": {"input_tokens": 1, "output_tokens": 1, "total_tokens": 2},
        }
    ).encode()


def _chat_body(model: str) -> bytes:
    """OpenAI chat completions, non-streaming: one complete text message."""
    return json.dumps(
        {
            "id": "conformance-1",
            "object": "chat.completion",
            "created": 1,
            "model": model,
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": STUB_REPLY},
                    "finish_reason": "stop",
                }
            ],
            "usage": {
                "prompt_tokens": 1,
                "completion_tokens": 1,
                "total_tokens": 2,
            },
        }
    ).encode()


def _stub_frames(
    path: str, body: bytes
) -> tuple[str, bytes, tuple[str, ...]]:
    """Answer in the wire format the request asked for, as a provider would.

    A harness may probe with a non-streaming request first (Claude Code does),
    so the ``stream`` flag in the body decides between SSE and one JSON body.
    """
    try:
        parsed = json.loads(body) if body else {}
    except json.JSONDecodeError:
        parsed = {}
    if not isinstance(parsed, dict):
        parsed = {}
    model = parsed.get("model")
    model = model if isinstance(model, str) and model else "conformance-model"
    streaming = parsed.get("stream") is True
    route = path.split("?", 1)[0]

    if route.endswith("/messages"):
        if not streaming:
            return "application/json", _messages_body(model), ()
        payload, events = _messages_frames(model)
        return "text/event-stream", payload, events
    if route.endswith("/responses"):
        if not streaming:
            return "application/json", _responses_body(model), ()
        payload, events = _responses_frames(model)
        return "text/event-stream", payload, events
    if not streaming:
        return "application/json", _chat_body(model), ()
    payload, events = _chat_completion_frames(model)
    return "text/event-stream", payload, events

# Any of these in an environment value means the seat could spend real money
# or impersonate a real operator account. Their *names* are safe to report;
# their values never are.
PROVIDER_KEY_NAMES: frozenset[str] = frozenset(
    {
        "ANTHROPIC_API_KEY",
        "API_KEY",
        "AWS_ACCESS_KEY_ID",
        "AWS_SECRET_ACCESS_KEY",
        "AZURE_OPENAI_API_KEY",
        "GOOGLE_API_KEY",
        "OPENAI_API_KEY",
        "OPENROUTER_API_KEY",
        "SABIROUTE_API_KEY",
    }
)

_REDACT = re.compile(
    r"(?i)\b(authorization|api[-_]?key|token|secret|password)"
    r"(\s*[:=]\s*)(?:bearer\s+)?[A-Za-z0-9._~+/-]+"
)


class ConformanceFailure(RuntimeError):
    """A conformance assertion failed. Never carries secret material."""

    def __init__(self, code: str, detail: str) -> None:
        self.code = code
        super().__init__(f"{code}: {detail}")


@dataclass(frozen=True, slots=True)
class StubRequest:
    """One redacted view of a request the harness sent to the stub."""

    path: str
    headers: Mapping[str, str]
    body: bytes
    stream_events: tuple[str, ...] = ()

    def header(self, name: str) -> str | None:
        """Case-insensitive header lookup: harnesses differ on casing."""
        wanted = name.lower()
        for key, value in self.headers.items():
            if key.lower() == wanted:
                return value
        return None

    def body_json(self) -> dict[str, Any]:
        parsed = json.loads(self.body)
        if not isinstance(parsed, dict):
            raise ConformanceFailure("bad-request", "request body is not an object")
        return parsed

    def redacted(self, *, seat_key: str | None = None) -> dict[str, Any]:
        """Evidence-safe projection. Authorization values are never included."""
        body = self.body_json()
        scheme = _scheme(self.header("authorization"))
        if seat_key is not None:
            authorization = self.header("authorization")
            scheme = "present-and-matched" if authorization == f"Bearer {seat_key}" else (
                "present-unmatched" if authorization else "absent"
            )
        return {
            "path": self.path,
            "header_names": sorted(self.headers),
            "authorization_scheme": scheme,
            "body_fields": sorted(body),
            "model": body.get("model"),
            "stream": body.get("stream"),
            "stream_events": [
                redact(event) for event in self.stream_events
            ],
            "body_sha256": hashlib.sha256(self.body).hexdigest(),
        }


def _scheme(value: str | None) -> str | None:
    if not value:
        return None
    return value.split(" ", 1)[0] if " " in value else "<present>"


def redact(text: str) -> str:
    """Remove credential-looking values from text before it becomes evidence."""
    return _REDACT.sub(lambda match: f"{match.group(1)}{match.group(2)}[redacted]", text)


# ---------------------------------------------------------------------------
# Loopback stub upstream
# ---------------------------------------------------------------------------


class _StubHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_POST(self) -> None:  # noqa: N802 - http.server API
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length)
        content_type, payload, stream_events = _stub_frames(self.path, body)
        self.server.record(  # type: ignore[attr-defined]
            StubRequest(
                path=self.path,
                headers=dict(self.headers),
                body=body,
                stream_events=stream_events,
            )
        )
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)
        self.wfile.flush()

    def log_message(self, format: str, *args: object) -> None:
        # Never write a request line or header to stderr: it would leak the
        # seat key into logs, which the runner promises not to do.
        return


class _RecordingServer(HTTPServer):
    def __init__(self, address: tuple[str, int]) -> None:
        super().__init__(address, _StubHandler)
        self.requests: list[StubRequest] = []
        self._lock = threading.Lock()

    def record(self, request: StubRequest) -> None:
        with self._lock:
            self.requests.append(request)


class LoopbackStub:
    """Context manager for the in-process upstream. Binds to loopback only."""

    def __init__(self) -> None:
        self._server: _RecordingServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def base_url(self) -> str:
        if self._server is None:
            raise ConformanceFailure("stub-not-started", "stub has no bound port")
        host, port = self._server.server_address[:2]
        if isinstance(host, bytes):
            host = host.decode("ascii")
        return f"http://{host}:{port}"

    @property
    def openai_base_url(self) -> str:
        return f"{self.base_url}/v1"

    @property
    def requests(self) -> tuple[StubRequest, ...]:
        if self._server is None:
            return ()
        return tuple(self._server.requests)

    def __enter__(self) -> LoopbackStub:
        self._server = _RecordingServer((LOOPBACK_HOST, 0))
        self._thread = threading.Thread(
            target=self._server.serve_forever,
            name="sabiroute-conformance-stub",
            daemon=True,
        )
        self._thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
        if self._thread is not None:
            self._thread.join(timeout=5)
        self._server = None
        self._thread = None


# ---------------------------------------------------------------------------
# In-memory seat doubles (no database, no real key service)
# ---------------------------------------------------------------------------


class _MemorySeatStore:
    def __init__(self) -> None:
        self.seats: dict[str, SeatRecord] = {}
        self.bindings: dict[str, SeatKeyBinding] = {}
        self.events: list[Any] = []

    def create_seat(self, seat: SeatRecord) -> None:
        self.seats[seat.id] = seat

    def get_seat(self, seat_id: str) -> SeatRecord | None:
        return self.seats.get(seat_id)

    def list_seats(self, project_id: str) -> list[SeatRecord]:
        return [s for s in self.seats.values() if s.project_id == project_id]

    def save_seat(self, seat: SeatRecord) -> None:
        self.seats[seat.id] = seat

    def bind_key(self, binding: SeatKeyBinding) -> None:
        self.bindings[binding.key_id] = binding

    def get_key_binding(self, key_id: str) -> SeatKeyBinding | None:
        return self.bindings.get(key_id)

    def append_event(self, event: Any) -> None:
        self.events.append(event)


@dataclass(frozen=True, slots=True)
class _IssuedKey:
    key_id: str
    key_hash: str
    project_id: str
    name: str
    created_at: datetime
    allowed_models: tuple[str, ...]
    metadata: dict[str, str]


class _MemoryKeyIssuer:
    """Fake issuer. Only the caller receives plaintext; nothing stores it."""

    def __init__(self) -> None:
        self.records: dict[str, _IssuedKey] = {}
        self.budgets: dict[str, SeatKeyBudget] = {}
        self.limits: dict[str, SeatKeyRateLimit] = {}
        self.revoked: list[tuple[str, datetime]] = []

    def issue_seat_key(
        self,
        *,
        project_id: str,
        name: str,
        allowed_models: tuple[str, ...],
        metadata: dict[str, str],
        now: datetime,
    ) -> tuple[SeatKeyRecord, str]:
        key_id = f"conformance-{uuid4().hex}"
        record = SeatKeyRecord(
            key_id=key_id,
            key_hash="sha256:synthetic-conformance",
            project_id=project_id,
            name=name,
            created_at=now,
            allowed_models=allowed_models,
            metadata=dict(metadata),
        )
        self.records[key_id] = _IssuedKey(
            key_id=key_id,
            key_hash=record.key_hash,
            project_id=project_id,
            name=name,
            created_at=now,
            allowed_models=allowed_models,
            metadata=dict(metadata),
        )
        return record, f"sr_live_{key_id}_synthetic"

    def set_budget(self, key_id: str, budget: SeatKeyBudget) -> bool:
        self.budgets[key_id] = budget
        return True

    def set_rate_limit(self, key_id: str, limit: SeatKeyRateLimit) -> bool:
        self.limits[key_id] = limit
        return True

    def revoke(self, key_id: str, at: datetime) -> bool:
        self.revoked.append((key_id, at))
        return True


# ---------------------------------------------------------------------------
# Evidence and result
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ConformanceEvidence:
    """Redacted, shareable record of one run. No key or provider secret."""

    harness: str
    harness_version: str
    manifest_id: str
    manifest_sha256: str | None
    protocol: str
    virtual_model: str
    completed: bool
    requests: tuple[dict[str, Any], ...] = ()
    harness_output_events: tuple[str, ...] = ()
    stderr_redacted: str = ""
    global_config_hashes: Mapping[str, str] = field(default_factory=dict)
    seat_key_in_argv: bool = False
    seat_key_in_file: bool = False
    provider_key_in_seat_env: tuple[str, ...] = ()
    seat_home: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "harness": self.harness,
            "harness_version": self.harness_version,
            "manifest_id": self.manifest_id,
            "manifest_sha256": self.manifest_sha256,
            "protocol": self.protocol,
            "virtual_model": self.virtual_model,
            "completed": self.completed,
            "requests": list(self.requests),
            "harness_output_events": list(self.harness_output_events),
            "stderr_redacted": self.stderr_redacted,
            "global_config_hashes": dict(self.global_config_hashes),
            "seat_key_in_argv": self.seat_key_in_argv,
            "seat_key_in_file": self.seat_key_in_file,
            "provider_key_in_seat_env": list(self.provider_key_in_seat_env),
            "seat_home": self.seat_home,
        }


class HarnessRunner(Protocol):
    """Minimal launch surface; production callers pass :class:`OpenCodeRunner`."""

    @property
    def name(self) -> str: ...

    @property
    def version(self) -> str: ...

    def binary(self) -> str: ...

    def argv(
        self, *, model: str, prompt: str, config_path: Path, cwd: Path
    ) -> tuple[str, ...]: ...


class OpenCodeRunner:
    """The real pinned binary, launched with no interactive session."""

    def __init__(self, binary: str | None = None) -> None:
        # CI provisions the same pinned build elsewhere and points
        # SABIROUTE_PINNED_OPENCODE at it; the Homebrew path is only the
        # developer-machine default.
        self._binary = binary or os.environ.get(
            "SABIROUTE_PINNED_OPENCODE", "/opt/homebrew/bin/opencode"
        )

    @property
    def name(self) -> str:
        return "opencode"

    @property
    def version(self) -> str:
        probe = subprocess.run(
            [self._binary, "--version"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        match = re.search(r"(\d+\.\d+\.\d+)", probe.stdout)
        if match is None:
            raise ConformanceFailure(
                "version-unknown", "could not read the pinned harness version"
            )
        return match.group(1)

    def binary(self) -> str:
        return self._binary

    def argv(
        self, *, model: str, prompt: str, config_path: Path, cwd: Path
    ) -> tuple[str, ...]:
        # The config is passed only via OPENCODE_CONFIG in the environment;
        # no key, config path or prompt-derived secret appears here.
        return (
            self._binary,
            "run",
            "--standalone",
            "--auto",
            "--format",
            "json",
            "--model",
            model,
            prompt,
        )


class ClaudeCodeRunner:
    """R-2b: Claude Code in non-interactive print mode.

    The model and gateway arrive through ``ANTHROPIC_*`` environment
    variables, so the argv carries only the prompt and the output format.
    """

    def __init__(self, binary: str = "claude") -> None:
        self._binary = binary

    @property
    def name(self) -> str:
        return "claude-code"

    @property
    def version(self) -> str:
        probe = subprocess.run(
            [self._binary, "--version"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        match = re.search(r"(\d+\.\d+\.\d+)", probe.stdout)
        if match is None:
            raise ConformanceFailure(
                "version-unknown", "could not read the pinned harness version"
            )
        return match.group(1)

    def binary(self) -> str:
        return self._binary

    def argv(
        self, *, model: str, prompt: str, config_path: Path, cwd: Path
    ) -> tuple[str, ...]:
        # The model and key travel in the environment; argv carries no secret.
        return (self._binary, "-p", prompt, "--output-format", "json")


class CodexRunner:
    """R-2b: Codex CLI in non-interactive exec mode.

    The provider block lives in ``$CODEX_HOME/config.toml``; the argv carries
    only the prompt and the JSON event stream flag.
    """

    def __init__(self, binary: str = "codex") -> None:
        self._binary = binary

    @property
    def name(self) -> str:
        return "codex"

    @property
    def version(self) -> str:
        probe = subprocess.run(
            [self._binary, "--version"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        match = re.search(r"(\d+\.\d+\.\d+)", probe.stdout)
        if match is None:
            raise ConformanceFailure(
                "version-unknown", "could not read the pinned harness version"
            )
        return match.group(1)

    def binary(self) -> str:
        return self._binary

    def argv(
        self, *, model: str, prompt: str, config_path: Path, cwd: Path
    ) -> tuple[str, ...]:
        # The provider block and key travel in CODEX_HOME and the environment.
        return (
            self._binary,
            "exec",
            "--json",
            "--skip-git-repo-check",
            prompt,
        )


#: R-2b: the runner for each builtin manifest id.
RUNNERS: dict[str, type] = {
    "opencode": OpenCodeRunner,
    "claude-code": ClaudeCodeRunner,
    "codex": CodexRunner,
}


def runner_for(manifest_id: str) -> Any:
    """Return the conformance runner for a builtin manifest id."""

    factory = RUNNERS.get(manifest_id)
    if factory is None:
        raise ConformanceFailure(
            "runner-unknown", f"no conformance runner for manifest {manifest_id!r}"
        )
    return factory()


def _global_config_hashes(paths: Sequence[Path]) -> dict[str, str]:
    """sha256 of each caller-nominated global config, or a present/absent tag."""
    result: dict[str, str] = {}
    for path in paths:
        try:
            result[str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
        except FileNotFoundError:
            result[str(path)] = "<absent>"
    return result


class _VerifiedEvidence:
    """Synthetic checker: every pair resolves verified, unexpired."""

    def resolve(
        self,
        deployment_id: str,
        capability: str,
        *,
        now: datetime | None = None,
    ) -> CapabilityResolution:
        return CapabilityResolution(
            deployment_id=deployment_id,
            capability=capability,
            status="verified",
            reason_code="verified",
            evidence_id=f"sha256:conformance-{capability}",
        )


def _verification_evidence(model: str, now: datetime) -> CapabilityChecker:
    """Synthetic A-1 check: conformance tests the harness, not evidence storage."""
    return _VerifiedEvidence()


def _seat_for(
    manifest: HarnessManifest,
    *,
    model: str,
    home: Path,
    now: datetime,
) -> tuple[SeatRecord, str, SeatService]:
    issuer = _MemoryKeyIssuer()
    service = SeatService(
        settings=HarnessPlaneView(
            enabled=True,
            registry_paths=(),
            seat_key_ttl_seconds=3600,
            max_seats_per_project=8,
        ),
        store=_MemorySeatStore(),
        key_issuer=issuer,
        evidence=_verification_evidence(model, now),
        allowed_protocols=frozenset(manifest.protocols),
        now=lambda: now,
    )
    # SeatKeyBudget refuses non-positive monetary ceilings ($0 is not a valid
    # stored budget), so the cap is one token per day/month. Combined with the
    # loopback-only upstream and the zero-cost assertion below, real spend is
    # impossible: there is no route from this seat to a paid provider.
    seat, plaintext = service.create_seat(
        manifest,
        project_id="conformance",
        virtual_model=model,
        home_path=str(home),
        created_by="conformance-runner",
        budget=SeatBudget(daily_tokens=1, monthly_tokens=1),
        rate_limit=SeatKeyRateLimit(requests_per_minute=10, burst_capacity=10),
    )
    return seat, plaintext, service


def _assert(condition: bool, code: str, detail: str) -> None:
    if not condition:
        raise ConformanceFailure(code, detail)


def run_conformance(
    manifest: HarnessManifest,
    *,
    runner: HarnessRunner | None = None,
    virtual_model: str = "sabiroute-conformance",
    prompt: str = DEFAULT_PROMPT,
    timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
    global_config_paths: Sequence[Path] = (),
    expected_version: str | None = None,
    temp_root: Path | None = None,
) -> ConformanceEvidence:
    """Run one harness against the loopback stub, or fail closed.

    ``global_config_paths`` are caller-nominated files whose bytes must not
    change. The runner never guesses or writes to the user's real config dirs.
    """
    # R-2b: the runner follows the manifest id, so a claude-code or codex
    # manifest is never launched with OpenCode's argv. An unknown id fails
    # closed rather than silently running the wrong binary.
    harness = runner or runner_for(manifest.id)
    # R-2b: some harnesses reject a model name they do not recognise, so the
    # manifest may pin the virtual model the run uses. The assertion below
    # still proves that exact string reached the stub.
    profile = manifest.conformance
    if profile is not None and profile.virtual_model:
        virtual_model = profile.virtual_model
    version = harness.version
    _assert(
        expected_version is None or version == expected_version,
        "version-mismatch",
        f"pinned {expected_version}, found {version}",
    )
    binary = shutil.which(harness.binary()) or harness.binary()
    _assert(
        Path(binary).is_file(),
        "binary-missing",
        f"{harness.name} binary {binary!r} is not a file",
    )

    before_config = _global_config_hashes(global_config_paths)
    now = datetime.now(UTC)
    root = Path(temp_root) if temp_root is not None else Path(
        os.environ.get("TMPDIR", "/tmp")
    )
    work = root / f"sabiroute-conformance-{uuid4().hex}"
    home = work / "seat-home"
    cwd = work / "project"
    home.mkdir(parents=True)
    cwd.mkdir(parents=True)

    with LoopbackStub() as stub:
        seat, seat_key, service = _seat_for(
            manifest, model=virtual_model, home=home, now=now
        )
        context = SeatContext(
            id=seat.id,
            name="Conformance Seat",
            home=home,
            cwd=cwd,
            model=virtual_model,
            gateway_base_url=stub.base_url,
            gateway_openai_base_url=stub.openai_base_url,
            seat_key=seat_key,
        )
        journal = Journal(work / "journal" / "journal.jsonl")
        after_config = before_config
        stderr = ""
        events: tuple[str, ...] = ()
        try:
            rendered = render_manifest(manifest, context, journal)
            env = seat_environment(manifest, context)
            _assert(
                seat_key not in json.dumps(rendered.writes, default=str),
                "seat-key-in-file",
                "seat key appeared in a rendered write record",
            )
            for written in rendered.writes:
                target = home / written.relative_path
                _assert(
                    seat_key not in target.read_text(),
                    "seat-key-in-file",
                    "seat key appeared in a rendered config file",
                )

            # Isolate the harness from the user's real config and credentials.
            # HOME/XDG dirs point into the throwaway seat home; provider-key
            # names are removed rather than merely blanked.
            child_env = {
                key: value
                for key, value in os.environ.items()
                if key not in PROVIDER_KEY_NAMES
            }
            child_env.update(env)
            child_env.update(
                {
                    "HOME": str(home),
                    "XDG_CONFIG_HOME": str(home / "xdg-config"),
                    "XDG_DATA_HOME": str(home / "xdg-data"),
                    "XDG_CACHE_HOME": str(home / "xdg-cache"),
                }
            )
            # R-2b: the manifest names its own config file and extra env. A
            # manifest without a conformance block keeps the OpenCode shape
            # the H4 runner shipped with.
            if profile is not None and profile.config_path:
                config_path = home / profile.config_path
            else:
                config_path = home / "opencode" / "opencode.json"
                child_env["OPENCODE_TEST_HOME"] = str(home / "opencode-home")
                child_env["OPENCODE_DISABLE_AUTOUPDATE"] = "true"
                child_env["OPENCODE_CONFIG"] = str(config_path)
            if profile is not None:
                for name, value in profile.extra_env.items():
                    child_env[name] = _expand_seat_home(value, home)
            provider_key_in_env = tuple(
                sorted(name for name in PROVIDER_KEY_NAMES if name in child_env)
            )
            _assert(
                not provider_key_in_env,
                "provider-key-in-seat-env",
                "a provider key name survived into the seat environment",
            )

            argv = harness.argv(
                model=f"sabiroute/{virtual_model}",
                prompt=prompt,
                config_path=config_path,
                cwd=cwd,
            )
            _assert(
                not any(seat_key in part for part in argv),
                "seat-key-in-argv",
                "seat key reached the harness argv",
            )
            try:
                completed = subprocess.run(
                    argv,
                    env=child_env,
                    cwd=cwd,
                    capture_output=True,
                    text=True,
                    timeout=timeout_seconds,
                    input="",
                    check=False,
                )
            except subprocess.TimeoutExpired as exc:
                raise ConformanceFailure(
                    "harness-timeout",
                    f"{harness.name} exceeded {timeout_seconds}s",
                ) from exc

            stderr = redact(completed.stderr[-4000:])
            _assert(
                completed.returncode == 0,
                "harness-exit",
                f"exit {completed.returncode}; stderr: {stderr}",
            )
            events = tuple(
                line for line in completed.stdout.splitlines() if line.startswith("{")
            )
            _assert(bool(events), "no-harness-events", "harness emitted no JSON events")
            types = []
            for line in events:
                parsed = json.loads(line)
                if isinstance(parsed, dict) and "type" in parsed:
                    types.append(str(parsed["type"]))
            completion_event = (
                profile.completion_event
                if profile is not None and profile.completion_event
                else "step_finish"
            )
            _assert(
                completion_event in types,
                "stream-not-completed",
                f"no {completion_event} event; saw {sorted(set(types))}",
            )
            _assert(
                STUB_REPLY in completed.stdout,
                "stub-response-missing",
                "the streamed stub reply did not reach the harness output",
            )
            reported_costs = [
                parsed.get("cost")
                for line in events
                if isinstance((parsed := json.loads(line)), dict)
                and "cost" in parsed
            ]
            _assert(
                all(cost == 0 for cost in reported_costs),
                "nonzero-cost",
                f"harness reported a nonzero cost: {reported_costs}",
            )

            requests = stub.requests
            _assert(
                bool(requests),
                "no-upstream-request",
                "the harness never reached the loopback stub",
            )
            expected_path = PROTOCOL_PATHS.get(seat.protocol, "/v1/chat/completions")
            # A harness may append a query string (Claude Code sends
            # ``/v1/messages?beta=true``), so only the path component counts.
            for seen in requests:
                _assert(
                    seen.path.split("?", 1)[0] == expected_path,
                    "wrong-protocol",
                    f"stub saw path {seen.path!r}, expected {expected_path}",
                )
                _assert(
                    seen.header("authorization") == f"Bearer {seat_key}",
                    "seat-key-not-sent",
                    "the stub request did not carry the ephemeral seat key",
                )
            streaming = [
                seen for seen in requests if seen.body_json().get("stream") is True
            ]
            if profile is None or profile.stream_required:
                _assert(
                    bool(streaming),
                    "stream-not-requested",
                    "the harness did not request a streaming completion",
                )
            request = streaming[0] if streaming else requests[0]
            if request.stream_events:
                _assert(
                    request.stream_events[-1] == _terminal_event(seat.protocol),
                    "stub-stream-incomplete",
                    "the stub did not emit a terminal SSE event",
                )
            _assert(
                all(seat_key not in event for event in request.stream_events),
                "key-in-evidence",
                "the seat key appeared in a stub stream event",
            )
            _assert(
                seat_key not in stderr and seat_key not in completed.stdout,
                "key-in-output",
                "the seat key appeared in captured harness output",
            )

            after_config = _global_config_hashes(global_config_paths)
            _assert(
                before_config == after_config,
                "global-config-changed",
                "a caller-nominated global config file changed during the run",
            )
        finally:
            service.close_seat(seat.id, reason="conformance run finished")

        evidence = ConformanceEvidence(
            harness=harness.name,
            harness_version=version,
            manifest_id=manifest.id,
            manifest_sha256=manifest.sha256,
            protocol=seat.protocol,
            virtual_model=virtual_model,
            completed=True,
            requests=tuple(
                request.redacted(seat_key=seat_key) for request in stub.requests
            ),
            harness_output_events=events,
            stderr_redacted=stderr,
            global_config_hashes=after_config,
            seat_key_in_argv=False,
            seat_key_in_file=False,
            provider_key_in_seat_env=provider_key_in_env,
            seat_home=str(home),
        )
    return evidence


__all__ = [
    "DEFAULT_TIMEOUT_SECONDS",
    "LOOPBACK_HOST",
    "ConformanceEvidence",
    "ConformanceFailure",
    "HarnessRunner",
    "LoopbackStub",
    "OpenCodeRunner",
    "StubRequest",
    "redact",
    "run_conformance",
]
