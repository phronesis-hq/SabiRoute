"""FS-007 H4 done-when: pinned OpenCode, loopback stub, redacted evidence.

The one real subprocess test launches /opt/homebrew/bin/opencode --version 2.4.5
against an in-process HTTP server bound to 127.0.0.1. It never reads .env,
never contacts a provider and spends $0. Every other test uses in-memory
doubles or a harmless local command.

Only the pinned binary's absence may skip a test here. A stub, socket or
protocol failure must fail the test, loudly.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any
from urllib.request import Request, urlopen

import pytest

from sabiroute.harness.conformance import (
    ConformanceEvidence,
    ConformanceFailure,
    LoopbackStub,
    OpenCodeRunner,
    redact,
    run_conformance,
)
from sabiroute.harness.loader import BUILTIN_REGISTRY_DIR, load_manifest

#: The pinned binary's location. The default is the developer machine's
#: Homebrew path; CI provisions the same 2.4.5 build elsewhere and points
#: ``SABIROUTE_PINNED_OPENCODE`` at it, so the conformance run happens there
#: instead of skipping.
PINNED_BINARY = Path(
    os.environ.get("SABIROUTE_PINNED_OPENCODE", "/opt/homebrew/bin/opencode")
)
PINNED_VERSION = "2.4.5"
MANIFEST_PATH = BUILTIN_REGISTRY_DIR / "opencode.harness.yaml"
SECRET = "sr_live_conformance_must_not_leak"


@pytest.fixture
def manifest() -> Any:
    return load_manifest(MANIFEST_PATH).manifest


def _real_run(
    tmp_path: Path,
    manifest: Any,
    *,
    config: Path | None = None,
    **overrides: Any,
) -> ConformanceEvidence:
    options: dict[str, Any] = {
        "virtual_model": "probe-model",
        "expected_version": PINNED_VERSION,
        "temp_root": tmp_path,
    }
    options.update(overrides)
    if config is not None:
        options["global_config_paths"] = [config]
    return run_conformance(manifest, **options)


# ---------------------------------------------------------------------------
# Stub: records every request, emits one fixed streaming completion
# ---------------------------------------------------------------------------


def test_stub_records_path_headers_body_and_stream_events() -> None:
    with LoopbackStub() as stub:
        request = Request(
            f"{stub.openai_base_url}/chat/completions",
            data=json.dumps({"model": "m", "stream": True, "messages": []}).encode(),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {SECRET}",
            },
            method="POST",
        )
        with urlopen(request, timeout=5) as response:  # noqa: S310 - loopback
            payload = response.read().decode()
        recorded = stub.requests

    assert len(recorded) == 1
    assert recorded[0].path == "/v1/chat/completions"
    assert recorded[0].body_json()["stream"] is True
    assert recorded[0].headers["Authorization"] == f"Bearer {SECRET}"
    assert recorded[0].stream_events[-1] == "[DONE]"
    assert "pong" in payload
    view = json.dumps(recorded[0].redacted(seat_key=SECRET))
    assert SECRET not in view, "raw authorization value leaked into evidence"
    assert "Bearer" not in view, "authorization is reduced to a match label"


def test_redact_removes_credential_values() -> None:
    text = 'Authorization: Bearer topsecret and api_key=another-secret\n'
    cleaned = redact(text)
    assert "topsecret" not in cleaned
    assert "another-secret" not in cleaned
    assert "Authorization" in cleaned


# ---------------------------------------------------------------------------
# Manifest and environment: the exact config name was checked, not assumed
# ---------------------------------------------------------------------------


def test_manifest_declares_verified_config_and_openai_chat(manifest: Any) -> None:
    assert manifest.launch_env.get("OPENCODE_CONFIG") == (
        "{{seat.home}}/opencode/opencode.json"
    )
    assert manifest.protocols == ("openai_chat",)
    assert manifest.verified_against.status == "tested"
    assert manifest.verified_against.harness_version == PINNED_VERSION
    assert manifest.verified_against.date == "2026-12-06"
    assert manifest.verified_against.protocols_tested == ("openai_chat",)


def test_pinned_version_is_what_the_runner_reports() -> None:
    if not PINNED_BINARY.exists():
        pytest.skip("pinned OpenCode binary is not installed")
    assert OpenCodeRunner(str(PINNED_BINARY)).version == PINNED_VERSION


# ---------------------------------------------------------------------------
# The real conformance run
# ---------------------------------------------------------------------------


@pytest.mark.skipif(
    not PINNED_BINARY.exists(), reason="pinned OpenCode binary is not installed"
)
def test_opencode_conformance_passes(tmp_path: Path, manifest: Any) -> None:
    evidence = _real_run(tmp_path, manifest)

    assert evidence.completed is True
    assert evidence.harness == "opencode"
    assert evidence.harness_version == PINNED_VERSION
    assert evidence.protocol == "openai_chat"
    assert evidence.requests, "the harness never reached the loopback stub"
    assert evidence.requests[0]["path"] == "/v1/chat/completions"
    assert evidence.requests[0]["authorization_scheme"] == "present-and-matched"
    assert evidence.requests[0]["stream"] is True
    assert evidence.requests[0]["model"] == "probe-model"
    assert any("[DONE]" in event for event in evidence.requests[0]["stream_events"])
    assert '"type":"step-finish"' in "\n".join(evidence.harness_output_events)
    assert '"type":"text"' in "\n".join(evidence.harness_output_events)
    assert evidence.provider_key_in_seat_env == ()
    assert evidence.seat_key_in_argv is False
    assert evidence.seat_key_in_file is False

    serialized = json.dumps(evidence.as_dict())
    assert "Bearer " not in serialized
    assert "sr_live_" not in serialized
    assert SECRET not in serialized


@pytest.mark.skipif(
    not PINNED_BINARY.exists(), reason="pinned OpenCode binary is not installed"
)
def test_provider_key_in_parent_environment_is_not_inherited(
    tmp_path: Path, manifest: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", SECRET)
    evidence = _real_run(tmp_path, manifest)
    assert evidence.provider_key_in_seat_env == ()
    assert SECRET not in json.dumps(evidence.as_dict())


@pytest.mark.skipif(
    not PINNED_BINARY.exists(), reason="pinned OpenCode binary is not installed"
)
def test_global_config_bytes_are_unchanged(tmp_path: Path, manifest: Any) -> None:
    config = tmp_path / "global-opencode.json"
    config.write_text('{"global": "config"}\n')
    original = config.read_bytes()
    _real_run(tmp_path, manifest, config=config)
    assert config.read_bytes() == original


# ---------------------------------------------------------------------------
# Fail closed, without skipping on stub or network failures
# ---------------------------------------------------------------------------


@pytest.mark.skipif(
    not PINNED_BINARY.exists(), reason="pinned OpenCode binary is not installed"
)
def test_wrong_pinned_version_fails_closed(tmp_path: Path, manifest: Any) -> None:
    with pytest.raises(ConformanceFailure) as caught:
        _real_run(tmp_path, manifest, expected_version="0.0.0")
    assert caught.value.code == "version-mismatch"


class _NoRequestRunner:
    """A launchable binary that cannot reach the stub. Must fail, not skip."""

    @property
    def name(self) -> str:
        return "no-request"

    @property
    def version(self) -> str:
        return PINNED_VERSION

    def binary(self) -> str:
        return "/usr/bin/true"

    def argv(
        self, *, model: str, prompt: str, config_path: Path, cwd: Path
    ) -> tuple[str, ...]:
        return ("/usr/bin/true",)


def test_harness_that_never_calls_stub_fails_closed(
    tmp_path: Path, manifest: Any
) -> None:
    with pytest.raises(ConformanceFailure) as caught:
        run_conformance(
            manifest,
            runner=_NoRequestRunner(),  # type: ignore[arg-type]
            temp_root=tmp_path,
        )
    assert caught.value.code == "no-harness-events"


def test_harness_runner_contract_is_satisfied_by_pinned_binary() -> None:
    runner = OpenCodeRunner(str(PINNED_BINARY))
    argv = runner.argv(
        model="sabiroute/probe-model",
        prompt="ping",
        config_path=Path("/tmp/config.json"),
        cwd=Path("/tmp"),
    )
    assert "--standalone" in argv
    assert "--auto" in argv
    assert "--format" in argv and "json" in argv
    assert "--model" in argv and "sabiroute/probe-model" in argv
    assert "ping" in argv
    assert all("SABIROUTE_SEAT_KEY" not in part for part in argv)
