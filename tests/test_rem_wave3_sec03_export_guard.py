"""SEC-03: the export guard's forbidden-field rule runs at runtime.

``export_guard.violations`` was a tested API that nothing called: the export
path only checked whether a value looked like a credential. A forbidden field
name therefore left the process whenever its value happened to look ordinary.
These cases drive the real projection and assert the name rule applies.
"""

from __future__ import annotations

from sabiroute.monitoring.export_guard import is_clean, violations
from sabiroute.monitoring.export_schema import FORBIDDEN_FIELD_NAMES
from sabiroute.monitoring.otel import _attributes


def test_forbidden_field_names_are_a_non_empty_set() -> None:
    assert FORBIDDEN_FIELD_NAMES


def test_guard_reports_a_forbidden_name_without_echoing_the_value() -> None:
    forbidden = sorted(FORBIDDEN_FIELD_NAMES)[0]
    found = violations({forbidden: "ordinary-looking-value"})
    assert found
    assert "ordinary-looking-value" not in " ".join(found)
    assert not is_clean({forbidden: "ordinary-looking-value"})


def test_export_projection_drops_a_forbidden_field() -> None:
    """A forbidden name never reaches the span, whatever its value looks like."""
    forbidden = sorted(FORBIDDEN_FIELD_NAMES)[0]
    attributes = _attributes(
        {
            "request_id": "req-1",
            "status": 200,
            forbidden: "ordinary-looking-value",
        }
    )
    assert attributes["sabiroute.request_id"] == "req-1"
    assert f"sabiroute.{forbidden}" not in attributes
    assert "ordinary-looking-value" not in str(attributes)


def test_export_projection_still_drops_a_credential_shaped_value() -> None:
    attributes = _attributes(
        {"request_id": "sk-live-abcdefghijklmnop", "status": 200}
    )
    assert "sabiroute.request_id" not in attributes


def test_export_projection_keeps_ordinary_fields() -> None:
    attributes = _attributes(
        {"request_id": "req-2", "deployment": "primary", "status": 200}
    )
    assert attributes["sabiroute.request_id"] == "req-2"
    assert attributes["sabiroute.deployment"] == "primary"
    assert attributes["sabiroute.success"] is True
