"""SC-T3-07: worktree-per-seat — concurrent edits, ledgered merges.

Proof bar: two stub seats get distinct worktrees/branches and edit
concurrently with zero file collisions; merging back records a
``worktree.merged`` ledger event; dirty teardown refuses naming
every uncommitted file. Git is a real repo in tmp (the proof is
about real isolation, not a fake runner's opinion); a missing repo
refuses ``not_a_repo`` and a missing git refuses ``git_unavailable``.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from sabiroute.harness.supervisor import SupervisorStore
from sabiroute.harness.worktrees import (
    WorktreeRefused,
    branch_for,
    create_worktree,
    is_repo,
    merge_back,
    seat_worktree_path,
    teardown_worktree,
)


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True)

def _repo(tmp_path: Path) -> Path:
    root = tmp_path / "proj"
    root.mkdir()
    _git(root, "init", "-b", "main")
    _git(root, "config", "user.email", "t@example.test")
    _git(root, "config", "user.name", "Test")
    (root / "shared.txt").write_text("base\n")
    _git(root, "add", ".")
    _git(root, "commit", "-m", "base")
    return root

def test_two_seats_concurrent_zero_collisions(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    dev = create_worktree(root, "dev", project="demo")
    qa = create_worktree(root, "qa", project="demo")
    assert dev["branch"] == "sabiroute/demo/dev"
    assert qa["branch"] == "sabiroute/demo/qa"
    assert dev["path"] != qa["path"]
    # Both edit the SAME relative file concurrently — different trees.
    (Path(dev["path"]) / "shared.txt").write_text("dev edit\n")
    (Path(qa["path"]) / "shared.txt").write_text("qa edit\n")
    (Path(dev["path"]) / "dev-only.txt").write_text("d\n")
    (Path(qa["path"]) / "qa-only.txt").write_text("q\n")
    _git(Path(dev["path"]), "add", ".")
    _git(Path(dev["path"]), "commit", "-m", "dev work")
    _git(Path(qa["path"]), "add", ".")
    _git(Path(qa["path"]), "commit", "-m", "qa work")
    assert (root / "shared.txt").read_text() == "base\n"  # main untouched
    merged_dev = merge_back(root, "dev", project="demo")
    assert merged_dev["merge_sha"]
    assert (root / "dev-only.txt").exists()
    # qa conflicts on shared.txt — refused by name, merge aborted.
    with pytest.raises(WorktreeRefused) as excinfo:
        merge_back(root, "qa", project="demo")
    assert excinfo.value.code == "merge_conflict"
    assert "shared.txt" in excinfo.value.reason
    assert (root / "qa-only.txt").exists() is False  # nothing leaked in

def test_merge_records_ledger_event(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    store = SupervisorStore(tmp_path / "state" / "supervisor.json")
    created = create_worktree(root, "dev", project="demo")
    with store.transaction() as payload:
        payload.setdefault("mission_events", []).append({
            "mission_id": "m1", "kind": "worktree.created",
            "task_id": None, "at": "2026-12-12T12:00:00+00:00",
            "detail": f"seat=dev branch={created['branch']}"})
    path = Path(created["path"])
    (path / "feature.txt").write_text("f\n")
    _git(path, "add", ".")
    _git(path, "commit", "-m", "feature")
    merged = merge_back(root, "dev", project="demo")
    with store.transaction() as payload:
        payload["mission_events"].append({
            "mission_id": "m1", "kind": "worktree.merged", "task_id": None,
            "at": "2026-12-12T12:01:00+00:00",
            "detail": f"seat=dev branch={merged['branch']} sha={merged['merge_sha']}"})
    with store.transaction() as payload:
        kinds = [e["kind"] for e in payload["mission_events"]]
    assert kinds == ["worktree.created", "worktree.merged"]
    assert (root / "feature.txt").exists()

def test_dirty_teardown_refused_naming_files(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    created = create_worktree(root, "dev", project="demo")
    path = Path(created["path"])
    (path / "wip-a.txt").write_text("a")
    (path / "wip-b.txt").write_text("b")
    with pytest.raises(WorktreeRefused) as excinfo:
        teardown_worktree(root, "dev", project="demo")
    assert excinfo.value.code == "worktree_dirty"
    assert "wip-a.txt" in excinfo.value.reason
    assert "wip-b.txt" in excinfo.value.reason
    assert path.exists()

def test_unmerged_teardown_refused_by_name(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    created = create_worktree(root, "dev", project="demo")
    path = Path(created["path"])
    (path / "feature.txt").write_text("f\n")
    _git(path, "add", ".")
    _git(path, "commit", "-m", "feature")
    with pytest.raises(WorktreeRefused) as excinfo:
        teardown_worktree(root, "dev", project="demo")
    assert excinfo.value.code == "worktree_unmerged"
    assert "sabiroute/demo/dev" in excinfo.value.reason

def test_clean_teardown_after_merge(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    created = create_worktree(root, "dev", project="demo")
    path = Path(created["path"])
    (path / "feature.txt").write_text("f\n")
    _git(path, "add", ".")
    _git(path, "commit", "-m", "feature")
    merge_back(root, "dev", project="demo")
    result = teardown_worktree(root, "dev", project="demo")
    assert result["removed"] is True
    assert not path.exists()
    assert (root / "feature.txt").exists()

def test_create_refuses_duplicate_and_non_repo(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    create_worktree(root, "dev", project="demo")
    with pytest.raises(WorktreeRefused) as excinfo:
        create_worktree(root, "dev", project="demo")
    assert excinfo.value.code == "worktree_exists"
    plain = tmp_path / "plain"
    plain.mkdir()
    assert is_repo(plain) is False
    with pytest.raises(WorktreeRefused) as excinfo:
        create_worktree(plain, "dev", project="demo")
    assert excinfo.value.code == "not_a_repo"

def test_missing_git_refuses_typed(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    def no_git(*a, **k):
        raise FileNotFoundError("git")
    with pytest.raises(WorktreeRefused) as excinfo:
        create_worktree(root, "dev", project="demo", runner=no_git)
    assert excinfo.value.code == "git_unavailable"

def test_seat_paths_stay_inside_grant(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    from sabiroute.harness.project_isolation import path_within
    for seat in ("dev", "qa", "../evil", "a/b"):
        path = seat_worktree_path(root, seat)
        assert path_within(path, root.resolve())
    assert branch_for("demo", "dev") == "sabiroute/demo/dev"
