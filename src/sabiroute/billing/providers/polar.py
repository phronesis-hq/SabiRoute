"""G-WP-05B: Polar adapter (one-time checkout + Svix-style webhook signature).

Event names, headers and amount-unit rules are pinned by adapter fixtures;
they are re-checked against Polar's live documentation before enablement.
Only one-time ``order.paid`` events grant credits; subscription events never do.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
from typing import Any

from ...billing.checkout import VerifyResult
from ..currency import minor_units
from . import (
    InvalidSignature,
    NormalizedEvent,
    ProviderCheckout,
    ProviderError,
)


def _minor_from_polar_units(amount: int, exponent: int) -> int:
    """Polar amounts are in the currency's smallest unit (Polar fixed-pricing docs),
    unlike Paystack's fixed x100 subunit convention; >2-decimal currencies refused.
    """
    if exponent > 2:
        raise ProviderError("unsupported_currency_units")
    return int(amount)

POLAR_API_BASE = "https://api.polar.sh"
_PAID_STATUSES = {"confirmed", "succeeded"}
_WEBHOOK_TIMESTAMP_TOLERANCE_SECONDS = 300


class PolarAdapter:
    provider = "polar"

    def __init__(
        self,
        *,
        access_token: str | None,
        webhook_secret: str | None,
        base_url: str = POLAR_API_BASE,
        client: Any = None,
    ) -> None:
        self._token = access_token or os.environ.get("SABIROUTE_POLAR_ACCESS_TOKEN") or ""
        self._webhook_secret = (
            webhook_secret or os.environ.get("SABIROUTE_POLAR_WEBHOOK_SECRET") or ""
        )
        self._base = base_url.rstrip("/")
        self._client = client

    def _http(self) -> Any:
        if self._client is None:
            import httpx

            self._client = httpx.Client(timeout=15.0)
        return self._client

    def _call(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        if not self._token:
            raise ProviderError("polar_credentials_missing")
        headers = {"Authorization": f"Bearer {self._token}"}
        try:
            response = self._http().request(method, self._base + path, headers=headers, **kwargs)
            payload = response.json()
        except Exception:
            raise ProviderError("polar_unavailable") from None
        if not isinstance(payload, dict):
            raise ProviderError("polar_bad_response")
        return payload

    def initiate(self, intent: dict[str, Any], pack: Any, quote: Any) -> ProviderCheckout:
        product_id = getattr(quote.price, "polar_product_id", None)
        if not product_id:
            raise ProviderError("polar_product_missing")
        body: dict[str, Any] = {
            "products": [product_id],
            # PresentmentCurrency is lowercase; passing it stops Polar guessing
            # the currency from the server IP (Polar docs, CheckoutProductsCreate).
            "currency": quote.currency.lower(),
            "metadata": {"reference": intent["reference"], "pack_id": pack.id},
        }
        success_url = intent.get("success_url")
        if isinstance(success_url, str) and success_url:
            body["success_url"] = success_url
        data = self._call("POST", "/v1/checkouts/", json=body)
        url = data.get("url")
        checkout_id = data.get("id")
        if not isinstance(url, str) or not url or not isinstance(checkout_id, str):
            raise ProviderError("polar_bad_response")
        return ProviderCheckout("polar", url, checkout_id)

    def verify(self, intent: dict[str, Any]) -> VerifyResult:
        checkout_id = intent.get("provider_checkout_id")
        if not checkout_id:
            raise ProviderError("polar_checkout_missing")
        data = self._call("GET", f"/v1/checkouts/{checkout_id}")
        raw_status = str(data.get("status", "")).lower()
        status = (
            "paid"
            if raw_status in _PAID_STATUSES
            else ("failed" if raw_status in ("failed", "expired") else "pending")
        )
        currency = str(data.get("currency", "")).upper() or None
        amount_minor: int | None = None
        amount = data.get("amount")
        if currency and isinstance(amount, int) and not isinstance(amount, bool):
            exponent = minor_units(currency)
            if exponent is not None:
                try:
                    amount_minor = _minor_from_polar_units(amount, exponent)
                except ProviderError:
                    amount_minor = None
        order_id = data.get("order_id") or data.get("id")
        return VerifyResult(
            status=status,
            amount_minor=amount_minor,
            currency=currency,
            provider_order_id=str(order_id) if order_id is not None else None,
        )

    def _signing_keys(self) -> list[bytes]:
        # Polar delivery docs (2026-10): new endpoints issue a ``whsec_``
        # Standard Webhooks secret (base64 key after the prefix); endpoints made
        # before 2026-09-08 use Polar's original HMAC keyed by the raw secret
        # string. Try both, as the official SDKs do. ``polar_whs_`` is Polar's
        # older prefix for the same key scheme.
        secret = self._webhook_secret
        keys: list[bytes] = []
        for prefix in ("whsec_", "polar_whs_"):
            if secret.startswith(prefix):
                try:
                    keys.append(base64.b64decode(secret.removeprefix(prefix)))
                except Exception:
                    pass
        keys.append(secret.encode("utf-8"))
        return keys

    def verify_webhook(self, raw_body: bytes, headers: Any) -> NormalizedEvent:
        if not self._webhook_secret:
            raise InvalidSignature("invalid_signature")
        event_id = headers.get("webhook-id", "") if headers else ""
        timestamp = headers.get("webhook-timestamp", "") if headers else ""
        signature_header = headers.get("webhook-signature", "") if headers else ""
        if not event_id or not timestamp or not signature_header:
            raise InvalidSignature("invalid_signature")
        try:
            timestamp_seconds = int(timestamp)
        except (TypeError, ValueError):
            raise InvalidSignature("invalid_signature") from None
        if abs(int(time.time()) - timestamp_seconds) > _WEBHOOK_TIMESTAMP_TOLERANCE_SECONDS:
            raise InvalidSignature("invalid_signature")
        signed = f"{event_id}.{timestamp}.".encode() + raw_body
        presented = [
            part.strip().removeprefix("v1,")
            for part in signature_header.split(" ")
            if part.strip()
        ]
        matched = any(
            hmac.compare_digest(
                base64.b64encode(hmac.new(key, signed, hashlib.sha256).digest()).decode(),
                item,
            )
            for key in self._signing_keys()
            for item in presented
        )
        if not matched:
            raise InvalidSignature("invalid_signature")
        payload = json.loads(raw_body.decode("utf-8"))
        if not isinstance(payload, dict) or not isinstance(payload.get("type"), str):
            raise ProviderError("bad_payload")
        raw_data = payload.get("data")
        data: dict[str, Any] = raw_data if isinstance(raw_data, dict) else {}
        raw_meta = data.get("metadata")
        metadata: dict[str, Any] = raw_meta if isinstance(raw_meta, dict) else {}
        reference = metadata.get("reference")
        reference = reference if isinstance(reference, str) else None
        currency = data.get("currency")
        currency = currency.upper() if isinstance(currency, str) and currency else None
        amount_minor: int | None = None
        amount = data.get("amount")
        if currency and isinstance(amount, int) and not isinstance(amount, bool):
            exponent = minor_units(currency)
            if exponent is not None:
                try:
                    amount_minor = _minor_from_polar_units(amount, exponent)
                except ProviderError:
                    amount_minor = None
        order_id = data.get("order_id") or data.get("id")
        return NormalizedEvent(
            event_id=event_id,
            event_type=str(payload["type"]),
            reference=reference,
            provider_order_id=str(order_id) if order_id is not None else None,
            amount_minor=amount_minor,
            currency=currency,
            data={},
        )
