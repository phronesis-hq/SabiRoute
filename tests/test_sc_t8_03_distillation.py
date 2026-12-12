"""SC-T8-03: opt-in distillation capture per seat (consent-gated, redacted).

Proof bar: redacted export only; consent flag required. A seat without
the launch-time consent stamp is refused before the gateway planner ever
sees its content; a consenting seat still needs the P-4 gateway opt-in
(enabled + tenant:route scope). Exports and memory rows carry digests
and references only — never prompt/response text.
"""

from __future__ import annotations

import json

import pytest

from sabiroute.config.models import DistillationSettings
from sabiroute.harness.seat_distillation import (
    SeatCaptureInput,
    SeatCaptureReason,
    consent_from_metadata,
    export_seat_captures,
    memory_feed_row,
    plan_seat_capture,
)
from sabiroute.intelligence.distillation import CaptureInput, plan_capture


def _gateway_planner(settings: DistillationSettings):
    def plan(capture: SeatCaptureInput):
        return plan_capture(settings, CaptureInput(
            tenant_id=capture.tenant_id, route=capture.route,
            model=capture.model,
            logical_request_id=capture.logical_request_id,
            prompt_text=capture.prompt_text,
            response_text=capture.response_text,
            succeeded=capture.succeeded,
        ))
    return plan


def _capture(**over: object) -> SeatCaptureInput:
    base: dict[str, object] = dict(
        seat_id="seat-1", tenant_id="acme", route="fast", model="vm1",
        logical_request_id="req-1",
        prompt_text="write code for sk-live-EXAMPLESECRET123",
        response_text="here is the code",
        succeeded=True, consent=True,
    )
    base.update(over)
    return SeatCaptureInput(**base)  # type: ignore[arg-type]


ENABLED = DistillationSettings(enabled=True, capture_routes=("acme:fast",))
OFF = DistillationSettings()


def test_consent_required_before_gateway() -> None:
    called: list[SeatCaptureInput] = []

    def spy(c: SeatCaptureInput) -> None:
        called.append(c)
        raise AssertionError("planner must not run without consent")

    pair = plan_seat_capture(_capture(consent=False), gateway_plan=spy)
    assert pair.reason is SeatCaptureReason.NO_CONSENT
    assert pair.captured is False
    assert called == []


def test_gateway_opt_in_still_gates() -> None:
    pair = plan_seat_capture(_capture(), gateway_plan=_gateway_planner(OFF))
    assert pair.reason is SeatCaptureReason.DISABLED
    assert pair.gateway_reason == "disabled"

    other = DistillationSettings(enabled=True, capture_routes=("acme:slow",))
    pair2 = plan_seat_capture(_capture(), gateway_plan=_gateway_planner(other))
    assert pair2.reason is SeatCaptureReason.OUT_OF_SCOPE


def test_captured_pair_redacted_and_digested() -> None:
    pair = plan_seat_capture(_capture(), gateway_plan=_gateway_planner(ENABLED))
    assert pair.captured is True
    assert pair.prompt_digest and pair.response_digest
    assert "EXAMPLESECRET123" not in (pair.prompt_text or "")
    assert pair.prompt_digest != pair.response_digest


def test_failed_and_empty_refused() -> None:
    failed = plan_seat_capture(_capture(succeeded=False),
                               gateway_plan=_gateway_planner(ENABLED))
    assert failed.reason is SeatCaptureReason.UPSTREAM_FAILED
    empty = plan_seat_capture(_capture(response_text="   "),
                              gateway_plan=_gateway_planner(ENABLED))
    assert empty.reason is SeatCaptureReason.EMPTY_CONTENT


def test_memory_feed_row_carries_no_content() -> None:
    pair = plan_seat_capture(_capture(), gateway_plan=_gateway_planner(ENABLED))
    row = memory_feed_row(pair)
    assert row["source"] == "seat-distillation"
    assert row["prompt_digest"] == pair.prompt_digest
    blob = json.dumps(row)
    assert "write code" not in blob and "EXAMPLESECRET" not in blob
    assert "prompt_text" not in row and "response_text" not in row


def test_export_counts_refusals_and_carries_no_text() -> None:
    pairs = [
        plan_seat_capture(_capture(), gateway_plan=_gateway_planner(ENABLED)),
        plan_seat_capture(_capture(consent=False), gateway_plan=_gateway_planner(ENABLED)),
        plan_seat_capture(_capture(succeeded=False), gateway_plan=_gateway_planner(ENABLED)),
    ]
    doc = export_seat_captures(pairs)
    assert doc["carries_content"] is False
    assert doc["row_count"] == 1
    assert doc["refused_counts"] == {"no_consent": 1, "upstream_failed": 1}
    blob = json.dumps(doc)
    assert "write code" not in blob


def test_consent_stamp_from_metadata() -> None:
    assert consent_from_metadata({"distillation_consent": "true"}) is True
    assert consent_from_metadata({"distillation_consent": "false"}) is False
    assert consent_from_metadata({}) is False
    assert consent_from_metadata(None) is False


def test_memory_feed_refuses_uncaptured() -> None:
    pair = plan_seat_capture(_capture(consent=False), gateway_plan=_gateway_planner(ENABLED))
    with pytest.raises(ValueError):
        memory_feed_row(pair)
