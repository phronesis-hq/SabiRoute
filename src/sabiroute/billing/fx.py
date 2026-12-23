"""G-WP-05B: server-side FX service with freshness, failover and disagreement.

Source chain is deterministic (``fx_provider_order``): the first valid fresh
quote is selected; any other fresh source covering the same currency is
compared and a divergence over ``fx_max_disagreement_bps`` fails closed.
No averaging, no triangulation and no fallback constant.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from ..config.models import BillingSettings, FxSourceSettings
from .currency import minor_units

MAX_FRACTION_DIGITS = 18
_QUANTUM_18 = Decimal(1).scaleb(-MAX_FRACTION_DIGITS)
MICRO = Decimal(1_000_000)
# Non-FX sentinel for Polar provider-priced currencies: never a market rate and
# never a source for get_rate, so it cannot enter the disagreement check.
PROVIDER_PRICE_SOURCE = "provider_price"


class FxUnavailable(RuntimeError):
    """No valid fresh quote for the requested currency (maps to 503)."""


class QuoteError(ValueError):
    """A computed presentment amount is not usable (maps to 422/503)."""


@dataclass(frozen=True)
class FxRate:
    base: str
    quote: str
    rate: Decimal
    source: str
    as_of: datetime
    captured_at: datetime


def canonical_rate(value: Any) -> Decimal:
    """Positive finite canonical decimal, at most 18 fractional digits."""
    if isinstance(value, bool) or isinstance(value, float):
        raise ValueError("rate must not be a binary float")
    try:
        rate = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise ValueError("rate is not a decimal") from None
    if not rate.is_finite() or rate <= 0:
        raise ValueError("rate must be positive and finite")
    if rate.as_tuple().exponent < -MAX_FRACTION_DIGITS:  # type: ignore[operator]
        rate = rate.quantize(_QUANTUM_18, rounding=ROUND_DOWN)
    normalized = rate.normalize()
    if normalized.as_tuple().exponent > 0:  # type: ignore[operator]
        normalized = normalized.quantize(Decimal(1))
    return normalized


def rate_text(rate: Decimal) -> str:
    """Fixed-point canonical string (no exponent notation)."""
    return format(canonical_rate(rate), "f")


def _parse_date(raw: str) -> datetime:
    try:
        return datetime.fromisoformat(raw).replace(tzinfo=UTC)
    except ValueError:
        raise ValueError("invalid snapshot date") from None


def parse_exchange_api(body: str) -> tuple[dict[str, Decimal], datetime]:
    """fawazahmed0/exchange-api USD snapshot: ``{date, usd: {code: rate}}``."""
    payload = json.loads(body, parse_float=Decimal)
    if not isinstance(payload, dict):
        raise ValueError("snapshot is not an object")
    usd = payload.get("usd")
    as_of = payload.get("date")
    if not isinstance(usd, dict) or not isinstance(as_of, str):
        raise ValueError("snapshot missing usd/date")
    rates: dict[str, Decimal] = {}
    for code, value in usd.items():
        if isinstance(code, str) and code.isalpha() and len(code) == 3:
            try:
                rates[code.upper()] = canonical_rate(value)
            except ValueError:
                continue
    return rates, _parse_date(as_of)


def parse_frankfurter(body: str) -> tuple[dict[str, Decimal], datetime]:
    """Frankfurter latest snapshot: ``{base: "USD", date, rates: {...}}``."""
    payload = json.loads(body, parse_float=Decimal)
    if not isinstance(payload, dict) or payload.get("base") != "USD":
        raise ValueError("frankfurter snapshot must be USD base")
    raw_rates = payload.get("rates")
    as_of = payload.get("date")
    if not isinstance(raw_rates, dict) or not isinstance(as_of, str):
        raise ValueError("frankfurter snapshot missing rates/date")
    rates = {
        str(code).upper(): canonical_rate(value)
        for code, value in raw_rates.items()
        if isinstance(code, str)
    }
    return rates, _parse_date(as_of)


def parse_oxr(body: str) -> tuple[dict[str, Decimal], datetime]:
    """Open Exchange Rates latest snapshot: ``{timestamp, base: "USD", rates}``."""
    payload = json.loads(body, parse_float=Decimal)
    if not isinstance(payload, dict) or payload.get("base") != "USD":
        raise ValueError("OXR snapshot must be USD base")
    raw_rates = payload.get("rates")
    stamp = payload.get("timestamp")
    if not isinstance(raw_rates, dict) or not isinstance(stamp, (int, float)):
        raise ValueError("OXR snapshot missing rates/timestamp")
    if isinstance(stamp, bool):
        raise ValueError("OXR timestamp invalid")
    rates = {
        str(code).upper(): canonical_rate(value)
        for code, value in raw_rates.items()
        if isinstance(code, str)
    }
    return rates, datetime.fromtimestamp(int(stamp), UTC)


PARSERS: dict[str, Callable[[str], tuple[dict[str, Decimal], datetime]]] = {
    "exchange_api": parse_exchange_api,
    "frankfurter": parse_frankfurter,
    "open_exchange_rates": parse_oxr,
}


def http_get_text(url: str, *, timeout: float = 5.0) -> str:
    """Default fetcher. Never called from unit tests (fetchers are injected)."""
    import httpx

    response = httpx.get(url, timeout=timeout)
    response.raise_for_status()
    return response.text


@dataclass
class _Snapshot:
    rates: dict[str, Decimal]
    as_of: datetime
    captured_at: datetime


class FxSource:
    """One configured source: fetch, parse, freshness and cache."""

    def __init__(
        self,
        name: str,
        settings: FxSourceSettings,
        *,
        fetcher: Callable[[str], str],
        clock: Callable[[], datetime],
    ) -> None:
        self.name = name
        self.settings = settings
        self._fetcher = fetcher
        self._clock = clock
        self._cache: _Snapshot | None = None

    def url(self) -> str | None:
        if not self.settings.enabled or not self.settings.base_url:
            return None
        base = self.settings.base_url.rstrip("/")
        path = self.settings.snapshot_path or ""
        url = base + (path if path.startswith("/") else f"/{path}")
        if self.name == "open_exchange_rates":
            app_id = self._credential()
            if not app_id:
                return None
            sep = "&" if "?" in url else "?"
            url = f"{url}{sep}app_id={app_id}"
        return url

    def _credential(self) -> str | None:
        env = self.settings.credential_env
        if not env:
            return None
        value = os.environ.get(env, "").strip()
        return value or None

    def snapshot(self) -> _Snapshot | None:
        now = self._clock()
        cached = self._cache
        if cached is not None:
            cache_age = (now - cached.captured_at).total_seconds()
            age = (now - cached.as_of).total_seconds()
            if cache_age < self.settings.cache_seconds and age <= self.settings.max_age_seconds:
                return cached
        url = self.url()
        if url is None:
            return None
        try:
            body = self._fetcher(url)
            rates, as_of = PARSERS[self.name](body)
        except Exception:
            return None
        if as_of.tzinfo is None:
            as_of = as_of.replace(tzinfo=UTC)
        if (now - as_of).total_seconds() > self.settings.max_age_seconds:
            return None
        if as_of > now:
            # A publication timestamp in the future is not fresh evidence.
            return None
        snap = _Snapshot(rates=rates, as_of=as_of, captured_at=now)
        self._cache = snap
        return snap


def _disagree(a: Decimal, b: Decimal, max_bps: int) -> bool:
    divergence = abs(a - b) / a * Decimal(10_000)
    return divergence > Decimal(max_bps)


class FxService:
    """Deterministic multi-source rate lookup (spec §5.2)."""

    def __init__(
        self,
        sources: Mapping[str, FxSource],
        *,
        provider_order: tuple[str, ...],
        max_disagreement_bps: int,
        clock: Callable[[], datetime],
    ) -> None:
        self._sources = dict(sources)
        self._order = provider_order
        self._bps = max_disagreement_bps
        self._clock = clock

    @classmethod
    def from_settings(
        cls,
        settings: BillingSettings,
        *,
        fetcher: Callable[[str], str] = http_get_text,
        clock: Callable[[], datetime] | None = None,
    ) -> FxService:
        now = clock or (lambda: datetime.now(UTC))
        sources = {
            name: FxSource(name, source, fetcher=fetcher, clock=now)
            for name, source in settings.fx_sources.items()
        }
        return cls(
            sources,
            provider_order=settings.fx_provider_order,
            max_disagreement_bps=settings.fx_max_disagreement_bps,
            clock=now,
        )

    def get_rate(self, quote: str) -> FxRate:
        now = self._clock()
        if quote == "USD":
            return FxRate("USD", "USD", Decimal(1), "identity", now, now)
        valid: list[FxRate] = []
        for name in self._order:
            source = self._sources.get(name)
            if source is None or name == PROVIDER_PRICE_SOURCE:
                continue
            snap = source.snapshot()
            if snap is None:
                continue
            rate = snap.rates.get(quote)
            if rate is None:
                continue
            valid.append(FxRate("USD", quote, rate, name, snap.as_of, now))
        if not valid:
            raise FxUnavailable(f"no fresh FX quote for {quote}")
        selected = valid[0]
        for other in valid[1:]:
            if other.source == PROVIDER_PRICE_SOURCE:
                continue
            if _disagree(selected.rate, other.rate, self._bps):
                raise FxUnavailable(f"FX sources disagree for {quote}")
        return selected


def presentment_amount_minor(list_price_micro_usd: int, rate: Decimal, exponent: int) -> int:
    """Spec §5.3: quantize((micro/1e6) * rate * 10^E, ROUND_HALF_UP)."""
    value = Decimal(list_price_micro_usd) * rate * (Decimal(10) ** exponent) / MICRO
    amount = int(value.quantize(Decimal(1), rounding=ROUND_HALF_UP))
    if amount <= 0:
        raise QuoteError("presentment amount is not positive")
    return amount


def presentment_minor_to_micro_usd(amount_minor: int, rate: Decimal, exponent: int) -> int:
    """Reverse of the quote: presentment minor -> integer micro-USD, HALF_UP."""
    value = Decimal(amount_minor) * MICRO / (rate * (Decimal(10) ** exponent))
    return int(value.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def quote_for(
    *,
    list_price_micro_usd: int,
    currency: str,
    rate: Decimal,
) -> tuple[int, int]:
    """Return ``(presentment_amount_minor, minor_units)`` for a pack."""
    exponent = minor_units(currency)
    if exponent is None:
        raise QuoteError(f"unknown ISO 4217 currency {currency}")
    return presentment_amount_minor(list_price_micro_usd, rate, exponent), exponent
