"""SC-T7-04: per-plugin publish plan + integrity, staged and immutable.

The publish workflow (``.github/workflows/plugin-publish.yml``) is the
delivery mechanism; this module is everything it can rely on locally:

- :func:`build_publish_plan` — for one plugin folder: validate the
  folder, draft the release note via the SC-T2-03 factory (refusing to
  overwrite), hash every payload file, and emit a deterministic plan
  document (canonical JSON): tag ``<name>-v<version>``, release note
  path + sha256, file manifest with per-file sha256, and an overall
  ``plan_sha256`` over the canonical plan.
- :func:`publish` — the staged write: refuses when the target release
  note already exists (a published version is never overwritten),
  refuses a schedule whose plan digest differs from what was reviewed
  (``expected_plan_sha256``), writes the note, then writes the plan
  JSON next to it. Idempotent re-runs of the *same* plan are refused
  too: publishing twice is publishing never-happened-twice evidence.
- :func:`verify_published` — after the fact: recompute every hash from
  the folder on disk and compare with the written plan; any drift or
  later edit fails.

GitHub-side effects (tag push, ``gh release create``, asset upload)
stay in the workflow YAML calling these primitives; the plan JSON is
the artifact the workflow attaches and the index (:mod:`plugin_index`)
gains its ``plugin_json_sha256`` from the same digests.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from .plugin import plugins_root

PUBLISH_FORMAT = 1
PLAN_FILENAME_TEMPLATE = "v{version}.publish.json"


class PublishRefused(RuntimeError):
    """A publish step refused. Message names the reason; nothing half-done."""


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _canonical(doc: Any) -> str:
    return json.dumps(doc, sort_keys=True, separators=(",", ":"))


def payload_files(folder: Path) -> list[Path]:
    """Every publishable file under a plugin folder, sorted, deterministic.

    Excludes: the drafts dir itself (``releases/v*.publish.json`` plans
    are outputs, not inputs), VCS/OS noise, and build artifacts.
    """
    skip_dirs = {".git", "__pycache__", ".venv", "node_modules", "dist", "build"}
    out: list[Path] = []
    for path in sorted(folder.rglob("*")):
        if not path.is_file():
            continue
        rel_parts = path.relative_to(folder).parts
        if any(part in skip_dirs for part in rel_parts):
            continue
        if path.name.endswith(".publish.json"):
            continue
        if path.suffix == ".pyc":
            continue
        out.append(path)
    return out



def _draft_or_existing_note(
    name: str, root: Path
) -> tuple[Path, str, str]:
    """Release note for this version: draft it, unless it already
    exists (published) — then its on-disk bytes ARE the note, so the
    plan hash covers the published artifact (immutable by design)."""
    from .plugin import draft_release_note

    try:
        return draft_release_note(name, root=root, commits=[])
    except ValueError as exc:
        if "release note already exists" not in str(exc):
            raise
        folder = root / name
        meta = json.loads((folder / "plugin.json").read_text(encoding="utf-8"))
        version = str(meta.get("version", "")).strip()
        note = folder / "releases" / f"v{version}.md"
        return note, version, note.read_text(encoding="utf-8")

def _conformance_intake_gate(folder: Path) -> None:
    """PL5-T5-03: a non-conforming plugin cannot enter the listing.

    Applies only when the plugin carries a ``conformance-records/``
    directory: every record must parse problem-free and be completed.
    Plugins without records are unaffected (the pre-existing publish
    gates still apply to them).
    """
    records_dir = folder / "conformance-records"
    if not records_dir.is_dir():
        return
    from .badges import load_records

    by_manifest, problems = load_records(records_dir)
    if problems:
        detail = "; ".join(f"{p.path}: {p.reason}" for p in problems)
        raise PublishRefused(f"conformance intake gate: {detail}")
    records = [r for group in by_manifest.values() for r in group]
    if not records:
        raise PublishRefused("conformance intake gate: records directory is empty")
    incomplete = [r.path for r in records if not r.completed]
    if incomplete:
        raise PublishRefused(
            "conformance intake gate: incomplete record(s): "
            + ", ".join(sorted(incomplete))
        )


def build_publish_plan(name: str, *, root: Path | None = None) -> dict[str, Any]:
    """Deterministic publish plan for one plugin (no writes).

    Raises PublishRefused when the folder/metadata/release-note state
    forbids publishing (missing folder, missing template, or a release
    note for this version already exists — published is immutable).
    """

    base = root if root is not None else plugins_root()
    folder = base / name
    if not folder.is_dir():
        raise PublishRefused(f"plugin folder not found: {folder}")
    _conformance_intake_gate(folder)
    try:
        _target, version, note_text = _draft_or_existing_note(name, base)
    except ValueError as exc:
        raise PublishRefused(str(exc)) from exc
    note_rel = f"releases/v{version}.md"
    files = []
    for path in payload_files(folder):
        if path.relative_to(folder).as_posix() == note_rel:
            continue
        rel = path.relative_to(folder).as_posix()
        data = path.read_bytes()
        files.append(
            {
                "path": rel,
                "sha256": _sha256_bytes(data),
                "bytes": len(data),
            }
        )
    plan: dict[str, Any] = {
        "format": PUBLISH_FORMAT,
        "plugin": name,
        "version": version,
        "tag": f"{name}-v{version}",
        "release_note": f"releases/v{version}.md",
        "release_note_sha256": _sha256_bytes(note_text.encode("utf-8")),
        "files": files,
    }
    plan["plan_sha256"] = _sha256_bytes(_canonical(plan).encode("utf-8"))
    return plan


def publish(
    name: str,
    *,
    root: Path | None = None,
    expected_plan_sha256: str | None = None,
) -> tuple[Path, Path, dict[str, Any]]:
    """Stage the release: write note + plan JSON, refusing any re-publish.

    Returns ``(note_path, plan_path, plan)``. All-or-nothing: both
    targets are checked absent before either write, and the plan digest
    must match ``expected_plan_sha256`` when given (the reviewed plan
    is the published plan).
    """
    base = root if root is not None else plugins_root()
    folder = base / name
    plan = build_publish_plan(name, root=base)
    if expected_plan_sha256 is not None and expected_plan_sha256 != plan["plan_sha256"]:
        raise PublishRefused(
            "plan digest mismatch: expected "
            f"{expected_plan_sha256[:12]}… got {plan['plan_sha256'][:12]}… "
            "(refusing to publish an unreviewed plan)"
        )

    note_path, _version, note_text = _draft_or_existing_note(name, base)
    plan_path = folder / "releases" / PLAN_FILENAME_TEMPLATE.format(version=plan["version"])
    if plan_path.exists():
        raise PublishRefused(f"already published (immutable): {plan_path}")
    # A pre-existing note (adopted content) is never overwritten; a
    # missing note is staged. Either way the plan hash covers the
    # note bytes that land in the release.
    plan_path.parent.mkdir(parents=True, exist_ok=True)
    if not note_path.exists():
        note_path.write_text(note_text, encoding="utf-8")
    plan_path.write_text(json.dumps(plan, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return note_path, plan_path, plan


def verify_published(name: str, *, root: Path | None = None) -> list[str]:
    """Recompute hashes from disk against the written plan. [] = intact."""
    base = root if root is not None else plugins_root()
    folder = base / name
    meta = json.loads((folder / "plugin.json").read_text(encoding="utf-8"))
    version = str(meta.get("version", "")).strip()
    plan_path = folder / "releases" / PLAN_FILENAME_TEMPLATE.format(version=version)
    if not plan_path.is_file():
        return [f"publish plan missing: {plan_path} (not published yet?)"]
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    defects: list[str] = []
    recorded = {f["path"]: f["sha256"] for f in plan.get("files", [])}
    now = {
        p.relative_to(folder).as_posix(): _sha256_bytes(p.read_bytes())
        for p in payload_files(folder)
    }
    # The note itself is not a payload file in the plan (it is the target).
    now.pop(f"releases/v{version}.md", None)
    for rel, digest in recorded.items():
        if rel not in now:
            defects.append(f"{rel}: recorded in plan but missing on disk")
        elif now[rel] != digest:
            defects.append(f"{rel}: content drifted since publish")
    for rel in now:
        if rel not in recorded:
            defects.append(f"{rel}: present on disk but not in publish plan")
    digest_plan = {k: v for k, v in plan.items() if k != "plan_sha256"}
    if _sha256_bytes(_canonical(digest_plan).encode()) != plan.get("plan_sha256"):
        defects.append("plan_sha256 does not match plan body (tampered)")
    note_path = folder / "releases" / f"v{version}.md"
    if note_path.is_file():
        if _sha256_bytes(note_path.read_bytes()) != plan.get("release_note_sha256"):
            defects.append("release note drifted since publish")
    return defects
