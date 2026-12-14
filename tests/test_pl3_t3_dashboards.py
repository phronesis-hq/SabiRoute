"""PL3-T3-01: versioned Grafana dashboards import cleanly and name only real fields."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from sabiroute.monitoring.export_schema import FORBIDDEN_FIELD_NAMES, SPAN_ATTRIBUTE_NAMES

DASHBOARD_DIR = Path(__file__).resolve().parents[1] / "observability" / "grafana"
DASHBOARDS = sorted(DASHBOARD_DIR.glob("*.json"))

REQUIRED_KEYS = {"uid", "title", "schemaVersion", "panels", "templating"}
#: The exporter emits OTLP spans, so dashboards query span attributes in Tempo.
#: Resource attributes are queried the same way, so both prefixes are scanned.
FIELD_TOKEN = re.compile(r"(?:span|resource)\.sabiroute\.([a-z0-9_]+)")
#: A Prometheus-style series name would query something nothing emits.
PROMETHEUS_TOKEN = re.compile(r"\bsabiroute_[a-z0-9_]+")


def _allowed_fields() -> set[str]:
    return {name.removeprefix("sabiroute.") for name in SPAN_ATTRIBUTE_NAMES}


def test_dashboards_exist() -> None:
    assert len(DASHBOARDS) == 4
    assert {path.stem for path in DASHBOARDS} == {
        "requests",
        "routing-decisions",
        "budgets",
        "health",
    }


@pytest.mark.parametrize("path", DASHBOARDS, ids=lambda p: p.stem)
def test_dashboard_parses_and_has_required_keys(path: Path) -> None:
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert REQUIRED_KEYS <= set(payload)
    assert payload["uid"] == f"sabiroute-{path.stem}"
    assert payload["panels"], "a dashboard with no panels is not a dashboard"
    for panel in payload["panels"]:
        assert panel["targets"], f"panel {panel.get('title')!r} has no query"
        assert panel["datasource"]["uid"] == "${datasource}", "datasource must be templated"
        assert panel["datasource"]["type"] == "tempo"
    variable = payload["templating"]["list"][0]
    assert variable["type"] == "datasource"
    assert variable["query"] == "tempo"


@pytest.mark.parametrize("path", DASHBOARDS, ids=lambda p: p.stem)
def test_dashboard_names_only_exported_fields(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    referenced = {match.group(1) for match in FIELD_TOKEN.finditer(text)}
    unknown = referenced - _allowed_fields()
    assert not unknown, (
        f"{path.name} references fields the exporter does not emit: {sorted(unknown)}"
    )
    assert referenced, f"{path.name} references no span attribute at all"


@pytest.mark.parametrize("path", DASHBOARDS, ids=lambda p: p.stem)
def test_dashboard_does_not_query_prometheus_series(path: Path) -> None:
    """The exporter emits spans, not Prometheus series; a series name is a lie."""
    text = path.read_text(encoding="utf-8")
    assert not PROMETHEUS_TOKEN.search(text), (
        f"{path.name} queries a Prometheus series nothing emits"
    )


@pytest.mark.parametrize("path", DASHBOARDS, ids=lambda p: p.stem)
def test_dashboard_carries_no_secret_or_content_field(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    for forbidden in FORBIDDEN_FIELD_NAMES:
        assert forbidden not in text, f"{path.name} mentions forbidden field {forbidden!r}"
