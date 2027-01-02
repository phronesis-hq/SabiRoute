"""TBR-11 — confirm the fleet stays outside the gateway plane."""

from __future__ import annotations

import re
from pathlib import Path

from conftest import with_deferred_features

from sabiroute import gateway, main
from sabiroute.config.models import SabiRouteConfig
from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app

ROOT = Path(__file__).resolve().parents[1]
FORBIDDEN = ("conductor", "fleet")


def test_gateway_has_no_fleet_symbols() -> None:
    for symbol in (
        "fleet",
        "conductor",
        "fleet_config",
        "fleet_store",
        "seat_supervisor",
        "cloud_agents",
    ):
        assert not hasattr(gateway, symbol)
        assert not hasattr(main, symbol)


def test_config_schema_has_no_fleet_keys() -> None:
    schema = SabiRouteConfig.model_json_schema()
    keys = str(schema.get("properties", {})).lower()
    for word in FORBIDDEN:
        assert word not in keys


def test_no_fleet_specific_database_tables() -> None:
    for relative in ("src/sabiroute/security/store.py", "src/sabiroute/jobs/store.py"):
        text = (ROOT / relative).read_text()
        assert not re.search(r"sabiroute_(fleet|conductor)\w*", text, re.IGNORECASE)


def test_supported_interfaces_are_setup_templates_and_v1() -> None:
    from dataclasses import replace

    state = build_gateway_state()
    app = create_app(
        state=replace(
            state, config=with_deferred_features(state.config, mcp=True)
        )
    )
    paths = set(app.openapi()["paths"])
    assert not any(word in path for path in paths for word in FORBIDDEN)
    assert "/v1/chat/completions" in paths
    assert "/mcp" in paths


def test_documentation_cross_links_are_present() -> None:
    spec = (ROOT / "docs/planning/TBR-11_fleet_boundary_confirmation.md").read_text()
    scope = (ROOT / "docs/planning/harness-plane/HARNESS_PLANE_SCOPE.md").read_text()
    readme = (ROOT / "docs/planning/harness-plane/README.md").read_text()
    assert "HARNESS_PLANE_SCOPE.md" in spec
    assert "TBR-11_fleet_boundary_confirmation.md" in scope
    assert "TBR-11_fleet_boundary_confirmation.md" in readme
