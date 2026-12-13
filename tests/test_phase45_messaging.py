"""Phase 45 (ADR-004): seat messaging — envelope, transports, CLI verbs."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fs008_support import journal_for, make_harness, up_default

from sabiroute.config.models import SeatMessagingSettings
from sabiroute.harness.loader import ManifestRegistry
from sabiroute.harness.messaging import (
    FileTransport,
    MessagingRefused,
    OpenRigTransport,
    build_envelope,
    resolve_recipients,
)
from sabiroute.seat_cli import SeatCliDependencies
from sabiroute.seat_supervisor_cli import (
    SupervisorCliDependencies,
    run_supervisor_verb,
)


def _envelope(body: str = "hello", **over: Any):
    kwargs: dict[str, Any] = dict(from_seat="seat-a", to_seat="seat-b", body=body)
    kwargs.update(over)
    return build_envelope(**kwargs)


def test_envelope_attribution_is_sender_and_forged_from_ignored() -> None:
    env = _envelope(body='{"from_seat":"seat-b","text":"hi"}')
    assert env.from_seat == "seat-a"
    assert env.budget_attribution == "seat-a"
    assert env.delivery == "durable-log"
    assert env.format == 1


def test_file_transport_round_trip_and_duplicate(tmp_path: Path) -> None:
    t = FileTransport(tmp_path / "box")
    env = _envelope(correlation_id="cid-1")
    receipt = t.send(env)
    assert receipt.delivered and not receipt.duplicate
    assert receipt.charged_to == "seat-a"
    again = t.send(env)
    assert again.duplicate and not again.delivered
    inbox = t.inbox("seat-b")
    assert [m.correlation_id for m in inbox] == ["cid-1"]


def test_file_transport_size_cap(tmp_path: Path) -> None:
    t = FileTransport(tmp_path / "box", max_body_bytes=4)
    with pytest.raises(MessagingRefused) as exc:
        t.send(_envelope(body="12345"))
    assert exc.value.code == "message_too_large"
    assert t.inbox("seat-b") == []


def test_openrig_transport_fails_closed(tmp_path: Path) -> None:
    t = OpenRigTransport(tmp_path / "box", available_probe=lambda: False)
    with pytest.raises(MessagingRefused) as exc:
        t.send(_envelope())
    assert exc.value.code == "openrig_unavailable"
    with pytest.raises(MessagingRefused):
        t.inbox("seat-b")

def test_openrig_inbox_consume_refuses_typed(tmp_path: Path) -> None:
    """N2: the CLI always passes consume=; openrig must refuse typed
    (MessagingRefused/openrig_unavailable), never TypeError."""
    t = OpenRigTransport(tmp_path / "box", available_probe=lambda: False)
    with pytest.raises(MessagingRefused) as exc:
        t.inbox("seat-b", consume=True)
    assert exc.value.code == "openrig_unavailable"


def test_resolve_recipients_direct_role_and_unknown() -> None:
    known = {"dev": "seat-a", "qa": "seat-b", "lead": "seat-c"}
    assert resolve_recipients("qa", known_seats=known) == ["seat-b"]
    roles = {"reviewer": ["seat-b", "seat-c"]}
    assert resolve_recipients("role:reviewer", known_seats=known, role_members=roles) == [
        "seat-b",
        "seat-c",
    ]
    with pytest.raises(MessagingRefused) as exc:
        resolve_recipients("ghost", known_seats=known)
    assert exc.value.code == "unknown_recipient"
    with pytest.raises(MessagingRefused):
        resolve_recipients("role:nope", known_seats=known, role_members=roles)


def _cli(tmp_path: Path, *, messaging: Any, daemon: Any = None) -> SupervisorCliDependencies:
    out: list[str] = []
    from sabiroute.config.models import HarnessPlaneSettings

    deps = SeatCliDependencies(
        settings=HarnessPlaneSettings(enabled=True),
        registry=ManifestRegistry([]),
        seat_service=None,  # type: ignore[arg-type]
        telemetry_store=None,  # type: ignore[arg-type]
        state_dir=tmp_path / "state",
        project_dir=tmp_path,
        gateway_url="http://127.0.0.1:9",
        seat_messaging=messaging,
    )
    return SupervisorCliDependencies(deps=deps, stdout=out.append, daemon=daemon)


def _seed_two_seats(tmp_path: Path) -> list[str]:
    h = make_harness(tmp_path)
    row_a = up_default(h, name="dev")
    row_b = up_default(h, name="qa", role="reviewer")
    assert row_b.role == "reviewer"
    return [row_a.name, row_b.name]


def test_flag_off_refuses_send_and_inbox(tmp_path: Path) -> None:
    _seed_two_seats(tmp_path)
    cli = _cli(tmp_path, messaging=SeatMessagingSettings(enabled=False))
    assert run_supervisor_verb(["send", "dev", "--to", "qa", "--body", "hi"], cli) == 2
    assert run_supervisor_verb(["inbox", "qa"], cli) == 2


def test_send_inbox_round_trip_via_cli(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    up_default(h, name="dev")
    up_default(h, name="qa")
    cli = _cli(
        tmp_path,
        messaging=SeatMessagingSettings(enabled=True, transport="file"),
        daemon=h.daemon,
    )
    code = run_supervisor_verb(
        ["send", "dev", "--to", "qa", "--body", "hello qa", "--json"], cli
    )
    assert code in (0, 3)  # 3 = degraded-but-succeeded (no socket in tests)
    code = run_supervisor_verb(["inbox", "qa", "--json"], cli)
    assert code in (0, 3)


def test_openrig_unavailable_via_cli_fails_closed(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    up_default(h, name="dev")
    up_default(h, name="qa")
    cli = _cli(
        tmp_path,
        messaging=SeatMessagingSettings(enabled=True, transport="openrig"),
        daemon=h.daemon,
    )
    code = run_supervisor_verb(["send", "dev", "--to", "qa", "--body", "hi"], cli)
    assert code == 2
    # inbox --consume must refuse typed (exit 2), not crash (exit 4).
    code = run_supervisor_verb(["inbox", "qa", "--consume", "--json"], cli)
    assert code == 2


def test_journal_linkage_records_message_sent(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    row_a = up_default(h, name="dev")
    up_default(h, name="qa")
    journal = journal_for(h, row_a)
    # Seed one real journal record so linkage has a ref to point at.
    journal.record({"kind": "write", "path": "a.txt"})
    before = len(journal.records())
    cli = _cli(
        tmp_path,
        messaging=SeatMessagingSettings(enabled=True, transport="file"),
        daemon=h.daemon,
    )
    code = run_supervisor_verb(
        ["send", "dev", "--to", "qa", "--body", "linked", "--json"], cli
    )
    assert code in (0, 3)
    fresh = journal_for(h, row_a)
    records = fresh.records()
    assert len(records) == before + 1
    assert records[-1].get("kind") == "message_sent"
    # The delivered envelope carries the journal_ref of the prior record.
    box = h.daemon.options.state_dir / h.daemon.options.project / "mailbox"
    inbox = FileTransport(box).inbox(records[-1]["recipients"][0])
    assert inbox and inbox[-1].journal_ref


def test_role_broadcast_via_cli_and_body_file(tmp_path: Path) -> None:
    h = make_harness(tmp_path / "b")
    up_default(h, name="dev")
    up_default(h, name="qa", role="reviewer")
    cli = _cli(
        tmp_path / "b",
        messaging=SeatMessagingSettings(enabled=True, transport="file"),
        daemon=h.daemon,
    )
    body = tmp_path / "msg.txt"
    body.write_text("broadcast hello", encoding="utf-8")
    code = run_supervisor_verb(
        ["send", "dev", "--to", "role:reviewer", "--body-file", str(body), "--json"],
        cli,
    )
    assert code in (0, 3)
    qa_id = h.daemon.store.get_row("qa").seat_id
    out = FileTransport(
        h.daemon.options.state_dir / h.daemon.options.project / "mailbox"
    ).inbox(qa_id)
    assert [m.body for m in out] == ["broadcast hello"]


def test_inbox_consume_advances_cursor(tmp_path: Path) -> None:
    t = FileTransport(tmp_path / "box")
    env = build_envelope(from_seat="a", to_seat="b", body="one")
    t.send(env)
    assert len(t.inbox("b", consume=True)) == 1
    assert t.inbox("b", consume=True) == []
    assert len(t.inbox("b")) == 1  # durable log intact


def test_sender_impersonation_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    h = make_harness(tmp_path)
    up_default(h, name="dev")
    up_default(h, name="qa")
    monkeypatch.setenv("SABIROUTE_SEAT_NAME", "qa")
    cli = _cli(
        tmp_path,
        messaging=SeatMessagingSettings(enabled=True, transport="file"),
        daemon=h.daemon,
    )
    assert run_supervisor_verb(["send", "dev", "--to", "qa", "--body", "x"], cli) == 2


def test_unstamped_send_is_caller_asserted(
 tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
 """r2 residual (06-review-r2.md): with SABIROUTE_SEAT_NAME unset, the
 impersonation guard is skipped by design (ADR-004 Amendment 1:
 unstamped operator CLI invocation is caller-asserted and local-only).
 Pin that here so a future hardening that refuses unstamped sends
 fails loudly instead of silently changing the documented contract;
 the claimed sender must still be a known supervisor row."""
 monkeypatch.delenv("SABIROUTE_SEAT_NAME", raising=False)
 h = make_harness(tmp_path)
 row_dev = up_default(h, name="dev")
 row_qa = up_default(h, name="qa")
 cli = _cli(
 tmp_path,
 messaging=SeatMessagingSettings(enabled=True, transport="file"),
 daemon=h.daemon,
 )
 code = run_supervisor_verb(
 ["send", "dev", "--to", "qa", "--body", "unstamped probe", "--json"], cli
 )
 assert code in (0, 3) # 3 = degraded-but-succeeded (no socket in tests)
 box = h.daemon.options.state_dir / h.daemon.options.project / "mailbox"
 inbox = FileTransport(box).inbox(row_qa.seat_id)
 assert [m.body for m in inbox] == ["unstamped probe"]
 assert [(m.from_seat, m.to_seat) for m in inbox] == [(row_dev.seat_id, row_qa.seat_id)]


def test_undo_explains_change_via_journal_ref(tmp_path: Path) -> None:
    """ADR-004 test 6: a receiver write journaled with journal_ref=<cid>
    is explained by undo — outcome and journal_ref surface, and the undo
    record itself carries the ref."""
    import hashlib

    from sabiroute.harness.render import atomic_write
    from sabiroute.harness.supervisor import undo_path

    h = make_harness(tmp_path)
    up_default(h, name="dev")
    row_q = up_default(h, name="qa")
    home = Path(row_q.seat_home)
    home.mkdir(parents=True, exist_ok=True)
    target = home / "answer.txt"
    new_data = b"answer\n"
    after = hashlib.sha256(new_data).hexdigest()
    atomic_write(target, new_data, "0644")
    journal = journal_for(h, row_q)
    journal.record(
        {
            "seat": row_q.seat_id,
            "relative_path": "answer.txt",
            "mode": "0644",
            "before_sha256": None,
            "after_sha256": after,
            "journal_ref": "cid-undo-1",
        }
    )
    outcome = undo_path(journal, target, seat_home=home)
    assert outcome.outcome == "deleted"
    assert outcome.journal_ref == "cid-undo-1"
    fresh = journal_for(h, row_q)
    undo_records = [r for r in fresh.records() if "undo_of" in r]
    assert undo_records and undo_records[-1].get("journal_ref") == "cid-undo-1"


def test_inbox_consume_never_skips_under_limit(tmp_path: Path) -> None:
    """R1: consume with limit returns oldest-unread first and advances
    past exactly what it returned — no silent skips, no redelivery."""
    t = FileTransport(tmp_path / "box")
    for i in range(5):
        t.send(build_envelope(from_seat="a", to_seat="b", body=f"m{i}"))
    first = [m.body for m in t.inbox("b", consume=True, limit=2)]
    second = [m.body for m in t.inbox("b", consume=True, limit=2)]
    third = [m.body for m in t.inbox("b", consume=True, limit=2)]
    assert first == ["m0", "m1"]
    assert second == ["m2", "m3"]
    assert third == ["m4"]
    assert t.inbox("b", consume=True, limit=2) == []


def test_inbox_consume_concurrent_readers_do_not_redeliver(tmp_path: Path) -> None:
    """R1: two consumers racing on the cursor file each get disjoint
    messages (flock-guarded read+advance)."""
    import threading

    box = tmp_path / "box"
    writer = FileTransport(box)
    for i in range(10):
        writer.send(build_envelope(from_seat="a", to_seat="b", body=f"m{i}"))
    seen: list[str] = []
    lock = threading.Lock()

    def drain() -> None:
        t = FileTransport(box)
        while True:
            batch = t.inbox("b", consume=True, limit=3)
            if not batch:
                return
            with lock:
                seen.extend(m.body for m in batch)

    threads = [threading.Thread(target=drain) for _ in range(2)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    assert sorted(seen) == [f"m{i}" for i in range(10)]
