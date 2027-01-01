"""PL12-T5: gateway Idempotency-Key dedupe.

Duplicate (tenant, key) with the same payload replays the stored
response with exactly one provider execution; the same key with a
different payload conflicts (409). Headerless requests never touch the
store. Failures release the claim so a retry can execute.
"""

from __future__ import annotations

from conftest import StubLiteLLMClient
from test_completions import MESSAGES, make_client

IDEM_HEADERS = {"Idempotency-Key": "order-123"}


def test_blind_index_key_requires_canonical_exact_length():
    from sabiroute.idempotency import (
        BlindIndexKeyError,
        blind_index,
        parse_blind_index_key,
    )

    key = bytes(range(32))
    parsed_hex = parse_blind_index_key("hex:" + key.hex())
    parsed_b64 = parse_blind_index_key(
        "base64:" + __import__("base64").b64encode(key).decode("ascii")
    )
    assert parsed_hex == key
    assert parsed_b64 == key
    assert blind_index(key, "order-123") == blind_index(key, "order-123")
    assert blind_index(key, "order-123") != blind_index(key, "order-124")
    try:
        parse_blind_index_key("hex:1234")
    except BlindIndexKeyError:
        pass
    else:
        raise AssertionError("incorrect-length blind index key was accepted")


def _plain(client):
    # make_client already sets Authorization on the TestClient.
    return client


def _post(client, headers=IDEM_HEADERS, messages=None):
    return client.post(
        "/v1/chat/completions",
        json={"model": "fast", "messages": messages or MESSAGES},
        headers=headers,
    )


def test_duplicate_key_replays_with_single_provider_execution():
    stub = StubLiteLLMClient()
    client, _state = make_client(stub)

    first = _post(client)
    second = _post(client)

    assert first.status_code == 200
    assert second.status_code == 200
    assert second.headers.get("X-SabiRoute-Idempotency") == "replayed"
    assert stub.calls == ["primary"]  # exactly one provider execution
    assert second.json()["choices"][0]["message"]["content"] == (
        first.json()["choices"][0]["message"]["content"]
    )


def test_same_key_different_payload_conflicts_409():
    stub = StubLiteLLMClient()
    client, _state = make_client(stub)

    first = _post(client)
    assert first.status_code == 200
    conflict = _post(client, messages=[{"role": "user", "content": "different"}])

    assert conflict.status_code == 409
    assert conflict.json()["error"]["type"] == "idempotency_key_conflict"
    assert stub.calls == ["primary"]  # conflict never executes


def test_headerless_requests_never_dedupe():
    stub = StubLiteLLMClient()
    client, _state = make_client(stub)

    assert _post(client, headers=None).status_code == 200
    assert _post(client, headers=None).status_code == 200
    assert stub.calls == ["primary", "primary"]


def test_different_keys_execute_separately():
    stub = StubLiteLLMClient()
    client, _state = make_client(stub)

    assert _post(client).status_code == 200
    other = _post(client, headers={"Idempotency-Key": "order-999"})
    assert other.status_code == 200
    assert other.headers.get("X-SabiRoute-Idempotency") is None
    assert stub.calls == ["primary", "primary"]


def test_failed_execution_releases_claim_for_retry():
    stub = StubLiteLLMClient(failures={"primary": 99, "secondary": 99})
    client, state = make_client(stub)

    failed = _post(client)
    assert failed.status_code >= 500
    assert len(state.idempotency) == 0  # claim released, key reusable

    stub.failures_remaining = {}
    retry = _post(client)
    assert retry.status_code == 200
    assert len(state.idempotency) == 1  # now stored complete


def test_expired_key_executes_again():
    stub = StubLiteLLMClient()
    client, state = make_client(stub)
    state.idempotency.ttl_seconds = -1.0  # everything already expired

    assert _post(client).status_code == 200
    second = _post(client)
    assert second.status_code == 200
    assert second.headers.get("X-SabiRoute-Idempotency") is None
    assert stub.calls == ["primary", "primary"]


def test_empty_key_is_treated_as_no_key():
    stub = StubLiteLLMClient()
    client, _state = make_client(stub)

    headers = {"Idempotency-Key": ""}
    assert _post(client, headers=headers).status_code == 200
    assert _post(client, headers=headers).status_code == 200
    assert stub.calls == ["primary", "primary"]
