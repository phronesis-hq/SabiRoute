"""SC-T5-05: knowledge handoff — verified findings, not conversations.

SC-T8-08 moves a *work product* between two seats inside one
mission, sealed by a proof receipt. SC-T5-05 is the cross-team
half: transfer a *finding* (a claim plus its evidence pointers)
from one team to another without sharing conversation histories.

The transferable unit is deliberately small:

- a **finding**: id, title, body (the claim itself), the producer
  seat/team, and the *evidence* that proves it — proof-receipt ids
  (SC-T6-08) and artifact digests (SC-T8-08). Conversation text is
  never payload: :func:`plan_finding` refuses any field that
  looks like a transcript (``conversation``, ``transcript``,
  ``chat_history``, …) and refuses findings with no evidence at
  all — an unverified claim is not knowledge;
- a **policy decision**: :func:`judge_share` checks the finding
  against a :class:`SharePolicy` (allowed producer teams, allowed
  consumer teams, forbidden markers). Policy is fail-closed: no
  policy, or a producer/consumer outside the allowlists, refuses
  by name. These same checks gate SC-T8-10 task-content sharing;
- a **packet**: :func:`seal_packet` wraps the finding in a
  checksummed envelope (who produced, who may consume, when) for
  storage in the supervisor state payload under ``knowledge`` —
  no new DB tables, no conversation history in the envelope.

This module is pure: it decides and seals. The CLI
(``seat knowledge share|list|show``) applies verdicts, re-verifies
receipt evidence against stored receipts at share time, ledgers
every share, and stores packets.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

#: Payload keys that would smuggle conversation history into a packet.
FORBIDDEN_KEYS = frozenset({
    "conversation", "transcript", "chat_history", "chat", "messages",
    "history", "thread", "dialogue", "prompt_log", "raw_output",
})

#: Evidence kinds a finding may cite.
EVIDENCE_KINDS = ("receipt", "artifact")

class KnowledgeRefused(Exception):
    """Typed refusal for knowledge-handoff decisions."""

    def __init__(self, code: str, reason: str, **extra: Any) -> None:
        super().__init__(reason)
        self.code = code
        self.reason = reason
        self.extra = extra

    def as_dict(self) -> dict[str, Any]:
        return {"code": self.code, "reason": self.reason, **self.extra}

def _canonical(payload: dict[str, Any]) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")

@dataclass(frozen=True)
class Finding:
    """One verified claim with its evidence pointers."""

    finding_id: str
    title: str
    body: str
    producer_seat: str
    producer_team: str
    evidence: tuple[dict[str, str], ...] = ()
    tags: tuple[str, ...] = ()
    extra: dict[str, Any] = field(default_factory=dict)

    def payload(self) -> dict[str, Any]:
        return {
            "finding_id": self.finding_id,
            "title": self.title,
            "body": self.body,
            "producer_seat": self.producer_seat,
            "producer_team": self.producer_team,
            "evidence": [dict(e) for e in self.evidence],
            "tags": list(self.tags),
            **self.extra,
        }

    def as_dict(self) -> dict[str, Any]:
        return self.payload()

@dataclass(frozen=True)
class SharePolicy:
    """Who may produce, who may receive, and what must never ride along.

    Fail-closed: an empty allowlist allows nobody on that side.
    """

    allowed_producer_teams: tuple[str, ...] = ()
    allowed_consumer_teams: tuple[str, ...] = ()
    forbidden_markers: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "allowed_producer_teams": list(self.allowed_producer_teams),
            "allowed_consumer_teams": list(self.allowed_consumer_teams),
            "forbidden_markers": list(self.forbidden_markers),
        }

def _scan_forbidden(payload: dict[str, Any], path: str = "") -> str:
    for key, value in payload.items():
        here = f"{path}.{key}" if path else str(key)
        if str(key).lower() in FORBIDDEN_KEYS:
            return here
        if isinstance(value, dict):
            found = _scan_forbidden(value, here)
            if found:
                return found
        elif isinstance(value, list):
            for i, item in enumerate(value):
                if isinstance(item, dict):
                    found = _scan_forbidden(item, f"{here}[{i}]")
                    if found:
                        return found
    return ""

def _evidence(item: Any) -> dict[str, str]:
    if not isinstance(item, dict):
        raise KnowledgeRefused(
            "bad_evidence", f"evidence entry {item!r} is not an object")
    kind = str(item.get("kind") or "")
    ref = str(item.get("ref") or "")
    if kind not in EVIDENCE_KINDS or not ref:
        raise KnowledgeRefused(
            "bad_evidence",
            f"evidence entry needs kind in {EVIDENCE_KINDS} and a ref; "
            f"got kind={kind!r} ref={ref!r}",
        )
    return {"kind": kind, "ref": ref}

def plan_finding(
    *,
    finding_id: str,
    title: str,
    body: str,
    producer_seat: str,
    producer_team: str,
    evidence: list[dict[str, Any]] | None = None,
    tags: list[str] | None = None,
    extra: dict[str, Any] | None = None,
) -> Finding:
    """Decide one finding, or refuse with a typed code.

    Refusals: ``usage`` (missing identity/title/body),
    ``conversation_payload`` (a forbidden transcript-shaped key
    anywhere in the payload), ``unverified_finding`` (no evidence
    cited — proven work only), ``bad_evidence`` (malformed entry).
    """
    if not finding_id or not title or not body:
        raise KnowledgeRefused(
            "usage", "a finding requires an id, a title and a body")
    if not producer_seat or not producer_team:
        raise KnowledgeRefused(
            "usage", "a finding requires --from-seat and --from-team")
    extras = dict(extra or {})
    probe: dict[str, Any] = {
        "finding_id": finding_id, "title": title, "body": body,
        "evidence": evidence or [], **extras,
    }
    hit = _scan_forbidden(probe)
    if hit:
        raise KnowledgeRefused(
            "conversation_payload",
            f"payload key {hit!r} looks like conversation history; "
            "knowledge packets carry findings, not transcripts",
            key=hit)
    cited = tuple(_evidence(e) for e in (evidence or []))
    if not cited:
        raise KnowledgeRefused(
            "unverified_finding",
            "a finding must cite evidence (a proof receipt or an "
            "artifact digest); unverified claims are not knowledge")
    return Finding(
        finding_id=finding_id, title=title, body=body,
        producer_seat=producer_seat, producer_team=producer_team,
        evidence=cited, tags=tuple(tags or ()), extra=extras)

@dataclass(frozen=True)
class ShareVerdict:
    """Policy outcome for one (finding, consumer team) pair."""

    ok: bool
    code: str
    reason: str
    finding_id: str = ""
    consumer_team: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok, "code": self.code, "reason": self.reason,
            "finding_id": self.finding_id,
            "consumer_team": self.consumer_team,
        }

def judge_share(
    finding: Finding, consumer_team: str, policy: SharePolicy | None
) -> ShareVerdict:
    """Fail-closed policy check before a finding crosses teams."""
    fid = finding.finding_id
    if policy is None:
        return ShareVerdict(
            False, "no_policy",
            "no share policy is configured; nothing crosses teams "
            "without one", fid, consumer_team)
    if not consumer_team:
        return ShareVerdict(
            False, "usage", "a consumer team is required", fid, consumer_team)
    if finding.producer_team not in policy.allowed_producer_teams:
        return ShareVerdict(
            False, "producer_not_allowed",
            f"team {finding.producer_team!r} may not produce shared "
            "findings under this policy", fid, consumer_team)
    if consumer_team not in policy.allowed_consumer_teams:
        return ShareVerdict(
            False, "consumer_not_allowed",
            f"team {consumer_team!r} may not receive shared findings "
            "under this policy", fid, consumer_team)
    haystack = " ".join(
        [finding.title, finding.body, *finding.tags]).lower()
    for marker in policy.forbidden_markers:
        if marker and marker.lower() in haystack:
            return ShareVerdict(
                False, "forbidden_marker",
                f"finding carries forbidden marker {marker!r}; "
                "it does not cross teams", fid, consumer_team)
    return ShareVerdict(
        True, "ok", "policy allows this share", fid, consumer_team)

@dataclass(frozen=True)
class KnowledgePacket:
    """One sealed cross-team transfer."""

    finding: Finding
    consumer_team: str
    shared_by: str
    shared_at: str
    checksum: str = ""

    def payload(self) -> dict[str, Any]:
        return {
            "finding": self.finding.payload(),
            "consumer_team": self.consumer_team,
            "shared_by": self.shared_by,
            "shared_at": self.shared_at,
        }

    def computed_checksum(self) -> str:
        return hashlib.sha256(_canonical(self.payload())).hexdigest()

    def as_dict(self) -> dict[str, Any]:
        return {**self.payload(), "checksum": self.checksum}

def seal_packet(
    finding: Finding, *, consumer_team: str, shared_by: str, shared_at: str
) -> KnowledgePacket:
    packet = KnowledgePacket(
        finding=finding, consumer_team=consumer_team,
        shared_by=shared_by, shared_at=shared_at)
    return KnowledgePacket(
        finding=finding, consumer_team=consumer_team,
        shared_by=shared_by, shared_at=shared_at,
        checksum=packet.computed_checksum())

def verify_packet(packet: KnowledgePacket) -> ShareVerdict:
    """Re-check a stored packet's checksum before it is read out."""
    if packet.checksum != packet.computed_checksum():
        return ShareVerdict(
            False, "checksum_mismatch",
            f"packet checksum {packet.checksum!r} does not match its "
            "contents; refusing to serve a tampered finding",
            packet.finding.finding_id, packet.consumer_team)
    return ShareVerdict(
        True, "ok", "packet checksum verified",
        packet.finding.finding_id, packet.consumer_team)

__all__ = [
    "EVIDENCE_KINDS",
    "FORBIDDEN_KEYS",
    "Finding",
    "KnowledgePacket",
    "KnowledgeRefused",
    "SharePolicy",
    "ShareVerdict",
    "judge_share",
    "plan_finding",
    "seal_packet",
    "verify_packet",
]
