"""SC-T5-01: shipped skill packs projected into seat homes per harness.

Proof gate: seat home contains projected skills; harness smoke test.
Covers the builtin catalog (shipped packs), per-harness directory
projection, journal/undo behaviour, user-skill disclosure, and the
no-catalog default (byte-identical prior behaviour).
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from fs008_support import MODEL, Harness, make_harness, up_default

from sabiroute.harness.catalog import CatalogRegistry, load_catalog
from sabiroute.harness.loader import SPEC_EXAMPLES_DIR, load_manifest
from sabiroute.harness.render import Journal
from sabiroute.harness.skill_packs import (
    HARNESS_SKILL_DIRS,
    SkillPackRefused,
    builtin_skill_entries,
    load_skill_payloads,
    projection_relpath,
    skill_pack_path,
)
from sabiroute.harness.supervisor import DaemonOptions, SupervisorDaemon

BUILTIN_IDS = (
    "evidence-first",
    "review-discipline",
    "sabiroute-compression-benchmark",
    "sabiroute-context-optimizer",
    "sabiroute-mcp-optimizer",
    "safe-change",
)


def _load_builtin_catalog() -> CatalogRegistry:
    return load_catalog()


def _manifest(harness_id: str):
    return load_manifest(SPEC_EXAMPLES_DIR / f"{harness_id}.harness.yaml").manifest


def _harness_with_catalog(tmp_path: Path) -> Harness:
    h = make_harness(tmp_path)
    # Rebuild the daemon with the builtin catalog wired, mirroring how
    # seat_cli wires catalog_from_config into DaemonOptions.
    opts = h.daemon.options
    h.daemon = SupervisorDaemon(
        DaemonOptions(
            project=opts.project,
            project_dir=opts.project_dir,
            state_dir=opts.state_dir,
            settings=opts.settings,
            service=opts.service,
            telemetry_store=opts.telemetry_store,
            spawner=opts.spawner,
            clock=opts.clock,
            catalog=load_catalog(),
        )
    )
    return h


def test_builtin_catalog_ships_shipped_skill_packs():
    catalog = _load_builtin_catalog()
    assert catalog.rejected == []
    entries = builtin_skill_entries(catalog)
    assert tuple(e.id for e in entries) == BUILTIN_IDS
    for entry in entries:
        assert entry.skill_path_ref == f"skills/{entry.id}"
        assert entry.skill_format == "markdown"
        payload_path = skill_pack_path(entry.id)
        assert payload_path.is_file()
        body = payload_path.read_text(encoding="utf-8")
        assert f"name: {entry.id}" in body
        assert body.startswith("---\nname:")


def test_load_payloads_builtin_only_no_skips():
    payloads, skipped = load_skill_payloads(_load_builtin_catalog())
    assert tuple(sorted(payloads)) == BUILTIN_IDS
    assert skipped == ()
    for skill_id, data in payloads.items():
        assert data == skill_pack_path(skill_id).read_bytes()
        assert hashlib.sha256(data).hexdigest()


def test_projection_relpath_per_harness():
    assert projection_relpath("claude-code", "x") == "claude/skills/x/SKILL.md"
    assert projection_relpath("codex", "x") == "codex/skills/x/SKILL.md"
    assert projection_relpath("opencode", "x") == "opencode/skills/x/SKILL.md"
    assert projection_relpath("unknown-harness", "x") == "skills/x/SKILL.md"
    assert HARNESS_SKILL_DIRS["claude-code"] == "claude/skills"


def test_up_projects_skills_into_opencode_home(tmp_path):
    h = _harness_with_catalog(tmp_path)
    row = up_default(h, "dev")
    home = Path(row.seat_home)
    for skill_id in BUILTIN_IDS:
        projected = home / "opencode" / "skills" / skill_id / "SKILL.md"
        assert projected.is_file(), projected
        assert projected.read_bytes() == skill_pack_path(skill_id).read_bytes()
    kinds = [e.get("kind") for e in h.daemon.store.events("dev")]
    assert "seat.skills_projected" in kinds


def test_up_no_catalog_projects_nothing(tmp_path):
    """Default (catalog=None) is prior behaviour: no skills dirs at all."""
    h = make_harness(tmp_path)
    row = up_default(h, "dev")
    home = Path(row.seat_home)
    assert not (home / "opencode" / "skills").exists()
    assert not (home / "skills").exists()


@pytest.mark.parametrize(
    "harness_id,top",
    [("claude-code", "claude"), ("codex", "codex"), ("opencode", "opencode")],
)
def test_up_projects_per_harness_dir(tmp_path, harness_id, top):
    h = _harness_with_catalog(tmp_path)
    row = h.daemon.up(
        name="dev",
        manifest=_manifest(harness_id),
        virtual_model=MODEL,
        known_models=frozenset({MODEL}),
    )
    home = Path(row.seat_home)
    for skill_id in BUILTIN_IDS:
        assert (home / top / "skills" / skill_id / "SKILL.md").is_file()


def test_skill_writes_are_journaled_and_undoable(tmp_path):
    h = _harness_with_catalog(tmp_path)
    row = up_default(h, "dev")
    home = Path(row.seat_home)
    journal = Journal(h.daemon._journal_dir / f"{row.seat_id}.jsonl")
    entries = list(journal.records())
    skill_entries = [e for e in entries if e.get("kind") == "skill"]
    assert {e["skill_id"] for e in skill_entries} == set(BUILTIN_IDS)
    for entry in skill_entries:
        assert entry["before_sha256"] is None
        assert entry["after_sha256"] == hashlib.sha256(
            (home / entry["relative_path"]).read_bytes()
        ).hexdigest()
    for _ in range(len(skill_entries)):
        journal.undo_last(home)
    for skill_id in BUILTIN_IDS:
        assert not (home / "opencode" / "skills" / skill_id / "SKILL.md").exists()


def test_missing_payload_refuses_up_and_revokes(tmp_path):
    h = make_harness(tmp_path)
    opts = h.daemon.options
    h.daemon = SupervisorDaemon(
        DaemonOptions(
            project=opts.project,
            project_dir=opts.project_dir,
            state_dir=opts.state_dir,
            settings=opts.settings,
            service=opts.service,
            telemetry_store=opts.telemetry_store,
            spawner=opts.spawner,
            clock=opts.clock,
            catalog=load_catalog(),
            skill_pack_dir=tmp_path / "empty-packs",
        )
    )
    with pytest.raises(Exception) as excinfo:
        up_default(h, "dev")
    assert excinfo.value.code == "skill_pack_missing"
    assert h.issuer.revoked  # key rolled back, seat not left half-up


def test_user_skill_disclosed_not_projected(tmp_path):
    user_catalog = tmp_path / "user.catalog.yaml"
    user_catalog.write_text(
        "format: 1\nid: my-skill\nkind: skill\nname: Mine\n"
        "maintainer: Me\nskill:\n  path_ref: skills/my-skill\n"
        "  format: markdown\n",
        encoding="utf-8",
    )
    catalog = load_catalog([user_catalog], builtin_dir=tmp_path / "no-builtin")
    payloads, skipped = load_skill_payloads(catalog)
    assert payloads == {}
    assert skipped == ("my-skill",)


def test_payload_missing_raises_typed_refusal(tmp_path):
    with pytest.raises(SkillPackRefused) as excinfo:
        load_skill_payloads(_load_builtin_catalog(), pack_dir=tmp_path / "gone")
    assert excinfo.value.code == "skill_pack_missing"
