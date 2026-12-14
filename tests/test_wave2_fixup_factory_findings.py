"""Factory Wave 2 validation fix-ups @ e1c3a1b (VALIDATED-WITH-FINDINGS).

Regression seals for each verified finding: registry checksums verify
against real bytes, SDK stream flag / Retry-After date / quota honesty,
replay never carries attempt bodies, export guard catches embedded
secrets. External tarball bytes are not vendored; its digest is pinned
as a known value and re-verified by the registry verify path whenever
the artifact is supplied.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from pathlib import Path

import httpx
import pytest
import yaml

from sabiroute.harness.plugin_registry import (
    load_index,
    validate_registry_index,
    verify_artifact,
)
from sabiroute.monitoring.decision_replay import render_decision, replay_decision
from sabiroute.monitoring.export_guard import is_clean, is_credential_shaped
from sabiroute.monitoring.otel import _attributes
from sabiroute.sdk import SabiRouteClient

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "registry"
TAR_DIGEST_V310 = "ab74dc4b2500d62ec7eb511fa0c1d5e58f34ef609ff11b23e1d2b1ef65d8425a"
KEY = "sk-test-" + "x" * 24


def _registry_entry(ident: str):
    index = load_index(REGISTRY / "index.json")
    for entry in index.entries:
        if entry["id"] == ident:
            return entry
    raise AssertionError(f"missing {ident}")


def test_demo_pack_is_real_yaml_and_checksum_verifies():
    pack_path = REGISTRY / "sabiroute-demo-routes.yaml"
    pack = yaml.safe_load(pack_path.read_text())
    assert pack["kind"] == "curated_demo_pack"
    assert pack["entries"]
    entry = _registry_entry("sabiroute-demo-routes")
    assert entry["artifact_uri"] != "https://example.invalid/sabiroute-demo-routes-1.0.0.yaml"
    assert verify_artifact(entry, pack_path).ok


def test_toolkit_checksum_is_the_v310_tarball_digest():
    entry = _registry_entry("chef-p-security-toolkit")
    assert entry["version"] == "3.1.0"
    assert entry["checksum_sha256"] == TAR_DIGEST_V310
    uri = entry["artifact_uri"]
    assert uri.endswith("/v3.1.0.tar.gz") or "/tags/v3.1.0" in uri


def test_index_validates_after_checksum_fix():
    index = json.loads((REGISTRY / "index.json").read_text())
    assert validate_registry_index(index) == []


def _sdk(handler, **kwargs):
    return SabiRouteClient(
        api_key=KEY, base_url="http://gateway.test",
        transport=httpx.MockTransport(handler), **kwargs,
    )


@pytest.mark.asyncio
async def test_create_stream_true_is_refused_before_any_wire_call():
    calls = 0

    def handler(request):
        nonlocal calls
        calls += 1
        return httpx.Response(200, content=b"data: {}\n\n")

    with pytest.raises(ValueError, match="stream"):
        await _sdk(handler).chat.completions.create(
            model="m1", messages=[{"role": "user", "content": "hi"}], stream=True
        )
    assert calls == 0


@pytest.mark.asyncio
async def test_retry_after_http_date_is_honoured():
    when = datetime.now(UTC) + timedelta(seconds=90)

    def handler(request):
        return httpx.Response(
            429, json={"error": {"message": "slow down"}},
            headers={"Retry-After": format_datetime(when, usegmt=True)},
        )

    client = _sdk(handler, max_retries=0)
    with pytest.raises(Exception) as excinfo:
        await client.chat.completions.create(
            model="m1", messages=[{"role": "user", "content": "hi"}]
        )
    retry_after = getattr(excinfo.value, "retry_after_seconds", None)
    assert retry_after is not None
    assert 60 <= retry_after <= 90


@pytest.mark.asyncio
async def test_quota_usage_admin_false_is_refused():
    def handler(request):
        return httpx.Response(200, json={"totals": {}})

    with pytest.raises(ValueError, match="admin"):
        await _sdk(handler).quota.usage(admin=False)


def test_replay_attempt_bodies_never_leak():
    record = {
        "request_id": "req-leak", "status": 200,
        "attempts": [{"content": "SECRET-CONTENT-XYZ", "deployment": "d1"},
                     {"content": "SECOND-SECRET", "deployment": "d2"}],
    }
    view = replay_decision(record)
    assert view["attempts"] == 2
    rendered = render_decision(record)
    assert "SECRET-CONTENT-XYZ" not in rendered
    assert "SECOND-SECRET" not in rendered


def test_replay_attempt_scalar_forms():
    assert replay_decision({"request_id": "r", "attempts": 3})["attempts"] == 3
    assert replay_decision({"request_id": "r", "attempts": {"content": "x"}})["attempts"] is None
    assert replay_decision({"request_id": "r", "attempts": True})["attempts"] is None


def test_replay_drops_credential_shaped_text_fields():
    record = {"request_id": "r", "status": 200,
              "deployment": "sk-live-abcdefghij", "selection_reason": "ok"}
    view = replay_decision(record)
    assert view["deployment"] is None
    assert view["selection_reason"] == "ok"
    assert "sk-live" not in render_decision(record)


def test_export_guard_catches_embedded_secrets():
    assert is_credential_shaped("prefix sk-abcdefghij suffix")
    assert is_credential_shaped("deployed by ghp_abcdefghij1234")
    assert is_credential_shaped("Authorization: Bearer abcdefghij")
    assert not is_clean({"sabiroute.deployment": "x AKIAIOSFODNN7EXAMPLE y"})
    attrs = _attributes({"deployment": "embedded sk-abcdefghij here", "status": 200})
    assert "sabiroute.deployment" not in attrs
    assert attrs["sabiroute.status"] == 200


def test_pack_digest_matches_pinned_entry_bytes():
    pack_bytes = (REGISTRY / "sabiroute-demo-routes.yaml").read_bytes()
    entry = _registry_entry("sabiroute-demo-routes")
    assert hashlib.sha256(pack_bytes).hexdigest() == entry["checksum_sha256"]
