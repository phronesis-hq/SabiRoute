"""SC-T5-01: shipped skill packs projected into seat homes.

A *skill pack* is a markdown payload shipped with the package under
``skill_packs/<id>/SKILL.md`` and declared in the FS-015 catalog
(``kind: skill``). This module is the projection half FS-015 deliberately
left unbuilt ("the catalog points; it does not ship" — here the payload
ships with us, so pointing is enough):

- :func:`load_skill_payloads` reads the payload for each catalogued
  builtin skill, keyed by the entry's ``skill_path_ref`` (e.g.
  ``skills/review-discipline``). User-catalogued skills have no shipped
  payload and are skipped — they are named in the result so the caller
  can disclose them, never silently dropped.
- :func:`project_skills` writes one file per (skill, harness) into the
  seat home at the harness-native skills directory:

  ============  ==========================================
  harness       projection
  ============  ==========================================
  claude-code   ``claude/skills/<id>/SKILL.md``
  codex         ``codex/skills/<id>/SKILL.md``
  opencode      ``opencode/skills/<id>/SKILL.md``
  anything else ``skills/<id>/SKILL.md`` (generic fallback)
  ============  ==========================================

  Every write goes through the render journal discipline (atomic write,
  sha256 before/after, undo restores prior bytes) and refuses symlink /
  escape targets via :func:`resolve_target`. Skill content is data passed
  through verbatim — never template-substituted, never executed.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .catalog import CatalogEntry, CatalogRegistry
from .render import Journal, atomic_write, resolve_target

BUILTIN_SKILL_PACK_DIR = Path(__file__).resolve().parent / "skill_packs"

#: Harness id -> seat-home-relative skills directory (FS-007 ``connect``
#: roots: ``claude/``, ``codex/``, ``opencode/``). Unknown harnesses fall
#: back to ``skills/`` at the seat-home root.
HARNESS_SKILL_DIRS: dict[str, str] = {
    "claude-code": "claude/skills",
    "codex": "codex/skills",
    "opencode": "opencode/skills",
}
_FALLBACK_DIR = "skills"
SKILL_FILE_MODE = "0644"


class SkillPackRefused(Exception):
    """A shipped skill payload was missing/unreadable. ``code`` is stable."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def skill_pack_path(pack_id: str, *, pack_dir: Path | None = None) -> Path:
    """The shipped payload path for a builtin skill id."""
    return (pack_dir or BUILTIN_SKILL_PACK_DIR) / pack_id / "SKILL.md"


def load_skill_payloads(
    catalog: CatalogRegistry, *, pack_dir: Path | None = None
) -> tuple[dict[str, bytes], tuple[str, ...]]:
    """Read shipped payloads for builtin catalog skills.

    Returns ``(payloads_by_skill_id, skipped_user_skill_ids)``. A builtin
    entry whose ``path_ref`` is not under ``skills/<id>`` or whose payload
    file is missing raises :class:`SkillPackRefused` — a shipped catalog
    promising a skill we do not carry must fail loudly at ``up``, not
    silently render a seat without it. User skills are returned in the
    skipped tuple (disclosure, not refusal): operators may catalogue
    skills SabiRoute does not ship payloads for.
    """
    payloads: dict[str, bytes] = {}
    skipped: list[str] = []
    for entry in sorted(catalog.entries.values(), key=lambda e: e.id):
        if entry.kind != "skill":
            continue
        if entry.source != "builtin":
            skipped.append(entry.id)
            continue
        expected_ref = f"skills/{entry.id}"
        if entry.skill_path_ref != expected_ref:
            raise SkillPackRefused(
                "skill_pack_ref_mismatch",
                f"builtin skill {entry.id!r} declares path_ref "
                f"{entry.skill_path_ref!r}, expected {expected_ref!r}",
            )
        path = skill_pack_path(entry.id, pack_dir=pack_dir)
        try:
            payloads[entry.id] = path.read_bytes()
        except OSError as exc:
            raise SkillPackRefused(
                "skill_pack_missing",
                f"builtin skill {entry.id!r} payload missing at {path}: {exc}",
            ) from exc
    return payloads, tuple(skipped)


def projection_relpath(harness_id: str, skill_id: str) -> str:
    """Seat-home-relative path for one skill under one harness."""
    base = HARNESS_SKILL_DIRS.get(harness_id, _FALLBACK_DIR)
    return f"{base}/{skill_id}/SKILL.md"


def project_skills(
    home: Path,
    *,
    harness_id: str,
    payloads: dict[str, bytes],
    journal: Journal,
    seat_id: str,
) -> tuple[dict[str, Any], ...]:
    """Write every payload into the seat home, journaled like render writes.

    Returns one record per written skill (skill id, relative path,
    sha256). All targets are resolved before any write, so a refused
    target leaves the home untouched by this call.
    """
    from .render import _sha256_bytes

    planned: list[tuple[str, Path, bytes]] = []
    for skill_id in sorted(payloads):
        rel = projection_relpath(harness_id, skill_id)
        target = resolve_target(home, rel)
        planned.append((skill_id, target, payloads[skill_id]))

    records: list[dict[str, Any]] = []
    for skill_id, target, data in planned:
        try:
            before_bytes: bytes | None = target.read_bytes()
        except FileNotFoundError:
            before_bytes = None
        before = journal.save_before(before_bytes) if before_bytes is not None else None
        atomic_write(target, data, SKILL_FILE_MODE)
        record = journal.record(
            {
                "seat": seat_id,
                "kind": "skill",
                "skill_id": skill_id,
                "relative_path": target.relative_to(home.resolve()).as_posix(),
                "mode": SKILL_FILE_MODE,
                "before_sha256": before,
                "after_sha256": _sha256_bytes(data),
            }
        )
        records.append(
            {
                "skill_id": skill_id,
                "relative_path": record["relative_path"],
                "sha256": record["after_sha256"],
            }
        )
    return tuple(records)


def builtin_skill_entries(catalog: CatalogRegistry) -> tuple[CatalogEntry, ...]:
    """Catalogued builtin skills, sorted by id (helper for callers/tests)."""
    return tuple(
        e
        for e in sorted(catalog.entries.values(), key=lambda x: x.id)
        if e.kind == "skill" and e.source == "builtin"
    )
