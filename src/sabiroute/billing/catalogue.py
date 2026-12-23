"""G-WP-05B: enabled currency catalogue, provider routing and pack offers."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from ..config.models import BillingPackPrice, BillingPackSettings, BillingSettings
from .currency import minor_units
from .fx import (
 PROVIDER_PRICE_SOURCE,
 FxRate,
 FxService,
 FxUnavailable,
 QuoteError,
 quote_for,
 rate_text,
)


@dataclass(frozen=True)
class LockedQuote:
    """The quote that gets locked into a checkout intent."""

    pack: BillingPackSettings
    price: BillingPackPrice
    currency: str
    provider: str
    minor_units: int
    amount_minor: int
    fx_rate: Decimal
    fx_source: str
    fx_as_of: datetime
    fx_locked_at: datetime

    def as_fields(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "pack_id": self.pack.id,
            "presentment_currency": self.currency,
            "presentment_minor_units": self.minor_units,
            "presentment_amount_minor": self.amount_minor,
            "fx_rate": rate_text(self.fx_rate),
            "fx_source": self.fx_source,
            "fx_as_of": self.fx_as_of,
            "fx_locked_at": self.fx_locked_at,
        }


class BillingCatalogue:
    """Server-owned routing and packs derived from validated configuration."""

    def __init__(self, settings: BillingSettings) -> None:
        self._settings = settings

    def route_for(self, currency: str) -> str | None:
        return self._settings.currency_routes.get(currency)

    def pack(self, pack_id: str) -> BillingPackSettings | None:
        for pack in self._settings.packs:
            if pack.id == pack_id and pack.active:
                return pack
        return None

    def price_for(
        self, pack: BillingPackSettings, provider: str, currency: str
    ) -> BillingPackPrice | None:
        for price in pack.prices:
            if price.provider == provider and price.currency == currency:
                return price
        return None

    def _offerable_currencies(self) -> list[str]:
        """Currencies with a route and price on at least one active pack."""
        active = [p for p in self._settings.packs if p.active]
        result: list[str] = []
        for currency, provider in self._settings.currency_routes.items():
            if minor_units(currency) is None:
                continue
            if any(self.price_for(pack, provider, currency) for pack in active):
                result.append(currency)
        return result

    def lock_quote(
        self,
        *,
        pack_id: str,
        currency: str,
        fx: FxService | None,
        now: datetime,
    ) -> LockedQuote:
        """Validate pack/currency and compute the locked quote.

        Raises ``LookupError`` for an unknown pack/currency and
        ``FxUnavailable`` / ``QuoteError`` when no valid quote exists.
        """
        if not isinstance(pack_id, str) or not isinstance(currency, str):
            raise LookupError("invalid pack or currency")
        pack = self.pack(pack_id)
        if pack is None:
            raise LookupError("unknown pack")
        provider = self.route_for(currency)
        if provider is None:
            raise LookupError("unsupported currency")
        price = self.price_for(pack, provider, currency)
        if price is None:
            raise LookupError("no price for currency")
        exponent = minor_units(currency)
        if exponent is None:
            raise QuoteError("unknown ISO 4217 currency")
        if provider == "polar":
            if price.amount_minor is None or price.amount_minor <= 0:
                raise QuoteError("polar price missing")
            return LockedQuote(
                pack=pack,
                price=price,
                currency=currency,
                provider=provider,
                minor_units=exponent,
                amount_minor=int(price.amount_minor),
                fx_rate=Decimal(1),
                fx_source=PROVIDER_PRICE_SOURCE,
                fx_as_of=now,
                fx_locked_at=now,
            )
        if fx is None:
            raise FxUnavailable("FX service is unavailable")
        rate: FxRate = fx.get_rate(currency)
        amount_minor, exponent = quote_for(
            list_price_micro_usd=pack.list_price_micro_usd,
            currency=currency,
            rate=rate.rate,
        )
        return LockedQuote(
            pack=pack,
            price=price,
            currency=currency,
            provider=provider,
            minor_units=exponent,
            amount_minor=amount_minor,
            fx_rate=rate.rate,
            fx_source=rate.source,
            fx_as_of=rate.as_of,
            fx_locked_at=now,
        )

    def options(self, *, fx: FxService | None, now: datetime) -> dict[str, Any]:
        """Billing options for ``GET /admin/org/wallet/billing-options``."""
        routes: dict[str, str] = {}
        currencies: list[dict[str, Any]] = []
        rates: dict[str, FxRate | None] = {}
        for currency in self._offerable_currencies():
            provider = self.route_for(currency)
            if provider is None:
                continue
            exponent = minor_units(currency)
            if exponent is None:
                continue
            rate: FxRate | None = None
            if provider == "paystack":
                try:
                    rate = fx.get_rate(currency) if fx is not None else None
                except FxUnavailable:
                    rate = None
                if rate is None:
                    continue
            routes[currency] = provider
            rates[currency] = rate
            currencies.append(
                {
                    "code": currency,
                    "minor_units": exponent,
                    "provider": provider,
                    "fx_rate": rate_text(rate.rate) if rate is not None else "1",
                    "fx_source": rate.source if rate is not None else PROVIDER_PRICE_SOURCE,
                    "fx_as_of": (
                        rate.as_of.isoformat()
                        if rate is not None
                        else now.replace(tzinfo=UTC).isoformat()
                    ),
                    "fx_fresh": True,
                }
            )
        packs: list[dict[str, Any]] = []
        for pack in self._settings.packs:
            if not pack.active:
                continue
            indicative: dict[str, int] = {}
            for code in routes:
                provider = routes[code]
                price = self.price_for(pack, provider, code)
                if price is None:
                    continue
                if provider == "polar":
                    if price.amount_minor is None:
                        continue
                    indicative[code] = int(price.amount_minor)
                else:
                    rate = rates.get(code)
                    if rate is None:
                        continue
                    try:
                        indicative[code] = quote_for(
                            list_price_micro_usd=pack.list_price_micro_usd,
                            currency=code,
                            rate=rate.rate,
                        )[0]
                    except QuoteError:
                        continue
            if indicative:
                packs.append(
                    {
                        "id": pack.id,
                        "credit_micro_usd": pack.credit_micro_usd,
                        "list_price_micro_usd": pack.list_price_micro_usd,
                        "indicative": indicative,
                    }
                )
        return {"currency_routes": routes, "currencies": currencies, "packs": packs}
