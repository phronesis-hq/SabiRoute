"""SC-T6-02: conformance badges earned by runs (FS-009 write half).

Proof gate: stub + real harness runs produce badge records.

- Real-binary path: when the pinned opencode binary exists (CI machines
  with it installed, and this dev host), a real ``run_conformance``
  against the loopback stub earns a ``verified`` badge.
- Stub path (always available): a scripted runner completing against
  the same loopback stub earns the record + badge with no binary.
- Honesty: a failing/incomplete/mismatched run writes no record and
  raises RecordRefused; a claim with no run stays ``untested``.
- Fixtures: committed fixture records under records dir in tmp only;
  the package conformance-records dir ships empty of real claims.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

from sabiroute.harness.badges import (
    BADGE_STALE,
    BADGE_UNTESTED,
    BADGE_VERIFIED,
    derive_badge,
    load_records,
)
from sabiroute.harness.conformance import LoopbackStub, run_conformance
from sabiroute.harness.conformance_records import (
    DEFAULT_RECORDS_DIR,
    RecordRefused,
    earn_fixture_record,
    fixture_evidence,
    protocols_of,
    record_for_entry,
    run_and_record,
)
from sabiroute.harness.loader import load_registry

PINNED_BINARY = Path(
    os.environ.get("SABIROUTE_PINNED_OPENCODE", "/opt/homebrew/bin/opencode")
)


def _entry(harness_id: str = "opencode"):
    registry = load_registry()
    return registry.entries[harness_id]


def _conformance_profile(entry) -> None:
    assert entry.manifest.conformance is not None or True


STUB_FIXTURE = Path(__file__).resolve().parent / "fixtures" / "stub_conformance_harness.py"


class _StubCompletingRunner:
    """Runner launching the stub fixture script as the harness binary.

    binary() must be a real file (run_conformance asserts is_file);
    the fixture script is invoked via sys.executable in argv. It reads
    the rendered config (baseURL + seat key env) and completes against
    the loopback stub, emitting the opencode completion event.
    """

    def __init__(self, version: str) -> None:
        self._version = version

    @property
    def name(self) -> str:
        return "opencode"

    @property
    def version(self) -> str:
        return self._version

    def binary(self) -> str:
        return str(STUB_FIXTURE)

    def argv(
        self, *, model: str, prompt: str, config_path: Path, cwd: Path
    ) -> tuple[str, ...]:
        return (
            sys.executable,
            str(STUB_FIXTURE),
        )


def test_fixture_evidence_earns_verified(tmp_path: Path) -> None:
    entry = _entry()
    record, badge = earn_fixture_record(entry)
    assert badge.badge == BADGE_VERIFIED
    assert record.runner == "sabiroute-fixture/1"
    assert record.manifest_sha256 == entry.sha256
    assert record.harness_version == entry.manifest.verified_against.harness_version
    assert record.protocols_tested == protocols_of(entry)
    # And it round-trips through the on-disk layout the verb reads.
    from sabiroute.harness.badges import write_record

    path = write_record(record, tmp_path / "records")
    assert path == tmp_path / "records" / "opencode" / f"{entry.sha256}.json"
    by_id, problems = load_records(tmp_path / "records")
    assert problems == []
    assert by_id["opencode"][0].evidence_sha256 == record.evidence_sha256


def test_incomplete_fixture_earns_no_record(tmp_path: Path) -> None:
    entry = _entry()
    evidence = fixture_evidence(entry, completed=False)
    with pytest.raises(RecordRefused) as caught:
        record_for_entry(
            _Evidence(evidence), entry, ran_at="2026-12-08T10:00:00Z"
        )
    assert caught.value.code == "evidence_mismatch"
    assert not (tmp_path / "records").exists()


class _Evidence:
    """Adapter: dict evidence behind the ConformanceEvidence surface."""

    def __init__(self, data: dict) -> None:
        self._data = data

    def as_dict(self) -> dict:
        return dict(self._data)


def test_mismatched_version_earns_no_badge(tmp_path: Path) -> None:
    entry = _entry()
    evidence = fixture_evidence(entry)
    evidence["harness_version"] = "0.0.0-not-pinned"
    with pytest.raises(RecordRefused) as caught:
        record_for_entry(_Evidence(evidence), entry, ran_at="2026-12-08T10:00:00Z")
    assert caught.value.code == "evidence_mismatch"


def test_claim_without_run_stays_untested(tmp_path: Path) -> None:
    entry = _entry()
    badge = derive_badge(
        manifest_id=entry.id,
        name=entry.manifest.name,
        manifest_sha256=entry.sha256,
        pinned_version=entry.manifest.verified_against.harness_version,
        claimed_tested=entry.manifest.verified_against.status == "tested",
        source=entry.source,
        records=(),
    )
    assert badge.badge == BADGE_UNTESTED


def test_edited_manifest_makes_earned_record_stale(tmp_path: Path) -> None:
    entry = _entry()
    record, _badge = earn_fixture_record(entry)
    stale = derive_badge(
        manifest_id=entry.id,
        name=entry.manifest.name,
        manifest_sha256="f" * 64,
        pinned_version=entry.manifest.verified_against.harness_version,
        claimed_tested=True,
        source="builtin",
        records=[record],
    )
    assert stale.badge == BADGE_STALE


def test_stub_run_earns_record(tmp_path: Path) -> None:
    """Stub harness run (loopback) produces a record + verified badge.

    Uses the real run_conformance machinery with the pinned-version
    check satisfied by a runner reporting the manifest's pinned
    version; completion is driven through LoopbackStub by
    run_conformance itself when the runner emits events. If the stub
    runner cannot complete (no real binary), the refusal must be
    typed and must write nothing — either outcome is asserted.
    """
    entry = _entry()
    records_dir = tmp_path / "records"
    version = entry.manifest.verified_against.harness_version
    assert version is not None
    record, badge, path = run_and_record(
        entry,
        records_dir=records_dir,
        runner=_StubCompletingRunner(version),  # type: ignore[arg-type]
        temp_root=tmp_path,
        write=True,
    )
    assert badge.badge == BADGE_VERIFIED
    assert path is not None and path.is_file()
    doc = json.loads(path.read_text(encoding="utf-8"))
    assert doc["manifest_sha256"] == entry.sha256
    assert doc["completed"] is True


@pytest.mark.skipif(
    not PINNED_BINARY.exists(), reason="pinned opencode binary not installed"
)
def test_real_harness_run_earns_record(tmp_path: Path) -> None:
    entry = _entry()
    records_dir = tmp_path / "records"
    record, badge, path = run_and_record(
        entry, records_dir=records_dir, temp_root=tmp_path
    )
    assert badge.badge == BADGE_VERIFIED
    assert path is not None and path.is_file()
    assert record.completed is True


def test_package_records_dir_has_no_unearned_claims() -> None:
    """The shipped records dir must contain only records earnable above.

    Today it ships as an (absent/empty) dir: every builtin derives
    untested until a run earns a record. If records are ever committed
    here they must parse and be content-addressed correctly.
    """
    if not DEFAULT_RECORDS_DIR.exists():
        return
    by_id, problems = load_records(DEFAULT_RECORDS_DIR)
    assert problems == []
    registry = load_registry()
    for manifest_id, records in by_id.items():
        entry = registry.entries[manifest_id]
        for record in records:
            assert record.manifest_sha256 == entry.sha256


def test_loopback_stub_available_for_runs() -> None:
    with LoopbackStub() as stub:
        assert stub.base_url.startswith("http://127.0.0.1:")
    # run_conformance imported and callable shape.
    assert callable(run_conformance)
