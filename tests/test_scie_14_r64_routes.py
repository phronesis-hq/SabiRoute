"""SCIE-14 (phase 77): per-route R6.4 enablement.

This file pins the work-package acceptance:

1. Disabled policy returns byte-identical messages (the existing R6 unit test
   ``test_b5_disabled_policy_sends_byte_identical_messages`` stays in place; the
   pipeline and the wired call site are re-asserted here).
2. An enabled route compresses and records the delta in SCIE-13.
3. A tool-bearing route is refused with the named reason ``tool_bearing_route``.
4. Preview output equals actual transform output for the same input (property
   test), including through the admin preview endpoint.

No schema change: enablement uses the existing ``optimization.routes``
overrides and ``resolve_optimization_policy``. The global default stays off.
"""

from __future__ import annotations

import itertools
import logging
from dataclasses import replace
from decimal import Decimal
from typing import Any, cast

import pytest
from conftest import InMemoryApiKeyStore, StubLiteLLMClient, make_config
from fastapi.testclient import TestClient
from pydantic import ValidationError
from redis.asyncio import Redis

from sabiroute.api import completions as completions_api
from sabiroute.config.validation import (
    OptimizationPolicy,
    OptimizationSettings,
    resolve_optimization_policy,
)
from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app
from sabiroute.monitoring.savings_ledger import (
    PriceTable,
    aggregate_savings,
    compression_contribution,
)
from sabiroute.request_transform import (
    BypassReason,
    canonical_bytes,
    measure_transform_tokens,
    request_is_tool_bearing,
    run,
    transform_usage_record,
)
from sabiroute.request_transform.preview import preview
from sabiroute.routing.policies import RoutingPolicy
from sabiroute.security.keys import issue_api_key
from sabiroute.security.rate_limit import RedisTokenBucket

LOGGER = logging.getLogger("test.scie_14")
ROUTE = "fast"
ADMIN_KEY = "test-admin-secret-for-scie-14"
ADMIN_HEADERS = {"Authorization": f"Bearer {ADMIN_KEY}"}

# Per-million-token prices (primary expensive, secondary cheap, USD).
PRICES = {
    "primary": {
        "input_per_million": Decimal("10"),
        "output_per_million": Decimal("20"),
        "currency": "USD",
    },
    "secondary": {
        "input_per_million": Decimal("1"),
        "output_per_million": Decimal("2"),
        "currency": "USD",
    },
}
TABLE = PriceTable.from_mapping(PRICES)

# Protected: system + last user. Messages 1-3 are removable under max_ratio 0.4.
COMPRESSIBLE = [
    {"role": "system", "content": "s"},
    {"role": "user", "content": "a" * 400},
    {"role": "user", "content": "b" * 400},
    {"role": "user", "content": "c" * 400},
    {"role": "user", "content": "d" * 400},
]

TOOL_EXCHANGE = [
    {"role": "system", "content": "s"},
    {"role": "user", "content": "q"},
    {
        "role": "assistant",
        "content": "",
        "tool_calls": [
            {
                "id": "c1",
                "type": "function",
                "function": {"name": "lookup", "arguments": "{}"},
            }
        ],
    },
    {"role": "tool", "tool_call_id": "c1", "content": "r"},
    {"role": "user", "content": "a" * 400},
    {"role": "user", "content": "b" * 400},
    {"role": "user", "content": "c" * 400},
]

TOOLS_PARAM = [{"type": "function", "function": {"name": "lookup", "parameters": {}}}]


def _route_enabled_config(max_ratio: float = 0.4) -> dict[str, Any]:
    """Global default off; one route enabled through the existing schema."""
    return {
        "policy": {
            "enabled": False,
            "strategy": "whole_message_removal",
            "max_ratio": 0.5,
        },
        "routes": {ROUTE: {"enabled": True, "max_ratio": max_ratio}},
    }


class _NoopRedis:
    async def eval(self, *args: object) -> list[int]:
        return [1, 0]

    async def aclose(self) -> None:
        return None


class _CapturingClient(StubLiteLLMClient):
    """Records the message list the provider would receive."""

    def __init__(self, failures: dict[str, int] | None = None) -> None:
        super().__init__(failures)
        self.sent: list[Any] = []
        self.sent_bytes: list[bytes] = []

    async def chat_completion(
        self, decision: Any, messages: Any, **extra: Any
    ) -> dict[str, Any]:
        self.sent.append([dict(message) for message in messages])
        self.sent_bytes.append(canonical_bytes(messages))
        return await super().chat_completion(decision, messages, **extra)


def _gateway(
    optimization: dict[str, Any] | None = None,
    *,
    extra_capabilities: frozenset[str] | None = None,
    failures: dict[str, int] | None = None,
) -> tuple[Any, _CapturingClient, InMemoryApiKeyStore, str]:
    store = InMemoryApiKeyStore()
    stub = _CapturingClient(failures)
    config = make_config()
    if extra_capabilities:
        config = config.model_copy(
            update={
                "model_list": [
                    deployment.model_copy(
                        update={
                            "capabilities": {
                                **(deployment.capabilities or {}),
                                **{capability: True for capability in extra_capabilities},
                            }
                        }
                    )
                    for deployment in config.model_list
                ]
            }
        )
    if optimization is not None:
        config = config.model_copy(update={"optimization": optimization})
    state = build_gateway_state(
        config=config,
        client=stub,
        key_store=store,
        rate_limiter=RedisTokenBucket(cast(Redis, _NoopRedis())),
    )
    state.policies.register(
        RoutingPolicy(
            name=ROUTE,
            deployments=["primary", "secondary"],
            strategy="priority",
            max_attempts=2,
        )
    )
    _, secret = issue_api_key(store, project_id="p", name="c")
    return state, stub, store, secret


def _post(
    client: TestClient, secret: str, messages: list[dict[str, Any]], **extra: Any
) -> Any:
    return client.post(
        "/v1/chat/completions",
        json={"model": ROUTE, "messages": messages, **extra},
        headers={"Authorization": f"Bearer {secret}"},
    )


def _transform_entries(event: Any) -> list[dict[str, Any]]:
    return [
        entry["transform"]
        for entry in event.routing_decisions
        if isinstance(entry, dict) and "transform" in entry
    ]


# --- settings: per-route enable path over the existing schema ---------------


def test_per_route_enablement_resolves_without_a_schema_change():
    settings = OptimizationSettings.model_validate(_route_enabled_config())
    # Global default stays off.
    assert settings.policy.enabled is False
    resolved = resolve_optimization_policy(settings, ROUTE)
    assert resolved.enabled is True
    assert resolved.max_ratio == 0.4
    assert resolved.strategy == "whole_message_removal"
    # Any route without an override keeps the global (disabled) policy.
    assert resolve_optimization_policy(settings, "other").enabled is False
    # The existing schema is unchanged: no new override knobs.
    with pytest.raises(ValidationError):
        OptimizationSettings.model_validate(
            {"routes": {ROUTE: {"enabled": True, "ratio": 0.4}}}
        )


# --- acceptance 1: disabled policy => byte-identical messages ---------------


def test_acceptance_1_disabled_policy_is_byte_identical_at_pipeline():
    before = canonical_bytes(COMPRESSIBLE)
    outcome = run(
        messages=COMPRESSIBLE,
        policy=OptimizationPolicy(enabled=False),
        request_id="req-disabled",
        logger=LOGGER,
    )
    assert canonical_bytes(outcome.messages) == before
    assert outcome.bypass.reason is BypassReason.POLICY_DISABLED
    assert transform_usage_record(COMPRESSIBLE, outcome) is None


def test_acceptance_1_disabled_default_sends_identical_bytes(monkeypatch):
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    state, stub, store, secret = _gateway()
    before = canonical_bytes(COMPRESSIBLE)

    with TestClient(create_app(state=state)) as client:
        response = _post(client, secret, COMPRESSIBLE)

    assert response.status_code == 200
    assert stub.sent_bytes == [before]
    event = next(iter(store.usage_events.values()))
    assert _transform_entries(event) == []
    contribution = compression_contribution(event, TABLE)
    assert (contribution.micro, contribution.reason) == (Decimal(0), "no_transform")


# --- acceptance 2: enabled route compresses and records the delta ----------


def test_acceptance_2_enabled_route_compresses_and_records_delta_in_scie_13(
    monkeypatch,
):
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    optimization = _route_enabled_config()
    state, stub, store, secret = _gateway(optimization)
    before = canonical_bytes(COMPRESSIBLE)

    with TestClient(create_app(state=state)) as client:
        response = _post(client, secret, COMPRESSIBLE)

    assert response.status_code == 200
    # Strictly fewer messages; `<=` would pass with the call site unwired.
    assert len(stub.sent[0]) < len(COMPRESSIBLE)
    assert len(stub.sent_bytes[0]) <= len(before)
    assert state.optimization.policy.enabled is False

    # The actual transform output for the same input under the resolved policy.
    policy = resolve_optimization_policy(
        OptimizationSettings.model_validate(optimization), ROUTE
    )
    outcome = run(
        messages=COMPRESSIBLE, policy=policy, request_id="req-cmp", logger=LOGGER
    )
    assert outcome.messages == stub.sent[0]
    measured = measure_transform_tokens(COMPRESSIBLE, outcome)
    assert measured["saved"] is not None and measured["saved"] > 0

    event = next(iter(store.usage_events.values()))
    entries = _transform_entries(event)
    assert len(entries) == 1
    record = entries[0]
    assert record["engine"] == "scie-04"
    assert record["tokens_saved"] == measured["saved"]
    assert record["original_count"] == len(COMPRESSIBLE)
    assert record["effective_count"] == len(stub.sent[0])
    # Scalars only — never message text.
    assert all(
        isinstance(value, (str, int, float, bool, type(None)))
        for value in record.values()
    )

    # SCIE-13 reads the recorded delta and prices it at the served deployment's
    # input rate: primary is $10/M, so micro-USD = tokens_saved * 10.
    contribution = compression_contribution(event, TABLE)
    assert contribution.currency == "USD"
    assert contribution.micro == Decimal(measured["saved"]) * Decimal(10)
    report = aggregate_savings([event], prices=TABLE)
    row = report["keys"][0]
    assert row["key_id"] == event.key_id
    # Compression is priced; routing/cache are unknown on this synthetic event
    # (the alias is not in the test price table, the stub reports no cache
    # tokens) and must not taint the compression bucket.
    assert "compression" not in row["unpriced_requests"]
    expected_usd = (
        Decimal(measured["saved"]) * Decimal(10) / Decimal(1_000_000)
    ).quantize(Decimal("0.000001"))
    assert Decimal(row["compression_savings"]) == expected_usd


# --- acceptance 3: tool-bearing route refused with a named reason ----------


@pytest.mark.parametrize(
    ("messages", "tools"),
    [
        (TOOL_EXCHANGE, None),
        (COMPRESSIBLE, TOOLS_PARAM),
        (
            [
                {"role": "user", "content": "x" * 400},
                {"role": "tool", "tool_call_id": "c1", "content": "y"},
            ],
            None,
        ),
    ],
)
def test_acceptance_3_tool_bearing_request_is_refused_with_named_reason(
    messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None
) -> None:
    assert request_is_tool_bearing(messages, tools) is True
    policy = OptimizationPolicy(
        enabled=True, strategy="whole_message_removal", max_ratio=0.4
    )
    before = canonical_bytes(messages)

    outcome = run(
        messages=messages,
        policy=policy,
        tools=tools,
        request_id="req-tools",
        logger=LOGGER,
    )

    assert canonical_bytes(outcome.messages) == before
    assert outcome.bypass.bypassed is True
    assert outcome.bypass.reason is BypassReason.TOOL_BEARING_ROUTE
    assert outcome.bypass.reason == "tool_bearing_route"
    assert outcome.record is not None
    assert outcome.record.bypass_reason == "tool_bearing_route"
    assert transform_usage_record(messages, outcome) is None


def test_acceptance_3_plain_text_route_is_not_tool_bearing():
    assert request_is_tool_bearing(COMPRESSIBLE, None) is False
    outcome = run(
        messages=COMPRESSIBLE,
        policy=OptimizationPolicy(
            enabled=True, strategy="whole_message_removal", max_ratio=0.4
        ),
        request_id="req-plain",
        logger=LOGGER,
    )
    assert outcome.bypass.reason is BypassReason.NOT_BYPASSED
    assert len(outcome.messages) < len(COMPRESSIBLE)


def test_acceptance_3_enabled_route_refuses_tool_carrying_traffic(monkeypatch):
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    # The tools parameter requires a deployment that declares tool_use; without
    # it routing refuses with 503 before the transform is consulted.
    state, stub, store, secret = _gateway(
        _route_enabled_config(), extra_capabilities=frozenset({"tool_use"})
    )

    with TestClient(create_app(state=state)) as client:
        by_history = _post(client, secret, TOOL_EXCHANGE)
        by_tools = _post(client, secret, COMPRESSIBLE, tools=TOOLS_PARAM)
        preview_response = client.post(
            "/admin/transform/preview",
            headers=ADMIN_HEADERS,
            json={"messages": TOOL_EXCHANGE, "route": ROUTE},
        )

    assert by_history.status_code == 200
    assert by_tools.status_code == 200
    # Both tool-carrying requests reach the provider byte-identical.
    assert stub.sent_bytes == [
        canonical_bytes(TOOL_EXCHANGE),
        canonical_bytes(COMPRESSIBLE),
    ]
    events = list(store.usage_events.values())
    assert len(events) == 2
    for event in events:
        assert _transform_entries(event) == []
        contribution = compression_contribution(event, TABLE)
        assert (contribution.micro, contribution.reason) == (
            Decimal(0),
            "no_transform",
        )

    # The preview reports the same named refusal for the same route and input.
    assert preview_response.status_code == 200
    body = preview_response.json()
    assert body["policy"]["route"] == ROUTE
    assert body["policy"]["enabled"] is True
    assert body["bypassed"] is True
    assert body["bypass_reason"] == "tool_bearing_route"
    assert body["messages_preview"] == TOOL_EXCHANGE


# --- acceptance 4: preview == actual transform output (property test) -------


def _generated_inputs() -> Any:
    """Enumerate inputs across the dimensions that change the outcome."""
    contents = ("short", "x" * 400, "y" * 900)
    for count, tool_scenario, with_breakpoint in itertools.product(
        (0, 1, 2, 3, 5),
        ("none", "history", "tools-param"),
        (False, True),
    ):
        messages: list[dict[str, Any]] = [{"role": "system", "content": "s"}]
        messages.extend(
            {"role": "user", "content": contents[index % len(contents)]}
            for index in range(count)
        )
        if tool_scenario == "history":
            messages.append(
                {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {
                            "id": "c1",
                            "type": "function",
                            "function": {"name": "lookup", "arguments": "{}"},
                        }
                    ],
                }
            )
            messages.append({"role": "tool", "tool_call_id": "c1", "content": "r"})
            messages.append({"role": "user", "content": "final"})
        if len(messages) == 1:
            messages.append({"role": "user", "content": "only"})
        if with_breakpoint:
            target = 1 if len(messages) > 1 else len(messages) - 1
            messages[target]["cache_control"] = {"type": "ephemeral"}
        tools = TOOLS_PARAM if tool_scenario == "tools-param" else None
        yield messages, tools


def test_acceptance_4_preview_equals_actual_transform_output_property():
    policy = OptimizationPolicy(
        enabled=True, strategy="whole_message_removal", max_ratio=0.5
    )
    checked = 0
    changed_cases = 0
    for messages, tools in _generated_inputs():
        expected = run(
            messages=messages,
            policy=policy,
            tools=tools,
            request_id="req-prop",
            logger=LOGGER,
        )
        reported = preview(
            messages, policy=policy, tools=tools, request_id="req-prop"
        )
        checked += 1

        assert reported["messages_preview"] == expected.messages
        assert canonical_bytes(reported["messages_preview"]) == canonical_bytes(
            expected.messages
        )
        assert reported["bypassed"] == expected.bypass.bypassed
        assert reported["bypass_reason"] == expected.bypass.reason
        assert reported["messages"]["before"] == len(messages)
        assert reported["messages"]["after"] == len(expected.messages)
        assert reported["messages"]["dropped"] == len(messages) - len(
            expected.messages
        )
        assert reported["messages"]["changed"] == (expected.messages != messages)

        measured = measure_transform_tokens(messages, expected)
        assert reported["tokens"]["saved"] == measured["saved"]
        record = transform_usage_record(messages, expected)
        if expected.messages != messages:
            changed_cases += 1
            assert record is not None
            assert record["tokens_saved"] == reported["tokens"]["saved"]
            assert len(canonical_bytes(expected.messages)) <= len(
                canonical_bytes(messages)
            )
        else:
            assert record is None
    # All combinations exercised, and the corpus is not trivially "no change".
    assert checked == 5 * 3 * 2
    assert changed_cases > 0


def test_preview_endpoint_matches_gateway_output_for_the_same_route_and_input(
    monkeypatch,
):
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    state, stub, store, secret = _gateway(_route_enabled_config())

    with TestClient(create_app(state=state)) as client:
        response = _post(client, secret, COMPRESSIBLE)
        preview_response = client.post(
            "/admin/transform/preview",
            headers=ADMIN_HEADERS,
            json={"messages": COMPRESSIBLE, "route": ROUTE},
        )
        other_response = client.post(
            "/admin/transform/preview",
            headers=ADMIN_HEADERS,
            json={"messages": COMPRESSIBLE, "route": "other"},
        )
        policy_response = client.get("/admin/transform/policy", headers=ADMIN_HEADERS)

    assert response.status_code == 200
    assert preview_response.status_code == 200
    body = preview_response.json()
    # The preview resolves exactly the policy the request path resolved.
    assert body["policy"] == {
        "route": ROUTE,
        "enabled": True,
        "strategy": "whole_message_removal",
        "version": 1,
        "max_ratio": 0.4,
    }
    assert body["bypassed"] is False
    assert body["messages_preview"] == stub.sent[0]
    assert body["messages"]["changed"] is True
    event = next(iter(store.usage_events.values()))
    record = _transform_entries(event)[0]
    assert body["tokens"]["saved"] == record["tokens_saved"]
    assert body["tokens"]["saved"] > 0

    # A route without an override previews the disabled global policy.
    assert other_response.status_code == 200
    other_body = other_response.json()
    assert other_body["policy"]["route"] == "other"
    assert other_body["policy"]["enabled"] is False
    assert other_body["bypassed"] is True
    assert other_body["bypass_reason"] == "policy_disabled"
    assert other_body["messages_preview"] == COMPRESSIBLE

    # The policy endpoint shows the global default off plus the effective route.
    assert policy_response.status_code == 200
    policy_body = policy_response.json()
    assert policy_body["policy"]["enabled"] is False
    assert policy_body["routes"][ROUTE] == {
        "enabled": True,
        "strategy": None,
        "max_ratio": 0.4,
    }
    assert policy_body["effective"][ROUTE]["enabled"] is True
    assert policy_body["effective"][ROUTE]["max_ratio"] == 0.4
# --- review-r1 finding 1: a fallback never carries another route's transform ---


def _second_attempt_reports_route(state: Any, route_name: str) -> None:
    """Make every attempt after the first report ``route_name`` as its route.

    The production router runs every attempt under the request's routing policy
    (``choose_deployment(candidates, policy_name=policy.name, ...)`` with the
    candidate list resolved once for it), so a reachable fallback stays on the
    same route. This wrapper exercises the attempt loop's per-attempt guard for
    the case the review asked about: a fallback landing on another route.
    """
    original = state.router.choose_deployment
    calls = {"count": 0}

    def choose_deployment(candidates: Any, **kwargs: Any) -> Any:
        decision = original(candidates, **kwargs)
        calls["count"] += 1
        if calls["count"] == 1:
            return decision
        return replace(
            decision,
            reason=f"policy:{route_name}",
            metadata={**decision.metadata, "policy": route_name},
        )

    state.router.choose_deployment = choose_deployment


def test_finding_1_fallback_on_the_enabled_route_reuses_one_transform(monkeypatch):
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    state, stub, store, secret = _gateway(
        _route_enabled_config(), failures={"primary": 1}
    )
    calls: list[Any] = []
    real_run = completions_api.run_transform

    def counting_run(**kwargs: Any) -> Any:
        calls.append(kwargs["policy"])
        return real_run(**kwargs)

    monkeypatch.setattr(completions_api, "run_transform", counting_run)
    settings = OptimizationSettings.model_validate(_route_enabled_config())
    expected = run(
        messages=COMPRESSIBLE,
        policy=resolve_optimization_policy(settings, ROUTE),
        request_id="req-expected",
        logger=LOGGER,
    )
    assert len(expected.messages) < len(COMPRESSIBLE)

    with TestClient(create_app(state=state)) as client:
        response = _post(client, secret, COMPRESSIBLE)

    assert response.status_code == 200
    assert stub.calls == ["primary", "secondary"]
    # The transform was computed once for the route, not once per attempt.
    assert len(calls) == 1
    # Both attempts received the same effective request, byte for byte.
    assert stub.sent_bytes == [
        canonical_bytes(expected.messages),
        canonical_bytes(expected.messages),
    ]
    event = next(iter(store.usage_events.values()))
    assert len(_transform_entries(event)) == 1


def test_finding_1_enabled_route_to_disabled_fallback_is_byte_identical(monkeypatch):
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    # ROUTE ("fast") is enabled; "cheap" is not listed in routes, so it keeps
    # the global (disabled) policy.
    optimization = _route_enabled_config()
    settings = OptimizationSettings.model_validate(optimization)
    assert resolve_optimization_policy(settings, "cheap").enabled is False
    enabled = run(
        messages=COMPRESSIBLE,
        policy=resolve_optimization_policy(settings, ROUTE),
        request_id="req-a",
        logger=LOGGER,
    )
    assert canonical_bytes(enabled.messages) != canonical_bytes(COMPRESSIBLE)

    state, stub, store, secret = _gateway(optimization, failures={"primary": 1})
    _second_attempt_reports_route(state, "cheap")

    with TestClient(create_app(state=state)) as client:
        response = _post(client, secret, COMPRESSIBLE)

    assert response.status_code == 200
    assert stub.calls == ["primary", "secondary"]
    # Attempt 1 ran on the enabled route and got that route's transform.
    assert stub.sent_bytes[0] == canonical_bytes(enabled.messages)
    # Attempt 2 ran on the disabled route: it receives the original messages
    # byte for byte, never the enabled route's compressed output.
    assert stub.sent_bytes[1] == canonical_bytes(COMPRESSIBLE)
    # The serving route was not compressed, so nothing is recorded or claimed.
    event = next(iter(store.usage_events.values()))
    assert _transform_entries(event) == []
    contribution = compression_contribution(event, TABLE)
    assert (contribution.micro, contribution.reason) == (Decimal(0), "no_transform")


def test_finding_1_fallback_to_another_enabled_route_uses_its_own_policy(monkeypatch):
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    optimization = _route_enabled_config(max_ratio=0.4)
    # Enabled at a different ratio: that policy keeps one message more than
    # the first route's, so the two routes send different effective requests.
    optimization["routes"]["cheap"] = {"enabled": True, "max_ratio": 0.55}
    settings = OptimizationSettings.model_validate(optimization)
    route_a = run(
        messages=COMPRESSIBLE,
        policy=resolve_optimization_policy(settings, ROUTE),
        request_id="req-a",
        logger=LOGGER,
    )
    route_b = run(
        messages=COMPRESSIBLE,
        policy=resolve_optimization_policy(settings, "cheap"),
        request_id="req-b",
        logger=LOGGER,
    )
    assert route_a.messages != route_b.messages

    state, stub, store, secret = _gateway(optimization, failures={"primary": 1})
    _second_attempt_reports_route(state, "cheap")

    with TestClient(create_app(state=state)) as client:
        response = _post(client, secret, COMPRESSIBLE)

    assert response.status_code == 200
    assert stub.calls == ["primary", "secondary"]
    assert stub.sent_bytes[0] == canonical_bytes(route_a.messages)
    # The fallback attempt receives the output of the policy of the route it
    # ran under, not the first route's compressed output.
    assert stub.sent_bytes[1] == canonical_bytes(route_b.messages)
    assert stub.sent_bytes[1] != canonical_bytes(route_a.messages)
    # The recorded delta is the fallback route's own measurement.
    event = next(iter(store.usage_events.values()))
    entries = _transform_entries(event)
    assert len(entries) == 1
    assert entries[0]["tokens_saved"] == measure_transform_tokens(
        COMPRESSIBLE, route_b
    )["saved"]
    assert entries[0]["effective_count"] == len(route_b.messages)
    assert entries[0]["effective_count"] != len(route_a.messages)


# --- review-r1 finding 2: falsy-but-present tool metadata is refused ----------

FALSY_TOOL_CASES = [
    ("tools-empty-list", {"tools": []}, None),
    ("tools-empty-dict", {"tools": {}}, None),
    ("tools-empty-string", {"tools": ""}, None),
    ("tool-calls-empty", {}, {"role": "assistant", "content": "x", "tool_calls": []}),
    (
        "function-call-empty",
        {},
        {"role": "assistant", "content": "x", "function_call": {}},
    ),
    ("tool-call-id-empty", {}, {"role": "user", "content": "x", "tool_call_id": ""}),
]


def _with_message(
    base: list[dict[str, Any]], extra: dict[str, Any] | None
) -> list[dict[str, Any]]:
    return list(base) + ([extra] if extra is not None else [])


@pytest.mark.parametrize(("case", "extra", "message"), FALSY_TOOL_CASES)
def test_finding_2_falsy_tool_metadata_is_tool_bearing_and_untouched(
    case: str, extra: dict[str, Any], message: dict[str, Any] | None
) -> None:
    messages = _with_message(COMPRESSIBLE, message)
    tools = extra.get("tools")
    assert request_is_tool_bearing(messages, tools) is True, case
    before = canonical_bytes(messages)
    outcome = run(
        messages=messages,
        policy=OptimizationPolicy(
            enabled=True, strategy="whole_message_removal", max_ratio=0.4
        ),
        tools=tools,
        request_id=f"req-{case}",
        logger=LOGGER,
    )
    assert canonical_bytes(outcome.messages) == before, case
    assert outcome.bypass.bypassed is True
    assert outcome.bypass.reason is BypassReason.TOOL_BEARING_ROUTE
    assert outcome.record is not None
    assert outcome.record.bypass_reason == "tool_bearing_route"
    assert transform_usage_record(messages, outcome) is None


@pytest.mark.parametrize(("case", "extra", "message"), FALSY_TOOL_CASES)
def test_finding_2_falsy_tool_metadata_refused_end_to_end(
    monkeypatch, case: str, extra: dict[str, Any], message: dict[str, Any] | None
) -> None:
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    messages = _with_message(COMPRESSIBLE, message)
    before = canonical_bytes(messages)
    state, stub, store, secret = _gateway(
        _route_enabled_config(), extra_capabilities=frozenset({"tool_use"})
    )

    with TestClient(create_app(state=state)) as client:
        response = _post(client, secret, messages, **extra)
        preview_response = client.post(
            "/admin/transform/preview",
            headers=ADMIN_HEADERS,
            json={"messages": messages, "route": ROUTE, **extra},
        )

    assert response.status_code == 200, case
    # Enabled route, tool-bearing by presence: the provider gets the input
    # byte for byte.
    assert stub.sent_bytes == [before], case
    event = next(iter(store.usage_events.values()))
    assert _transform_entries(event) == []
    contribution = compression_contribution(event, TABLE)
    assert (contribution.micro, contribution.reason) == (Decimal(0), "no_transform")

    assert preview_response.status_code == 200, case
    body = preview_response.json()
    assert body["policy"]["enabled"] is True
    assert body["bypassed"] is True, case
    assert body["bypass_reason"] == "tool_bearing_route", case
    assert body["messages_preview"] == messages
