"""FS-007 H1: render a seat home, journal every write, undo it (phase 30).

This is the runtime half of the manifest contract. H0 decided what a manifest
may *say*; this module decides what SabiRoute may *do* to a filesystem, and it
does as little as possible:

- only ``connect.files`` entries are written, and only beneath the seat home;
- a target may not be absolute, may not use ``~``, may not contain ``..``, and
  no component of the path — the file or any parent — may be a symbolic link,
  even one that lands back inside the home. A symlink is how a "confined" write
  escapes without ever naming an outside path;
- every write is atomic: temporary file in the destination directory, declared
  mode applied to the descriptor, ``fsync``, then ``os.replace``. A reader
  never sees half a file, and a crash leaves the old content;
- every write is journaled, with the sha256 of the content on both sides, and
  the previous bytes are kept content-addressed so ``undo`` restores them
  exactly rather than from memory.

Seat keys are deliberately not part of rendering. The spec allows ``seat.key``
only in an environment value, so the renderer refuses any template that would
substitute it into a file, and :func:`render_text` cannot reach a key at all:
:class:`SeatContext` carries one for the environment builder and
:meth:`SeatContext.file_variables` never exposes it.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import tempfile
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .errors import HarnessManifestError
from .model import FILE_MODES, TEMPLATE_VARIABLE

#: Substituted into file templates. Anything else is refused, not left literal.
FILE_VARIABLES: frozenset[str] = frozenset(
    {
        "gateway.base_url",
        "gateway.openai_base_url",
        "seat.id",
        "seat.name",
        "seat.home",
        "seat.cwd",
        "seat.model",
    }
)

#: ``seat.key`` is the one variable a file may never carry.
FORBIDDEN_FILE_VARIABLES: frozenset[str] = frozenset({"seat.key"})

JOURNAL_VERSION = 1
_WINDOWS_DRIVE = re.compile(r"^[A-Za-z]:")


class RenderRefused(HarnessManifestError):
    """A write was refused before anything on disk changed.

    ``reason`` is a short machine tag (``symlink``, ``escape``, ``forbidden``,
    ``unresolved``, ``bad-mode``, ``close-modified``, ``nothing-to-undo``) so a
    caller can decide what to do without parsing prose.
    """

    def __init__(self, reason: str, detail: str) -> None:
        self.reason = reason
        super().__init__(f"{reason}: {detail}")


@dataclass(frozen=True)
class SeatContext:
    """The values a manifest's template variables resolve to for one seat.

    ``seat_key`` is present because the seat environment needs it and absent
    from :meth:`file_variables` because no file may receive it.
    """

    id: str
    name: str
    home: Path
    cwd: Path
    model: str
    gateway_base_url: str
    gateway_openai_base_url: str
    seat_key: str | None = field(default=None, repr=False)

    def file_variables(self) -> Mapping[str, str]:
        return {
            "gateway.base_url": self.gateway_base_url,
            "gateway.openai_base_url": self.gateway_openai_base_url,
            "seat.id": self.id,
            "seat.name": self.name,
            "seat.home": str(self.home),
            "seat.cwd": str(self.cwd),
            "seat.model": self.model,
        }


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str | None:
    try:
        return _sha256_bytes(path.read_bytes())
    except FileNotFoundError:
        return None


def render_text(template: str, context: SeatContext) -> str:
    """Substitute the file-safe template variables into ``template``.

    Refuses ``seat.key`` and anything the seat context cannot resolve. A
    leftover ``{{...}}`` in a rendered file would reach the harness as literal
    text and fail somewhere far from here, so it is an error, not a warning.
    """

    values = context.file_variables()

    def substitute(match: re.Match[str]) -> str:
        name = match.group(1)
        if name in FORBIDDEN_FILE_VARIABLES:
            raise RenderRefused(
                "forbidden",
                f"template variable '{name}' may not be written to a file; "
                "reference it from the seat environment instead",
            )
        try:
            return values[name]
        except KeyError:
            raise RenderRefused(
                "unresolved", f"no value for template variable '{name}'"
            ) from None

    return TEMPLATE_VARIABLE.sub(substitute, template)


def resolve_target(
    home: Path, relative: str, *, extra_allowed: Iterable[str] = ()
) -> Path:
    """Return the absolute path for ``relative`` inside ``home``, or refuse.

    ``extra_allowed`` is for tests that deliberately allow a second root; the
    production call site never passes it.
    """

    if not relative or not isinstance(relative, str):
        raise RenderRefused("escape", "file path must be a non-empty string")
    normalized = relative.replace("\\", "/")
    if (
        relative.startswith("/")
        or relative.startswith("~")
        or _WINDOWS_DRIVE.match(relative)
        or ".." in normalized.split("/")
    ):
        raise RenderRefused(
            "escape",
            f"path '{relative}' must be relative to the seat home, with no '..'",
        )

    root = home.resolve()
    target = root / normalized

    # Refuse a symlink at any component, including one that points back inside
    # the home: a link can be re-pointed after the check, and the spec's runtime
    # obligation is that no symlink leaves the seat home, not that it tries.
    probe = root
    for part in normalized.split("/"):
        probe = probe / part
        try:
            if probe.is_symlink():
                raise RenderRefused(
                    "symlink", f"'{probe.relative_to(root)}' is a symbolic link"
                )
        except OSError as exc:  # pragma: no cover - hostile filesystem
            raise RenderRefused("escape", f"cannot inspect {probe}: {exc}") from exc

    # A missing parent is created by the writer; an existing one must still land
    # inside the home after resolution.
    if target.parent.exists():
        resolved_parent = target.parent.resolve()
        allowed = [root, *(Path(item).resolve() for item in extra_allowed)]
        if not any(resolved_parent == base or base in resolved_parent.parents for base in allowed):
            raise RenderRefused(
                "escape",
                f"'{relative}' resolves outside the seat home ({resolved_parent})",
            )
    return target


def atomic_write(path: Path, data: bytes, mode: str) -> None:
    """Write ``data`` to ``path`` atomically with ``mode``, or leave it alone.

    The temporary file is created in the destination directory so ``replace`` is
    same-filesystem, is opened ``O_EXCL`` and ``0600`` so the content is never
    readable wider than declared, and is removed on any failure.
    """

    if mode not in FILE_MODES:
        raise RenderRefused("bad-mode", f"mode '{mode}' is not 0600 or 0644")
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, tmp_name = tempfile.mkstemp(
        dir=str(path.parent), prefix=".sabiroute-", suffix=".tmp"
    )
    tmp = Path(tmp_name)
    try:
        os.fchmod(handle, int(mode, 8))
        with os.fdopen(handle, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, path)
        os.chmod(path, int(mode, 8))
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


@dataclass(frozen=True)
class WriteRecord:
    """One journaled write: both sides hashed, and the mode that was applied."""

    seq: int
    seat_id: str
    relative_path: str
    mode: str
    before_sha256: str | None
    after_sha256: str
    bytes_written: int


@dataclass(frozen=True)
class RenderResult:
    seat_id: str
    home: str
    writes: tuple[WriteRecord, ...]
    #: PL-15 closure (ADR-003 test 6): rendered files naming MCP servers
    #: directly instead of through the controlled proxy. Names only.
    unproxied_servers: tuple[str, ...] = ()

    @property
    def paths(self) -> tuple[str, ...]:
        return tuple(write.relative_path for write in self.writes)


def _check_sequences(records: list[dict[str, Any]], path: Path) -> None:
    """Refuse a journal whose sequence numbers are not unique.

    Two writes sharing a number means an earlier append raced another one. Undo
    keys on ``seq``, so a single undo record would mark both writes reversed
    while one file stayed on disk: the home dirty and the journal saying clean.
    Carrying that forward silently is the one thing worth failing loudly on.
    """

    seen: set[int] = set()
    for record in records:
        seq = int(record.get("seq", 0))
        if seq in seen:
            raise RenderRefused(
                "journal-corrupt",
                f"{path} carries duplicate seq {seq}; the journal was written "
                "without its lock and cannot be trusted for undo",
            )
        seen.add(seq)


class Journal:
    """Append-only record of every file a seat changed, and the way back.

    The log is JSON lines; the *previous* content of every overwritten file is
    stored once in a content-addressed blob directory next to it, so ``undo``
    can restore bytes rather than merely report what they hashed to. Undo is
    itself a journal record (``undo_of``), so the history is never rewritten.
    """

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.blob_dir = self.path.parent / "blobs"
        self._records: list[dict[str, Any]] | None = None

    # -- reading -----------------------------------------------------------

    def load(self) -> tuple[dict[str, Any], ...]:
        if not self.path.exists():
            self._records = []
            return ()
        records = [
            json.loads(line)
            for line in self.path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        _check_sequences(records, self.path)
        self._records = records
        return tuple(records)

    def records(self) -> tuple[dict[str, Any], ...]:
        if self._records is None:
            return self.load()
        return tuple(self._records)

    def _seam(self) -> None:
        """Hook between reading the journal and appending to it.

        A no-op in production; tests override it to hold two appends open at
        once, which is the only way to prove the lock is doing the work.
        """

    def record(self, entry: Mapping[str, Any]) -> dict[str, Any]:
        """Append one record, assigning its sequence number.

        Reading the maximum and appending it are one critical section: two
        renders that both read before either writes would otherwise be handed
        the same number, and undo — which keys on ``seq`` — would mark both
        writes reversed while only one file came back.
        """

        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "a+", encoding="utf-8") as stream:
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
            try:
                stream.seek(0)
                existing = [
                    json.loads(line)
                    for line in stream.read().splitlines()
                    if line.strip()
                ]
                _check_sequences(existing, self.path)
                seq = 1 + max((int(r.get("seq", 0)) for r in existing), default=0)
                record: dict[str, Any] = {
                    "version": JOURNAL_VERSION,
                    "seq": seq,
                    "ts": datetime.now(UTC).isoformat(),
                }
                record.update(dict(entry))
                self._seam()
                stream.seek(0, os.SEEK_END)
                stream.write(json.dumps(record, sort_keys=True) + "\n")
                stream.flush()
                os.fsync(stream.fileno())
            finally:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
        # The file, not this object, is the authority: another writer may have
        # appended while we were here, so drop the cache and re-read next time.
        self._records = None
        return record

    def save_before(self, data: bytes) -> str:
        """Store previous content by digest; returns the digest."""

        digest = _sha256_bytes(data)
        self.blob_dir.mkdir(parents=True, exist_ok=True)
        blob = self.blob_dir / digest
        if not blob.exists():
            atomic_write(blob, data, "0600")
        return digest

    def read_blob(self, digest: str) -> bytes:
        return (self.blob_dir / digest).read_bytes()

    # -- undo --------------------------------------------------------------

    def pending(self) -> list[dict[str, Any]]:
        """Write records that no later undo record has already reversed.

        Write records are the ones carrying ``after_sha256``; undo records also
        name a path, so keying on the path alone would make an undo record look
        like a write and try to reverse itself.
        """

        undone = {int(r["undo_of"]) for r in self.records() if "undo_of" in r}
        return [
            r
            for r in self.records()
            if "after_sha256" in r and int(r["seq"]) not in undone
        ]

    def message_refs(self) -> list[dict[str, Any]]:
        """Message linkage records (ADR-004): ``message_received`` rows carry
        ``journal_ref`` = correlation_id, so undo/journal readers can explain
        a message-linked change. These are never undo targets themselves."""
        return [
            r for r in self.records() if r.get("kind") == "message_received"
        ]

    def undo_last(self, home: Path) -> dict[str, Any]:
        """Reverse the most recent un-undone write under ``home``.

        Refuses when the file has changed since the write (``close-modified``):
        undo restores the seat's own change, not edits somebody made after it.
        """

        if self._records is None:
            self.load()
        pending = self.pending()
        if not pending:
            raise RenderRefused("nothing-to-undo", "no journaled write is outstanding")
        entry = pending[-1]
        target = resolve_target(Path(home), entry["relative_path"])
        current = _sha256_file(target)
        if current != entry["after_sha256"]:
            raise RenderRefused(
                "close-modified",
                f"'{entry['relative_path']}' changed since it was written "
                f"(expected {entry['after_sha256'][:12]}…, found "
                f"{(current or 'absent')[:12]}…)",
            )
        before = entry.get("before_sha256")
        if before is None:
            target.unlink(missing_ok=True)
            outcome = "deleted"
        else:
            atomic_write(target, self.read_blob(before), entry["mode"])
            outcome = "restored"
        record = self.record(
            {
                "undo_of": entry["seq"],
                "seat": entry["seat"],
                "relative_path": entry["relative_path"],
                "outcome": outcome,
                "restored_sha256": before,
            }
        )
        return {
            "entry": entry,
            "record": record,
            "outcome": outcome,
            # ADR-004: undo explains message-linked changes via journal_ref.
            "message_refs": self.message_refs(),
        }


def render_manifest(manifest: Any, context: SeatContext, journal: Journal) -> RenderResult:
    """Write every ``connect.files`` entry for ``manifest`` and journal it.

    Refuses before writing anything if any entry cannot be written safely: a
    partially rendered seat home is worse than none, because the harness would
    start with a mix of old and new config.
    """

    home = Path(context.home)
    if not home.exists():
        raise RenderRefused("escape", f"seat home {home} does not exist")
    if home.is_symlink():
        raise RenderRefused("symlink", f"seat home {home} is a symbolic link")
    root = home.resolve()

    journal_path = journal.path.resolve()
    if journal_path == root or root in journal_path.parents:
        raise RenderRefused(
            "journal-location",
            f"journal {journal_path} is inside the seat home {root}; a seat that "
            "could rewrite its own history would make undo meaningless",
        )

    planned: list[tuple[Path, bytes, str]] = []
    for entry in manifest.connect_files:
        target = resolve_target(home, entry.path)
        if entry.mode not in FILE_MODES:
            raise RenderRefused("bad-mode", f"mode '{entry.mode}' is not 0600 or 0644")
        rendered = render_text(entry.template, context)
        planned.append((target, rendered.encode("utf-8"), entry.mode))

    # PL-15 closure: scan only the files about to be written (JSON configs
    # that name MCP servers directly). Names only; the seat still starts
    # (ADR-003 test 6 is a warning gate at seat-up, not a refusal).
    from ..security.tool_firewall_proxy import unproxied_servers

    flagged: list[str] = []
    for target, data, _mode in planned:
        if target.suffix.lower() != ".json":
            continue
        try:
            parsed = json.loads(data.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            continue
        if isinstance(parsed, Mapping):
            flagged.extend(
                unproxied_servers(parsed, proxy_endpoint="sabiroute-seat-mcp")
            )

    writes: list[WriteRecord] = []
    for target, data, mode in planned:
        try:
            before_bytes: bytes | None = target.read_bytes()
        except FileNotFoundError:
            before_bytes = None
        before = journal.save_before(before_bytes) if before_bytes is not None else None
        atomic_write(target, data, mode)
        record = journal.record(
            {
                "seat": context.id,
                "relative_path": target.relative_to(root).as_posix(),
                "mode": mode,
                "before_sha256": before,
                "after_sha256": _sha256_bytes(data),
            }
        )
        writes.append(
            WriteRecord(
                seq=int(record["seq"]),
                seat_id=context.id,
                relative_path=record["relative_path"],
                mode=mode,
                before_sha256=before,
                after_sha256=record["after_sha256"],
                bytes_written=len(data),
            )
        )
    return RenderResult(
        seat_id=context.id,
        home=str(home),
        writes=tuple(writes),
        unproxied_servers=tuple(sorted(set(flagged))),
    )


def seat_environment(manifest: Any, context: SeatContext) -> dict[str, str]:
    """The seat's environment: manifest values rendered, key last and secret.

    ``seat.key`` is the one variable allowed here. It is omitted entirely when
    no key is supplied rather than rendered as an empty string, so a harness
    fails loudly on a missing key instead of authenticating as nobody.
    """

    values = dict(context.file_variables())
    if context.seat_key is not None:
        values["seat.key"] = context.seat_key

    def substitute(match: re.Match[str]) -> str:
        name = match.group(1)
        try:
            return values[name]
        except KeyError:
            raise RenderRefused(
                "unresolved",
                f"environment template variable '{name}' has no value here "
                "(seat.key is absent when no key was issued)",
            ) from None

    return {
        name: TEMPLATE_VARIABLE.sub(substitute, raw)
        for name, raw in manifest.env_variables().items()
    }


__all__ = [
    "FILE_VARIABLES",
    "Journal",
    "RenderRefused",
    "RenderResult",
    "SeatContext",
    "WriteRecord",
    "atomic_write",
    "render_manifest",
    "render_text",
    "resolve_target",
    "seat_environment",
]
