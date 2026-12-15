"""R-2b done-when: Claude Code and Codex conform through their own protocols.

Each real test launches the pinned binary against the in-process loopback stub
and spends $0. The stub answers in the wire format the harness speaks --
Anthropic Messages for Claude Code, OpenAI Responses for Codex -- so a passing
run proves the harness completed a prompt through a SabiRoute-shaped gateway.

Only the pinned binary's absence may skip a test here. A stub, socket or
protocol failure must fail the test, loudly.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from urllib.request import Request, urlopen

import pytest

from sabiroute.harness.conformance import (
    RUNNERS,
    ClaudeCodeRunner,
    CodexRunner,
    ConformanceEvidence,
    ConformanceFailure,
    LoopbackStub,
    OpenCodeRunner,
    _stub_frames,
    run_conformance,
    runner_for,
)
from sabiroute.harness.loader import BUILTIN_REGISTRY_DIR, load_manifest

CLAUDE_BINARY = Path("/opt/homebrew/bin/claude")
CLAUDE_VERSION = "2.1.347"
CODEX_BINARY = Path("/opt/homebrew/bin/codex")
CODEX_VERSION = "0.177.4"
SECRET = "sr_live_r2b_must_not_leak"

CLAUDE_MANIFEST = BUILTIN_REGISTRY_DIR / "claude-code.harness.yaml"
CODEX_MANIFEST = BUILTIN_REGISTRY_DIR / "codex.harness.yaml"


@pytest.fixture
def claude_manifest() -> Any:
    return load_manifest(CLAUDE_MANIFEST).manifest


@pytest.fixture
def codex_manifest() -> Any:
    return load_manifest(CODEX_MANIFEST).manifest


def _real_run(tmp_path: Path, manifest: Any, **overrides: Any) -> ConformanceEvidence:
    options: dict[str, Any] = {
        "virtual_model": "probe-model",
        "temp_root": tmp_path,
    }
    options.update(overrides)
    return run_conformance(manifest, **options)


# ---------------------------------------------------------------------------
# The stub answers in the protocol the request asked for
# ---------------------------------------------------------------------------


def test_stub_answers_messages_with_anthropic_events() -> None:
    content_type, payload, events = _stub_frames(
        "/v1/messages?beta=true",
        json.dumps({"model": "m", "stream": True}).encode(),
    )
    assert content_type == "text/event-stream"
    assert events[0] == "message_start"
    assert events[-1] == "message_stop"
    assert b"content_block_delta" in payload
    assert b"[DONE]" not in payload


def test_stub_answers_responses_with_response_events() -> None:
    content_type, payload, events = _stub_frames(
        "/v1/responses",
        json.dumps({"model": "m", "stream": True}).encode(),
    )
    assert content_type == "text/event-stream"
    assert events[0] == "response.created"
    assert events[-1] == "response.completed"
    assert b"response.output_text.delta" in payload


def test_stub_answers_a_non_streaming_probe_with_one_json_body() -> None:
    # Claude Code probes with stream=false before it streams; answering that
    # with SSE is what made the first R-2b run fail.
    content_type, payload, events = _stub_frames(
        "/v1/messages",
        json.dumps({"model": "m", "stream": False}).encode(),
    )
    assert content_type == "application/json"
    assert events == ()
    body = json.loads(payload)
    assert body["type"] == "message"
    assert body["content"][0]["text"] == "pong"


def test_stub_keeps_the_openai_chat_shape_unchanged() -> None:
    content_type, payload, events = _stub_frames(
        "/v1/chat/completions",
        json.dumps({"model": "m", "stream": True}).encode(),
    )
    assert content_type == "text/event-stream"
    assert events[-1] == "[DONE]"
    assert b"chat.completion.chunk" in payload


# ---------------------------------------------------------------------------
# Runner selection follows the manifest, and fails closed on an unknown id
# ---------------------------------------------------------------------------


def test_runner_for_returns_the_manifest_runner() -> None:
    assert isinstance(runner_for("opencode"), OpenCodeRunner)
    assert isinstance(runner_for("claude-code"), ClaudeCodeRunner)
    assert isinstance(runner_for("codex"), CodexRunner)
    assert set(RUNNERS) == {"opencode", "claude-code", "codex"}


def test_runner_for_unknown_manifest_fails_closed() -> None:
    with pytest.raises(ConformanceFailure) as caught:
        runner_for("not-a-harness")
    assert caught.value.code == "runner-unknown"


def test_claude_argv_carries_no_secret() -> None:
    argv = ClaudeCodeRunner(str(CLAUDE_BINARY)).argv(
        model="sabiroute/probe-model",
        prompt="ping",
        config_path=Path("/tmp/settings.json"),
        cwd=Path("/tmp"),
    )
    assert argv[0] == str(CLAUDE_BINARY)
    assert "-p" in argv and "ping" in argv
    assert "--output-format" in argv and "json" in argv
    assert all("SABIROUTE_SEAT_KEY" not in part for part in argv)
    assert all(SECRET not in part for part in argv)


def test_codex_argv_carries_no_secret() -> None:
    argv = CodexRunner(str(CODEX_BINARY)).argv(
        model="sabiroute/probe-model",
        prompt="ping",
        config_path=Path("/tmp/config.toml"),
        cwd=Path("/tmp"),
    )
    assert argv[0] == str(CODEX_BINARY)
    assert "exec" in argv and "--json" in argv
    # The conformance cwd is a bare temp dir, so the repo check must be off.
    assert "--skip-git-repo-check" in argv
    assert "ping" in argv
    assert all("SABIROUTE_SEAT_KEY" not in part for part in argv)
    assert all(SECRET not in part for part in argv)


# ---------------------------------------------------------------------------
# Manifest declarations: the config name and protocol were checked, not assumed
# ---------------------------------------------------------------------------


def test_claude_manifest_declares_messages_and_its_config(
    claude_manifest: Any,
) -> None:
    assert claude_manifest.id == "claude-code"
    assert claude_manifest.protocols == ("anthropic_messages",)
    assert claude_manifest.verified_against.status == "tested"
    assert claude_manifest.verified_against.harness_version == CLAUDE_VERSION
    assert claude_manifest.verified_against.protocols_tested == ("anthropic_messages",)
    profile = claude_manifest.conformance
    assert profile is not None
    assert profile.config_path == "claude/settings.json"
    assert profile.completion_event == "result"
    assert profile.virtual_model == "claude-sonnet-5-5"


def test_codex_manifest_declares_responses_and_its_config(
    codex_manifest: Any,
) -> None:
    assert codex_manifest.id == "codex"
    assert codex_manifest.protocols == ("openai_responses",)
    assert codex_manifest.verified_against.status == "tested"
    assert codex_manifest.verified_against.harness_version == CODEX_VERSION
    assert codex_manifest.verified_against.protocols_tested == ("openai_responses",)
    profile = codex_manifest.conformance
    assert profile is not None
    assert profile.config_path == "codex/config.toml"
    assert profile.completion_event == "turn.completed"


def test_pinned_versions_are_what_the_runners_report() -> None:
    if not CLAUDE_BINARY.exists():
        pytest.skip("pinned Claude Code binary is not installed")
    if not CODEX_BINARY.exists():
        pytest.skip("pinned Codex binary is not installed")
    assert ClaudeCodeRunner(str(CLAUDE_BINARY)).version == CLAUDE_VERSION
    assert CodexRunner(str(CODEX_BINARY)).version == CODEX_VERSION


# ---------------------------------------------------------------------------
# The real conformance runs
# ---------------------------------------------------------------------------


@pytest.mark.skipif(
    not CLAUDE_BINARY.exists(), reason="pinned Claude Code binary is not installed"
)
def test_claude_code_conformance_passes(
    tmp_path: Path, claude_manifest: Any
) -> None:
    evidence = _real_run(tmp_path, claude_manifest)

    assert evidence.completed is True
    assert evidence.harness == "claude-code"
    assert evidence.harness_version == CLAUDE_VERSION
    assert evidence.protocol == "anthropic_messages"
    assert evidence.requests, "the harness never reached the loopback stub"
    assert evidence.requests[0]["path"].split("?", 1)[0] == "/v1/messages"
    assert evidence.requests[0]["authorization_scheme"] == "present-and-matched"
    assert evidence.requests[0]["model"] == "claude-sonnet-5-5"
    assert '"type":"result"' in "\n".join(evidence.harness_output_events)
    assert evidence.provider_key_in_seat_env == ()
    assert evidence.seat_key_in_argv is False
    assert evidence.seat_key_in_file is False

    serialized = json.dumps(evidence.as_dict())
    assert "Bearer " not in serialized
    assert "sr_live_" not in serialized
    assert SECRET not in serialized


@pytest.mark.skipif(
    not CODEX_BINARY.exists(), reason="pinned Codex binary is not installed"
)
def test_codex_conformance_passes(tmp_path: Path, codex_manifest: Any) -> None:
    evidence = _real_run(tmp_path, codex_manifest)

    assert evidence.completed is True
    assert evidence.harness == "codex"
    assert evidence.harness_version == CODEX_VERSION
    assert evidence.protocol == "openai_responses"
    assert evidence.requests, "the harness never reached the loopback stub"
    assert evidence.requests[0]["path"] == "/v1/responses"
    assert evidence.requests[0]["authorization_scheme"] == "present-and-matched"
    assert evidence.requests[0]["model"] == "probe-model"
    assert '"type":"turn.completed"' in "\n".join(evidence.harness_output_events)
    assert evidence.provider_key_in_seat_env == ()
    assert evidence.seat_key_in_argv is False
    assert evidence.seat_key_in_file is False

    serialized = json.dumps(evidence.as_dict())
    assert "Bearer " not in serialized
    assert "sr_live_" not in serialized
    assert SECRET not in serialized


@pytest.mark.skipif(
    not CLAUDE_BINARY.exists(), reason="pinned Claude Code binary is not installed"
)
def test_claude_global_config_bytes_are_unchanged(
    tmp_path: Path, claude_manifest: Any
) -> None:
    config = tmp_path / "global-claude.json"
    config.write_text('{"global": "config"}\n')
    original = config.read_bytes()
    _real_run(tmp_path, claude_manifest, global_config_paths=[config])
    assert config.read_bytes() == original


@pytest.mark.skipif(
    not CODEX_BINARY.exists(), reason="pinned Codex binary is not installed"
)
def test_codex_global_config_bytes_are_unchanged(
    tmp_path: Path, codex_manifest: Any
) -> None:
    config = tmp_path / "global-codex.toml"
    config.write_text('model = "global"\n')
    original = config.read_bytes()
    _real_run(tmp_path, codex_manifest, global_config_paths=[config])
    assert config.read_bytes() == original


@pytest.mark.skipif(
    not CLAUDE_BINARY.exists(), reason="pinned Claude Code binary is not installed"
)
def test_claude_wrong_pinned_version_fails_closed(
    tmp_path: Path, claude_manifest: Any
) -> None:
    with pytest.raises(ConformanceFailure) as caught:
        _real_run(tmp_path, claude_manifest, expected_version="0.0.0")
    assert caught.value.code == "version-mismatch"


@pytest.mark.skipif(
    not CODEX_BINARY.exists(), reason="pinned Codex binary is not installed"
)
def test_codex_wrong_pinned_version_fails_closed(
    tmp_path: Path, codex_manifest: Any
) -> None:
    with pytest.raises(ConformanceFailure) as caught:
        _real_run(tmp_path, codex_manifest, expected_version="0.0.0")
    assert caught.value.code == "version-mismatch"


# ---------------------------------------------------------------------------
# The stub itself never leaks the key it was handed
# ---------------------------------------------------------------------------


def test_stub_records_the_key_without_storing_it_in_evidence() -> None:
    with LoopbackStub() as stub:
        request = Request(
            f"{stub.base_url}/v1/messages",
            data=json.dumps({"model": "m", "stream": True}).encode(),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {SECRET}",
            },
            method="POST",
        )
        with urlopen(request, timeout=5) as response:  # noqa: S310 - loopback
            response.read()
        recorded = stub.requests

    assert len(recorded) == 1
    assert recorded[0].header("authorization") == f"Bearer {SECRET}"
    assert recorded[0].stream_events[-1] == "message_stop"
    view = json.dumps(recorded[0].redacted(seat_key=SECRET))
    assert SECRET not in view
    assert "Bearer" not in view
