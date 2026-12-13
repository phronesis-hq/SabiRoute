"""SC-T6-10 (first slice): Agent Images (Containerized Seats).

Proof bar (from the row): pull-by-digest only — mutable tags
refuse by name; a missing container tool refuses cleanly; a
fresh-host check (verified manifest + tool + smoke pass) is
the only path to ``ready`` and every gap is named. The API
serves declared seat images read-only and never invents smoke
evidence.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from sabiroute.harness.agent_image import (
    ImageRefused,
    fresh_host_check,
    plan_image,
    plan_pull,
    verify_manifest,
)

DIGEST = "sha256:" + "a" * 64
REF = f"ghcr.io/acme/seat-dev@{DIGEST}"

def _spec() -> dict:
    return plan_image(REF, harness="opencode",
                      tools=["git", "rg"], skills=["tdd"])

def test_digest_pinned_spec_validates_and_manifests() -> None:
    spec = _spec()
    assert spec["digest"] == DIGEST
    assert spec["tools"] == ["git", "rg"]
    assert verify_manifest(spec)["ok"] is True

def test_mutable_tag_refused_by_name() -> None:
    with pytest.raises(ImageRefused) as refused:
        plan_image("ghcr.io/acme/seat-dev:latest", harness="opencode")
    assert refused.value.code == "mutable_tag"
    with pytest.raises(ImageRefused) as tagged:
        plan_image(f"ghcr.io/acme/seat-dev:v1@{DIGEST}", harness="opencode")
    assert tagged.value.code == "mutable_tag"

def test_bad_digest_refused() -> None:
    with pytest.raises(ImageRefused) as refused:
        plan_image("ghcr.io/acme/seat-dev@sha256:xyz", harness="opencode")
    assert refused.value.code == "bad_digest"

def test_tampered_manifest_detected() -> None:
    spec = _spec()
    spec["tools"] = ["git", "curl", "evil"]
    verdict = verify_manifest(spec)
    assert verdict["ok"] is False
    assert verdict["code"] == "digest_mismatch"

def test_missing_container_tool_refuses_cleanly() -> None:
    with pytest.raises(ImageRefused) as refused:
        plan_pull(_spec(), container_tool=None)
    assert refused.value.code == "container_tool_missing"

def test_pull_argv_is_digest_pinned() -> None:
    plan = plan_pull(_spec(), container_tool="docker")
    assert plan["action"] == "pull"
    assert plan["ref"] == REF
    assert plan["argv"] == ["docker", "pull", REF]

def test_fresh_host_ready_only_with_all_evidence() -> None:
    spec = _spec()
    ready = fresh_host_check(spec, container_tool="docker", smoke="pass")
    assert ready["state"] == "ready" and ready["gaps"] == []
    no_smoke = fresh_host_check(spec, container_tool="docker", smoke=None)
    assert no_smoke["state"] == "not_ready"
    assert "smoke:missing" in no_smoke["gaps"]
    no_tool = fresh_host_check(spec, container_tool=None, smoke="pass")
    assert "container_tool_missing" in no_tool["gaps"]

# --- API ----------------------------------------------------------------------

def _client(tmp_path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    from conftest import InMemoryApiKeyStore, StubLiteLLMClient, make_config

    from sabiroute.config.models import HarnessPlaneSettings, SeatDashboardSettings
    from sabiroute.gateway import build_gateway_state
    from sabiroute.main import create_app

    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", "test-admin-key-49")
    config = make_config().model_copy(update={
        "harness_plane": HarnessPlaneSettings(enabled=True),
        "seat_dashboard": SeatDashboardSettings(enabled=True),
    })
    app = create_app(state=build_gateway_state(
        config=config, client=StubLiteLLMClient(),
        key_store=InMemoryApiKeyStore()))
    app.state.seat_state_dir = tmp_path
    return TestClient(app)

HEADERS = {"Authorization": "Bearer test-admin-key-49"}

def test_api_images_validates_and_refuses(tmp_path, monkeypatch) -> None:
    import json as _json

    client = _client(tmp_path, monkeypatch)
    (tmp_path / "supervisor").mkdir(parents=True, exist_ok=True)
    (tmp_path / "supervisor" / "supervisor.json").write_text(_json.dumps({
        "rows": {
            "dev": {"name": "dev", "seat_id": "seat-dev", "image": REF,
                    "image_harness": "opencode", "image_tools": ["git"],
                    "image_skills": ["tdd"]},
            "qa": {"name": "qa", "seat_id": "seat-qa",
                   "image": "ghcr.io/acme/seat-qa:latest",
                   "image_harness": "opencode"},
        },
        "events": [],
    }), encoding="utf-8")
    resp = client.get("/dashboard/images", headers=HEADERS)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["state"] == "ok"
    by_seat = {img["seat"]: img for img in body["images"]}
    assert by_seat["dev"]["spec"]["digest"] == DIGEST
    # Smoke evidence is never invented by the read model.
    assert by_seat["dev"]["fresh_host"]["state"] == "not_ready"
    assert by_seat["dev"]["fresh_host"]["gaps"]
    assert by_seat["qa"]["state"] == "refused"
    assert by_seat["qa"]["code"] == "mutable_tag"
