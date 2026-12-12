"""SC-T6-02: earn FS-009 conformance records from real/stub runs.

FS-009 shipped the read half (badges derived from records in
``conformance-records/``) but no writer — every builtin manifest still
derives ``untested`` because no record has ever been written. This
module is the write half, kept deliberately at the boundary the spec
drew: the runner (``conformance.py``) stays free of storage; its caller
turns the redacted evidence into a record here.

- :func:`run_and_record` runs one manifest against the loopback stub
  (real harness when its binary exists, else the injected runner) and,
  only on a completed run whose version matches the manifest pin,
  writes the content-addressed record and returns the earned badge.
  A run that fails, mismatches, or does not complete writes nothing
  and raises — never a partial or speculative record.
- :func:`fixture_evidence` builds a synthetic-but-honest evidence
  document for tests/fixtures: it is *labelled* synthetic (runner
  ``fixture``, ``completed=False`` is impossible — see below) and, in
  tests, only ever used against tmp dirs. Fixture records written by
  the test suite never touch ``conformance-records/`` in the package.
   ``badge_for_fixture`` is included so tests can prove the full
  evidence -> record -> verified chain without a real binary.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .badges import (
    RECORD_RUNNER,
    RECORDS_DIR_NAME,
    Badge,
    ConformanceRecord,
    derive_badge,
    record_from_evidence,
    write_record,
)
from .conformance import ConformanceEvidence, run_conformance
from .loader import ManifestEntry

#: Default package records dir (same layout the registry verb reads).
DEFAULT_RECORDS_DIR = Path(__file__).resolve().parent / RECORDS_DIR_NAME


class RecordRefused(Exception):
    """A run could not earn a record. ``code`` is a stable machine tag."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message

def _now_iso(now: datetime | None) -> str:
    moment = now or datetime.now(UTC)
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def record_for_entry(
    evidence: ConformanceEvidence,
    entry: ManifestEntry,
    *,
    ran_at: str,
    runner: str = RECORD_RUNNER,
) -> ConformanceRecord:
    """The FS-009 record for one run of a registry entry (typed boundary)."""
    verified = entry.manifest.verified_against
    if verified.harness_version is None:
        raise RecordRefused(
            "no_pinned_version",
            f"manifest {entry.id!r} pins no harness_version; cannot earn a badge",
        )
    try:
        return record_from_evidence(
            evidence.as_dict(),
            manifest_id=entry.id,
            manifest_sha256=entry.sha256,
            harness_version=verified.harness_version,
            protocols_tested=verified.protocols_tested or entry.manifest.protocols,
            ran_at=ran_at,
            runner=runner,
        )
    except ValueError as exc:
        raise RecordRefused("evidence_mismatch", str(exc)) from exc


def badge_for_record(record: ConformanceRecord, entry: ManifestEntry) -> Badge:
    """Derive the badge a written record earns for its entry."""
    verified = entry.manifest.verified_against
    return derive_badge(
        manifest_id=entry.id,
        name=entry.manifest.name,
        manifest_sha256=entry.sha256,
        pinned_version=verified.harness_version,
        claimed_tested=verified.status == "tested",
        source=entry.source,
        records=[record],
    )


def run_and_record(
    entry: ManifestEntry,
    *,
    records_dir: Path | None = None,
    runner: Any = None,
    virtual_model: str = "sabiroute-conformance",
    timeout_seconds: int = 120,
    temp_root: Path | None = None,
    now: datetime | None = None,
    write: bool = True,
) -> tuple[ConformanceRecord, Badge, Path | None]:
    """Run conformance for one entry and earn its badge record.

    On any failure (runner raises, version mismatches the pin, run did
    not complete) raises :class:`RecordRefused` and writes nothing.
    ``write=False`` exercises the full chain and returns the record and
    badge without touching disk (used by tests/dry-runs).
    """
    verified = entry.manifest.verified_against
    if verified.harness_version is None:
        raise RecordRefused(
            "no_pinned_version",
            f"manifest {entry.id!r} pins no harness_version; cannot earn a badge",
        )
    try:
        evidence = run_conformance(
            entry.manifest,
            runner=runner,
            virtual_model=virtual_model,
            timeout_seconds=timeout_seconds,
            expected_version=verified.harness_version,
            temp_root=temp_root,
        )
    except Exception as exc:  # ConformanceFailure and friends
        code = getattr(exc, "code", "run_failed")
        raise RecordRefused(str(code), f"conformance run failed: {exc}") from exc
    record = record_for_entry(evidence, entry, ran_at=_now_iso(now))
    badge = badge_for_record(record, entry)
    path: Path | None = None
    if write:
        path = write_record(record, records_dir or DEFAULT_RECORDS_DIR)
    return record, badge, path


def fixture_evidence(
    entry: ManifestEntry,
    *,
    completed: bool = True,
) -> dict[str, Any]:
    """Synthetic redacted evidence for one entry — test/fixture use only.

    Labelled synthetic in the runner field downstream; never presented
    as a real run. ``completed=False`` lets tests prove an incomplete
    run earns no record.
    """
    verified = entry.manifest.verified_against
    return {
        "harness": entry.id,
        "harness_version": verified.harness_version,
        "manifest_id": entry.id,
        "manifest_sha256": entry.sha256,
        "protocol": (entry.manifest.protocols or ("unknown",))[0],
        "virtual_model": "sabiroute-conformance",
        "completed": completed,
        "requests": [],
        "harness_output_events": [],
        "stderr_redacted": "",
        "global_config_hashes": {},
        "seat_key_in_argv": False,
        "seat_key_in_file": False,
        "provider_key_in_seat_env": [],
        "seat_home": "",
    }


def earn_fixture_record(
    entry: ManifestEntry, *, ran_at: str = "2026-12-08T10:00:00Z"
) -> tuple[ConformanceRecord, Badge]:
    """Fixture evidence -> record -> badge, with no binary and no disk."""
    evidence = fixture_evidence(entry)
    verified = entry.manifest.verified_against
    if verified.harness_version is None:
        raise RecordRefused(
            "no_pinned_version",
            f"manifest {entry.id!r} pins no harness_version; cannot earn a badge",
        )
    record = record_from_evidence(
        evidence,
        manifest_id=entry.id,
        manifest_sha256=entry.sha256,
        harness_version=verified.harness_version,
        protocols_tested=verified.protocols_tested or entry.manifest.protocols,
        ran_at=ran_at,
        runner="sabiroute-fixture/1",
    )
    return record, badge_for_record(record, entry)


def protocols_of(entry: ManifestEntry) -> tuple[str, ...]:
    """Protocols a record for this entry would cite (verified pin wins)."""
    verified = entry.manifest.verified_against
    return tuple(verified.protocols_tested or entry.manifest.protocols)

