"""SC-T3-03: OpenRig interop both ways, conformance round-trip fixtures.

Export: a parsed TeamSpec becomes (a) an OpenRig rig-spec subset document
{name,harness,model} and (b) one community-harness preset per seat. Import:
a rig-spec subset becomes a validated TeamSpec through the same section-9
rules as a hand-written sabicrew.yaml. Round trip of the subset is lossless;
team-only fields are disclosed via rig_spec_dropped_fields, never smuggled.
"""

from __future__ import annotations

import pytest
import yaml

from sabiroute.harness.openrig import (
    OpenRigError,
    presets_from_team,
    read_rig_spec,
    render_preset,
    rig_spec_dropped_fields,
    rig_spec_from_team,
    team_spec_from_rig,
)
from sabiroute.harness.team import parse_team_spec

DOC = {
    "format": 1,
    "name": "crew",
    "project": "crew",
    "restart_policy": "none",
    "seats": [
        {"name": "alpha", "harness": "claude", "model": "m1"},
        {"name": "beta", "harness": "codex", "model": "m2"},
    ],
}


def test_export_to_rig_spec_subset_shape() -> None:
    spec = parse_team_spec(DOC)
    rig = rig_spec_from_team(spec)
    assert rig == {
        "format": 1,
        "name": "crew",
        "seats": [
            {"name": "alpha", "harness": "claude", "model": "m1"},
            {"name": "beta", "harness": "codex", "model": "m2"},
        ],
    }
    assert rig_spec_dropped_fields(spec) == ()


def test_round_trip_subset_is_lossless() -> None:
    spec = parse_team_spec(DOC)
    back = team_spec_from_rig(
        rig_spec_from_team(spec), known_harnesses=("claude", "codex")
    )
    assert back.name == spec.name == "crew"
    assert [(s.name, s.harness, s.model) for s in back.seats] == [
        (s.name, s.harness, s.model) for s in spec.seats
    ]


def test_round_trip_discloses_team_only_fields() -> None:
    doc = {
        **DOC,
        "seats": [
            {
                "name": "alpha",
                "harness": "claude",
                "model": "m1",
                "budget": {"usd": "2.50"},
                "permissions": "edit",
                "guidance": "be terse",
                "status": "local",
                "untested": True,
            }
        ],
    }
    spec = parse_team_spec(doc)
    dropped = rig_spec_dropped_fields(spec)
    assert "seats.alpha.budget_usd" in dropped
    assert "seats.alpha.guidance" in dropped
    assert "seats.alpha.status" in dropped
    assert "seats.alpha.untested" in dropped
    # and the round trip honestly loses exactly those, nothing more
    back = team_spec_from_rig(rig_spec_from_team(spec))
    assert back.seats[0].budget_usd is None
    assert back.seats[0].guidance is None


def test_presets_from_team_one_per_seat_bare_argv() -> None:
    spec = parse_team_spec(DOC)
    exports = presets_from_team(spec)
    assert [e.seat for e in exports] == ["alpha", "beta"]
    for e in exports:
        assert yaml.safe_load(render_preset(e)) == e.document
        assert e.document["command"] == f"sabiroute seat exec {e.seat}"
        assert "model" not in e.document  # OpenRig does not place models


def test_import_unknown_harness_becomes_local_status() -> None:
    spec = team_spec_from_rig(DOC and {
        "format": 1, "name": "crew",
        "seats": [{"name": "a", "harness": "mystery", "model": "m"}],
    })
    assert spec.seats[0].status == "local"


def test_import_refusals_keep_openrig_codes() -> None:
    with pytest.raises(OpenRigError) as ei:
        team_spec_from_rig({"format": 1, "name": "x", "seats": []})
    assert ei.value.code == "openrig_empty_rig"
    # section-9 rules still bite on the imported side (secret-shaped model)
    from sabiroute.harness.team import TeamSpecError

    with pytest.raises(TeamSpecError):
        team_spec_from_rig({
            "format": 1, "name": "x",
            "seats": [{"name": "a", "harness": "claude",
                       "model": "sk-live-EXAMPLESECRET123"}],
        })


def test_read_rig_spec_agrees_with_bridge() -> None:
    rig = rig_spec_from_team(parse_team_spec(DOC))
    imp = read_rig_spec(rig, known_harnesses=("claude", "codex"))
    assert [s.name for s in imp.seats] == ["alpha", "beta"]
    assert imp.ignored == ()
