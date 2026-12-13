"""FS-007 H5 done-when: seat connect CLI, local stub flow and generated matrix.

Every test stays local. The only network traffic is to a loopback HTTP stub;
no harness is installed or authenticated and no provider is contacted.
"""

from __future__ import annotations

import importlib.util
import json
import threading
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.request import Request, urlopen

import pytest
import yaml

from sabiroute.config.models import HarnessPlaneSettings
from sabiroute.evidence import CapabilityEvidence, EvidenceRecord
from sabiroute.harness import (
    InMemoryTelemetryStore,
    SeatKeyBinding,
    SeatRecord,
    SeatService,
    SeatTelemetry,
)
from sabiroute.harness.loader import load_registry
from sabiroute.seat_cli import SeatCliDependencies, run
from sabiroute.security.keys import ApiKeyBudget, ApiKeyRateLimit, ApiKeyRecord

NOW = datetime(2026, 12, 6, 12, 0, tzinfo=UTC)
MODEL = "sabiroute-coding"
PROJECT = "h5-test"
TOOL_PATH = Path(__file__).resolve().parents[1] / "tools" / "generate_compat_matrix.py"


class MemorySeatStore:
    def __init__(self) -> None:
        self.seats: dict[str, SeatRecord] = {}
        self.bindings: dict[str, SeatKeyBinding] = {}
        self.events: list[Any] = []

    def create_seat(self, seat: SeatRecord) -> None:
        self.seats[seat.id] = seat

    def get_seat(self, seat_id: str) -> SeatRecord | None:
        return self.seats.get(seat_id)

    def list_seats(self, project_id: str) -> list[SeatRecord]:
        return [seat for seat in self.seats.values() if seat.project_id == project_id]

    def save_seat(self, seat: SeatRecord) -> None:
        self.seats[seat.id] = seat

    def bind_key(self, binding: SeatKeyBinding) -> None:
        self.bindings[binding.key_id] = binding

    def get_key_binding(self, key_id: str) -> SeatKeyBinding | None:
        return self.bindings.get(key_id)

    def append_event(self, event: Any) -> None:
        self.events.append(event)


class MemoryKeyIssuer:
    def __init__(self) -> None:
        self.records: dict[str, ApiKeyRecord] = {}
        self.plaintexts: dict[str, str] = {}
        self.budgets: dict[str, ApiKeyBudget] = {}
        self.limits: dict[str, ApiKeyRateLimit] = {}
        self.revoked: list[str] = []
        self._next = 1

    def issue_seat_key(
        self,
        *,
        project_id: str,
        name: str,
        allowed_models: tuple[str, ...],
        metadata: dict[str, str],
        now: datetime,
    ) -> tuple[ApiKeyRecord, str]:
        key_id = f"key{self._next:04x}"
        self._next += 1
        record = ApiKeyRecord(
            key_id=key_id,
            key_hash="sha256:synthetic",
            project_id=project_id,
            name=name,
            created_at=now,
            metadata=dict(metadata),
            allowed_models=allowed_models,
        )
        plaintext = f"sr_live_{key_id}_synthetic-secret"
        self.records[key_id] = record
        self.plaintexts[key_id] = plaintext
        return record, plaintext

    def set_budget(self, key_id: str, budget: ApiKeyBudget) -> bool:
        self.budgets[key_id] = budget
        return True

    def set_rate_limit(self, key_id: str, limit: ApiKeyRateLimit) -> bool:
        self.limits[key_id] = limit
        return True

    def revoke(self, key_id: str, at: datetime) -> bool:
        self.revoked.append(key_id)
        return True


def verified_evidence() -> CapabilityEvidence:
    return CapabilityEvidence(
        [
            EvidenceRecord(
                deployment_id=MODEL,
                capability=capability,
                claim="verified",
                source="test",
                evidence_sha256=f"sha-{capability}",
                verified_at=NOW,
                expires_at=NOW + timedelta(days=1),
            )
            for capability in ("tool_use", "streaming", "long_context")
        ]
    )


class StubHandler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        payload = json.loads(self.rfile.read(length))
        self.server.requests.append(  # type: ignore[attr-defined]
            {
                "path": self.path,
                "authorization": self.headers.get("Authorization"),
                "model": payload.get("model"),
            }
        )
        body = json.dumps({"id": "stub-1", "usage": {"prompt_tokens": 3}}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        return


@pytest.fixture
def stub() -> Any:
    server = ThreadingHTTPServer(("127.0.0.1", 0), StubHandler)
    server.requests = []  # type: ignore[attr-defined]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def make_deps(
    tmp_path: Path,
    *,
    enabled: bool = True,
    evidence: CapabilityEvidence | None = None,
    gateway_url: str = "http://127.0.0.1:8000",
    runner: Any = None,
) -> tuple[
    SeatCliDependencies,
    MemorySeatStore,
    MemoryKeyIssuer,
    InMemoryTelemetryStore,
    SeatService,
]:
    settings = HarnessPlaneSettings(enabled=enabled)
    store = MemorySeatStore()
    issuer = MemoryKeyIssuer()
    telemetry = InMemoryTelemetryStore()
    service = SeatService(
        settings=settings,
        store=store,
        key_issuer=issuer,
        evidence=verified_evidence() if evidence is None else evidence,
        now=lambda: NOW,
    )
    deps = SeatCliDependencies(
        settings=settings,
        registry=load_registry(),
        seat_service=service,
        telemetry_store=telemetry,
        state_dir=tmp_path / "state",
        project_dir=tmp_path,
        gateway_url=gateway_url,
        known_models=frozenset({MODEL}),
        runner=runner,
        now=lambda: NOW,
        store=_approval_store(),
    )
    return deps, store, issuer, telemetry, service


class _ApprovalStore:
    """SC-T6-04 gate fixture: an allow-once row for every seat+action
    the connect --exec tests exercise (gate checks seat+connect.exec)."""

    def __init__(self) -> None:
        from datetime import timedelta as _td

        from sabiroute.harness.approvals import plan_answer, plan_request

        rows = []
        for seat in ("opencode", "claude-code", "codex", "dev"):
            request = plan_request(
                seat=seat, project="proj", action="connect.exec",
                now=NOW - _td(seconds=60), ttl_s=3600.0)
            answered = plan_answer(
                request, answer="allow-once", now=NOW - _td(seconds=30))
            rows.append(answered.as_dict())
        self._payload = {"pending_approvals": rows}

    def transaction(self):  # context manager yielding the payload dict
        payload = self._payload

        class _Tx:
            def __enter__(self_inner):
                return payload

            def __exit__(self_inner, *exc):
                return False

        return _Tx()


def _approval_store() -> _ApprovalStore:
    return _ApprovalStore()


def test_connect_exec_stamps_seat_name_without_raising(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """F107 regression: _connect must stamp SABIROUTE_SEAT_NAME from the
    SeatContext (SeatRecord has no name field); the exec runner receives
    it and the run returns EXIT_OK instead of raising AttributeError."""
    captured: dict[str, Any] = {}

    def runner(command: Any, environment: Any, cwd: Path) -> int:
        captured["command"] = tuple(command)
        captured["environment"] = dict(environment)
        return 0

    deps, _store, _issuer, _telemetry, _service = make_deps(tmp_path, runner=runner)
    code = run(
        ["connect", "opencode", "--model", MODEL, "--exec", "--json"], deps=deps
    )
    captured_out = capsys.readouterr()
    assert code == 0
    environment = captured["environment"]
    assert environment["SABIROUTE_SEAT_ID"]
    # context.name is "<manifest.name> seat <seat_id>" (see _context).
    assert environment["SABIROUTE_SEAT_NAME"] == (
        f"OpenCode seat {environment['SABIROUTE_SEAT_ID']}"
    )
    result = json.loads(captured_out.out)
    assert result["seat_id"] == environment["SABIROUTE_SEAT_ID"]


def test_disabled_plane_refuses_before_a_key_exists(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    deps, store, issuer, telemetry, _ = make_deps(tmp_path, enabled=False)
    code = run(["connect", "opencode", "--model", MODEL, "--exec"], deps=deps)
    captured = capsys.readouterr()
    assert code == 2
    assert "harness_plane_disabled" in captured.err
    assert store.seats == {}
    assert issuer.records == {}
    assert telemetry.events == []


def test_dry_run_prints_command_and_never_issues_a_key(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    deps, store, issuer, telemetry, _ = make_deps(tmp_path)
    code = run(
        [
            "connect",
            "opencode",
            "--model",
            MODEL,
            "--project-dir",
            str(tmp_path),
            "--json",
        ],
        deps=deps,
    )
    captured = capsys.readouterr()
    assert code == 0
    result = json.loads(captured.out)
    assert result["status"] == "dry-run"
    assert result["command"] == ["opencode"]
    assert result["seat_id"] is None
    assert result["key_id"] is None
    assert result["verified_against"]["status"] == "tested"
    assert result["verified_against"]["harness_version"] == "2.4.5"
    assert set(result["environment"]) == {"SABIROUTE_SEAT_KEY", "OPENCODE_CONFIG"}
    assert set(result["environment"].values()) == {"<redacted>"}
    assert result["files"][0]["path"].endswith("opencode/opencode.json")
    assert '"model": "sabiroute/sabiroute-coding"' in result["files"][0]["content"]
    assert store.seats == {}
    assert issuer.records == {}
    assert telemetry.events == []
    assert not (tmp_path / "state" / "homes").exists()


def test_exec_end_to_end_through_local_stub(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    stub: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "provider-secret-must-not-leak")
    stub_url = f"http://127.0.0.1:{stub.server_address[1]}"
    captured: dict[str, Any] = {}

    deps, store, issuer, telemetry, service = make_deps(tmp_path, gateway_url=stub_url)

    def runner(command: Any, environment: Any, cwd: Path) -> int:
        captured["command"] = tuple(command)
        captured["environment"] = dict(environment)
        config_path = Path(environment["OPENCODE_CONFIG"])
        config = json.loads(config_path.read_text())
        captured["config"] = config
        request = Request(
            stub_url + "/v1/chat/completions",
            data=json.dumps({"model": config["model"]}).encode(),
            headers={
                "Authorization": "Bearer " + environment["SABIROUTE_SEAT_KEY"],
                "Content-Type": "application/json",
            },
            method="POST",
        )
        with urlopen(request, timeout=2) as response:
            captured["status"] = response.status
        seat = next(iter(store.seats.values()))
        telemetry_service = SeatTelemetry(
            settings=deps.settings,
            store=telemetry,
            seats=service,
            now=lambda: NOW,
        )
        captured["sample"] = telemetry_service.ingest(
            key_id=seat.key_id or "",
            request_id="req-h5",
            at=NOW,
            prompt_tokens=3,
            completion_tokens=2,
            latency_ms=12,
            cost_source="unknown",
            final_status=200,
        )
        return 0

    deps.runner = runner
    code = run(["connect", "opencode", "--model", MODEL, "--exec", "--json"], deps=deps)
    output = capsys.readouterr()
    assert code == 0
    result = json.loads(output.out)
    seat = store.get_seat(result["seat_id"])
    assert seat is not None
    plaintext = issuer.plaintexts[result["key_id"]]
    assert plaintext not in output.out
    assert plaintext not in output.err
    assert (
        result["key_fingerprint"]
        == __import__("hashlib").sha256(plaintext.encode()).hexdigest()[:12]
    )
    assert captured["command"] == ("opencode",)
    assert captured["status"] == 200
    assert captured["config"]["model"] == "sabiroute/sabiroute-coding"
    assert captured["config"]["provider"]["sabiroute"]["options"]["baseURL"] == (stub_url + "/v1")
    assert captured["config"]["provider"]["sabiroute"]["options"]["apiKey"] == (
        "{env:SABIROUTE_SEAT_KEY}"
    )
    config_path = Path(result["files"][0]["path"])
    assert config_path.exists()
    assert plaintext not in config_path.read_text()
    assert captured["environment"]["SABIROUTE_SEAT_KEY"] == plaintext
    assert "OPENAI_API_KEY" not in captured["environment"]
    assert stub.requests == [
        {
            "path": "/v1/chat/completions",
            "authorization": "Bearer " + plaintext,
            "model": "sabiroute/sabiroute-coding",
        }
    ]
    assert seat.virtual_model == MODEL
    assert seat.key_id == result["key_id"]
    assert seat.closed_at is not None
    assert issuer.records[result["key_id"]].allowed_models == (MODEL,)
    assert result["key_id"] in issuer.revoked
    assert any(event.kind == "seat.connected" for event in telemetry.events)
    assert any(
        "model=sabiroute-coding" in (event.detail or "")
        for event in telemetry.events
        if event.kind == "seat.connected"
    )
    assert captured["sample"].seat_id == seat.id
    assert telemetry.samples == [captured["sample"]]


def test_unknown_capability_blocks_exec_without_override(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    deps, store, issuer, _, _ = make_deps(tmp_path, evidence=CapabilityEvidence())
    code = run(["connect", "opencode", "--model", MODEL, "--exec"], deps=deps)
    captured = capsys.readouterr()
    assert code == 2
    assert "unknown_capability" in captured.err
    assert store.seats == {}
    assert issuer.records == {}


def test_matrix_generator_reads_manifests_and_preserves_human_notes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    spec = importlib.util.spec_from_file_location("generate_compat_matrix", TOOL_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    manifest_dir = tmp_path / "manifests"
    manifest_dir.mkdir()
    manifest_path = (
        Path(__file__).resolve().parents[1]
        / "src/sabiroute/harness/manifests/opencode.harness.yaml"
    )
    document = yaml.safe_load(manifest_path.read_text())
    document["verified_against"] = {
        "status": "tested",
        "harness_version": "2.4.5",
        "date": "2026-12-06",
        "protocols_tested": ["openai_chat"],
    }
    (manifest_dir / "opencode.harness.yaml").write_text(yaml.safe_dump(document))

    registry = load_registry(builtin_dir=manifest_dir)
    rows = module.generated_rows(registry)
    assert "**tested**" in rows
    assert "2.4.5" in rows
    assert "openai_chat" in rows

    output = tmp_path / "matrix.md"
    output.write_text(
        "# Matrix\n\n"
        + module.BEGIN
        + "\nold row\n"
        + module.END
        + "\n\n## Human notes\n\nHUMAN NOTE\n"
    )
    assert module.main(["--output", str(output), "--manifest-dir", str(manifest_dir)]) == 0
    rendered = output.read_text()
    assert "old row" not in rendered
    assert "HUMAN NOTE" in rendered
    assert "2.4.5" in rendered
    assert (
        module.main(["--output", str(output), "--manifest-dir", str(manifest_dir), "--check"]) == 0
    )

    output.write_text(rendered.replace("2.4.5", "stale"))
    assert (
        module.main(["--output", str(output), "--manifest-dir", str(manifest_dir), "--check"]) == 1
    )
    assert "stale" in capsys.readouterr().err


def test_builtin_matrix_reports_opencode_tested() -> None:
    spec = importlib.util.spec_from_file_location("generate_compat_matrix", TOOL_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    rows = module.generated_rows(load_registry())
    assert "| OpenCode | opencode | openai_chat | **tested** | 2.4.5 |" in rows


def test_connect_exec_message_runs_headless(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    captured: dict[str, Any] = {}

    def runner(command: Any, environment: Any, cwd: Path) -> int:
        captured["command"] = tuple(command)
        captured["environment"] = dict(environment)
        return 0

    deps, store, issuer, _, _ = make_deps(tmp_path, runner=runner)
    code = run(
        [
            "connect",
            "opencode",
            "--model",
            MODEL,
            "--exec",
            "--message",
            "hello seat",
            "--json",
        ],
        deps=deps,
    )
    capsys.readouterr()
    assert code == 0
    assert captured["command"] == ("opencode", "run", "hello seat")
    assert store.seats
    assert issuer.revoked


def test_connect_message_without_exec_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    deps, store, issuer, _, _ = make_deps(tmp_path)
    code = run(
        ["connect", "opencode", "--model", MODEL, "--message", "hi"], deps=deps
    )
    captured = capsys.readouterr()
    assert code == 64
    assert "--message requires --exec" in captured.err
    assert store.seats == {}
    assert issuer.records == {}


def test_connect_message_empty_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    deps, store, issuer, _, _ = make_deps(tmp_path)
    code = run(
        ["connect", "opencode", "--model", MODEL, "--exec", "--message", "  "],
        deps=deps,
    )
    captured = capsys.readouterr()
    assert code == 64
    assert "--message requires a non-empty value" in captured.err
    assert store.seats == {}
    assert issuer.records == {}


def test_connect_message_unsupported_harness_refuses_before_key(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    manifest_dir = tmp_path / "manifests"
    manifest_dir.mkdir()
    source = (
        Path(__file__).resolve().parents[1]
        / "src/sabiroute/harness/manifests/opencode.harness.yaml"
    )
    document = yaml.safe_load(source.read_text())
    document["launch"].pop("prompt_argv", None)
    (manifest_dir / "opencode.harness.yaml").write_text(yaml.safe_dump(document))
    deps, store, issuer, _, _ = make_deps(tmp_path)
    deps.registry = load_registry(builtin_dir=manifest_dir)
    code = run(
        ["connect", "opencode", "--model", MODEL, "--exec", "--message", "hi"],
        deps=deps,
    )
    captured = capsys.readouterr()
    assert code == 2
    assert "headless_unsupported" in captured.err
    assert store.seats == {}
    assert issuer.records == {}
