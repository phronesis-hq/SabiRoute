"""SC-T5-05: knowledge handoff — verified findings, not conversations.

Proof bar: a finding citing a verified receipt crosses teams under
policy and is stored sealed; conversation-shaped payloads and
unverified claims refuse; producer/consumer outside the fail-closed
allowlist refuses by name; a tampered packet refuses to be served.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fs008_support import make_harness, up_default

import sabiroute.seat_supervisor_cli as cli_mod
from sabiroute.harness.knowledge import (
    Finding,
    KnowledgeRefused,
    SharePolicy,
    judge_share,
    plan_finding,
    seal_packet,
    verify_packet,
)
from sabiroute.harness.receipts import issue_receipt
from sabiroute.seat_supervisor_cli import SupervisorCliDependencies, run_supervisor_verb

POLICY = SharePolicy(
    allowed_producer_teams=("research",),
    allowed_consumer_teams=("support",),
    forbidden_markers=("secret",),
)

def _finding(**kw):
    base = dict(
        finding_id="F-1", title="Retry storm cause",
        body="Gateway retried without backoff under load.",
        producer_seat="dev", producer_team="research",
        evidence=[{"kind": "receipt", "ref": "a" * 64}],
    )
    base.update(kw)
    return plan_finding(**base)

# --- core ---------------------------------------------------------------------

def test_finding_without_evidence_refuses() -> None:
    with pytest.raises(KnowledgeRefused) as exc:
        _finding(evidence=[])
    assert exc.value.code == "unverified_finding"

def test_conversation_payload_refused_by_name() -> None:
    with pytest.raises(KnowledgeRefused) as exc:
        _finding(extra={"transcript": "seat said ..."})
    assert exc.value.code == "conversation_payload"
    assert exc.value.extra["key"] == "transcript"

def test_policy_is_fail_closed() -> None:
    finding = _finding()
    assert judge_share(finding, "support", None).code == "no_policy"
    assert judge_share(finding, "ops", POLICY).code == "consumer_not_allowed"
    outsider = _finding(producer_team="marketing")
    assert judge_share(outsider, "support", POLICY).code == \
        "producer_not_allowed"
    marked = _finding(body="contains a secret token")
    assert judge_share(marked, "support", POLICY).code == "forbidden_marker"
    assert judge_share(finding, "support", POLICY).ok

def test_packet_checksum_detects_tampering() -> None:
    packet = seal_packet(
        _finding(), consumer_team="support", shared_by="dev",
        shared_at="2026-12-13T00:00:00+00:00")
    assert verify_packet(packet).ok
    tampered = Finding(**{**packet.finding.payload(),
                          "evidence": packet.finding.evidence,
                          "tags": packet.finding.tags,
                          "extra": {}})
    tampered = Finding(
        finding_id="F-1", title="Retry storm cause",
        body="rewritten after sealing",
        producer_seat="dev", producer_team="research",
        evidence=packet.finding.evidence)
    from sabiroute.harness.knowledge import KnowledgePacket

    forged = KnowledgePacket(
        finding=tampered, consumer_team="support", shared_by="dev",
        shared_at=packet.shared_at, checksum=packet.checksum)
    verdict = verify_packet(forged)
    assert not verdict.ok
    assert verdict.code == "checksum_mismatch"

# --- CLI ----------------------------------------------------------------------

def _cli(h, tmp_path: Path, lines: list[str]) -> SupervisorCliDependencies:
    from test_sc_t3_08_elastic import _cli_deps

    return SupervisorCliDependencies(
        deps=_cli_deps(h, tmp_path), stdout=lines.append, daemon=h.daemon)

def _run(h, tmp_path: Path, argv: list[str]) -> tuple[int, dict, list[str]]:
    lines: list[str] = []
    code = run_supervisor_verb(argv, _cli(h, tmp_path, lines))
    payload = json.loads(lines[-1]) if lines and lines[-1].startswith("{") else {}
    return code, payload, lines

def _share_argv(receipt_id: str, team: str = "support") -> list[str]:
    return [
        "knowledge", "share", "F-1",
        "--title", "Retry storm cause",
        "--body", "Gateway retried without backoff under load.",
        "--from-seat", "dev", "--from-team", "research",
        "--to-team", team,
        "--receipt", receipt_id,
        "--allow-producer", "research",
        "--allow-consumer", "support",
        "--json",
    ]

def _setup_receipt(h, tmp_path: Path) -> str:
    from sabiroute.harness.render import Journal

    row = h.daemon.store.get_row("dev")
    jpath = h.daemon._journal_dir / f"{row.seat_id}.jsonl"
    records = Journal(jpath).records() if jpath.is_file() else ()
    receipt = issue_receipt(
        seat_id="dev", run_id="run-1", journal_records=records,
        samples=(), issued_at=h.clock.now())
    receipt_dir = h.daemon.options.state_dir / "receipts"
    receipt_dir.mkdir(parents=True, exist_ok=True)
    (receipt_dir / f"{receipt.receipt_id}.json").write_text(
        json.dumps(receipt.as_dict(), indent=2), encoding="utf-8")
    return receipt.receipt_id

def test_cli_share_show_roundtrip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli_mod, "_socket_up", lambda d: True)
    h = make_harness(tmp_path)
    up_default(h, name="dev")
    receipt_id = _setup_receipt(h, tmp_path)
    code, packet, _lines = _run(h, tmp_path, _share_argv(receipt_id))
    assert code == 0, packet
    assert packet["consumer_team"] == "support"
    assert packet["finding"]["evidence"] == [
        {"kind": "receipt", "ref": receipt_id}]
    assert packet["checksum"]

    code, shown, _lines = _run(h, tmp_path, ["knowledge", "show", "F-1", "--json"])
    assert code == 0, shown
    assert shown["checksum"] == packet["checksum"]

    code, payload, _lines = _run(h, tmp_path, ["knowledge", "list", "--json"])
    assert code == 0
    assert len(payload["knowledge"]) == 1

def test_cli_consumer_outside_policy_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli_mod, "_socket_up", lambda d: True)
    h = make_harness(tmp_path)
    up_default(h, name="dev")
    receipt_id = _setup_receipt(h, tmp_path)
    code, _packet, lines = _run(h, tmp_path, _share_argv(receipt_id, team="ops"))
    assert code == 2
    assert lines[-1].startswith("consumer_not_allowed:")

def test_cli_unverified_receipt_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli_mod, "_socket_up", lambda d: True)
    h = make_harness(tmp_path)
    up_default(h, name="dev")
    code, _packet, lines = _run(h, tmp_path, _share_argv("b" * 64))
    assert code == 2
    assert lines[-1].startswith("receipt_not_found:")

def test_cli_no_evidence_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli_mod, "_socket_up", lambda d: True)
    h = make_harness(tmp_path)
    up_default(h, name="dev")
    argv = [a for a in _share_argv("a" * 64) if a not in {"--receipt", "a" * 64}]
    # _options_multi pairs --receipt with its value; stripping both tokens
    # leaves a truly evidence-free share.
    code, _packet, lines = _run(h, tmp_path, argv)
    assert code == 2
    assert lines[-1].startswith("unverified_finding:")
