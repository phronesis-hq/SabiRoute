"""`sabiroute setup` and `sabiroute config` (FS-005, and FS-001's M4).

Dry run by default: `setup` prints the configuration and the next steps, and
starts no traffic. `--write` writes only to a path the caller names, backs up an
existing file first, and writes an environment-variable *reference* — never a
key value, because the CLI has no way to know one and must not invent one.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import stat
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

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
    # PL16-T1..T5 engine codes (fail-closed defaults keep this table honest).
    "secret_like_value": "error",
    "path_unsafe": "error",
    "limit_exceeded": "error",
    "encoding_error": "error",
    "unsupported_format": "error",
    "alias_added": "info",
    "alias_removed": "warning",
    "alias_renamed": "warning",
    "alias_policy_changed": "info",
    "pack_incompatible": "error",
    "capability_unknown": "info",
    "capability_unsupported": "warning",
}

SEVERITIES = frozenset({"error", "warning", "info"})


def severity_for(code: str) -> str:
    """PL16-T0-02: severity for a stable code; unknown codes fail closed."""
    return SEVERITY_BY_CODE.get(code, "error")


def _finding(code: str, loc: str, message: str, *, supported: bool = True) -> DoctorFinding:
    return DoctorFinding(code, severity_for(code), loc, message, supported)


# --- PL-16 T1..T5: doctor engine (read-only; lives in the setup/config CLI) --
# PL16-T1 strict supported-format analysis, T2 secret/path safety, T3
# deterministic reversible plan + stable report, T4 route-pack compatibility,
# T5 resource bounds. Nothing here writes, resolves env refs, reads
# credentials, or probes providers. Alias targets and capability states are
# reported by KEY only; unknown stays unknown.

#: PL16-T5-01 bounds: refuse before parsing work scales with input size.
MAX_DOCTOR_BYTES = 1_048_576  # 1 MiB
MAX_DOCTOR_FINDINGS = 512
MAX_DOCTOR_TEXT_CHARS = 2_048

_SECRET_KEY_RE = re.compile(
    r"(api[_-]?key|secret|token|password|passwd|authorization|credential)",
    re.IGNORECASE,
)
_SECRET_VALUE_RE = re.compile(r"^(sk-|sk_live|ghp_|gho_|AKIA[0-9A-Z]{12,})")


def _doctor_path(path: Path) -> Path | None:
    """Resolved target path, or None when unsafe (T2-02: traversal/symlinks refused).

    Leaf symlinks are always refused. A parent component is refused only
    when it is caller-chosen: a symlink component with a real (non-symlink)
    ancestor above it in the lexical walk (e.g. linkdir -> realdir under a
    tmp dir). OS-level ancestors such as macOS ``/var -> /private/var`` have
    no real ancestor above them and pass, so paths under them are not
    false-refused.

    The returned path is read by ``_read_doctor_bytes``, which re-opens every
    component with ``O_NOFOLLOW`` so a parent swapped for a symlink after this
    resolution is refused instead of followed.
    """
    try:
        expanded = path.expanduser()
        if expanded.is_symlink():
            return None
        lexical = expanded if expanded.is_absolute() else Path.cwd() / expanded
        # Caller-chosen = a symlink component below the deepest *resolved*
        # real ancestor. Resolve each existing lexical prefix: OS links
        # (/tmp, /var) resolve to a real prefix; the first component at or
        # below that prefix which is itself a symlink (in resolved space)
        # is caller-chosen and refused. Leaf already refused above.
        resolved = lexical.resolve(strict=False)
        acc = Path(lexical.anchor)
        for part in lexical.parts[1:-1]:
            acc = acc / part
            if not acc.exists():
                break
            if acc.is_symlink() and acc.resolve(strict=False) == resolved.parent:
                # symlink directly resolves to the target's real parent:
                # only refuse when it sits below a non-anchor real dir.
                if acc.parent.resolve(strict=False) != Path(acc.anchor):
                    return None
        resolved = lexical.resolve(strict=False)
    except (OSError, RuntimeError):
        return None
    if not str(resolved).strip() or "\x00" in str(resolved):
        return None
    return resolved


def _scan_mapping(node: Any, loc: str, findings: list[DoctorFinding], depth: int = 0) -> None:
    """PL16-T2-01: literal secret-shaped values → error finding, key only."""
    if depth > 32:
        return
    if isinstance(node, Mapping):
        for key, value in sorted(node.items(), key=lambda kv: str(kv[0])):
            child = f"{loc}.{key}" if loc != "$" else f"$.{key}"
            if (
                isinstance(value, str)
                and _SECRET_KEY_RE.search(str(key))
                and value
                and not value.startswith("os.environ/")
                and not value.startswith("${")
                and not value.startswith("$")
            ):
                findings.append(
                    _finding(
                        "secret_like_value",
                        child,
                        "literal credential-shaped value; use an os.environ/ reference",
                        supported=False,
                    )
                )
            elif isinstance(value, str) and _SECRET_VALUE_RE.match(value):
                findings.append(
                    _finding(
                        "secret_like_value",
                        child,
                        "credential-shaped literal; use an os.environ/ reference",
                        supported=False,
                    )
                )
            else:
                _scan_mapping(value, child, findings, depth + 1)
    elif isinstance(node, (list, tuple)):
        for index, item in enumerate(node):
            _scan_mapping(item, f"{loc}[{index}]", findings, depth + 1)


_DIR_OPEN_FLAGS = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
_LEAF_OPEN_FLAGS = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)


def _open_doctor_leaf(path: Path) -> int | None:
    """Open the leaf of an already-resolved path without following symlinks.

    Each directory component is opened relative to its parent with
    ``O_NOFOLLOW``, so a component swapped for a symlink after
    ``_doctor_path`` resolved the path fails the open instead of redirecting
    the read. Returns None on any failure.
    """
    try:
        dir_fd = os.open(path.anchor, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    except OSError:
        return None
    try:
        for part in path.parts[1:-1]:
            next_fd = os.open(part, _DIR_OPEN_FLAGS, dir_fd=dir_fd)
            os.close(dir_fd)
            dir_fd = next_fd
        leaf_fd = os.open(path.name, _LEAF_OPEN_FLAGS, dir_fd=dir_fd)
    except OSError:
        os.close(dir_fd)
        return None
    os.close(dir_fd)
    return leaf_fd


def _read_doctor_bytes(path: Path) -> bytes | None:
    """Bounded read (T5) of a path already resolved by ``_doctor_path``.

    The read is anchored to the resolved path: every component is opened
    with ``O_NOFOLLOW`` from the filesystem root, so a parent directory
    swapped for a symlink between resolution and read is refused rather than
    followed. Residual window: a component replaced by a *real* directory
    (not a symlink) between resolution and open is not detected, and the read
    follows the new real path. Closing that window needs a directory handle
    held across resolution, which the caller does not provide; the exposure
    requires write access to the target's ancestors and lasts only for the
    open calls. Non-regular files and files over ``MAX_DOCTOR_BYTES`` are
    refused.
    """
    fd = _open_doctor_leaf(path)
    if fd is None:
        return None
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_DOCTOR_BYTES:
            return None
        chunks: list[bytes] = []
        remaining = MAX_DOCTOR_BYTES + 1
        while remaining > 0:
            chunk = os.read(fd, min(remaining, 65_536))
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        data = b"".join(chunks)
    except OSError:
        return None
    finally:
        os.close(fd)
    return data if len(data) <= MAX_DOCTOR_BYTES else None
def _digest_bytes(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def _load_yaml_bytes(data: bytes) -> Any:
    import yaml

    return yaml.safe_load(data.decode("utf-8"))


def _detect_kind(raw: Any, suffix: str) -> str:
    """PL16-T1-01 format detection from content, never extension alone."""
    if not isinstance(raw, Mapping):
        return "unsupported"
    if suffix in {".json", ".toml"}:
        return "json-toml-env"
    if "schema_version" in raw and "policy_name" in raw:
        return "sabiroute-policy-yaml-v1"
    if "model_list" in raw:
        return "sabiroute-config-yaml"
    return "unsupported"


def _policy_analysis(
    raw: Mapping[str, Any],
    cross: Mapping[str, Any],
    loc_prefix: str,
) -> tuple[list[DoctorFinding], dict[str, str], str]:
    """Validate one policy document in-memory; return findings/table/digest."""
    findings: list[DoctorFinding] = []
    _scan_mapping(raw, loc_prefix, findings)
    try:
        from .policy import SCHEMA_VERSION, PolicyDocument, digest_of

        version = raw.get("schema_version")
        if version != SCHEMA_VERSION:
            findings.append(
                _finding(
                    "schema_version",
                    f"{loc_prefix}.schema_version",
                    f"unsupported schema_version {version!r}; supported is {SCHEMA_VERSION}",
                    supported=False,
                )
            )
            return findings, {}, ""
        document = PolicyDocument.model_validate(dict(raw))
    except Exception as exc:  # noqa: BLE001 - doctor reports, never traces
        findings.append(_finding("schema", loc_prefix, f"invalid policy document: {exc}"))
        return findings, {}, ""
    seen: dict[str, int] = {}
    for index, route in enumerate(document.routes):
        loc = f"{loc_prefix}.routes[{index}].alias"
        if route.alias in seen:
            findings.append(_finding("duplicate_route", loc, f"alias {route.alias!r} routed twice"))
        seen[route.alias] = index
    aliases = cross.get("config_aliases")
    if aliases is not None:
        for name in sorted(set(seen) - set(aliases)):
            findings.append(
                _finding(
                    "unknown_alias", f"{loc_prefix}.routes", f"alias {name!r} not in config.yaml"
                )
            )
    known_policies = cross.get("known_policies")
    if known_policies is not None:
        for name in sorted({r.policy for r in document.routes} - set(known_policies)):
            findings.append(
                _finding(
                    "unknown_policy", f"{loc_prefix}.routes", f"policy {name!r} does not exist"
                )
            )
    known_deployments = cross.get("known_deployments")
    if known_deployments is not None:
        for name in sorted(
            {
                r.deployment
                for r in document.routes
                if r.deployment and r.deployment not in known_deployments
            }
        ):
            findings.append(
                _finding(
                    "missing_deployment",
                    f"{loc_prefix}.routes",
                    f"deployment {name!r} does not exist",
                )
            )
    table = {route.alias: route.policy for route in document.routes}
    return findings, table, digest_of(document)


def _config_analysis(
    raw: Mapping[str, Any], loc_prefix: str
) -> tuple[list[DoctorFinding], dict[str, str], dict[str, dict[str, str]]]:
    """Validate one app config in-memory; return findings/aliases/capabilities."""
    findings: list[DoctorFinding] = []
    _scan_mapping(raw, loc_prefix, findings)
    try:
        from .config.models import SabiRouteConfig

        config = SabiRouteConfig.from_mapping(dict(raw))
    except Exception as exc:  # noqa: BLE001 - doctor reports, never traces
        findings.append(_finding("config_schema", loc_prefix, f"invalid config document: {exc}"))
        return findings, {}, {}
    aliases: dict[str, str] = {}
    capabilities: dict[str, dict[str, str]] = {}
    names: set[str] = set()
    for index, deployment in enumerate(config.model_list):
        loc = f"{loc_prefix}.model_list[{index}]"
        if deployment.model_name in names:
            findings.append(
                _finding(
                    "duplicate_route", loc, f"deployment {deployment.model_name!r} declared twice"
                )
            )
        names.add(deployment.model_name)
        aliases[deployment.model_name] = deployment.litellm_params.model
        caps: dict[str, str] = {}
        for cap, declaration in sorted(
            (deployment.capabilities or {}).items(), key=lambda kv: kv[0].value
        ):
            caps[cap.value] = (
                "verified"
                if declaration is True
                else "unsupported"
                if declaration is False
                else "unknown"
            )
        capabilities[deployment.model_name] = caps
        extra = set(getattr(deployment, "model_extra", {}) or {})
        for field_name in sorted(extra):
            findings.append(
                _finding(
                    "extra_allowed_field",
                    f"{loc}.{field_name}",
                    "undeclared deployment field rides extra=allow",
                )
            )
    return findings, aliases, capabilities


def _capability_findings(capabilities: Mapping[str, Mapping[str, str]]) -> list[DoctorFinding]:
    """PL16-T1-04: unknown stays unknown; unsupported is surfaced, never upgraded."""
    findings: list[DoctorFinding] = []
    for deployment in sorted(capabilities):
        for capability in sorted(capabilities[deployment]):
            state = capabilities[deployment][capability]
            loc = f"$.model_list.{deployment}.capabilities.{capability}"
            if state == "unknown":
                findings.append(
                    _finding(
                        "capability_unknown", loc, "capability unconfirmed; unknown is not support"
                    )
                )
            elif state == "unsupported":
                findings.append(
                    _finding("capability_unsupported", loc, "capability declared unsupported")
                )
    return findings


def _alias_diff(before: Mapping[str, str], after: Mapping[str, str]) -> list[DoctorFinding]:
    """PL16-T1-03: deterministic alias diff between two routing tables."""
    findings: list[DoctorFinding] = []
    removed = sorted(set(before) - set(after))
    added = sorted(set(after) - set(before))
    # Deterministic rename pairing: sorted removed/added zip.
    renames = list(zip(removed, added, strict=False)) if len(removed) == len(added) else []
    renamed_from = {old for old, _ in renames}
    renamed_to = {new for _, new in renames}
    if renames:
        for old, new in renames:
            findings.append(
                _finding("alias_renamed", f"$.{new}", f"alias {old!r} appears renamed to {new!r}")
            )
    for name in removed:
        if name not in renamed_from:
            findings.append(_finding("alias_removed", f"$.{name}", f"alias {name!r} removed"))
    for name in added:
        if name not in renamed_to:
            findings.append(_finding("alias_added", f"$.{name}", f"alias {name!r} added"))
    for name in sorted(set(before) & set(after)):
        if before[name] != after[name]:
            findings.append(
                _finding("alias_policy_changed", f"$.{name}", f"alias {name!r} target changed")
            )
    return findings


def _migration_plan(before: Mapping[str, str], after: Mapping[str, str]) -> tuple[str, ...]:
    """PL16-T3-01: deterministic reversible dry-run plan (no writes)."""
    steps: list[str] = []
    for name in sorted(set(before) - set(after)):
        steps.append(f"remove alias {name} (restore: re-add {name} -> {before[name]})")
    for name in sorted(set(after) - set(before)):
        steps.append(f"add alias {name} (rollback: remove {name})")
    for name in sorted(set(before) & set(after)):
        if before[name] != after[name]:
            steps.append(f"repoint alias {name} (rollback: repoint to {before[name]})")
    steps.append("no files are written; apply with sabiroute config apply --write")
    return tuple(steps)


def _pack_compat(pack_path: Path, known: set[str] | None) -> str:
    """PL16-T4-01: route-pack compatibility against known deployments."""
    try:
        from .benchmarks.routing_packs import load_pack

        manifest = load_pack(pack_path)
    except Exception as exc:  # noqa: BLE001 - verdict is a finding, not a trace
        code = getattr(exc, "code", "pack_incompatible")
        if code not in SEVERITY_BY_CODE:
            code = "pack_incompatible"
        return f"incompatible:{code}"
    if known is None:
        return "compatible:unchecked"
    needed: set[str] = set()
    for scenario in manifest.scenarios:
        needed.update(scenario.candidate_deployments)
        needed.update(scenario.eligible_deployments)
        needed.update(scenario.attempted_deployments)
        if scenario.expected_deployment:
            needed.add(scenario.expected_deployment)
    missing = sorted(needed - known)
    if missing:
        return "incompatible:missing_deployment:" + ",".join(missing[:8])
    return "compatible"


def run_doctor(
    path: Path,
    *,
    against: Path | None = None,
    pack: Path | None = None,
    known_deployments: set[str] | None = None,
    known_policies: set[str] | None = None,
    config_aliases: set[str] | None = None,
) -> DoctorReport:
    """PL16-T1..T5: read-only compatibility doctor for one target file.

    Supported: a SabiRoute policy YAML (schema_version 1) or app-config YAML
    (model_list). Unsupported content (standalone LiteLLM YAML, JSON/TOML,
    env/DB-resident config, live probes) is reported, never probed. With
    ``against`` set, a deterministic alias diff + dry-run plan is produced.
    Findings are capped (T5) and the report is byte-stable for equal inputs.
    """
    findings: list[DoctorFinding] = []
    target = _doctor_path(path)
    if target is None:
        return DoctorReport(
            target_path=str(path),
            target_kind="unsupported",
            findings=(_finding("path_unsafe", "$", "unsafe or unreadable path", supported=False),),
        )
    data = _read_doctor_bytes(target)
    if data is None:
        return DoctorReport(
            target_path=str(target),
            target_kind="unsupported",
            findings=(
                _finding(
                    "limit_exceeded",
                    "$",
                    "file missing, unreadable, or over size bound",
                    supported=False,
                ),
            ),
        )
    try:
        raw = _load_yaml_bytes(data)
    except Exception as exc:  # noqa: BLE001
        return DoctorReport(
            target_path=str(target),
            target_kind="unsupported",
            digest=_digest_bytes(data),
            findings=(
                _finding("encoding_error", "$", f"unparseable YAML: {exc}", supported=False),
            ),
        )
    kind = _detect_kind(raw, target.suffix.lower())
    disposition = SOURCE_FORMAT_MATRIX.get(kind, "unsupported")
    if disposition == "unsupported" or not isinstance(raw, Mapping):
        return DoctorReport(
            target_path=str(target),
            target_kind="unsupported",
            digest=_digest_bytes(data),
            findings=(
                _finding(
                    "unsupported_format",
                    "$",
                    "standalone LiteLLM/JSON/TOML/env/DB config is not diagnosed here",
                    supported=False,
                ),
            ),
        )

    cross: dict[str, Any] = {
        "known_deployments": known_deployments,
        "known_policies": known_policies,
        "config_aliases": config_aliases,
    }
    table: dict[str, str] = {}
    digest = _digest_bytes(data)
    capabilities: dict[str, dict[str, str]] = {}
    if kind == "sabiroute-policy-yaml-v1":
        policy_findings, table, policy_digest = _policy_analysis(raw, cross, "$")
        findings.extend(policy_findings)
        if policy_digest:
            digest = "sha256:" + policy_digest
    else:
        config_findings, table, capabilities = _config_analysis(raw, "$")
        findings.extend(config_findings)
        findings.extend(_capability_findings(capabilities))

    plan: tuple[str, ...] = ()
    if against is not None:
        against_target = _doctor_path(against)
        against_data = _read_doctor_bytes(against_target) if against_target else None
        if against_target is None or against_data is None:
            findings.append(
                _finding(
                    "limit_exceeded",
                    "$.against",
                    "baseline missing, unreadable, or over size bound",
                    supported=False,
                )
            )
        else:
            try:
                before_raw = _load_yaml_bytes(against_data)
            except Exception as exc:  # noqa: BLE001
                before_raw = None
                findings.append(
                    _finding(
                        "encoding_error",
                        "$.against",
                        f"unparseable baseline: {exc}",
                        supported=False,
                    )
                )
            if isinstance(before_raw, Mapping):
                before_kind = _detect_kind(before_raw, against_target.suffix.lower())
                if before_kind == "sabiroute-policy-yaml-v1":
                    _, before_table, _ = _policy_analysis(before_raw, cross, "$.against")
                elif before_kind == "sabiroute-config-yaml":
                    _, before_table, _ = _config_analysis(before_raw, "$.against")
                else:
                    before_table = {}
                    findings.append(
                        _finding(
                            "unsupported_format",
                            "$.against",
                            "baseline format unsupported",
                            supported=False,
                        )
                    )
                findings.extend(_alias_diff(before_table, table))
                plan = _migration_plan(before_table, table)

    pack_check = ""
    if pack is not None:
        pack_target = _doctor_path(pack)
        if pack_target is None:
            pack_check = "incompatible:path_unsafe"
            findings.append(_finding("path_unsafe", "$.pack", "unsafe pack path", supported=False))
        else:
            known = known_deployments
            if known is None and capabilities:
                known = set(capabilities)
            pack_check = _pack_compat(pack_target, known)
            if pack_check.startswith("incompatible"):
                findings.append(
                    _finding(
                        "pack_incompatible",
                        "$.pack",
                        f"route pack incompatible: {pack_check}",
                        supported=False,
                    )
                )

    capped = tuple(findings[:MAX_DOCTOR_FINDINGS])
    truncated = len(findings) > MAX_DOCTOR_FINDINGS
    if truncated:
        capped = capped + (
            _finding(
                "limit_exceeded",
                "$",
                f"findings truncated at {MAX_DOCTOR_FINDINGS}",
                supported=False,
            ),
        )
    return DoctorReport(
        target_path=str(target),
        target_kind=kind,
        digest=digest,
        findings=capped,
        plan=plan,
        pack_check=pack_check,
    )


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
    #: PL16-T3-01: deterministic, reversible migration steps (dry-run plan).
    plan: tuple[str, ...] = ()
    #: PL16-T4-01: route-pack compatibility verdict, when a pack was checked.
    pack_check: str = ""

    @property
    def status(self) -> str:
        if any(f.severity == "error" for f in self.findings):
            return "fail"
        if any(f.severity == "warning" for f in self.findings):
            return "warn"
        return "pass"

    @property
    def exit_code(self) -> int:
        """PL16-T3-04/T0 §4.3: 0 pass, 1 warning-only, 2 error/unsafe. Usage stays 64."""
        if self.status == "fail":
            return 2
        if self.status == "warn":
            return 1
        return 0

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
                "exit": self.exit_code,
            },
            "findings": [f.as_dict() for f in self._ordered()],
            "plan": list(self.plan),
            "pack_check": self.pack_check,
        }

    def render_text(self) -> str:
        lines = [f"{f.severity} {f.code} {f.loc}: {f.message}" for f in self._ordered()]
        summary = self.as_dict()["summary"]
        assert isinstance(summary, dict)
        lines.append(
            f"doctor: {summary['status']} {summary['errors']} errors "
            f"{summary['warnings']} warnings {summary['infos']} infos"
        )
        if self.plan:
            lines.append("plan:")
            lines.extend(f" - {step}" for step in self.plan)
        if self.pack_check:
            lines.append(f"pack_check: {self.pack_check}")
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
            '# wire_api must be "responses".\n'
            "[model_providers.sabiroute]\n"
            'name = "SabiRoute"\n'
            'base_url = "{base_url}"\n'
            'wire_api = "responses"\n'
            'env_key = "SABIROUTE_API_KEY"\n'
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
        raise SetupError("refusing to write: the template contains a credential-shaped value")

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
        raise SetupError(f"Unknown client {key!r}; known clients: " + ", ".join(sorted(CLIENTS)))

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
            raise SetupError(f"{backup} already exists from an earlier write; move it aside first")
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
    "MAX_DOCTOR_BYTES",
    "MAX_DOCTOR_FINDINGS",
    "SEVERITIES",
    "SEVERITY_BY_CODE",
    "SOURCE_FORMAT_MATRIX",
    "run_doctor",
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
