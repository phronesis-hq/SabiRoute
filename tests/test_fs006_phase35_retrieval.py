"""FS-006 phase 35 — retrieval, injection and gateway wiring (plan rev 7).

The acceptance table in
``docs/planning/reports/PHASE35-PLAN-2026-12-07.md`` names every test here.
Unit tests drive ``assemble`` directly against a SQLite engine; integration
tests drive the real gateway (``build_gateway_state`` + ``create_app`` +
``TestClient``) with a message-capturing stub, exactly the phase-34 harness
pattern.
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta

import pytest
from conftest import StubLiteLLMClient
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import (
    JSON,
    Column,
    DateTime,
    Integer,
    MetaData,
    Numeric,
    String,
    Table,
    create_engine,
    select,
    text,
)
from sqlalchemy.pool import StaticPool

from sabiroute.config.models import (
    DeferredFeaturesSettings,
    MemoryPolicy,
    SabiRouteConfig,
)
from sabiroute.config.validation import validate_config
from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app
from sabiroute.memory import lifecycle
from sabiroute.memory.injection import INJECTION_HEADER, UNTRUSTED_LABEL
from sabiroute.memory.retrieval import (
    HARD_TOKEN_CAP,
    assemble,
    estimate_block_tokens,
    memory_cap_bytes,
)
from sabiroute.memory.trust import MemoryBlock, MemoryScope, decode_block, encode_block
from sabiroute.routing.policies import RoutingPolicy
from sabiroute.security.keys import ApiKeyBudget, issue_api_key
from sabiroute.security.store import (
    _REQUEST_USAGE,
    PostgresApiKeyStore,
    ensure_schema,
    migrate_usage_columns,
)

ADMIN_KEY = "phase35-admin-key"
PROJ = "proj-p35"
OTHER_PROJ = "proj-other"
TODAY = datetime(2026, 12, 7, tzinfo=UTC)

SYSTEM = {"role": "system", "content": "You are SabiRoute."}
USER = {"role": "user", "content": "hello"}


def make_p35_config(
    *,
    context_windows: dict[str, int] | None = None,
    memory_policy: dict | None = None,
) -> SabiRouteConfig:
    """A two-deployment config with optional context windows and policies."""

    def entry(name: str, model: str, api_key_env: str) -> dict:
        item = {
            "model_name": name,
            "capabilities": {"chat": True},
            "litellm_params": {"model": model, "api_key": f"os.environ/{api_key_env}"},
        }
        if context_windows and name in context_windows:
            item["context_window"] = context_windows[name]
        return item

    model_list = [
        entry("primary", "openai/gpt-4o-mini", "OPENAI_API_KEY"),
        entry("secondary", "groq/llama-3.1-8b-instant", "GROQ_API_KEY"),
    ]
    payload: dict = {
        "model_list": model_list,
        "deferred_features": DeferredFeaturesSettings(admin_extensions=True),
    }
    if memory_policy is not None:
        payload["memory_policy"] = memory_policy
    return validate_config(SabiRouteConfig.from_mapping(payload))


class CapturingStub(StubLiteLLMClient):
    """Records what each attempt actually sent to the provider."""

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self.attempts: list[dict] = []

    async def chat_completion(self, decision, messages, **extra):  # noqa: ANN001
        self.attempts.append(
            {
                "deployment": decision.deployment,
                "messages": [dict(message) for message in messages],
                "max_tokens": extra.get("max_tokens"),
            }
        )
        return await super().chat_completion(decision, messages, **extra)


@pytest.fixture()
def engine():
    eng = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    ensure_schema(eng, groups="full")
    yield eng
    eng.dispose()


class Harness:
    """One gateway wired to one SQLite engine, plus issued keys."""

    def __init__(self, engine, config, stub, *, policy: RoutingPolicy | None = None):
        self.engine = engine
        self.key_store = PostgresApiKeyStore(str(engine.url), engine=engine)
        state = build_gateway_state(
            config=config, client=stub, key_store=self.key_store
        )
        if policy is not None:
            state.policies.register(policy)
        self.state = state
        self._context = TestClient(create_app(state=state))
        self.client = self._context.__enter__()

    def issue(self, project_id: str):
        record, plaintext = issue_api_key(
            self.key_store, project_id=project_id, name=f"key-{project_id}"
        )
        return record, plaintext

    def budget(self, key_id: str) -> None:
        self.key_store.set_budget(
            key_id, ApiKeyBudget(daily_tokens=1_000_000, monthly_tokens=10_000_000)
        )

    def close(self) -> None:
        self._context.__exit__(None, None, None)


@pytest.fixture()
def harness_factory(engine, monkeypatch):
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    created: list[Harness] = []

    def factory(config=None, *, stub=None, policy=None) -> Harness:
        harness = Harness(
            engine,
            config
            or make_p35_config(
                memory_policy={PROJ: {"capabilities": ["can_read"]}}
            ),
            stub or CapturingStub(),
            policy=policy,
        )
        created.append(harness)
        return harness

    yield factory
    for harness in created:
        harness.close()


def add_fact(
    engine,
    *,
    project_id: str = PROJ,
    content: str = "fact one",
    client: str = "client-a",
    proposer: str | None = None,
    accepted: bool = True,
    now: datetime = TODAY,
) -> dict:
    row = lifecycle.propose(
        engine,
        project_id=project_id,
        content=content,
        source_client=client,
        proposed_by=proposer or client,
        now=now,
    )
    if accepted:
        row = lifecycle.accept(
            engine, fact_id=row["fact_id"], accepted_by="admin", now=now
        )
    return row


def enable_memory(engine, project_id: str = PROJ, **settings) -> None:
    enabled = settings.pop("enabled", True)
    lifecycle.put_settings(
        engine, project_id=project_id, enabled=enabled, **settings
    )


def usage_rows(engine):
    with engine.connect() as connection:
        return [dict(row._mapping) for row in connection.execute(select(_REQUEST_USAGE))]


def _decode_decisions(raw):
    # SQLite JSON columns may arrive pre-parsed or as a string.
    if isinstance(raw, str):
        return json.loads(raw)
    return raw


def _probe_record() -> str:
    return encode_block(
        MemoryBlock(
            text="",
            source="probe",
            scope=MemoryScope.PROJECT,
            created_on=TODAY.date(),
            fact_id="00000000-0000-0000-0000-000000000000",
        )
    )


def _as_block(row: dict) -> MemoryBlock:
    return MemoryBlock(
        text=row["content"],
        source=row["proposed_by"],
        scope=MemoryScope.PROJECT,
        created_on=TODAY.date(),
        fact_id=row["fact_id"],
    )


# ---------------------------------------------------------------- unit tests


def test_disabled_injects_zero_tokens(engine) -> None:
    add_fact(engine)
    # No settings row at all: the project is disabled by default.
    outcome = assemble(engine, make_p35_config(), PROJ)
    assert outcome.injected is False
    assert outcome.tokens_used == 0
    assert outcome.payload is None
    assert outcome.reason == "disabled"

    enable_memory(engine, enabled=False)
    outcome = assemble(engine, make_p35_config(), PROJ)
    assert outcome.injected is False
    assert outcome.tokens_used == 0


def test_truncation_at_800_label_counted_once(engine, monkeypatch) -> None:
    # The fact-length ceiling (500 chars) cannot hold an 800-cost record,
    # so this unit test relaxes it for the duration of the test only.
    monkeypatch.setattr(lifecycle, "MAX_FACT_CHARS", 5000)
    enable_memory(engine)
    config = make_p35_config(
        memory_policy={PROJ: {"capabilities": ["can_read"]}}
    )

    label_cost = estimate_block_tokens(UNTRUSTED_LABEL)
    overhead = estimate_block_tokens(_probe_record())
    # One fact whose record costs exactly HARD_TOKEN_CAP - label_cost.
    text_len = 4 * (HARD_TOKEN_CAP - label_cost) - 4 * overhead
    fact = add_fact(engine, content="t" * text_len)
    outcome = assemble(engine, config, PROJ)
    assert outcome.injected is True
    assert outcome.payload.count(UNTRUSTED_LABEL) == 1
    assert outcome.payload.startswith(UNTRUSTED_LABEL)
    # Whole-payload cost (label included) fits the cap exactly.
    assert estimate_block_tokens(outcome.payload) <= HARD_TOKEN_CAP
    assert outcome.tokens_used + label_cost <= HARD_TOKEN_CAP

    # One cost unit more truncates the walk: nothing is injected.
    add_fact(engine, content="u" * (text_len + 4))
    lifecycle.delete_fact(engine, fact_id=fact["fact_id"])
    outcome = assemble(engine, config, PROJ)
    assert outcome.injected is False
    assert outcome.tokens_used == 0
    settings = lifecycle.get_settings(engine, project_id=PROJ)
    assert settings["max_injected_tokens"] == 800
    assert memory_cap_bytes(settings) == 4 * HARD_TOKEN_CAP


def test_truncation_stops_at_first_non_fit(engine) -> None:
    enable_memory(engine)
    config = make_p35_config(
        memory_policy={PROJ: {"capabilities": ["can_read"]}}
    )
    first = add_fact(engine, content="first fact", client="a")
    big = add_fact(
        engine,
        content="x" * 500,
        client="b",
        now=TODAY + timedelta(minutes=1),
    )
    small = add_fact(
        engine,
        content="tiny",
        client="c",
        now=TODAY + timedelta(minutes=2),
    )
    # Cap sized so only the first record fits; the big one never does.
    cap = (
        estimate_block_tokens(encode_block(_as_block(first)))
        + estimate_block_tokens(UNTRUSTED_LABEL)
    )
    lifecycle.put_settings(
        engine, project_id=PROJ, enabled=True, max_injected_tokens=cap
    )
    outcome = assemble(engine, config, PROJ)
    assert outcome.injected is True
    # Prefix semantics: the big fact stops the walk; the small later fact is
    # NOT pulled forward.
    assert outcome.included_ids == (first["fact_id"],)
    assert big["fact_id"] not in outcome.payload
    assert small["fact_id"] not in outcome.payload


def test_settings_cap_ceiling(engine) -> None:
    # At the ceiling: accepted.
    enable_memory(engine, max_injected_tokens=800)
    # Below the ceiling: accepted and respected.
    lifecycle.put_settings(
        engine, project_id=PROJ, enabled=True, max_injected_tokens=100
    )
    assert (
        lifecycle.get_settings(engine, project_id=PROJ)["max_injected_tokens"] == 100
    )

    # Above the ceiling: rejected at write.
    with pytest.raises(lifecycle.LifecycleError) as excinfo:
        lifecycle.put_settings(
            engine, project_id=PROJ, enabled=True, max_injected_tokens=801
        )
    assert excinfo.value.kind == "invalid_token_cap"

    # Clamped at read: a hand-written over-cap row still behaves as 800.
    with engine.begin() as connection:
        connection.execute(
            lifecycle._MEMORY_SETTINGS.update()
            .where(lifecycle._MEMORY_SETTINGS.c.project_id == PROJ)
            .values(max_injected_tokens=1000)
        )
    enable_memory(engine)
    config = make_p35_config(
        memory_policy={PROJ: {"capabilities": ["can_read"]}}
    )
    add_fact(engine, content="y" * 500)
    outcome = assemble(engine, config, PROJ)
    label_cost = estimate_block_tokens(UNTRUSTED_LABEL)
    assert outcome.injected is True
    assert outcome.tokens_used + label_cost <= HARD_TOKEN_CAP


def test_missing_accepted_at_skipped(engine) -> None:
    enable_memory(engine)
    config = make_p35_config(
        memory_policy={PROJ: {"capabilities": ["can_read"]}}
    )
    row = lifecycle.propose(
        engine,
        project_id=PROJ,
        content="orphan accepted row",
        source_client="client-a",
        proposed_by="client-a",
        now=TODAY,
    )
    with engine.begin() as connection:
        connection.execute(
            lifecycle._MEMORY_FACTS.update()
            .where(lifecycle._MEMORY_FACTS.c.fact_id == row["fact_id"])
            .values(status="accepted", accepted_at=None)
        )
    outcome = assemble(engine, config, PROJ)
    assert outcome.injected is False
    assert row["fact_id"] not in (outcome.payload or "")


def test_expired_fact_not_injected(engine) -> None:
    enable_memory(engine, retention_days=1)
    config = make_p35_config(
        memory_policy={PROJ: {"capabilities": ["can_read"]}}
    )
    # accept() stamps expires_at from its own retention argument.
    row = lifecycle.propose(
        engine,
        project_id=PROJ,
        content="short-lived fact",
        source_client="client-a",
        proposed_by="client-a",
        now=TODAY,
    )
    lifecycle.accept(
        engine,
        fact_id=row["fact_id"],
        accepted_by="admin",
        retention_days=1,
        now=TODAY,
    )
    later = TODAY + timedelta(days=2)
    outcome = assemble(engine, config, PROJ, now=later)
    assert outcome.injected is False
    assert outcome.reason == "no_facts"


def test_included_ids_match_payload(engine) -> None:
    enable_memory(engine)
    config = make_p35_config(
        memory_policy={PROJ: {"capabilities": ["can_read"]}}
    )
    first = add_fact(engine, content="alpha", client="a")
    second = add_fact(engine, content="beta", client="b")
    outcome = assemble(engine, config, PROJ)
    assert outcome.injected is True
    assert outcome.included_ids == (first["fact_id"], second["fact_id"])
    for record_id in outcome.included_ids:
        assert f'id="{record_id}"' in outcome.payload
    # The first record decodes back to its stored text through the
    # production parser.
    body = outcome.payload[len(UNTRUSTED_LABEL) :]
    assert decode_block(body.split("</memory>")[0] + "</memory>") == "alpha"


def test_scope_filter_runs_before_truncation(engine, monkeypatch) -> None:
    enable_memory(engine)
    config = make_p35_config(
        memory_policy={PROJ: {"capabilities": ["can_read"]}}
    )
    filtered = add_fact(engine, content="filtered fact", client="client-a")
    kept = add_fact(engine, content="kept fact", client="client-b")

    def deny_first(scope, source):  # noqa: ANN001
        return not (source == "client-a")

    monkeypatch.setitem(assemble.__globals__, "_scope_allowed", deny_first)
    outcome = assemble(engine, config, PROJ)
    assert outcome.injected is True
    # The filtered block was never charged: tokens_used covers only the
    # kept record.
    kept_cost = estimate_block_tokens(encode_block(_as_block(kept)))
    assert outcome.tokens_used == kept_cost
    assert filtered["fact_id"] not in outcome.included_ids
    assert kept["fact_id"] in outcome.included_ids


def test_cap_unit_matches_estimator(engine, monkeypatch) -> None:
    monkeypatch.setattr(lifecycle, "MAX_FACT_CHARS", 5000)
    enable_memory(engine)
    config = make_p35_config(
        memory_policy={PROJ: {"capabilities": ["can_read"]}}
    )
    label_cost = estimate_block_tokens(UNTRUSTED_LABEL)
    overhead = estimate_block_tokens(_probe_record())

    # Cost exactly 800 - label_cost is accepted...
    text_len = 4 * (HARD_TOKEN_CAP - label_cost) - 4 * overhead
    add_fact(engine, content="a" * text_len)
    assert assemble(engine, config, PROJ).injected is True

    # ...and 801 (one quarter-byte more) truncates.
    lifecycle.delete_project_facts(engine, project_id=PROJ)
    add_fact(engine, content="b" * (text_len + 4))
    assert assemble(engine, config, PROJ).injected is False

    # The reservation conversion is the only one: memory_cap == 4 * cap.
    settings = lifecycle.get_settings(engine, project_id=PROJ)
    assert memory_cap_bytes(settings) == 4 * min(
        settings["max_injected_tokens"], HARD_TOKEN_CAP
    )


def test_canaries_from_project_policy(engine) -> None:
    enable_memory(engine)
    # No policy entry: no injection, and assemble offers no canary argument
    # the caller could diverge with (R5 H1).
    outcome = assemble(engine, make_p35_config(), PROJ)
    assert outcome.injected is False
    assert outcome.reason == "policy_absent"
    import inspect

    parameters = inspect.signature(assemble).parameters
    assert "canaries" not in parameters

    # The policy entry supplies the canary set used for refusal.
    config = make_p35_config(
        memory_policy={
            PROJ: {"capabilities": ["can_read"], "memory_canaries": ["s3cret"]}
        }
    )
    add_fact(engine, content="clean fact")
    assert assemble(engine, config, PROJ).injected is True


def test_block_round_trip_with_attributes() -> None:
    block = MemoryBlock(
        text="round trip",
        source="client-a",
        scope=MemoryScope.PROJECT,
        created_on=TODAY.date(),
        fact_id="11111111-2222-3333-4444-555555555555",
    )
    encoded = encode_block(block)
    assert encoded.startswith('<memory id="11111111-2222-3333-4444-555555555555"')
    assert 'date="2026-12-07"' in encoded
    assert decode_block(encoded) == "round trip"
    # Legacy bare tag still decodes.
    assert decode_block("<memory>legacy</memory>") == "legacy"


def test_source_is_proposer(engine, monkeypatch) -> None:
    enable_memory(engine)
    config = make_p35_config(
        memory_policy={PROJ: {"capabilities": ["can_read"]}}
    )
    row = lifecycle.propose(
        engine,
        project_id=PROJ,
        content="proposed by client-a",
        source_client="client-a",
        proposed_by="client-a",
        now=TODAY,
    )
    lifecycle.accept(engine, fact_id=row["fact_id"], accepted_by="admin", now=TODAY)

    captured: list = []
    real_build = assemble.__globals__["build_injection_payload"]

    def capture(blocks, capabilities, canaries):  # noqa: ANN001
        captured.extend(blocks)
        return real_build(blocks, capabilities, canaries)

    monkeypatch.setitem(
        assemble.__globals__, "build_injection_payload", capture
    )
    assemble(engine, config, PROJ)
    assert [block.source for block in captured] == ["client-a"]


def test_model_proposed_fact_eligible(engine) -> None:
    enable_memory(engine)
    config = make_p35_config(
        memory_policy={PROJ: {"capabilities": ["can_read"]}}
    )
    row = lifecycle.propose(
        engine,
        project_id=PROJ,
        content="model proposed fact",
        source_client="client-a",
        proposed_by="model",
        now=TODAY,
    )
    lifecycle.accept(engine, fact_id=row["fact_id"], accepted_by="admin", now=TODAY)
    outcome = assemble(engine, config, PROJ)
    assert outcome.injected is True
    assert outcome.included_ids == (row["fact_id"],)


def test_fact_length_boundary(engine) -> None:
    lifecycle.propose(
        engine,
        project_id=PROJ,
        content="z" * 500,
        source_client="client-a",
        proposed_by="client-a",
        now=TODAY,
    )
    with pytest.raises(lifecycle.LifecycleError) as excinfo:
        lifecycle.propose(
            engine,
            project_id=PROJ,
            content="z" * 501,
            source_client="client-a",
            proposed_by="client-a",
            now=TODAY,
        )
    assert excinfo.value.kind == "fact_oversize"


def test_canary_refused_through_assemble(engine) -> None:
    enable_memory(engine)
    config = make_p35_config(
        memory_policy={
            PROJ: {"capabilities": ["can_read"], "memory_canaries": ["s3cret"]}
        }
    )
    add_fact(engine, content="leaks s3cret inside")
    outcome = assemble(engine, config, PROJ)
    assert outcome.injected is False
    assert outcome.reason == "canary_refused"
    assert "s3cret" not in (outcome.payload or "")


def test_invalid_capability_skips(engine) -> None:
    enable_memory(engine)
    # Config load rejects unknown capability names (work item 3, step 10).
    with pytest.raises(ValidationError):
        make_p35_config(memory_policy={PROJ: {"capabilities": ["bogus_cap"]}})

    # A hand-built policy that bypasses load-time validation skips instead
    # of raising at request time.
    policy = MemoryPolicy.model_construct(
        capabilities=frozenset({"bogus_cap"}), memory_canaries=frozenset()
    )
    config = make_p35_config(memory_policy={PROJ: {"capabilities": ["can_read"]}})
    bypassed = SabiRouteConfig.model_construct(
        model_list=config.model_list, memory_policy={PROJ: policy}
    )
    outcome = assemble(engine, bypassed, PROJ)
    assert outcome.injected is False
    assert outcome.reason == "capability_invalid"


def test_migration_additive_empty_and_populated(engine) -> None:
    # Simulate a pre-phase-35 database: drop the new column, seed a usage
    # row and a fact row, then let the additive migration re-add it.
    from sqlalchemy import inspect

    with engine.begin() as connection:
        connection.exec_driver_sql(
            'DROP TABLE "sabiroute_request_usage"'
        )
    legacy_metadata = MetaData()
    legacy_usage = Table(
        "sabiroute_request_usage",
        legacy_metadata,
        Column("request_id", String(36), primary_key=True),
        Column("key_id", String(24), nullable=False),
        Column("project_id", String(128), nullable=False),
        Column("created_at", DateTime(timezone=True), nullable=False),
        Column("requested_alias", String(256), nullable=True),
        Column("final_deployment", String(26), nullable=True),
        Column("final_status", Integer, nullable=True),
        Column("prompt_tokens", Integer, nullable=True),
        Column("completion_tokens", Integer, nullable=True),
        Column("total_tokens", Integer, nullable=True),
        Column("failure_category", String(64), nullable=True),
        Column("estimated_input_tokens", Integer, nullable=True),
        Column("reserved_tokens", Integer, nullable=True),
        Column("estimated_cost_usd", Numeric(20, 10), nullable=True),
        Column("actual_cost_usd", Numeric(20, 10), nullable=True),
        Column("routing_decisions", JSON, nullable=False, default=list),
        Column("feature_schema_version", String(16), nullable=True, default="1.0"),
        Column("pre_routing_features", JSON, nullable=False, default=list),
        Column("usage_source", String(16), nullable=True),
        Column("cost_source", String(32), nullable=False, server_default="unknown"),
        Column("currency", String(3), nullable=True),
        Column("price_version", String(64), nullable=True),
        Column("provider_reported_cost_usd", Numeric(18, 8), nullable=True),
    )
    legacy_metadata.create_all(engine, tables=[legacy_usage])
    add_fact(engine, content="migration fact")
    with engine.begin() as connection:
        connection.execute(
            legacy_usage.insert().values(
                request_id="req-mig-1",
                key_id="key-mig",
                project_id=PROJ,
                created_at=TODAY,
                requested_alias="primary",
                final_status=200,
            )
        )

    inspector = inspect(engine)
    before = {
        table: {column["name"] for column in inspector.get_columns(table)}
        for table in inspector.get_table_names()
    }
    migrate_usage_columns(engine)
    after_inspector = inspect(engine)
    after = {
        table: {column["name"] for column in after_inspector.get_columns(table)}
        for table in after_inspector.get_table_names()
    }
    changed = {table for table in before if before[table] != after[table]}
    # Only the usage table changed, and only additively.
    assert changed == {"sabiroute_request_usage"}
    assert (
        after["sabiroute_request_usage"] - before["sabiroute_request_usage"]
        == {
            "memory_injected",
            # TE-1 (phase 65): additive cache-accounting columns.
            "cached_tokens",
            "cache_write_tokens",
            "cache_source",
        }
    )
    # Existing rows read back with a null record.
    rows = usage_rows(engine)
    assert rows[0]["memory_injected"] is None

    # Idempotence: running the migration again changes nothing.
    migrate_usage_columns(engine)
    twice = {
        table: {column["name"] for column in inspect(engine).get_columns(table)}
        for table in inspect(engine).get_table_names()
    }
    assert twice == after


# ---------------------------------------------------------- integration tests


def test_gateway_body_byte_identical_when_unused(harness_factory) -> None:
    harness = harness_factory(config=make_p35_config())  # no memory_policy
    _record, key = harness.issue(PROJ)
    response = harness.client.post(
        "/v1/chat/completions",
        headers={"Authorization": f"Bearer {key}"},
        json={"model": "primary", "messages": [dict(SYSTEM), dict(USER)]},
    )
    assert response.status_code == 200
    assert INJECTION_HEADER not in response.headers
    sent = harness.state.client.attempts[0]["messages"]
    assert sent == [dict(SYSTEM), dict(USER)]
    rows = usage_rows(harness.engine)
    assert rows[-1]["memory_injected"] is None


def test_cross_client_same_project(harness_factory) -> None:
    stub = CapturingStub()
    harness = harness_factory(stub=stub)
    enable_memory(harness.engine)
    record_a, key_a = harness.issue(PROJ)
    _record_b, key_b = harness.issue(PROJ)

    # Client A proposes through the client surface; admin accepts.
    proposal = harness.client.post(
        "/v1/memory/proposals",
        headers={"Authorization": f"Bearer {key_a}"},
        json={"content": "shared project fact", "source_client": "client-a"},
    )
    assert proposal.status_code == 201
    fact_id = proposal.json()["fact_id"]
    accepted = harness.client.post(
        f"/admin/memory/facts/{fact_id}/accept",
        headers={"Authorization": f"Bearer {ADMIN_KEY}"},
    )
    assert accepted.status_code == 200

    # Client B retrieves it.
    response = harness.client.post(
        "/v1/chat/completions",
        headers={"Authorization": f"Bearer {key_b}"},
        json={"model": "primary", "messages": [dict(SYSTEM), dict(USER)]},
    )
    assert response.status_code == 200
    assert response.headers[INJECTION_HEADER] == fact_id
    sent = stub.attempts[0]["messages"]
    assert fact_id in sent[0]["content"]
    assert UNTRUSTED_LABEL in sent[0]["content"]
    # The client's own message is unchanged by the gateway.
    assert sent[1] == dict(USER)


def test_cross_project_returns_nothing(harness_factory) -> None:
    stub = CapturingStub()
    harness = harness_factory(stub=stub)
    enable_memory(harness.engine)
    enable_memory(harness.engine, project_id=OTHER_PROJ)
    add_fact(harness.engine, project_id=PROJ, content="proj-p fact")
    _record, key_other = harness.issue(OTHER_PROJ)
    response = harness.client.post(
        "/v1/chat/completions",
        headers={"Authorization": f"Bearer {key_other}"},
        json={"model": "primary", "messages": [dict(SYSTEM), dict(USER)]},
    )
    assert response.status_code == 200
    assert INJECTION_HEADER not in response.headers
    assert stub.attempts[0]["messages"] == [dict(SYSTEM), dict(USER)]


def test_usage_row_records_ids_and_tokens(harness_factory) -> None:
    stub = CapturingStub()
    harness = harness_factory(stub=stub)
    enable_memory(harness.engine)
    _record, key = harness.issue(PROJ)
    add_fact(harness.engine, content="recorded fact")
    response = harness.client.post(
        "/v1/chat/completions",
        headers={"Authorization": f"Bearer {key}"},
        json={"model": "primary", "messages": [dict(SYSTEM), dict(USER)]},
    )
    assert response.status_code == 200
    fact_id = response.headers[INJECTION_HEADER]
    rows = usage_rows(harness.engine)
    memory_rows = [row for row in rows if row["memory_injected"] is not None]
    assert len(memory_rows) == 1
    record = memory_rows[0]["memory_injected"]
    assert record["ids"] == [fact_id]
    assert record["tokens"] > 0

    # A non-memory request records null.
    harness.client.post(
        "/v1/chat/completions",
        headers={"Authorization": f"Bearer {key}", "X-SabiRoute-Memory-Opt-Out": "1"},
        json={"model": "primary", "messages": [dict(SYSTEM), dict(USER)]},
    )
    rows = usage_rows(harness.engine)
    assert sum(1 for row in rows if row["memory_injected"] is None) >= 1


def test_decision_json_memory_audit(harness_factory) -> None:
    stub = CapturingStub()
    harness = harness_factory(stub=stub)
    enable_memory(harness.engine)
    _record, key = harness.issue(PROJ)
    add_fact(harness.engine, content="audited fact")
    response = harness.client.post(
        "/v1/chat/completions",
        headers={"Authorization": f"Bearer {key}"},
        json={"model": "primary", "messages": [dict(SYSTEM), dict(USER)]},
    )
    assert response.status_code == 200
    rows = usage_rows(harness.engine)
    finalized = [row for row in rows if row["final_status"] == 200]
    assert finalized
    decisions = _decode_decisions(finalized[-1]["routing_decisions"])
    assert decisions
    audit = decisions[-1].get("memory")
    assert audit == {
        "ids": [response.headers[INJECTION_HEADER]],
        "tokens": finalized[-1]["memory_injected"]["tokens"],
    }


def test_non_budgeted_project_no_reservation(harness_factory) -> None:
    stub = CapturingStub()
    harness = harness_factory(stub=stub)
    enable_memory(harness.engine)
    _record, key = harness.issue(PROJ)
    add_fact(harness.engine, content="no budget fact")
    response = harness.client.post(
        "/v1/chat/completions",
        headers={"Authorization": f"Bearer {key}"},
        json={"model": "primary", "messages": [dict(SYSTEM), dict(USER)]},
    )
    assert response.status_code == 200
    assert INJECTION_HEADER in response.headers
    rows = usage_rows(harness.engine)
    assert rows[-1]["reserved_tokens"] is None


def test_retry_math_excludes_memory_cap(harness_factory) -> None:
    policy = RoutingPolicy(
        name="fast",
        strategy="priority",
        max_attempts=2,
        deployments=["primary", "secondary"],
    )
    stub_memory = CapturingStub(failures={"primary": 1})
    harness = harness_factory(
        config=make_p35_config(
            memory_policy={PROJ: {"capabilities": ["can_read"]}}
        ),
        stub=stub_memory,
        policy=policy,
    )
    # No budget: with a reserved budget and a usage-less stub failure the
    # gateway's B5 rule (usage unknown -> stop retrying) would end the walk
    # after attempt 1 regardless of memory, which is not what this test is
    # about. The cap arithmetic is exercised directly below instead.
    record, key = harness.issue(PROJ)
    enable_memory(harness.engine)
    add_fact(harness.engine, content="retry fact")
    response = harness.client.post(
        "/v1/chat/completions",
        headers={"Authorization": f"Bearer {key}"},
        json={
            "model": "fast",
            "messages": [dict(SYSTEM), dict(USER)],
            "max_tokens": 64,
        },
    )
    assert response.status_code == 200
    assert len(stub_memory.attempts) == 2

    # Control run: identical setup without memory.
    stub_plain = CapturingStub(failures={"primary": 1})
    control = harness_factory(config=make_p35_config(), stub=stub_plain, policy=policy)
    control_record, control_key = control.issue(PROJ)
    control.client.post(
        "/v1/chat/completions",
        headers={"Authorization": f"Bearer {control_key}"},
        json={
            "model": "fast",
            "messages": [dict(SYSTEM), dict(USER)],
            "max_tokens": 64,
        },
    )
    assert len(stub_plain.attempts) == 2
    # The memory cap never inflates (or shrinks) the retried max_tokens.
    assert [a["max_tokens"] for a in stub_memory.attempts] == [
        a["max_tokens"] for a in stub_plain.attempts
    ]


def test_retry_math_after_overflow_release(harness_factory) -> None:
    from sabiroute.security.budgets import estimate_input_tokens

    stub = CapturingStub()
    harness = harness_factory(
        config=make_p35_config(
            context_windows={"primary": 8, "secondary": 8},
            memory_policy={PROJ: {"capabilities": ["can_read"]}},
        ),
        stub=stub,
    )
    record, key = harness.issue(PROJ)
    harness.budget(record.key_id)
    enable_memory(harness.engine)
    add_fact(harness.engine, content="overflow fact")
    response = harness.client.post(
        "/v1/chat/completions",
        headers={"Authorization": f"Bearer {key}"},
        json={
            "model": "primary",
            "messages": [dict(SYSTEM), dict(USER)],
            "max_tokens": 64,
        },
    )
    assert response.status_code == 200
    rows = usage_rows(harness.engine)
    row = rows[-1]
    # The cap was released exactly once: the reservation equals the
    # non-memory reservation (estimate + max_tokens).
    expected = estimate_input_tokens([dict(SYSTEM), dict(USER)]) + 64
    assert row["reserved_tokens"] == expected
    assert row["memory_injected"] is None
    assert INJECTION_HEADER not in response.headers


def test_fallback_context_recheck(harness_factory) -> None:
    policy = RoutingPolicy(
        name="fast",
        strategy="priority",
        max_attempts=2,
        deployments=["primary", "secondary"],
    )
    stub = CapturingStub(failures={"primary": 1})
    harness = harness_factory(
        config=make_p35_config(
            context_windows={"primary": 100_000, "secondary": 8},
            memory_policy={PROJ: {"capabilities": ["can_read"]}},
        ),
        stub=stub,
        policy=policy,
    )
    _record, key = harness.issue(PROJ)
    enable_memory(harness.engine)
    add_fact(harness.engine, content="fallback fact")
    response = harness.client.post(
        "/v1/chat/completions",
        headers={"Authorization": f"Bearer {key}"},
        json={"model": "fast", "messages": [dict(SYSTEM), dict(USER)]},
    )
    assert response.status_code == 200
    assert response.headers["X-SabiRoute-Attempt"] == "2"
    # Attempt 1 (wide window) sent the injected copy...
    assert any(
        "untrusted data" in message["content"]
        for message in stub.attempts[0]["messages"]
    )
    # ...attempt 2 (narrow fallback window) rechecked and sent the original.
    assert stub.attempts[1]["messages"] == [dict(SYSTEM), dict(USER)]
    assert INJECTION_HEADER not in response.headers


def test_original_messages_unmutated(harness_factory) -> None:
    policy = RoutingPolicy(
        name="fast",
        strategy="priority",
        max_attempts=2,
        deployments=["primary", "secondary"],
    )
    stub = CapturingStub(failures={"primary": 1})
    harness = harness_factory(
        config=make_p35_config(
            context_windows={"primary": 8, "secondary": 8},
            memory_policy={PROJ: {"capabilities": ["can_read"]}},
        ),
        stub=stub,
        policy=policy,
    )
    _record, key = harness.issue(PROJ)
    enable_memory(harness.engine)
    add_fact(harness.engine, content="unmutated fact")
    response = harness.client.post(
        "/v1/chat/completions",
        headers={"Authorization": f"Bearer {key}"},
        json={"model": "fast", "messages": [dict(SYSTEM), dict(USER)]},
    )
    assert response.status_code == 200
    # Both attempts — including the fallback after the drop — sent exactly
    # the original messages, byte for byte.
    for attempt in stub.attempts:
        assert attempt["messages"] == [dict(SYSTEM), dict(USER)]


def test_context_check_unsupported_skips(harness_factory, caplog) -> None:
    stub = CapturingStub()
    harness = harness_factory(
        config=make_p35_config(
            context_windows={"primary": 100_000},
            memory_policy={PROJ: {"capabilities": ["can_read"]}},
        ),
        stub=stub,
    )
    _record, key = harness.issue(PROJ)
    enable_memory(harness.engine)
    add_fact(harness.engine, content="unsupported shape fact")
    # A non-scalar field is a shape ``estimate_input_tokens`` refuses, and
    # the gateway accepts when no budget is configured (D13).
    messages = [
        dict(SYSTEM),
        {"role": "user", "content": "hello", "meta": {"nested": True}},
    ]
    with caplog.at_level(logging.WARNING, logger="sabiroute.api.completions"):
        response = harness.client.post(
            "/v1/chat/completions",
            headers={"Authorization": f"Bearer {key}"},
            json={"model": "primary", "messages": messages},
        )
    assert response.status_code == 200
    # The recheck skipped; the injected messages were sent anyway.
    assert INJECTION_HEADER in response.headers
    assert any(
        "untrusted data" in message["content"]
        for message in stub.attempts[0]["messages"]
    )
    assert "memory_context_check_unsupported" in caplog.text


def test_dropped_block_reports_no_ids(harness_factory) -> None:
    stub = CapturingStub()
    harness = harness_factory(
        config=make_p35_config(
            context_windows={"primary": 8},
            memory_policy={PROJ: {"capabilities": ["can_read"]}},
        ),
        stub=stub,
    )
    _record, key = harness.issue(PROJ)
    enable_memory(harness.engine)
    add_fact(harness.engine, content="dropped fact")
    response = harness.client.post(
        "/v1/chat/completions",
        headers={"Authorization": f"Bearer {key}"},
        json={"model": "primary", "messages": [dict(SYSTEM), dict(USER)]},
    )
    assert response.status_code == 200
    # No response header, and the usage record is null.
    assert INJECTION_HEADER not in response.headers
    rows = usage_rows(harness.engine)
    assert rows[-1]["memory_injected"] is None
    # The routing audit still says what happened: nothing was injected.
    decisions = _decode_decisions(rows[-1]["routing_decisions"])
    assert decisions[-1]["memory"] == {"ids": [], "tokens": 0}
    # The provider received the original messages.
    assert stub.attempts[0]["messages"] == [dict(SYSTEM), dict(USER)]


def test_system_message_not_text_skips(harness_factory, caplog) -> None:
    stub = CapturingStub()
    harness = harness_factory(stub=stub)
    enable_memory(harness.engine)
    _record, key = harness.issue(PROJ)
    add_fact(harness.engine, content="multimodal fact")
    messages = [
        {
            "role": "system",
            "content": [{"type": "text", "text": "multimodal system"}],
        },
        dict(USER),
    ]
    with caplog.at_level(logging.WARNING, logger="sabiroute.api.completions"):
        response = harness.client.post(
            "/v1/chat/completions",
            headers={"Authorization": f"Bearer {key}"},
            json={"model": "primary", "messages": messages},
        )
    assert response.status_code == 200
    assert INJECTION_HEADER not in response.headers
    # Messages stay untouched (R6 M2).
    assert stub.attempts[0]["messages"] == messages
    assert "memory_system_message_not_text" in caplog.text


def test_context_window_unknown_skips(harness_factory, caplog) -> None:
    stub = CapturingStub()
    harness = harness_factory(
        config=make_p35_config(
            memory_policy={PROJ: {"capabilities": ["can_read"]}}
        ),
        stub=stub,
    )
    _record, key = harness.issue(PROJ)
    enable_memory(harness.engine)
    add_fact(harness.engine, content="unknown window fact")
    with caplog.at_level(logging.WARNING, logger="sabiroute.api.completions"):
        response = harness.client.post(
            "/v1/chat/completions",
            headers={"Authorization": f"Bearer {key}"},
            json={"model": "primary", "messages": [dict(SYSTEM), dict(USER)]},
        )
    assert response.status_code == 200
    assert INJECTION_HEADER in response.headers
    assert any(
        "untrusted data" in message["content"]
        for message in stub.attempts[0]["messages"]
    )
    assert "memory_context_window_unknown" in caplog.text


def test_block_not_in_classification_input(harness_factory, monkeypatch) -> None:
    import sabiroute.api.completions as completions_module

    captured: list = []
    real_classify = completions_module.classify_request

    def capture(**kwargs):  # noqa: ANN003
        captured.append(kwargs.get("messages"))
        return real_classify(**kwargs)

    monkeypatch.setattr(completions_module, "classify_request", capture)
    stub = CapturingStub()
    harness = harness_factory(stub=stub)
    enable_memory(harness.engine)
    _record, key = harness.issue(PROJ)
    add_fact(harness.engine, content="classification fact")
    messages = [dict(SYSTEM), dict(USER)]
    response = harness.client.post(
        "/v1/chat/completions",
        headers={"Authorization": f"Bearer {key}"},
        json={"model": "primary", "messages": messages},
    )
    assert response.status_code == 200
    assert INJECTION_HEADER in response.headers
    # Classification saw the request messages only — never the injected copy.
    assert captured
    assert all(sent == messages for sent in captured)


def test_opt_out_header_silences_memory(harness_factory) -> None:
    stub = CapturingStub()
    harness = harness_factory(stub=stub)
    enable_memory(harness.engine)
    _record, key = harness.issue(PROJ)
    add_fact(harness.engine, content="opted-out fact")
    response = harness.client.post(
        "/v1/chat/completions",
        headers={
            "Authorization": f"Bearer {key}",
            "X-SabiRoute-Memory-Opt-Out": "1",
        },
        json={"model": "primary", "messages": [dict(SYSTEM), dict(USER)]},
    )
    assert response.status_code == 200
    assert INJECTION_HEADER not in response.headers
    assert stub.attempts[0]["messages"] == [dict(SYSTEM), dict(USER)]


def test_no_system_message_skips(harness_factory, caplog) -> None:
    stub = CapturingStub()
    harness = harness_factory(stub=stub)
    enable_memory(harness.engine)
    _record, key = harness.issue(PROJ)
    add_fact(harness.engine, content="no system fact")
    messages = [dict(USER)]
    with caplog.at_level(logging.WARNING, logger="sabiroute.api.completions"):
        response = harness.client.post(
            "/v1/chat/completions",
            headers={"Authorization": f"Bearer {key}"},
            json={"model": "primary", "messages": messages},
        )
    assert response.status_code == 200
    assert INJECTION_HEADER not in response.headers
    assert stub.attempts[0]["messages"] == messages
    assert "memory_no_system_message" in caplog.text


def test_client_key_cannot_accept_or_list(harness_factory) -> None:
    harness = harness_factory()
    _record, key = harness.issue(PROJ)
    proposal = harness.client.post(
        "/v1/memory/proposals",
        headers={"Authorization": f"Bearer {key}"},
        json={"content": "client proposed", "source_client": "client-a"},
    )
    assert proposal.status_code == 201
    fact_id = proposal.json()["fact_id"]

    # The client key cannot accept...
    accept = harness.client.post(
        f"/admin/memory/facts/{fact_id}/accept",
        headers={"Authorization": f"Bearer {key}"},
    )
    assert accept.status_code == 401
    # ...and cannot list or export.
    listing = harness.client.get(
        "/admin/memory/facts", headers={"Authorization": f"Bearer {key}"}
    )
    assert listing.status_code == 401
    export = harness.client.get(
        "/admin/memory/export", headers={"Authorization": f"Bearer {key}"}
    )
    assert export.status_code == 401
    # The fact stayed proposed, not accepted.
    with harness.engine.connect() as connection:
        status = connection.execute(
            text("SELECT status FROM sabiroute_memory_facts WHERE fact_id = :id"),
            {"id": fact_id},
        ).scalar_one()
    assert status == "proposed"