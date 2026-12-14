"""PL3-T1-02: cost is exported only when calculable; absent never becomes 0."""

from __future__ import annotations

from sabiroute.monitoring.export_schema import (
    COST_STATUS_MEASURED,
    COST_STATUS_NOT_CALCULABLE,
)
from sabiroute.monitoring.otel import _attributes


def test_absent_cost_is_omitted_and_not_calculable() -> None:
    attrs = _attributes({"request_id": "req-1", "status": 200})
    assert "sabiroute.actual_cost_usd" not in attrs
    assert attrs["sabiroute.cost_status"] == COST_STATUS_NOT_CALCULABLE


def test_measured_cost_is_exported_with_measured_status() -> None:
    attrs = _attributes({"request_id": "req-1", "actual_cost_usd": 0.0042})
    assert attrs["sabiroute.actual_cost_usd"] == 0.0042
    assert attrs["sabiroute.cost_status"] == COST_STATUS_MEASURED


def test_measured_zero_cost_stays_zero() -> None:
    """A free deployment reports a real 0.0, distinct from an absent cost."""
    attrs = _attributes({"request_id": "req-1", "actual_cost_usd": 0.0})
    assert attrs["sabiroute.actual_cost_usd"] == 0.0
    assert attrs["sabiroute.cost_status"] == COST_STATUS_MEASURED
