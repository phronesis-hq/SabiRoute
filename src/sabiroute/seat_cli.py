"""FS-007 H5: the "sabiroute seat connect" command.

The command composes the H1 renderer, H2 seat service and H3 telemetry. It
does not call a provider, install a harness or read a provider key. A dry run
is the default. "--exec" issues an ephemeral seat key, renders the manifest
into an isolated seat home, records a seat event, runs the harness in the
foreground and revokes the key on exit.

The plaintext seat key is returned by H2 exactly once. It is placed only in
the child process environment and is never printed, written to a rendered file
or included in the JSON result. The result carries the key id and a short
fingerprint instead.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import shlex
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, fields
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, cast
from uuid import uuid4

from .config.loader import load_config
from .config.models import HarnessPlaneSettings
from .evidence import build_evidence_from_config
from .harness import (
    Journal,
    ManifestRegistry,
    SeatBudget,
    SeatContext,
    SeatEvent,
    SeatEventRecord,
    SeatKeyBinding,
    SeatRecord,
    SeatRefused,
    SeatService,
    TelemetryStore,
    UsageSample,
    render_manifest,
    render_text,
    resolve_target,
    seat_environment,
)
from .harness.host import SeatKeyBudget, SeatKeyRateLimit, SeatKeyRecord
from .harness.loader import registry_from_config
from .harness.model import PROTOCOL_KINDS, HarnessManifest
from .policy import config_routing_table
from .seat_host import GatewayEvidenceChecker, GatewayKeyIssuer, plane_view

EXIT_OK = 0
EXIT_REFUSED = 2
EXIT_USAGE = 64

SEAT_USAGE = """Usage: sabiroute seat connect <harness> --model <virtual-model> [OPTIONS]
       sabiroute seat send <name> --to <seat|role:NAME> --body <text>
       sabiroute seat inbox <name> [--limit N]

Create an isolated seat for a harness. The default is a dry run: it prints the
files, environment variable names and launch command without writing a seat or
issuing a key. Pass --exec to issue an ephemeral key, render the seat home and
run the harness in the foreground.

Options:
  --model <name>          Virtual model the seat key is bound to (required).
  --project <id>          Project id for the seat (default: local).
  --project-dir <path>    Working directory for the harness (default: cwd).
  --state-dir <path>      Seat state, homes and journals (default: XDG state).
  --gateway-url <url>     Gateway base URL rendered into the harness config.
  --config <path>         SabiRoute config file (default: SABIROUTE_CONFIG_PATH).
  --allow-unverified      Record an override for unknown capability evidence.
  --daily-cost-usd <n>    Bind a daily USD budget to the seat key.
  --daily-tokens <n>      Bind a daily token budget to the seat key.
  --exec                  Run the harness in the foreground.
  --message <text> With --exec, run headlessly: the manifest's
  launch.prompt_argv replaces the interactive launch and the text is
  passed as one prompt argument.
  --print                 Dry run (default).
  --json                  Emit a machine-readable result.
  -h, --help              Show this help.
"""


class CliError(Exception):
    """A command refusal with a stable code and a log-safe message."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(message)


@dataclass(frozen=True)
class PlannedFile:
    """One rendered file, shown in a dry run and written in an exec run."""

    path: str
    mode: str
    content: str


@dataclass(frozen=True)
class ConnectPlan:
    """The exact command and files a seat would use, with secrets redacted."""

    status: str
    harness: str
    manifest_id: str
    model: str
    seat_id: str | None
    key_id: str | None
    key_fingerprint: str | None
    seat_home: str
    files: tuple[PlannedFile, ...]
    command: tuple[str, ...]
    cwd: str
    environment: dict[str, str]
    verified_against: dict[str, object]

    def as_dict(self) -> dict[str, object]:
        return {
            "status": self.status,
            "harness": self.harness,
            "manifest_id": self.manifest_id,
            "model": self.model,
            "seat_id": self.seat_id,
            "key_id": self.key_id,
            "key_fingerprint": self.key_fingerprint,
            "seat_home": self.seat_home,
            "files": [
                {"path": item.path, "mode": item.mode, "content": item.content}
                for item in self.files
            ],
            "command": list(self.command),
            "cwd": self.cwd,
            "environment": dict(self.environment),
            "verified_against": dict(self.verified_against),
        }


@dataclass(frozen=True)
class ConnectOptions:
    """Parsed arguments for "seat connect"."""

    harness: str
    model: str
    project: str
    project_dir: Path
    state_dir: Path
    gateway_url: str
    config_path: str | None
    allow_unverified: bool
    daily_cost_usd: Decimal | None
    daily_tokens: int | None
    execute: bool
    json_output: bool
    message: str | None = None


@dataclass
class SeatCliDependencies:
    """Boundaries the command composes, injectable so tests stay local."""

    settings: HarnessPlaneSettings
    registry: ManifestRegistry
    seat_service: SeatService
    telemetry_store: TelemetryStore
    state_dir: Path
    project_dir: Path
    gateway_url: str
    known_models: frozenset[str] | None = None
    # Path the deps were built from (None = default config). The lazy
    # supervisor spawn (§1) re-passes it so the daemon loads the same
    # harness_plane settings instead of the default-disabled plane.
    config_path: str | None = None
    runner: Callable[[Sequence[str], Mapping[str, str], Path], int] | None = None
    seat_messaging: Any = None
    # SC-T6-04 gate: supervisor state payload store (pending_approvals).
    store: Any = None
    # FS-015 slice 2: the bounded catalog, loaded through
    # catalog_from_config. None means "not wired" (existing test
    # doubles); the registry verb then renders an honest empty section.
    catalog: Any = None
    # SC-T5-02: ADR-003 tool_firewall settings for `seat mcp serve`.
    # None means "not wired": the MCP surface then refuses
    # firewall_disabled for every call (fail closed, ADR-003).
    tool_firewall: Any = None
    # SC-T8-10: A2A outbound delegation settings (peer allowlist).
    # None means "not wired": `seat a2a delegate` then refuses
    # peer_not_allowlisted for every peer (fail closed).
    a2a: Any = None
    # SC-T6-04 gate: supervisor state store for pending_approvals.
    # None means "not wired": `connect --exec` then refuses
    # approval_required for every seat (fail closed).
    store: Any = None
    now: Callable[[], datetime] = field(default=lambda: datetime.now(UTC))


class UnavailableKeyIssuer:
    """Refuse key issuance when no key store is configured.

    A dry run never calls this. It exists so "seat connect --print" works
    without a database while "--exec" fails before writing a seat home.
    """

    def issue_seat_key(
        self,
        *,
        project_id: str,
        name: str,
        allowed_models: tuple[str, ...],
        metadata: dict[str, str],
        now: datetime,
    ) -> tuple[SeatKeyRecord, str]:
        raise CliError(
            "database_url_required",
            "DATABASE_URL is required to issue a seat key; use --print for a dry run",
        )

    def set_budget(self, key_id: str, budget: SeatKeyBudget) -> bool:
        return False

    def set_rate_limit(self, key_id: str, limit: SeatKeyRateLimit) -> bool:
        return False

    def revoke(self, key_id: str, at: datetime) -> bool:
        return False


def _json_value(value: object) -> object:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        return {str(key): _json_value(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_json_value(item) for item in value]
    return value


def _datetime(value: object) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(str(value))


def _record_dict(record: object) -> dict[str, object]:
    return {
        item.name: _json_value(getattr(record, item.name))
        for item in fields(record)  # type: ignore[arg-type]
    }


class JsonSeatStore:
    """A local, 0600 JSON store for seat rows and their key bindings."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.lock_path = self.path.with_name(self.path.name + ".lock")

    @staticmethod
    def _empty() -> dict[str, object]:
        return {"seats": {}, "bindings": {}, "events": []}

    def _read(self) -> dict[str, object]:
        if not self.path.exists():
            return self._empty()
        payload = json.loads(self.path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise CliError("seat_state_corrupt", f"{self.path} is not a JSON object")
        return payload

    def _write(self, payload: dict[str, object]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        temporary = self.path.with_name(self.path.name + ".tmp")
        temporary.write_text(json.dumps(payload, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        os.chmod(temporary, 0o600)
        os.replace(temporary, self.path)

    def _mutate(self, action: Callable[[dict[str, object]], object]) -> object:
        self.lock_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with open(self.lock_path, "a+", encoding="utf-8") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            try:
                payload = self._read()
                result = action(payload)
                self._write(payload)
                return result
            finally:
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)

    def create_seat(self, seat: SeatRecord) -> None:
        def action(payload: dict[str, object]) -> None:
            seats = payload["seats"]
            assert isinstance(seats, dict)
            seats[seat.id] = _record_dict(seat)

        self._mutate(action)

    def get_seat(self, seat_id: str) -> SeatRecord | None:
        payload = self._read()
        seats = payload.get("seats")
        raw = seats.get(seat_id) if isinstance(seats, dict) else None
        return SeatRecord(**self._decode(raw)) if isinstance(raw, dict) else None

    def list_seats(self, project_id: str) -> list[SeatRecord]:
        payload = self._read()
        seats = payload.get("seats")
        if not isinstance(seats, dict):
            return []
        return [
            SeatRecord(**self._decode(raw))
            for raw in seats.values()
            if isinstance(raw, dict) and raw.get("project_id") == project_id
        ]

    def save_seat(self, seat: SeatRecord) -> None:
        self.create_seat(seat)

    def bind_key(self, binding: SeatKeyBinding) -> None:
        def action(payload: dict[str, object]) -> None:
            bindings = payload["bindings"]
            assert isinstance(bindings, dict)
            bindings[binding.key_id] = _record_dict(binding)

        self._mutate(action)

    def get_key_binding(self, key_id: str) -> SeatKeyBinding | None:
        payload = self._read()
        bindings = payload.get("bindings")
        raw = bindings.get(key_id) if isinstance(bindings, dict) else None
        return SeatKeyBinding(**self._decode(raw)) if isinstance(raw, dict) else None

    def append_event(self, event: SeatEvent) -> None:
        def action(payload: dict[str, object]) -> None:
            events = payload["events"]
            assert isinstance(events, list)
            events.append(_record_dict(event))

        self._mutate(action)

    @staticmethod
    def _decode(raw: dict[str, object]) -> dict[str, Any]:
        decoded: dict[str, Any] = dict(raw)
        names = (
            "created_at",
            "key_expires_at",
            "closed_at",
            "issued_at",
            "expires_at",
            "revoked_at",
            "at",
        )
        for name in names:
            if name in decoded:
                decoded[name] = _datetime(decoded[name])
        return decoded


class JsonlTelemetryStore:
    """An append-only H3 telemetry store under the seat state directory."""

    def __init__(self, directory: Path) -> None:
        self.directory = Path(directory)
        self.events_path = self.directory / "telemetry-events.jsonl"
        self.samples_path = self.directory / "telemetry-samples.jsonl"

    def _append(self, path: Path, payload: dict[str, object]) -> None:
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        with open(path, "a+", encoding="utf-8") as stream:
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
            try:
                stream.write(json.dumps(payload, sort_keys=True) + "\n")
                stream.flush()
            finally:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
        os.chmod(path, 0o600)

    def _rows(self, path: Path) -> list[dict[str, object]]:
        if not path.exists():
            return []
        rows = [
            json.loads(line)
            for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        return [row for row in rows if isinstance(row, dict)]

    def record_event(self, event: SeatEventRecord) -> None:
        self._append(self.events_path, {"kind": "event", "value": _record_dict(event)})

    def record_sample(self, sample: UsageSample) -> None:
        self._append(self.samples_path, {"kind": "sample", "value": _record_dict(sample)})

    def events_for(self, seat_id: str) -> Sequence[SeatEventRecord]:
        return [row for row in self._events() if row.seat_id == seat_id]

    def samples_for(self, seat_id: str) -> Sequence[UsageSample]:
        return [row for row in self._samples() if row.seat_id == seat_id]

    def seat_ids(self) -> Sequence[str]:
        ids = {event.seat_id for event in self._events()}
        ids.update(sample.seat_id for sample in self._samples())
        return sorted(ids)

    def _events(self) -> list[SeatEventRecord]:
        rows = []
        for row in self._rows(self.events_path):
            if row.get("kind") != "event" or not isinstance(row.get("value"), dict):
                continue
            value: dict[str, Any] = dict(cast(dict[str, object], row["value"]))
            value["at"] = _datetime(value.get("at")) or datetime.now(UTC)
            rows.append(SeatEventRecord(**value))
        return rows

    def _samples(self) -> list[UsageSample]:
        rows = []
        for row in self._rows(self.samples_path):
            if row.get("kind") != "sample" or not isinstance(row.get("value"), dict):
                continue
            value: dict[str, Any] = dict(cast(dict[str, object], row["value"]))
            value["at"] = _datetime(value.get("at")) or datetime.now(UTC)
            if value.get("cost_usd") is not None:
                value["cost_usd"] = Decimal(str(value["cost_usd"]))
            rows.append(UsageSample(**value))
        return rows


def _option(args: list[str], name: str) -> str | None:
    if name in args:
        index = args.index(name)
        if index + 1 < len(args):
            return args[index + 1]
    return None


def _parse_decimal(raw: str | None, name: str) -> Decimal | None:
    if raw is None:
        return None
    try:
        value = Decimal(raw)
    except InvalidOperation as exc:
        raise CliError("invalid_budget", f"{name} must be a decimal number") from exc
    if value <= 0:
        raise CliError("invalid_budget", f"{name} must be positive")
    return value


def _parse_int(raw: str | None, name: str) -> int | None:
    if raw is None:
        return None
    try:
        value = int(raw)
    except ValueError as exc:
        raise CliError("invalid_budget", f"{name} must be an integer") from exc
    if value < 1:
        raise CliError("invalid_budget", f"{name} must be positive")
    return value


def _default_state_dir() -> Path:
    override = (os.environ.get("SABIROUTE_SEAT_STATE_DIR") or "").strip()
    if override:
        return Path(override).expanduser()
    xdg = (os.environ.get("XDG_STATE_HOME") or "").strip()
    base = Path(xdg).expanduser() if xdg else Path.home() / ".local" / "state"
    return base / "sabiroute" / "harness"


def _parse(argv: Sequence[str]) -> ConnectOptions | None:
    args = list(argv)
    if not args or args[0] != "connect":
        raise CliError("usage", SEAT_USAGE)
    rest = args[1:]
    if rest in (["-h"], ["--help"]):
        return None
    flags = {"--exec", "--print", "--json", "--allow-unverified"}
    valued = {
        "--model",
        "--project",
        "--project-dir",
        "--state-dir",
        "--gateway-url",
        "--config",
        "--daily-cost-usd",
        "--daily-tokens",
        "--message",
    }
    positional: list[str] = []
    index = 0
    while index < len(rest):
        item = rest[index]
        if item in flags:
            index += 1
            continue
        if item in valued:
            if index + 1 >= len(rest):
                raise CliError("usage", f"{item} requires a value")
            index += 2
            continue
        if item.startswith("-"):
            raise CliError("usage", f"unknown option {item}")
        positional.append(item)
        index += 1
    if len(positional) != 1:
        raise CliError("usage", "seat connect accepts exactly one harness id")
    if "--exec" in rest and "--print" in rest:
        raise CliError("usage", "--exec and --print are mutually exclusive")
    message = _option(rest, "--message") if "--message" in rest else None
    if "--message" in rest:
        if message is None or not message.strip():
            raise CliError("usage", "--message requires a non-empty value")
        if "--exec" not in rest:
            raise CliError(
                "usage", "--message requires --exec; a dry run cannot send a prompt"
            )
    model = _option(rest, "--model")
    if not model:
        raise CliError("usage", "--model is required")
    project_dir_raw = _option(rest, "--project-dir")
    state_dir_raw = _option(rest, "--state-dir")
    return ConnectOptions(
        harness=positional[0],
        model=model,
        project=_option(rest, "--project") or "local",
        project_dir=Path(project_dir_raw).expanduser().resolve() if project_dir_raw else Path.cwd(),
        state_dir=Path(state_dir_raw).expanduser().resolve()
        if state_dir_raw
        else _default_state_dir().resolve(),
        gateway_url=_option(rest, "--gateway-url")
        or (os.environ.get("SABIROUTE_GATEWAY_URL") or "http://127.0.0.1:8000"),
        config_path=_option(rest, "--config") or os.environ.get("SABIROUTE_CONFIG_PATH") or None,
        allow_unverified="--allow-unverified" in rest,
        daily_cost_usd=_parse_decimal(_option(rest, "--daily-cost-usd"), "--daily-cost-usd"),
        daily_tokens=_parse_int(_option(rest, "--daily-tokens"), "--daily-tokens"),
        execute="--exec" in rest,
        json_output="--json" in rest,
        message=message,
    )


def _fingerprint(secret: str) -> str:
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()[:12]


def _default_runner(command: Sequence[str], environment: Mapping[str, str], cwd: Path) -> int:
    return subprocess.run(list(command), cwd=cwd, env=dict(environment), check=False).returncode


def _build_dependencies(options: ConnectOptions, *, require_key: bool) -> SeatCliDependencies:
    from .config.loader import ConfigLoadError
    from .security.store import PostgresApiKeyStore

    try:
        config = load_config(options.config_path)
    except ConfigLoadError as exc:
        raise CliError("config_load_failed", str(exc)) from exc

    settings = config.harness_plane
    registry = registry_from_config(config)
    from .harness.catalog import catalog_from_config

    catalog = catalog_from_config(config)
    evidence = build_evidence_from_config(
        (deployment.model_name, deployment.capability_evidence) for deployment in config.model_list
    )
    if require_key:
        database_url = (os.environ.get("DATABASE_URL") or "").strip()
        if not database_url:
            raise CliError(
                "database_url_required",
                "DATABASE_URL is required to issue a seat key; use --print for a dry run",
            )
        key_issuer: Any = GatewayKeyIssuer(PostgresApiKeyStore(database_url))
    else:
        key_issuer = UnavailableKeyIssuer()

    service = SeatService(
        settings=plane_view(settings),
        store=JsonSeatStore(options.state_dir / "seats.json"),
        key_issuer=key_issuer,
        evidence=GatewayEvidenceChecker(evidence),
        allowed_protocols=frozenset(PROTOCOL_KINDS),
        now=lambda: datetime.now(UTC),
    )
    routes = config_routing_table(config)
    effective = getattr(config, "effective_routes", None)
    if isinstance(effective, dict):
        routes.update(effective)
    return SeatCliDependencies(
        settings=settings,
        registry=registry,
        seat_service=service,
        telemetry_store=JsonlTelemetryStore(options.state_dir / "telemetry"),
        state_dir=options.state_dir,
        project_dir=options.project_dir,
        gateway_url=options.gateway_url,
        known_models=frozenset(routes),
        seat_messaging=config.seat_messaging,
        catalog=catalog,
        tool_firewall=getattr(config, "tool_firewall", None),
        a2a=getattr(getattr(config, "agent_protocols", None), "a2a", None),
        config_path=options.config_path,
        # SC-T6-04 gate: the production builder wires the supervisor
        # state payload store (same file the daemon owns) so
        # `connect --exec` can read pending_approvals. Unwired
        # (tests, dry runs) the gate stays closed.
        store=_build_approval_store(options.state_dir),
    )


def _build_approval_store(state_dir: Path) -> Any:
    """SupervisorStore over the daemon's state file, or None if unavailable."""
    try:
        from .harness.supervisor import SupervisorStore

        return SupervisorStore(state_dir / "supervisor" / "state.json")
    except Exception:  # noqa: BLE001 - unwired store = closed gate
        return None


def _seat_home(deps: SeatCliDependencies, manifest_id: str, token: str) -> Path:
    return (deps.state_dir / "homes" / manifest_id / token).resolve()


def _safe_target(home: Path, relative: str) -> Path:
    if home.exists():
        return resolve_target(home, relative)
    root = home.parent / "__sabiroute_dry_run__"
    target = resolve_target(root, relative)
    return home / target.relative_to(root)


def _context(
    deps: SeatCliDependencies,
    manifest: HarnessManifest,
    options: ConnectOptions,
    *,
    seat_id: str,
    home: Path,
    key: str | None,
) -> SeatContext:
    gateway = deps.gateway_url.rstrip("/")
    return SeatContext(
        id=seat_id,
        name=f"{manifest.name} seat {seat_id}",
        home=home,
        cwd=deps.project_dir,
        model=options.model,
        gateway_base_url=gateway,
        gateway_openai_base_url=gateway + "/v1",
        seat_key=key,
    )


def _plan(
    deps: SeatCliDependencies,
    manifest: HarnessManifest,
    options: ConnectOptions,
    *,
    seat: SeatRecord | None,
    key: str | None,
    status: str,
) -> tuple[ConnectPlan, dict[str, str]]:
    home = Path(seat.home_path) if seat is not None else _seat_home(deps, manifest.id, "dry-run")
    seat_id = seat.id if seat is not None else "dry-run"
    # A dry run has no key. The environment preview keeps the manifest's
    # variable names and substitutes a marker for the absent secret.
    environment_key = key if key is not None else "<redacted>"
    context = _context(
        deps,
        manifest,
        options,
        seat_id=seat_id,
        home=home,
        key=environment_key,
    )
    if status == "dry-run":
        environment = {name: "<redacted>" for name in manifest.env_variables()}
    else:
        environment = seat_environment(manifest, context)
    argv = list(manifest.launch_argv)
    if options.message is not None:
        if not manifest.launch_prompt_argv:
            raise CliError(
                "headless_unsupported",
                f"harness {manifest.id} declares no launch.prompt_argv; "
                "--message is unavailable",
            )
        argv.extend(render_text(item, context) for item in manifest.launch_prompt_argv)
    profile = seat.permission_profile if seat is not None else manifest.permissions_default
    mode = manifest.mode(profile)
    if mode is not None:
        argv.extend(render_text(item, context) for item in mode.argv_append)
    if options.message is not None:
        argv.append(options.message)
    cwd = (
        Path(render_text(manifest.launch_cwd, context)) if manifest.launch_cwd else deps.project_dir
    )
    files = tuple(
        PlannedFile(
            path=str(_safe_target(home, item.path)),
            mode=item.mode,
            content=render_text(item.template, context),
        )
        for item in manifest.connect_files
    )
    verified = manifest.verified_against
    plan = ConnectPlan(
        status=status,
        harness=manifest.id,
        manifest_id=manifest.id,
        model=options.model,
        seat_id=seat.id if seat is not None else None,
        key_id=seat.key_id if seat is not None else None,
        key_fingerprint=_fingerprint(key) if key is not None else None,
        seat_home=str(home),
        files=files,
        command=tuple(argv),
        cwd=str(cwd),
        environment={name: "<redacted>" for name in environment},
        verified_against={
            "status": verified.status,
            "harness_version": verified.harness_version,
            "date": verified.date,
            "protocols_tested": list(verified.protocols_tested),
        },
    )
    return plan, environment


def _print_plan(plan: ConnectPlan, *, json_output: bool) -> None:
    if json_output:
        print(json.dumps(plan.as_dict(), indent=2, sort_keys=True))
        return
    print(f"{plan.status}: harness={plan.harness} model={plan.model}")
    print(f"manifest={plan.manifest_id} verified={plan.verified_against['status']}")
    if plan.seat_id:
        print(f"seat_id={plan.seat_id}")
    if plan.key_id:
        print(f"key_id={plan.key_id} key_fingerprint={plan.key_fingerprint}")
    print(f"seat_home={plan.seat_home}")
    print(f"command={shlex.join(plan.command)}")
    print(f"cwd={plan.cwd}")
    for name in plan.environment:
        print(f"environment {name}=<redacted>")
    for item in plan.files:
        print(f"config {item.path} mode={item.mode}")


def _budget_for(options: ConnectOptions) -> SeatBudget | None:
    if options.daily_cost_usd is None and options.daily_tokens is None:
        return None
    return SeatBudget(
        daily_cost_usd=options.daily_cost_usd,
        daily_tokens=options.daily_tokens,
    )


def _bootstrap_supervisor_deps(args: list[str]) -> SeatCliDependencies:
    """Build dependencies for a supervisor verb (§2).

    Supervisor verbs carry their own per-verb arguments (--manifest, --model,
    --name, …); this only needs the shared plumbing: project dir, state dir,
    gateway URL and config. The synthetic ConnectOptions satisfies the
    existing dependency builder without inventing new parsing.
    """

    project_dir_raw = _option(args, "--project-dir")
    state_dir_raw = _option(args, "--state-dir")
    options = ConnectOptions(
        harness="_supervisor",
        model=_option(args, "--model") or "_supervisor",
        project=_option(args, "--project") or "local",
        project_dir=Path(project_dir_raw).expanduser().resolve()
        if project_dir_raw
        else Path.cwd(),
        state_dir=Path(state_dir_raw).expanduser().resolve()
        if state_dir_raw
        else _default_state_dir().resolve(),
        gateway_url=_option(args, "--gateway-url")
        or (os.environ.get("SABIROUTE_GATEWAY_URL") or "http://127.0.0.1:8000"),
        config_path=_option(args, "--config") or os.environ.get("SABIROUTE_CONFIG_PATH") or None,
        allow_unverified="--allow-unverified" in args,
        daily_cost_usd=None,
        daily_tokens=None,
        execute=True,
        json_output="--json" in args,
    )
    # Tier 1 (SC-T1-03): read-only verbs must answer "how many seats?"
    # without a gateway database. Only verbs that issue/own keys need one.
    # Callers pass either the verb as args[0] or the verb-stripped rest,
    # so find the verb token wherever it is; default to requiring a key.
    from .seat_supervisor_cli import DEGRADED_SAFE_VERBS, SUPERVISOR_VERBS

    verb = next((item for item in args if item in SUPERVISOR_VERBS), "")
    return _build_dependencies(
        options, require_key=verb not in DEGRADED_SAFE_VERBS
    )


def _approval_expired(expires_at: str, moment: Any) -> bool:
    """True when an answered row is past its TTL (fail-closed on junk)."""
    from datetime import datetime as _dt

    parsed = None
    try:
        parsed = _dt.fromisoformat(str(expires_at).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return True
    if parsed.tzinfo is None:

        parsed = parsed.replace(tzinfo=UTC)
    now = moment() if callable(moment) else moment
    if isinstance(now, _dt) and now.tzinfo is None:

        now = now.replace(tzinfo=UTC)
    return not isinstance(now, _dt) or now >= parsed


def _check_exec_approval(
    deps: SeatCliDependencies, *, seat_name: str, action: str
) -> None:
    """SC-T6-04 gate: ``connect --exec`` needs a live allow row.

    Reads the supervisor state payload's ``pending_approvals``
    through the deps store: a request for this seat+action must
    be answered ``allow-once`` or ``allow-session`` and unexpired.
    Anything else — no store wired, no such request, still
    pending, denied, or expired — refuses ``approval_required``
    before any key is issued or command runs. Fail-closed by
    construction: approval absence is never treated as consent.
    """
    store = deps.store
    if store is None:
        raise CliError(
            "approval_required",
            "connect --exec requires an owner approval; no approval "
            "store is wired (fail-closed)")
    try:
        from .harness.approvals import ANSWERS, ApprovalRequest

        with store.transaction() as payload:
            raw = payload.get("pending_approvals")
            rows = [ApprovalRequest.from_dict(r) for r in (raw or [])]
        # Answered allow rows stay valid only until their expires_at;
        # expire_stale sweeps only pending rows, so TTL is judged here.
        allowed_answers = {"allow-once", "allow-session"} & set(ANSWERS)
        allowed = [
            r for r in rows
            if r.seat == seat_name and r.action == action
            and r.status in allowed_answers and r.answer in allowed_answers
            and not _approval_expired(r.expires_at, deps.now())
        ]
    except CliError:
        raise
    except Exception as exc:  # noqa: BLE001 - unreadable store = no consent
        raise CliError(
            "approval_required",
            f"connect --exec approval could not be verified: {exc}"
        ) from exc
    if not allowed:
        raise CliError(
            "approval_required",
            f"connect --exec for seat {seat_name!r} action {action!r} "
            "has no live allow-once/allow-session approval; request "
            "one with `seat approve request` and answer it first")


def _connect(options: ConnectOptions, deps: SeatCliDependencies) -> int:
    if not deps.settings.enabled:
        raise CliError(
            "harness_plane_disabled",
            "harness_plane.enabled is false; seat connect is disabled",
        )
    entry = deps.registry.resolve(options.harness)
    manifest = entry.manifest
    if options.message is not None and not manifest.launch_prompt_argv:
        raise CliError(
            "headless_unsupported",
            f"harness {manifest.id} declares no launch.prompt_argv; "
            "--message is unavailable",
        )
    if options.message is not None and not options.execute:
        raise CliError(
            "usage", "--message requires --exec; a dry run cannot send a prompt"
        )
    if deps.known_models is not None and options.model not in deps.known_models:
        raise CliError(
            "unknown_model",
            f"unknown virtual model {options.model!r}; configure it before connecting",
        )

    if not options.execute:
        plan, _ = _plan(deps, manifest, options, seat=None, key=None, status="dry-run")
        _print_plan(plan, json_output=options.json_output)
        return EXIT_OK

    # SC-T6-04 exec gate: checked before any key issuance or home
    # writes, against the approval queue for this seat+action.
    _check_exec_approval(deps, seat_name=manifest.id, action="connect.exec")

    home = _seat_home(deps, manifest.id, uuid4().hex)
    if home.is_symlink():
        raise CliError("seat_home_symlink", f"seat home {home} is a symbolic link")
    seat, plaintext = deps.seat_service.create_seat(
        manifest,
        project_id=options.project,
        virtual_model=options.model,
        home_path=str(home),
        created_by="sabiroute seat connect",
        budget=_budget_for(options),
        allow_unverified=options.allow_unverified,
    )
    exit_code = EXIT_OK
    try:
        home.mkdir(parents=True, exist_ok=True, mode=0o700)
        context = _context(deps, manifest, options, seat_id=seat.id, home=home, key=plaintext)
        journal = Journal(deps.state_dir / "journals" / f"{seat.id}.jsonl")
        render_manifest(manifest, context, journal)
        deps.telemetry_store.record_event(
            SeatEventRecord(
                seat.id,
                deps.now(),
                "seat.connected",
                f"manifest={manifest.id} model={options.model} key={seat.key_id}",
            )
        )
        plan, child_environment = _plan(
            deps, manifest, options, seat=seat, key=plaintext, status="exec"
        )
        _print_plan(plan, json_output=options.json_output)
        child_environment["PATH"] = os.environ.get("PATH") or os.defpath
        child_environment["SABIROUTE_SEAT_ID"] = seat.id
        child_environment["SABIROUTE_SEAT_NAME"] = context.name
        runner = deps.runner or _default_runner
        exit_code = runner(tuple(plan.command), child_environment, Path(plan.cwd))
    finally:
        try:
            deps.seat_service.close_seat(seat.id, reason="seat connect exited")
            deps.telemetry_store.record_event(
                SeatEventRecord(seat.id, deps.now(), "seat.closed", "seat connect exited")
            )
        except Exception as exc:  # noqa: BLE001 - a failed revoke must surface
            print(f"seat_close_failed: {exc}", file=sys.stderr)
            exit_code = EXIT_REFUSED
    return exit_code


def run(argv: Sequence[str] | None = None, *, deps: SeatCliDependencies | None = None) -> int:
    """Console-script handler. Returns a process exit code."""
    from .harness.errors import HarnessManifestError

    args = list(sys.argv[1:] if argv is None else argv)
    try:
        if args in (["-h"], ["--help"]):
            print(SEAT_USAGE)
            return EXIT_OK
        # ADR-006 (phase 48): --host is refused before any dependency
        # build, on connect and every supervisor verb alike.
        if any(item == "--host" or item.startswith("--host=") for item in args):
            print(
                "remote_seats_unsupported: seats run on this machine only; "
                "there is no --host flag. Run SabiRoute on the other machine "
                "as a separate installation (two installations are two "
                "teams; see ADR-006).",
                file=sys.stderr,
            )
            return EXIT_REFUSED
        # SC-T1-04: sabicrew tui — read-only seat view (FS-014). Not a
        # supervisor verb: it reads files only and never spawns a daemon.
        if args and args[0] == "tui":
            from .harness.tui import tui_main

            return tui_main(args)

        # FS-008 S1 (§2): supervisor verbs dispatch before connect parsing.
        from .seat_supervisor_cli import (
            SUPERVISOR_VERBS,
            SupervisorCliDependencies,
            run_supervisor_verb,
        )

        if args and args[0] in SUPERVISOR_VERBS:
            if deps is not None:
                return run_supervisor_verb(
                    args, SupervisorCliDependencies(deps=deps)
                )
            # Flag-off refusal must fire before any dependency build (§16):
            # require_key would demand a database first.
            from .config.loader import load_config

            config_path = _option(args[1:], "--config") or os.environ.get(
                "SABIROUTE_CONFIG_PATH"
            )
            try:
                flag_config = load_config(config_path)
            except Exception:  # noqa: BLE001 - a broken config is its own error
                flag_config = None
            if flag_config is not None and not flag_config.harness_plane.enabled:
                print(
                    "harness_plane_disabled: harness_plane.enabled is false; "
                    "re-enable manually with: config set harness_plane.enabled true",
                    file=sys.stderr,
                )
                return EXIT_REFUSED
            bootstrap = _bootstrap_supervisor_deps(args)
            return run_supervisor_verb(
                args, SupervisorCliDependencies(deps=bootstrap)
            )
        options = _parse(args)
        if options is None:
            print(SEAT_USAGE)
            return EXIT_OK
        if not options.project_dir.is_dir():
            raise CliError(
                "project_dir_missing",
                f"project directory {options.project_dir} does not exist",
            )
        active = deps or _build_dependencies(options, require_key=options.execute)
        return _connect(options, active)
    except CliError as exc:
        print(f"{exc.code}: {exc.message}", file=sys.stderr)
        return EXIT_USAGE if exc.code == "usage" else EXIT_REFUSED
    except SeatRefused as exc:
        detail = exc.as_dict()
        print(f"{detail['code']}: {detail['reason']}", file=sys.stderr)
        return EXIT_REFUSED
    except HarnessManifestError as exc:
        print(f"harness_refused: {exc}", file=sys.stderr)
        return EXIT_REFUSED


__all__ = [
    "CliError",
    "ConnectPlan",
    "GatewayKeyIssuer",
    "JsonSeatStore",
    "JsonlTelemetryStore",
    "SEAT_USAGE",
    "SeatCliDependencies",
    "run",
]
