"""The format-1 harness manifest as typed, read-only data (FS-007 H0).

The constants here are the vocabulary of the specification
(``HARNESS_MANIFEST_SPEC_v1.md``). The validator in ``validator.py`` is the
rule engine; :class:`HarnessManifest` is the parsed shape handed to callers,
and it refuses to exist unless the mapping already passed validation.

Everything is frozen and tuple-valued: a validated manifest is a value, not a
mutable config object, because a seat's manifest is compared by sha256 and
must not drift after the fact.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

# What a harness speaks to the gateway. Not the gateway's own route names.
PROTOCOLS: frozenset[str] = frozenset(
    {"openai_chat", "anthropic_messages", "openai_responses"}
)

# Stable order for schema enums and human-facing lists.
PROTOCOL_KINDS: tuple[str, ...] = (
    "openai_chat",
    "anthropic_messages",
    "openai_responses",
)

# The only template variables the spec allows. ``seat.key`` is additionally
# restricted to environment-variable values (``connect.env``, ``launch.env``)
# and is refused anywhere else: never argv, never a rendered file.
TEMPLATE_VARIABLES: frozenset[str] = frozenset(
    {
        "gateway.base_url",
        "gateway.openai_base_url",
        "seat.key",
        "seat.id",
        "seat.name",
        "seat.home",
        "seat.cwd",
        "seat.model",
    }
)

TEMPLATE_VARIABLE = re.compile(r"\{\{\s*([a-zA-Z_.]+)\s*\}\}")
MANIFEST_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
ENVIRONMENT_NAME = re.compile(r"^[A-Z_][A-Z0-9_]*$")

# Interpreters that would turn a declarative argv list into a script.
SHELLS: frozenset[str] = frozenset(
    {
        "sh",
        "bash",
        "zsh",
        "dash",
        "fish",
        "ksh",
        "csh",
        "tcsh",
        "cmd",
        "cmd.exe",
        "powershell",
        "pwsh",
        "wsl",
        "busybox",
    }
)

# Permission modes that mean "no guardrail". A manifest may not default to one.
FULL_ACCESS_MODES: frozenset[str] = frozenset(
    {"full", "full_access", "yolo", "danger", "bypass", "unrestricted"}
)

FILE_MODES: tuple[str, ...] = ("0600", "0644")
DEFAULT_FILE_MODE = "0600"

CONNECT_MODEL_METHODS: tuple[str, ...] = ("env", "flag", "config_file", "none")
READY_KINDS: tuple[str, ...] = ("process", "stdout_regex", "none")
GUIDANCE_MODES: tuple[str, ...] = ("none", "managed_block")
VERIFICATION_STATUSES: tuple[str, ...] = ("tested", "untested")
# ADR-005 (phase 47): declared isolation levels, weakest first.
ISOLATION_LEVELS: tuple[str, ...] = ("none", "process", "sandbox", "container", "vm")
DEFAULT_ISOLATION = "none"

# Every top-level field the format defines. Anything else is an error, so a
# typo or a smuggled behaviour fails loudly instead of being ignored.
TOP_LEVEL_FIELDS: frozenset[str] = frozenset(
    {
        "format",
        "id",
        "name",
        "maintainer",
        "homepage",
        "verified_against",
        "install",
        "protocols",
        "requires",
        "connect",
        "launch",
        "ready",
        "permissions",
        "guidance",
        "resume",
        "on_budget_exhausted",
        "limits",
        "isolation",
        "conformance",
        "routing",
    }
)

VERIFIED_AGAINST_FIELDS: frozenset[str] = frozenset(
    {"status", "date", "harness_version", "protocols_tested"}
)
# R-2b: how a conformance run drives this harness. Optional; a manifest
# without it keeps the OpenCode-shaped defaults the H4 runner shipped with.
CONFORMANCE_FIELDS: frozenset[str] = frozenset(
    {
        "config_path",
        "extra_env",
        "completion_event",
        "stream_required",
        "virtual_model",
    }
)
INSTALL_FIELDS: frozenset[str] = frozenset({"detect"})
REQUIRES_FIELDS: frozenset[str] = frozenset(
    {"tools", "streaming", "vision", "min_context_tokens"}
)
CONNECT_FIELDS: frozenset[str] = frozenset({"env", "files", "model"})
CONNECT_FILE_FIELDS: frozenset[str] = frozenset({"path", "mode", "template"})
CONNECT_MODEL_FIELDS: frozenset[str] = frozenset({"method"})
LAUNCH_FIELDS: frozenset[str] = frozenset({"argv", "cwd", "env", "prompt_argv"})
RESUME_FIELDS: frozenset[str] = frozenset({"kind", "harness_version", "protocols_tested"})


def template_variables(text: str) -> list[str]:
    """Return every ``{{variable}}`` name in ``text``, in order, repeats kept."""

    if not isinstance(text, str):
        return []
    return TEMPLATE_VARIABLE.findall(text)


def argv_problems(path: str, argv: object, *, entry_point: bool = True) -> list[str]:
    """Return every problem with a declarative argv list.

    Shared by ``launch.argv``, ``install.detect`` and every
    ``permissions.modes.<name>.argv_append`` so the three cannot drift apart.
    ``entry_point`` is true for lists whose first item is the program being
    started (where a shell is refused and a relative path such as ``./x`` is
    refused); appended flags are validated with it false.
    """

    problems: list[str] = []
    if not isinstance(argv, list) or not argv:
        return [
            f"{path}: must be a non-empty list of non-empty strings (no shell strings)"
        ]
    if not all(isinstance(item, str) and item for item in argv):
        return [
            f"{path}: must be a non-empty list of non-empty strings (no shell strings)"
        ]
    first = argv[0]
    if entry_point:
        basename = first.replace("\\", "/").rsplit("/", 1)[-1].lower()
        if basename in SHELLS:
            problems.append(f"{path}: shell wrapper '{first}' is not allowed")
        if "/" in first and not first.startswith("/") and not first.startswith("~"):
            problems.append(
                f"{path}: argv[0] must be a bare command name or an absolute path"
            )
    for argument in argv:
        for name in template_variables(argument):
            if name not in TEMPLATE_VARIABLES:
                problems.append(f"{path}: unknown template variable '{name}'")
            if name == "seat.key":
                problems.append(f"{path}: seat.key must never appear in argv")
    return problems


def parse_argv(path: str, argv: object, *, entry_point: bool = True) -> tuple[str, ...]:
    """Return ``argv`` as a tuple, or raise if any argv rule is violated.

    The validator reports problems; this raises on the first rule violation so
    a typed manifest can never hold an invalid argv list.
    """

    from .errors import ManifestValidationError

    problems = argv_problems(path, argv, entry_point=entry_point)
    if problems:
        raise ManifestValidationError(problems)
    assert isinstance(argv, list)
    return tuple(argv)


@dataclass(frozen=True)
class VerifiedAgainst:
    """Honest provenance: what was actually run, or that nothing was."""

    status: str
    date: str
    harness_version: str | None = None
    protocols_tested: tuple[str, ...] = ()

    @property
    def is_tested(self) -> bool:
        return self.status == "tested"


@dataclass(frozen=True)
class Requirements:
    """Capability preconditions compared against the virtual model's evidence."""

    tools: bool = False
    streaming: bool = False
    vision: bool = False
    min_context_tokens: int | None = None


@dataclass(frozen=True)
class ConnectFile:
    """One file rendered into the seat home. Data only; never a script."""

    path: str
    template: str = ""
    mode: str = DEFAULT_FILE_MODE


@dataclass(frozen=True)
class PermissionMode:
    """A named least-privilege profile; ``argv_append`` only adds flags."""

    name: str
    argv_append: tuple[str, ...] = ()


@dataclass(frozen=True)
class ConformanceProfile:
    """R-2b: how the conformance runner drives one harness.

    ``config_path`` is relative to the seat home and names the file the
    renderer wrote. ``extra_env`` is merged into the child environment for the
    run only. ``completion_event`` is the JSON event type that proves the
    streamed stub reply reached the harness. ``stream_required`` keeps the
    H4 assertion that the harness asked for a stream.
    """

    config_path: str | None = None
    extra_env: Mapping[str, str] = field(default_factory=dict)
    completion_event: str | None = None
    virtual_model: str | None = None
    stream_required: bool = True


def _conformance_profile(raw: object) -> ConformanceProfile | None:
    """Build the optional conformance profile; validation already ran."""

    if not isinstance(raw, dict):
        return None
    extra = raw.get("extra_env")
    return ConformanceProfile(
        config_path=raw.get("config_path"),
        extra_env=dict(extra) if isinstance(extra, dict) else {},
        completion_event=raw.get("completion_event"),
        stream_required=bool(raw.get("stream_required", True)),
        virtual_model=raw.get("virtual_model"),
    )


@dataclass(frozen=True)
class HarnessManifest:
    """A validated format-1 manifest.

    Construct through :meth:`from_mapping`, which validates first. The fields
    mirror the specification table one-for-one so a reviewer can diff this
    dataclass against the spec without reading the validator.
    """

    format: int
    id: str
    name: str
    maintainer: str
    verified_against: VerifiedAgainst
    protocols: tuple[str, ...]
    connect_env: Mapping[str, str]
    launch_argv: tuple[str, ...]
    permissions_default: str
    permission_modes: tuple[PermissionMode, ...]
    homepage: str | None = None
    install_detect: tuple[str, ...] | None = None
    requires: Requirements = field(default_factory=Requirements)
    connect_files: tuple[ConnectFile, ...] = ()
    connect_model_method: str | None = None
    launch_cwd: str | None = None
    launch_env: Mapping[str, str] = field(default_factory=dict)
    #: Headless launch: the flags that put this harness into one-shot mode,
    #: after which the prompt is appended as a single argument. Empty means
    #: the harness has no declared headless form, so ``--message`` is refused.
    launch_prompt_argv: tuple[str, ...] = ()
    ready_kind: str | None = None
    guidance_mode: str = "none"
    resume: Mapping[str, Any] | None = None
    on_budget_exhausted: str | None = None
    limits: tuple[str, ...] = ()
    #: ADR-005: declared isolation, default ``none`` stated explicitly.
    isolation: str = DEFAULT_ISOLATION
    #: SC-T8-01: declared per-seat routing/budget block (raw mapping;
    #: interpreted by harness.seat_routing.parse_routing).
    routing: dict[str, object] = field(default_factory=dict)
    #: R-2b: how a conformance run drives this harness; ``None`` keeps the
    #: OpenCode-shaped defaults the H4 runner shipped with.
    conformance: ConformanceProfile | None = None
    source_path: str | None = None
    sha256: str | None = None

    @classmethod
    def from_mapping(
        cls,
        document: object,
        *,
        source_path: str | None = None,
        sha256: str | None = None,
    ) -> HarnessManifest:
        """Validate ``document`` and build the typed manifest.

        Raises :class:`ManifestValidationError` listing every violation.
        """

        # Imported here so ``validator`` can import the constants above
        # without a cycle at module import time.
        from .validator import validate_manifest

        errors = validate_manifest(document)
        if errors:
            from .errors import ManifestValidationError

            raise ManifestValidationError(
                errors, path=source_path, sha256=sha256
            )
        assert isinstance(document, dict)
        return cls._build(document, source_path=source_path, sha256=sha256)

    @classmethod
    def _build(
        cls,
        document: dict[str, Any],
        *,
        source_path: str | None,
        sha256: str | None,
    ) -> HarnessManifest:
        verified = document["verified_against"]
        connect = document["connect"]
        launch = document["launch"]
        permissions = document["permissions"]
        requires = document.get("requires") or {}

        modes = tuple(
            PermissionMode(
                name=name,
                argv_append=tuple(mode.get("argv_append") or ()),
            )
            for name, mode in permissions["modes"].items()
        )
        files = tuple(
            ConnectFile(
                path=entry["path"],
                template=entry.get("template", ""),
                mode=str(entry.get("mode", DEFAULT_FILE_MODE)),
            )
            for entry in (connect.get("files") or ())
        )
        install = document.get("install") or {}
        ready = document.get("ready") or {}
        guidance = document.get("guidance") or {}

        return cls(
            format=document["format"],
            id=document["id"],
            name=document["name"],
            maintainer=document["maintainer"],
            verified_against=VerifiedAgainst(
                status=verified["status"],
                date=str(verified["date"]),
                harness_version=verified.get("harness_version"),
                protocols_tested=tuple(verified.get("protocols_tested") or ()),
            ),
            protocols=tuple(document["protocols"]),
            connect_env=dict(connect.get("env") or {}),
            launch_argv=tuple(launch["argv"]),
            permissions_default=permissions["default"],
            permission_modes=modes,
            homepage=document.get("homepage"),
            install_detect=(
                tuple(install["detect"]) if install.get("detect") is not None else None
            ),
            requires=Requirements(
                tools=bool(requires.get("tools", False)),
                streaming=bool(requires.get("streaming", False)),
                vision=bool(requires.get("vision", False)),
                min_context_tokens=requires.get("min_context_tokens"),
            ),
            connect_files=files,
            connect_model_method=(connect.get("model") or {}).get("method"),
            launch_cwd=launch.get("cwd"),
            launch_env=dict(launch.get("env") or {}),
            launch_prompt_argv=tuple(launch.get("prompt_argv") or ()),
            ready_kind=ready.get("kind"),
            guidance_mode=guidance.get("mode", "none"),
            resume=document.get("resume"),
            on_budget_exhausted=document.get("on_budget_exhausted"),
            limits=tuple(document.get("limits") or ()),
            isolation=str(document.get("isolation") or DEFAULT_ISOLATION),
            routing=dict(document.get("routing") or {}),
            conformance=_conformance_profile(document.get("conformance")),
            source_path=source_path,
            sha256=sha256,
        )

    def mode(self, name: str) -> PermissionMode | None:
        """Return the named permission mode, or ``None`` if it is not declared."""

        for mode in self.permission_modes:
            if mode.name == name:
                return mode
        return None

    def env_variables(self) -> Mapping[str, str]:
        """The seat environment this manifest asks for (connect + launch)."""

        merged: dict[str, str] = dict(self.launch_env)
        merged.update(self.connect_env)
        return merged
