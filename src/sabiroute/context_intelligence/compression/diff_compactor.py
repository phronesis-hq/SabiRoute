"""Diff-aware summarizer (spec §6.4, §9 SCIE-04).

This is the one **reversible-lossy** optimizer of the set: it needs a
recovery object (``recovery_ref``) before it may return a summary, because
hunks are replaced by a labelled per-file summary that *cannot* be turned
back into the patch from the summary alone.

Non-negotiable rules:

* File paths, rename metadata and hunk headers with line numbers are
  preserved verbatim in the header block.
* A summary is **always labelled** ``[diff summary ... not an exact diff]``:
  the output never masquerades as the original diff.
* Small diffs are returned unchanged (the base class refuses expansion).
* Without a ``recovery_ref`` the optimizer returns the original input.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from ..contracts import LossClass, OptimizationContext
from .base import DeterministicOptimizer, InvalidTransform, TransformOutcome

_DIFF_HEADER = re.compile(r"^diff --git a/(?P<a>.+?) b/(?P<b>.+?)$")
_RENAME_FROM = re.compile(r"^rename from (.+)$")
_RENAME_TO = re.compile(r"^rename to (.+)$")
_OLD_FILE = re.compile(r"^--- (?:a/)?(.+?)(?:\t.*)?$")
_NEW_FILE = re.compile(r"^\+\+\+ (?:b/)?(.+?)(?:\t.*)?$")
_HUNK = re.compile(
    r"^@@ -(?P<old>\d+)(?:,(?P<oldc>\d+))? \+(?P<new>\d+)(?:,(?P<newc>\d+))? @@(?P<rest>.*)$"
)
_OLD_MODE = re.compile(r"^old mode \d+")
_NEW_MODE = re.compile(r"^new mode \d+")
_NEW_DELETED = re.compile(r"^deleted file mode \d+")
_NEW_CREATED = re.compile(r"^new file mode \d+")


@dataclass
class _FileSummary:
    path: str
    old_path: str | None = None
    additions: int = 0
    deletions: int = 0
    hunks: list[str] = field(default_factory=list)
    meta: list[str] = field(default_factory=list)
    binary: bool = False


class DiffCompactor(DeterministicOptimizer):
    name = "diffs"
    version = "1.0.0"
    loss_class = LossClass.REVERSIBLE_LOSSY
    content_types = frozenset({"diff"})
    recovery_compatibility_version = "1.0.0"

    def __init__(
        self,
        *,
        preserve_hunks: bool = True,
        preserve_file_paths: bool = True,
        preserve_line_numbers: bool = True,
    ) -> None:
        if not (preserve_hunks and preserve_file_paths and preserve_line_numbers):
            raise ValueError(
                "diff compactor always preserves hunks, file paths and line numbers"
            )

    def _transform(
        self,
        context: OptimizationContext,
        text: str,
        *,
        over_budget: Any,
    ) -> TransformOutcome:
        files = _parse(text)
        if not files:
            raise InvalidTransform("no_diff_files", "input is not a diff")
        lines: list[str] = [
            f"[diff summary: {len(files)} file(s); exact hunks omitted; "
            f"not an exact diff; recovery_ref required for the original]"
        ]
        total_add = 0
        total_del = 0
        total_hunks = 0
        for item in files:
            if over_budget():
                raise TimeoutError("budget")
            rename = (
                f" (renamed from {item.old_path})" if item.old_path else ""
            )
            hunks_n = len(item.hunks)
            total_add += item.additions
            total_del += item.deletions
            total_hunks += hunks_n
            label = (
                "binary file"
                if item.binary
                else f"+{item.additions} -{item.deletions} lines"
            )
            lines.append(f"{item.path}{rename}: {label}; {hunks_n} hunk(s)")
            for meta in item.meta:
                lines.append(f"  {meta}")
            for hunk in item.hunks:
                lines.append(f"  {hunk}")
        lines.append(
            f"[diff summary end: {total_hunks} hunk(s), +{total_add} -{total_del} lines; "
            f"exact diff is available only through the recovery object]"
        )
        return TransformOutcome(
            text="\n".join(lines) + ("\n" if text.endswith("\n") else ""),
            facts=(
                ("files", len(files)),
                ("hunks", total_hunks),
                ("lines_added", total_add),
                ("lines_removed", total_del),
            ),
            notes=("reversible_lossy", "summarised"),
            metadata={
                "labelled_summary": True,
                "paths": [item.path for item in files],
                "hunk_headers": [hunk for item in files for hunk in item.hunks],
            },
        )

    def _validate(self, original: str, transformed: str) -> None:
        # The summary must be labelled and every path / hunk header must
        # survive. A summary that does not say it is one is invalid.
        first = transformed.splitlines()[0] if transformed.splitlines() else ""
        if "diff summary" not in first or "not an exact diff" not in first:
            raise InvalidTransform("unlabelled_summary", "summary is not labelled")
        files = _parse(original)
        for item in files:
            if item.path not in transformed:
                raise InvalidTransform("path_lost", "file path dropped")
            if item.old_path and item.old_path not in transformed:
                raise InvalidTransform("rename_lost", "rename metadata dropped")
            for hunk in item.hunks:
                if hunk not in transformed:
                    raise InvalidTransform("hunk_header_lost", "hunk header dropped")
        if len(transformed.splitlines()) >= len(original.splitlines()):
            raise InvalidTransform("not_reduced", "summary is not shorter")


def _parse(text: str) -> list[_FileSummary]:
    """Parse git and bare unified diffs into per-file summaries.

    Hunk bodies are consumed by the line counts in their ``@@ -a,b +c,d @@``
    header, so body lines whose content begins with ``++`` or ``--``
    (rendered ``+++ ...`` / ``--- ...``) are counted as added/deleted lines
    rather than mistaken for file headers. A bare unified diff (no
    ``diff --git``) starts a new file on every ``--- `` header that appears
    outside a hunk body.
    """

    files: list[_FileSummary] = []
    current: _FileSummary | None = None
    lines = text.splitlines()
    total = len(lines)
    index = 0
    old_left = 0
    new_left = 0
    # True after a ``diff --git`` header until its ``--- `` pair line is seen.
    await_pair = False
    preamble = (
        "index ",
        "similarity index",
        "dissimilarity index",
        "old mode ",
        "new mode ",
        "rename from ",
        "rename to ",
        "deleted file mode ",
        "new file mode ",
    )

    while index < total:
        line = lines[index]
        index += 1

        # Inside a hunk body: classify by first character until the
        # header's old/new line counts are exhausted.
        if old_left > 0 or new_left > 0:
            if line.startswith("\\"):
                continue
            if line.startswith("+"):
                new_left -= 1
                if current is not None:
                    current.additions += 1
                continue
            if line.startswith("-"):
                old_left -= 1
                if current is not None:
                    current.deletions += 1
                continue
            if line.startswith(" ") or line == "":
                old_left -= 1
                new_left -= 1
                continue
            # Unexpected line inside a hunk: close the hunk and re-read
            # this line in header/meta context.
            old_left = 0
            new_left = 0
            index -= 1
            continue

        header = _DIFF_HEADER.match(line)
        if header:
            current = _FileSummary(path=header.group("b"))
            files.append(current)
            await_pair = True
            continue
        hunk = _HUNK.match(line)
        if hunk and current is not None:
            current.hunks.append(line)
            old_left = int(hunk.group("oldc")) if hunk.group("oldc") is not None else 1
            new_left = int(hunk.group("newc")) if hunk.group("newc") is not None else 1
            await_pair = False
            continue
        old = _OLD_FILE.match(line) if line.startswith("--- ") else None
        if old is not None:
            if await_pair and current is not None:
                # The ---/+++ pair of the git-started file; the path from
                # diff --git is canonical.
                await_pair = False
                continue
            path = old.group(1)
            current = _FileSummary(path="" if path == "/dev/null" else path)
            files.append(current)
            continue
        new = _NEW_FILE.match(line) if line.startswith("+++ ") else None
        if new is not None:
            if current is not None and not current.path:
                current.path = new.group(1)
            continue
        if current is None:
            continue
        if await_pair and not line.startswith(preamble):
            await_pair = False
        if line.startswith("rename from "):
            current.old_path = line[len("rename from ") :]
            continue
        if line.startswith("rename to "):
            continue
        if _RENAME_FROM.match(line) or _RENAME_TO.match(line):
            continue
        if (
            _OLD_MODE.match(line)
            or _NEW_MODE.match(line)
            or _NEW_DELETED.match(line)
            or _NEW_CREATED.match(line)
        ):
            current.meta.append(line)
            continue
        if line.startswith("Binary files") or line.startswith("GIT binary patch"):
            current.binary = True
            continue
        # Everything else outside hunks is metadata we do not count.
    return files
