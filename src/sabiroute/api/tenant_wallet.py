"""S4a (WP-05, Phase 84) + G-WP-05B: tenant wallet, checkout and webhook routes.

All routes require ``cloud_account.enabled`` AND ``billing.enabled`` (both
default false). Both webhooks have no session and authenticate by provider
signature only. Bodies are validated in the handlers so every validation
failure uses the S1 envelope ``{"detail":{"error":{"type","message"}}}``.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import os
from typing import Annotated, Any, cast

from fastapi import APIRouter, Body, Depends, Request, Response
from fastapi.responses import JSONResponse

from ..billing.catalogue import BillingCatalogue, LockedQuote
from ..billing.fx import FxService, FxUnavailable, QuoteError
from ..billing.ledger_store import (
    MAX_ADJUSTMENT_MICRO,
    MICRO_PER_CENT,
    WalletError,
    WalletLedgerStore,
)
from ..billing.providers import InvalidSignature, ProviderError
from ..security.tenant_authorize import Capability
from .tenant_admin import (
    REQUEST_ID_HEADER,
    Caller,
    _error,
    _invalid,
    _not_found,
    _now,
    _request_id,
    _require,
    _run,
    _state,
    _tenancy,
    resolve_tenant_caller_read,
    resolve_tenant_caller_write,
)

router = APIRouter(prefix="/admin", tags=["tenant-wallet"])
webhook_router = APIRouter(prefix="/admin/billing", tags=["billing-webhook"])

def _wallet_store(request: Request) -> WalletLedgerStore:
    store = getattr(_state(request), "wallet_store", None)
    if store is None:
        raise _error(503, "wallet_store_unavailable", "Wallet store is unavailable.")
    return cast(WalletLedgerStore, store)


def _flags_enabled(request: Request) -> tuple[bool, bool]:
    state = getattr(request.app.state, "gateway", None)
    config = getattr(state, "config", None) if state is not None else None
    cloud = bool(getattr(getattr(config, "cloud_account", None), "enabled", False))
    billing = bool(getattr(getattr(config, "billing", None), "enabled", False))
    return cloud, billing


def _parse_json(body: Any) -> dict[str, Any]:
    if not isinstance(body, dict):
        raise _invalid("body must be a JSON object.")
    return body


def _parse_limit(request: Request) -> tuple[int, int]:
    raw_limit = request.query_params.get("limit", "50")
    raw_cursor = request.query_params.get("cursor", "0")
    try:
        limit = int(raw_limit)
        offset = int(raw_cursor)
    except ValueError:
        raise _invalid("limit and cursor must be integers.") from None
    if limit < 1 or limit > 200 or offset < 0:
        raise _invalid("limit must be 1..200 and cursor >= 0.")
    return limit, offset


def _billing_settings(request: Request) -> Any:
    state = getattr(request.app.state, "gateway", None)
    config = getattr(state, "config", None) if state is not None else None
    return getattr(config, "billing", None)


def _billing_catalogue(request: Request) -> BillingCatalogue | None:
    """The injected catalogue seam, else one derived from current settings."""
    state = _state(request)
    injected = getattr(state, "billing_catalogue", None)
    if injected is not None:
        return cast(BillingCatalogue, injected)
    settings = _billing_settings(request)
    if settings is None:
        return None
    return BillingCatalogue(settings)


def _fx_service(request: Request) -> FxService | None:
    """Injected FX seam, else one derived from settings (inert until called)."""
    state = _state(request)
    injected = getattr(state, "fx_service", None)
    if injected is not None:
        return cast(FxService, injected)
    settings = _billing_settings(request)
    if settings is None:
        return None
    return FxService.from_settings(settings, clock=lambda: _now(request))


def _provider(request: Request, name: str) -> Any:
    """Injected provider adapter for the stored route; never a fallback rail."""
    state = _state(request)
    providers = getattr(state, "checkout_providers", None) or {}
    adapter = providers.get(name)
    if adapter is not None:
        return adapter
    settings = _billing_settings(request)
    if settings is None:
        return None
    if name == "paystack":
        from ..billing.providers.paystack import PaystackAdapter

        return PaystackAdapter(secret_key=settings.paystack_secret_key)
    if name == "polar":
        from ..billing.providers.polar import PolarAdapter

        return PolarAdapter(
            access_token=settings.polar_access_token,
            webhook_secret=settings.polar_webhook_secret,
            base_url=settings.polar_api_base_url,
        )
    return None


def _intent_out(intent: dict[str, Any]) -> dict[str, Any]:
    expires_at = intent.get("expires_at")
    paid_at = intent.get("paid_at")
    fx_as_of = intent.get("fx_as_of")
    fx_locked_at = intent.get("fx_locked_at")
    return {
        "reference": intent.get("reference"),
        "status": intent["status"],
        "provider": intent.get("provider") or "paystack",
        "pack_id": intent.get("pack_id"),
        "amount_micro_usd": int(intent["amount_micro_usd"]),
        "currency": "USD",
        "presentment_currency": intent.get("presentment_currency"),
        "presentment_minor_units": intent.get("presentment_minor_units"),
        "presentment_amount_minor": intent.get("presentment_amount_minor"),
        "fx_rate": intent.get("fx_rate"),
        "fx_source": intent.get("fx_source"),
        "fx_as_of": fx_as_of.isoformat() if fx_as_of is not None else None,
        "fx_locked_at": fx_locked_at.isoformat() if fx_locked_at is not None else None,
        "provider_checkout_id": intent.get("provider_checkout_id"),
        "checkout_url": intent.get("checkout_url"),
        "expires_at": expires_at.isoformat() if expires_at is not None else None,
        "paid_at": paid_at.isoformat() if paid_at else None,
        "ledger_entry_id": intent.get("ledger_entry_id"),
    }


def _idempotent_replay_matches(existing: dict[str, Any], pack_id: str, currency: str) -> bool:
    """Same Idempotency-Key replays only for the same ``{pack_id, currency}``."""
    stored_pack = existing.get("pack_id")
    if stored_pack is not None:
        return stored_pack == pack_id and existing.get("presentment_currency") == currency
    # Pre-0017 row: no pack was recorded; only a legacy USD intent may replay.
    return currency == "USD"


def _audit(
    request: Request, caller: Caller, action: str, *, target_type: str, target_id: str
) -> Any:
    tenancy = _tenancy(request)
    return _run(
        tenancy.write_audit,
        caller.organisation.id,
        action,
        actor_member_id=caller.member.id,
        workspace_id=None,
        target_type=target_type,
        target_id=target_id,
        request_id=_request_id(request),
        now=_now(request),
    )


@router.get("/org/wallet")
async def get_wallet(
    request: Request,
    response: Response,
    caller: Annotated[Caller, Depends(resolve_tenant_caller_read)],
) -> dict[str, Any]:
    _require(caller, Capability.WALLET_READ)
    store = _wallet_store(request)
    balance = await _run(store.balance, caller.organisation.id)
    response.headers[REQUEST_ID_HEADER] = _request_id(request)
    return {
        "balance_micro_usd": int(balance),
        "currency": "USD",
        "buckets": {"wallet": int(balance)},
    }


@router.get("/org/wallet/ledger")
async def get_wallet_ledger(
    request: Request,
    response: Response,
    caller: Annotated[Caller, Depends(resolve_tenant_caller_read)],
) -> dict[str, Any]:
    _require(caller, Capability.WALLET_READ)
    limit, offset = _parse_limit(request)
    kind = request.query_params.get("kind")
    if kind is not None and kind not in ("grant", "spend", "refund", "adjustment"):
        raise _invalid("invalid kind filter.")
    reference = request.query_params.get("reference")
    store = _wallet_store(request)
    items, next_cursor = await _run(
        store.list_entries,
        caller.organisation.id,
        limit=limit,
        offset=offset,
        kind=kind,
        reference=reference,
    )
    response.headers[REQUEST_ID_HEADER] = _request_id(request)
    return {"items": items, "next_cursor": next_cursor}


@router.get("/org/wallet/invoices")
async def get_wallet_invoices(
    request: Request,
    response: Response,
    caller: Annotated[Caller, Depends(resolve_tenant_caller_read)],
) -> dict[str, Any]:
    _require(caller, Capability.WALLET_READ)
    limit, offset = _parse_limit(request)
    store = _wallet_store(request)
    items, next_cursor = await _run(
        store.list_invoices, caller.organisation.id, limit=limit, offset=offset
    )
    response.headers[REQUEST_ID_HEADER] = _request_id(request)
    return {"items": items, "next_cursor": next_cursor}


@router.get("/org/wallet/billing-options")
async def get_billing_options(
    request: Request,
    response: Response,
    caller: Annotated[Caller, Depends(resolve_tenant_caller_read)],
) -> dict[str, Any]:
    _require(caller, Capability.WALLET_READ)
    catalogue = _billing_catalogue(request)
    if catalogue is None:
        raise _error(503, "billing_unavailable", "Billing catalogue is unavailable.")
    now = _now(request)
    fx = _fx_service(request)
    try:
        options = await _run(catalogue.options, fx=fx, now=now)
    except Exception:
        raise _error(503, "fx_unavailable", "FX rates are unavailable.") from None
    response.headers[REQUEST_ID_HEADER] = _request_id(request)
    return dict(options)


@router.post("/org/wallet/checkout-intents")
async def create_checkout_intent_route(
    request: Request,
    response: Response,
    caller: Annotated[Caller, Depends(resolve_tenant_caller_write)],
    body: Annotated[Any, Body()] = None,
) -> dict[str, Any]:
    _require(caller, Capability.WALLET_MANAGE)
    idem_key = request.headers.get("Idempotency-Key")
    if not idem_key or len(idem_key) > 128:
        raise _invalid("Idempotency-Key header is required (1-128 chars).")
    data = _parse_json(body)
    # G-WP-05B: only the server-owned pack id and an enabled ISO currency are
    # accepted. A client-supplied amount or provider override is rejected.
    if set(data.keys()) != {"pack_id", "currency"}:
        raise _invalid("body must be exactly {'pack_id': str, 'currency': str}.")
    pack_id = data["pack_id"]
    currency = data["currency"]
    if not isinstance(pack_id, str) or not isinstance(currency, str):
        raise _invalid("pack_id and currency must be strings.")
    catalogue = _billing_catalogue(request)
    if catalogue is None:
        raise _error(503, "checkout_unavailable", "Billing catalogue is unavailable.")
    pack = catalogue.pack(pack_id)
    if pack is None:
        raise _invalid("unknown or inactive pack_id.")
    route = catalogue.route_for(currency)
    if route is None:
        raise _invalid("currency is not enabled.")
    if catalogue.price_for(pack, route, currency) is None:
        raise _invalid("pack has no price for this currency.")
    store = _wallet_store(request)
    org_id = caller.organisation.id
    now = _now(request)
    existing = await _run(store.get_intent_by_idempotency, org_id, idem_key)
    if existing is not None:
        if not _idempotent_replay_matches(existing, pack_id, currency):
            raise _error(
                409,
                "checkout_mismatch",
                "Idempotency-Key was used with a different pack or currency.",
            )
        response.status_code = 200
        response.headers[REQUEST_ID_HEADER] = _request_id(request)
        return _intent_out(existing)
    pending = await _run(store.pending_intent, org_id)
    if pending is not None:
        raise _error(409, "checkout_exists", "A pending checkout intent already exists.")
    try:
        quote: LockedQuote = await _run(
            catalogue.lock_quote,
            pack_id=pack_id,
            currency=currency,
            fx=_fx_service(request),
            now=now,
        )
    except FxUnavailable:
        raise _error(503, "fx_unavailable", "No fresh FX quote for this currency.") from None
    except QuoteError:
        raise _error(503, "fx_unavailable", "The quote for this currency is unusable.") from None
    except LookupError:
        raise _invalid("pack or currency is not enabled.") from None
    adapter = _provider(request, quote.provider)
    if adapter is None:
        raise _error(503, "checkout_unavailable", "Checkout provider is unavailable.")
    try:
        intent = await _run(
            store.insert_intent,
            organisation_id=org_id,
            amount_micro_usd=int(quote.pack.credit_micro_usd),
            amount_cents=int(quote.pack.list_price_micro_usd) // MICRO_PER_CENT,
            idempotency_key=idem_key,
            now=now,
            provider=quote.provider,
            pack_id=quote.pack.id,
            presentment_currency=quote.currency,
            presentment_minor_units=quote.minor_units,
            presentment_amount_minor=quote.amount_minor,
            fx_rate=quote.as_fields()["fx_rate"],
            fx_source=quote.fx_source,
            fx_as_of=quote.fx_as_of,
            fx_locked_at=quote.fx_locked_at,
        )
    except Exception:
        raise _error(409, "checkout_exists", "A pending checkout intent already exists.") from None
    provider_intent = dict(intent)
    # Paystack needs the payer email; Polar needs nothing extra (metadata
    # already carries the reference and pack id). The return URL is never
    # proof of payment; it is only a UX redirect hint for Polar.
    provider_intent["customer_email"] = getattr(caller.member, "email", None)
    success_url = getattr(_state(request), "checkout_success_url", None)
    if quote.provider == "polar" and isinstance(success_url, str) and success_url:
        provider_intent["success_url"] = success_url
    try:
        result = await asyncio.to_thread(
            adapter.initiate, provider_intent, quote.pack, quote
        )
    except ProviderError:
        # Provider failure: mark the new intent failed, never leave a pending orphan.
        await _run(store.cancel_intent, intent["reference"], "failed")
        raise _error(503, "checkout_unavailable", "Checkout initiation failed.") from None
    except Exception:
        await _run(store.cancel_intent, intent["reference"], "failed")
        raise _error(503, "checkout_unavailable", "Checkout initiation failed.") from None
    checkout_url = getattr(result, "checkout_url", None)
    provider_checkout_id = getattr(result, "provider_checkout_id", None)
    if not isinstance(checkout_url, str) or not checkout_url:
        await _run(store.cancel_intent, intent["reference"], "failed")
        raise _error(503, "checkout_unavailable", "Checkout initiation failed.")
    await _run(
        store.set_intent_checkout_url,
        intent["reference"],
        checkout_url,
        provider_checkout_id,
    )
    await _audit(
        request,
        caller,
        "wallet.checkout_intent_created",
        target_type="checkout_intent",
        target_id=intent["reference"],
    )
    response.headers[REQUEST_ID_HEADER] = _request_id(request)
    stored = await _run(store.get_intent, org_id, intent["reference"])
    if stored is None:
        stored = dict(intent)
    return _intent_out(stored)


@router.get("/org/wallet/checkout-intents/{reference}")
async def get_checkout_intent_route(
    reference: str,
    request: Request,
    response: Response,
    caller: Annotated[Caller, Depends(resolve_tenant_caller_read)],
) -> dict[str, Any]:
    _require(caller, Capability.WALLET_MANAGE)
    store = _wallet_store(request)
    intent = await _run(store.get_intent, caller.organisation.id, reference)
    if intent is None:
        raise _not_found()
    response.headers[REQUEST_ID_HEADER] = _request_id(request)
    return _intent_out(intent)


def _verify_matches(intent: dict[str, Any], result: Any) -> bool:
    """Exact presentment amount + currency match; legacy rows keep USD cents."""
    locked_currency = intent.get("presentment_currency")
    locked_amount = intent.get("presentment_amount_minor")
    currency = getattr(result, "currency", None)
    if locked_amount is None or locked_currency is None:
        return (
            getattr(result, "amount_cents", None) == int(intent["amount_cents"])
            and currency == "USD"
        )
    amount_minor = getattr(result, "amount_minor", None)
    if amount_minor is None:
        # S4a-era verifiers report cents only: exact for 2-decimal currencies.
        return (
            getattr(result, "amount_cents", None) == int(intent["amount_cents"])
            and currency == locked_currency
        )
    return bool(amount_minor == int(locked_amount) and currency == locked_currency)


@router.post("/org/wallet/checkout-intents/{reference}/verify")
async def verify_checkout_intent_route(
    reference: str,
    request: Request,
    response: Response,
    caller: Annotated[Caller, Depends(resolve_tenant_caller_write)],
) -> dict[str, Any]:
    _require(caller, Capability.WALLET_MANAGE)
    store = _wallet_store(request)
    org_id = caller.organisation.id
    intent = await _run(store.get_intent, org_id, reference)
    if intent is None:
        raise _not_found()
    now = _now(request)
    if intent["status"] in ("paid", "failed", "cancelled"):
        response.headers[REQUEST_ID_HEADER] = _request_id(request)
        return _intent_out(intent)
    provider_name = intent.get("provider") or "paystack"
    adapter = _provider(request, provider_name)
    if adapter is not None:
        # G-WP-05B (§6.3): the verifier is selected from the stored provider
        # and receives the stored intent (reference + provider checkout id).
        verifier_call: Any = adapter.verify
        verifier_arg: Any = intent
    elif provider_name == "paystack" and getattr(
        _state(request), "paystack_verifier", None
    ) is not None:
        # S4a-era injected verifier callable: takes the reference string.
        verifier_call = _state(request).paystack_verifier
        verifier_arg = reference
    else:
        raise _error(503, "checkout_unavailable", "Checkout verification is unavailable.")
    try:
        result = await asyncio.to_thread(verifier_call, verifier_arg)
    except Exception:
        raise _error(503, "checkout_unavailable", "Checkout verification failed.") from None
    await _audit(
        request,
        caller,
        "wallet.verify_attempted",
        target_type="checkout_intent",
        target_id=reference,
    )
    status = getattr(result, "status", "pending")
    if status == "paid":
        if not _verify_matches(intent, result):
            await _run(store.cancel_intent, reference, "failed")
            raise _error(
                409, "checkout_mismatch", "Verified amount does not match the checkout intent."
            )
        await _run(store.credit_intent, org_id, reference, now)
    elif status == "failed":
        await _run(store.cancel_intent, reference, "failed")
    refreshed = await _run(store.get_intent, org_id, reference)
    response.headers[REQUEST_ID_HEADER] = _request_id(request)
    return _intent_out(refreshed if refreshed is not None else intent)


@router.post("/org/wallet/adjustments")
async def create_wallet_adjustment_route(
    request: Request,
    response: Response,
    caller: Annotated[Caller, Depends(resolve_tenant_caller_write)],
    body: Annotated[Any, Body()] = None,
) -> dict[str, Any]:
    _require(caller, Capability.WALLET_MANAGE)
    data = _parse_json(body)
    if set(data.keys()) != {"amount_micro_usd", "reason", "idempotency_key"}:
        raise _invalid("body must be exactly {'amount_micro_usd', 'reason', 'idempotency_key'}.")
    amount = data["amount_micro_usd"]
    reason = data["reason"]
    idem = data["idempotency_key"]
    if isinstance(amount, bool) or not isinstance(amount, int) or amount == 0:
        raise _invalid("amount_micro_usd must be a non-zero signed integer.")
    if abs(amount) > MAX_ADJUSTMENT_MICRO:
        raise _invalid("amount_micro_usd is out of range.")
    if not isinstance(reason, str) or not (1 <= len(reason) <= 500):
        raise _invalid("reason must be a string of 1-500 characters.")
    if not isinstance(idem, str) or not (1 <= len(idem) <= 128):
        raise _invalid("idempotency_key must be a string of 1-128 characters.")
    store = _wallet_store(request)
    now = _now(request)
    entry = await _run(
        store.append_entry,
        caller.organisation.id,
        kind="adjustment",
        amount_micro_usd=amount,
        idempotency_key=f"adj:{idem}",
        note=reason,
        created_by_member_id=caller.member.id,
        now=now,
    )
    tenancy = _tenancy(request)
    await _run(
        tenancy.write_audit,
        caller.organisation.id,
        "wallet.adjustment_recorded",
        actor_member_id=caller.member.id,
        workspace_id=None,
        target_type="ledger_entry",
        target_id=entry["entry_id"],
        request_id=_request_id(request),
        now=now,
    )
    response.headers[REQUEST_ID_HEADER] = _request_id(request)
    return {
        "entry_id": entry["entry_id"],
        "kind": entry["kind"],
        "amount_micro_usd": entry["amount_micro_usd"],
        "signed_amount_micro_usd": entry["signed_amount_micro_usd"],
        "reference": entry["reference"],
    }


def _flag_refusal(request: Request) -> JSONResponse | None:
    cloud, billing = _flags_enabled(request)
    if not cloud:
        return JSONResponse(
            status_code=403,
            content={"detail": {"error": {"type": "cloud_account_disabled", "message": "Cloud accounts are not enabled."}}},  # noqa: E501
        )
    if not billing:
        return JSONResponse(
            status_code=403,
            content={"detail": {"error": {"type": "billing_disabled", "message": "Billing is not enabled."}}},  # noqa: E501
        )
    return None


@webhook_router.post("/paystack/webhook")
async def paystack_webhook(request: Request) -> JSONResponse:
    refused = _flag_refusal(request)
    if refused is not None:
        return refused
    billing = _billing_settings(request)
    secret = getattr(billing, "paystack_secret_key", None) or os.environ.get(
        "SABIROUTE_PAYSTACK_SECRET_KEY", ""
    )
    signature = request.headers.get("x-paystack-signature", "")
    raw = await request.body()
    expected = hmac.new(secret.encode("utf-8"), raw, hashlib.sha512).hexdigest() if secret else ""
    if not secret or not signature or not hmac.compare_digest(expected, signature):
        return JSONResponse(
            status_code=401,
            content={"detail": {"error": {"type": "invalid_signature", "message": "Invalid webhook signature."}}},  # noqa: E501
        )
    payload_hash = hashlib.sha256(raw).hexdigest()
    try:
        payload = json.loads(raw.decode("utf-8"))
        if not isinstance(payload, dict):
            return JSONResponse({"received": True})
    except Exception:
        return JSONResponse({"received": True})
    event_type = payload.get("event")
    raw_data = payload.get("data")
    data: dict[str, Any] = raw_data if isinstance(raw_data, dict) else {}
    if not isinstance(event_type, str):
        return JSONResponse({"received": True})
    reference = data.get("reference") if isinstance(data.get("reference"), str) else None
    event_id = payload.get("id")
    provider_event_id = str(event_id) if event_id is not None else payload_hash
    event_data: dict[str, Any] = {}
    # Paystack amounts are integer subunits for the transaction currency; the
    # store converts with the intent's locked presentment exponent.
    amount = data.get("amount")
    amount_minor: int | None = None
    if isinstance(amount, int) and not isinstance(amount, bool):
        amount_minor = amount
        event_data["amount_cents"] = amount
    micro = data.get("amount_micro_usd")
    if isinstance(micro, int) and not isinstance(micro, bool):
        event_data["amount_micro_usd"] = micro
    case_id = data.get("case_id") or data.get("id")
    if isinstance(case_id, str) and case_id:
        event_data["case_id"] = case_id
    currency = data.get("currency")
    currency = currency.upper() if isinstance(currency, str) and currency else None
    await _apply_verified_event(
        request,
        provider="paystack",
        provider_event_id=provider_event_id,
        event_type=event_type,
        reference=reference,
        payload_hash=payload_hash,
        amount_minor=amount_minor,
        currency=currency,
        provider_order_id=str(event_id) if event_id is not None else None,
        data=event_data,
    )
    return JSONResponse({"received": True})


@webhook_router.post("/polar/webhook")
async def polar_webhook(request: Request) -> JSONResponse:
    refused = _flag_refusal(request)
    if refused is not None:
        return refused
    billing = _billing_settings(request)
    secret = getattr(billing, "polar_webhook_secret", None) or os.environ.get(
        "SABIROUTE_POLAR_WEBHOOK_SECRET", ""
    )
    raw = await request.body()
    if not secret:
        return JSONResponse(
            status_code=401,
            content={"detail": {"error": {"type": "invalid_signature", "message": "Invalid webhook signature."}}},  # noqa: E501
        )
    from ..billing.providers.polar import PolarAdapter

    adapter = PolarAdapter(access_token=None, webhook_secret=secret)
    try:
        event = adapter.verify_webhook(raw, request.headers)
    except InvalidSignature:
        return JSONResponse(
            status_code=401,
            content={"detail": {"error": {"type": "invalid_signature", "message": "Invalid webhook signature."}}},  # noqa: E501
        )
    except Exception:
        return JSONResponse({"received": True})
    payload_hash = hashlib.sha256(raw).hexdigest()
    await _apply_verified_event(
        request,
        provider="polar",
        provider_event_id=event.event_id,
        event_type=event.event_type,
        reference=event.reference,
        payload_hash=payload_hash,
        amount_minor=event.amount_minor,
        currency=event.currency,
        provider_order_id=event.provider_order_id,
        data=dict(event.data or {}),
    )
    return JSONResponse({"received": True})


async def _apply_verified_event(
    request: Request,
    *,
    provider: str,
    provider_event_id: str,
    event_type: str,
    reference: str | None,
    payload_hash: str,
    amount_minor: int | None,
    currency: str | None,
    provider_order_id: str | None,
    data: dict[str, Any],
) -> None:
    """Hand one signature-verified event to the store; duplicates are no-ops."""
    store = getattr(_state(request), "wallet_store", None)
    if store is None:
        return
    try:
        await _run(
            store.apply_payment_event,
            provider_event_id=provider_event_id,
            event_type=event_type,
            reference=reference,
            payload_hash=payload_hash,
            now=_now(request),
            provider=provider,
            amount_minor=amount_minor,
            currency=currency,
            provider_order_id=provider_order_id,
            data=data,
        )
    except WalletError:
        pass
    except Exception:
        pass
