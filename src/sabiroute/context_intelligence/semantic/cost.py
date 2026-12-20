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


def _micro(tokens: int | None, per_million: Decimal | None) -> Decimal | None:
    if tokens is None or per_million is None:
        return None
    return Decimal(tokens) * per_million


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
    entry = None
    if price_table is not None and model:
        entry = price_table.entries.get(model)
    target = None
    if price_table is not None and (target_model or model):
        target = price_table.entries.get(target_model or model or "")
    input_price = entry.input_per_million if entry is not None else None
    output_price = entry.output_per_million if entry is not None else None
    target_input_price = target.input_per_million if target is not None else input_price
    gross = _micro(tokens_saved, target_input_price)
    model_cost: Decimal | None
    if provider_reported_cost_micro is not None:
        model_cost = Decimal(str(provider_reported_cost_micro))
        provenance = "provider_reported"
    else:
        in_cost = _micro(input_tokens if input_tokens is not None else 0, input_price)
        out_cost = _micro(output_tokens if output_tokens is not None else 0, output_price)
        model_cost = None if in_cost is None or out_cost is None else in_cost + out_cost
        provenance = "estimate"
    infra = infra_hook(input_tokens or 0, output_tokens or 0, wall_ms) if infra_hook else None
    if gross is not None and model_cost is not None and infra is not None:
        net: Decimal | None = gross - model_cost - infra
        known = True
    else:
        net = None
        known = False
    return NetSaving(
        tokens_saved=tokens_saved,
        gross_saving_micro=gross,
        model_cost_micro=model_cost,
        infra_overhead_micro=infra,
        net_saving_micro=net,
        net_unknown=not known,
        provenance=provenance,
    )
