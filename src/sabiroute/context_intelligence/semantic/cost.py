"""SCIE-11 net-savings model (gate 7, spec §12.4).

net = value of text tokens saved - model inference cost - infrastructure
overhead. Any unknown component makes the net saving unknown (``None``),
never zero. Buckets stay separate (gate 9): a semantic entry only ever goes
into the existing ``compression`` bucket.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from ...monitoring.savings_ledger import PriceTable

InfraCostHook = Callable[[int, int, float | None], Decimal | None]


@dataclass(frozen=True)
class NetSaving:
    tokens_saved: int
    gross_saving_micro: Decimal | None
    model_cost_micro: Decimal | None
    infra_overhead_micro: Decimal | None
    net_saving_micro: Decimal | None
    net_unknown: bool
    provenance: str
    currency: str | None = None


def _micro(tokens: int | None, per_million: Decimal | None) -> Decimal | None:
    if tokens is None or per_million is None:
        return None
    return Decimal(tokens) * per_million


def _finite(value: Decimal | None) -> Decimal | None:
    if value is None or not value.is_finite():
        return None
    return value


def unknown_saving(tokens_saved: int, *, provenance: str = "unknown") -> NetSaving:
    """A net saving whose components are unknown; never zero."""

    return NetSaving(
        tokens_saved=tokens_saved,
        gross_saving_micro=None,
        model_cost_micro=None,
        infra_overhead_micro=None,
        net_saving_micro=None,
        net_unknown=True,
        provenance=provenance,
    )


def net_saving(
    *,
    tokens_saved: int,
    input_tokens: int | None,
    output_tokens: int | None,
    wall_ms: float | None,
    price_table: PriceTable | None,
    provider: str | None,
    model: str | None,
    infra_hook: InfraCostHook | None,
    provider_reported_cost_micro: Any = None,
    target_provider: str | None = None,
    target_model: str | None = None,
) -> NetSaving:
    """net = gross - model cost - infra overhead; any unknown stays unknown.

    Gross is priced in the currency of the request (target) model, model cost
    in the currency of the semantic model. When either currency is missing or
    they differ, the net saving is unknown (currencies are never mixed).
    """

    del target_provider  # kept for the call shape; the table is keyed by model
    try:
        entry = None
        if price_table is not None and model:
            entry = price_table.entries.get(model)
        target = None
        if price_table is not None and target_model:
            target = price_table.entries.get(target_model)
        input_price = entry.input_per_million if entry is not None else None
        output_price = entry.output_per_million if entry is not None else None
        target_input_price = target.input_per_million if target is not None else input_price
        gross = _finite(_micro(tokens_saved, target_input_price))
        model_cost: Decimal | None
        if provider_reported_cost_micro is not None:
            try:
                model_cost = _finite(Decimal(str(provider_reported_cost_micro)))
            except Exception:  # noqa: BLE001 - malformed provider cost is unknown
                model_cost = None
            provenance = "provider_reported"
        elif input_tokens is None or output_tokens is None:
            # Missing usage cannot be treated as zero: model cost is unknown.
            model_cost = None
            provenance = "estimate"
        else:
            in_cost = _micro(input_tokens, input_price)
            out_cost = _micro(output_tokens, output_price)
            model_cost = (
                None if in_cost is None or out_cost is None else _finite(in_cost + out_cost)
            )
            provenance = "estimate"
        infra: Decimal | None = None
        if infra_hook is not None:
            try:
                infra = _finite(infra_hook(input_tokens or 0, output_tokens or 0, wall_ms))
            except Exception:  # noqa: BLE001 - an infra hook failure is unknown
                infra = None
        target_currency = target.currency if target is not None else None
        model_currency = entry.currency if entry is not None else None
        # Infrastructure costs are micro-USD unless a currency is named.
        infra_currency = getattr(infra_hook, "currency", None) or "USD"
        same_currency = bool(
            target_currency
            and model_currency
            and target_currency == model_currency
            and (infra is None or infra_currency == target_currency)
        )
        if gross is not None and model_cost is not None and infra is not None and same_currency:
            net: Decimal | None = _finite(gross - model_cost - infra)
        else:
            net = None
        known = net is not None
        return NetSaving(
            tokens_saved=tokens_saved,
            gross_saving_micro=gross if same_currency else None,
            model_cost_micro=model_cost,
            infra_overhead_micro=infra,
            net_saving_micro=net,
            net_unknown=not known,
            provenance=provenance,
            currency=target_currency if same_currency else None,
        )
    except Exception:  # noqa: BLE001 - cost accounting never raises on the request path
        return unknown_saving(tokens_saved)
