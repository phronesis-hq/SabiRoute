"""S4a (WP-05, Phase 84): persisted wallet ledger, holds, checkout intents.

The append-only ``sabiroute_wallet_ledger`` is the single source of truth for
money (AR-OD-A1); balance is always read-time (no stored balance, I-08). Every
debit serialises on the organisation row so concurrent debits cannot produce a
negative balance. Nothing here runs while ``cloud_account.enabled`` or
``billing.enabled`` is false.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any
from uuid import uuid4

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError

from ..security.store import (
    _CHECKOUT_INTENTS,
    _ORGANISATIONS,
    _PAYMENT_EVENTS,
    _WALLET_LEDGER,
    _WALLET_RESERVATIONS,
    _connect,
)
from .fx import presentment_minor_to_micro_usd

MICRO = Decimal(1_000_000)
KINDS = ("grant", "spend", "refund", "adjustment")
_CREDIT = frozenset({"grant", "refund"})
INTENT_TTL = timedelta(minutes=30)
MIN_TOPUP_MICRO = 5_000_000
MICRO_PER_CENT = 10_000
MAX_ADJUSTMENT_MICRO = 10**15

#: Webhook event types recognised on the Paystack rail (P-S4A-15).
CHARGE_SUCCESS = frozenset({"charge.success"})
CHARGE_FAILED = frozenset({"charge.failed"})
#: G-WP-05B: provider-neutral paid/failed sets. Polar subscription events are
#: deliberately absent: only one-time paid order events grant credits.
POLAR_PAID_EVENTS = frozenset({"order.paid"})
POLAR_FAILED_EVENTS = frozenset({"order.failed"})
PAID_EVENTS = CHARGE_SUCCESS | POLAR_PAID_EVENTS
FAILED_EVENTS = CHARGE_FAILED | POLAR_FAILED_EVENTS
REFUND_EVENTS = frozenset({"refund.processed", "charge.refunded", "order.refunded"})
CHARGEBACK_EVENTS = frozenset({"charge.dispute.create", "charge.dispute.created", "chargeback"})
FEE_EVENTS = frozenset({"processor.fee", "charge.fee"})


class WalletError(ValueError):
    """Typed wallet refusal (maps to a stable error kind)."""

    def __init__(self, kind: str, field: str | None = None) -> None:
        super().__init__(kind)
        self.kind = kind
        self.field = field


def to_micro_usd(cost_usd: Any) -> int:
    """USD cost -> integer micro-USD, ROUND_HALF_UP (P-S4A-06, E-2, I-05)."""
    if isinstance(cost_usd, bool) or isinstance(cost_usd, float):
        raise WalletError("unknown_cost")
    if isinstance(cost_usd, Decimal):
        value = cost_usd
    elif isinstance(cost_usd, int):
        value = Decimal(cost_usd)
    elif isinstance(cost_usd, str):
        try:
            value = Decimal(cost_usd)
        except InvalidOperation:
            raise WalletError("unknown_cost") from None
    else:
        raise WalletError("unknown_cost")
    if not value.is_finite():
        raise WalletError("unknown_cost")
    if value < 0:
        raise WalletError("negative_cost")
    return int((value * MICRO).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def signed_amount(kind: str, amount_micro_usd: int) -> int:
    if kind in _CREDIT:
        return amount_micro_usd
    if kind == "spend":
        return -amount_micro_usd
    return amount_micro_usd


def _entry_dict(row: Any) -> dict[str, Any]:
    kind = row["kind"]
    amount = int(row["amount_micro_usd"])
    return {
        "entry_id": row["entry_id"],
        "kind": kind,
        "amount_micro_usd": amount,
        "signed_amount_micro_usd": signed_amount(kind, amount),
        "reference": row["reference"],
        "supersedes": row["supersedes"],
        "note": row["note"],
        "recorded_at": row["created_at"].isoformat() if row["created_at"] else None,
    }


class WalletLedgerStore:
    def __init__(
        self,
        database_url: str = "sqlite://",
        *,
        engine: Engine | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._engine = _connect(database_url, engine)
        self._clock = clock or (lambda: datetime.now(UTC))

    # -- internals ---------------------------------------------------------

    def _lock_org(self, connection: Any, organisation_id: str) -> None:
        # Write statement first: SQLite serialises writers at the first write;
        # PostgreSQL takes the row lock via FOR UPDATE.
        connection.execute(
            update(_ORGANISATIONS)
            .where(_ORGANISATIONS.c.id == organisation_id)
            .values(id=_ORGANISATIONS.c.id)
        )
        connection.execute(
            select(_ORGANISATIONS.c.id)
            .where(_ORGANISATIONS.c.id == organisation_id)
            .with_for_update()
        ).first()

    def _balance(self, connection: Any, organisation_id: str) -> int:
        rows = connection.execute(
            select(_WALLET_LEDGER.c.kind, _WALLET_LEDGER.c.amount_micro_usd).where(
                _WALLET_LEDGER.c.organisation_id == organisation_id
            )
        ).all()
        return sum(signed_amount(row[0], int(row[1])) for row in rows)

    def _holds(self, connection: Any, organisation_id: str) -> int:
        return int(
            connection.execute(
                select(
                    func.coalesce(func.sum(_WALLET_RESERVATIONS.c.reserved_micro_usd), 0)
                ).where(_WALLET_RESERVATIONS.c.organisation_id == organisation_id)
            ).scalar_one()
        )

    # -- ledger ------------------------------------------------------------

    def balance(self, organisation_id: str) -> int:
        with self._engine.connect() as connection:
            return self._balance(connection, organisation_id)

    def list_entries(
        self,
        organisation_id: str,
        *,
        limit: int = 50,
        offset: int = 0,
        kind: str | None = None,
        reference: str | None = None,
    ) -> tuple[list[dict[str, Any]], str | None]:
        query = select(_WALLET_LEDGER).where(_WALLET_LEDGER.c.organisation_id == organisation_id)
        if kind is not None:
            query = query.where(_WALLET_LEDGER.c.kind == kind)
        if reference is not None:
            query = query.where(_WALLET_LEDGER.c.reference == reference)
        query = (
            query.order_by(_WALLET_LEDGER.c.created_at.desc(), _WALLET_LEDGER.c.entry_id.desc())
            .offset(offset)
            .limit(limit + 1)
        )
        with self._engine.connect() as connection:
            rows = connection.execute(query).mappings().all()
        items = [_entry_dict(row) for row in rows[:limit]]
        next_cursor = str(offset + limit) if len(rows) > limit else None
        return items, next_cursor

    def append_entry(
        self,
        organisation_id: str,
        *,
        kind: str,
        amount_micro_usd: int,
        idempotency_key: str,
        reference: str | None = None,
        supersedes: str | None = None,
        note: str | None = None,
        created_by_member_id: str | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        if kind not in KINDS:
            raise WalletError("invalid_kind")
        if isinstance(amount_micro_usd, bool) or not isinstance(amount_micro_usd, int):
            raise WalletError("invalid_amount")
        if kind == "adjustment":
            if amount_micro_usd == 0:
                raise WalletError("invalid_amount")
        elif amount_micro_usd < 0:
            raise WalletError("negative_amount")
        if not idempotency_key or len(idempotency_key) > 128:
            raise WalletError("invalid_idempotency_key")
        created = now or datetime.now(UTC)
        row = dict(
            entry_id=str(uuid4()),
            organisation_id=organisation_id,
            kind=kind,
            amount_micro_usd=amount_micro_usd,
            currency="USD",
            reference=reference,
            idempotency_key=idempotency_key,
            supersedes=supersedes,
            note=note,
            created_by_member_id=created_by_member_id,
            created_at=created,
        )
        with self._engine.begin() as connection:
            existing = (
                connection.execute(
                    select(_WALLET_LEDGER).where(
                        _WALLET_LEDGER.c.idempotency_key == idempotency_key
                    )
                )
                .mappings()
                .first()
            )
            if existing is not None:
                return _entry_dict(existing)
            self._lock_org(connection, organisation_id)
            savepoint = connection.begin_nested()
            try:
                connection.execute(insert(_WALLET_LEDGER).values(**row))
                savepoint.commit()
            except IntegrityError:
                savepoint.rollback()
                existing = (
                    connection.execute(
                        select(_WALLET_LEDGER).where(
                            _WALLET_LEDGER.c.idempotency_key == idempotency_key
                        )
                    )
                    .mappings()
                    .first()
                )
                if existing is not None:
                    return _entry_dict(existing)
                raise
        return _entry_dict(row)

    # -- holds and spend ---------------------------------------------------

    def reserve_wallet(
        self, organisation_id: str, request_id: str, reserved_micro_usd: int, now: datetime
    ) -> dict[str, Any] | None:
        """Atomically check available balance and hold; None when admitted."""
        with self._engine.begin() as connection:
            self._lock_org(connection, organisation_id)
            balance = self._balance(connection, organisation_id)
            available = balance - self._holds(connection, organisation_id)
            if available - reserved_micro_usd < 0:
                return {
                    "balance_micro_usd": balance,
                    "available_micro_usd": available,
                    "required_micro_usd": reserved_micro_usd,
                }
            connection.execute(
                insert(_WALLET_RESERVATIONS).values(
                    request_id=request_id,
                    organisation_id=organisation_id,
                    reserved_micro_usd=int(reserved_micro_usd),
                    created_at=now,
                )
            )
        return None

    def release_wallet_hold(self, organisation_id: str, request_id: str) -> None:
        with self._engine.begin() as connection:
            connection.execute(
                delete(_WALLET_RESERVATIONS).where(
                    _WALLET_RESERVATIONS.c.request_id == request_id,
                    _WALLET_RESERVATIONS.c.organisation_id == organisation_id,
                )
            )

    def settle_wallet_spend(
        self,
        organisation_id: str,
        request_id: str,
        actual_micro_usd: int | None,
        now: datetime | None = None,
    ) -> dict[str, Any] | None:
        """Delete the hold and append one spend row when cost is known.

        Unknown cost (None) writes no spend row: unknown cost is never zero.
        """
        created = now or datetime.now(UTC)
        idem = f"usage:{request_id}"
        with self._engine.begin() as connection:
            self._lock_org(connection, organisation_id)
            connection.execute(
                delete(_WALLET_RESERVATIONS).where(
                    _WALLET_RESERVATIONS.c.request_id == request_id,
                    _WALLET_RESERVATIONS.c.organisation_id == organisation_id,
                )
            )
            if actual_micro_usd is None:
                return None
            existing = (
                connection.execute(
                    select(_WALLET_LEDGER).where(_WALLET_LEDGER.c.idempotency_key == idem)
                )
                .mappings()
                .first()
            )
            if existing is not None:
                return _entry_dict(existing)
            if actual_micro_usd < 0:
                raise WalletError("negative_amount")
            row = dict(
                entry_id=str(uuid4()),
                organisation_id=organisation_id,
                kind="spend",
                amount_micro_usd=int(actual_micro_usd),
                currency="USD",
                reference=None,
                idempotency_key=idem,
                supersedes=None,
                note=None,
                created_by_member_id=None,
                created_at=created,
            )
            connection.execute(insert(_WALLET_LEDGER).values(**row))
        return _entry_dict(row)

    # -- checkout intents --------------------------------------------------

    def get_intent(self, organisation_id: str, reference: str) -> dict[str, Any] | None:
        with self._engine.connect() as connection:
            row = (
                connection.execute(
                    select(_CHECKOUT_INTENTS).where(
                        _CHECKOUT_INTENTS.c.reference == reference,
                        _CHECKOUT_INTENTS.c.organisation_id == organisation_id,
                    )
                )
                .mappings()
                .first()
            )
        return self._effective_intent(row)

    def get_intent_by_idempotency(
        self, organisation_id: str, idempotency_key: str
    ) -> dict[str, Any] | None:
        with self._engine.connect() as connection:
            row = (
                connection.execute(
                    select(_CHECKOUT_INTENTS).where(
                        _CHECKOUT_INTENTS.c.organisation_id == organisation_id,
                        _CHECKOUT_INTENTS.c.idempotency_key == idempotency_key,
                    )
                )
                .mappings()
                .first()
            )
        return self._effective_intent(row)

    def _effective_intent(self, row: Any) -> dict[str, Any] | None:
        if row is None:
            return None
        intent = dict(row)
        expires_at = intent.get("expires_at")
        if intent["status"] == "pending" and expires_at is not None:
            if expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=UTC)
            if self._clock() >= expires_at:
                intent["status"] = "expired"
        return intent

    def pending_intent(self, organisation_id: str) -> dict[str, Any] | None:
        with self._engine.connect() as connection:
            row = (
                connection.execute(
                    select(_CHECKOUT_INTENTS).where(
                        _CHECKOUT_INTENTS.c.organisation_id == organisation_id,
                        _CHECKOUT_INTENTS.c.status == "pending",
                    )
                )
                .mappings()
                .first()
            )
        return self._effective_intent(row)


    def insert_intent(
        self,
        *,
        organisation_id: str,
        amount_micro_usd: int,
        amount_cents: int,
        idempotency_key: str,
        now: datetime,
        provider: str = "paystack",
        pack_id: str | None = None,
        presentment_currency: str = "USD",
        presentment_minor_units: int | None = None,
        presentment_amount_minor: int | None = None,
        fx_rate: str | None = None,
        fx_source: str | None = None,
        fx_as_of: datetime | None = None,
        fx_locked_at: datetime | None = None,
    ) -> dict[str, Any]:
        row = dict(
            reference="sbr-" + uuid4().hex,
            organisation_id=organisation_id,
            amount_micro_usd=int(amount_micro_usd),
            amount_cents=int(amount_cents),
            currency="USD",
            currency_display=presentment_currency,
            status="pending",
            idempotency_key=idempotency_key,
            checkout_url=None,
            created_at=now,
            paid_at=None,
            ledger_entry_id=None,
            expires_at=now + INTENT_TTL,
            provider=provider,
            pack_id=pack_id,
            provider_checkout_id=None,
            presentment_currency=presentment_currency,
            presentment_minor_units=presentment_minor_units,
            presentment_amount_minor=presentment_amount_minor,
            fx_rate=fx_rate,
            fx_source=fx_source,
            fx_as_of=fx_as_of,
            fx_locked_at=fx_locked_at,
        )
        with self._engine.begin() as connection:
            connection.execute(insert(_CHECKOUT_INTENTS).values(**row))
        return row

    def set_intent_checkout_url(
        self,
        reference: str,
        checkout_url: str,
        provider_checkout_id: str | None = None,
    ) -> None:
        values: dict[str, Any] = {"checkout_url": checkout_url}
        if provider_checkout_id is not None:
            values["provider_checkout_id"] = provider_checkout_id
        with self._engine.begin() as connection:
            connection.execute(
                update(_CHECKOUT_INTENTS)
                .where(_CHECKOUT_INTENTS.c.reference == reference)
                .values(**values)
            )

    def cancel_intent(self, reference: str, status: str = "failed") -> None:
        with self._engine.begin() as connection:
            connection.execute(
                update(_CHECKOUT_INTENTS)
                .where(
                    _CHECKOUT_INTENTS.c.reference == reference,
                    _CHECKOUT_INTENTS.c.status == "pending",
                )
                .values(status=status)
            )

    def list_invoices(
        self, organisation_id: str, *, limit: int = 50, offset: int = 0
    ) -> tuple[list[dict[str, Any]], str | None]:
        query = (
            select(_CHECKOUT_INTENTS)
            .where(
                _CHECKOUT_INTENTS.c.organisation_id == organisation_id,
                _CHECKOUT_INTENTS.c.status == "paid",
            )
            .order_by(_CHECKOUT_INTENTS.c.created_at.desc())
            .offset(offset)
            .limit(limit + 1)
        )
        with self._engine.connect() as connection:
            rows = connection.execute(query).mappings().all()
            items = [
                {
                    "reference": row["reference"],
                    "amount_micro_usd": int(row["amount_micro_usd"]),
                    "amount_cents": int(row["amount_cents"]),
                    "currency": row["currency"],
                    "provider": row["provider"],
                    "presentment_currency": row["presentment_currency"],
                    "presentment_minor_units": row["presentment_minor_units"],
                    "presentment_amount_minor": row["presentment_amount_minor"],
                    "fx_rate": row["fx_rate"],
                    "fx_source": row["fx_source"],
                    "status": row["status"],
                    "paid_at": row["paid_at"].isoformat() if row["paid_at"] else None,
                }
                for row in rows[:limit]
            ]
        return items, (str(offset + limit) if len(rows) > limit else None)
    # -- credits from verified provider results ----------------------------

    @staticmethod
    def _quote_fields(intent: Any) -> dict[str, Any]:
        return {
            "provider": intent["provider"] or "paystack",
            "presentment_currency": intent["presentment_currency"],
            "presentment_minor_units": intent["presentment_minor_units"],
            "presentment_amount_minor": intent["presentment_amount_minor"],
            "fx_rate": intent["fx_rate"],
            "fx_source": intent["fx_source"],
            "fx_as_of": intent["fx_as_of"],
            "fx_locked_at": intent["fx_locked_at"],
        }

    @staticmethod
    def _grant_key(intent: Any) -> str:
        provider = intent["provider"] or "paystack"
        return f"{provider}:{intent['reference']}"

    def _credit_intent_locked(
        self, connection: Any, intent: Any, now: datetime
    ) -> dict[str, Any]:
        idem = self._grant_key(intent)
        existing = (
            connection.execute(
                select(_WALLET_LEDGER).where(_WALLET_LEDGER.c.idempotency_key == idem)
            )
            .mappings()
            .first()
        )
        if existing is not None:
            entry_id = existing["entry_id"]
            entry = _entry_dict(existing)
        else:
            self._lock_org(connection, intent["organisation_id"])
            row = dict(
                entry_id=str(uuid4()),
                organisation_id=intent["organisation_id"],
                kind="grant",
                amount_micro_usd=int(intent["amount_micro_usd"]),
                currency="USD",
                reference=intent["reference"],
                idempotency_key=idem,
                supersedes=None,
                note=None,
                created_by_member_id=None,
                created_at=now,
                **self._quote_fields(intent),
            )
            connection.execute(insert(_WALLET_LEDGER).values(**row))
            entry_id = row["entry_id"]
            entry = _entry_dict(row)
        connection.execute(
            update(_CHECKOUT_INTENTS)
            .where(_CHECKOUT_INTENTS.c.reference == intent["reference"])
            .values(status="paid", paid_at=now, ledger_entry_id=entry_id)
        )
        return entry

    def credit_intent(
        self, organisation_id: str, reference: str, now: datetime
    ) -> dict[str, Any] | None:
        """Mark a pending intent paid and append the top-up grant (verify path)."""
        with self._engine.begin() as connection:
            row = (
                connection.execute(
                    select(_CHECKOUT_INTENTS).where(
                        _CHECKOUT_INTENTS.c.reference == reference,
                        _CHECKOUT_INTENTS.c.organisation_id == organisation_id,
                    )
                )
                .mappings()
                .first()
            )
            if row is None or row["status"] != "pending":
                return None
            return self._credit_intent_locked(connection, row, now)

    def _payment_matches(
        self,
        intent: Any,
        amount_minor: int | None,
        currency: str | None,
        data: dict[str, Any],
    ) -> bool:
        locked_amount = intent["presentment_amount_minor"]
        locked_currency = intent["presentment_currency"]
        if locked_amount is None or locked_currency is None:
            # Legacy pre-0017 Paystack/USD row: keep the S4a USD-cent comparison.
            cents = data.get("amount_cents")
            if cents is not None and int(cents) != int(intent["amount_cents"]):
                return False
            if amount_minor is not None and currency is not None and currency != "USD":
                return False
            return True
        if amount_minor is None or currency is None:
            return False
        return int(amount_minor) == int(locked_amount) and currency == locked_currency

    def _reversal_micro(
        self,
        intent: Any,
        original_micro: int,
        amount_minor: int | None,
        data: dict[str, Any],
    ) -> int | None:
        explicit = data.get("amount_micro_usd")
        if isinstance(explicit, int) and not isinstance(explicit, bool) and explicit > 0:
            return min(explicit, original_micro)
        if (
            amount_minor is None
            or isinstance(amount_minor, bool)
            or not isinstance(amount_minor, int)
            or amount_minor <= 0
        ):
            return None
        locked_amount = intent["presentment_amount_minor"]
        if locked_amount is not None and amount_minor >= int(locked_amount):
            return original_micro
        rate = intent["fx_rate"]
        exponent = intent["presentment_minor_units"]
        if rate is None or exponent is None:
            return None
        try:
            value = presentment_minor_to_micro_usd(
                amount_minor, Decimal(str(rate)), int(exponent)
            )
        except Exception:
            return None
        if value <= 0:
            return None
        return min(value, original_micro)

    def apply_payment_event(
        self,
        *,
        provider_event_id: str,
        event_type: str,
        reference: str | None,
        payload_hash: str,
        now: datetime,
        provider: str = "paystack",
        amount_minor: int | None = None,
        currency: str | None = None,
        provider_order_id: str | None = None,
        data: dict[str, Any] | None = None,
    ) -> str:
        """Record one verified provider event; return processed|ignored|duplicate."""
        del provider_order_id  # reported by the provider; no column in 0017
        extras = data or {}
        canonical_key = f"{provider}:{provider_event_id}"
        with self._engine.begin() as connection:
            legacy = None
            if provider == "paystack":
                legacy = connection.execute(
                    select(_PAYMENT_EVENTS.c.provider_event_id).where(
                        _PAYMENT_EVENTS.c.provider_event_id == provider_event_id
                    )
                ).first()
            if legacy is not None:
                return "duplicate"
            savepoint = connection.begin_nested()
            try:
                connection.execute(
                    insert(_PAYMENT_EVENTS).values(
                        provider_event_id=canonical_key,
                        reference=None,
                        event_type=event_type,
                        payload_hash=payload_hash,
                        verified=True,
                        received_at=now,
                        provider=provider,
                    )
                )
                savepoint.commit()
            except IntegrityError:
                savepoint.rollback()
                return "duplicate"
            intent = None
            if reference:
                intent = (
                    connection.execute(
                        select(_CHECKOUT_INTENTS).where(
                            _CHECKOUT_INTENTS.c.reference == reference
                        )
                    )
                    .mappings()
                    .first()
                )
            if intent is not None:
                connection.execute(
                    update(_PAYMENT_EVENTS)
                    .where(_PAYMENT_EVENTS.c.provider_event_id == canonical_key)
                    .values(reference=intent["reference"])
                )
            if event_type in PAID_EVENTS:
                if intent is None or intent["status"] != "pending":
                    return "ignored"
                if (intent["provider"] or "paystack") != provider:
                    return "ignored"
                expires_at = intent["expires_at"]
                if expires_at is not None:
                    if expires_at.tzinfo is None:
                        expires_at = expires_at.replace(tzinfo=UTC)
                    if now >= expires_at:
                        return "ignored"
                if not self._payment_matches(intent, amount_minor, currency, extras):
                    return "ignored"
                self._credit_intent_locked(connection, intent, now)
                return "processed"
            if event_type in FAILED_EVENTS:
                if (
                    intent is not None
                    and intent["status"] == "pending"
                    and (intent["provider"] or "paystack") == provider
                ):
                    connection.execute(
                        update(_CHECKOUT_INTENTS)
                        .where(_CHECKOUT_INTENTS.c.reference == intent["reference"])
                        .values(status="failed")
                    )
                return "processed"
            if event_type in REFUND_EVENTS or event_type in CHARGEBACK_EVENTS:
                if intent is None:
                    return "ignored"
                intent_provider = intent["provider"] or "paystack"
                if intent_provider != provider:
                    return "ignored"
                original = (
                    connection.execute(
                        select(_WALLET_LEDGER).where(
                            _WALLET_LEDGER.c.idempotency_key == self._grant_key(intent)
                        )
                    )
                    .mappings()
                    .first()
                )
                if original is None:
                    return "ignored"  # out-of-order: never credit before the grant
                original_micro = int(original["amount_micro_usd"])
                amount = self._reversal_micro(intent, original_micro, amount_minor, extras)
                if amount is None or amount <= 0:
                    return "ignored"
                case = extras.get("case_id") or provider_event_id
                supersedes = original["entry_id"]
                if event_type in REFUND_EVENTS:
                    idem = f"refund:{provider}:{case}"
                    kind = "refund"
                else:
                    idem = f"cb:{provider}:{case}"
                    kind = "adjustment"
                # Both reversal kinds reduce the balance: ``signed_amount``
                # passes refund rows through unchanged, so store them negative.
                amount = -amount
                existing = (
                    connection.execute(
                        select(_WALLET_LEDGER).where(_WALLET_LEDGER.c.idempotency_key == idem)
                    )
                    .first()
                )
                if existing is not None:
                    return "ignored"
                self._lock_org(connection, intent["organisation_id"])
                connection.execute(
                    insert(_WALLET_LEDGER).values(
                        entry_id=str(uuid4()),
                        organisation_id=intent["organisation_id"],
                        kind=kind,
                        amount_micro_usd=amount,
                        currency="USD",
                        reference=intent["reference"],
                        idempotency_key=idem,
                        supersedes=supersedes,
                        note="chargeback" if kind == "adjustment" else None,
                        created_by_member_id=None,
                        created_at=now,
                        **self._quote_fields(intent),
                    )
                )
                return "processed"
            if event_type in FEE_EVENTS:
                amount = extras.get("amount_micro_usd")
                if not isinstance(amount, int) or isinstance(amount, bool) or amount <= 0:
                    return "ignored"
                if intent is None:
                    return "ignored"
                self._lock_org(connection, intent["organisation_id"])
                connection.execute(
                    insert(_WALLET_LEDGER).values(
                        entry_id=str(uuid4()),
                        organisation_id=intent["organisation_id"],
                        kind="adjustment",
                        amount_micro_usd=-amount,
                        currency="USD",
                        reference=intent["reference"],
                        idempotency_key=f"fee:{provider}:{provider_event_id}",
                        supersedes=None,
                        note="processor_fee",
                        created_by_member_id=None,
                        created_at=now,
                        provider=provider,
                    )
                )
                return "processed"
            return "ignored"
