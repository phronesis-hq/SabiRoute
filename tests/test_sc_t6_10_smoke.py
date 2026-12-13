"""SC-T6-10 (smoke slice): recorded smoke evidence for fresh-host readiness.

Proof bar: a smoke result recorded for (digest, manifest)
feeds fresh-host readiness — pass + verified manifest + tool →
``ready``; fail or missing stays ``not_ready`` with the gap
named; a record for a different manifest is never borrowed;
unattributable/bad-vocabulary results refuse by name. The API
consumes recorded evidence from the payload key ``image_smoke``
and still never invents smoke when none is recorded.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from sabiroute.harness.agent_image import (
    ImageRefused,
    fresh_host_check,
    plan_image,
    record_smoke,
    smoke_for_digest,
)

DIGEST = "sha256:" + "a" * 64
REF = f"ghcr.io/acme/seat-dev@{DIGEST}"
AT = "2026-12-13T10:00:00+00:00"

def _spec() -> dict:
    return plan_image(REF, harness="opencode", tools=["git"], skills=["tdd"])

def test_record_binds_digest_manifest_host_stamp() -> None:
    spec = _spec()
    record = record_smoke(spec, "pass", ran_on="ci-runner-1", at=AT)
    assert record["digest"] == DIGEST
    assert record["manifest"] == spec["manifest"]
    assert record["ref"] == REF
    assert record["result"] == "pass"

def test_bad_vocabulary_and_unattributed_refuse() -> None:
    spec = _spec()
    with pytest.raises(ImageRefused) as bad:
        record_smoke(spec, "looks-good", ran_on="ci", at=AT)
    assert bad.value.code == "bad_result"
    with pytest.raises(ImageRefused) as unattributed:
        record_smoke(spec, "pass", ran_on="", at=AT)
    assert unattributed.value.code == "usage"

def test_tampered_spec_refuses_smoke() -> None:
    spec = _spec()
    spec["tools"] = ["git", "evil"]
    with pytest.raises(ImageRefused) as refused:
        record_smoke(spec, "pass", ran_on="ci", at=AT)
    assert refused.value.code == "digest_mismatch"

def test_lookup_latest_matching_digest_and_manifest() -> None:
    spec = _spec()
    older = record_smoke(spec, "fail", ran_on="ci", at="2026-12-12T10:00:00+00:00")
    newer = record_smoke(spec, "pass", ran_on="ci", at=AT)
    other_manifest = {**newer, "manifest": "0" * 64,
                      "at": "2026-12-14T10:00:00+00:00"}
    found = smoke_for_digest(
        [older, other_manifest, newer],
        digest=DIGEST, manifest=spec["manifest"])
    assert found is not None
    assert found["result"] == "pass"
    assert found["at"] == AT

def test_fresh_host_ready_with_recorded_pass() -> None:
    spec = _spec()
    record = record_smoke(spec, "pass", ran_on="ci", at=AT)
    ready = fresh_host_check(spec, container_tool="docker",
                             smoke=record["result"])
    assert ready["state"] == "ready"
    failed = record_smoke(spec, "fail", ran_on="ci", at=AT)
    not_ready = fresh_host_check(spec, container_tool="docker",
                                 smoke=failed["result"])
    assert not_ready["state"] == "not_ready"
    assert "smoke:fail" in not_ready["gaps"]

# --- API ----------------------------------------------------------------------

def _client(tmp_path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    from conftest import InMemoryApiKeyStore, StubLiteLLMClient, make_config

    from sabiroute.config.models import HarnessPlaneSettings, SeatDashboardSettings
    from sabiroute.gateway import build_gateway_state
    from sabiroute.main import create_app

    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", "test-admin-key-54")
    config = make_config().model_copy(update={
        "harness_plane": HarnessPlaneSettings(enabled=True),
        "seat_dashboard": SeatDashboardSettings(enabled=True),
    })
    app = create_app(state=build_gateway_state(
        config=config, client=StubLiteLLMClient(),
        key_store=InMemoryApiKeyStore()))
    app.state.seat_state_dir = tmp_path
    return TestClient(app)

HEADERS = {"Authorization": "Bearer test-admin-key-54"}

def test_api_images_consumes_recorded_smoke(tmp_path, monkeypatch) -> None:
    import json as _json

    client = _client(tmp_path, monkeypatch)
    spec = _spec()
    record = record_smoke(spec, "pass", ran_on="ci-runner-1", at=AT)
    (tmp_path / "supervisor").mkdir(parents=True, exist_ok=True)
    (tmp_path / "supervisor" / "supervisor.json").write_text(_json.dumps({
        "rows": {
            "dev": {"name": "dev", "seat_id": "seat-dev", "image": REF,
                    "image_harness": "opencode", "image_tools": ["git"],
                    "image_skills": ["tdd"]},
        },
        "events": [],
        "image_smoke": [record],
    }), encoding="utf-8")
    resp = client.get("/dashboard/images", headers=HEADERS)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    dev = body["images"][0]
    assert dev["smoke"]["result"] == "pass"
    assert dev["smoke"]["ran_on"] == "ci-runner-1"
    # Readiness now reflects recorded evidence (tool may be absent
    # on this host, in which case container_tool_missing is named).
    gaps = dev["fresh_host"]["gaps"]
    assert "smoke:missing" not in gaps and "smoke:pass" not in gaps

def test_api_images_without_smoke_stays_honest(tmp_path, monkeypatch) -> None:
    import json as _json

    client = _client(tmp_path, monkeypatch)
    (tmp_path / "supervisor").mkdir(parents=True, exist_ok=True)
    (tmp_path / "supervisor" / "supervisor.json").write_text(_json.dumps({
        "rows": {
            "dev": {"name": "dev", "seat_id": "seat-dev", "image": REF,
                    "image_harness": "opencode"},
        },
        "events": [],
    }), encoding="utf-8")
    resp = client.get("/dashboard/images", headers=HEADERS)
    assert resp.status_code == 200, resp.text
    dev = resp.json()["images"][0]
    assert dev["smoke"] is None
    assert dev["fresh_host"]["state"] == "not_ready"
    assert "smoke:missing" in dev["fresh_host"]["gaps"]
