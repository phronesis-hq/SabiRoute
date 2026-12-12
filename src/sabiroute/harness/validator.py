"""Rule engine for harness manifest format 1 (FS-007 H0).

Every rule the doc-side reference validator
(``docs/planning/harness-plane/tools/validate_manifest.py``, 19 tests) enforces
is enforced here, with the same user-facing wording so the same fixtures read
the same way. The additional refusals listed in :data:`EXTRA_RULES` come
straight from the specification's principles and field table; they are
deliberately few, and each one is named so a reviewer can tell the two sets
apart.

This is the load-time gate, not a security boundary on its own: the spec says
the runtime must *also* refuse symlinks that leave the seat home and create
files with the declared mode (H1). What is checkable from data is checked
here, once, before anything is rendered or launched.

Argument order is always ``validate``-then-``narrow``: the function never
trusts a value it has not type-checked first, so a hostile manifest cannot
turn a rule into a traceback.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from .model import (
    CONFORMANCE_FIELDS,
    CONNECT_FIELDS,
    CONNECT_FILE_FIELDS,
    CONNECT_MODEL_FIELDS,
    CONNECT_MODEL_METHODS,
    DEFAULT_FILE_MODE,
    ENVIRONMENT_NAME,
    FILE_MODES,
    FULL_ACCESS_MODES,
    GUIDANCE_MODES,
    INSTALL_FIELDS,
    ISOLATION_LEVELS,
    LAUNCH_FIELDS,
    MANIFEST_ID,
    PROTOCOLS,
    READY_KINDS,
    REQUIRES_FIELDS,
    RESUME_FIELDS,
    TEMPLATE_VARIABLES,
    TOP_LEVEL_FIELDS,
    VERIFICATION_STATUSES,
    VERIFIED_AGAINST_FIELDS,
    argv_problems,
    template_variables,
)

#: Refusals that the reference validator does **not** make, taken from the
#: specification itself. Reported in ``PHASE29-2026-12-05.md``.
#:
#: 1. ``format`` must be the integer ``1``; the reference accepts ``True``
#:    because ``True == 1`` in Python.
#: 2. ``homepage`` must be an http(s) URL when present (spec field table).
#: 3. ``verified_against`` refuses unknown keys (principle 4), and ``date``
#:    must be an ISO ``YYYY-MM-DD`` string when it is a string.
#: 4. ``protocols_tested`` must be a non-empty subset of the declared
#:    ``protocols`` and of the known protocol names.
#: 5. ``requires.tools``/``streaming``/``vision`` must be real booleans.
#: 6. ``install``, ``connect.files[]``, ``connect.model`` and ``resume``
#:    refuse unknown keys (principle 4).
#: 7. ``connect.files`` and ``permissions.modes.*.argv_append`` must be lists;
#:    the reference iterates a string character-by-character and accepts it.
#: 8. ``resume`` may only be declared on a ``tested`` manifest (spec: "Declared
#:    only if resume is verified").
#: 9. ``launch.cwd`` and ``on_budget_exhausted`` must be strings when present.
EXTRA_RULES: tuple[str, ...] = (
    "format must be the integer 1, not True",
    "homepage must be an http(s) URL",
    "verified_against refuses unknown keys and a non-ISO date",
    "protocols_tested must be a non-empty subset of protocols",
    "requires.tools/streaming/vision must be booleans",
    "install/connect.files/connect.model/resume refuse unknown keys",
    "connect.files and permissions.modes.*.argv_append must be lists",
    "resume requires verified_against.status == tested",
    "launch.cwd and on_budget_exhausted must be strings",
)

_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_URL = re.compile(r"^https?://", re.IGNORECASE)


def _check_argv(
    path: str, argv: object, errors: list[str], *, entry_point: bool = True
) -> None:
    """Append every argv-list problem at ``path`` to ``errors``."""

    errors.extend(argv_problems(path, argv, entry_point=entry_point))


def _check_env(
    path: str, env: object, errors: list[str], *, allow_seat_key: bool = True
) -> None:
    """Check one environment mapping.

    ``allow_seat_key`` is true only where the spec permits the seat key to
    appear, which is an environment value. The reference validator always
    passes true; the parameter exists so a future caller cannot accidentally
    reuse this for a file template.
    """

    if not isinstance(env, Mapping):
        errors.append(f"{path}: must be a mapping")
        return
    for raw_name, value in env.items():
        name = str(raw_name)
        if not ENVIRONMENT_NAME.match(name):
            errors.append(f"{path}.{name}: invalid environment variable name")
        if not isinstance(value, str):
            errors.append(f"{path}.{name}: value must be a string")
            continue
        for variable in template_variables(value):
            if variable not in TEMPLATE_VARIABLES:
                errors.append(f"{path}.{name}: unknown template variable '{variable}'")
            if variable == "seat.key" and not allow_seat_key:
                errors.append(f"{path}.{name}: seat.key not allowed here")


def _check_unknown_keys(
    path: str, mapping: Mapping[str, Any], allowed: frozenset[str], errors: list[str]
) -> None:
    for key in mapping:
        if key not in allowed:
            errors.append(f"{path}.{key}: unknown field")


def _check_verified_against(value: object, errors: list[str]) -> None:
    if not isinstance(value, Mapping):
        errors.append("verified_against is required")
        return
    _check_unknown_keys("verified_against", value, VERIFIED_AGAINST_FIELDS, errors)
    status = value.get("status")
    if status not in VERIFICATION_STATUSES:
        errors.append("verified_against.status must be tested or untested")
    date = value.get("date")
    if date is None or not (
        isinstance(date, str) or hasattr(date, "isoformat")
    ):
        errors.append("verified_against.date is required")
    elif isinstance(date, str) and not _ISO_DATE.match(date):
        errors.append(
            "verified_against.date must be an ISO date (YYYY-MM-DD)"
        )
    if status == "tested":
        version = value.get("harness_version")
        if not version or str(version).lower() == "unknown":
            errors.append("status tested requires a concrete harness_version")
        if not value.get("protocols_tested"):
            errors.append("status tested requires protocols_tested")


def _check_protocols(document: Mapping[str, Any], errors: list[str]) -> None:
    protocols = document.get("protocols")
    if (
        not isinstance(protocols, list)
        or not protocols
        or not set(protocols) <= PROTOCOLS
    ):
        errors.append(
            f"protocols must be a non-empty subset of {sorted(PROTOCOLS)}"
        )


def _check_verified_protocols(document: Mapping[str, Any], errors: list[str]) -> None:
    """Extra rule 4: what was tested must be a subset of what is declared."""

    verified = document.get("verified_against")
    if not isinstance(verified, Mapping):
        return
    tested = verified.get("protocols_tested")
    if tested is None:
        return
    if not isinstance(tested, list) or not tested:
        errors.append(
            "verified_against.protocols_tested must be a non-empty list when present"
        )
        return
    if not set(tested) <= PROTOCOLS:
        errors.append(
            "verified_against.protocols_tested must name known protocols "
            f"{sorted(PROTOCOLS)}"
        )
    declared = document.get("protocols")
    if isinstance(declared, list) and not set(tested) <= set(declared):
        errors.append(
            "verified_against.protocols_tested must be a subset of protocols"
        )


def _check_install(document: Mapping[str, Any], errors: list[str]) -> None:
    install = document.get("install")
    if install is None:
        return
    if not isinstance(install, Mapping):
        errors.append("install must be a mapping")
        return
    _check_unknown_keys("install", install, INSTALL_FIELDS, errors)
    if "detect" in install:
        _check_argv("install.detect", install["detect"], errors)


def _check_requires(document: Mapping[str, Any], errors: list[str]) -> None:
    requires = document.get("requires", {})
    if not isinstance(requires, Mapping):
        errors.append("requires must be a mapping")
        return
    _check_unknown_keys("requires", requires, REQUIRES_FIELDS, errors)
    for flag in ("tools", "streaming", "vision"):
        if flag in requires and not isinstance(requires[flag], bool):
            errors.append(f"requires.{flag} must be true or false")
    if "min_context_tokens" in requires:
        tokens = requires["min_context_tokens"]
        if not isinstance(tokens, int) or isinstance(tokens, bool) or tokens <= 0:
            errors.append("requires.min_context_tokens must be a positive integer")


def _check_connect_files(files: object, errors: list[str]) -> None:
    if files is None:
        return
    if not isinstance(files, list):
        errors.append("connect.files must be a list")
        return
    for index, entry in enumerate(files):
        path = entry.get("path") if isinstance(entry, Mapping) else None
        if not isinstance(path, str) or not path:
            errors.append(f"connect.files[{index}].path is required")
            continue
        _check_unknown_keys(f"connect.files[{index}]", entry, CONNECT_FILE_FIELDS, errors)
        normalized = path.replace("\\", "/")
        if (
            path.startswith("/")
            or path.startswith("~")
            or ".." in normalized.split("/")
            or re.match(r"^[A-Za-z]:", path)
        ):
            errors.append(
                f"connect.files[{index}].path must be relative to the seat home "
                f"and contain no '..' (got '{path}')"
            )
        if str(entry.get("mode", DEFAULT_FILE_MODE)) not in FILE_MODES:
            errors.append(
                f"connect.files[{index}].mode must be {' or '.join(FILE_MODES)}"
            )
        for variable in template_variables(entry.get("template", "")):
            if variable not in TEMPLATE_VARIABLES:
                errors.append(
                    f"connect.files[{index}].template: unknown template variable "
                    f"'{variable}'"
                )
            if variable == "seat.key":
                errors.append(
                    f"connect.files[{index}].template: seat.key must not be written "
                    "to files; reference an environment variable instead"
                )


def _check_connect(document: Mapping[str, Any], errors: list[str]) -> None:
    connect = document.get("connect")
    if not isinstance(connect, Mapping):
        errors.append("connect is required")
        return
    _check_unknown_keys("connect", connect, CONNECT_FIELDS, errors)
    _check_env("connect.env", connect.get("env", {}), errors)
    _check_connect_files(connect.get("files"), errors)
    model = connect.get("model")
    if model is not None:
        if not isinstance(model, Mapping) or model.get("method") not in (
            CONNECT_MODEL_METHODS
        ):
            errors.append(
                "connect.model.method must be "
                + ", ".join(CONNECT_MODEL_METHODS[:-1])
                + f" or {CONNECT_MODEL_METHODS[-1]}"
            )
        else:
            _check_unknown_keys("connect.model", model, CONNECT_MODEL_FIELDS, errors)


def _check_launch(document: Mapping[str, Any], errors: list[str]) -> None:
    launch = document.get("launch")
    if not isinstance(launch, Mapping):
        errors.append("launch is required")
        return
    _check_unknown_keys("launch", launch, LAUNCH_FIELDS, errors)
    _check_argv("launch.argv", launch.get("argv"), errors)
    if "prompt_argv" in launch:
        # Appended flags, not an entry point: no shell check on the first
        # item, but every item still refuses seat.key and unknown variables.
        prompt_argv = launch["prompt_argv"]
        if not isinstance(prompt_argv, list) or not prompt_argv:
            errors.append(
                "launch.prompt_argv must be a non-empty list of non-empty strings"
            )
        else:
            _check_argv(
                "launch.prompt_argv",
                ["x"] + prompt_argv,
                errors,
                entry_point=False,
            )
    if "cwd" in launch and not isinstance(launch["cwd"], str):
        errors.append("launch.cwd must be a string")
    _check_env("launch.env", launch.get("env", {}), errors)


def _check_permissions(document: Mapping[str, Any], errors: list[str]) -> None:
    permissions = document.get("permissions")
    if (
        not isinstance(permissions, Mapping)
        or "default" not in permissions
        or not isinstance(permissions.get("modes"), Mapping)
        or not permissions["modes"]
        or permissions["default"] not in permissions["modes"]
    ):
        errors.append("permissions.default must name an entry in permissions.modes")
        return
    for name, mode in permissions["modes"].items():
        if not isinstance(mode, Mapping):
            errors.append(f"permissions.modes.{name} must be a mapping")
            continue
        if "argv_append" in mode:
            appended = mode["argv_append"]
            if not isinstance(appended, list):
                errors.append(f"permissions.modes.{name}.argv_append must be a list")
                continue
            # Appended flags are not an entry point: no shell check on the
            # first item, but every item still refuses seat.key and unknown
            # template variables.
            _check_argv(
                f"permissions.modes.{name}.argv_append",
                ["x"] + appended,
                errors,
                entry_point=False,
            )
    if str(permissions["default"]).lower() in FULL_ACCESS_MODES:
        errors.append(
            "permissions.default must be a least-privilege mode, not full access"
        )


def _check_ready(document: Mapping[str, Any], errors: list[str]) -> None:
    ready = document.get("ready")
    if ready is None:
        return
    if not isinstance(ready, Mapping) or ready.get("kind") not in READY_KINDS:
        errors.append(
            "ready.kind must be "
            + ", ".join(READY_KINDS[:-1])
            + f" or {READY_KINDS[-1]}"
        )


def _check_guidance(document: Mapping[str, Any], errors: list[str]) -> None:
    guidance = document.get("guidance")
    if guidance is None:
        return
    if not isinstance(guidance, Mapping) or guidance.get("mode", "none") not in (
        GUIDANCE_MODES
    ):
        errors.append("guidance.mode must be " + " or ".join(GUIDANCE_MODES))


def _check_resume(document: Mapping[str, Any], errors: list[str]) -> None:
    resume = document.get("resume")
    if resume is None:
        return
    if not isinstance(resume, Mapping):
        errors.append("resume must be a mapping")
        return
    _check_unknown_keys("resume", resume, RESUME_FIELDS, errors)
    verified = document.get("verified_against")
    status = verified.get("status") if isinstance(verified, Mapping) else None
    if status != "tested":
        errors.append("resume may only be declared when verified_against.status is tested")


def _check_limits(document: Mapping[str, Any], errors: list[str]) -> None:
    limits = document.get("limits")
    if limits is None:
        return
    if not isinstance(limits, list) or not all(
        isinstance(entry, str) for entry in limits
    ):
        errors.append("limits must be a list of strings")


def _check_isolation(document: Mapping[str, Any], errors: list[str]) -> None:
    """ADR-005: ``isolation`` is a closed set; absent means ``none``."""

    value = document.get("isolation")
    if value is None:
        return
    if not isinstance(value, str) or value not in ISOLATION_LEVELS:
        errors.append("isolation must be one of " + ", ".join(ISOLATION_LEVELS))


def _check_routing(document: Mapping[str, Any], errors: list[str]) -> None:
    """SC-T8-01: optional per-seat routing block; budgets must be positive."""
    value = document.get("routing")
    if value is None:
        return
    if not isinstance(value, Mapping):
        errors.append("routing must be an object")
        return
    for key in ("preferred_route", "virtual_model"):
        if key in value and not isinstance(value[key], str):
            errors.append(f"routing.{key} must be a string")
    if "fallback_routes" in value:
        fb = value["fallback_routes"]
        if not isinstance(fb, list) or not all(isinstance(x, str) for x in fb):
            errors.append("routing.fallback_routes must be a list of strings")
    if "budget_usd" in value:
        b = value["budget_usd"]
        if isinstance(b, bool) or not isinstance(b, (int, float)) or b <= 0:
            errors.append("routing.budget_usd must be a positive number")
    if "budget_tokens" in value:
        b = value["budget_tokens"]
        if isinstance(b, bool) or not isinstance(b, int) or b < 1:
            errors.append("routing.budget_tokens must be a positive integer")


def _check_conformance(document: Mapping[str, Any], errors: list[str]) -> None:
    """R-2b: the optional conformance block is a closed set of typed fields."""

    value = document.get("conformance")
    if value is None:
        return
    if not isinstance(value, dict):
        errors.append("conformance must be a mapping")
        return
    _check_unknown_keys("conformance", value, CONFORMANCE_FIELDS, errors)
    config_path = value.get("config_path")
    if config_path is not None and (
        not isinstance(config_path, str) or not config_path.strip()
    ):
        errors.append("conformance.config_path must be a non-empty string")
    elif isinstance(config_path, str) and (
        config_path.startswith("/") or ".." in config_path.split("/")
    ):
        errors.append("conformance.config_path must be relative to the seat home")
    extra_env = value.get("extra_env")
    if extra_env is not None:
        if not isinstance(extra_env, dict):
            errors.append("conformance.extra_env must be a mapping")
        else:
            for key, item in extra_env.items():
                if not isinstance(key, str) or not key.strip():
                    errors.append("conformance.extra_env keys must be non-empty")
                if not isinstance(item, str):
                    errors.append(
                        f"conformance.extra_env[{key!r}] must be a string"
                    )
    event = value.get("completion_event")
    if event is not None and (not isinstance(event, str) or not event.strip()):
        errors.append("conformance.completion_event must be a non-empty string")
    stream = value.get("stream_required")
    if stream is not None and not isinstance(stream, bool):
        errors.append("conformance.stream_required must be a boolean")
    model = value.get("virtual_model")
    if model is not None and (not isinstance(model, str) or not model.strip()):
        errors.append("conformance.virtual_model must be a non-empty string")


def _check_scalars(document: Mapping[str, Any], errors: list[str]) -> None:
    fmt = document.get("format")
    if isinstance(fmt, bool) or not isinstance(fmt, int) or fmt != 1:
        errors.append("format must be 1")
    identifier = document.get("id")
    if not isinstance(identifier, str) or not MANIFEST_ID.match(identifier):
        errors.append("id must match ^[a-z0-9][a-z0-9-]{0,39}$")
    for field in ("name", "maintainer"):
        value = document.get(field)
        if not isinstance(value, str) or not value.strip():
            errors.append(f"{field} is required")
    homepage = document.get("homepage")
    if homepage is not None and (
        not isinstance(homepage, str) or not _URL.match(homepage)
    ):
        errors.append("homepage must be an http(s) URL")
    budget_text = document.get("on_budget_exhausted")
    if budget_text is not None and not isinstance(budget_text, str):
        errors.append("on_budget_exhausted must be a string")


def validate_manifest(document: object) -> list[str]:
    """Return every rule violation in ``document``; empty list means valid.

    One pass reports all problems, because a manifest author fixing a file
    should not have to run the validator once per mistake.
    """

    if not isinstance(document, Mapping):
        return ["manifest must be a mapping"]

    errors: list[str] = []
    for key in document:
        if key not in TOP_LEVEL_FIELDS:
            errors.append(f"unknown top-level field '{key}'")

    _check_scalars(document, errors)
    _check_verified_against(document.get("verified_against"), errors)
    _check_protocols(document, errors)
    _check_verified_protocols(document, errors)
    _check_install(document, errors)
    _check_requires(document, errors)
    _check_connect(document, errors)
    _check_launch(document, errors)
    _check_ready(document, errors)
    _check_permissions(document, errors)
    _check_guidance(document, errors)
    _check_resume(document, errors)
    _check_limits(document, errors)
    _check_isolation(document, errors)
    _check_routing(document, errors)
    _check_conformance(document, errors)
    return errors
