"""SC-T3-02: rig bundle import/export with integrity.

Proof bar: export→fresh-state import→`ps` parity. A bundle sealed by
export_bundle re-imports (digest verified, §9 rules re-run) to the same
spec the plain document parses to — and `plan_team`/`render_plan` parity
stands in for the `ps` view the proof names. Tampering with any payload
byte refuses `bundle_digest_mismatch`; shape/validity refusals are named.
"""

from __future__ import annotations

import json

import pytest
from test_fs008_sabicrew import _allow, _document, _registry

from sabiroute.harness.rig_bundle import (
    BUNDLE_KIND,
    BundleRefused,
    bundle_summary,
    export_bundle,
    import_bundle,
)
from sabiroute.harness.team import TeamSpecError, parse_team_spec, plan_team, render_plan


def test_export_import_parity_with_plain_document() -> None:
    doc = _document()
    bundle = export_bundle(doc)
    restored = import_bundle(bundle.to_json())

    # Spec parity with the plain-file parse.
    plain = parse_team_spec(doc)
    assert restored.spec.project == plain.project
    assert [s.name for s in restored.spec.seats] == [s.name for s in plain.seats]
    assert restored.spec.restart_policy == plain.restart_policy

    # Plan/ps parity: same registry + gate => identical rendered plan.
    plan_plain = plan_team(plain, registry=_registry(), gate=_allow)
    plan_bundle = plan_team(restored.spec, registry=_registry(), gate=_allow)
    assert render_plan(plan_bundle) == render_plan(plan_plain)

    summary = bundle_summary(restored)
    assert summary["kind"] == BUNDLE_KIND
    assert summary["seat_count"] == 1
    assert summary["digest"] == bundle.digest


def test_digest_is_stable_and_content_bound() -> None:
    a = export_bundle(_document())
    b = export_bundle(_document())
    assert a.digest == b.digest
    other = export_bundle(_document(name="other-crew"))
    assert other.digest != a.digest


def test_tampered_payload_refuses_digest_mismatch() -> None:
    bundle = export_bundle(_document())
    raw = json.loads(bundle.to_json())
    raw["payload"]["seats"][0]["name"] = "mallory"
    with pytest.raises(BundleRefused) as exc:
        import_bundle(json.dumps(raw))
    assert exc.value.code == "bundle_digest_mismatch"


def test_shape_and_malformed_refusals() -> None:
    with pytest.raises(BundleRefused) as exc:
        import_bundle("not json at all")
    assert exc.value.code == "bundle_malformed"

    with pytest.raises(BundleRefused) as exc2:
        import_bundle(json.dumps({"format": 2, "kind": "nope", "payload": {}, "digest": "x"}))
    assert exc2.value.code == "bundle_shape"

    with pytest.raises(BundleRefused) as exc3:
        import_bundle(json.dumps({"format": 1, "kind": BUNDLE_KIND, "digest": "x"}))
    assert exc3.value.code == "bundle_shape"


def test_invalid_team_refuses_at_export_and_import() -> None:
    # Export validates first: a secret-bearing document never gets sealed.
    bad = _document()
    bad["seats"][0]["model"] = "sk-live-EXAMPLESECRET123"
    with pytest.raises(TeamSpecError):
        export_bundle(bad)

    # A hand-sealed bundle with an *invalid* team (digest correct for its
    # payload) still refuses at import: §9 rules re-run behind the seal.
    import hashlib

    payload = {"format": 1, "name": "bad-crew", "seats": "not-a-list"}
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    forged = {
        "format": 1, "kind": BUNDLE_KIND, "payload": payload,
        "digest": hashlib.sha256(canonical).hexdigest(),
    }
    with pytest.raises(BundleRefused) as exc:
        import_bundle(json.dumps(forged))
    assert exc.value.code == "bundle_invalid_team"
