"""FS-009 (§1, §2): conformance records and derived badges.

A badge is a claim with evidence behind it. This module reads conformance
records and derives the badge; it never writes a badge by hand and never
rounds one up.

The rule that matters most: a manifest saying ``verified_against.status:
tested`` is a *claim*, and a conformance record is *evidence*. Only the
evidence earns ``verified``. A manifest that claims tested with no record is
``untested`` — the same rule FS-007 H4 already applies to ``verified_against``
itself.

Four levels, in order of strength:

``verified`` · ``stale`` · ``untested`` · ``local``
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

#: The only record format this module understands.
RECORD_FORMAT = 1

#: Badge levels, strongest first. The order is the sort order of the index.
BADGE_VERIFIED = "verified"
BADGE_STALE = "stale"
BADGE_UNTESTED = "untested"
BADGE_LOCAL = "local"
BADGE_ORDER = (BADGE_VERIFIED, BADGE_STALE, BADGE_UNTESTED, BADGE_LOCAL)

#: Where records live inside the package.
RECORDS_DIR_NAME = "conformance-records"


@dataclass(frozen=True)
class ConformanceRecord:
    """One conformance run, as committed alongside a manifest.

    ``evidence_sha256`` is the digest of the redacted ``ConformanceEvidence``
    document, so a record can be checked against the evidence it cites.
    """

    manifest_id: str
    manifest_sha256: str
    harness_version: str
    completed: bool
    ran_at: str
    evidence_sha256: str
    protocols_tested: tuple[str, ...] = ()
    runner: str = "sabiroute-conformance/1"
    #: The file this record was read from, for error reporting.
    path: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "format": RECORD_FORMAT,
            "manifest_id": self.manifest_id,
            "manifest_sha256": self.manifest_sha256,
            "harness_version": self.harness_version,
            "protocols_tested": list(self.protocols_tested),
            "completed": self.completed,
            "ran_at": self.ran_at,
            "runner": self.runner,
            "evidence_sha256": self.evidence_sha256,
        }


@dataclass(frozen=True)
class RecordProblem:
    """A record that could not be used, and why. Never silently dropped."""

    path: str
    reason: str


@dataclass(frozen=True)
class Badge:
    """One manifest's derived badge, with the evidence that produced it."""

    manifest_id: str
    name: str
    badge: str
    harness_version: str | None
    tested_at: str | None
    source: str
    #: Why the badge is what it is, in one line. Printed, never hidden.
    detail: str = ""
    #: Every record found for this manifest, newest first.
    records: tuple[ConformanceRecord, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.manifest_id,
            "name": self.name,
            "badge": self.badge,
            "harness_version": self.harness_version,
            "tested_at": self.tested_at,
            "source": self.source,
            "detail": self.detail,
            "records": [record.as_dict() for record in self.records],
        }


def evidence_digest(evidence: Mapping[str, Any]) -> str:
    """The digest a record cites for its evidence document.

    Canonical JSON (sorted keys, no whitespace) so the digest is stable across
    a re-serialisation of the same evidence.
    """

    canonical = json.dumps(evidence, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def parse_record(document: object, *, path: str = "") -> ConformanceRecord:
    """Parse one record, or raise ``ValueError`` naming what is wrong.

    A malformed record is a ``ValueError`` rather than a silent skip: the
    caller turns it into a ``RecordProblem`` so the badge degrades to
    ``untested`` *and* the parse error is reported by path.
    """

    if not isinstance(document, Mapping):
        raise ValueError("record must be a mapping")
    if document.get("format") != RECORD_FORMAT:
        raise ValueError(f"record format must be {RECORD_FORMAT}")
    required = (
        "manifest_id",
        "manifest_sha256",
        "harness_version",
        "completed",
        "ran_at",
        "evidence_sha256",
    )
    for key in required:
        if key not in document:
            raise ValueError(f"record is missing {key!r}")
    if not isinstance(document["completed"], bool):
        raise ValueError("record 'completed' must be a boolean")
    protocols = document.get("protocols_tested", ())
    if not isinstance(protocols, Sequence) or isinstance(protocols, (str, bytes)):
        raise ValueError("record 'protocols_tested' must be a list")
    return ConformanceRecord(
        manifest_id=str(document["manifest_id"]),
        manifest_sha256=str(document["manifest_sha256"]),
        harness_version=str(document["harness_version"]),
        completed=bool(document["completed"]),
        ran_at=str(document["ran_at"]),
        evidence_sha256=str(document["evidence_sha256"]),
        protocols_tested=tuple(str(item) for item in protocols),
        runner=str(document.get("runner", "sabiroute-conformance/1")),
        path=path,
    )


def load_records(
    records_dir: Path,
) -> tuple[dict[str, list[ConformanceRecord]], list[RecordProblem]]:
    """Read every record under ``records_dir``, grouped by manifest id.

    Layout is ``<records_dir>/<manifest_id>/<sha256>.json``. A missing
    directory is an empty set, not an error: a registry with no records is a
    registry where everything is ``untested``, which is the truth.
    """

    by_manifest: dict[str, list[ConformanceRecord]] = {}
    problems: list[RecordProblem] = []
    if not records_dir.is_dir():
        return by_manifest, problems

    for path in sorted(records_dir.rglob("*.json")):
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
            record = parse_record(document, path=str(path))
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            problems.append(RecordProblem(path=str(path), reason=str(exc)))
            continue
        by_manifest.setdefault(record.manifest_id, []).append(record)

    for records in by_manifest.values():
        records.sort(key=lambda item: item.ran_at, reverse=True)
    return by_manifest, problems


def derive_badge(
    *,
    manifest_id: str,
    name: str,
    manifest_sha256: str,
    pinned_version: str | None,
    claimed_tested: bool,
    source: str,
    records: Iterable[ConformanceRecord] = (),
) -> Badge:
    """Derive one badge from the evidence, never from the claim.

    ``claimed_tested`` is the manifest's own ``verified_against.status ==
    "tested"``. It is deliberately not sufficient: without a record the badge
    is ``untested``.
    """

    ordered = tuple(sorted(records, key=lambda item: item.ran_at, reverse=True))

    if source == "user":
        return Badge(
            manifest_id=manifest_id,
            name=name,
            badge=BADGE_LOCAL,
            harness_version=pinned_version,
            tested_at=None,
            source=source,
            detail="user-path manifest; not part of the registry",
            records=ordered,
        )

    if not ordered:
        detail = (
            "manifest claims tested but no conformance record exists"
            if claimed_tested
            else "no conformance record exists"
        )
        return Badge(
            manifest_id=manifest_id,
            name=name,
            badge=BADGE_UNTESTED,
            harness_version=pinned_version,
            tested_at=None,
            source=source,
            detail=detail,
            records=(),
        )

    # The newest record decides. A record only earns `verified` when it tested
    # exactly this manifest and exactly the version the manifest pins.
    newest = ordered[0]
    if newest.manifest_sha256 != manifest_sha256:
        return Badge(
            manifest_id=manifest_id,
            name=name,
            badge=BADGE_STALE,
            harness_version=pinned_version,
            tested_at=newest.ran_at,
            source=source,
            detail=(
                "manifest changed since its conformance record "
                f"({newest.manifest_sha256[:12]}… recorded, "
                f"{manifest_sha256[:12]}… current)"
            ),
            records=ordered,
        )
    if pinned_version is not None and newest.harness_version != pinned_version:
        return Badge(
            manifest_id=manifest_id,
            name=name,
            badge=BADGE_STALE,
            harness_version=pinned_version,
            tested_at=newest.ran_at,
            source=source,
            detail=(
                f"record tested harness {newest.harness_version!r}, "
                f"manifest pins {pinned_version!r}"
            ),
            records=ordered,
        )
    if not newest.completed:
        return Badge(
            manifest_id=manifest_id,
            name=name,
            badge=BADGE_STALE,
            harness_version=pinned_version,
            tested_at=newest.ran_at,
            source=source,
            detail="the newest conformance run did not complete",
            records=ordered,
        )
    return Badge(
        manifest_id=manifest_id,
        name=name,
        badge=BADGE_VERIFIED,
        harness_version=pinned_version,
        tested_at=newest.ran_at,
        source=source,
        detail="conformance completed against the pinned version",
        records=ordered,
    )


@dataclass(frozen=True)
class RegistryIndex:
    """The whole registry's badges, plus every record that could not be read."""

    badges: tuple[Badge, ...] = ()
    problems: tuple[RecordProblem, ...] = field(default_factory=tuple)

    def as_dict(self) -> dict[str, Any]:
        return {
            "badges": [badge.as_dict() for badge in self.badges],
            "problems": [
                {"path": problem.path, "reason": problem.reason}
                for problem in self.problems
            ],
        }

    def counts(self) -> dict[str, int]:
        counts = {level: 0 for level in BADGE_ORDER}
        for badge in self.badges:
            counts[badge.badge] = counts.get(badge.badge, 0) + 1
        return counts


def build_index(
    entries: Iterable[Any],
    *,
    records_dir: Path,
) -> RegistryIndex:
    """Build the index from registry entries and the records on disk.

    ``entries`` are ``ManifestEntry`` objects. The index is generated at call
    time and never checked in, so it cannot drift from the manifests it
    describes.
    """

    by_manifest, problems = load_records(records_dir)
    badges: list[Badge] = []
    for entry in entries:
        manifest = entry.manifest
        badges.append(
            derive_badge(
                manifest_id=manifest.id,
                name=manifest.name,
                manifest_sha256=entry.sha256,
                pinned_version=manifest.verified_against.harness_version,
                claimed_tested=manifest.verified_against.is_tested,
                source=entry.source,
                records=by_manifest.get(manifest.id, ()),
            )
        )
    badges.sort(key=lambda item: (BADGE_ORDER.index(item.badge), item.manifest_id))
    return RegistryIndex(badges=tuple(badges), problems=tuple(problems))


def render_index(index: RegistryIndex) -> str:
    """Render the index as a fixed-width table, one row per manifest."""

    headers = ("ID", "NAME", "BADGE", "VERSION", "TESTED AT", "SOURCE")
    rows = [
        (
            badge.manifest_id,
            badge.name,
            badge.badge,
            badge.harness_version or "—",
            badge.tested_at or "—",
            badge.source,
        )
        for badge in index.badges
    ]
    widths = [
        max([len(headers[i])] + [len(row[i]) for row in rows])
        for i in range(len(headers))
    ]
    lines = [
        "  ".join(headers[i].ljust(widths[i]) for i in range(len(headers))).rstrip()
    ]
    lines.append("  ".join("-" * widths[i] for i in range(len(headers))))
    for row in rows:
        lines.append(
            "  ".join(row[i].ljust(widths[i]) for i in range(len(headers))).rstrip()
        )
    for problem in index.problems:
        lines.append(f"! unreadable record {problem.path}: {problem.reason}")
    return "\n".join(lines)


# --- SC-T6-02: earning a record (the write half FS-009 left to callers) ---

RECORD_RUNNER = "sabiroute-conformance/1"


def record_from_evidence(
    evidence: Mapping[str, Any],
    *,
    manifest_id: str,
    manifest_sha256: str,
    harness_version: str,
    protocols_tested: Iterable[str] = (),
    ran_at: str,
    runner: str = RECORD_RUNNER,
) -> ConformanceRecord:
    """Build the FS-009 record for one completed conformance run.

    ``evidence`` is the redacted ``ConformanceEvidence.as_dict()`` mapping;
    its canonical digest becomes the record's ``evidence_sha256``. The
    record refuses (``ValueError``) when the evidence disagrees with the
    manifest identity it claims to certify, when it did not complete, or
    when the version disagrees — a record that does not match its run must
    never be written, because everything downstream would trust it.
    """
    if evidence.get("manifest_id") != manifest_id:
        raise ValueError(
            f"evidence manifest_id {evidence.get('manifest_id')!r} != {manifest_id!r}"
        )
    if evidence.get("manifest_sha256") != manifest_sha256:
        raise ValueError("evidence manifest_sha256 does not match the manifest")
    if evidence.get("harness_version") != harness_version:
        raise ValueError("evidence harness_version does not match the pinned version")
    if evidence.get("completed") is not True:
        raise ValueError("evidence does not show a completed run")
    return ConformanceRecord(
        manifest_id=manifest_id,
        manifest_sha256=manifest_sha256,
        harness_version=harness_version,
        completed=True,
        ran_at=ran_at,
        evidence_sha256=evidence_digest(evidence),
        protocols_tested=tuple(protocols_tested),
        runner=runner,
    )


def write_record(record: ConformanceRecord, records_dir: Path) -> Path:
    """Write one record to ``<records_dir>/<id>/<manifest_sha256>.json``.

    Content-addressed by the manifest sha256 (FS-009 D-2), so a manifest
    edit cannot inherit this record's badge. Returns the written path.
    Rewriting the same manifest sha256 overwrites the identical slot.
    """
    target = records_dir / record.manifest_id / f"{record.manifest_sha256}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(record.as_dict(), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return target


def earn_badge_for_evidence(
    evidence: Mapping[str, Any],
    *,
    manifest_id: str,
    manifest_sha256: str,
    pinned_version: str | None,
    claimed_tested: bool,
    source: str,
    protocols_tested: Iterable[str] = (),
    ran_at: str,
    runner: str = RECORD_RUNNER,
) -> Badge:
    """End-to-end: evidence -> record -> derived badge (never rounds up).

    The badge is derived by :func:`derive_badge` from the very record the
    evidence produced, so ``verified`` is earned by the run — a mismatched
    or incomplete run raises ``ValueError`` instead of earning anything.
    """
    if pinned_version is None:
        raise ValueError("manifest pins no harness_version; cannot earn a badge")
    record = record_from_evidence(
        evidence,
        manifest_id=manifest_id,
        manifest_sha256=manifest_sha256,
        harness_version=pinned_version,
        protocols_tested=protocols_tested,
        ran_at=ran_at,
        runner=runner,
    )
    return derive_badge(
        manifest_id=manifest_id,
        name=manifest_id,
        manifest_sha256=manifest_sha256,
        pinned_version=pinned_version,
        claimed_tested=claimed_tested,
        source=source,
        records=[record],
    )
