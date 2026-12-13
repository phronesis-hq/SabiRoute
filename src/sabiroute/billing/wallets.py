"""Phase 59 slice 1 — at-cost credit wallets (integer micro-USD)."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from decimal import Decimal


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
        """Debit exactly the provider cost. False (no charge) if insufficient."""
        micro = int((cost_usd * Decimal(1_000_000)).to_integral_value())
        if micro < 0:
            raise ValueError("cost must be >= 0")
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
