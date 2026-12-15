"""SC-T7-04: publish workflow — staged, hashed, immutable release plans.

Proof gate: workflow dry-run on a test plugin; a release cannot mutate
after publish.

- ``build_publish_plan`` on a tmp test plugin: deterministic (same
  digest twice), every payload file hashed, tag derived.
- ``publish`` stages note + plan JSON; a second publish of the same
  version refuses (immutable) and leaves bytes untouched.
- ``expected_plan_sha256`` mismatch refuses before any write.
- ``verify_published`` recomputes: intact after publish; editing a
  payload file or the note after publish is detected.
- The workflow file itself: dry-run default, plan artifact upload,
  expected-digest required gate, no-clobber gh release create.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import pytest

from sabiroute.harness.plugin import plugins_root, run_plugins_publish_command
from sabiroute.harness.plugin_publish import (
    PublishRefused,
    build_publish_plan,
    publish,
    verify_published,
)

REPO = Path(__file__).resolve().parent.parent


@pytest.fixture()
def test_plugin(tmp_path: Path) -> Path:
    root = tmp_path / "plugins"
    src = plugins_root() / "sabicrew"
    dst = root / "sabicrew"
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__"))
    return root


def test_plan_is_deterministic_and_hashed(test_plugin: Path) -> None:
    p1 = build_publish_plan("sabicrew", root=test_plugin)
    p2 = build_publish_plan("sabicrew", root=test_plugin)
    assert p1 == p2
    assert p1["plan_sha256"] == p2["plan_sha256"]
    assert p1["tag"] == "sabicrew-v0.1.0"
    digests = {f["path"]: f["sha256"] for f in p1["files"]}
    assert digests["plugin.json"] == hashlib.sha256(
        (test_plugin / "sabicrew" / "plugin.json").read_bytes()
    ).hexdigest()
    # The publish plan JSON itself is an output, never an input.
    assert not any(name.endswith(".publish.json") for name in digests)


def test_publish_stages_and_second_publish_refuses(test_plugin: Path) -> None:
    note, plan_path, plan = publish("sabicrew", root=test_plugin)
    assert note.is_file() and plan_path.is_file()
    note_before = note.read_bytes()
    plan_before = plan_path.read_bytes()
    with pytest.raises(PublishRefused, match="immutable"):
        publish("sabicrew", root=test_plugin)
    # Nothing mutated by the refused re-publish.
    assert note.read_bytes() == note_before
    assert plan_path.read_bytes() == plan_before
    assert plan["tag"] == "sabicrew-v0.1.0"


def test_expected_digest_mismatch_refuses_before_write(test_plugin: Path) -> None:
    with pytest.raises(PublishRefused, match="digest mismatch"):
        publish("sabicrew", root=test_plugin, expected_plan_sha256="0" * 64)
    folder = test_plugin / "sabicrew"
    assert not (folder / "releases" / "v0.1.0.publish.json").exists()
    # And the correct digest publishes.
    plan = build_publish_plan("sabicrew", root=test_plugin)
    note, plan_path, _ = publish(
        "sabicrew", root=test_plugin, expected_plan_sha256=plan["plan_sha256"]
    )
    assert plan_path.is_file()


def test_verify_detects_post_publish_mutation(test_plugin: Path) -> None:
    publish("sabicrew", root=test_plugin)
    assert verify_published("sabicrew", root=test_plugin) == []
    # Mutate a payload file -> drift detected.
    payload = test_plugin / "sabicrew" / "plugin.json"
    original = payload.read_text(encoding="utf-8")
    payload.write_text(original.replace("0.1.0", "0.1.1"), encoding="utf-8")
    defects = verify_published("sabicrew", root=test_plugin)
    assert defects, "expected drift defects"


def test_verify_missing_plan_reported(test_plugin: Path) -> None:
    defects = verify_published("sabicrew", root=test_plugin)
    assert defects and "missing" in defects[0]


def test_command_dry_run_write_verify(
    test_plugin: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    import sabiroute.harness.plugin as plugin_mod

    monkeypatch.setattr(plugin_mod, "plugins_root", lambda: test_plugin)
    # publish() reads plugins_root via its own import binding - patch there too.
    import sabiroute.harness.plugin_publish as pub_mod

    monkeypatch.setattr(pub_mod, "plugins_root", lambda: test_plugin)
    assert run_plugins_publish_command(["sabicrew"]) == 0
    out = capsys.readouterr()
    assert "dry-run publish plan for sabicrew-v0.1.0" in out.out
    assert "plan_sha256" in out.out
    assert run_plugins_publish_command(["sabicrew", "--write"]) == 0
    capsys.readouterr()
    assert run_plugins_publish_command(["sabicrew", "--write"]) == 2
    capsys.readouterr()
    assert run_plugins_publish_command(["sabicrew", "--verify"]) == 0
    out = capsys.readouterr()
    assert "intact" in out.out
    assert run_plugins_publish_command(["--bogus"]) == 2
    assert run_plugins_publish_command([]) == 2


def test_workflow_file_guards() -> None:
    yml = (REPO / ".github" / "workflows" / "plugin-publish.yml").read_text(encoding="utf-8")
    assert "workflow_dispatch" in yml
    # Dry-run is the default input value.
    assert "default: true" in yml
    # A real publish requires the reviewed digest.
    assert "expected_plan_sha256 is required" in yml
    # Never clobbers an existing GitHub release (the word may appear
    # in comments explaining the refusal, never as a flag).
    assert "gh release create" in yml
    assert " --clobber" not in yml.replace("never --clobber", "")
    # Plan artifact is uploaded for review.
    assert "upload-artifact" in yml


def _add_record(root: Path, completed: bool, *, malformed: bool = False) -> None:
    records = root / "sabicrew" / "conformance-records" / "demo"
    records.mkdir(parents=True)
    doc = {"bogus": True} if malformed else {
        "format": 1,
        "manifest_id": "demo",
        "manifest_sha256": "a" * 64,
        "harness": "claude-code",
        "harness_version": "2.1.347",
        "protocols_tested": ["anthropic_messages"],
        "completed": completed,
        "ran_at": "2026-12-15T00:00:00Z",
        "runner": "sabiroute-conformance/1",
        "evidence_sha256": "b" * 64,
    }
    (records / ("c" * 64 + ".json")).write_text(json.dumps(doc), encoding="utf-8")


def test_pl5_t5_03_nonconforming_plugin_refused_at_intake(test_plugin: Path) -> None:
    """PL5-T5-03: incomplete conformance record cannot enter the listing."""
    _add_record(test_plugin, completed=False)
    with pytest.raises(PublishRefused, match="conformance intake gate"):
        build_publish_plan("sabicrew", root=test_plugin)


def test_pl5_t5_03_conforming_plugin_passes_intake(test_plugin: Path) -> None:
    _add_record(test_plugin, completed=True)
    plan = build_publish_plan("sabicrew", root=test_plugin)
    assert plan["tag"] == "sabicrew-v0.1.0"


def test_pl5_t5_03_malformed_record_refused_at_intake(test_plugin: Path) -> None:
    _add_record(test_plugin, completed=True, malformed=True)
    with pytest.raises(PublishRefused, match="conformance intake gate"):
        build_publish_plan("sabicrew", root=test_plugin)
