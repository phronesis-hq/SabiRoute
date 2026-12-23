"""Approved-content record lookup and rendering for the S4b legal pages.

A content record is a plain-text ``.txt`` file in the legal content
directory (``SABIROUTE_LEGAL_DIR`` when set and present, else the repository's
``docs/legal/``). It has a header block, then a blank line, then the approved
body text::

    page: terms
    version: 1
    status: approved
    approved_by: owner
    approved_on: 2026-12-22
    approvals_ref: APPROVALS.md - Operation Glasshouse WP-06/S4b

    First paragraph.

    Second paragraph.

The record is the publication switch (P-S4B-01): a page is served only when a
record for that page exists, parses, has ``status: approved``, names the
``owner`` as approver, carries a valid ISO approval date and a non-empty
approval reference, and has a non-empty body. Anything else — a missing file,
a draft, a malformed header — leaves the page unpublished (404).

Body text is escaped with :func:`html.escape` and split into paragraphs on
blank lines; no Markdown library is used. The template carries no numbers,
currency or claims: every figure shown to a reader comes from the approved
record.
"""

from __future__ import annotations

import html
import os
from dataclasses import dataclass
from datetime import date
from pathlib import Path

#: Served page slug -> canonical path (P-S4B-02). ``receipt`` is a record page
#: but never a served route (P-S4B-07): it is copy owned for Compass C-WP-06.
PAGE_PATHS: dict[str, str] = {
    "terms": "/legal/terms",
    "refunds": "/legal/refunds",
    "privacy": "/legal/privacy",
    "subprocessors": "/legal/subprocessors",
    "pricing": "/pricing",
}

#: Path -> page slug for the five served pages.
ROUTES: dict[str, str] = {path: page for page, path in PAGE_PATHS.items()}

#: Human titles for each page. Layout only, no claims.
PAGE_TITLES: dict[str, str] = {
    "terms": "Terms of service",
    "refunds": "Refund and chargeback policy",
    "privacy": "Privacy disclosure",
    "subprocessors": "Subprocessor list",
    "pricing": "Pricing",
}

#: Link labels in evidence order.
LINK_LABELS: dict[str, str] = {page: PAGE_TITLES[page] for page in PAGE_PATHS}

#: The one non-served record page (receipt copy for C-WP-06).
RECORD_ONLY_PAGES: frozenset[str] = frozenset({"receipt"})

_HEADER_KEYS = ("page", "version", "status", "approved_by", "approved_on", "approvals_ref")
_TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"


class RecordError(ValueError):
    """Raised when a content record cannot be parsed."""


@dataclass(frozen=True)
class PageRecord:
    """One parsed content record."""

    page: str
    version: str
    status: str
    approved_by: str
    approved_on: str
    approvals_ref: str
    body: str


def content_dir() -> Path | None:
    """Locate the legal content directory, or ``None`` when it is absent.

    ``SABIROUTE_LEGAL_DIR`` wins when set; otherwise the repository layout is
    probed (``<repo>/docs/legal`` then ``/srv/sabiroute/docs/legal``). No
    silent fallback to an unrelated directory.
    """
    override = (os.environ.get("SABIROUTE_LEGAL_DIR") or "").strip()
    if override:
        candidate = Path(override)
        return candidate if candidate.is_dir() else None
    here = Path(__file__).resolve()
    for base in (here.parents[3], Path("/srv/sabiroute")):
        candidate = base / "docs" / "legal"
        if candidate.is_dir():
            return candidate
    return None


def parse_record(text: str) -> PageRecord:
    """Parse a record's header block and body. Raises :class:`RecordError`."""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    header: dict[str, str] = {}
    lines = normalized.split("\n")
    body_start = len(lines)
    for index, line in enumerate(lines):
        if not line.strip():
            body_start = index + 1
            break
        if ":" not in line:
            raise RecordError("header line without ':'")
        key, _, value = line.partition(":")
        key = key.strip()
        if key not in _HEADER_KEYS:
            raise RecordError(f"unknown header key {key!r}")
        if key in header:
            raise RecordError(f"duplicate header key {key!r}")
        header[key] = value.strip()
    body = "\n".join(lines[body_start:]).strip()
    return PageRecord(
        page=header.get("page", ""),
        version=header.get("version", ""),
        status=header.get("status", ""),
        approved_by=header.get("approved_by", ""),
        approved_on=header.get("approved_on", ""),
        approvals_ref=header.get("approvals_ref", ""),
        body=body,
    )


def is_published(record: PageRecord | None, expected_page: str) -> bool:
    """True only when ``record`` is an owner-approved record for ``expected_page``."""
    if record is None:
        return False
    if record.page != expected_page:
        return False
    if record.status != "approved":
        return False
    if record.approved_by != "owner":
        return False
    if not record.approvals_ref.strip():
        return False
    if not record.body.strip():
        return False
    if not record.version.strip():
        return False
    try:
        if len(record.approved_on) != 10:
            return False
        date.fromisoformat(record.approved_on)
    except ValueError:
        return False
    return True


def load_record(directory: Path | None, page: str) -> PageRecord | None:
    """Read ``<directory>/<page>.txt``; ``None`` when absent or malformed."""
    if directory is None:
        return None
    path = directory / f"{page}.txt"
    if not path.is_file():
        return None
    try:
        return parse_record(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, RecordError):
        return None


def published_pages(directory: Path | None) -> dict[str, PageRecord]:
    """The served pages that are currently published, in link order."""
    published: dict[str, PageRecord] = {}
    for page in PAGE_PATHS:
        record = load_record(directory, page)
        if is_published(record, page):
            assert record is not None  # narrowing for type checkers
            published[page] = record
    return published


def published_links(directory: Path | None) -> list[tuple[str, str]]:
    """``(href, label)`` for each published page; empty while none is approved."""
    return [(PAGE_PATHS[page], LINK_LABELS[page]) for page in published_pages(directory)]


def _link_html(links: list[tuple[str, str]]) -> str:
    return "".join(
        f'<a href="{html.escape(href, quote=True)}">{html.escape(label)}</a>'
        for href, label in links
    )


def footer_nav_html(links: list[tuple[str, str]]) -> str:
    """The ``<nav aria-label="Legal">`` for the landing footer, or ``""``.

    Only published pages are ever listed (P-S4B-05); with no published page
    the nav is omitted entirely so the footer never links a 404.
    """
    if not links:
        return ""
    return f'<nav class="legal" aria-label="Legal">{_link_html(links)}</nav>'


def body_to_paragraphs(body: str) -> str:
    """Escape the approved plain-text body and split it into paragraphs."""
    blocks = [block.strip() for block in body.replace("\r\n", "\n").split("\n\n")]
    rendered = []
    for block in blocks:
        if not block:
            continue
        escaped = html.escape(block)
        rendered.append(f"<p>{escaped}</p>")
    return "".join(rendered)


def _template(name: str) -> str:
    return (_TEMPLATES_DIR / name).read_text(encoding="utf-8")


def render_page(record: PageRecord, links: list[tuple[str, str]]) -> str:
    """Render an approved record through the claim-free page template."""
    title = PAGE_TITLES.get(record.page, record.page)
    page = _template("page.html")
    replacements = {
        "{{title}}": html.escape(title),
        "{{heading}}": html.escape(title),
        "{{body}}": body_to_paragraphs(record.body),
        "{{approved_on}}": html.escape(record.approved_on),
        "{{links}}": _link_html(links),
    }
    for marker, value in replacements.items():
        page = page.replace(marker, value)
    return page


def stylesheet() -> str:
    """The same-origin stylesheet for the legal pages."""
    return _template("legal.css")


def page_response(slug: str, directory: Path | None = None) -> tuple[int, str | None]:
    """Resolve a served page slug: ``(200, html)`` when published, else ``(404, None)``."""
    if slug not in PAGE_PATHS:
        return 404, None
    base = content_dir() if directory is None else directory
    record = load_record(base, slug)
    if not is_published(record, slug):
        return 404, None
    assert record is not None
    return 200, render_page(record, published_links(base))
