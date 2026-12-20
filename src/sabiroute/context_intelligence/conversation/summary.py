"""SCIE-10 session summary format.

A summary is always a clearly labelled generated message with explicit
provenance, never presented as source conversation text and never treated as
a perfect substitute for the original turns.
"""

from __future__ import annotations

from typing import Any

from .preservation import message_text
from .summary_constants import SUMMARY_LABEL, SUMMARY_PROVENANCE

__all__ = ["SUMMARY_LABEL", "SUMMARY_PROVENANCE", "build_summary", "is_summary_message"]


def is_summary_message(message: Any) -> bool:
    return isinstance(message, dict) and message_text(message).startswith(SUMMARY_LABEL)


def build_summary(
    compacted: list[tuple[str, dict[str, Any]]],
    preserved: list[dict[str, Any]],
    *,
    recovery_ref: str | None,
    max_chars: int = 160,
) -> dict[str, Any]:
    """Build the deterministic, labelled summary message.

    ``compacted`` is ``[(turn_id, message)]`` in conversation order. Each turn
    contributes its role, id and a single-line deterministic extract; every
    preserved fact is quoted verbatim.
    """

    lines = [
        f"{SUMMARY_LABEL} — generated, not a substitute for the original messages",
        f"provenance={SUMMARY_PROVENANCE}; recovery_ref={recovery_ref or 'none'}",
    ]
    for tid, message in compacted:
        text = " ".join(message_text(message).split())
        extract = text[:max_chars]
        lines.append(f"- [{tid} role={message.get('role', 'unknown')}] {extract}".rstrip())
    for fact in preserved:
        lines.append(f"PRESERVED [{fact['kind']}] ({fact['turn_id']}): {fact['text']}")
    return {"role": "user", "content": "\n".join(lines)}
