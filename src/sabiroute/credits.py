"""P-8 (phase 56) slice 1 — the append-only credit ledger.

A reseller or credit model needs a ledger before it needs anything else,
and payment processing needs contracts, tax and fraud review — which is
why this phase is ledger-only (D-P8-A). No processor is called anywhere
in this module; the A2A hook is slice 3 and refuses without a recorded
review.

Three rules, enforced rather than documented:

* **Append-only.** Rows are never edited or deleted. A correction is new
  rows: an adjustment that cancels the original's effect and a second
  adjustment naming the first, so ``supersedes`` chains are walkable and
  the original row is retained (the FS-011 pattern).
* **Balance is computed at read time, never stored** (§1). There is no
  balance column to drift out of sync with the rows.
* **No credit bypasses budgets.** This module is a record, not a
  permission: it never decides whether a request may run. Spend rows are
  written after the fact from cost provenance (phase 24), and a negative
  computed balance is reported, not hidden.

Amounts are integer micro-dollars; a float amount is refused at the
boundary because binary floating point cannot represent money exactly.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum


class EntryKind(StrEnum):
    """Closed set of ledger entry kinds."""

    GRANT = "grant"
    SPEND = "spend"
    REFUND = "refund"
    ADJUSTMENT = "adjustment"


#: Kinds that add credit (positive direction); spend subtracts.
_CREDIT_KINDS = frozenset({EntryKind.GRANT, EntryKind.REFUND})
_DEBIT_KINDS = frozenset({EntryKind.SPEND})


class LedgerError(RuntimeError):
    """A refused ledger write. Carries a stable kind, never request content."""

    def __init__(self, kind: str, field: str | None = None) -> None:
        super().__init__(kind)
        self.kind = kind
        self.field = field


@dataclass(frozen=True, slots=True)
class LedgerEntry:
    """One append-only ledger row."""

    entry_id: str
    tenant_id: str
    kind: EntryKind
    amount_micro_usd: int
    recorded_at: datetime
    reference: str | None = None
    supersedes: str | None = None
    note: str | None = None

    @property
    def signed_amount(self) -> int:
        """The entry's effect on the balance, in micro-dollars.

        Grants and refunds add; spends subtract; adjustments carry their
        own sign (the amount itself is signed for that kind only).
        """
        if self.kind in _CREDIT_KINDS:
            return self.amount_micro_usd
        if self.kind in _DEBIT_KINDS:
            return -self.amount_micro_usd
        return self.amount_micro_usd

    def as_dict(self) -> dict[str, object]:
        return {
            "entry_id": self.entry_id,
            "tenant_id": self.tenant_id,
            "kind": self.kind.value,
            "amount_micro_usd": self.amount_micro_usd,
            "signed_amount_micro_usd": self.signed_amount,
            "reference": self.reference,
            "supersedes": self.supersedes,
            "note": self.note,
            "recorded_at": self.recorded_at.isoformat(),
        }


class CreditLedger:
    """An in-memory append-only ledger, keyed by tenant.

    Persistence is a deployment concern (the FS-011 store pattern); slice 1
    proves the ledger rules — append-only, supersede-only corrections,
    read-time balance — against this bounded in-memory implementation.
    """

    def __init__(self, *, max_entries_per_tenant: int = 100_000) -> None:
        if max_entries_per_tenant < 1:
            raise ValueError("max_entries_per_tenant must be >= 1")
        self._max = max_entries_per_tenant
        self._by_tenant: dict[str, list[LedgerEntry]] = {}
        self._by_id: dict[str, LedgerEntry] = {}

    # -- writes -----------------------------------------------------------

    def append(
        self,
        *,
        tenant_id: str,
        kind: EntryKind,
        amount_micro_usd: int,
        reference: str | None = None,
        note: str | None = None,
        supersedes: str | None = None,
        now: datetime | None = None,
    ) -> LedgerEntry:
        """Append one entry. Refusals raise ``LedgerError``; nothing is
        silently dropped or clamped."""
        if not isinstance(tenant_id, str) or not tenant_id.strip():
            raise LedgerError("invalid_tenant", "tenant_id")
        tenant_id = tenant_id.strip()
        if isinstance(kind, str) and not isinstance(kind, EntryKind):
            # Adapter seam (SC-T8-01): plugin-owned callers pass the kind
            # by value ("spend"); convert once, here at the gateway edge.
            try:
                kind = EntryKind(kind)
            except ValueError:
                raise LedgerError("invalid_kind", "kind") from None
        if not isinstance(kind, EntryKind):
            raise LedgerError("invalid_kind", "kind")
        # bool is an int subclass; money must be a real int, never a float.
        if isinstance(amount_micro_usd, bool) or not isinstance(amount_micro_usd, int):
            raise LedgerError("invalid_amount", "amount_micro_usd")
        if kind is EntryKind.ADJUSTMENT:
            if amount_micro_usd == 0:
                raise LedgerError("invalid_amount", "amount_micro_usd")
        elif amount_micro_usd <= 0:
            raise LedgerError("invalid_amount", "amount_micro_usd")
        if supersedes is not None:
            target = self._by_id.get(supersedes)
            if target is None or target.tenant_id != tenant_id:
                raise LedgerError("unknown_entry", "supersedes")
            if self.is_superseded(supersedes):
                raise LedgerError("already_superseded", "supersedes")

        entries = self._by_tenant.setdefault(tenant_id, [])
        if len(entries) >= self._max:
            raise LedgerError("ledger_full", "tenant_id")
        entry = LedgerEntry(
            entry_id=str(uuid.uuid4()),
            tenant_id=tenant_id,
            kind=kind,
            amount_micro_usd=amount_micro_usd,
            recorded_at=now or datetime.now(UTC),
            reference=reference,
            supersedes=supersedes,
            note=note,
        )
        entries.append(entry)
        self._by_id[entry.entry_id] = entry
        return entry

    def correct(
        self,
        entry_id: str,
        *,
        amount_micro_usd: int,
        note: str | None = None,
        now: datetime | None = None,
    ) -> LedgerEntry:
        """Supersede an entry with a correcting adjustment.

        The correction cancels the original's effect and re-applies the
        corrected *signed* amount, chained via ``supersedes``. The
        original row is retained untouched; the balance is the net of all
        three rows, which equals the corrected effect.
        """
        original = self._by_id.get(entry_id)
        if original is None:
            raise LedgerError("unknown_entry", "entry_id")
        if self.is_superseded(entry_id):
            raise LedgerError("already_superseded", "entry_id")
        if isinstance(amount_micro_usd, bool) or not isinstance(amount_micro_usd, int):
            raise LedgerError("invalid_amount", "amount_micro_usd")
        cancel = self.append(
            tenant_id=original.tenant_id,
            kind=EntryKind.ADJUSTMENT,
            amount_micro_usd=-original.signed_amount,
            reference=original.reference,
            supersedes=original.entry_id,
            note=f"correction of {entry_id}",
            now=now,
        )
        corrected = self.append(
            tenant_id=original.tenant_id,
            kind=EntryKind.ADJUSTMENT,
            amount_micro_usd=amount_micro_usd,
            reference=original.reference,
            supersedes=cancel.entry_id,
            note=note or f"corrected amount for {entry_id}",
            now=now,
        )
        return corrected

    # -- reads ------------------------------------------------------------

    def entries(self, tenant_id: str) -> list[LedgerEntry]:
        """Every entry for a tenant, in append order."""
        return list(self._by_tenant.get(tenant_id.strip(), []))

    def balance_micro_usd(self, tenant_id: str) -> int:
        """The balance computed from the rows, at read time. Never stored."""
        return sum(e.signed_amount for e in self._by_tenant.get(tenant_id.strip(), []))

    def is_superseded(self, entry_id: str) -> bool:
        """True when some later row's ``supersedes`` names this entry."""
        return any(e.supersedes == entry_id for rows in self._by_tenant.values() for e in rows)

    def get(self, entry_id: str) -> LedgerEntry | None:
        return self._by_id.get(entry_id)


__all__ = [
    "CreditLedger",
    "EntryKind",
    "LedgerEntry",
    "LedgerError",
]
