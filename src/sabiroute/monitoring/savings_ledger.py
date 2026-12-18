"""SCIE-13 (phase 76) — derived savings ledger (TE-3).

The ledger is **read-only and derived**: it stores nothing. Every figure is
recomputed from existing usage rows (TE-1 columns and the per-request
routing-decision entries) and the repo price table (``model_list``
deployment prices and currency). Buckets are reported separately and are
never summed into one figure.

Buckets. Every value is an **exact** decimal string in the currency named
next to it (never rounded, never float-encoded — a consumer can sum them
with exact decimal arithmetic), or ``null`` when unknown. Each string is a
plain decimal literal with at least six fractional digits and no trailing
zero beyond those (e.g. ``"0.000360"``, ``"0.0225"``); totals are the exact
sum of the per-key values, computed from unrounded micro amounts, so
independently rounding values can never make totals disagree with them:

* ``routing_savings`` — price of the requested alias minus the price of the
  deployment actually chosen, applied to the request's prompt/completion
  token counts. Zero when the request ran on its requested deployment or
  the chosen deployment was not cheaper. ``null`` when either model lacks a
  usable price, the currencies differ, or token counts are unknown.
* ``cache_savings`` — provider-reported cached input tokens (TE-1
  ``cached_tokens``) billed at ``cache_read_multiplier`` of the input rate
  instead of the full rate. ``null`` when the provider reported no cache
  figure (a cache hit is never inferred) or the model price is unknown.
* ``compression_savings`` — tokens removed by R6.4, read from the transform
  record carried on the request's routing-decision entries
  (``transform.tokens_saved``), priced at the input rate of the model that
  served the request. Zero when no transform record exists. ``null`` when a
  transform record exists without a usable token delta, or the model price
  is unknown.

A per-key bucket total is ``null`` when ANY request in the window has an
unknown contribution for that bucket: a partial sum is never reported as a
total. ``unpriced_requests`` counts those requests per bucket. Unknown
prices are always ``null``, never zero.
"""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

MICRO = Decimal(1_000_000)
MIN_FRACTION_DIGITS = 6
BUCKETS: tuple[str, ...] = ("routing", "cache", "compression")
DEFAULT_CACHE_READ_MULTIPLIER = Decimal("0.1")

DEFINITIONS: dict[str, str] = {
    "window": (
        "Half-open [from, to) interval in UTC derived from the requested "
        "calendar dates and timezone; usage rows are selected by admission "
        "time (created_at)."
    ),
    "routing_savings": (
        "Price of the requested alias minus the price of the deployment "
        "actually chosen, applied to the request's prompt and completion "
        "token counts. 0 when the request ran on its requested deployment "
        "or the chosen deployment was not cheaper; null when a price, token "
        "count or a shared currency is unknown."
    ),
    "cache_savings": (
        "Provider-reported cached input tokens (TE-1 cached_tokens) billed "
        "at cache_read_multiplier of the input rate instead of the full "
        "rate. null when the provider reported no cached-token figure (a "
        "cache hit is never inferred) or the model price is unknown — "
        "including when the provider reported zero cached tokens for an "
        "unpriced model."
    ),
    "compression_savings": (
        "Tokens removed by R6.4 (transform record tokens_saved on the "
        "request's routing-decision entries) priced at the input rate of "
        "the deployment that actually served the request (the transform "
        "record's priced_deployment when present, else the event's "
        "final_deployment — never the requested alias). 0 when no transform record "
        "exists; null when a transform record has no usable token delta or "
        "the model price is unknown."
    ),
    "totals": (
        "Per-bucket sums across keys only. Buckets are never summed into "
        "one figure; a bucket total is null when any key in the window has "
        "a null value for that bucket or currencies differ."
    ),
    "values": (
        "Exact decimal strings in the bucket's currency (never rounded, "
        "never floats): a plain decimal literal with at least six fractional "
        "digits. Totals are the exact sum of the per-key values; they are "
        "computed from unrounded amounts, so they always equal that sum."
    ),
    "currency": (
        "Currency of the deployment prices the figure was computed in "
        "(configured model_list currency, falling back to the account "
        "currency). null when the figure is unknown, or when the known "
        "contributions mix currencies — currencies are never summed."
    ),
    "unknown_price": (
        "An unknown price is reported as null, never as zero. "
        "unpriced_requests counts the requests with an unknown "
        "contribution for that bucket."
    ),
    "source": (
        "Derived only: existing usage rows (TE-1 columns and routing "
        "decisions) plus the configured deployment price table. The ledger "
        "stores no rows of its own."
    ),
}


def _price(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        price = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    if not price.is_finite() or price < 0:
        return None
    return price


def format_amount(micro: Decimal) -> str:
    """Exact decimal-literal string for a micro amount — no rounding.

    ``micro`` is already the final unit (rate-per-million times tokens), so
    dividing by ``MICRO`` is exact in decimal arithmetic. The output keeps at
    least six fractional digits for a stable shape and drops trailing zeros
    beyond them; it never rounds.
    """
    value = micro / MICRO
    exponent = value.as_tuple().exponent
    digits = max(
        MIN_FRACTION_DIGITS,
        -exponent if isinstance(exponent, int) and exponent < 0 else 0,
    )
    return format(value, f".{digits}f")


@dataclass(frozen=True, slots=True)
class PriceEntry:
    input_per_million: Decimal | None
    output_per_million: Decimal | None
    currency: str | None


@dataclass(frozen=True, slots=True)
class PriceTable:
    """Deployment prices from the configured ``model_list`` (no new source)."""

    entries: Mapping[str, PriceEntry]

    @classmethod
    def from_config(cls, config: Any) -> PriceTable:
        account_currency = getattr(config, "currency", None)
        entries: dict[str, PriceEntry] = {}
        for item in getattr(config, "model_list", ()) or ():
            name = getattr(item, "model_name", None)
            if not isinstance(name, str) or not name:
                continue
            currency = getattr(item, "currency", None) or account_currency
            entries[name] = PriceEntry(
                input_per_million=_price(
                    getattr(item, "input_cost_per_million_tokens", None)
                ),
                output_per_million=_price(
                    getattr(item, "output_cost_per_million_tokens", None)
                ),
                currency=(
                    currency if isinstance(currency, str) and currency else None
                ),
            )
        return cls(entries=entries)

    @classmethod
    def from_mapping(cls, mapping: Mapping[str, Any]) -> PriceTable:
        entries: dict[str, PriceEntry] = {}
        for name, raw in mapping.items():
            entries[name] = PriceEntry(
                input_per_million=_price(raw.get("input_per_million")),
                output_per_million=_price(raw.get("output_per_million")),
                currency=raw.get("currency"),
            )
        return cls(entries=entries)

    def input_price(self, deployment: str | None) -> tuple[Decimal, str] | None:
        if not deployment:
            return None
        entry = self.entries.get(deployment)
        if (
            entry is None
            or entry.input_per_million is None
            or entry.currency is None
        ):
            return None
        return entry.input_per_million, entry.currency

    def full_price(
        self, deployment: str | None
    ) -> tuple[Decimal, Decimal, str] | None:
        if not deployment:
            return None
        entry = self.entries.get(deployment)
        if (
            entry is None
            or entry.input_per_million is None
            or entry.output_per_million is None
            or entry.currency is None
        ):
            return None
        return entry.input_per_million, entry.output_per_million, entry.currency


@dataclass(frozen=True, slots=True)
class BucketResult:
    """One request's contribution to one bucket.

    ``micro`` is in micro-USD (rate-per-million * tokens); ``None`` means the
    contribution is unknown and must never be reported as zero.
    """

    micro: Decimal | None
    currency: str | None
    reason: str


def routing_contribution(event: Any, prices: PriceTable) -> BucketResult:
    requested = getattr(event, "requested_alias", None)
    served = getattr(event, "final_deployment", None)
    if not requested or not served:
        return BucketResult(None, None, "no_routing_evidence")
    requested_price = prices.full_price(requested)
    served_price = prices.full_price(served)
    if requested_price is None or served_price is None:
        return BucketResult(None, None, "unknown_price")
    req_in, req_out, req_currency = requested_price
    srv_in, srv_out, srv_currency = served_price
    if req_currency != srv_currency:
        return BucketResult(None, None, "currency_mismatch")
    prompt = getattr(event, "prompt_tokens", None)
    completion = getattr(event, "completion_tokens", None)
    if prompt is None or completion is None:
        return BucketResult(None, req_currency, "unknown_tokens")
    if requested == served:
        return BucketResult(Decimal(0), req_currency, "same_deployment")
    delta = Decimal(prompt) * (req_in - srv_in) + Decimal(completion) * (
        req_out - srv_out
    )
    if delta <= 0:
        return BucketResult(Decimal(0), req_currency, "not_cheaper")
    return BucketResult(delta, req_currency, "cheaper_deployment")


def cache_contribution(
    event: Any, prices: PriceTable, *, multiplier: Decimal
) -> BucketResult:
    cached = getattr(event, "cached_tokens", None)
    if cached is None:
        return BucketResult(None, None, "no_provider_cache_figure")
    # Resolve the serving model's price first: an unpriced deployment is
    # unknown for every bucket, whether or not the provider reported a cache
    # figure — zero cached tokens does not make the price known.
    price = prices.input_price(getattr(event, "final_deployment", None))
    if price is None:
        return BucketResult(None, None, "unknown_price")
    rate, currency = price
    if cached <= 0:
        # Provider-reported zero on a priced model: a known zero, in the
        # model's currency, with a reason distinct from a cache miss.
        return BucketResult(Decimal(0), currency, "provider_reported_zero")
    saved = Decimal(cached) * rate * (Decimal(1) - multiplier)
    return BucketResult(saved, currency, "cache_read_discount")


def _transform_deltas(event: Any) -> list[int | None] | None:
    entries = getattr(event, "routing_decisions", ()) or ()
    found: list[int | None] = []
    for entry in entries:
        if not isinstance(entry, Mapping):
            continue
        transform = entry.get("transform")
        if transform is None:
            continue
        if not isinstance(transform, Mapping):
            found.append(None)
            continue
        delta = transform.get("tokens_saved")
        if isinstance(delta, bool) or not isinstance(delta, int) or delta < 0:
            found.append(None)
        else:
            found.append(delta)
    return found if found else None


def _transform_priced_deployment(entries: Any) -> str | None:
    """The serving deployment recorded on a transform entry, if any.

    The usage finalizer attaches ``priced_deployment`` once routing has chosen
    the deployment (a cheaper routed alias or a fallback). When a record was
    written without it (older rows, direct tests) the event's
    ``final_deployment`` is the serving model and is used instead.
    """
    for entry in entries:
        if not isinstance(entry, Mapping):
            continue
        transform = entry.get("transform")
        if not isinstance(transform, Mapping):
            continue
        recorded = transform.get("priced_deployment")
        if isinstance(recorded, str) and recorded:
            return recorded
    return None


def compression_contribution(event: Any, prices: PriceTable) -> BucketResult:
    deltas = _transform_deltas(event)
    if not deltas:
        # No R6.4 transform record: zero tokens were removed by compression.
        return BucketResult(Decimal(0), None, "no_transform")
    if any(delta is None for delta in deltas):
        return BucketResult(None, None, "unknown_delta")
    tokens_saved = sum(delta for delta in deltas if delta is not None)
    # Price at the deployment that actually served the request: the transform
    # entry records it once routing/fallback selected it. Fall back to the
    # event's final_deployment for records that do not carry the basis.
    priced_deployment = _transform_priced_deployment(
        getattr(event, "routing_decisions", ()) or ()
    ) or getattr(event, "final_deployment", None)
    price = prices.input_price(priced_deployment)
    if price is None:
        return BucketResult(None, None, "unknown_price")
    rate, currency = price
    if tokens_saved == 0:
        return BucketResult(Decimal(0), currency, "no_tokens_removed")
    return BucketResult(Decimal(tokens_saved) * rate, currency, "tokens_removed")


@dataclass(slots=True)
class _Accumulator:
    micro: Decimal = Decimal(0)
    known: int = 0
    unknown: int = 0
    currency: str | None = None
    mixed_currency: bool = False

    def add(self, result: BucketResult) -> None:
        if result.micro is None:
            self.unknown += 1
            return
        self.known += 1
        self.micro += result.micro
        if result.currency is not None:
            if self.currency is None:
                self.currency = result.currency
            elif self.currency != result.currency:
                self.mixed_currency = True

    def finalize(self) -> tuple[Decimal | None, str | None]:
        if self.known == 0 or self.unknown > 0 or self.mixed_currency:
            return None, None
        return self.micro, self.currency


def aggregate_savings(
    events: Sequence[Any],
    *,
    prices: PriceTable,
    buckets: Sequence[str] = BUCKETS,
    cache_read_multiplier: Decimal = DEFAULT_CACHE_READ_MULTIPLIER,
    window: Mapping[str, Any] | None = None,
    enabled: bool = True,
) -> dict[str, Any]:
    """Build the ledger report. Read-only: nothing is stored anywhere."""

    active = [bucket for bucket in BUCKETS if bucket in set(buckets)]
    grouped: OrderedDict[str, dict[str, _Accumulator]] = OrderedDict()
    key_requests: dict[str, int] = {}
    if enabled:
        for event in events:
            key_id = getattr(event, "key_id", None) or "unknown"
            key_requests[key_id] = key_requests.get(key_id, 0) + 1
            accumulators = grouped.setdefault(
                key_id, {bucket: _Accumulator() for bucket in active}
            )
            if "routing" in accumulators:
                accumulators["routing"].add(routing_contribution(event, prices))
            if "cache" in accumulators:
                accumulators["cache"].add(
                    cache_contribution(
                        event, prices, multiplier=cache_read_multiplier
                    )
                )
            if "compression" in accumulators:
                accumulators["compression"].add(
                    compression_contribution(event, prices)
                )

    finalized: dict[str, dict[str, tuple[Decimal | None, str | None]]] = {}
    rows: list[dict[str, Any]] = []
    for key_id in sorted(grouped):
        accumulators = grouped[key_id]
        finalized[key_id] = {
            bucket: accumulators[bucket].finalize() for bucket in active
        }
        row: dict[str, Any] = {"key_id": key_id, "requests": key_requests[key_id]}
        currencies: set[str] = set()
        unpriced: dict[str, int] = {}
        for bucket in active:
            value, currency = finalized[key_id][bucket]
            row[f"{bucket}_savings"] = (
                format_amount(value) if value is not None else None
            )
            if currency is not None:
                currencies.add(currency)
            if accumulators[bucket].unknown:
                unpriced[bucket] = accumulators[bucket].unknown
        row["currency"] = next(iter(currencies)) if len(currencies) == 1 else None
        row["unpriced_requests"] = unpriced
        rows.append(row)

    totals: dict[str, Any] = {}
    for bucket in active:
        total_micro = Decimal(0)
        currencies = set()
        complete = bool(rows)
        for key_id in grouped:
            value, currency = finalized[key_id][bucket]
            if value is None:
                complete = False
                continue
            total_micro += value
            if currency is not None:
                currencies.add(currency)
        if not complete or len(currencies) > 1:
            totals[f"{bucket}_savings"] = None
            totals[f"{bucket}_currency"] = None
        else:
            totals[f"{bucket}_savings"] = format_amount(total_micro)
            totals[f"{bucket}_currency"] = (
                next(iter(currencies)) if len(currencies) == 1 else None
            )

    return {
        "window": dict(window) if window is not None else None,
        "enabled": enabled,
        "buckets": active,
        "keys": rows,
        "totals": totals,
        "unknown_price": None,
        "definitions": dict(DEFINITIONS),
    }
