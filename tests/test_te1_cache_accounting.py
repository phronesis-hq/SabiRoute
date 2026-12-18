"""TE-1 (phase 65): cache-hit accounting.

Proof obligations from the queue brief:

1. migration is additive and existing rows read back unchanged;
2. a provider that reports nothing records NULL + ``cache_source="none"``;
3. a stream that ends without usage records NULL;
4. the block is off by default;
5. cached vs uncached input is exposed by the usage views.

NULL means unknown everywhere — never zero.
"""

from __future__ import annotations

from datetime import UTC, datetime

from conftest import (
    InMemoryApiKeyStore,
    StubLiteLLMClient,
    make_config,
    provision_test_key,
)
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from sabiroute.config.models import CacheAccountingSettings, SabiRouteConfig
from sabiroute.freepool.eligibility import FreePoolPolicy
from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app
from sabiroute.monitoring.usage_series import aggregate_daily_usage
from sabiroute.security.keys import RequestUsageEvent
from sabiroute.security.store import _REQUEST_USAGE, PostgresApiKeyStore

_LEGACY_USAGE_DDL = """
CREATE TABLE sabiroute_request_usage (
    request_id VARCHAR(36) NOT NULL PRIMARY KEY,
    key_id VARCHAR(36) NOT NULL,
    project_id VARCHAR(64) NOT NULL,
    created_at DATETIME NOT NULL,
    requested_alias VARCHAR(128),
    final_deployment VARCHAR(128),
    final_status INTEGER,
    failure_category VARCHAR(64),
    routing_decisions JSON,
    attempts INTEGER,
    provider_cost_usd NUMERIC(20, 10),
    estimated_cost_usd NUMERIC(20, 10),
    actual_cost_usd NUMERIC(20, 10),
    cost_source VARCHAR(32),
    currency CHAR(3),
    price_version VARCHAR(64),
    provider_reported_cost_usd NUMERIC(20, 10),
    prompt_tokens INTEGER,
    completion_tokens INTEGER,
    total_tokens INTEGER,
    usage_source VARCHAR(32),
    feature_schema_version VARCHAR(16),
    pre_routing_features JSON,
    memory_injected JSON
)
"""


def _event(**overrides: object) -> RequestUsageEvent:
    defaults: dict[str, object] = {
        "request_id": "11111111-1111-4111-8111-111111111111",
        "key_id": "key1",
        "project_id": "proj",
        "created_at": datetime(2026, 12, 18, tzinfo=UTC),
        "requested_alias": "primary",
        "final_deployment": "primary",
        "final_status": 200,
        "usage_source": "provider",
        "prompt_tokens": 100,
        "completion_tokens": 20,
        "total_tokens": 120,
    }
    defaults.update(overrides)
    return RequestUsageEvent(**defaults)  # type: ignore[arg-type]


def test_table_has_additive_nullable_cache_columns():
    columns = {column.name: column for column in _REQUEST_USAGE.columns}
    for name in ("cached_tokens", "cache_write_tokens", "cache_source"):
        assert name in columns
        assert columns[name].nullable is True


def test_cache_accounting_is_off_by_default():
    config = SabiRouteConfig.from_mapping({})
    assert config.telemetry.cache_accounting.enabled is False
    assert config.telemetry.cache_accounting.sources == ["anthropic", "openai", "google"]


def test_legacy_rows_read_back_unchanged_with_null_cache(tmp_path):
    # Proof obligation 1: additive migration, existing rows untouched.
    database_url = f"sqlite:///{tmp_path / 'te1.sqlite'}"
    engine = create_engine(database_url)
    with engine.begin() as connection:
        connection.execute(text(_LEGACY_USAGE_DDL))
        connection.execute(
            text(
                "INSERT INTO sabiroute_request_usage "
                "(request_id, key_id, project_id, created_at, requested_alias, "
                "final_status, routing_decisions, feature_schema_version, "
                "pre_routing_features) VALUES "
                "('33333333-3333-4333-8333-333333333333', 'legacykey00000000000001', "
                "'legacy-project', '2026-01-02 03:04:05.000000', 'primary', "
                "200, '[]', '1.0', '[]')"
            )
        )
    engine.dispose()

    store = PostgresApiKeyStore(database_url)
    try:
        events, total = store.list_usage_events("legacykey00000000000001", limit=10, offset=0)
        assert total == 1
        assert events[0].cached_tokens is None
        assert events[0].cache_write_tokens is None
        assert events[0].cache_source is None  # unknown, never backfilled
    finally:
        store.close()


def test_round_trip_preserves_cache_fields():
    store = InMemoryApiKeyStore()
    event = _event(cached_tokens=40, cache_write_tokens=10, cache_source="anthropic")
    store.create_usage_event(event)
    stored = store.usage_events[event.request_id]
    assert stored.cached_tokens == 40
    assert stored.cache_write_tokens == 10
    assert stored.cache_source == "anthropic"


def _make_state(client: object, config: SabiRouteConfig):
    return build_gateway_state(
        config=config,
        client=client,  # type: ignore[arg-type]
        key_store=InMemoryApiKeyStore(),
        free_pool=FreePoolPolicy(),
    )


def _enabled_config() -> SabiRouteConfig:
    config = make_config()
    return config.model_copy(
        update={
            "telemetry": config.telemetry.model_copy(
                update={"cache_accounting": CacheAccountingSettings(enabled=True)}
            )
        }
    )


def test_non_stream_records_provider_cache_fields(monkeypatch):
    # Proof obligation 2 (enabled path): provider-reported fields are stored.
    class CachedClient(StubLiteLLMClient):
        async def chat_completion(self, decision: object, messages: object, **extra: object):
            result = await super().chat_completion(decision, messages, **extra)  # type: ignore[arg-type]
            result["usage"]["prompt_tokens_details"] = {"cached_tokens": 60}
            return result

    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", "te1-admin-key-distinct-value")
    state = _make_state(CachedClient(), _enabled_config())
    key = provision_test_key(state)
    with TestClient(create_app(state=state)) as client:
        response = client.post(
            "/v1/chat/completions",
            headers={"Authorization": f"Bearer {key}"},
            json={
                "model": "primary",
                "messages": [{"role": "user", "content": "cache me"}],
            },
        )
    assert response.status_code == 200, response.text
    stored = next(iter(state.key_store.usage_events.values()))  # type: ignore[attr-defined]
    assert stored.cached_tokens == 60
    assert stored.cache_source == "openai"
    assert stored.cache_write_tokens is None  # openai reports no write count


def test_provider_reporting_nothing_records_none_source(monkeypatch):
    # Proof obligation 2: usage without cache fields ⇒ NULL counts + "none".
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", "te1-admin-key-distinct-value")
    state = _make_state(StubLiteLLMClient(), _enabled_config())
    key = provision_test_key(state)
    with TestClient(create_app(state=state)) as client:
        response = client.post(
            "/v1/chat/completions",
            headers={"Authorization": f"Bearer {key}"},
            json={
                "model": "primary",
                "messages": [{"role": "user", "content": "no cache here"}],
            },
        )
    assert response.status_code == 200, response.text
    stored = next(iter(state.key_store.usage_events.values()))  # type: ignore[attr-defined]
    assert stored.cached_tokens is None
    assert stored.cache_write_tokens is None
    assert stored.cache_source == "none"


def test_block_off_leaves_cache_fields_null(monkeypatch):
    # Proof obligation 4: absent block = off = nothing recorded.
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", "te1-admin-key-distinct-value")
    state = _make_state(StubLiteLLMClient(), make_config())
    key = provision_test_key(state)
    with TestClient(create_app(state=state)) as client:
        response = client.post(
            "/v1/chat/completions",
            headers={"Authorization": f"Bearer {key}"},
            json={
                "model": "primary",
                "messages": [{"role": "user", "content": "plain"}],
            },
        )
    assert response.status_code == 200, response.text
    stored = next(iter(state.key_store.usage_events.values()))  # type: ignore[attr-defined]
    assert stored.cached_tokens is None
    assert stored.cache_write_tokens is None
    assert stored.cache_source is None


def test_stream_ending_without_usage_records_null(monkeypatch):
    # Proof obligation 3: a stream that ends without usage records NULL.
    class NoUsageStreamClient(StubLiteLLMClient):
        async def start_chat_completion_stream(self, decision, messages, **extra):
            await super().start_chat_completion_stream(decision, messages, **extra)

            class Stream:
                async def events(self):
                    yield b'data: {"choices":[{"delta":{"content":"hi"}}]}\n\n'
                    yield b"data: [DONE]\n\n"  # ends without any usage frame

                async def aclose(self):
                    return None

            return Stream()

    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", "te1-admin-key-distinct-value")
    state = _make_state(NoUsageStreamClient(), _enabled_config())
    key = provision_test_key(state)
    with TestClient(create_app(state=state)) as client:
        response = client.post(
            "/v1/chat/completions",
            headers={"Authorization": f"Bearer {key}"},
            json={
                "model": "primary",
                "messages": [{"role": "user", "content": "stream me"}],
                "stream": True,
            },
        )
    assert response.status_code == 200, response.text
    stored = next(iter(state.key_store.usage_events.values()))  # type: ignore[attr-defined]
    assert stored.cached_tokens is None
    assert stored.cache_write_tokens is None
    assert stored.cache_source is None  # no usage at all ⇒ unknown, not "none"


def test_aggregate_daily_exposes_cached_and_uncached():
    # Proof obligation 5, daily view: unknown stays None; never negative.
    known = _event(cached_tokens=40)
    unknown = _event(
        request_id="44444444-4444-4444-8444-444444444444", cached_tokens=None
    )
    buckets = aggregate_daily_usage(
        [known, unknown],
        start=datetime(2026, 12, 18, tzinfo=UTC),
        end=datetime(2026, 12, 19, tzinfo=UTC),
        timezone_name="UTC",
    )
    assert len(buckets) == 1
    bucket = buckets[0]
    assert bucket.cached_tokens == 40
    assert bucket.uncached_input_tokens == 60  # 100 - 40, the known row only
    assert bucket.as_dict()["uncached_input_tokens"] == 60


def test_aggregate_daily_without_reporting_stays_null():
    legacy = _event(cached_tokens=None)
    buckets = aggregate_daily_usage(
        [legacy],
        start=datetime(2026, 12, 18, tzinfo=UTC),
        end=datetime(2026, 12, 19, tzinfo=UTC),
        timezone_name="UTC",
    )
    assert buckets[0].cached_tokens is None
    assert buckets[0].uncached_input_tokens is None


def test_per_key_usage_view_exposes_cache_columns(monkeypatch):
    # Proof obligation 5, per-key view.
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", "te1-admin-key-distinct-value")
    state = _make_state(StubLiteLLMClient(), make_config())
    provision_test_key(state)
    key_id = next(iter(state.key_store.records))  # type: ignore[attr-defined]
    state.key_store.create_usage_event(_event(key_id=key_id, cached_tokens=25))
    with TestClient(create_app(state=state)) as client:
        body = client.get(
            f"/admin/api-keys/{key_id}/usage",
            headers={"Authorization": "Bearer te1-admin-key-distinct-value"},
        )
    assert body.status_code == 200, body.text
    item = body.json()["items"][0]
    assert item["cached_tokens"] == 25
    # Default is "unknown" (review-r1 LOW on PR #285, plan wording).
    assert item["cache_source"] == "unknown"
    assert item["uncached_input_tokens"] == 75


def _ensure_usage_table(engine) -> None:
    """Create the usage table with the current (migrated) columns.

    SQLite lacks Postgres's ``timezone(named, ts)``; register an identity
    shim so the production SQL executes verbatim against SQLite.
    """
    from sqlalchemy import event

    @event.listens_for(engine, "connect")
    def _register_timezone(dbapi_connection, _record):  # pragma: no cover
        dbapi_connection.create_function("timezone", 2, lambda _tz, ts: ts)

    _REQUEST_USAGE.create(engine, checkfirst=True)
    from sabiroute.security.store import _migrate_usage_columns

    with engine.begin() as connection:
        _migrate_usage_columns(connection, engine)


def test_stream_with_provider_cache_usage_is_recorded(monkeypatch):
    # review-r1 LOW on PR #285: a positive streaming cache test.
    class CachedStreamClient(StubLiteLLMClient):
        async def start_chat_completion_stream(self, decision, messages, **extra):
            await super().start_chat_completion_stream(decision, messages, **extra)

            class Stream:
                async def events(self):
                    yield b'data: {"choices":[{"delta":{"content":"hi"}}]}\n\n'
                    yield (
                        b'data: {"choices":[],"usage":{"prompt_tokens":100,'
                        b'"completion_tokens":20,"total_tokens":120,'
                        b'"prompt_tokens_details":{"cached_tokens":40}}}\n\n'
                    )
                    yield b"data: [DONE]\n\n"

                async def aclose(self):
                    return None

            return Stream()

    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", "te1-admin-key-distinct-value")
    state = _make_state(CachedStreamClient(), _enabled_config())
    key = provision_test_key(state)
    with TestClient(create_app(state=state)) as client:
        response = client.post(
            "/v1/chat/completions",
            headers={"Authorization": f"Bearer {key}"},
            json={
                "model": "primary",
                "messages": [{"role": "user", "content": "stream me"}],
                "stream": True,
            },
        )
    assert response.status_code == 200, response.text
    stored = next(iter(state.key_store.usage_events.values())) # type: ignore[attr-defined]
    assert stored.cached_tokens == 40
    assert stored.cache_write_tokens is None
    assert stored.cache_source == "openai"


def test_daily_sql_path_returns_cache_columns(tmp_path):
    # review-r1 HIGH on PR #285: /admin/usage/daily SQL must return both
    # cache figures. Exercised through a real SQL store (SQLite file).
    engine = create_engine(f"sqlite:///{tmp_path / 'usage.db'}")
    _ensure_usage_table(engine)
    store = PostgresApiKeyStore("sqlite:///:memory:", engine=engine)
    # Row A reports cache (100 - 40 = 60 uncached); row B reports prompt
    # but no cache (contributes nothing — never prompt - 0); row C has no
    # usage at all; row D is inconsistent (cached > prompt -> excluded).
    store.create_usage_event(_event(cached_tokens=40, cache_source="openai"))
    store.create_usage_event(
        _event(request_id="55555555-5555-4555-8555-555555555555", cached_tokens=None)
    )
    store.create_usage_event(
        _event(
            request_id="66666666-6666-4666-8666-666666666666",
            prompt_tokens=None,
            completion_tokens=None,
            total_tokens=None,
            cached_tokens=None,
            final_status=503,
            failure_category="provider_error",
        )
    )
    store.create_usage_event(
        _event(
            request_id="77777777-7777-4777-8777-777777777777",
            prompt_tokens=10,
            cached_tokens=25,
            cache_source="openai",
        )
    )
    store.create_usage_event(
        _event(
            request_id="88888888-8888-4888-8888-888888888888",
            prompt_tokens=200,
            cached_tokens=150,
            cache_source="anthropic",
        )
    )
    days = store.aggregate_daily_usage(
        start=datetime(2026, 12, 18, tzinfo=UTC),
        end=datetime(2026, 12, 19, tzinfo=UTC),
        timezone_name="UTC",
    )
    assert len(days) == 1
    day = days[0]
    assert day["cached_tokens"] == 40 + 25 + 150
    # Unchanged skip-null semantics for prompt tokens (row C adds none).
    assert day["prompt_tokens"] == 100 + 100 + 10 + 200
    # Row-wise: 60 from A + 50 from E; B and D contribute nothing.
    assert day["uncached_input_tokens"] == 110

    engine2 = create_engine(f"sqlite:///{tmp_path / 'usage2.db'}")
    _ensure_usage_table(engine2)
    store2 = PostgresApiKeyStore("sqlite:///:memory:", engine=engine2)
    store2.create_usage_event(_event(cached_tokens=40, cache_source="openai"))
    day2 = store2.aggregate_daily_usage(
        start=datetime(2026, 12, 18, tzinfo=UTC),
        end=datetime(2026, 12, 19, tzinfo=UTC),
        timezone_name="UTC",
    )[0]
    assert day2["cached_tokens"] == 40
    assert day2["uncached_input_tokens"] == 60


def test_daily_endpoint_over_sql_store_returns_cache_columns(tmp_path, monkeypatch):
    # review-r1 HIGH on PR #285: the HTTP endpoint, backed by the SQL store,
    # must expose cached_tokens / uncached_input_tokens and their definitions.
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", "te1-admin-key-distinct-value")
    engine = create_engine(f"sqlite:///{tmp_path / 'endpoint.db'}")
    _ensure_usage_table(engine)
    sql_store = PostgresApiKeyStore("sqlite:///:memory:", engine=engine)
    sql_store.create_usage_event(_event(cached_tokens=40, cache_source="openai"))
    state = build_gateway_state(
        config=_enabled_config(),
        client=StubLiteLLMClient(),
        key_store=sql_store,
        free_pool=FreePoolPolicy(),
    )
    with TestClient(create_app(state=state)) as client:
        response = client.get(
            "/admin/usage/daily?from=2026-12-18&to=2026-12-19&tz=UTC",
            headers={"Authorization": "Bearer te1-admin-key-distinct-value"},
        )
    assert response.status_code == 200, response.text
    body = response.json()
    day = body["days"][0]
    assert day["cached_tokens"] == 40
    assert day["uncached_input_tokens"] == 60
    assert "cached_tokens" in body["definitions"]
    assert "uncached_input_tokens" in body["definitions"]
