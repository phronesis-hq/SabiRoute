"""G-WP-05B: Paystack adapter (transaction initialize/verify + HMAC-SHA512 webhook).

Event names, header and amount-unit rules are pinned by adapter fixtures;
they are re-checked against Paystack's live documentation before enablement.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
from typing import Any

from ...billing.checkout import VerifyResult
from ..currency import minor_units
from . import (
    InvalidSignature,
    NormalizedEvent,
    ProviderCheckout,
    ProviderError,
    from_provider_units,
    to_provider_units,
)

PAYSTACK_API_BASE = "https://api.paystack.co"


class PaystackAdapter:
    provider = "paystack"

    def __init__(
        self,
        *,
        secret_key: str | None,
        base_url: str = PAYSTACK_API_BASE,
        client: Any = None,
    ) -> None:
        self._secret = secret_key or os.environ.get("SABIROUTE_PAYSTACK_SECRET_KEY") or ""
        self._base = base_url.rstrip("/")
        self._client = client

    def _http(self) -> Any:
        if self._client is None:
            import httpx

            self._client = httpx.Client(timeout=15.0)
        return self._client

    def _call(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        if not self._secret:
            raise ProviderError("paystack_credentials_missing")
        headers = {"Authorization": f"Bearer {self._secret}"}
        try:
            response = self._http().request(method, self._base + path, headers=headers, **kwargs)
            payload = response.json()
        except Exception:
            raise ProviderError("paystack_unavailable") from None
        if not isinstance(payload, dict) or not payload.get("status"):
            raise ProviderError("paystack_rejected")
        data = payload.get("data")
        if not isinstance(data, dict):
            raise ProviderError("paystack_bad_response")
        return data

    def initiate(self, intent: dict[str, Any], pack: Any, quote: Any) -> ProviderCheckout:
        currency = quote.currency
        exponent = minor_units(currency)
        if exponent is None:
            raise ProviderError("unsupported_currency_units")
        email = intent.get("customer_email")
        if not isinstance(email, str) or not email:
            raise ProviderError("paystack_email_required")
        body = {
            "email": email,
            "amount": to_provider_units(int(quote.amount_minor), exponent),
            "currency": currency,
            "reference": intent["reference"],
            "metadata": {"reference": intent["reference"], "pack_id": pack.id},
        }
        data = self._call("POST", "/transaction/initialize", json=body)
        url = data.get("authorization_url")
        reference = data.get("reference") or intent["reference"]
        if not isinstance(url, str) or not url:
            raise ProviderError("paystack_bad_response")
        return ProviderCheckout("paystack", url, str(reference))

    def verify(self, intent: dict[str, Any]) -> VerifyResult:
        reference = intent.get("provider_checkout_id") or intent["reference"]
        data = self._call("GET", f"/transaction/verify/{reference}")
        raw_status = str(data.get("status", "")).lower()
        status = {"success": "paid", "failed": "failed", "abandoned": "failed"}.get(
            raw_status, "pending"
        )
        currency = str(data.get("currency", "")).upper() or None
        amount_minor: int | None = None
        amount = data.get("amount")
        if currency and isinstance(amount, int) and not isinstance(amount, bool):
            exponent = minor_units(currency)
            if exponent is not None:
                try:
                    amount_minor = from_provider_units(amount, exponent)
                except ProviderError:
                    amount_minor = None
        order_id = data.get("id")
        return VerifyResult(
            status=status,
            amount_minor=amount_minor,
            currency=currency,
            provider_order_id=str(order_id) if order_id is not None else None,
        )

    def verify_webhook(self, raw_body: bytes, headers: Any) -> NormalizedEvent:
        signature = headers.get("x-paystack-signature", "") if headers else ""
        expected = (
            hmac.new(self._secret.encode("utf-8"), raw_body, hashlib.sha512).hexdigest()
            if self._secret
            else ""
        )
        if not self._secret or not signature or not hmac.compare_digest(expected, signature):
            raise InvalidSignature("invalid_signature")
        payload = json.loads(raw_body.decode("utf-8"))
        if not isinstance(payload, dict) or not isinstance(payload.get("event"), str):
            raise ProviderError("bad_payload")
        raw_data = payload.get("data")
        data: dict[str, Any] = raw_data if isinstance(raw_data, dict) else {}
        event_id = payload.get("id")
        if event_id is None:
            event_id = hashlib.sha256(raw_body).hexdigest()
        currency = data.get("currency")
        currency = currency.upper() if isinstance(currency, str) and currency else None
        amount_minor: int | None = None
        amount = data.get("amount")
        if currency and isinstance(amount, int) and not isinstance(amount, bool):
            exponent = minor_units(currency)
            if exponent is not None:
                try:
                    amount_minor = from_provider_units(amount, exponent)
                except ProviderError:
                    amount_minor = None
        extras: dict[str, Any] = {}
        if "amount_cents" in data and isinstance(data.get("amount_cents"), int):
            extras["amount_cents"] = data["amount_cents"]
        if "amount_micro_usd" in data and isinstance(data.get("amount_micro_usd"), int):
            extras["amount_micro_usd"] = data["amount_micro_usd"]
        if isinstance(data.get("case_id"), str) and data["case_id"]:
            extras["case_id"] = data["case_id"]
        reference = data.get("reference") if isinstance(data.get("reference"), str) else None
        order_id = data.get("id")
        return NormalizedEvent(
            event_id=str(event_id),
            event_type=str(payload["event"]),
            reference=reference,
            provider_order_id=str(order_id) if order_id is not None else None,
            amount_minor=amount_minor,
            currency=currency,
            data=extras,
        )
