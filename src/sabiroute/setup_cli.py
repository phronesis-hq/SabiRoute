"""`sabiroute setup` and `sabiroute config` (FS-005, and FS-001's M4).

Dry run by default: `setup` prints the configuration and the next steps, and
starts no traffic. `--write` writes only to a path the caller names, backs up an
existing file first, and writes an environment-variable *reference* — never a
key value, because the CLI has no way to know one and must not invent one.
"""

from __future__ import annotations

import shutil
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from .policy import (
    LoadedPolicy,
    load_policy,
    policy_routing_table,
    unified_diff,
)

# --- PL-16 T0: route migration / compatibility doctor contract -----------
# PL16-T0-01..03 only: source-format matrix, finding severities, and the
# stable text+JSON report contract. No analysis engine, no config writes,
# no credential reads, no provider probes; "unknown" stays unknown.
# Lives here, in the existing setup/config CLI, per D13 PL-16 placement.

DOCTOR_REPORT_VERSION = 1

#: PL16-T0-01 supported/unsupported source formats (disposition per format).
SOURCE_FORMAT_MATRIX: dict[str, str] = {
    "sabiroute-config-yaml": "supported",
    "sabiroute-policy-yaml-v1": "supported",
    "litellm-deployment-fields": "partial",
    "extra-forbid-keys": "unsupported",
    "standalone-litellm-yaml": "unsupported",
    "json-toml-env": "unsupported",
    "db-redis-resident": "unsupported",
    "live-provider-probe": "unsupported",
}

#: PL16-T0-02 severity per stable code; unlisted codes fail closed to error.
SEVERITY_BY_CODE: dict[str, str] = {
    "config_missing": "error",
    "config_schema": "error",
    "config_env": "error",
    "schema": "error",
    "schema_version": "error",
    "unknown_alias": "error",
    "duplicate_route": "error",
    "missing_deployment": "error",
    "conflict": "error",
    "unknown_policy": "error",
    "capability_declaration": "error",
    "capability_evidence": "error",
    "local_deployment": "error",
    "extra_allowed_field": "warning",
    "digest_drift": "warning",
}

SEVERITIES = frozenset({"error", "warning", "info"})


def severity_for(code: str) -> str:
    """PL16-T0-02: severity for a stable code; unknown codes fail closed."""
    return SEVERITY_BY_CODE.get(code, "error")


@dataclass(frozen=True)
class DoctorFinding:
    """One PL16-T0-03 finding. ``loc`` is a path/key, never a secret value."""

    code: str
    severity: str
    loc: str
    message: str
    supported: bool = True

    def __post_init__(self) -> None:
        if self.severity not in SEVERITIES:
            raise ValueError(f"unknown severity {self.severity!r}")
        if "sk-" in self.message or "sk-" in self.loc:
            raise ValueError("findings must not carry credential-shaped values")

    def as_dict(self) -> dict[str, object]:
        return {
            "code": self.code,
            "severity": self.severity,
            "loc": self.loc,
            "message": self.message,
            "supported": self.supported,
        }


@dataclass(frozen=True)
class DoctorReport:
    """PL16-T0-03 report contract, stable across text and JSON renderings."""

    target_path: str
    target_kind: str
    digest: str = ""
    findings: tuple[DoctorFinding, ...] = ()

    @property
    def status(self) -> str:
        if any(f.severity == "error" for f in self.findings):
            return "fail"
        if any(f.severity == "warning" for f in self.findings):
            return "warn"
        return "pass"

    @property
    def exit_code(self) -> int:
        """0 clean, 2 any error (commands.EXIT_POLICY); usage stays 64 there."""
        return 2 if self.status == "fail" else 0

    def _ordered(self) -> list[DoctorFinding]:
        return sorted(self.findings, key=lambda f: (f.severity, f.code, f.loc))

    def as_dict(self) -> dict[str, object]:
        counts = {s: sum(1 for f in self.findings if f.severity == s) for s in sorted(SEVERITIES)}
        return {
            "doctor_report_version": DOCTOR_REPORT_VERSION,
            "target": {
                "path": self.target_path,
                "kind": self.target_kind,
                "digest": self.digest,
            },
            "summary": {
                "status": self.status,
                "errors": counts["error"],
                "warnings": counts["warning"],
                "infos": counts["info"],
            },
            "findings": [f.as_dict() for f in self._ordered()],
        }

    def render_text(self) -> str:
        lines = [f"{f.severity} {f.code} {f.loc}: {f.message}" for f in self._ordered()]
        summary = self.as_dict()["summary"]
        assert isinstance(summary, dict)
        lines.append(
            f"doctor: {summary['status']} {summary['errors']} errors "
            f"{summary['warnings']} warnings {summary['infos']} infos"
        )
        return "\n".join(lines) + "\n"


#: Every template records the client version and the date it was last verified
#: against, so a stale template is visible rather than silently wrong.
TEMPLATE_VERIFIED_ON = "2026-12-05"


@dataclass(frozen=True)
class SetupTemplate:
    client: str
    client_version: str
    verified_on: str
    contents: str
    next_steps: tuple[str, ...]

    def render(self, base_url: str) -> str:
        return self.contents.format(base_url=base_url)

    @property
    def provenance(self) -> str:
        return f"{self.client} {self.client_version} (verified {self.verified_on})"


def _claude_code() -> SetupTemplate:
    return SetupTemplate(
        client="claude-code",
        client_version="2.1.337",
        verified_on=TEMPLATE_VERIFIED_ON,
        contents=(
            "# Claude Code -> SabiRoute\n"
            "# Generated by `sabiroute setup claude-code`.\n"
            "# The auth token is read from the environment; this file never\n"
            "# contains a credential value.\n"
            "ANTHROPIC_BASE_URL={base_url}\n"
            "ANTHROPIC_AUTH_TOKEN=$SABIROUTE_API_KEY\n"
        ),
        next_steps=(
            "export SABIROUTE_API_KEY=<the key your operator issued>",
            "start SabiRoute with SABIROUTE_ANTHROPIC_MESSAGES_ENABLED=1",
            "re-run this command if the client version changes",
        ),
    )


def _codex() -> SetupTemplate:
    return SetupTemplate(
        client="codex",
        client_version="0.58.0",
        verified_on=TEMPLATE_VERIFIED_ON,
        contents=(
            "# Codex -> SabiRoute\n"
            "# Generated by `sabiroute setup codex`.\n"
            "# Codex requires the Responses protocol for custom providers, so\n"
            "# wire_api must be \"responses\".\n"
            "[model_providers.sabiroute]\n"
            "name = \"SabiRoute\"\n"
            "base_url = \"{base_url}\"\n"
            "wire_api = \"responses\"\n"
            "env_key = \"SABIROUTE_API_KEY\"\n"
        ),
        next_steps=(
            "export SABIROUTE_API_KEY=<the key your operator issued>",
            "start SabiRoute with SABIROUTE_OPENAI_RESPONSES_ENABLED=1",
            "re-run this command if the client version changes",
        ),
    )


TEMPLATES = {"claude-code": _claude_code, "codex": _codex}


class SetupError(Exception):
    """A setup request that cannot be satisfied."""


def build_setup(client: str, base_url: str) -> SetupTemplate:
    factory = TEMPLATES.get(client)
    if factory is None:
        raise SetupError(
            f"unknown client {client!r}; known clients: {', '.join(sorted(TEMPLATES))}"
        )
    return factory()


def setup_dry_run(client: str, base_url: str) -> str:
    """What `setup` prints without --write: config plus next steps."""
    template = build_setup(client, base_url)
    lines = [
        f"# {template.provenance}",
        template.render(base_url).rstrip(),
        "",
        "Next steps (nothing has been written):",
    ]
    lines += [f"  {step}" for step in template.next_steps]
    return "\n".join(lines) + "\n"


def setup_write(client: str, base_url: str, target: Path) -> dict[str, str]:
    """Write the template, backing up an existing file first.

    Returns a record of what happened so the CLI and its tests can assert on it
    rather than on stdout prose.
    """
    template = build_setup(client, base_url)
    rendered = template.render(base_url)

    # A template is a reference, never a credential. If the content ever grows a
    # literal key-shaped value, refuse rather than write it.
    if "sk-" in rendered:
        raise SetupError(
            "refusing to write: the template contains a credential-shaped value"
        )

    target.parent.mkdir(parents=True, exist_ok=True)
    backup = ""
    if target.exists():
        backup_path = target.with_suffix(target.suffix + ".bak")
        shutil.copy2(target, backup_path)
        backup = str(backup_path)

    target.write_text(rendered)
    return {"written": str(target), "backup": backup, "provenance": template.provenance}


# --- sabiroute config ------------------------------------------------------


def config_validate(
    path: Path,
    *,
    known_deployments: set[str] | None = None,
    config_aliases: set[str] | None = None,
    known_policies: set[str] | None = None,
) -> LoadedPolicy:
    return load_policy(
        path,
        known_deployments=known_deployments,
        config_aliases=config_aliases,
        known_policies=known_policies,
    )


def config_diff(
    path: Path,
    against: dict[str, str],
    *,
    known_deployments: set[str] | None = None,
    config_aliases: set[str] | None = None,
    known_policies: set[str] | None = None,
    base: dict[str, str] | None = None,
) -> tuple[LoadedPolicy, list[str]]:
    """Diff a policy file against a baseline, merging against config.yaml.

    Two different tables, deliberately: `against` is what the caller is
    comparing to (empty, or another file's route table), while `base` is
    config.yaml's alias-to-deployment table. Merging against `against` was
    wrong -- it is alias-to-policy, so every route looked like a deployment
    config.yaml did not declare.
    """
    loaded = load_policy(
        path,
        known_deployments=known_deployments,
        config_aliases=config_aliases,
        known_policies=known_policies,
    )
    if base is not None:
        policy_routing_table(loaded, base)
    return loaded, unified_diff(against, loaded.routing_table)


def config_apply(
    path: Path,
    *,
    write: bool,
    known_deployments: set[str] | None = None,
    config_aliases: set[str] | None = None,
    known_policies: set[str] | None = None,
    base: dict[str, str] | None = None,
) -> tuple[LoadedPolicy, tuple[str, Path | None]]:
    """Validate, and write only when asked.

    Default is check-only: without --write nothing on disk changes. The CLI
    prints the restart command rather than reloading, since live reload is a
    non-goal for this phase.
    """
    loaded = load_policy(
        path,
        known_deployments=known_deployments,
        config_aliases=config_aliases,
        known_policies=known_policies,
    )
    if base is not None:
        policy_routing_table(loaded, base)
    if not write:
        return loaded, ("checked", None)

    # Write where the loader actually reads, honoring SABIROUTE_POLICY_FILE, so
    # --write means what it says and a start picks up these exact bytes.
    from .config.loader import DEFAULT_CONFIG_PATH
    from .policy import configured_policy_path

    target = configured_policy_path(DEFAULT_CONFIG_PATH.parent / "policies.yaml")
    if target is None:
        return loaded, ("nowhere", None)
    if target.exists() and target.read_bytes() == Path(path).read_bytes():
        return loaded, ("present", target)

    target.parent.mkdir(parents=True, exist_ok=True)
    # Atomic: a half-written policy file would refuse the next start.
    staging = target.with_suffix(target.suffix + ".tmp")
    staging.write_bytes(Path(path).read_bytes())
    staging.replace(target)
    return loaded, ("written", target)

TEMPLATE_DATE = date(2026, 12, 5)

MESSAGES_FLAG = "SABIROUTE_ANTHROPIC_MESSAGES_ENABLED"
RESPONSES_FLAG = "SABIROUTE_OPENAI_RESPONSES_ENABLED"


@dataclass(frozen=True)
class ClientTemplate:
    """One client's configuration, rendered from a base URL."""

    key: str
    title: str
    #: Environment the client must point at SabiRoute, and what it must be set to.
    server_env: tuple[tuple[str, str], ...]
    #: How the client is expected to be configured. Never a fact beyond the date.
    caveat: str
    #: Template body; ``{base_url}`` and ``{flag}`` are substituted.
    body: str

    def render(self, base_url: str, flag: str) -> str:
        return self.body.format(base_url=base_url.rstrip("/"), flag=flag)


CLIENTS: dict[str, ClientTemplate] = {
    "claude-code": ClientTemplate(
        key="claude-code",
        title="Claude Code (Anthropic Messages protocol)",
        server_env=((MESSAGES_FLAG, "1"),),
        caveat=(
            "Template written 2026-12-05 from the protocol documentation. "
            "Not run against a Claude Code binary."
        ),
        body="""\
# Claude Code -> SabiRoute
# Set these in the shell that starts `claude`, or in your shell profile.
# The key stays in your environment; this file never contains it.
export ANTHROPIC_BASE_URL="{base_url}"
export ANTHROPIC_AUTH_TOKEN="<your SabiRoute API key>"

# SabiRoute must serve the Messages route; it is off by default:
#   {flag}=1
""",
    ),
    "codex": ClientTemplate(
        key="codex",
        title="Codex (OpenAI Responses protocol)",
        server_env=((RESPONSES_FLAG, "1"),),
        caveat=(
            "Template written 2026-12-05. Codex's WireApi enum has one variant, "
            'Responses; wire_api = "chat" is a hard parse error. Not run '
            "against a Codex binary."
        ),
        body="""\
# Codex -> SabiRoute. Append to ~/.codex/config.toml

[model_providers.sabiroute]
name = "SabiRoute"
base_url = "{base_url}/v1"
wire_api = "responses"
# The key is read from the environment variable named here, never written
# into this file.
env_key = "SABIROUTE_API_KEY"

# SabiRoute must serve the Responses route; it is off by default:
#   {flag}=1
""",
    ),
}

def render(key: str, base_url: str) -> str:
    """The full output for one client: header, server flags, template, caveat."""
    template = CLIENTS.get(key)
    if template is None:
        raise SetupError(
            f"Unknown client {key!r}; known clients: " + ", ".join(sorted(CLIENTS))
        )

    flag = template.server_env[0][0] if template.server_env else ""
    lines = [
        f"# {template.title}",
        f"# SabiRoute setup template, {TEMPLATE_DATE.isoformat()}",
        f"# {template.caveat}",
    ]
    if template.server_env:
        lines.append("# SabiRoute-side settings:")
        lines.extend(f"#   {name}={value}" for name, value in template.server_env)
    lines.append("")
    return "\n".join(lines) + template.render(base_url, flag)


def write_template(key: str, base_url: str, path: Path) -> tuple[Path | None, Path]:
    """Write the template to ``path``, backing up an existing file first.

    Returns ``(backup_path_or_None, written_path)``. The backup is a byte copy
    beside the original with a ``.bak`` suffix; a second write would overwrite
    the first backup, so an existing ``.bak`` stops the write instead. Losing
    somebody's config to a silent second backup is worse than stopping.
    """
    if path.is_dir():
        raise SetupError(f"{path} is a directory; pass a file path to write")

    backup: Path | None = None
    if path.exists():
        backup = path.with_name(path.name + ".bak")
        if backup.exists():
            raise SetupError(
                f"{backup} already exists from an earlier write; move it aside first"
            )
        shutil.copy2(path, backup)

    rendered = render(key, base_url)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(rendered, encoding="utf-8")
    return backup, path

USAGE = """Usage: sabiroute setup <client> [--base-url URL] [--write PATH]

Print a client configuration that points at SabiRoute. Dry run by default:
nothing is written and no key is ever read or printed.

Clients: {clients}

Options:
  --base-url URL   The SabiRoute address the client will call.
                   Default: http://localhost:8000
  --write PATH     Write the template to PATH. An existing file is copied to
                   PATH.bak first; a second write refuses rather than
                   overwriting that backup.
"""


def run_setup(argv: Sequence[str]) -> int:
    """Run ``sabiroute setup``. Returns a process exit code."""
    args = list(argv)
    if not args or args[0] in ("-h", "--help"):
        if not args:
            print(USAGE.format(clients=", ".join(sorted(CLIENTS))), file=sys.stderr)
            return 2
        print(USAGE.format(clients=", ".join(sorted(CLIENTS))))
        return 0

    key = args[0]
    base_url = "http://localhost:8000"
    write_path: Path | None = None

    rest = args[1:]
    while rest:
        token = rest.pop(0)
        if token == "--base-url":
            if not rest:
                print("--base-url needs a value", file=sys.stderr)
                return 2
            base_url = rest.pop(0)
        elif token == "--write":
            if not rest:
                print("--write needs a path", file=sys.stderr)
                return 2
            write_path = Path(rest.pop(0))
        else:
            print(f"Unknown option {token!r}\n", file=sys.stderr)
            print(USAGE.format(clients=", ".join(sorted(CLIENTS))), file=sys.stderr)
            return 2

    try:
        if write_path is None:
            print(render(key, base_url))
            return 0
        backup, written = write_template(key, base_url, write_path)
    except SetupError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    print(f"wrote {written}")
    if backup is not None:
        print(f"backed up the previous file to {backup}")
    print("No key was written. The template names the environment variable to set.")
    return 0

__all__ = [
    "CLIENTS",
    "DOCTOR_REPORT_VERSION",
    "DoctorFinding",
    "DoctorReport",
    "SEVERITIES",
    "SEVERITY_BY_CODE",
    "SOURCE_FORMAT_MATRIX",
    "severity_for",
    "ClientTemplate",
    "MESSAGES_FLAG",
    "RESPONSES_FLAG",
    "SetupError",
    "SetupTemplate",
    "TEMPLATE_DATE",
    "TEMPLATES",
    "TEMPLATE_VERIFIED_ON",
    "USAGE",
    "build_setup",
    "config_apply",
    "config_diff",
    "config_validate",
    "render",
    "run_setup",
    "setup_dry_run",
    "setup_write",
    "write_template",
]
