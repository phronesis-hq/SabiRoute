#!/usr/bin/env python3
"""Serve SabiRoute with seeded telemetry so the Phase 15 dashboard can be
verified in a real browser.

This is a **UI verification harness, not evidence about providers.** The
telemetry it seeds is FIXTURE DATA that exists so the dashboard has something
worth rendering. Real provider telemetry was verified separately:

* Phase 07 - three real completions through the real ASGI app, read back from
  all four admin endpoints (`scripts/phase07_live_telemetry.py`).
* Phase 12 - real requests persisted six signal keys to Redis, hydrated by a
  fresh process.

Nothing here contacts a provider, spends credit, or makes a claim about one.

Usage:
    SABIROUTE_ADMIN_KEY=<key> \\
    PYTHONPATH=<worktree>/src \\
    ./.venv/bin/python scripts/phase15_browser_verify.py

Then open http://127.0.0.1:8099/admin/dashboard/ and paste the same key.
"""

from __future__ import annotations

import hashlib
import os
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import uvicorn

from sabiroute.config.loader import load_config
from sabiroute.config.remote_access import resolve_bind_host
from sabiroute.gateway import (
    DEFAULT_COMBOS_PATH,
    DEFAULT_ROUTES_PATH,
    GatewayState,
    build_gateway_state,
)
from sabiroute.main import create_app
from sabiroute.routing.combos import ComboRegistry
from sabiroute.routing.policies import PolicyRegistry
from sabiroute.security.keys import (
    ApiKeyBudget,
    ApiKeyRateLimit,
    ApiKeyRecord,
    RequestUsageEvent,
)

REPO_ROOT = Path(__file__).resolve().parents[1]

ADMIN_KEY_ENV = "SABIROUTE_ADMIN_KEY"
# Routed through the same gate as the product entry point: a harness that can
# bind 0.0.0.0 is a second, ungated path around ADR-010.
HOST = resolve_bind_host(os.environ.get("SABIROUTE_P15_HOST"))
PORT = int(os.environ.get("SABIROUTE_P15_PORT", "8099"))

# (model, latency_ms, prompt_tokens, completion_tokens)
SEED_SUCCESS: tuple[tuple[str, float, int, int], ...] = (
    ("sabiroute-groq", 640.0, 80, 30),
    ("sabiroute-cloudflare", 810.0, 42, 2),
    ("sabiroute-nvidia", 1180.0, 66, 14),
    ("sabiroute-pollinations", 3520.0, 51, 9),
)

# (model, latency_ms, category, message)
SEED_FAILURE: tuple[tuple[str, float, str, str], ...] = (
    ("sabiroute-openai", 2245.0, "server", "429 no credits remaining"),
    ("sabiroute-together", 2058.0, "auth", "401 invalid API key provided"),
)


def seed(state: GatewayState) -> None:
    """Populate every admin-visible tracker with FIXTURE telemetry.

    One failure per deployment stays below HealthRegistry's failure_threshold
    of 3, so nothing trips cooldown and every deployment still renders as
    available.
    """
    for model, latency_ms, prompt_tokens, completion_tokens in SEED_SUCCESS:
        state.metrics.record_request(model)
        state.metrics.record_success()
        state.health.mark_success(model)
        state.latency.record(model, latency_ms)
        state.usage.record(model, prompt_tokens=prompt_tokens, completion_tokens=completion_tokens)

    for model, latency_ms, category, message in SEED_FAILURE:
        state.metrics.record_request(model)
        state.metrics.record_failure()
        state.health.mark_failure(model)
        state.latency.record(model, latency_ms)
        state.errors.record(category, model, message)

    seed_traces()


# TBR-19 WP-04 section 4.6. Three FIXTURE trace rows recorded oldest-first, so
# the newest-first list in the Traces view reads: Served (trc-served-003),
# Fallback x1 (trc-fallback-002), Failed (trc-failed-001). `sabiroute-local`
# and `sabiroute-madeup` are trace labels only: record() never looks them up in
# the registry, and the drawer prints them from the row alone. Fixture data for
# the UI harness; it makes no claim about any provider and writes no real
# telemetry. A fresh harness process starts with an empty ring.
TRACE_FIXTURE_IDS: tuple[str, ...] = ("trc-failed-001", "trc-fallback-002", "trc-served-003")


# TBR-19 WP-07 live fixture: one active key so the Keys expand has data to
# read. FIXTURE only — the hash is a digest of a placeholder string, not of
# any credential, and nothing here authenticates a request.
KEY_FIXTURE_ID = "key-fixture-wave4-001"
KEY_FIXTURE_PROJECT = "harness"


def seed_keys(state: GatewayState) -> None:
    """Seed one active API key with a budget, a rate limit and one usage row.

    Uses the configured key store (the throwaway Postgres in the live run).
    A harness with no key store records nothing; the panel then shows its
    honest "No key inventory" state.
    """
    store = getattr(state, "key_store", None)
    if store is None:
        print("key fixture: no key store configured; skipped")
        return
    try:
        if store.get(KEY_FIXTURE_ID) is not None:
            print("key fixture: already present")
            return
        now = datetime.now(UTC)
        store.create(
            ApiKeyRecord(
                key_id=KEY_FIXTURE_ID,
                key_hash=hashlib.sha256(b"phase15-wave4-harness-fixture-not-a-credential").hexdigest(),
                project_id=KEY_FIXTURE_PROJECT,
                name="Harness key",
                created_at=now,
            )
        )
        store.set_budget(
            KEY_FIXTURE_ID,
            ApiKeyBudget(
                daily_tokens=100_000,
                monthly_tokens=2_000_000,
                daily_cost_usd=Decimal("1.00"),
            ),
        )
        store.set_rate_limit(
            KEY_FIXTURE_ID, ApiKeyRateLimit(requests_per_minute=60, burst_capacity=10)
        )
        store.create_usage_event(
            RequestUsageEvent(
                request_id="usage-fixture-wave4-001",
                key_id=KEY_FIXTURE_ID,
                project_id=KEY_FIXTURE_PROJECT,
                created_at=now,
                requested_alias="cheap",
                final_deployment="sabiroute-groq",
                final_status=200,
                prompt_tokens=40,
                completion_tokens=12,
                total_tokens=52,
                actual_cost_usd=Decimal("0.0004"),
            )
        )
        print("key fixture: one active harness key seeded")
    except Exception as exc:  # harness must still start; record, never print secrets
        print(f"key fixture: skipped ({type(exc).__name__})")


def seed_traces() -> None:
    from sabiroute.monitoring.request_log import REQUEST_LOG

    REQUEST_LOG.clear()
    REQUEST_LOG.record(
        request_id="trc-failed-001",
        protocol="chat.completions",
        requested_model="coding",
        deployment="sabiroute-openai",
        status=502,
        failure_category="timeout",
        tokens=(None, None, None),
        actual_cost_usd=None,
        latency_ms=2245.0,
        attempts=[
            {
                "routing_policy_id": "coding",
                "candidate_deployments": ["sabiroute-openai", "sabiroute-gemini"],
                "capability_excluded_deployments": {},
                "unhealthy_deployments": [],
                "selection_reason": "measured",
            }
        ],
    )
    fallback_attempt = {
        "routing_policy_id": "coding",
        "candidate_deployments": ["sabiroute-openai", "sabiroute-gemini", "sabiroute-local"],
        "capability_excluded_deployments": {"sabiroute-local": ["tool_use"]},
        "unhealthy_deployments": ["sabiroute-madeup"],
        "selection_reason": "measured",
    }
    REQUEST_LOG.record(
        request_id="trc-fallback-002",
        protocol="chat.completions",
        requested_model="coding",
        deployment="sabiroute-gemini",
        status=200,
        failure_category=None,
        tokens=(80, 30, 110),
        actual_cost_usd=Decimal("0.0012"),
        latency_ms=810.0,
        attempts=[dict(fallback_attempt), dict(fallback_attempt)],
    )
    REQUEST_LOG.record(
        request_id="trc-served-003",
        protocol="chat.completions",
        requested_model="cheap",
        deployment="sabiroute-groq",
        status=200,
        failure_category=None,
        tokens=(40, 12, 52),
        actual_cost_usd=Decimal("0.0004"),
        latency_ms=640.0,
        attempts=[
            {
                "routing_policy_id": "cheap",
                "candidate_deployments": ["sabiroute-groq"],
                "capability_excluded_deployments": {},
                "unhealthy_deployments": [],
                "selection_reason": "measured",
            }
        ],
    )


def main() -> int:
    if not os.environ.get(ADMIN_KEY_ENV):
        print(f"refusing to start: {ADMIN_KEY_ENV} must be set")
        return 2

    config = load_config(str(REPO_ROOT / "config" / "config.yaml"))
    state = build_gateway_state(config=config)
    # TBR-19 WP-03 (A19). build_gateway_state(config=...) is the injected-config
    # path: it keeps PolicyRegistry()'s placeholder defaults (6 policies with no
    # deployments, no combos). The Models view reads GET /admin/models, which
    # joins the shipped route files and the shipped combo, so the harness loads
    # them the way a real server start does (gateway.py:381-417). Harness only.
    state.policies = PolicyRegistry.from_directory(DEFAULT_ROUTES_PATH, state.registry)
    state.combos = ComboRegistry.from_directory(DEFAULT_COMBOS_PATH, state.registry)
    seed(state)
    seed_keys(state)
    app = create_app(state=state)

    print(f"dashboard: http://{HOST}:{PORT}/admin/dashboard/")
    print(f"admin key: taken from {ADMIN_KEY_ENV} (value never printed)")
    uvicorn.run(app, host=HOST, port=PORT, log_level="warning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
