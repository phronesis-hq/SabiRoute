"""Phase 59 slice 1 — at-cost credit wallets (integer micro-USD)."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal


@dataclass
class CreditWallet:
    account_id: str
    balance_micro_usd: int = 0

    def credit(self, micro_usd: int) -> int:
        if micro_usd < 0:
            raise ValueError("credit amount must be >= 0")
        self.balance_micro_usd += micro_usd
        return self.balance_micro_usd

    def debit_at_cost(self, cost_usd: Decimal) -> bool:
        """Debit exactly the provider cost. False (no charge) if insufficient.

        S4a (E-2, I-05): the negative check runs before conversion, rounding
        is explicit ROUND_HALF_UP, and a float/bool cost is refused.
        """
        if isinstance(cost_usd, bool) or isinstance(cost_usd, float):
            raise ValueError("cost must be a Decimal, int or str")
        if not isinstance(cost_usd, (Decimal, int, str)):
            raise ValueError("cost must be a Decimal, int or str")
        if isinstance(cost_usd, str):
            cost_usd = Decimal(cost_usd)
        elif isinstance(cost_usd, int):
            cost_usd = Decimal(cost_usd)
        if not cost_usd.is_finite():
            raise ValueError("cost must be finite")
        if cost_usd < 0:
            raise ValueError("cost must be >= 0")
        micro = int((cost_usd * Decimal(1_000_000)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        if micro > self.balance_micro_usd:
            return False
        self.balance_micro_usd -= micro
        return True


class WalletStore:
    def __init__(self) -> None:
        self._wallets: dict[str, CreditWallet] = {}
        self._lock = threading.Lock()

    def get_or_create(self, account_id: str) -> CreditWallet:
        with self._lock:
            wallet = self._wallets.get(account_id)
            if wallet is None:
                wallet = CreditWallet(account_id=account_id)
                self._wallets[account_id] = wallet
            return wallet
