"""JSON Schema export for harness manifest format 1 (FS-007 H0).

The schema is a **structural** export: it describes the shape of a format-1
manifest so editors, linters and reviewers can see the contract without
reading Python. It is *not* equivalent to the validator, and this module says
so rather than letting a caller assume otherwise.

What the schema cannot express, and the validator therefore still decides,
is listed in :data:`HARNESS_SCHEMA_LIMITS`:

    1. ``permissions.default`` must name an entry in ``permissions.modes``.
    2. ``verified_against.status == "tested"`` requires ``harness_version`` and
       ``protocols_tested``.
    3. ``protocols_tested`` must be a subset of ``protocols``.
    4. ``resume`` requires ``verified_against.status == "tested"``.
    5. The shell-wrapper rule is decided on the *basename* of ``argv[0]``, so
       ``/bin/bash`` is caught by the validator and only the bare names are
       caught by the schema's ``enum``.
    6. ``{{seat.key}}`` is refused in a file template by pattern, but the
       argv refusal is validated as a template variable, not by literal text.

The load-time gate is always
:func:`sabiroute.harness.validator.validate_manifest`.
"""

from __future__ import annotations

import json
from typing import Any

from .model import (
    CONNECT_MODEL_METHODS,
    DEFAULT_FILE_MODE,
    DEFAULT_ISOLATION,
    FILE_MODES,
    FULL_ACCESS_MODES,
    GUIDANCE_MODES,
    ISOLATION_LEVELS,
    PROTOCOL_KINDS,
    READY_KINDS,
    SHELLS,
    TEMPLATE_VARIABLES,
    VERIFICATION_STATUSES,
)

SCHEMA_ID = "https://sabiroute.local/schemas/harness-manifest-1.json"
SCHEMA_DRAFT = "https://json-schema.org/draft/2020-12/schema"

#: Where the committed artifact lives, relative to the repository root.
SCHEMA_ARTIFACT_PATH = "docs/planning/harness-plane/harness-manifest.schema.json"

#: What a schema-valid document may still be refused for.
HARNESS_SCHEMA_LIMITS: tuple[str, ...] = (
    "permissions.default must name an entry in permissions.modes",
    "status tested requires harness_version and protocols_tested",
    "protocols_tested must be a subset of protocols",
    "resume requires status tested",
    "shell wrappers are matched on the argv[0] basename, not literally",
    "seat.key in argv is decided by template parsing, not by pattern",
)

_ENV_NAME = "^[A-Z_][A-Z0-9_]*$"

#: Any ``{{name}}`` whose name is not in the spec's whitelist.
#:
#: ``[\s\S]`` rather than ``.`` and no trailing ``$``: a template is multi-line
#: (a rendered TOML or JSON file), and JSON Schema ``pattern`` is an unanchored
#: search in every implementation, so the whole-string scan has to live inside
#: the lookahead.
_NO_UNKNOWN_VARIABLE = (
    r"^(?![\s\S]*\{\{\s*(?!(?:"
    + "|".join(sorted(v.replace(".", r"\.") for v in TEMPLATE_VARIABLES))
    + r")\s*\}\})[a-zA-Z_.]+\s*\}\})"
)

#: ``{{seat.key}}`` anywhere in the string, multi-line included.
_SEAT_KEY_TEMPLATE = r"^(?![\s\S]*\{\{\s*seat\.key\s*\}\})"


def _argv_schema(*, entry_point: bool) -> dict[str, Any]:
    """Structural schema for an argv list.

    ``entry_point`` adds the checks that only make sense for the item that
    starts a program: no known shell name, and no relative path with a
    separator.
    """

    item: dict[str, Any] = {
        "type": "string",
        "minLength": 1,
        "pattern": _NO_UNKNOWN_VARIABLE,
        "allOf": [{"pattern": _SEAT_KEY_TEMPLATE}],
    }
    schema: dict[str, Any] = {"type": "array", "minItems": 1, "items": item}
    if entry_point:
        schema["prefixItems"] = [
            {
                "type": "string",
                "minLength": 1,
                "not": {"enum": sorted(SHELLS)},
                "pattern": r"^([^/\\]|/|~).*$",
            }
        ]
    return schema


def _env_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "propertyNames": {"pattern": _ENV_NAME},
        "additionalProperties": {
            "type": "string",
            "pattern": _NO_UNKNOWN_VARIABLE,
        },
    }


def _build_schema() -> dict[str, Any]:
    return {
        "$schema": SCHEMA_DRAFT,
        "$id": SCHEMA_ID,
        "title": "SabiRoute harness manifest, format 1",
        "description": (
            "Declarative description of how one coding harness connects to the "
            "SabiRoute gateway. Data, never code. Normative specification: "
            "docs/planning/harness-plane/HARNESS_MANIFEST_SPEC_v1.md. This "
            "schema is structural only, so a schema-valid document may still be "
            "refused at load time by sabiroute.harness.validator."
        ),
        "type": "object",
        "additionalProperties": False,
        "required": [
            "format",
            "id",
            "name",
            "maintainer",
            "verified_against",
            "protocols",
            "connect",
            "launch",
            "permissions",
        ],
        "properties": {
            "format": {"const": 1},
            "id": {"type": "string", "pattern": r"^[a-z0-9][a-z0-9-]{0,39}$"},
            "name": {"type": "string", "minLength": 1},
            "maintainer": {"type": "string", "minLength": 1},
            "homepage": {"type": "string", "pattern": r"^https?://"},
            "verified_against": {
                "type": "object",
                "additionalProperties": False,
                "required": ["status", "date"],
                "properties": {
                    "status": {"enum": list(VERIFICATION_STATUSES)},
                    "date": {"type": "string", "pattern": r"^\d{4}-\d{2}-\d{2}$"},
                    "harness_version": {"type": "string", "minLength": 1},
                    "protocols_tested": {
                        "type": "array",
                        "minItems": 1,
                        "items": {"enum": list(PROTOCOL_KINDS)},
                    },
                },
            },
            "install": {
                "type": "object",
                "additionalProperties": False,
                "properties": {"detect": _argv_schema(entry_point=True)},
            },
            "protocols": {
                "type": "array",
                "minItems": 1,
                "uniqueItems": True,
                "items": {"enum": list(PROTOCOL_KINDS)},
            },
            "requires": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "tools": {"type": "boolean"},
                    "streaming": {"type": "boolean"},
                    "vision": {"type": "boolean"},
                    "min_context_tokens": {"type": "integer", "minimum": 1},
                },
            },
            "connect": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "env": _env_schema(),
                    "files": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["path"],
                            "properties": {
                                "path": {"$ref": "#/$defs/seat_relative_path"},
                                "mode": {
                                    "enum": list(FILE_MODES),
                                    "default": DEFAULT_FILE_MODE,
                                },
                                "template": {
                                    "type": "string",
                                    "description": (
                                        "seat.key is refused here: a secret may "
                                        "live only in an environment value."
                                    ),
                                    "allOf": [
                                        {"pattern": _NO_UNKNOWN_VARIABLE},
                                        {"pattern": _SEAT_KEY_TEMPLATE},
                                    ],
                                },
                            },
                        },
                    },
                    "model": {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["method"],
                        "properties": {
                            "method": {"enum": list(CONNECT_MODEL_METHODS)}
                        },
                    },
                },
            },
            "launch": {
                "type": "object",
                "additionalProperties": False,
                "required": ["argv"],
                "properties": {
                    "argv": _argv_schema(entry_point=True),
                    "prompt_argv": _argv_schema(entry_point=False),
                    "cwd": {"type": "string"},
                    "env": _env_schema(),
                },
            },
            "ready": {
                "type": "object",
                "required": ["kind"],
                "properties": {"kind": {"enum": list(READY_KINDS)}},
            },
            "permissions": {
                "type": "object",
                "required": ["default", "modes"],
                "properties": {
                    "default": {
                        "type": "string",
                        "minLength": 1,
                        "not": {"enum": sorted(FULL_ACCESS_MODES)},
                        "description": (
                            "Must name an entry in modes; only the validator can "
                            "check that."
                        ),
                    },
                    "modes": {
                        "type": "object",
                        "minProperties": 1,
                        "additionalProperties": {
                            "type": "object",
                            "properties": {
                                "argv_append": _argv_schema(entry_point=False)
                            },
                        },
                    },
                },
            },
            "guidance": {
                "type": "object",
                "properties": {"mode": {"enum": list(GUIDANCE_MODES)}},
            },
            "resume": {
                "type": "object",
                "description": (
                    "Only on a tested manifest; the validator decides, the schema "
                    "does not."
                ),
            },
            "on_budget_exhausted": {"type": "string"},
            "limits": {"type": "array", "items": {"type": "string"}},
            "isolation": {
                "enum": list(ISOLATION_LEVELS),
                "default": DEFAULT_ISOLATION,
                "description": (
                    "ADR-005: declared isolation. Absent means none. The "
                    "supervisor refuses a seat whose declaration exceeds the "
                    "evidence the host provides."
                ),
            },
            "routing": {
                "type": "object",
                "description": (
                    "SC-T8-01: per-seat routing. preferred_route/fallback_routes "
                    "pin the virtual model to gateway routes; budget_usd/"
                    "budget_tokens are ceilings enforced gateway-side against "
                    "the seat ledger (unknown cost priced at worst tier)."
                ),
                "additionalProperties": False,
                "properties": {
                    "virtual_model": {"type": "string"},
                    "preferred_route": {"type": "string"},
                    "fallback_routes": {
                        "type": "array",
                        "items": {"type": "string"},
                    },
                    "budget_usd": {"type": "number", "exclusiveMinimum": 0},
                    "budget_tokens": {"type": "integer", "minimum": 1},
                },
            },
            "conformance": {
                "type": "object",
                "description": (
                    "R-2b: how a conformance run drives this harness. Absent "
                    "keeps the OpenCode-shaped defaults the H4 runner shipped."
                ),
                "additionalProperties": False,
                "properties": {
                    "config_path": {"$ref": "#/$defs/seat_relative_path"},
                    "extra_env": {
                        "type": "object",
                        "additionalProperties": {"type": "string"},
                    },
                    "completion_event": {"type": "string", "minLength": 1},
                    "stream_required": {"type": "boolean", "default": True},
                    "virtual_model": {"type": "string", "minLength": 1},
                },
            },
        },
        "$defs": {
            "seat_relative_path": {
                "type": "string",
                "minLength": 1,
                "description": (
                    "Relative to the seat home. No absolute path, no '~', no "
                    "'..', no drive letter."
                ),
                "pattern": r"^(?!/)(?!~)(?![A-Za-z]:)(?!.*(^|/)\.\.(/|$)).*$",
            }
        },
    }


MANIFEST_SCHEMA: dict[str, Any] = _build_schema()


def export_schema() -> str:
    """Return the schema as canonical JSON text (sorted keys, trailing newline).

    The committed artifact must equal this byte for byte, so a schema edit
    cannot land without the artifact, and the artifact cannot drift.
    """

    return json.dumps(MANIFEST_SCHEMA, indent=2, sort_keys=True) + "\n"


def write_schema(path: str) -> None:
    """Write :func:`export_schema` output to ``path``."""

    with open(path, "w", encoding="utf-8") as handle:
        handle.write(export_schema())
