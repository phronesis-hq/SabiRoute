"""Phase 2 regressions: the production call sites supply the accepted
Phase 0 provenance verifier through the offline signer wiring, and every
refusal path fails closed (S4-D2-04 / S4R-01 / IDEM-07AR-01). Pure
SQLite + offline fakes, no services, no external calls.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from sabiroute import commands
from sabiroute.config.models import QueueSettings
from sabiroute.provenance import AdmissionRecord, InMemorySigner
from sabiroute.queue import provenance_wiring
from sabiroute.queue.enqueue import maybe_queue
from sabiroute.queue.provenance_wiring import (
    AdmissionProvenanceWiring,
    current_provenance_wiring,
)
from sabiroute.queue.store import QueueStore

FIXED_TIME = datetime(2026, 12, 31, tzinfo=UTC)
FAKE_SECRET = b"phase2-offline-signer-test-key"

BODY: dict[str, Any] = {
    "model": "default",
    "messages": [{"role": "user", "content": "ok"}],
}


def _settings(path: Path, **overrides: Any) -> QueueSettings:
    base: dict[str, Any] = {
        "enabled": True,
        "path": str(path),
        "max_entries": 1000,
        "max_body_bytes": 262144,
        "ttl_hours": 24,
        "max_attempts": 3,
        "auto_drain": False,
    }
    base.update(overrides)
    return QueueSettings(**base)


def _enqueue_row(
    store: QueueStore,
    *,
    queue_id: str = "queue-1",
    key: str = "idem-key",
    now: datetime = FIXED_TIME,
) -> Any:
    return store._enqueue(
        idempotency_key=key,
        scope="scope-1",
        body=BODY,
        ttl_hours=24,
        now=now,
        execution_scope="ordinary",
        admission_origin="ordinary_completion_v1",
        queue_id=queue_id,
    )


def _wiring(**overrides: Any) -> AdmissionProvenanceWiring:
    return AdmissionProvenanceWiring(secret=FAKE_SECRET, **overrides)


def _counting_executor(calls: list[str]) -> Any:
    def executor(entry: Any) -> bool:
        calls.append(str(getattr(entry, "queue_id", "")))
        return True

    return executor


# --- 1. configured offline signer accepted ----------------------------------


def test_configured_offline_signer_accepted(tmp_path: Path) -> None:
    store = QueueStore(tmp_path / "queue.sqlite3")
    entry = _enqueue_row(store)
    wiring = _wiring()
    reference = wiring.admit(entry)
    assert reference is not None
    result = store.drain_one(
        "queue-1",
        commands._replay_entry,
        now=FIXED_TIME,
        provenance_verifier=wiring.call_site_verifier,
    )
    # The claim passed the gate; replay then fails closed without durable
    # PostgreSQL authority, so the row is retained with one recorded
    # attempt (identical to the Phase 1 verified-control behaviour).
    row = store.get("queue-1")
    assert result == "pending"
    assert row is not None and row.attempts == 1


# --- 2. missing record blocks ------------------------------------------------


def test_missing_record_blocks_claim(tmp_path: Path) -> None:
    store = QueueStore(tmp_path / "queue.sqlite3")
    _enqueue_row(store)
    wiring = _wiring()  # installed stack, but nothing admitted
    result = store.drain_one(
        "queue-1",
        commands._replay_entry,
        now=FIXED_TIME,
        provenance_verifier=wiring.call_site_verifier,
    )
    row = store.get("queue-1")
    assert result == "pending"
    assert row is not None and row.attempts == 0


# --- 3. tampered signature blocks ---------------------------------------------


def test_tampered_signature_blocks_claim(tmp_path: Path) -> None:
    store = QueueStore(tmp_path / "queue.sqlite3")
    entry = _enqueue_row(store)
    wiring = _wiring()
    assert wiring.admit(entry) is not None
    binding = wiring.registry_binding("queue-1")
    assert binding is not None
    signed, reference = binding
    tampered = replace(signed, signature="0" * len(signed.signature))
    wiring._registry["queue-1"] = (tampered, reference)
    result = store.drain_one(
        "queue-1",
        commands._replay_entry,
        now=FIXED_TIME,
        provenance_verifier=wiring.call_site_verifier,
    )
    row = store.get("queue-1")
    assert result == "pending"
    assert row is not None and row.attempts == 0


# --- 4. substituted queue id blocks -------------------------------------------


def test_substituted_queue_id_blocks_claim(tmp_path: Path) -> None:
    # Admit queue-1 only; the queue-2 row must not be authorised by it.
    store = QueueStore(tmp_path / "queue.sqlite3")
    entry = _enqueue_row(store)
    other = _enqueue_row(store, queue_id="queue-2", key="idem-key-2")
    wiring = _wiring()
    assert wiring.admit(entry) is not None
    result = store.drain_one(
        other.queue_id,
        commands._replay_entry,
        now=FIXED_TIME,
        provenance_verifier=wiring.call_site_verifier,
    )
    row = store.get(other.queue_id)
    assert result == "pending"
    assert row is not None and row.attempts == 0


# --- 5. stale record binding blocks -------------------------------------------


def test_stale_record_binding_blocks_claim(tmp_path: Path) -> None:
    store = QueueStore(tmp_path / "queue.sqlite3")
    entry = _enqueue_row(store)
    wiring = _wiring()
    assert wiring.admit(entry) is not None
    binding = wiring.registry_binding("queue-1")
    assert binding is not None
    signed, reference = binding
    stale = replace(signed, record=replace(signed.record, body_sha256="f" * 64))
    wiring._registry["queue-1"] = (stale, reference)
    result = store.drain_one(
        "queue-1",
        commands._replay_entry,
        now=FIXED_TIME,
        provenance_verifier=wiring.call_site_verifier,
    )
    row = store.get("queue-1")
    assert result == "pending"
    assert row is not None and row.attempts == 0


# --- 6. conflicting evidence binding refuses admission -------------------------


def test_conflicting_evidence_binding_refuses_admission(tmp_path: Path) -> None:
    # The evidence log must never bind one queue id to two different
    # records: a conflicting append refuses, and the admission site
    # leaves the row unregistered so the call-site verifier blocks it.
    store = QueueStore(tmp_path / "queue.sqlite3")
    entry = _enqueue_row(store)
    wiring = _wiring()
    signer = InMemorySigner(secret=FAKE_SECRET, key_id="phase2-offline-key-v1")
    different_entry = replace(entry, body_sha256="e" * 64)
    different = signer.sign(AdmissionRecord.from_entry(different_entry, admitted_at=FIXED_TIME))
    first_append = wiring._evidence_log.append(different)
    assert first_append.status == "appended"
    # The admission site now tries to bind the *original* record for the
    # same queue id: conflicting append -> refusal -> no registry entry.
    assert wiring.admit(entry) is None
    assert wiring.registry_binding("queue-1") is None
    verification = wiring.verify_entry(entry)
    assert verification.status != "verified"
    # The conflicting pre-binding is still what the log verifies against.
    assert (
        wiring._evidence_log.read("queue-1", different.canonical_record_digest).status == "verified"
    )


# --- 7. configured-but-unavailable components fail closed ----------------------


def test_unavailable_signer_fails_closed(tmp_path: Path) -> None:
    store = QueueStore(tmp_path / "queue.sqlite3")
    entry = _enqueue_row(store)
    wiring = _wiring(signer_available=False)
    assert wiring.admit(entry) is None
    assert wiring.registry_binding("queue-1") is None
    result = store.drain_one(
        "queue-1",
        commands._replay_entry,
        now=FIXED_TIME,
        provenance_verifier=wiring.call_site_verifier,
    )
    row = store.get("queue-1")
    assert result == "pending"
    assert row is not None and row.attempts == 0


def test_unavailable_evidence_log_fails_closed(tmp_path: Path) -> None:
    store = QueueStore(tmp_path / "queue.sqlite3")
    entry = _enqueue_row(store)
    wiring = _wiring(evidence_available=False)
    assert wiring.admit(entry) is None
    assert wiring.verify_entry(entry).status == "not_found"


def test_unavailable_worm_store_fails_closed(tmp_path: Path) -> None:
    store = QueueStore(tmp_path / "queue.sqlite3")
    entry = _enqueue_row(store)
    wiring = _wiring(worm_available=False)
    assert wiring.admit(entry) is None
    assert wiring.verify_entry(entry).status == "not_found"


# --- 8. historical rows stay quarantined, never backfilled ---------------------


def test_historical_row_blocked_not_backfilled(tmp_path: Path) -> None:
    store = QueueStore(tmp_path / "queue.sqlite3")
    _enqueue_row(store)  # a row that predates the wiring: no record exists
    wiring = _wiring()
    calls: list[str] = []
    report = store.drain(
        _counting_executor(calls),
        now=FIXED_TIME,
        provenance_verifier=wiring.call_site_verifier,
    )
    assert report["blocked"] == ["queue-1"]
    assert calls == []
    # No provenance was inferred or written anywhere: the registry is
    # still empty and the row is untouched.
    assert wiring.registry_binding("queue-1") is None
    row = store.get("queue-1")
    assert row is not None and row.state == "pending"


# --- 9. the default installs nothing and grants nothing ------------------------


def test_default_no_wiring_installed_grants_nothing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(provenance_wiring, "_INSTALLED", None)
    assert current_provenance_wiring() is None
    store = QueueStore(tmp_path / "queue.sqlite3")
    _enqueue_row(store)
    # Without an installed wiring the drain call site passes None and the
    # existing containment behaviour is unchanged: no new grant, no new
    # bypass, no new refusal.
    report = store.drain(_counting_executor([]), now=FIXED_TIME, dry_run=True)
    assert [row["queue_id"] for row in report["would_replay"]] == ["queue-1"]
    assert report["blocked"] == []


# --- 10. the admission site binds rows queued through maybe_queue --------------


class _FakePostgresAuthority:
    durable = True

    def ready(self) -> bool:
        return True

    def bind_queue_authority(self, **kwargs: Any) -> tuple[str, dict[str, Any] | None]:
        queue_id = str(kwargs["queue_id"])
        authority = {
            "operation_id": f"operation-{queue_id}",
            "reservation_owner": f"owner-{queue_id}",
            "lease_id": f"lease-{queue_id}",
            "fencing_generation": 1,
            **kwargs,
        }
        return "bound", authority

    def release(self, *args: Any) -> bool:
        return True


_IDENTITY = {
    "organisation_id": "org-a",
    "workspace_id": "ws-a",
    "lineage_id": "lineage-a",
    "key_id": "key-a",
}


def _headers() -> dict[str, str]:
    return {"idempotency-key": "phase2-key"}


def test_admission_site_binds_enqueued_row(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    store = QueueStore(tmp_path / "queue.sqlite3")
    wiring = _wiring()
    monkeypatch.setattr(provenance_wiring, "_INSTALLED", wiring)
    receipt, refusal = maybe_queue(
        settings=_settings(tmp_path / "queue.sqlite3"),
        headers=_headers(),
        body=BODY,
        identity="project-a",
        has_tool_calls=False,
        stream=False,
        store=store,
        now=FIXED_TIME,
        durable_idempotent=False,
        authority_store=_FakePostgresAuthority(),
        authority_identity=_IDENTITY,
    )
    assert refusal is None
    assert receipt is not None
    binding = wiring.registry_binding(receipt.queue_id)
    assert binding is not None
    signed, _reference = binding
    assert signed.record.queue_id == receipt.queue_id
    assert wiring.verify_entry(store.get(receipt.queue_id)).status == "verified"


def test_admission_site_refuses_when_signer_unavailable(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    store = QueueStore(tmp_path / "queue.sqlite3")
    wiring = _wiring(signer_available=False)
    monkeypatch.setattr(provenance_wiring, "_INSTALLED", wiring)
    receipt, refusal = maybe_queue(
        settings=_settings(tmp_path / "queue.sqlite3"),
        headers=_headers(),
        body=BODY,
        identity="project-a",
        has_tool_calls=False,
        stream=False,
        store=store,
        now=FIXED_TIME,
        durable_idempotent=False,
        authority_store=_FakePostgresAuthority(),
        authority_identity=_IDENTITY,
    )
    # Fail closed: no receipt, the caller keeps its original error, and
    # any row left behind can never be claimed.
    assert receipt is None
    assert refusal == "provenance_unavailable"
    for entry in store.entries(state="pending"):
        assert wiring.verify_entry(entry).status == "not_found"


# --- 11. the CLI drain call site supplies the installed verifier ---------------


def test_cli_drain_call_site_blocks_unadmitted_row(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    db_path = tmp_path / "queue.db"
    store = QueueStore(db_path)
    _enqueue_row(store, now=datetime.now(UTC))  # historical: no record
    wiring = _wiring()
    monkeypatch.setattr(provenance_wiring, "_INSTALLED", wiring)
    monkeypatch.setattr(
        "sabiroute.config.loader.load_config",
        lambda: type("C", (), {"queue": _settings(db_path)})(),
    )
    code = commands.dispatch(["queue", "drain"])
    assert code == commands.EXIT_OK
    row = store.get("queue-1")
    assert row is not None and row.attempts == 0  # claimed by nothing


def test_cli_drain_call_site_claims_admitted_row(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    db_path = tmp_path / "queue.db"
    store = QueueStore(db_path)
    entry = _enqueue_row(store, now=datetime.now(UTC))
    wiring = _wiring()
    assert wiring.admit(entry) is not None
    monkeypatch.setattr(provenance_wiring, "_INSTALLED", wiring)
    monkeypatch.setattr(
        "sabiroute.config.loader.load_config",
        lambda: type("C", (), {"queue": _settings(db_path)})(),
    )
    code = commands.dispatch(["queue", "drain"])
    assert code == commands.EXIT_OK
    row = store.get("queue-1")
    # The claim passed the gate; delivery still fails closed without
    # durable authority, so the row is retained with one attempt.
    assert row is not None and row.attempts == 1
