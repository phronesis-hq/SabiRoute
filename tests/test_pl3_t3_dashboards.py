"""PL3-T3-01: versioned Grafana dashboards import cleanly and name only real fields."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from sabiroute.monitoring.export_schema import (
    FORBIDDEN_FIELD_NAMES,
    METRIC_EVENT_FIELDS,
    SPAN_ATTRIBUTE_NAMES,
)

DASHBOARD_DIR = Path(__file__).resolve().parents[1] / "observability" / "grafana"
DASHBOARDS = sorted(DASHBOARD_DIR.glob("*.json"))

REQUIRED_KEYS = {"uid", "title", "schemaVersion", "panels", "templating"}
FIELD_TOKEN = re.compile(r"sabiroute_([a-z0-9_]+)")
#: Prometheus suffixes that decorate a metric name without naming a new field.
METRIC_SUFFIXES = ("_total", "_bucket", "_count", "_sum")


def _allowed_fields() -> set[str]:
    bare = {name.removeprefix("sabiroute.") for name in SPAN_ATTRIBUTE_NAMES}
    return bare | set(METRIC_EVENT_FIELDS)


def _field_of(token: str) -> str:
    for suffix in METRIC_SUFFIXES:
        if token.endswith(suffix):
            return token[: -len(suffix)]
    return token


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


@pytest.mark.parametrize("path", DASHBOARDS, ids=lambda p: p.stem)
def test_dashboard_names_only_exported_fields(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    referenced = {_field_of(match.group(1)) for match in FIELD_TOKEN.finditer(text)}
    unknown = referenced - _allowed_fields()
    assert not unknown, (
        f"{path.name} references fields the exporter does not emit: {sorted(unknown)}"
    )


@pytest.mark.parametrize("path", DASHBOARDS, ids=lambda p: p.stem)
def test_dashboard_carries_no_secret_or_content_field(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    for forbidden in FORBIDDEN_FIELD_NAMES:
        assert forbidden not in text, f"{path.name} mentions forbidden field {forbidden!r}"
