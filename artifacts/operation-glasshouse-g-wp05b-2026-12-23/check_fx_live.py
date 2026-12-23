"""Live FX proof for G-WP-05B (2026-12-23). Uses the shipped parsers and FxService.

Read-only: fetches the public default snapshot URLs. No credentials are used.
"""
from __future__ import annotations

import sys
from datetime import UTC, datetime
from decimal import Decimal

sys.path.insert(0, "src")

from sabiroute.billing.fx import (  # noqa: E402
    FxService,
    FxSource,
    FxUnavailable,
    http_get_text,
)
from sabiroute.config.models import BillingSettings, FxSourceSettings  # noqa: E402

CURRENCIES = ["USD", "EUR", "GBP", "CAD", "CNY", "INR", "NGN", "GHS", "KES", "ZAR", "RWF", "XOF", "KWD"]
settings = BillingSettings()
now = datetime.now(UTC)


def line(msg: str) -> None:
    print(msg, flush=True)


line(f"now_utc={now.isoformat()}")
line("--- configured default sources")
for name, src in settings.fx_sources.items():
    line(f"{name}: enabled={src.enabled} cache_seconds={src.cache_seconds} max_age_seconds={src.max_age_seconds} base_url={src.base_url} credential_env={src.credential_env}")
line(f"fx_provider_order={settings.fx_provider_order} fx_max_disagreement_bps={settings.fx_max_disagreement_bps}")

# --- 1. live fetch of each source snapshot, parse and freshness
calls: list[str] = []


def counting(url: str) -> str:
    calls.append(url)
    return http_get_text(url)


live_sources: dict[str, FxSource] = {}
for name in ("exchange_api", "frankfurter"):
    src = FxSource(name, settings.fx_sources[name], fetcher=counting, clock=lambda n=now: n)
    snap = src.snapshot()
    if snap is None:
        line(f"{name}: SNAPSHOT_UNAVAILABLE (fetch/parse/freshness failed)")
        continue
    live_sources[name] = src
    age_h = (now - snap.as_of).total_seconds() / 3600
    line(f"{name}: ok as_of={snap.as_of.isoformat()} age_hours={age_h:.2f} currencies={len(snap.rates)}")
    for c in CURRENCIES:
        if c in ("USD", "KWD", "XOF"):
            line(f"  {name}[{c}]={'present' if c in snap.rates else 'absent'} {snap.rates.get(c, '')}")
    # second call must hit cache (no new fetch)
    before = len(calls)
    src.snapshot()
    assert len(calls) == before, f"{name}: cache miss on second snapshot"
    line(f"  cache: second snapshot() made 0 fetches (cache_seconds={settings.fx_sources[name].cache_seconds})")

# --- 2. live FxService lookup per currency (deterministic order + cross-check)
svc = FxService(live_sources, provider_order=("exchange_api", "frankfurter"), max_disagreement_bps=settings.fx_max_disagreement_bps, clock=lambda: now)
line("--- live get_rate")
for c in CURRENCIES:
    try:
        r = svc.get_rate(c)
        line(f"{c}: rate={r.rate} source={r.source} as_of={r.as_of.isoformat()}")
    except FxUnavailable as exc:
        line(f"{c}: FxUnavailable({exc})")

# --- 3. failover: primary broken/malformed -> frankfurter serves EUR
class _Broken:
    def snapshot(self):
        return None


failover = FxService({"exchange_api": _Broken(), "frankfurter": live_sources.get("frankfurter") or FxSource("frankfurter", settings.fx_sources["frankfurter"], fetcher=counting, clock=lambda: now)}, provider_order=("exchange_api", "frankfurter"), max_disagreement_bps=200, clock=lambda: now)
try:
    r = failover.get_rate("EUR")
    line(f"failover: primary unavailable -> EUR served by {r.source} rate={r.rate} (expected frankfurter)")
except FxUnavailable as exc:
    line(f"failover: FxUnavailable({exc})")

# --- 4. disagreement > 200 bps fails closed (live exchange_api vs synthetic 5% off frankfurter)
class _Skewed:
    def __init__(self, source: FxSource, factor: Decimal, key: str) -> None:
        self._snap = source.snapshot()
        self._factor, self._key = factor, key

    def snapshot(self):
        import dataclasses
        s = self._snap
        if s is None or self._key not in s.rates:
            return None
        rates = dict(s.rates)
        rates[self._key] = rates[self._key] * self._factor
        return dataclasses.replace(s, rates=rates)


primary = live_sources.get("exchange_api")
if primary is not None and primary.snapshot() is not None and "EUR" in primary.snapshot().rates:
    disagree = FxService({"exchange_api": primary, "frankfurter": _Skewed(primary, Decimal("1.05"), "EUR")}, provider_order=("exchange_api", "frankfurter"), max_disagreement_bps=200, clock=lambda: now)
    try:
        r = disagree.get_rate("EUR")
        line(f"disagreement: UNEXPECTED rate selected source={r.source}")
    except FxUnavailable as exc:
        line(f"disagreement: +5% synthetic frankfurter EUR -> {type(exc).__name__}({exc}) (fail-closed)")
    within = FxService({"exchange_api": primary, "frankfurter": _Skewed(primary, Decimal("1.001"), "EUR")}, provider_order=("exchange_api", "frankfurter"), max_disagreement_bps=200, clock=lambda: now)
    try:
        r = within.get_rate("EUR")
        line(f"disagreement-within: +10 bps synthetic -> selected source={r.source} (allowed)")
    except FxUnavailable as exc:
        line(f"disagreement-within: UNEXPECTED {exc}")
else:
    line("disagreement: SKIPPED (live exchange_api EUR not available)")

# --- 5. no fallback constant when every source fails / currency absent
dead = FxService({"exchange_api": _Broken(), "frankfurter": _Broken()}, provider_order=("exchange_api", "frankfurter"), max_disagreement_bps=200, clock=lambda: now)
for c in ("EUR", "NGN", "RWF"):
    try:
        r = dead.get_rate(c)
        line(f"outage {c}: UNEXPECTED rate {r.rate}")
    except FxUnavailable as exc:
        line(f"outage {c}: FxUnavailable({exc}) (no fallback constant)")
absent = FxService(live_sources, provider_order=tuple(live_sources), max_disagreement_bps=200, clock=lambda: now)
for c in ("XOF",):
    try:
        r = absent.get_rate(c)
        line(f"absent-check {c}: rate present from {r.source}")
    except FxUnavailable as exc:
        line(f"absent-check {c}: FxUnavailable({exc})")

# --- 6. OXR optional tertiary is disabled by default without a credential
oxr = settings.fx_sources["open_exchange_rates"]
oxr_src = FxSource("open_exchange_rates", oxr, fetcher=counting, clock=lambda: now)
line(f"oxr: enabled={oxr.enabled} max_age_seconds={oxr.max_age_seconds} url_without_credential={oxr_src.url()} snapshot={oxr_src.snapshot()}")
line(f"total_http_fetches={len(calls)}")
line("DONE")
